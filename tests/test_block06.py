"""Generalized periods using real SQLite, generator, pantry and QR exporter."""
from collections import Counter
from contextlib import closing
from dataclasses import replace
from datetime import date,timedelta
from decimal import Decimal
from pathlib import Path
import logging,sqlite3,tempfile,unittest
from unittest.mock import patch
from app.models import MealType
from app.planning_models import PERIOD_DAYS, period_days, WeeklyPlan
from app.planning_repository import SQLiteActiveWeeklyPlanRepository
from app.repository import RecipeRepository
from app.weekly_generator import WeeklyPlanGenerator,GenerationError,GeneratorConfig
from app.shopping_models import PantryEntry, RequirementKind
from app.shopping_export import export_list
from app.shopping_qr import encode_single,qr_matrix
from app.weekly_layout import card_geometry
from test_block05 import create_context, synthetic, START, C,D,S
import test_shopping_qr as qr_tests

class PeriodTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'db.sqlite3'
        self.repo,self.plans,self.pantry,self.shopping,self.service,self.pools=create_context(self.db,20)
        self.service.generator.config=GeneratorConfig(candidate_count=35,elite_fraction=.1)
    def generate(self,kind,start=START,seed=66):
        return self.service.generate_and_persist(start,seed,period_type=kind)
    def active(self):return self.plans.load_active()
    def export(self):return export_list(*self.shopping.build_active_shopping_list())
    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as c:return tuple(c.iterdump())
    def stock(self):
        self.shopping.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal('3.25'),unit='unidades'),PantryEntry('pantry:ACEITE',RequirementKind.PANTRY,have=True)])
    def assert_period(self,p,kind,start):
        n=PERIOD_DAYS[kind];self.assertEqual(p.period_type,kind);self.assertEqual(p.days,n);self.assertEqual(p.start_date,start);self.assertEqual(p.end_date,start+timedelta(days=n-1));self.assertEqual(len(p.slots),2*n)
        self.assertEqual([(s.slot_date,s.meal_type) for s in p.slots],[(start+timedelta(days=i),k) for i in range(n) for k in (C,D)])
        self.assertEqual(p,self.active()) if p.score is None else self.assertEqual(p.slots,self.active().slots)
    def test_exact_weekly(self):self.assert_period(self.generate('weekly',date(2027,3,13)),'weekly',date(2027,3,13))
    def test_exact_biweekly(self):self.assert_period(self.generate('biweekly',date(2027,3,13)),'biweekly',date(2027,3,13))
    def test_exact_monthly(self):self.assert_period(self.generate('monthly',date(2027,3,13)),'monthly',date(2027,3,13))
    def test_month_year_leap_and_nonleap(self):
        for start,end in [(date(2026,12,20),date(2027,1,18)),(date(2028,2,20),date(2028,3,20)),(date(2027,2,20),date(2027,3,21)),(date(2027,3,13),date(2027,4,11))]:
            with self.subTest(start=start):self.assertEqual(self.generate('monthly',start).end_date,end)
    def test_any_start_weekday(self):
        for i in range(7):
            start=START+timedelta(days=i);p=self.generate('biweekly',start);self.assertEqual(p.slots[0].slot_date,start);self.assertEqual(p.slots[-1].slot_date,start+timedelta(days=13))
    def test_invalid_modality_and_corrupt_duration_no_write(self):
        before=self.snapshot()
        for invalid in ('month',30,None,[]):
            with self.assertRaises(ValueError):self.generate(invalid)
        with self.assertRaises(ValueError):self.plans.replace_active(replace(self.active(),period_type='monthly'))
        self.assertEqual(before,self.snapshot())
    def test_biweekly_no_repeats_and_no_dulces(self):
        p=self.generate('biweekly');self.assertEqual(len(set(s.recipe_id for s in p.slots)),28);self.assertFalse(p.slots_for(S))
    def test_monthly_balanced_repeats_and_spacing(self):
        p=self.generate('monthly')
        for k in (C,D):
            ids=[s.recipe_id for s in p.slots_for(k)];counts=Counter(ids);self.assertEqual(len(counts),20);self.assertEqual(sorted(counts.values()),[1]*10+[2]*10);self.assertTrue(all(a!=b for a,b in zip(ids,ids[1:])));self.assertNotEqual(ids[:7],ids[7:14])
    def test_small_library_monthly_and_single_per_category(self):
        for n in (1,3):
            with self.subTest(n=n):
                db=Path(self.tmp.name)/f'small{n}.db';_,_,_,_,svc,_=create_context(db,n);svc.generator.config=GeneratorConfig(candidate_count=20);p=svc.generate_and_persist(START,7,period_type='monthly')
                for k in (C,D):
                    ids=[s.recipe_id for s in p.slots_for(k)];self.assertEqual(sorted(Counter(ids).values()),[30//n]*n)
                    if n>1:self.assertTrue(all(a!=b for a,b in zip(ids,ids[1:])))
                if n==1:
                    with self.assertRaises(GenerationError):svc.substitute(START,C,7)
    def test_empty_category_keeps_previous_plan(self):
        before=self.snapshot();original=self.service.recipe_catalog.list_catalog_recipes
        with patch.object(self.service.recipe_catalog,'list_catalog_recipes',side_effect=lambda k: [] if k==D else original(k)):
            with self.assertRaises(GenerationError):self.generate('monthly')
        self.assertEqual(before,self.snapshot())
    def test_reproducibility_and_exact_weekly_scoring(self):
        profiles=self.service._profiles();gen=self.service.generator
        for k in PERIOD_DAYS:
            a=gen.generate(START,*profiles,91,period_type=k);b=gen.generate(START,*[list(reversed(x)) for x in profiles],91,period_type=k);self.assertEqual(a,b)
        a=gen.generate(START,*profiles,91);by_id={p.recipe.recipe_id:p for pool in profiles for p in pool};score,counts=gen.scorer.score([by_id[s.recipe_id] for s in a.slots],availability=gen._availability_context(*profiles));self.assertEqual((score,counts),(a.score,a.group_counts))
    def test_rolling_scoring_includes_final_two_days(self):
        profiles=self.service._profiles();gen=self.service.generator;p=self.generate('monthly');by_id={q.recipe.recipe_id:q for pool in profiles for q in pool};seq=[by_id[s.recipe_id] for s in p.slots];availability=gen._availability_context(*profiles)
        with patch.object(gen.scorer,'score',wraps=gen.scorer.score) as score:
            actual,_=gen._score_period(seq,availability,{})
            self.assertEqual(score.call_count,24);self.assertEqual(score.call_args_list[-1].args[0],seq[-14:]);self.assertEqual(score.call_args_list[1].args[0],seq[2:16])
        expected=round(sum(gen.scorer.score(seq[i:i+14],availability=availability)[0] for i in range(0,47,2))/24,4);self.assertEqual(actual,expected)
    def test_locks_across_pages_and_same_recipe_independent(self):
        p=self.generate('monthly');ids=Counter(s.recipe_id for s in p.slots);rid=next(i for i,v in ids.items() if v>1);a,b=[s for s in p.slots if s.recipe_id==rid][:2]
        self.service.set_locked(a.slot_date,a.meal_type,True);p=self.active();self.assertTrue(next(s.is_locked for s in p.slots if s.slot_date==a.slot_date and s.meal_type==a.meal_type));self.assertFalse(next(s.is_locked for s in p.slots if s.slot_date==b.slot_date and s.meal_type==b.meal_type))
        self.assertEqual(p,SQLiteActiveWeeklyPlanRepository(self.db,logging.getLogger('reopen6')).load_active())
    def test_refresh_28_and_60_slots_only_one_change(self):
        for k in ('biweekly','monthly'):
            p=self.generate(k);target=p.slots[-1];self.service.set_locked(p.slots[0].slot_date,C,True);p=self.active();new=self.service.substitute(target.slot_date,target.meal_type,77);self.assertEqual(p.slots[:-1],new.slots[:-1]);self.assertNotEqual(p.slots[-1].recipe_id,new.slots[-1].recipe_id);self.assertEqual(new.period_key,p.period_key)
    def test_monthly_locked_refresh_rejected(self):
        p=self.generate('monthly');s=p.slots[39];self.service.set_locked(s.slot_date,s.meal_type,True);before=self.snapshot()
        with self.assertRaises(GenerationError):self.service.substitute(s.slot_date,s.meal_type)
        self.assertEqual(before,self.snapshot())
    def test_monthly_regeneration_fixed_across_pages(self):
        p=self.generate('monthly');indices=(0,13,16,30,45,58)
        for i in indices:s=p.slots[i];self.service.set_locked(s.slot_date,s.meal_type,True)
        old=self.active();new=self.generate('monthly',seed=98);self.assertEqual([old.slots[i] for i in indices],[new.slots[i] for i in indices]);self.assertEqual(sum(s.is_locked for s in new.slots),len(indices));self.assertNotEqual(old.slots,new.slots)
    def test_one_free_slot_and_all_locked_no_write(self):
        p=self.generate('monthly');self.service.set_all_locked(True);self.stock();before=self.snapshot()
        with patch.object(self.service.generator,'generate',side_effect=AssertionError('all fixed')):self.assertEqual(self.generate('monthly'),self.active())
        self.assertEqual(before,self.snapshot());target=p.slots[50];self.service.set_locked(target.slot_date,target.meal_type,False);old=self.active();new=self.generate('monthly',seed=44);self.assertEqual(old.slots[:50]+old.slots[51:],new.slots[:50]+new.slots[51:]);self.assertEqual(sum(s.is_locked for s in new.slots),59)
    def test_same_start_new_modality_resets_stock_and_locks(self):
        self.stock();self.service.set_all_locked(True);old=self.export();p=self.generate('biweekly');self.assertFalse(any(s.is_locked for s in p.slots));self.assertEqual(self.pantry.load_for_plan(),{});new=self.export();self.assertNotEqual(old['plan_id'],new['plan_id']);self.assertEqual(new['period_type'],'biweekly');self.assertEqual(new['end_date'],(START+timedelta(days=13)).isoformat())
    def test_overlapping_monthly_resets(self):
        self.generate('monthly');self.service.set_all_locked(True);self.stock();new=self.generate('monthly',START+timedelta(days=2));self.assertFalse(any(s.is_locked for s in new.slots));self.assertEqual(self.pantry.load_for_plan(),{})
    def test_modality_failure_atomic(self):
        self.stock();self.service.set_all_locked(True);before=self.snapshot()
        with closing(sqlite3.connect(self.db)) as c:c.execute("CREATE TRIGGER fail_long BEFORE INSERT ON active_weekly_plan_slots WHEN NEW.day_index=8 BEGIN SELECT RAISE(ABORT,'fallo'); END");c.commit()
        before=self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError):self.generate('monthly')
        self.assertEqual(before,self.snapshot())
    def test_protect_recipe_outside_first_page(self):
        p=self.generate('biweekly');s=p.slots[-1];self.assertNotIn(s.recipe_id,{x.recipe_id for x in p.slots[:14]})
        with self.assertRaises(ValueError):self.repo.delete_recipe(s.recipe_id)
    def test_purchase_aggregates_each_occurrence_exactly(self):
        for k in PERIOD_DAYS:
            p=self.generate(k);_,reqs,_=self.shopping.load_active_context();need=next(r for r in reqs if r.key=='ingredient:huevos:count');expected=sum(Decimal('.5') if s.recipe_name.endswith(' 7') else Decimal('1') for s in p.slots);self.assertEqual(need.required_quantity,expected);self.stock();_,rows=self.shopping.build_active_shopping_list();item=next(r for r in rows.items if r.key==need.key);self.assertEqual(item.quantity,expected-Decimal('3.25'));self.assertNotIn('pantry:ACEITE',{r.key for r in rows.items})
    def test_monthly_stock_kept_after_refresh_and_regenerate(self):
        p=self.generate('monthly');self.stock();before=self.pantry.load_for_plan();target=p.slots[40];self.service.substitute(target.slot_date,target.meal_type,24);self.assertEqual(self.pantry.load_for_plan(),before);self.generate('monthly',seed=100);self.assertEqual(self.pantry.load_for_plan(),before);self.shopping.reset_active_pantry();self.assertEqual(self.pantry.load_for_plan(),{})
    def test_qr_all_periods_round_trip_and_identity(self):
        identities=set()
        for k in PERIOD_DAYS:
            p=self.generate(k);self.stock();plan,rows=self.shopping.build_active_shopping_list();payload=export_list(plan,rows);self.assertEqual(payload['period_type'],k);self.assertEqual(payload['end_date'],p.end_date.isoformat());code=encode_single(payload,[i.key for i in rows.items]);self.assertEqual(qr_tests.SingleQRTests().decode(code),payload);self.assertTrue(qr_matrix(code));identities.add(payload['list_id']);self.service.set_all_locked(True);self.assertEqual(self.export()['list_id'],payload['list_id']);self.service.set_all_locked(False);self.assertEqual(self.export()['list_id'],payload['list_id'])
        self.assertEqual(len(identities),3)
    def test_legacy_excel_library_monthly_and_reopen(self):
        from app.import_service import ImportService
        from app.planning_repository import SQLiteRecipeCatalogRepository
        from app.planning_service import WeeklyPlanningService
        from app.classification import RecipeClassifier
        db=Path(self.tmp.name)/'excel.db';log=logging.getLogger('excel6');repo=RecipeRepository(db,log);imp=ImportService(repo,log)
        fixture=Path(__file__).resolve().parents[1]/'TEST_DATA/recetas_aprobadas.xlsx';imp.apply(imp.analyze(str(fixture)))
        plans=SQLiteActiveWeeklyPlanRepository(db,log);svc=WeeklyPlanningService(SQLiteRecipeCatalogRepository(db),plans,RecipeClassifier(),WeeklyPlanGenerator(config=GeneratorConfig(candidate_count=50)),log)
        p=svc.generate_and_persist(START,7,period_type='monthly');self.assertEqual(len(p.slots),60);self.assertGreater(len(p.group_counts),3)
        for k in (C,D):
            counts=Counter(s.recipe_id for s in p.slots_for(k));self.assertLessEqual(max(counts.values())-min(counts.values()),1)
        target=p.slots[-1];svc.set_locked(target.slot_date,target.meal_type,True);saved=plans.load_active();RecipeRepository(db,log);self.assertEqual(SQLiteActiveWeeklyPlanRepository(db,log).load_active(),saved)
    def test_monthly_real_overflow_keeps_full_json(self):
        import random,string
        from app.models import Ingredient
        rng=random.Random(606)
        recipes=[]
        for kind in (C,D):
            for i in range(30):
                base=synthetic(kind,i+100);ings=[]
                for j in range(3):
                    name='Ingrediente '+''.join(rng.choices(string.ascii_letters,k=45))
                    ings.append(Ingredient(j+1,name+': 123 g',name,Decimal('123'),'g','g'))
                recipes.append(replace(base,ingredients=tuple(ings)))
        self.repo.apply_import(recipes,[]);self.generate('monthly');plan,rows=self.shopping.build_active_shopping_list();payload=export_list(plan,rows);before=self.snapshot()
        with self.assertRaisesRegex(ValueError,'único QR'):encode_single(payload,[i.key for i in rows.items])
        from app.shopping_export import validate_export,_json
        self.assertEqual(validate_export(payload),payload);self.assertGreater(len(payload['items']),60);self.assertEqual(len(__import__('json').loads(_json(payload))['items']),len(rows.items));self.assertEqual(self.snapshot(),before)
    def test_two_card_geometry(self):
        geo=card_geometry(1300,500,180,day_count=2);self.assertEqual(geo.rows,1);self.assertEqual(geo.width,card_geometry(1300,500,180).width)

class Migration06Tests(unittest.TestCase):
    def test_exact_v5_migration_preserves_data_and_locks(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'old.db';fixture=Path(__file__).resolve().parents[1]/'TEST_DATA/block06/v5_checkpoint.sql';tables=('recipes','recipe_ingredients','recipe_notes','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry')
            def snapshot(c):return {t:c.execute('SELECT '+('id,start_date,generation_seed,created_at,updated_at' if t=='active_weekly_plan' else ('id,plan_id,day_index,slot_date,meal_type,recipe_id,is_locked' if t=='active_weekly_plan_slots' else '*'))+f' FROM {t} ORDER BY 1').fetchall() for t in tables}
            with closing(sqlite3.connect(db)) as c:c.executescript(fixture.read_text());old=snapshot(c);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],5)
            log=logging.getLogger('migration6');RecipeRepository(db,log)
            with closing(sqlite3.connect(db)) as c:self.assertEqual(snapshot(c),old);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],11);self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            p=SQLiteActiveWeeklyPlanRepository(db,log).load_active();self.assertEqual(p.period_type,'weekly');self.assertEqual(sum(s.is_locked for s in p.slots),2)
            backups=list(Path(d).glob('*.pre-v6-*.bak'));self.assertEqual(len(backups),1)
            with closing(sqlite3.connect(backups[0])) as c:self.assertEqual(snapshot(c),old);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],5)
            RecipeRepository(db,log);self.assertEqual(len(list(Path(d).glob('*.pre-v6-*.bak'))),1)
    def test_v6_failure_rolls_back_schema(self):
        with tempfile.TemporaryDirectory() as d:
            db=Path(d)/'old.db';fixture=Path(__file__).resolve().parents[1]/'TEST_DATA/block06/v5_checkpoint.sql'
            with closing(sqlite3.connect(db)) as c:c.executescript(fixture.read_text());c.execute('PRAGMA foreign_keys=OFF');c.execute('UPDATE active_weekly_plan_slots SET recipe_id=999999 WHERE id=1');c.commit()
            with self.assertRaises((sqlite3.IntegrityError,RuntimeError)):RecipeRepository(db,logging.getLogger('migration6'))
            with closing(sqlite3.connect(db)) as c:self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],5);self.assertNotIn('period_type',[r[1] for r in c.execute('PRAGMA table_info(active_weekly_plan)')]);self.assertEqual(c.execute('SELECT recipe_id FROM active_weekly_plan_slots WHERE id=1').fetchone()[0],999999)
