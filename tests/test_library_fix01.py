from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from datetime import date
import logging, sqlite3, tempfile, unittest
from app.models import MealType
from app.repository import RecipeRepository
from app.import_service import ImportService
from app.recipe_extraction import identify_recipe, reviewed_recipe, analyze_recipes, IngredientDraft
from app.recipe_library_service import RecipeLibraryService
from app.document_extraction import extract_text
from app.planning_repository import SQLiteActiveWeeklyPlanRepository, SQLiteRecipeCatalogRepository
from app.planning_service import WeeklyPlanningService
from app.weekly_generator import WeeklyPlanGenerator, GeneratorConfig
from app.scoring import WeekScorer
from app.classification import RecipeClassifier
from app.shopping_repository import SQLiteShoppingIngredientRepository, SQLiteActivePlanPantryRepository
from app.shopping_service import ShoppingRequirementService, ShoppingListService, PantryService
from app.shopping_models import PantryEntry, RequirementKind
from app.pantry_catalog import PantryCatalog
from test_persistence import make_plan

ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'TEST_DATA'/'block04a'; EXCEL=ROOT/'TEST_DATA'/'recetas_aprobadas.xlsx'

class LibraryFixTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.db=Path(self.tmp.name)/'data.sqlite3'; self.log=logging.getLogger('libraryfix'); self.repo=RecipeRepository(self.db,self.log); self.imp=ImportService(self.repo,self.log); self.lib=RecipeLibraryService(self.repo)
    def draft(self, kind=MealType.DULCES):
        return identify_recipe(extract_text(DATA/'galletas_de_mantequilla.docx'),'galletas',kind)
    def save(self,d):
        r=reviewed_recipe(d); self.imp.apply(analyze_recipes(self.imp,[r])); return self.repo.find_recipe_id(r.meal_type,r.name_key)
    def plan(self):
        self.imp.apply(self.imp.analyze(str(EXCEL))); c=[r['id'] for r in self.repo.list_recipes(MealType.COMIDA)]; d=[r['id'] for r in self.repo.list_recipes(MealType.CENA)]; repo=SQLiteActiveWeeklyPlanRepository(self.db,self.log); repo.replace_active(make_plan(c,d,seed=32)); return repo,c[0]
    def test_real_word(self):
        d=self.draft(); self.assertEqual(d.name,'Galletas de mantequilla'); self.assertEqual(d.kcal,''); self.assertEqual([(i.name,i.quantity,i.unit) for i in d.ingredients],[('mantequilla pomada','200','g'),('azúcar','120','g'),('harina de trigo','280','g'),('esencia de vainilla','1','cucharadita')]); self.assertIn('180º',d.preparation); self.assertNotIn('Ingredientes para hacer',d.preparation); self.assertIsNone(reviewed_recipe(d).kcal)
    def test_kcal_values(self):
        d=self.draft()
        for val,expected in [('',None),('-',None),('0',Decimal(0)),('123,5',Decimal('123.5'))]:
            d.kcal=val; self.assertEqual(reviewed_recipe(d).kcal,expected)
        for bad in ['-1','abc','NaN','inf','--']:
            d.kcal=bad; self.assertRaises(ValueError,reviewed_recipe,d)
    def test_review_persist_exact_values(self):
        d=self.draft(); d.name='Mi receta'; d.ingredients[0].quantity='201,5'; d.preparation='Mi preparación: añadir 3 huevos'; d.kcal='-'; rid=self.save(d); r,ing=self.repo.get_recipe(rid); self.assertEqual((r['name'],r['meal_type'],r['kcal']),('Mi receta','DULCES',None)); self.assertEqual(ing[0]['quantity_value'],'201.5'); self.assertEqual(RecipeRepository(self.db,self.log).preparation_for(rid),d.preparation)
    def test_note_conserve_or_replace(self):
        d=self.draft(); d.preparation='primera'; rid=self.save(d); d.preparation='segunda'; self.save(d); self.assertEqual(self.repo.preparation_for(rid),'primera'); d.replace_preparation=True; self.save(d); self.assertEqual(self.repo.preparation_for(rid),'segunda')
    def test_excel_preserves_notes(self):
        self.imp.apply(self.imp.analyze(str(EXCEL))); rid=self.repo.list_recipes(MealType.COMIDA)[0]['id']; d=self.lib.draft_for(rid); d.preparation='nota'; self.lib.edit(rid,reviewed_recipe(d)); self.imp.apply(self.imp.analyze(str(EXCEL))); self.assertEqual(self.repo.preparation_for(rid),'nota')
    def test_edit_preserves_id_and_changes_category(self):
        rid=self.save(self.draft()); d=self.lib.draft_for(rid); d.name='Mi dulce'; d.meal_type=MealType.CENA; d.ingredients.pop(); d.ingredients.append(IngredientDraft('Leche','25','ml')); d.kcal='200'; self.lib.edit(rid,reviewed_recipe(d)); r,ing=self.repo.get_recipe(rid); self.assertEqual((r['id'],r['name'],r['meal_type'],r['kcal']),(rid,'Mi dulce','CENA',200)); self.assertEqual(ing[-1]['name'],'Leche')
    def test_collision(self):
        d=self.draft(); rid=self.save(d); d.name='Otra'; rid2=self.save(d); d.name='Galletas de mantequilla'; self.assertRaises(ValueError,self.lib.edit,rid2,reviewed_recipe(d)); self.assertEqual(self.repo.get_recipe(rid2)[0]['name'],'Otra'); self.assertIsNotNone(self.repo.get_recipe(rid))
    def test_delete_cascades_and_reimport(self):
        d=self.draft(); rid=self.save(d); other=self.save(self.draft(MealType.CENA)); self.lib.delete(rid); self.assertIsNone(self.repo.get_recipe(rid)); self.assertIsNone(self.repo.preparation_for(rid)); self.assertIsNotNone(self.repo.get_recipe(other)); with_id=self.save(d); self.assertNotEqual(with_id,rid)
    def test_active_protection(self):
        plans,rid=self.plan(); before=plans.load_active(); d=self.lib.draft_for(rid); d.meal_type=MealType.DULCES; self.assertRaises(ValueError,self.lib.edit,rid,reviewed_recipe(d)); self.assertRaises(ValueError,self.lib.delete,rid); self.assertEqual(plans.load_active(),before)
    def test_active_edit_updates_structured_needs_only(self):
        plans,rid=self.plan(); plan=plans.load_active(); service=ShoppingRequirementService(SQLiteShoppingIngredientRepository(self.db),PantryCatalog(),self.log)
        stock=SQLiteActivePlanPantryRepository(self.db,self.log); pantry=PantryService(stock,self.log)
        oil=next(r for r in service.build(plan.slots) if r.display_name.startswith('Aceite') and r.kind==RequirementKind.QUANTIFIED);stock.replace_for_plan([PantryEntry(oil.key,oil.kind,oil.required_quantity,unit=oil.unit)])
        before_stock=stock.load_for_plan(); before=service.build(plan.slots)
        d=self.lib.draft_for(rid); d.ingredients.append(IngredientDraft('Ingrediente exclusivo','12','g')); d.preparation='Añadir 3 huevos'; self.lib.edit(rid,reviewed_recipe(d))
        after=service.build(plan.slots); item=next(i for i in after if i.display_name=='Ingrediente exclusivo'); self.assertEqual(item.required_quantity,Decimal(12)); self.assertEqual(tuple(i for i in after if i.key!=item.key),before)
        buy=ShoppingListService().build(after,pantry.load(after)); self.assertEqual(next(i for i in buy.items if i.key==item.key).quantity,Decimal(12)); self.assertNotIn(oil.key,[i.key for i in buy.items]); self.assertEqual(stock.load_for_plan(),before_stock); self.assertEqual(plans.load_active(),plan)
    def test_dulces_and_null_kcal_generation(self):
        self.plan(); self.save(self.draft()); self.save(self.draft(MealType.COMIDA)); catalog=SQLiteRecipeCatalogRepository(self.db); self.assertTrue(any(r.kcal is None for r in catalog.list_catalog_recipes(MealType.COMIDA))); gen=WeeklyPlanningService(catalog,SQLiteActiveWeeklyPlanRepository(self.db,self.log),RecipeClassifier(),WeeklyPlanGenerator(WeekScorer(),GeneratorConfig(candidate_count=30)),self.log); p=gen.generate_and_persist(date(2026,9,3),generation_seed=42); self.assertEqual(len(p.slots_for(MealType.COMIDA)),7); self.assertEqual(len(p.slots_for(MealType.CENA)),7); self.assertFalse(p.slots_for(MealType.DULCES)); self.assertNotIn(self.repo.list_recipes(MealType.DULCES)[0]["id"],p.recipe_counts())
    def test_image_manual_dulces(self):
        d=identify_recipe(extract_text(DATA/'receta.png'),'imagen',MealType.DULCES); rid=self.save(d); self.assertEqual(self.repo.get_recipe(rid)[0]['meal_type'],'DULCES')
    def test_legacy_migration(self):
        db=Path(self.tmp.name)/'legacy.sqlite3'
        tables=('recipes','recipe_ingredients','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry')
        def snapshot(conn): return [conn.execute(f'SELECT '+('id,plan_id,day_index,slot_date,meal_type,recipe_id' if t=='active_weekly_plan_slots' else ('id,start_date,generation_seed,created_at,updated_at' if t=='active_weekly_plan' else '*'))+f' FROM {t} ORDER BY 1').fetchall() for t in tables]
        with closing(sqlite3.connect(db)) as conn:
            conn.executescript((DATA/'legacy_v3.sql').read_text(encoding='utf-8')); before=snapshot(conn); self.assertEqual(len(before[0]),37)
        RecipeRepository(db,self.log)
        with closing(sqlite3.connect(db)) as conn:
            self.assertEqual(snapshot(conn),before); self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(),[]); self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],10)
        backups=list(db.parent.glob('legacy.sqlite3.pre-v4-*.bak')); self.assertEqual(len(backups),1)
        with closing(sqlite3.connect(backups[0])) as conn: self.assertEqual(snapshot(conn),before); self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],3)
    def test_invalid_detected_kcal_not_positive(self):
        d=identify_recipe('Galletas\n-200 kcal\nIngredientes\nHarina: 200 g','ejemplo',MealType.DULCES); self.assertEqual(d.kcal,''); self.assertIsNone(reviewed_recipe(d).kcal)
    def test_note_only_does_not_rewrite_ingredients(self):
        d=self.draft(); rid=self.save(d); before=self.repo.get_recipe(rid); d.preparation='nuevo'; d.replace_preparation=True; self.save(d); self.assertEqual(self.repo.get_recipe(rid),before); self.assertEqual(self.repo.preparation_for(rid),'nuevo')
    def test_duplicate_excel_and_document_keeps_preparation(self):
        d=self.draft(); r=reviewed_recipe(d); no_note=replace(r,preparation=None); self.imp.apply(analyze_recipes(self.imp,[no_note,r])); rid=self.repo.find_recipe_id(r.meal_type,r.name_key); self.assertEqual(self.repo.preparation_for(rid),d.preparation)
    def test_migration_rollback_on_invalid_fk(self):
        db=Path(self.tmp.name)/'broken.sqlite3'
        with closing(sqlite3.connect(db)) as conn:
            conn.executescript((DATA/'legacy_v3.sql').read_text(encoding='utf-8')); conn.execute('UPDATE active_weekly_plan_slots SET recipe_id=999999 WHERE id=(SELECT MIN(id) FROM active_weekly_plan_slots)'); conn.commit(); before=conn.execute('SELECT * FROM recipes').fetchall()
        self.assertRaises(RuntimeError,RecipeRepository,db,self.log)
        with closing(sqlite3.connect(db)) as conn:
            self.assertEqual(conn.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],3); self.assertEqual(conn.execute('SELECT * FROM recipes').fetchall(),before); self.assertIsNone(conn.execute("SELECT 1 FROM sqlite_master WHERE name='recipe_notes'").fetchone())
    def test_excel_optional_dulces_and_blank_kcal(self):
        from zipfile import ZipFile, ZIP_DEFLATED
        from xml.etree import ElementTree as ET
        ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'; dest=Path(self.tmp.name)/'dulces.xlsx'
        with ZipFile(EXCEL) as old, ZipFile(dest,'w',ZIP_DEFLATED) as out:
            for f in old.namelist():
                content=old.read(f)
                if f=='xl/worksheets/sheet1.xml':
                    root=ET.fromstring(content); data=root.find(ns+'sheetData')
                    for rownum,values in ((3,{'L3':'DULCES'}),(4,{'L4':'Receta','M4':'Ingredientes','N4':'Kcal'}),(5,{'L5':'Galletas de prueba','M5':'Harina: 100 g','N5':'-'})):
                        row=next(r for r in data if r.get('r')==str(rownum))
                        for ref,text in values.items():
                            c=ET.SubElement(row,ns+'c',{'r':ref,'t':'inlineStr'}); ET.SubElement(ET.SubElement(c,ns+'is'),ns+'t').text=text
                    for c in root.iter(ns+'c'):
                        if c.get('r')=='F5': c.clear(); c.set('r','F5'); break
                    content=ET.tostring(root,encoding='utf-8')
                out.writestr(f,content)
        a=self.imp.analyze(str(dest)); self.assertFalse(a.has_errors,a.issues); self.assertEqual(a.detected_counts[MealType.DULCES],1); self.assertIsNone(next(r for r in a.recipes if r.meal_type==MealType.DULCES).kcal); self.assertTrue(any(r.meal_type==MealType.COMIDA and r.kcal is None for r in a.recipes)); self.imp.apply(a)
    def test_dulce_excluded_from_shopping(self):
        plans,_=self.plan(); d=self.draft(); d.ingredients.append(IngredientDraft('Solo para dulce','300','g')); rid=self.save(d)
        plan=plans.load_active(); requirements=ShoppingRequirementService(SQLiteShoppingIngredientRepository(self.db),PantryCatalog(),self.log).build(plan.slots)
        self.assertNotIn(rid,plan.recipe_counts()); self.assertNotIn('Solo para dulce',[r.display_name for r in requirements]); self.assertNotIn('Solo para dulce',[i.display_name for i in ShoppingListService().build(requirements,{}).items])
    def test_title_from_later_preparation_heading(self):
        d=identify_recipe('Ingredientes\nHarina: 200 g\nCómo hacer galletas\nMezclar.','prueba',MealType.DULCES); self.assertEqual(d.name,'Galletas'); self.assertEqual(d.preparation,'Mezclar.')
    def test_edit_legacy_unitless_ingredient(self):
        from app.models import Ingredient, Recipe
        from app.ingredient_parser import canonical_text
        name='Receta sin unidad'; key=canonical_text(name); ing=(Ingredient(1,'Ingrediente: 2','Ingrediente',Decimal(2),None,None),)
        r=Recipe(MealType.DULCES,name,key,None,ing,self.imp._fingerprint(MealType.DULCES,key,None,ing)); self.imp.apply(analyze_recipes(self.imp,[r])); rid=self.repo.find_recipe_id(MealType.DULCES,key)
        d=self.lib.draft_for(rid); d.preparation='nota'; self.lib.edit(rid,reviewed_recipe(d)); self.assertIsNone(self.repo.get_recipe(rid)[1][0]['unit_normalized']); self.assertEqual(self.repo.get_recipe(rid)[1][0]['quantity_value'],'2')
