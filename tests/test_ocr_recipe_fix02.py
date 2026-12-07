"""Regression from the real Windows/iPhone screenshot, plus generalized cases."""
from pathlib import Path
import unittest
from app.document_extraction import extract_text
from app.recipe_extraction import identify_recipe, reviewed_recipe
from app.models import MealType

DATA = Path(__file__).resolve().parents[1] / 'TEST_DATA' / 'block04a'
RAW = '''Receta ‘
Pollo a la plancha con patatas de
berenjena y queso
390kcal 45min Saciedad alta
Ingredientes
e Pechuga de pollo: 125 gramos
e Berenjena: lunidad (250 gramos)
e Aceite de oliva virgen extra: 5 ml
e Queso emmental: 40 gramos
e Orégano seco: Al gusto
e Ajoenpolvo: Algusto
e Pimentón en polvo: Al gusto
e Pimienta negra: Al gusto
e Salyodada: Al gusto
e Tomilloseco: Al gusto'''
EXPECTED = [('Pechuga de pollo','125','g'), ('Berenjena','1','unidad'),
            ('Aceite de oliva virgen extra','5','ml'), ('Queso emmental','40','g'),
            *[(name,'','al gusto') for name in ('Orégano seco','Ajo en polvo','Pimentón en polvo','Pimienta negra','Sal yodada','Tomillo seco')]]

class RealRecipeOCRTests(unittest.TestCase):
    def draft(self, raw):
        return identify_recipe(raw, 'captura.webp', MealType.COMIDA)
    def check_chicken(self, raw):
        d = self.draft(raw)
        self.assertEqual(d.name, 'Pollo a la plancha con patatas de berenjena y queso', ascii(raw))
        self.assertEqual(d.kcal, '390')
        self.assertEqual([(i.name,i.quantity,i.unit) for i in d.ingredients], EXPECTED, ascii(raw))
        self.assertEqual(d.preparation, '')
        self.assertEqual(d.source_text, raw)
        self.assertIn('250', d.ingredients[1].raw)
        self.assertEqual(len(reviewed_recipe(d).ingredients), 10)
        self.assertEqual(d.ingredients[4].quantity, '')
    def test_windows_transcription(self):
        self.check_chicken(RAW)
    def test_real_user_image_ocr(self):
        raw=extract_text(DATA/'pollo_captura_real.webp')
        print('OCR_FIX02_REAL=' + ascii(raw), flush=True)
        self.check_chicken(raw)
    def test_repeated_markers_unknown_and_qualitative(self):
        for marker in ('e','o'):
            with self.subTest(marker=marker):
                names=['Eneldo','Obleas','Ñame','Ingrediente desconocido','Edamame','Espárragos','Endivias','Orégano']
                raw='Sopa\nIngredientes\n'+'\n'.join(f'{marker} {n}: Algusto' for n in names)
                d=self.draft(raw)
                self.assertEqual([x.name for x in d.ingredients], names)
                self.assertEqual([x.unit for x in d.ingredients], ['al gusto']*len(names))
                self.assertTrue(all(x.quantity=='' for x in d.ingredients))
    def test_ambiguous_isolated_marker_preserved(self):
        for name in ('e Especie desconocida','o Eneldo'):
            raw=f'Sopa\nIngredientes\n{name}: Al gusto'
            d=self.draft(raw); self.assertEqual(d.ingredients[0].name,name)
            self.assertTrue(any('ambiguo' in w for w in d.warnings))
    def test_count_ocr_variants_and_equivalence(self):
        for count in ('lunidad','l unidad','1unidad','I unidad','1 unidad','1 unidades'):
            with self.subTest(count=count):
                raw=f'Sopa\nIngredientes\nBerenjena: {count} (250 gramos)'
                d=self.draft(raw); self.assertEqual([(x.name,x.quantity,x.unit) for x in d.ingredients],[('Berenjena','1','unidad')]); self.assertEqual(d.ingredients[0].raw,raw.splitlines()[-1])
    def test_repair_joined_vocabulary_not_arbitrary(self):
        rows=['Cebollaenpolvo: Al gusto','Romero seco: Algusto','Pimientablanca: 2 g','Pan sin-gluten: 20 g','Obleas: 2 unidades','Ñame: 0,5 kg','MarcaMixta: 3 g','Ala de pollo: 5 g']
        d=self.draft('Sopa\nIngredientes\n'+'\n'.join(rows))
        self.assertEqual([x.name for x in d.ingredients],['Cebolla en polvo','Romero seco','Pimienta blanca','Pan sin-gluten','Obleas','Ñame','MarcaMixta','Ala de pollo'])
        self.assertEqual([x.raw for x in d.ingredients],rows)
    def test_title_and_preparation_separate_joint_priority(self):
        raw='Receta »\nGuiso de\nverduras y lentejas\n450 kcal 40 min\nIngredientes individuales\nLentejas: 150 g\nJuntos, mejor ;)\nCantidades para dos\ne Lentejas: 300 g\ne Orégano: Algusto\nPreparación\nMezclar.\nCocer.'
        d=self.draft(raw); self.assertEqual(d.name,'Guiso de verduras y lentejas'); self.assertEqual(d.preparation,'Mezclar.\n\nCocer.'); self.assertEqual(d.source_text,raw)
        self.assertEqual([(x.name,x.quantity,x.unit) for x in d.ingredients],[('Lentejas','300','g'),('Orégano','','al gusto')]); self.assertEqual(d.kcal,'450')
    def test_title_does_not_absorb_unrelated_metadata(self):
        d=self.draft('Sopa de verduras\nTiempo de preparación: 25 minutos\nIngredientes\nPatatas: 2 unidades')
        self.assertEqual(d.name,'Sopa de verduras'); self.assertEqual(d.preparation,'')
    def test_no_doubling_when_only_individual_amounts(self):
        d=self.draft(RAW); self.assertEqual(d.ingredients[0].quantity,'125'); self.assertEqual(d.ingredients[1].quantity,'1')
    def test_qualitative_unicode_symbols(self):
        d=self.draft('Sopa\nIngredientes\n»¢ Orégano: Al gusto\n© Eneldo: Algusto')
        self.assertEqual([(x.name,x.quantity,x.unit) for x in d.ingredients],[('Orégano','','al gusto'),('Eneldo','','al gusto')])
