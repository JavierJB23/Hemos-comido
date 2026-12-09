"""Real threaded planning/SQLite regression independent of Qt availability."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3, tempfile, unittest
from unittest.mock import patch
from app.generation_progress import GenerationProgress
from app.weekly_generator import GeneratorConfig, GenerationError
from test_block05 import create_context, START, C, D


class AsyncGenerationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'async.db'
        self.repo,self.plans,self.pantry,self.shopping,self.service,self.pools=create_context(self.db,20)
        self.service.generator.config=GeneratorConfig(candidate_count=35)

    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return tuple(conn.iterdump())

    def threaded(self, period, start=START, seed=91):
        trace=GenerationProgress(period)
        with ThreadPoolExecutor(max_workers=1) as executor:
            future=executor.submit(self.service.generate_and_persist,start,seed,period_type=period,progress=trace)
            plan=future.result(timeout=15)
        self.assertTrue(future.done())
        self.assertEqual(plan.slots,self.plans.load_active().slots)
        return plan,trace.snapshot()

    def test_repeated_real_threaded_generations_and_partial_locks(self):
        for i in range(3):
            start=START+timedelta(days=i)
            plan,trace=self.threaded('biweekly',start);self.assertEqual(len(plan.slots),28)
            self.assertEqual(trace['commit'],'completed')
            plan,trace=self.threaded('monthly',start);self.assertEqual(len(plan.slots),60)
            self.service.set_locked(start,C,True);self.service.set_locked(start+timedelta(days=29),D,True)
            before=self.plans.load_active()
            after,trace=self.threaded('monthly',start,seed=93)
            self.assertEqual(before.slots[0],after.slots[0]);self.assertEqual(before.slots[-1],after.slots[-1])
            self.assertEqual(trace['locked'],2);self.assertEqual(trace['candidates_limit'],35)
            self.service.set_all_locked(True)
            after,trace=self.threaded('monthly',start);self.assertEqual(trace['commit'],'not_needed')
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_worker_failure_preserves_transaction(self):
        self.threaded('monthly');before=self.snapshot();trace=GenerationProgress('monthly')
        with patch.object(self.plans,'_reconcile_pantry',side_effect=RuntimeError('forced rollback')):
            with ThreadPoolExecutor(max_workers=1) as executor:
                future=executor.submit(self.service.generate_and_persist,START,92,period_type='monthly',progress=trace)
                with self.assertRaisesRegex(RuntimeError,'forced rollback'):future.result(timeout=15)
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(trace.snapshot()['commit'],'pending_or_unknown')

    def test_diagnostics_do_not_change_seed_or_result(self):
        trace=GenerationProgress('monthly')
        a=self.service.generate_and_persist(START,91,period_type='monthly',progress=trace)
        self.service.generate_and_persist(START,1,period_type='weekly')
        b=self.service.generate_and_persist(START,91,period_type='monthly')
        self.assertEqual(a,b)
        info=trace.snapshot();self.assertEqual(info['comidas'],20);self.assertEqual(info['cenas'],20)
        self.assertEqual(info['phase'],'worker_result_ready');self.assertEqual(info['commit'],'completed')
        self.assertTrue({'loading_catalog','classifying','building_and_scoring','persisting_new_period'}.issubset({p for p,t in info['phases']}))
