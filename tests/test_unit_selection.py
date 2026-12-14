"""Non-Qt checks for scoped aliases and the compact preview projection."""
import unittest
from decimal import Decimal as D
from app.culinary import context_identity, catalog, CATALOG_VERSION, CATALOG_SHA256
from app.unit_editing import compact_preview, preview, is_qualitative_option
from app.recipe_extraction import IngredientDraft, _ingredient
from app.peer_transport import catalog_token

class SelectionEngineTests(unittest.TestCase):
    def test_two_generic_chicken_aliases_only(self):
        records,index=catalog();self.assertEqual(len(records),655);self.assertEqual(len(index)-len(records),814)
        for name in ('Pollo','carne pollo','Carne de pollo'):
            self.assertEqual(context_identity(name)[0],'pollo')
            self.assertEqual(preview(IngredientDraft(name,'2','filete')).quantity,D(260))
        for name in ('Carne picada de pollo','Muslo de pollo','Contramuslo de pollo','Pechuga de pollo'):
            self.assertNotEqual(context_identity(name)[0],'pollo')
        self.assertEqual(CATALOG_VERSION,3);self.assertEqual(catalog_token(),f'3:{CATALOG_SHA256}')
    def test_compact_preview_keeps_real_values_and_tooltip(self):
        for name,q,unit,expected in [('Ternera','2','filete','≈ 300 g'),('carne pollo','2','filete','≈ 260 g'),('Costillas de cerdo','0,75','kg','750 g'),('Agua','1','L','1000 ml')]:
            row=IngredientDraft(name,q,unit);text,tip=compact_preview(row)
            self.assertEqual(text,expected);self.assertIn(expected,tip);self.assertEqual((row.name,row.quantity,row.unit),(name,q,unit))
        for row in (IngredientDraft('XYZ','2','montoncitos'),IngredientDraft('Sal','','al gusto'),IngredientDraft('XYZ','2',''),IngredientDraft('Arroz','0,','kg'),IngredientDraft()):
            self.assertEqual(compact_preview(row),('',''))
        row=_ingredient('2 filetes de pollo (300 g en total)');text,tip=compact_preview(row);self.assertEqual(text,'300 g');self.assertIn('peso explícito',tip)
        self.assertTrue(all(is_qualitative_option(u) for u in ('al gusto','opcional','cantidad necesaria','sin cantidad indicada')))
        self.assertFalse(any(is_qualitative_option(u) for u in ('g','kg','al gus','')))
