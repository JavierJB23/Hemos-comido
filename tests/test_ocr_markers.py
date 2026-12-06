import unittest
from pathlib import Path
from app.recipe_extraction import identify_recipe, reviewed_recipe
from app.document_extraction import extract_text
from app.models import MealType

DATA = Path(__file__).resolve().parents[1] / 'TEST_DATA' / 'block04a'

class OCRMarkerTests(unittest.TestCase):
    def draft(self, lines, source='captura.png'):
        return identify_recipe('Ensalada de prueba\n450 kcal\nCantidades para dos\n'+ '\n'.join(lines), source, MealType.COMIDA)

    def test_symbols_and_raw_preserved(self):
        lines=['• Pechuga de pollo: 300 gramos','· Calabacín: 2 unidades','- Tomate cherry: 150 gramos','* Garbanzos: 200 gramos']
        d=self.draft(lines)
        self.assertEqual([x.name for x in d.ingredients],['Pechuga de pollo','Calabacín','Tomate cherry','Garbanzos'])
        self.assertEqual([x.raw for x in d.ingredients],lines)
        self.assertEqual(d.kcal,'450'); self.assertEqual([x.quantity for x in d.ingredients],['300','2','150','200'])
        self.assertEqual([x.unit for x in d.ingredients],['g','unidad','g','g'])
        self.assertEqual([x.name for x in reviewed_recipe(d).ingredients],[x.name for x in d.ingredients])

    def test_isolated_ocr_e_and_o_with_list_evidence(self):
        d=self.draft(['e Pechuga de pollo: 300 gramos','e Calabacín: 2 unidades','o Tomate cherry: 150 gramos'])
        self.assertEqual([x.name for x in d.ingredients],['Pechuga de pollo','Calabacín','Tomate cherry'])

    def test_ambiguous_marker_and_non_ocr_preserved(self):
        self.assertEqual(self.draft(['o Tomate cherry: 150 g']).ingredients[0].name,'o Tomate cherry')
        self.assertEqual(self.draft(['e Pollo: 150 g'],'receta.txt').ingredients[0].name,'e Pollo')
        self.assertEqual(self.draft(['e Especie desconocida: 2 g']).ingredients[0].name,'e Especie desconocida')

    def test_legitimate_names_and_decimal(self):
        names=['Edamame','Espárragos verdes','Endivias','Aceite de oliva virgen extra','Pan sin-gluten']
        d=self.draft([n+': 0,5 kg' for n in names])
        self.assertEqual([x.name for x in d.ingredients],names)
        self.assertEqual([x.quantity for x in d.ingredients],['0.5']*5)

    def test_real_ocr_representative_bullet_image(self):
        p=DATA/'vinetas_ocr.png'; raw=extract_text(p); d=identify_recipe(raw,p.name,MealType.COMIDA)
        self.assertEqual([x.name for x in d.ingredients],['Pechuga de pollo','Calabacín','Tomate cherry','Garbanzos','Edamame','Espárragos verdes'])
        self.assertEqual([x.quantity for x in d.ingredients],['300','2','150','200','0.5','100'])
        self.assertEqual(d.kcal,'450'); self.assertEqual(d.source_text,raw)

    def test_negative_sign_not_treated_as_bullet(self):
        self.assertEqual(self.draft(['-200 g Patata']).ingredients[0].quantity,'')
