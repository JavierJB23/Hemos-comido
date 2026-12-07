"""SQLite v4 compatibility, rich notes and independent autosave snapshots."""
import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from decimal import Decimal
from app.recipe_notes import RecipeNote, RecipeNotesService, PendingNotes, safe_html
from app.repository import RecipeRepository
from app.recipe_library_service import RecipeLibraryService
from app.recipe_extraction import identify_recipe, reviewed_recipe, analyze_recipes
from app.models import MealType
from app.import_service import ImportService
from app.planning_repository import SQLiteActiveWeeklyPlanRepository
from app.shopping_repository import SQLiteShoppingIngredientRepository, SQLiteActivePlanPantryRepository
from app.shopping_service import ShoppingRequirementService, PantryService, ShoppingListService, ShoppingApplicationService
from app.pantry_catalog import PantryCatalog
from app.shopping_models import PantryEntry, RequirementKind
from test_persistence import make_plan, FIXTURE

HTML='<p style="text-align:center"><span style="font-size:18pt;font-weight:700;font-style:italic;text-decoration:underline">Título ñ</span></p><ol><li>Preparar</li><li>Cocer a &lt; 180 °C.</li></ol><ul><li>Servir</li></ul><p style="-qt-block-indent:1">– Nota</p>'
PLAIN='Cocinar a < 180 °C.\n<b>literal</b>\nÑandú, 50%, 🥚'

class NotesPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'db.sqlite3'; self.log=logging.getLogger('notes-tests')
        self.repo=RecipeRepository(self.path,self.log); self.imp=ImportService(self.repo,self.log)
        self.imp.apply(self.imp.analyze(str(FIXTURE)))
        self.c=[r['id'] for r in self.repo.list_recipes(MealType.COMIDA)]
        self.d=[r['id'] for r in self.repo.list_recipes(MealType.CENA)]
        self.rid=self.c[0]; self.service=RecipeNotesService(self.repo)
    def rich(self): return RecipeNote(safe_html(HTML),'html')
    def insert_dulce(self):
        d=identify_recipe('Galletas\nIngredientes\nHarina: 200 g','prueba',MealType.DULCES)
        self.imp.apply(analyze_recipes(self.imp,[reviewed_recipe(d)])); return self.repo.list_recipes(MealType.DULCES)[0]['id']
    def sql(self,query,args=()):
        with closing(sqlite3.connect(self.path)) as conn: return conn.execute(query,args).fetchall()
    def test_existing_v4_no_schema_change_or_backup(self):
        self.service.save(self.rid,RecipeNote(PLAIN)); before=self.sql('SELECT * FROM schema_migrations'); old_tables=self.sql('SELECT name,sql FROM sqlite_master ORDER BY name')
        repo=RecipeRepository(self.path,self.log)
        self.assertEqual(repo.note_for(self.rid),RecipeNote(PLAIN)); self.assertEqual(before,self.sql('SELECT * FROM schema_migrations')); self.assertEqual(old_tables,self.sql('SELECT name,sql FROM sqlite_master ORDER BY name')); self.assertFalse(list(self.path.parent.glob('*.bak')))
    def test_legacy_plain_literal_and_special_chars(self):
        self.service.save(self.rid,RecipeNote(PLAIN)); self.assertEqual(self.service.load(self.rid),RecipeNote(PLAIN)); self.assertEqual(self.sql('SELECT content_format FROM recipe_notes WHERE recipe_id=?',(self.rid,)),[('plain',)])
    def test_rich_roundtrip_reopen(self):
        note=self.rich(); self.service.save(self.rid,note); reopened=RecipeRepository(self.path,self.log); self.assertEqual(reopened.note_for(self.rid),note)
        self.assertEqual(reopened.preparation_for(self.rid),note.content)
    def test_empty_note(self):
        self.service.save(self.rid,self.rich()); self.service.save(self.rid,RecipeNote()); self.assertEqual(self.service.load(self.rid),RecipeNote()); self.assertEqual(self.sql('SELECT content_format FROM recipe_notes WHERE recipe_id=?',(self.rid,)),[('plain',)])
    def test_isolation_all_three_categories(self):
        sweet=self.insert_dulce()
        for rid,value in ((self.rid,'A'),(self.d[0],'B'),(sweet,'C')): self.service.save(rid,RecipeNote(value))
        self.assertEqual([self.service.load(rid).content for rid in (self.rid,self.d[0],sweet)],['A','B','C'])
    def test_edit_only_kcal_preserves_exact_html(self):
        self.service.save(self.rid,self.rich()); lib=RecipeLibraryService(self.repo); draft=lib.draft_for(self.rid); self.assertEqual(draft.preparation_format,'html'); draft.kcal='512'; lib.edit(self.rid,reviewed_recipe(draft)); self.assertEqual(self.service.load(self.rid),self.rich()); self.assertEqual(self.repo.get_recipe(self.rid)[0]['kcal'],512)
    def test_edit_ingredients_preserves_exact_html(self):
        self.service.save(self.rid,self.rich()); lib=RecipeLibraryService(self.repo); draft=lib.draft_for(self.rid); draft.ingredients[0].quantity='312'; lib.edit(self.rid,reviewed_recipe(draft)); self.assertEqual(self.service.load(self.rid),self.rich()); self.assertEqual(self.repo.get_recipe(self.rid)[1][0]['quantity_value'],'312')
    def test_reimport_excel_preserves_exact_html(self):
        self.service.save(self.rid,self.rich()); self.imp.apply(self.imp.analyze(str(FIXTURE))); self.assertEqual(self.service.load(self.rid),self.rich())
    def test_updated_structured_import_without_notes_preserves_html(self):
        self.service.save(self.rid,self.rich()); draft=RecipeLibraryService(self.repo).draft_for(self.rid); draft.kcal='555'; r=replace(reviewed_recipe(draft),preparation=None,replace_preparation=False,preparation_format='plain'); self.imp.apply(analyze_recipes(self.imp,[r])); self.assertEqual(self.service.load(self.rid),self.rich()); self.assertEqual(self.repo.get_recipe(self.rid)[0]['kcal'],555)
    def test_reimport_conserve_or_replace_respects_decision(self):
        self.service.save(self.rid,self.rich()); draft=RecipeLibraryService(self.repo).draft_for(self.rid); r=replace(reviewed_recipe(draft),preparation='Otra nota',preparation_format='plain',replace_preparation=False)
        analysis=analyze_recipes(self.imp,[r]); self.assertEqual(len(analysis.unchanged_recipes),1); self.imp.apply(analysis); self.assertEqual(self.service.load(self.rid),self.rich()); r=replace(r,replace_preparation=True); analysis=analyze_recipes(self.imp,[r]); self.assertEqual(len(analysis.updated_recipes),1); self.imp.apply(analysis); self.assertEqual(self.service.load(self.rid),RecipeNote('Otra nota'))
    def test_notes_only_format_difference_is_detected(self):
        self.service.save(self.rid,RecipeNote('<b>literal</b>')); draft=RecipeLibraryService(self.repo).draft_for(self.rid); draft.preparation_format='html'; analysis=analyze_recipes(self.imp,[reviewed_recipe(draft)]); self.assertEqual(len(analysis.updated_recipes),1); self.imp.apply(analysis); self.assertEqual(self.service.load(self.rid).format,'html')
    def test_new_rich_import(self):
        draft=identify_recipe('Galletas\nIngredientes\nHarina: 200 g','prueba',MealType.DULCES); draft.preparation=self.rich().content; draft.preparation_format='html'; r=reviewed_recipe(draft); self.imp.apply(analyze_recipes(self.imp,[r])); rid=self.repo.find_recipe_id(r.meal_type,r.name_key); self.assertEqual(self.service.load(rid),self.rich())
    def test_delete_cascades_and_missing_id_cannot_be_recreated(self):
        self.service.save(self.rid,self.rich()); self.service.save(self.d[0],RecipeNote('otra')); self.repo.delete_recipe(self.rid); self.assertIsNone(self.repo.note_for(self.rid)); self.assertEqual(self.service.load(self.d[0]),RecipeNote('otra'))
        with self.assertRaises(sqlite3.IntegrityError): self.service.save(self.rid,RecipeNote('tarde'))
        self.assertIsNone(self.repo.note_for(self.rid))
    def test_notes_do_not_change_active_plan_pantry_or_structured_rows(self):
        planrepo=SQLiteActiveWeeklyPlanRepository(self.path,self.log); planrepo.replace_active(make_plan(self.c[:7],self.d[:7],seed=987))
        shopping=ShoppingApplicationService(planrepo,ShoppingRequirementService(SQLiteShoppingIngredientRepository(self.path),PantryCatalog(),self.log),PantryService(SQLiteActivePlanPantryRepository(self.path,self.log),self.log),ShoppingListService(),self.log)
        _,requirements,_=shopping.load_active_context(); item=next(r for r in requirements if r.kind==RequirementKind.QUANTIFIED); shopping.save_pantry([PantryEntry(item.key,item.kind,Decimal('1'),unit=item.unit)])
        tables=('recipes','recipe_ingredients','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry','schema_migrations'); before=[self.sql(f'SELECT * FROM {t} ORDER BY 1') for t in tables]; purchase=shopping.build_active_shopping_list()
        self.service.save(self.rid,RecipeNote('Añadir dos huevos y 500 gramos de pollo.'))
        self.assertEqual(before,[self.sql(f'SELECT * FROM {t} ORDER BY 1') for t in tables]); self.assertEqual(purchase,shopping.build_active_shopping_list())
    def test_pending_snapshots_never_cross_ids(self):
        pending=PendingNotes(self.service); pending.stage(self.rid,RecipeNote('A')); pending.stage(self.d[0],RecipeNote('B')); pending.stage(self.rid,RecipeNote('A final')); self.assertEqual(pending.flush(),{}); self.assertEqual(self.service.load(self.rid).content,'A final'); self.assertEqual(self.service.load(self.d[0]).content,'B')
    def test_failed_flush_retains_latest_draft_and_retry(self):
        pending=PendingNotes(self.service); pending.stage(self.rid,self.rich()); before=self.repo.note_for(self.rid)
        with patch.object(self.repo,'save_note',side_effect=sqlite3.OperationalError('disk full')):
            self.assertIn(self.rid,pending.flush()); self.assertEqual(pending.load(self.rid),self.rich()); self.assertEqual(self.repo.note_for(self.rid),before)
        pending.stage(self.rid,RecipeNote('último')); self.assertEqual(pending.flush(),{}); self.assertEqual(self.service.load(self.rid),RecipeNote('último'))
    def test_discard_pending_deleted_id(self):
        pending=PendingNotes(self.service); pending.stage(self.rid,RecipeNote('pendiente')); self.repo.delete_recipe(self.rid); pending.discard(self.rid); self.assertEqual(pending.flush(),{}); self.assertIsNone(self.repo.note_for(self.rid))
    def test_write_rollback(self):
        self.service.save(self.rid,self.rich())
        with self.assertRaises(RuntimeError):
            with self.repo.transaction() as conn:
                self.repo._write_note(conn,self.rid,RecipeNote('mal'),'now'); raise RuntimeError('abort')
        self.assertEqual(self.service.load(self.rid),self.rich())

class SafeNotesTests(unittest.TestCase):
    def test_html_roundtrip_is_idempotent_and_preserves_supported_features(self):
        clean=safe_html(HTML); self.assertEqual(safe_html(clean),clean)
        for term in ('font-size:18pt','font-weight:700','font-style:italic','text-decoration:underline','text-align:center','<ol>','<ul>','&lt; 180','-qt-block-indent:1','Título ñ'): self.assertIn(term,clean)
    def test_active_content_and_resources_removed(self):
        clean=safe_html('<head><style>body{background:url(http://bad)}</style></head><p onclick="alert(1)" style="font-family:Evil;background:url(file:///etc/passwd);font-weight:bold">Texto <a href="https://bad">enlace</a><img src="file:///x"><script>evil()</script><iframe src="https://bad">evil</iframe></p>')
        self.assertIn('Texto enlace',clean); self.assertIn('font-weight:bold',clean)
        for forbidden in ('http','file:','onclick','evil','<img','<script','<iframe','background','font-family'): self.assertNotIn(forbidden,clean)
    def test_clamp_sizes_and_no_external_styles(self):
        clean=safe_html('<span style="font-size:200pt;color:red;font-family:X">A</span><span style="font-size:2px">B</span>'); self.assertIn('font-size:28pt',clean); self.assertIn('font-size:10pt',clean); self.assertNotIn('color:',clean)
    def test_plain_not_sanitized_as_html(self):
        self.assertEqual(RecipeNote(PLAIN).content,PLAIN)
        with self.assertRaises(ValueError): RecipeNote('x','unknown')
