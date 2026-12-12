"""FIX01 regression scenarios against actual shopping and pantry services."""
import unittest
from decimal import Decimal as D
from itertools import permutations
from app.culinary import catalog, context_identity, identity, parse_measure, convert, Measure
from app.shopping_service import ShoppingListService, reconcile_stock
from app.shopping_models import PantryEntry, RequirementKind
from test_shopping import ing
from test_block10 import requirements, single, parsed

class Fix01ConversionTests(unittest.TestCase):
    def test_screenshots(self):
        a=single(ing(1,'Claras de huevo',7,'unidades'),ing(1,'Clara de huevo',630,'g'))
        self.assertEqual((a.required_quantity,a.unit,a.approximate),(D(861),'g',True))
        b=single(ing(1,'Queso crema',50,'g'),ing(1,'Cream cheese',15,'ml'))
        self.assertEqual((b.required_quantity,b.unit,b.approximate),(D(65),'g',True));self.assertTrue(any('1:1' in x for x in b.conversion_details))
        self.assertEqual(ShoppingListService().build((a,),{a.key:PantryEntry(a.key,a.kind,D(300),unit='g')}).items[0].quantity,D(561))
    def test_fallback_bidirectional_and_exact(self):
        for name,a,ua,b,ub,out,u,ap in [('Queso crema',50,'g',15,'ml',65,'g',True),('Agua mineral',100,'ml',25,'g',125,'ml',True),('Ingrediente XYZ',200,'g','.1','l',300,'g',True),('Ingrediente XYZ',250,'g','.5','kg',750,'g',False)]:
            with self.subTest(name=name):
                r=single(ing(1,name,a,ua),ing(1,name,b,ub));self.assertEqual((r.required_quantity,r.unit,r.approximate),(D(out),u,ap))
    def test_fallback_is_not_weight_per_piece(self):
        rr=requirements(ing(1,'Ingrediente XYZ',200,'g'),ing(1,'Ingrediente XYZ',2,'piezas'),ing(1,'Ingrediente XYZ',None,'al gusto'))
        self.assertEqual({(r.required_quantity,r.unit) for r in rr if r.kind==RequirementKind.QUANTIFIED},{(D(200),'g'),(D(2),'unidades')});self.assertTrue(any(r.kind==RequirementKind.UNQUANTIFIED for r in rr))
    def test_specific_over_fallback(self):
        for n,q,u,total in [('Harina',3,'cucharadas','122.5'),('Miel',1,'cucharada','121'),('Queso rallado',1,'cucharada','111'),('Mantequilla',1,'cucharada','114')]:
            with self.subTest(n=n):self.assertEqual(single(ing(1,n,100,'g'),ing(1,n,q,u)).required_quantity,D(total))
        r=single(ing(1,'Aceite de oliva',92,'g'),ing(1,'Aceite de oliva',100,'ml'));self.assertEqual((r.required_quantity,r.unit),(D(200),'ml'))
    def test_contextual_cut_and_measure(self):
        cases=[('Merluza','Filetes de merluza','unidades',520),('Salmón','Lomo de salmón','unidades',500),('Ternera','Ternera','filetes',500),('Pechuga de pollo','Filete de pechuga de pollo','unidades',460),('Pechuga de pavo','Filete de pavo','unidades',440),('Lomo de cerdo','Filete de lomo de cerdo','unidades',400),('Ajo','Ajo','dientes',210),('Pan','Pan','rebanadas',260),('Yogur proteico','Yogur proteico','unidades',500),('Queso','Queso','lonchas',240),('Lechuga','Lechuga','hojas',224),('Merluza','Merluza','filetes',520)]
        for n,m,u,expected in cases:
            with self.subTest(n=n,m=m):self.assertEqual(single(ing(1,n,200,'g'),ing(1,m,2,u)).required_quantity,D(expected))
    def test_hands_and_sizes(self):
        for n,v in [('Arroz',35),('Lentejas',35),('Pasta de lentejas',35),('Espinacas',20),('Rúcula',15),('Nueces',25),('Semillas de chía',25)]:
            with self.subTest(n=n):self.assertEqual(single(ing(1,n,100,'g'),ing(1,n,2,'puñados')).required_quantity,D(100+2*v))
        self.assertEqual(single(ing(1,'Cebolla',100,'g'),ing(1,'Cebolla',1,'unidad pequeña')).required_quantity,D(200))
    def test_explicit_and_parser(self):
        for text,expected,u in [('2 filetes de pollo (300 g en total)',300,'g'),('2 yogures proteicos de 125 g cada uno',250,'g'),('1 taza de 200 ml de leche',200,'ml'),('3 latas de atún de 56 g escurridos cada una',168,'g'),('2 cucharadas rasas de harina',15,'g'),('2 cucharadas colmadas de harina',34,'g')]:
            with self.subTest(text=text):
                r=single(parsed(text));self.assertEqual((r.required_quantity,r.unit),(D(expected),u))
    def test_food_protection_actual_aggregation(self):
        for a,b in [('Clara de huevo','Huevos'),('Clara de huevo','Yema de huevo'),('Pechuga de pollo','Carne picada de pollo'),('Filete de merluza','Merluza entero'),('Merluza','Bacalao'),('Lentejas','Lentejas cocidas'),('Harina integral','Harina sin gluten'),('Queso crema','Queso de untar light'),('Salsa de soja','Salsa de soja dulce'),('Cebolla','Cebolla frita crujiente'),('AOVE','Aceite de oliva'),('Gamba','Gamba pelada')]:
            with self.subTest(a=a,b=b):self.assertEqual(len(requirements(ing(1,a,100,'g'),ing(1,b,100,'ml'))),2)
    def test_alias_morphology(self):
        for a,b in [('Clara de huevo','claras huevo'),('Pimiento rojo','pimientos rojos'),('Queso crema','queso de untar'),('Cebolla','cebolla en dados'),('Yogur proteico','yogures proteicos'),('Filete de merluza','filetes merluza'),('Salsa soja','salsa soya')]:
            with self.subTest(a=a,b=b):self.assertEqual(context_identity(a)[0],context_identity(b)[0])
    def test_permutation(self):
        entries=(ing(1,'Merluza',100,'g'),ing(1,'Filete de merluza',2,'unidades'),ing(1,'Merluza',30,'ml'))
        baseline=requirements(*entries)
        for order in permutations(entries):self.assertEqual(requirements(*order),baseline)
    def test_legacy_stock_alias_collision(self):
        r=single(ing(1,'Merluza',200,'g'),ing(1,'Merluza',2,'filetes'))
        old=PantryEntry('ingredient:filete de merluza:count',r.kind,D(1),unit='unidades');stock=reconcile_stock((r,),{old.key:old})
        self.assertEqual(stock[r.key].available_quantity,D(160));self.assertTrue(stock[r.key].approximate);self.assertEqual(stock[r.key].original_stock,(old,))
        other=PantryEntry(r.key,r.kind,D(50),unit='g');both=reconcile_stock((r,),{old.key:old,other.key:other});self.assertTrue(both[r.key].review_required)
        with self.assertRaisesRegex(ValueError,'Revisa'):ShoppingListService().build((r,),both)
    def test_stock_fallback_marks_purchase(self):
        r=single(ing(1,'Queso crema',200,'g'));old=PantryEntry('ingredient:queso crema:volume',r.kind,D(50),unit='ml');stock=reconcile_stock((r,),{old.key:old});buy=ShoppingListService().build((r,),stock).items[0]
        self.assertEqual(buy.quantity,D(150));self.assertTrue(buy.approximate);self.assertEqual(stock[r.key].original_stock,(old,))
    def test_whole_catalog_coverage(self):
        records,idx=catalog();self.assertEqual(len(records),655);self.assertGreaterEqual(len(idx)-len(records),800)
        self.assertGreaterEqual(sum(len(x['factors'])+int('density' in x) for x in records.values()),400)
        self.assertGreaterEqual(sum(bool(x['factors'] or x.get('density')) for x in records.values()),300)
    def test_each_factor_reachable(self):
        # Structural round-trip for every factor, complemented by independent numeric tests above.
        for i,r in catalog()[0].items():
            if r.get('context_identity'):continue
            for u,f in r['factors'].items():
                with self.subTest(i=i,u=u):
                    m=parse_measure(ing(1,r['name'],1,u));c=convert(m,f['target']);self.assertIsNotNone(c);self.assertEqual(c.quantity,D(f['factor']))
