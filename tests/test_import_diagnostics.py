"""Validate isolation-matrix failure gating without a graphical dependency."""
import io
import subprocess
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch
from scripts import diagnose_import_selection as diag


class ImportDiagnosticsTests(unittest.TestCase):
    def test_matrix_checks_both_backends_and_rejects_nonzero_or_timeout(self):
        for failure in (None, 1, 0xC0000005, 'timeout'):
            with self.subTest(failure=failure):
                calls=[]
                def run(cmd, *, env, timeout):
                    calls.append((cmd,env,timeout))
                    if len(calls)==2 and failure=='timeout':
                        raise subprocess.TimeoutExpired(cmd,timeout)
                    return SimpleNamespace(returncode=failure if len(calls)==2 and failure is not None else 0)
                log=io.StringIO()
                with patch.object(diag.subprocess,'run',side_effect=run), redirect_stdout(log):
                    result=diag.main()
                self.assertEqual(result,int(failure is not None))
                self.assertEqual(len(calls),8)
                for i,(cmd,env,timeout) in enumerate(calls):
                    expected='offscreen' if i<4 else 'windows'
                    self.assertEqual(env['QT_QPA_PLATFORM'],expected)
                    self.assertEqual(env['HC_EXPECT_IMPORT_BACKEND'],expected)
                    self.assertEqual(env.get('HC_REQUIRE_NATIVE_SELECTION'),'1' if i>=4 else None)
                    self.assertEqual(tuple(cmd[-len(diag.CASES[i%4][1]):]),diag.CASES[i%4][1])
                    self.assertGreater(timeout,0)
                if failure==0xC0000005: self.assertIn('0xC0000005',log.getvalue())
                if failure=='timeout': self.assertIn('timeout externo',log.getvalue())
