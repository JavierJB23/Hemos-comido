"""BLOCK10: actual conversion, legacy stock, persistent raw values and real TCP."""
from decimal import Decimal as D
from pathlib import Path
from contextlib import closing
from dataclasses import replace
from datetime import datetime,timezone
import json,sqlite3,tempfile,unittest,socket,threading
from app.culinary import catalog,identity,parse_measure,culinary_amount,unit_spec,convert,Measure
from app.shopping_service import ShoppingRequirementService,ShoppingListService,reconcile_stock
from app.shopping_models import PantryEntry,RequirementKind,SourceIngredient
from app.pantry_catalog import PantryCatalog
from app.recipe_extraction import _ingredient,reviewed_recipe,RecipeDraft,IngredientDraft
from app.recipe_library_service import RecipeLibraryService
from app.models import MealType
from app.peer_sync import SyncStore
from app.peer_transport import Pairing,PeerEndpoint,set_pairing,IncompatiblePeer
from app.shopping_export import export_list
from app.shopping_qr import encode_single,qr_matrix
from test_shopping import FakeIngredientRepo,ing,slots
from test_block07_sync import services,LOG
from test_block05 import START
from test_shopping_qr import SingleQRTests as QRDecoder

# Alias import as module rather than TestCase global for unittest discovery.
del QRDecoder

def requirements(*ingredients):
    return ShoppingRequirementService(FakeIngredientRepo({1:ingredients}),PantryCatalog()).build(slots([1]))

def single(*ingredients):
    result=requirements(*ingredients)
    if len(result)!=1:raise AssertionError(result)
    return result[0]

def parsed(raw):
    row=_ingredient(raw);r=reviewed_recipe(RecipeDraft('texto','Receta','',MealType.COMIDA,[row],allow_unitless=True,allow_unquantified=True)).ingredients[0]
    return SourceIngredient(1,r.name,r.raw_text,r.quantity,r.unit_raw,r.unit_normalized,r.parse_status)

class CulinaryTests(unittest.TestCase):
    def test_catalog_structure_and_coverage(self):
        records,index=catalog();self.assertGreaterEqual(len(records),300);self.assertEqual(set(index.values()),set(records));self.assertGreater(len(index),len(records))
    def test_aliases(self):
        for names in [('Carne picada de pollo','carne picada pollo','carne de pollo picada'),('Aceite de oliva virgen extra','AOVE','aceite oliva virgen extra'),('Salsa de soja','salsa soja','salsa de soya'),('Tomate','tomates','  TOMÁTE '),('Patata','patatas','papa'),('Champiñón laminado','champiñones laminados'),('Pechuga de pollo','pechuga pollo'),('Queso de cabra','queso cabra'),('Ajo en polvo','Ajoenpolvo'),('Sal yodada','Salyodada'),('Tomillo seco','Tomilloseco')]:
            with self.subTest(names=names):self.assertEqual(len({identity(n)[0] for n in names}),1)
    def test_no_false_equivalence(self):
        pairs=[('pollo','pavo'),('pollo','carne picada pollo'),('pechuga de pollo','muslo de pollo'),('merluza','bacalao'),('atún','atún en conserva'),('tomate','tomate frito'),('tomate','tomate seco'),('garbanzos secos','garbanzos cocidos'),('arroz','arroz cocido'),('pasta seca','pasta fresca'),('leche','leche sin lactosa'),('aceite de oliva','aceite de girasol'),('queso feta','queso emmental'),('harina de trigo','harina de avena'),('ajo','ajo en polvo'),('albahaca fresca','albahaca seca'),('mantequilla','margarina'),('salsa soja','salsa de soja dulce'),('harina de trigo','harina sin gluten'),('patata','patata baby'),('nata','patata'),('pavo','pato')]
        for a,b in pairs:
            with self.subTest(a=a,b=b):self.assertNotEqual(identity(a)[0],identity(b)[0]);self.assertEqual(len(requirements(ing(1,a,100,'g'),ing(1,b,100,'g'))),2)
    def test_exact_conversions(self):
        for a,ua,b,ub,expected,target in [(250,'g','.5','kg',750,'g'),('.25','kg',500,'g',750,'g'),(500,'ml','.5','L',1000,'ml'),(2,'cl',30,'ml',50,'ml'),(1000,'mg',2,'grs',3,'g'),(1,'dl',50,'cc',150,'ml'),(1,'docena',1,'media docena',18,'unidades')]:
            with self.subTest(a=a,ua=ua):
                r=single(ing(1,'Desconocido',a,ua),ing(1,'Desconocido',b,ub));self.assertEqual((r.required_quantity,r.unit,r.approximate),(D(expected),target,False))
    def test_meat_original_examples(self):
        a=single(ing(1,'Carne picada de pollo',250,'g'),ing(1,'Carne picada pollo',500,'g'));self.assertEqual((a.required_quantity,a.approximate),(D(750),False))
        b=single(ing(1,'Pollo',200,'g'),ing(1,'Pollo',2,'filetes'));self.assertEqual((b.required_quantity,b.unit,b.approximate),(D(460),'g',True));self.assertTrue(any('130' in x for x in b.conversion_details))
    def test_conventional(self):
        r=single(ing(1,'Salsa soja',2,'cdas'),ing(1,'Salsa de soya',3,'tsp'),ing(1,'Salsa de soja',20,'ml'));self.assertEqual((r.required_quantity,r.unit,r.approximate),(D(65),'ml',True))
        self.assertEqual(single(ing(1,'Aceite',20,'ml'),ing(1,'Aceite',2,'cucharadas')).required_quantity,D(50))
    def test_specific_densities(self):
        a=single(ing(1,'Harina',100,'g'),ing(1,'Harina',3,'cucharadas'));b=single(ing(1,'Miel',20,'g'),ing(1,'Miel',1,'cucharada'));self.assertEqual(a.required_quantity,D('122.5'));self.assertEqual(b.required_quantity,D(41));self.assertTrue(a.approximate and b.approximate)
    def test_handfuls(self):
        for n,q in [('Arroz',35),('Espinacas',20),('Rúcula',15),('Queso rallado',25)]:
            r=single(ing(1,n,100,'g'),ing(1,n,1,'puñado'));self.assertEqual(r.required_quantity,D(100+q));self.assertTrue(r.approximate)
    def test_count_preserved_and_sizes(self):
        self.assertEqual(single(ing(1,'Huevos',2,'ud'),ing(1,'Huevo',3,'unidades')).required_quantity,D(5))
        self.assertEqual(single(ing(1,'Cebolla',150,'g'),ing(1,'Cebollas',2,'unidades')).required_quantity,D(450))
        self.assertEqual(single(ing(1,'Patata',300,'g'),ing(1,'Patata mediana',2,'unidades')).required_quantity,D(640))
        self.assertEqual(single(ing(1,'Cebolla pequeña',1,'unidad'),ing(1,'Cebolla grande',1,'unidad')).required_quantity,D(370))
    def test_fractions_and_ranges(self):
        for raw,value in [('½','0.5'),('1½','1.5'),('1 1/2','1.5'),('1/3','0.333333333333'),('media','0.5'),('200-250','225'),('entre 100 y 150','125'),('una y media','1.5')]:
            with self.subTest(raw=raw):self.assertEqual(culinary_amount(raw)[0],D(value))
        self.assertTrue(parse_measure(parsed('Pollo: 200-250 g')).approximate)
        for bad in ('-1','1/0','nan','250-200','al gusto'):
            with self.assertRaises((ValueError,ArithmeticError)):culinary_amount(bad)
    def test_explicit_weights(self):
        for raw,value in [('2 filetes de pollo (300 g)',300),('2 filetes de pollo de 150 g cada uno',300),('1 berenjena (250 g)',250),('2 yogures de 125 g',250),('3 latas de atún de 56 g escurridos cada una',168),('1 bote de garbanzos cocidos de 400 g escurridos',400)]:
            with self.subTest(raw=raw):
                m=parse_measure(parsed(raw));self.assertEqual((m.quantity,m.unit,m.approximate),(D(value),'g',False))
    def test_unknown_and_incompatible_packages(self):
        r=requirements(ing(1,'Alimento desconocido',200,'g'),ing(1,'Alimento desconocido','.5','kg'),ing(1,'Alimento desconocido',2,'unidades'));self.assertEqual({(x.required_quantity,x.unit) for x in r},{(D(700),'g'),(D(2),'unidades')})
        m=parse_measure(ing(1,'Atún',2,'latas','Atún: 2 latas (80 g netos)'));self.assertEqual((m.identity,m.unit,m.quantity),('atun en conserva','latas',D(2)))
    def test_pantry_qualitative_not_infinite(self):
        req=requirements(ing(1,'Aceite',20,'ml'),ing(1,'Aceite',None,'al gusto'));q=next(r for r in req if r.kind==RequirementKind.QUANTIFIED);p=next(r for r in req if r.kind==RequirementKind.PANTRY)
        buy=ShoppingListService().build(req,{p.key:PantryEntry(p.key,p.kind,have=True)});self.assertEqual([(i.key,i.quantity) for i in buy.items],[(q.key,D(20))])
    def test_stock_alias_collision_no_sum(self):
        req=(single(ing(1,'carne picada pollo',250,'g'),ing(1,'carne picada de pollo',500,'g')),);r=req[0];old={k:PantryEntry(k,r.kind,D(v),unit='g') for k,v in [('ingredient:carne picada pollo:mass',100),('ingredient:carne picada de pollo:mass',200)]};stock=reconcile_stock(req,old);self.assertTrue(stock[r.key].review_required);self.assertEqual(len(stock[r.key].original_stock),2)
        with self.assertRaisesRegex(ValueError,'Revisa'):ShoppingListService().build(req,stock)
        self.assertEqual(ShoppingListService().build(req,{r.key:PantryEntry(r.key,r.kind,D(300),unit='g')}).items[0].quantity,D(450))
    def test_stock_compatible_unit_and_approximation(self):
        req=(single(ing(1,'Pollo',200,'g'),ing(1,'Pollo',2,'filetes')),);r=req[0];key='ingredient:pollo:unit:filetes';old={key:PantryEntry(key,r.kind,D(2),unit='filetes')};stock=reconcile_stock(req,old);self.assertEqual(stock[r.key].available_quantity,D(260));self.assertEqual(stock[r.key].original_stock[0],old[key]);buy=ShoppingListService().build(req,stock).items[0];self.assertEqual(buy.quantity,D(200));self.assertTrue(buy.approximate)
    def test_legacy_boolean_never_counts_as_quantity(self):
        req=(single(ing(1,'Aceite',20,'ml')),);old={'pantry:ACEITE':PantryEntry('pantry:ACEITE',RequirementKind.PANTRY,have=True)};stock=reconcile_stock(req,old);self.assertTrue(stock[req[0].key].review_required)
        with self.assertRaises(ValueError):ShoppingListService().build(req,stock)

class CulinaryIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.a=Path(self.tmp.name)/'a.sqlite3';self.b=Path(self.tmp.name)/'b.sqlite3';self.ra,self.pa,self.sta,self.sha,self.ga=services(self.a);self.la=RecipeLibraryService(self.ra)
        self.ids=[self.la.create(RecipeDraft('manual','🍗 '+name,'',MealType.SHARED,ingredients,preparation='<p>Texto</p>',preparation_format='html')) for name,ingredients in [('A',[IngredientDraft('Pollo','2','filetes'),IngredientDraft('Carne picada pollo','250','g'),IngredientDraft('Arroz','1/3','kg')]),('B',[IngredientDraft('Pollo','200','g'),IngredientDraft('Carne picada de pollo','500','g'),IngredientDraft('Salsa soja','2','cucharadas')])]]
    def test_persist_original_and_all_periods(self):
        rows=self.ra.get_recipe(self.ids[0])[1];self.assertEqual((rows[0]['quantity_value'],rows[0]['unit_raw']),('2','filetes'));self.assertIn('1/3',rows[2]['raw_text']);self.assertEqual(self.la.draft_for(self.ids[0]).ingredients[2].quantity,'1/3')
        for period,days in [('weekly',7),('biweekly',14),('monthly',30)]:
            p=self.ga.generate_and_persist(START,12,period_type=period);self.assertEqual(len(p.slots),days*2);_,reqs,_=self.sha.load_active_context();q=next(r for r in reqs if r.display_name=='Pollo');self.assertEqual(q.required_quantity,D(460*days));self.assertTrue(q.approximate)
            plan,buy=self.sha.build_active_shopping_list();export=export_list(plan,buy);code=encode_single(export,[i.key for i in buy.items]);from test_shopping_qr import SingleQRTests;self.assertEqual(SingleQRTests().decode(code),export);self.assertTrue(qr_matrix(code))
        self.assertEqual(self.ra.get_recipe(self.ids[0])[1],rows)
    def test_persist_legacy_collision_with_backup(self):
        self.ga.generate_and_persist(START,1);a,b='ingredient:carne picada pollo:mass','ingredient:carne picada de pollo:mass';self.sta.replace_for_plan([PantryEntry(a,RequirementKind.QUANTIFIED,D(100),unit='g'),PantryEntry(b,RequirementKind.QUANTIFIED,D(200),unit='g')]);_,req,stock=self.sha.load_active_context();self.assertTrue(stock[b].review_required)
        self.sha.save_pantry([PantryEntry(b,RequirementKind.QUANTIFIED,D(300),unit='g')]);self.assertEqual(self.sta.load_for_plan()[b].available_quantity,D(300));backup=list(self.a.parent.glob('*.block10-stock-*.sqlite3'));self.assertEqual(len(backup),1)
        with closing(sqlite3.connect(backup[0])) as c:self.assertEqual(c.execute('SELECT count(*) FROM active_plan_pantry').fetchone()[0],2);self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
    def test_tcp_same_catalog_and_purchase(self):
        self.ga.generate_and_persist(START,12,period_type='monthly');rb,pb,stb,shb,gb=services(self.b);sa,sb=SyncStore(self.a),SyncStore(self.b);pair=Pairing.generate();set_pairing(sa,pair,creator=True);set_pairing(sb,pair);ea=PeerEndpoint(sa,pair,LOG,host='127.0.0.1',port=0,discovery=False);eb=PeerEndpoint(sb,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        for e in (ea,eb):e.start();self.addCleanup(e.close)
        def sync():
            for _ in range(3):sb.reconcile(eb.pull('127.0.0.1',ea.port));sa.reconcile(ea.pull('127.0.0.1',eb.port))
            self.assertEqual(sa.capture(),sb.capture())
        def equal():
            stamp=datetime(2027,1,1,tzinfo=timezone.utc);self.assertEqual(export_list(*self.sha.build_active_shopping_list(),recipe_keys=sa.export_recipe_ids(),created_at=stamp),export_list(*shb.build_active_shopping_list(),recipe_keys=sb.export_recipe_ids(),created_at=stamp))
        sync();equal();d=self.la.draft_for(self.ids[0]);d.ingredients[0]=IngredientDraft('Pollo','3','filetes');self.la.edit(self.ids[0],reviewed_recipe(d));sync();equal();head=sa.capture();sync();self.assertEqual(sa.capture(),head)
        for db in (self.a,self.b):
            with closing(sqlite3.connect(db)) as c:self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok');self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
        # An old hello never receives credentials or a revision request.
        received=[]
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(3)
            def serve():
                with listener.accept()[0] as s:s.settimeout(3);s.sendall(b'HC7SYNC2'+bytes(32));received.append(s.recv(1))
            t=threading.Thread(target=serve);t.start()
            try:
                with self.assertRaises(IncompatiblePeer):ea.pull('127.0.0.1',listener.getsockname()[1])
            finally:t.join(4)
        self.assertEqual(received,[b'']);self.assertFalse(t.is_alive())
