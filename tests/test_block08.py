"""Manual recipes use production v6 SQLite and real encrypted peer exchange."""
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import logging,sqlite3,tempfile,unittest
from app.models import MealType
from app.models import LIBRARY_TYPES
from app.recipe_extraction import RecipeDraft,IngredientDraft,reviewed_recipe
from app.recipe_library_service import RecipeLibraryService
from app.repository import RecipeRepository
from app.peer_sync import SyncStore
from app.peer_transport import Pairing,PeerEndpoint,set_pairing
from app.planning_repository import SQLiteRecipeCatalogRepository
from app.shopping_export import export_list
from app.shopping_qr import encode_single,qr_matrix
from app.shopping_models import PantryEntry,RequirementKind
import test_shopping_qr
from test_block07_sync import services
from test_block05 import START,C,D,S

LOG=logging.getLogger('hc08')

def draft(kind=C,name='Pollo casero'):
    return RecipeDraft('HEMOS REDACTADO',name,'',kind,[IngredientDraft('Pechuga de pollo','250','g'),IngredientDraft('Tomate cherry','14','unidad'),IngredientDraft('Aceite de oliva virgen extra','10','ml'),IngredientDraft('Orégano','—','al gusto'),IngredientDraft('Guarnición especial','opcional',''),IngredientDraft('Producto sin cantidad','','')],preparation='<p><b>Calentar</b> <span style="font-size:18pt">suavemente</span></p><ol><li>Mezclar</li></ol>',preparation_format='html')

class ManualRecipeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/'a.sqlite3'
        self.repo,self.plans,self.pantry,self.shop,self.planner=services(self.db);self.lib=RecipeLibraryService(self.repo)
    def test_create_all_categories_null_kcal_and_values(self):
        for k in LIBRARY_TYPES:
            rid=self.lib.create(draft(k));r,ings=self.repo.get_recipe(rid)
            self.assertEqual(r['meal_type'],k.value);self.assertIsNone(r['kcal']);self.assertEqual([x['quantity_value'] for x in ings],['250','14','10',None,None,None]);self.assertEqual([x['unit_normalized'] for x in ings],['g','unidad','ml','al gusto','opcional',None]);self.assertIn('opcional',ings[4]['raw_text']);self.assertIn('18pt',self.repo.note_for(rid).content)
        reopened=RecipeRepository(self.db,LOG);self.assertEqual(sum(len(reopened.list_recipes(k)) for k in LIBRARY_TYPES),3)
    def test_edit_round_trip_qualitative_and_empty(self):
        rid=self.lib.create(draft());original=self.repo.get_recipe(rid);note=self.repo.note_for(rid)
        d=self.lib.draft_for(rid);self.lib.edit(rid,reviewed_recipe(d));self.assertEqual([{k:v for k,v in x.items() if k!='id'} for x in self.repo.get_recipe(rid)[1]],[{k:v for k,v in x.items() if k!='id'} for x in original[1]]);self.assertEqual(self.repo.note_for(rid),note)
        d=self.lib.draft_for(rid);d.kcal='0';d.name='Pollo editado';d.ingredients.append(IngredientDraft('Nueces','12,5','g'));self.lib.edit(rid,reviewed_recipe(d));r,ings=self.repo.get_recipe(rid);self.assertEqual(r['name'],'Pollo editado');self.assertEqual(r['kcal'],0);self.assertEqual(ings[-1]['quantity_value'],'12.5');self.lib.delete(rid);self.assertIsNone(self.repo.get_recipe(rid));self.assertIsNone(self.repo.note_for(rid))
    def test_duplicate_never_overwrites(self):
        rid=self.lib.create(draft());before=self.repo.get_recipe(rid);d=draft(name=' POLLO   CASERO ');d.kcal='999';d.preparation='Sobrescribir'
        with self.assertRaises(ValueError):self.lib.create(d)
        self.assertEqual(self.repo.get_recipe(rid),before);self.assertNotIn('Sobrescribir',self.repo.note_for(rid).content)
    def test_invalid_no_partial_save_and_import_stays_strict(self):
        for d in (replace(draft(),name=' '),replace(draft(),meal_type=None),replace(draft(),kcal='abc'),replace(draft(),ingredients=[]),replace(draft(),ingredients=[IngredientDraft('','1','g')]),replace(draft(),ingredients=[IngredientDraft('Pollo','-2','g')]),replace(draft(),ingredients=[IngredientDraft('Pollo','NaN','g')])):
            with self.assertRaises(ValueError):self.lib.create(d)
        self.assertEqual(self.repo.list_recipes(C),[])
        with self.assertRaises(ValueError):reviewed_recipe(RecipeDraft('Importación','Importada','',C,[IngredientDraft('X','','')]))
    def test_atomic_note_failure_rolls_back_recipe(self):
        with closing(sqlite3.connect(self.db)) as db:db.execute("CREATE TRIGGER fail_note BEFORE INSERT ON recipe_notes BEGIN SELECT RAISE(ABORT,'fallo'); END");db.commit()
        with self.assertRaises(sqlite3.IntegrityError):self.lib.create(draft())
        self.assertEqual(self.repo.list_recipes(C),[])
    def test_generation_pantry_purchase_and_qr(self):
        rid=self.lib.create(draft());self.lib.create(draft(D,'Cena casera'));sweet=self.lib.create(draft(S,'Dulce casero'))
        for mode,days in [('weekly',7),('biweekly',14),('monthly',30)]:
            plan=self.planner.generate_and_persist(START,91,period_type=mode);self.assertEqual(plan.recipe_counts()[rid],days);self.assertNotIn(sweet,plan.recipe_counts())
            active,requirements,_=self.shop.load_active_context()
            chicken=next(r for r in requirements if r.display_name.casefold()=='pechuga de pollo')
            self.assertEqual(chicken.required_quantity,Decimal(500*days))
            self.shop.save_pantry([PantryEntry(chicken.key,RequirementKind.QUANTIFIED,Decimal(250),unit=chicken.unit)])
            active,shopping=self.shop.build_active_shopping_list();self.assertEqual(next(i for i in shopping.items if i.key==chicken.key).quantity,Decimal(500*days-250))
            payload=export_list(active,shopping);self.assertEqual(payload['period_type'],mode)
            code=encode_single(payload,[i.key for i in shopping.items]);self.assertEqual(test_shopping_qr.SingleQRTests().decode(code),payload);self.assertTrue(qr_matrix(code))
            self.assertTrue(any('Guarnición' in x['name'] and 'opcional' in x['detail'] for x in payload['items']))
        self.assertEqual(len(SQLiteRecipeCatalogRepository(self.db).list_catalog_recipes(C)),1)
    def test_real_tcp_manual_creation_and_edit_both_ways(self):
        other=Path(self.tmp.name)/'b.sqlite3';rb,*_=services(other);lb=RecipeLibraryService(rb)
        sa,sb=SyncStore(self.db),SyncStore(other);pair=Pairing.generate();set_pairing(sa,pair,creator=True);set_pairing(sb,pair)
        a=PeerEndpoint(sa,pair,LOG,host='127.0.0.1',port=0,discovery=False);b=PeerEndpoint(sb,pair,LOG,host='127.0.0.1',port=0,discovery=False);self.addCleanup(a.close);self.addCleanup(b.close);a.start();b.start()
        def sync():
            for _ in range(3):
                sb.reconcile(b.pull('127.0.0.1',a.port));sa.reconcile(a.pull('127.0.0.1',b.port))
            self.assertEqual(sa.capture(),sb.capture());self.assertEqual(sa.state(),sb.state())
        sync();rid=self.lib.create(draft());otherid=lb.create(draft(D,'Creada en B'));sync();br=rb.find_recipe_id(C,'pollo casero');self.assertIsNotNone(br);self.assertEqual(self.repo.note_for(rid),rb.note_for(br));self.assertIsNotNone(self.repo.find_recipe_id(D,'creada en b'))
        d=lb.draft_for(br);d.preparation='<p><u>Editada en B</u></p>';lb.edit(br,reviewed_recipe(d));sync();self.assertEqual(self.repo.note_for(rid),rb.note_for(br));self.assertIn('Editada en B',self.repo.note_for(rid).content)
        for path in (self.db,other):
            with closing(sqlite3.connect(path)) as db:self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
