"""FIX02: editor presentation, real validator, SQLite and TCP integration."""
from decimal import Decimal as D
from pathlib import Path
from dataclasses import replace
from tempfile import TemporaryDirectory
import unittest
from app.culinary import UNITS, key, unit_spec, parse_measure, catalog
from app.unit_editing import all_options, options_for, matching_options, preview
from app.recipe_extraction import IngredientDraft, RecipeDraft, reviewed_ingredient, reviewed_recipe, _ingredient
from app.recipe_library_service import RecipeLibraryService
from app.models import MealType
from app.shopping_repository import SQLiteShoppingIngredientRepository
from app.shopping_service import ShoppingRequirementService, ShoppingListService
from app.shopping_models import PantryEntry
from app.pantry_catalog import PantryCatalog
from app.peer_sync import SyncStore
from app.peer_transport import Pairing, PeerEndpoint, set_pairing
from test_block07_sync import services, LOG
from test_shopping import slots, ing
from test_block10 import single, requirements

class UnitOptionsTests(unittest.TestCase):
    def test_every_engine_unit_has_one_visible_semantic_option(self):
        options=all_options();known=[o for o in options if key(o.value) in UNITS]
        self.assertEqual(len(known),len(set(UNITS.values())))
        self.assertEqual({a for o in known for a in o.aliases},set(UNITS))
        for o in known:
            with self.subTest(unit=o.value):
                self.assertEqual({unit_spec(a) for a in o.aliases},{unit_spec(o.value)})
                row=reviewed_ingredient(IngredientDraft('Producto desconocido','1',o.value),1,True,True)
                measure=parse_measure(row)
                self.assertEqual((measure.quantity,measure.dimension,measure.unit),(unit_spec(o.value).factor,unit_spec(o.value).dimension,unit_spec(o.value).base_unit))
                self.assertEqual(row.unit_raw,o.value)
    def test_distinct_scales(self):
        for u,q,base in [('g',1,'g'),('kg',1000,'g'),('mg','.001','g'),('ml',1,'ml'),('cl',10,'ml'),('dl',100,'ml'),('L',1000,'ml'),('libra','453.59237','g'),('onza de masa','28.349523125','g'),('cucharada',15,'ml'),('cucharadita',5,'ml'),('taza métrica',250,'ml'),('taza estadounidense',240,'ml'),('vaso',200,'ml'),('docena',12,'unidades'),('media docena',6,'unidades'),('onza',1,'onzas')]:
            with self.subTest(u=u):
                self.assertIn(u,[o.value for o in all_options()]);m=parse_measure(reviewed_ingredient(IngredientDraft('XYZ','1',u),1,True,True));self.assertEqual((m.quantity,m.unit),(D(q),base))
    def test_alias_search_and_context(self):
        for query,wanted in [('CUCH','cucharada'),('cuch','cucharadita'),('GR','g'),('br','brik'),('porciÓ','porción'),('cm³','ml'),('file','filete'),('cups','taza estadounidense'),('algusto','al gusto'),('c/n','cantidad necesaria')]:
            with self.subTest(query=query):self.assertIn(wanted,[o.value for o in matching_options('Ternera',query)])
        for n,u in [('Ternera','filete'),('Salmón','lomo'),('Arroz','puñado'),('Pan','rebanada'),('Clara de huevo','unidad'),('Cebolla','unidad pequeña')]:
            with self.subTest(n=n):
                opts=options_for(n);self.assertEqual(opts,options_for(n));self.assertTrue(next(o for o in opts if o.value==u).recommended)
                self.assertTrue(set(o.value for o in all_options())<=set(o.value for o in opts))
        self.assertNotIn('unidad pequeña',[o.value for o in options_for('Ingrediente XYZ')])
    def test_qualitative_unknown_and_zero(self):
        for u in ('al gusto','opcional','cantidad necesaria','sin cantidad indicada'):
            i=reviewed_ingredient(IngredientDraft('Sal','',u),1)
            self.assertIsNone(i.quantity);self.assertEqual(parse_measure(i).dimension,'qualitative')
            with self.assertRaisesRegex(ValueError,'borra la cantidad'):reviewed_ingredient(IngredientDraft('Sal','2',u),1,True,True)
        self.assertEqual(reviewed_ingredient(IngredientDraft('XYZ','0','g'),1).quantity,D(0))
        self.assertEqual(reviewed_ingredient(IngredientDraft('XYZ','2','🐾 montoncitos'),1).unit_raw,'🐾 montoncitos')
        self.assertIn('Sin equivalencia',preview(IngredientDraft('XYZ','2','montoncitos')).text)
        self.assertIsNone(preview(IngredientDraft('Arroz','0,','kg')).quantity)
    def test_real_preview(self):
        for n,q,u,total,unit,approx in [('Ternera','2','filete',300,'g',True),('Arroz','0,5','kg',500,'g',False),('Salsa de soja','2','cucharada',30,'ml',True),('Harina','2','cucharada',15,'g',True),('Miel','1','cucharada',21,'g',True),('Clara de huevo','7','unidad',231,'g',True),('Cebolla','1','unidad pequeña',100,'g',True),('Huevos','1','docena',12,'unidades',False)]:
            with self.subTest(n=n,u=u):
                row=IngredientDraft(n,q,u);p=preview(row);self.assertEqual((p.quantity,p.unit,p.approximate),(D(total),unit,approx));self.assertEqual((row.quantity,row.unit,row.raw),(q,u,''))
        row=_ingredient('2 filetes de pollo (300 g en total)');p=preview(row);self.assertEqual((p.quantity,p.unit,p.approximate),(D(300),'g',False));self.assertIn('explícito',p.text)
    def test_acceptance_calculations(self):
        cases=[('Ternera',2,'filete',300,'g',600,'g',True),('Carne picada de pollo',250,'g','.5','kg',750,'g',False),('Clara de huevo',7,'unidad',630,'g',861,'g',True),('Queso crema',50,'g',15,'ml',65,'g',True),('Harina',100,'g',3,'cucharada','122.5','g',True),('Miel',20,'g',1,'cucharada',41,'g',True),('Merluza',200,'g',2,'filete',520,'g',True),('Huevos',2,'unidad',3,'unidad',5,'unidades',False)]
        for n,a,u,b,v,total,target,approx in cases:
            with self.subTest(n=n):
                r=single(ing(1,n,a,u),ing(1,n,b,v));self.assertEqual((r.required_quantity,r.unit,r.approximate),(D(total),target,approx))
        self.assertEqual(single(ing(1,'Salsa de soja',2,'cucharada'),ing(1,'Salsa de soja',3,'cucharadita'),ing(1,'Salsa de soja',20,'ml')).required_quantity,D(65))
        self.assertEqual(len(requirements(ing(1,'XYZ',200,'g'),ing(1,'XYZ',2,'piezas'))),2)

class UnitPersistenceTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=Path(tmp.name)/'a.sqlite3';self.repo,self.plan,self.pantry,self.shop,self.generator=services(self.path);self.lib=RecipeLibraryService(self.repo)
    def create(self,name,rows):return self.lib.create(RecipeDraft('manual',name,'',MealType.SHARED,rows,preparation='<p>Texto</p>',preparation_format='html'))
    def test_real_ternera_stock_and_originals(self):
        a=self.create('Ternera A',[IngredientDraft('Ternera','2','filete')]);b=self.create('Ternera B',[IngredientDraft('Ternera','0,3','kg')])
        r=ShoppingRequirementService(SQLiteShoppingIngredientRepository(self.path),PantryCatalog()).build(slots([a,b]))[0]
        self.assertEqual((r.required_quantity,r.unit,r.approximate),(D(600),'g',True));buy=ShoppingListService().build((r,),{r.key:PantryEntry(r.key,r.kind,D(100),unit='g')}).items[0];self.assertEqual(buy.quantity,D(500))
        for rid,q,u in [(a,'2','filete'),(b,'0.3','kg')]:
            row=self.repo.get_recipe(rid)[1][0];self.assertEqual((row['quantity_value'],row['unit_raw']),(q,u))
    def test_metadata_only_roundtrip_and_explicit_invalidation(self):
        a=self.create('Pollo',[ _ingredient('2 filetes de pollo (300 g en total)'),IngredientDraft('Harina','0,5','kg'),IngredientDraft('XYZ','2','trocitos') ])
        before=self.repo.get_recipe(a)[1];d=self.lib.draft_for(a);d.name='Pollo nuevo';d.preparation='<p><b>Nueva</b></p>';self.lib.edit(a,reviewed_recipe(d));self.assertEqual(self.repo.get_recipe(a)[1],before)
        d=self.lib.draft_for(a);d.ingredients[0].quantity='3';self.lib.edit(a,reviewed_recipe(d));after=self.repo.get_recipe(a)[1]
        self.assertNotIn('300 g',after[0]['raw_text']);self.assertEqual(after[1:],before[1:]);self.assertEqual(preview(self.lib.draft_for(a).ingredients[0]).quantity,D(390))
    def test_legacy_normalized_preserved(self):
        # Excel legacy normalized plural can differ from review's normalized value.
        a=self.create('Antigua',[IngredientDraft('Pollo','2','filetes')]);from contextlib import closing;import sqlite3
        with closing(sqlite3.connect(self.path)) as c:c.execute("UPDATE recipe_ingredients SET unit_normalized='filete' WHERE recipe_id=?",(a,));c.commit()
        before=self.repo.get_recipe(a)[1];self.lib.edit(a,reviewed_recipe(self.lib.draft_for(a)));self.assertEqual(self.repo.get_recipe(a)[1],before)
    def test_two_real_peers_keep_custom_units_and_html(self):
        a=self.create('🍲 A',[IngredientDraft('Arroz','0,5','kg'),IngredientDraft('XYZ','2','montoncitos')]);bpath=self.path.with_name('b.sqlite3');rb,_,_,_,_=services(bpath);lb=RecipeLibraryService(rb)
        sa,sb=SyncStore(self.path),SyncStore(bpath);pair=Pairing.generate();set_pairing(sa,pair,creator=True);set_pairing(sb,pair);ea=PeerEndpoint(sa,pair,LOG,host='127.0.0.1',port=0,discovery=False);eb=PeerEndpoint(sb,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        for e in (ea,eb):e.start();self.addCleanup(e.close)
        def sync():
            for _ in range(3):sb.reconcile(eb.pull('127.0.0.1',ea.port));sa.reconcile(ea.pull('127.0.0.1',eb.port))
            self.assertEqual(sa.capture(),sb.capture())
        sync();rid=rb.find_recipe_id(MealType.SHARED,'🍲 a');self.assertIsNotNone(rid)
        ea.close();eb.close();d=self.lib.draft_for(a);d.ingredients[0].quantity='0,75';self.lib.edit(a,reviewed_recipe(d));lb.create(RecipeDraft('manual','🍳 B','',MealType.SHARED,[IngredientDraft('Ternera','2','filete')],preparation='<p><b>Nota</b></p>',preparation_format='html'));ea.start();eb.start();sync();r=rb.get_recipe(rid)[1];self.assertEqual((r[0]['quantity_value'],r[0]['unit_raw'],r[1]['unit_raw']),('0.75','kg','montoncitos'));self.assertEqual(rb.note_for(rid),self.repo.note_for(a))
