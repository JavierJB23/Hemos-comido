"""Block 05 production services, real SQLite, no GUI mocks."""
from contextlib import closing
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
import logging, sqlite3, tempfile, unittest
from unittest.mock import patch
from app.classification import RecipeClassifier
from app.models import MealType, Recipe, Ingredient
from app.planning_models import PlanSlot, WeeklyPlan
from app.planning_repository import SQLiteActiveWeeklyPlanRepository, SQLiteRecipeCatalogRepository
from app.planning_service import WeeklyPlanningService
from app.repository import RecipeRepository
from app.scoring import WeekScorer
from app.weekly_generator import WeeklyPlanGenerator, GeneratorConfig, GenerationError
from app.pantry_catalog import PantryCatalog
from app.shopping_repository import SQLiteActivePlanPantryRepository, SQLiteShoppingIngredientRepository
from app.shopping_service import ShoppingApplicationService, ShoppingRequirementService, PantryService, ShoppingListService
from app.shopping_models import PantryEntry, RequirementKind
from app.shopping_export import export_list
from app.shopping_qr import encode_single, qr_matrix
from app.recipe_notes import RecipeNote

START=date(2026,12,8)
C,D,S=MealType.COMIDA,MealType.CENA,MealType.DULCES

def synthetic(kind,i):
    # All share eggs and oil; each has a unique ingredient; alternative C7 changes its egg need.
    name=f'{kind.value} de prueba {i}'
    def ing(pos,n,q,u): return Ingredient(pos,f'{n}: {q or "al gusto"} {u or ""}',n,None if q is None else Decimal(q),u,u)
    eggs='0.5' if i==7 else '1'
    ingredients=(ing(1,'Huevos',eggs,'unidades'),ing(2,'Aceite',None,None),ing(3,f'Ingrediente {kind.value} {i}','2.5','g'),ing(4,'Tomate','1' if i!=7 else '0.5','kg'))
    if i==7: ingredients+= (ing(5,'Curry',None,None),ing(6,'Tomate','2','unidades'))
    return Recipe(kind,name,name.casefold(),None if i==0 else Decimal('350'),ingredients,'fingerprint-'+name)

def create_context(db, n=10):
    log=logging.getLogger('block05_test'); log.addHandler(logging.NullHandler()) if not log.handlers else None
    recipes=RecipeRepository(db,log)
    recipes.apply_import([synthetic(k,i) for k in (C,D) for i in range(n)]+[synthetic(S,0)],[])
    catalog=SQLiteRecipeCatalogRepository(db); plans=SQLiteActiveWeeklyPlanRepository(db,log)
    pools={k:catalog.list_catalog_recipes(k) for k in (C,D)}
    slots=tuple(PlanSlot(i,START+timedelta(days=i),k,pools[k][i%n].recipe_id,pools[k][i%n].name) for i in range(7) for k in (C,D))
    plans.replace_active(WeeklyPlan(START,123,slots))
    pantry=SQLiteActivePlanPantryRepository(db,log)
    shopping=ShoppingApplicationService(plans,ShoppingRequirementService(SQLiteShoppingIngredientRepository(db),PantryCatalog()),PantryService(pantry),ShoppingListService(),log)
    generator=WeeklyPlanGenerator(config=GeneratorConfig(candidate_count=100,elite_fraction=.1))
    service=WeeklyPlanningService(catalog,plans,RecipeClassifier(),generator,log)
    return recipes,plans,pantry,shopping,service,pools

class Block05Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/'db.sqlite3'
        self.repo,self.plans,self.pantry,self.shopping,self.service,self.pools=create_context(self.db)
        self.original=self.plans.load_active()
    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as conn:return tuple(conn.iterdump())
    def active(self):return self.plans.load_active()
    def ids(self,p):return tuple(s.recipe_id for s in p.slots)
    def lock(self,i,value=True):
        s=self.active().slots[i];return self.service.set_locked(s.slot_date,s.meal_type,value)
    def refresh(self,i,seed=17):
        s=self.active().slots[i];return self.service.substitute(s.slot_date,s.meal_type,seed)
    def export(self):return export_list(*self.shopping.build_active_shopping_list())
    def set_stock(self):
        self.shopping.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal('15.5'),unit='unidades'),PantryEntry('ingredient:tomate:mass',RequirementKind.QUANTIFIED,Decimal('6000.125'),unit='g'),PantryEntry('pantry:ACEITE',RequirementKind.PANTRY,have=True),PantryEntry('ingredient:ingrediente comida 0:mass',RequirementKind.QUANTIFIED,Decimal('2'),unit='g')])
    def test_lock_comida(self):
        p=self.lock(0);self.assertTrue(p.slots[0].is_locked);self.assertEqual(p.slots[1:],self.original.slots[1:]);self.assertEqual(p.generation_seed,123)
    def test_lock_cena(self):
        p=self.lock(1);self.assertTrue(p.slots[1].is_locked);self.assertFalse(p.slots[0].is_locked);self.assertEqual(self.ids(p),self.ids(self.original))
    def test_unlock_comida(self):self.lock(0);self.assertEqual(self.lock(0,False),self.original)
    def test_unlock_cena(self):self.lock(1);self.assertEqual(self.lock(1,False),self.original)
    def test_lock_same_day_and_other_days(self):
        for i in (0,1,6,13):self.lock(i)
        self.assertEqual([i for i,s in enumerate(self.active().slots) if s.is_locked],[0,1,6,13])
    def test_lock_all_comidas(self):
        for i in range(0,14,2):self.lock(i)
        self.assertTrue(all(s.is_locked==(s.meal_type==C) for s in self.active().slots))
    def test_lock_all_cenas(self):
        for i in range(1,14,2):self.lock(i)
        self.assertTrue(all(s.is_locked==(s.meal_type==D) for s in self.active().slots))
    def test_all_and_unlock_all(self):
        p=self.service.set_all_locked(True);self.assertTrue(all(s.is_locked for s in p.slots));self.assertEqual(self.ids(p),self.ids(self.original));self.assertEqual(self.service.set_all_locked(False),self.original)
    def test_lock_seed_stock_purchase_identity_and_noop(self):
        self.set_stock();before=self.pantry.load_for_plan();export=self.export();self.service.set_all_locked(True);self.assertEqual(self.export()['list_id'],export['list_id']);self.assertEqual(self.pantry.load_for_plan(),before);self.assertEqual(self.active().generation_seed,123);snapshot=self.snapshot();self.service.set_all_locked(True);self.assertEqual(snapshot,self.snapshot());self.service.set_all_locked(False);self.assertEqual(self.pantry.load_for_plan(),before);self.assertEqual(self.export()['list_id'],export['list_id'])
    def test_reopen_persists_slots_locks_stock(self):
        self.set_stock();self.lock(2);self.lock(7);before=self.active();RecipeRepository(self.db,logging.getLogger('reopen'));self.assertEqual(SQLiteActiveWeeklyPlanRepository(self.db,logging.getLogger('reopen')).load_active(),before);self.assertEqual(self.pantry.load_for_plan()['ingredient:huevos:count'].available_quantity,Decimal('15.5'))
    def test_invalid_slot_no_writes(self):
        before=self.snapshot()
        for method,args in ((self.service.set_locked,(START-timedelta(days=1),C,True)),(self.service.substitute,(START,S))):
            with self.assertRaises(GenerationError):method(*args)
        self.assertEqual(self.snapshot(),before)
    def test_lock_is_slot_not_library(self):
        self.lock(0);self.assertEqual(self.repo.get_recipe(self.original.slots[0].recipe_id)[0]['meal_type'],'COMIDA');self.assertEqual(self.ids(self.active()),self.ids(self.original));self.assertEqual(len([s for s in self.active().slots if s.is_locked]),1)
    def test_atomic_all_lock_rollback(self):
        before=self.snapshot()
        with closing(sqlite3.connect(self.db)) as c:c.execute("CREATE TRIGGER fail_lock BEFORE UPDATE ON active_weekly_plan_slots WHEN OLD.day_index=3 BEGIN SELECT RAISE(ABORT,'fallo'); END");c.commit()
        with self.assertRaises(sqlite3.IntegrityError):self.service.set_all_locked(True)
        self.assertEqual(self.active(),self.original)
    def test_refresh_comida_only(self):
        self.lock(1);before=self.active();after=self.refresh(0);self.assertNotEqual(before.slots[0].recipe_id,after.slots[0].recipe_id);self.assertEqual(before.slots[1:],after.slots[1:]);self.assertEqual(after.slots[0].meal_type,C);self.assertEqual(len(set(s.recipe_id for s in after.slots_for(C))),7);self.assertEqual(after.generation_seed,17)
    def test_refresh_cena_only(self):
        self.lock(0);before=self.active();after=self.refresh(1);self.assertNotEqual(before.slots[1].recipe_id,after.slots[1].recipe_id);self.assertEqual(before.slots[:1]+before.slots[2:],after.slots[:1]+after.slots[2:]);self.assertEqual(after.slots[1].meal_type,D)
    def test_refresh_locked_rejected_and_repo_guard(self):
        self.lock(0);before=self.snapshot();active=self.active();with_changed=replace(active,slots=(replace(active.slots[0],recipe_id=self.pools[C][7].recipe_id),)+active.slots[1:]);
        with self.assertRaises(GenerationError):self.refresh(0)
        with self.assertRaises(ValueError):self.plans.update_active(active,with_changed)
        self.assertEqual(self.snapshot(),before)
    def test_refresh_reproducible_explicit_seed(self):
        profiles=self.service._profiles();a=self.service.generator.substitute(self.original,START,C,*profiles,44);b=self.service.generator.substitute(self.original,START,C,*profiles,44);self.assertEqual(a,b)
    def test_refresh_diversity_session(self):
        seen=set()
        for _ in range(8):seen.add(self.service.substitute(START,C).slots[0].recipe_id)
        self.assertGreaterEqual(len(seen),3)
    def test_substitute_scores_all_14_including_locked(self):
        self.lock(1);fixed=self.active().slots[1].recipe_id;scorer=self.service.generator.scorer;original=scorer.score;calls=[]
        def scoring(p,**kw):calls.append(tuple(x.recipe.recipe_id for x in p));return original(p,**kw)
        with patch.object(scorer,'score',side_effect=scoring):self.refresh(0)
        self.assertTrue(calls);self.assertTrue(all(len(c)==14 and c[1]==fixed for c in calls))
    def test_no_alternative_with_seven_unique(self):
        db=Path(self.tmp.name)/'seven.sqlite3';_,plans,_,_,svc,_=create_context(db,7);old=plans.load_active()
        with self.assertRaises(GenerationError):svc.substitute(START,C,1)
        self.assertEqual(plans.load_active(),old)
    def test_no_alternative_one_pool(self):
        db=Path(self.tmp.name)/'one.sqlite3';_,plans,_,_,svc,_=create_context(db,1);old=plans.load_active()
        with self.assertRaises(GenerationError):svc.substitute(START,D,1)
        self.assertEqual(plans.load_active(),old)
    def test_partial_regeneration_preserves_locks_and_unique(self):
        for i in (0,3,7,10):self.lock(i)
        before=self.active();after=self.service.generate_and_persist(START,55);self.assertEqual(len(after.slots),14)
        self.assertEqual([s for s in after.slots if s.is_locked],[s for s in before.slots if s.is_locked]);self.assertNotEqual(self.ids(after),self.ids(before));self.assertEqual(after.start_date,START);self.assertEqual({s.meal_type for s in after.slots},{C,D})
        for k in (C,D):self.assertEqual(len(set(s.recipe_id for s in after.slots_for(k))),7)
    def test_regenerate_all_comidas_or_cenas_fixed(self):
        for kind in (C,D):
            self.service.set_all_locked(False)
            for i,s in enumerate(self.active().slots):
                if s.meal_type==kind:self.lock(i)
            before=self.active();after=self.service.generate_and_persist(START,42);self.assertEqual(after.slots_for(kind),before.slots_for(kind))
    def test_thirteen_locked(self):
        self.service.set_all_locked(True);self.lock(4,False);before=self.active();after=self.service.generate_and_persist(START,18);self.assertEqual(before.slots[:4]+before.slots[5:],after.slots[:4]+after.slots[5:]);self.assertFalse(after.slots[4].is_locked);self.assertNotEqual(before.slots[4].recipe_id,after.slots[4].recipe_id)
    def test_all_locked_no_generation_or_writes(self):
        self.set_stock();self.service.set_all_locked(True);before=self.snapshot();old=self.active()
        with patch.object(self.service.generator,'generate',side_effect=AssertionError('must not generate')):self.assertEqual(self.service.generate_and_persist(START,1234),old)
        self.assertEqual(before,self.snapshot())
    def test_new_overlapping_period_resets_even_all_locked(self):
        self.set_stock();self.service.set_all_locked(True);new=self.service.generate_and_persist(START+timedelta(days=2),55);self.assertFalse(any(s.is_locked for s in new.slots));self.assertEqual(new.start_date,START+timedelta(days=2));self.assertEqual(self.pantry.load_for_plan(),{})
    def test_failed_new_period_preserves_everything(self):
        self.set_stock();self.lock(0);before=self.snapshot()
        with patch.object(self.service.generator,'generate',side_effect=GenerationError('no generation')):
            with self.assertRaises(GenerationError):self.service.generate_and_persist(START+timedelta(days=2),55)
        self.assertEqual(self.snapshot(),before)
    def test_partial_reproducible_and_scored_complete(self):
        self.lock(1);self.lock(8);old=self.active();fixed=tuple(s for s in old.slots if s.is_locked);profiles=self.service._profiles();g=self.service.generator
        a=g.generate(START,*profiles,78,fixed_slots=fixed,previous_plan=old);b=g.generate(START,*profiles,78,fixed_slots=fixed,previous_plan=old);self.assertEqual(a,b);by_id={p.recipe.recipe_id:p for pool in profiles for p in pool};score,counts=g.scorer.score([by_id[s.recipe_id] for s in a.slots],availability=g._availability_context(*profiles));self.assertEqual((score,counts),(a.score,a.group_counts))
    def test_small_pools_fixed_repetitions_best_available(self):
        db=Path(self.tmp.name)/'small.sqlite3';_,plans,_,_,svc,_=create_context(db,3);old=plans.load_active();svc.set_locked(START,C,True);p=svc.generate_and_persist(START,99);self.assertEqual(p.slots[0].recipe_id,old.slots[0].recipe_id);ids=[s.recipe_id for s in p.slots_for(C)];self.assertEqual(sorted([ids.count(r) for r in set(ids)]),[2,2,3]);self.assertTrue(all(a!=b for a,b in zip(ids,ids[1:])))
    def test_refresh_pantry_reconcile_and_new_defaults(self):
        self.set_stock();before=self.pantry.load_for_plan();new=self.refresh(0);_,reqs,stock=self.shopping.load_active_context();keys={r.key for r in reqs};self.assertNotIn('ingredient:ingrediente comida 0:mass',keys);self.assertNotIn('ingredient:ingrediente comida 0:mass',self.pantry.load_for_plan());self.assertEqual(stock['ingredient:huevos:count'],before['ingredient:huevos:count']);self.assertEqual(stock['ingredient:tomate:mass'],before['ingredient:tomate:mass']);self.assertTrue(stock['pantry:ACEITE'].have);newkey=next(k for k in keys if k.startswith('ingredient:ingrediente comida ') and k.split()[-1].split(':')[0] in ('7','8','9'));self.assertEqual(stock[newkey].available_quantity,Decimal(0));self.assertNotIn('ingredient:huevos:count',[i.key for i in self.shopping.build_active_shopping_list()[1].items]);self.assertEqual(self.active(),new)
    def test_compatible_stock_same_period_with_or_without_locks(self):
        for locked in (False,True):
            self.set_stock();self.service.set_all_locked(False)
            if locked:self.lock(0)
            self.service.generate_and_persist(START,60 if locked else 50);saved=self.pantry.load_for_plan();self.assertEqual(saved['ingredient:huevos:count'].available_quantity,Decimal('15.5'));self.assertTrue(saved['pantry:ACEITE'].have);self.assertEqual(saved['ingredient:tomate:mass'].available_quantity,Decimal('6000.125'))
    def test_atomic_refresh_and_pantry_failure(self):
        self.set_stock();self.lock(1)
        with closing(sqlite3.connect(self.db)) as c:c.execute("CREATE TRIGGER fail_stock BEFORE DELETE ON active_plan_pantry BEGIN SELECT RAISE(ABORT,'fallo'); END");c.commit()
        before=self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError):self.refresh(0)
        self.assertEqual(self.snapshot(),before)
    def test_stale_plan_conflict(self):
        old=self.active();self.lock(1);before=self.snapshot()
        with self.assertRaises(RuntimeError):self.plans.update_active(old,replace(old,slots=(replace(old.slots[0],is_locked=True),)+old.slots[1:]))
        self.assertEqual(before,self.snapshot())
    def test_stale_ui_actions_rejected(self):
        old=self.active();self.lock(1);before=self.snapshot()
        with self.assertRaises(GenerationError):self.service.set_locked(START,C,True,expected=old)
        with self.assertRaises(GenerationError):self.service.substitute(START,C,expected=old)
        with self.assertRaises(GenerationError):self.service.generate_and_persist(START,2,expected=old)
        self.assertEqual(self.snapshot(),before)
    def test_stock_disappears_then_returns_without_historical_inventory(self):
        self.set_stock();old=self.active();target=old.slots[0];alt=self.pools[C][7];changed=replace(old,slots=(replace(target,recipe_id=alt.recipe_id,recipe_name=alt.name),)+old.slots[1:]);self.plans.update_active(old,changed)
        _,reqs,stock=self.shopping.load_active_context();self.assertIn('pantry:CURRY',stock);self.assertFalse(stock['pantry:CURRY'].have);self.assertNotIn('ingredient:tomate:count',stock);self.assertTrue(next(r for r in reqs if r.key=='ingredient:tomate:mass').approximate);self.assertEqual(stock['ingredient:tomate:mass'].available_quantity,Decimal('6000.125'))
        current=self.active();self.plans.update_active(current,old);_,_,stock=self.shopping.load_active_context();self.assertEqual(stock['ingredient:ingrediente comida 0:mass'].available_quantity,Decimal(0));self.assertNotIn('pantry:CURRY',stock)
    def test_excess_stock_not_clamped_after_needs_change(self):
        self.shopping.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal('13.75'),unit='unidades')]);old=self.active();target=old.slots[0];alt=self.pools[C][7];new=replace(old,slots=(replace(target,recipe_id=alt.recipe_id,recipe_name=alt.name),)+old.slots[1:]);self.plans.update_active(old,new)
        self.assertEqual(self.pantry.load_for_plan()['ingredient:huevos:count'].available_quantity,Decimal('13.75'));self.assertNotIn('ingredient:huevos:count',[x.key for x in self.shopping.build_active_shopping_list()[1].items]);self.plans.update_active(self.active(),old);self.assertEqual(next(x.quantity for x in self.shopping.build_active_shopping_list()[1].items if x.key=='ingredient:huevos:count'),Decimal('.25'))
    def test_failed_partial_generation_no_writes(self):
        self.set_stock();self.lock(0);before=self.snapshot()
        with patch.object(self.service.generator,'generate',side_effect=GenerationError('no generation')):
            with self.assertRaises(GenerationError):self.service.generate_and_persist(START,55)
        self.assertEqual(self.snapshot(),before)
    def test_reopen_after_refresh(self):
        self.lock(1);changed=self.refresh(0);self.assertEqual(SQLiteActiveWeeklyPlanRepository(self.db,logging.getLogger('refresh-reopen')).load_active(),changed)
    def test_save_and_reculado_after_partial_regeneration(self):
        self.lock(0);self.set_stock();self.service.generate_and_persist(START,55);self.shopping.save_pantry([PantryEntry('ingredient:huevos:count',RequirementKind.QUANTIFIED,Decimal('3.25'),unit='unidades')]);self.assertEqual(self.pantry.load_for_plan()['ingredient:huevos:count'].available_quantity,Decimal('3.25'));before=self.active();self.shopping.reset_active_pantry();self.assertEqual(self.pantry.load_for_plan(),{});self.assertEqual(self.active(),before)
    def test_hcq2_updated_identity_and_read_only(self):
        from test_shopping_qr import SingleQRTests
        self.set_stock();before=self.export();self.lock(1);self.assertEqual(self.export()['list_id'],before['list_id']);self.refresh(0);plan,rows=self.shopping.build_active_shopping_list();p=export_list(plan,rows);snapshot=self.snapshot();code=encode_single(p,[i.key for i in rows.items]);self.assertEqual(SingleQRTests().decode(code),p);self.assertTrue(qr_matrix(code));self.assertNotEqual(p['list_id'],before['list_id']);self.assertEqual(self.export()['list_id'],p['list_id']);self.assertEqual(snapshot,self.snapshot());self.assertFalse(any('lock' in k for k in p))
    def test_locked_recipe_edit_and_delete_protection(self):
        self.lock(0);rid=self.active().slots[0].recipe_id;self.repo.save_note(rid,RecipeNote('<p><b>Nota</b></p>','html'));self.assertTrue(self.active().slots[0].is_locked)
        with self.assertRaises(ValueError):self.repo.delete_recipe(rid)
        self.assertTrue(self.active().slots[0].is_locked)

class Migration05Tests(unittest.TestCase):
    def test_exact_v4_fixture_migrates_with_backup_and_idempotence(self):
        fixture=Path(__file__).resolve().parents[1]/'TEST_DATA'/'block05'/'v4_checkpoint.sql'
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'old.sqlite3'
            tables=('recipes','recipe_ingredients','recipe_notes','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry')
            def snapshot(c):return {t:c.execute('SELECT '+('id,plan_id,day_index,slot_date,meal_type,recipe_id' if t=='active_weekly_plan_slots' else ('id,start_date,generation_seed,created_at,updated_at' if t=='active_weekly_plan' else '*'))+f' FROM {t} ORDER BY 1').fetchall() for t in tables}
            with closing(sqlite3.connect(db)) as c:c.executescript(fixture.read_text(encoding='utf-8'));old=snapshot(c);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],4)
            log=logging.getLogger('migration05');RecipeRepository(db,log)
            with closing(sqlite3.connect(db)) as c:self.assertEqual(snapshot(c),old);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],11);self.assertEqual(c.execute('SELECT DISTINCT is_locked FROM active_weekly_plan_slots').fetchall(),[(0,)]);self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            backup=list(Path(tmp).glob('*.pre-v5-*.bak'));self.assertEqual(len(backup),1)
            with closing(sqlite3.connect(backup[0])) as c:self.assertEqual(snapshot(c),old);self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],4)
            RecipeRepository(db,log);self.assertEqual(len(list(Path(tmp).glob('*.pre-v5-*.bak'))),1);self.assertEqual(len(SQLiteActiveWeeklyPlanRepository(db,log).load_active().slots),14)
    def test_migration_error_rolls_back_column_and_version(self):
        fixture=Path(__file__).resolve().parents[1]/'TEST_DATA'/'block05'/'v4_checkpoint.sql'
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/'bad.sqlite3'
            with closing(sqlite3.connect(db)) as c:c.executescript(fixture.read_text(encoding='utf-8'));c.execute('UPDATE active_weekly_plan_slots SET recipe_id=999999 WHERE id=1');c.commit()
            with self.assertRaises(RuntimeError):RecipeRepository(db,logging.getLogger('bad05'))
            with closing(sqlite3.connect(db)) as c:self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],4);self.assertNotIn('is_locked',[r[1] for r in c.execute('PRAGMA table_info(active_weekly_plan_slots)')]);self.assertEqual(c.execute('SELECT recipe_id FROM active_weekly_plan_slots WHERE id=1').fetchone()[0],999999)
