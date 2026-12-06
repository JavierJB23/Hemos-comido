from __future__ import annotations
import logging
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path
from dataclasses import replace

from app.document_extraction import extract_text, ExtractionError, _check
from app.recipe_extraction import identify_recipe, reviewed_recipe, analyze_recipes, extract_batch, quantity, IngredientDraft
from app.models import MealType
from app.repository import RecipeRepository
from app.import_service import ImportService
from app.planning_repository import SQLiteActiveWeeklyPlanRepository
from app.shopping_repository import SQLiteActivePlanPantryRepository
from app.shopping_models import PantryEntry, RequirementKind
from app.ingredient_parser import canonical_text
from test_persistence import make_plan

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'TEST_DATA'/'block04a'
EXCEL=ROOT/'TEST_DATA'/'recetas_aprobadas.xlsx'

class MultiformatTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'db.sqlite3'; self.log=logging.getLogger('test_multi'); self.log.addHandler(logging.NullHandler()) if not self.log.handlers else None
        self.repo=RecipeRepository(self.db,self.log); self.service=ImportService(self.repo,self.log)
    def draft(self,name='receta.txt'):
        return identify_recipe(extract_text(DATA/name),name,MealType.COMIDA)
    def check_document(self,name):
        d=self.draft(name)
        self.assertIn('alubias',d.name.lower()); self.assertEqual(d.kcal,'450')
        self.assertEqual(len(d.ingredients),6)
        self.assertEqual([(i.quantity,i.unit) for i in d.ingredients], [('300','g'),('120','g'),('200','g'),('16','unidad'),('25','ml'),('2','unidad')])
        self.assertFalse(d.approved)
        self.assertEqual(reviewed_recipe(d).kcal,Decimal('450'))
    def test_txt(self): self.check_document('receta.txt')
    def test_word(self): self.check_document('receta.docx')
    def test_pdf_text(self): self.check_document('receta_texto.pdf')
    def test_pdf_scanned(self): self.check_document('receta_escaneada.pdf')
    def test_png_ocr(self): self.check_document('receta.png')
    def test_jpg_ocr(self): self.check_document('receta.jpg')
    def test_webp_ocr(self): self.check_document('receta.webp')
    def test_double_joint_header(self):
        d=identify_recipe('Receta de prueba\n450 kcal\nIngredientes individuales\nPollo: 150 g\nJuntos, mejor ;)\nCantidades para dos\nPollo: 300 g\nIngredientes individuales\nPollo: 150 g','a',MealType.CENA)
        self.assertEqual([(x.name,x.quantity) for x in d.ingredients],[('Pollo','300')])
    def test_individual_quantities_not_summed(self):
        d=self.draft(); self.assertEqual([x.quantity for x in d.ingredients if x.name=='Pechuga de pollo'],['300'])
    def test_fraction_decimal_and_unit_aliases(self):
        d=identify_recipe('Salteado de patatas\n450 kcal\nIngredientes\nCebolla: 0.75 unidades\nPatatas: 1 1/2 unidades\nLeche: 0,5 litros\nAceite: 1/2 cucharada','a',MealType.CENA)
        r=reviewed_recipe(d); self.assertEqual([(i.quantity,i.unit_normalized) for i in r.ingredients],[(Decimal('.75'),'unidad'),(Decimal('1.5'),'unidad'),(Decimal('.5'),'l'),(Decimal('.5'),'cucharada')])
    def test_explicit_equivalent_not_sum(self):
        d=identify_recipe('Ensalada\n450 kcal\nIngredientes\nTomate cherry: 10 unidades (125 g)\nYogur proteico: 1 unidad (150 g)\nTomate: 2 unidades (250 g)','a',MealType.CENA)
        self.assertEqual([(x.quantity,x.unit) for x in d.ingredients],[('125','g'),('150','g'),('2','unidad')])
    def test_unknown_kcal_requires_review(self):
        d=identify_recipe('Sopa\nIngredientes\nZanahoria: 30 g','a',MealType.CENA)
        self.assertEqual(d.kcal,''); self.assertRaises(ValueError,reviewed_recipe,d)
    def test_ambiguous_kcal_requires_review(self):
        d=identify_recipe('Sopa\n450 kcal\n900 kcal\nIngredientes\nZanahoria: 30 g','a',MealType.CENA)
        self.assertEqual(d.kcal,''); self.assertRaises(ValueError,reviewed_recipe,d)
    def test_manual_type_and_corrections(self):
        d=identify_recipe('Sopa\n450 kcal\nIngredientes\nZanahoria: 30 g','a')
        self.assertRaises(ValueError,reviewed_recipe,d); d.meal_type=MealType.CENA; d.name='Sopa de zanahoria'; d.ingredients[0].quantity='35'; d.ingredients.append(IngredientDraft('Patata','2','unidades'))
        self.assertEqual(reviewed_recipe(d).ingredients[0].quantity,Decimal(35)); self.assertEqual(reviewed_recipe(d).meal_type,MealType.CENA)
    def test_unknown_amount_no_invention(self):
        d=identify_recipe('Sopa\n450 kcal\nIngredientes\nZanahoria: cantidad necesaria\nSal al gusto','a',MealType.CENA)
        self.assertEqual(len(d.ingredients),2); self.assertEqual(d.ingredients[0].quantity,''); self.assertRaises(ValueError,reviewed_recipe,d)
    def test_invalid_and_repeating_fraction(self):
        for q in ('-5','abc','NaN','1/3','1e9','1/0'):
            with self.subTest(q=q), self.assertRaises((ValueError,ArithmeticError)): quantity(q)
    def test_multiple_file_partial_failure(self):
        drafts,excel,errors=extract_batch([DATA/'receta.txt',DATA/'ilegible.txt',EXCEL,DATA/'receta.docx'],self.service,MealType.CENA)
        self.assertEqual((len(drafts),len(excel),len(errors)),(2,21,1)); self.assertEqual(drafts[0].meal_type,MealType.CENA)
        self.assertEqual(self.repo.list_recipes(MealType.COMIDA),[])
    def test_invalid_format_and_size(self):
        p=Path(self.tmp.name)/'fake.heic'; p.write_bytes(b'123')
        self.assertRaises(ExtractionError,_check,p)
        p=Path(self.tmp.name)/'big.txt'
        with p.open('wb') as f:f.truncate(26*1024*1024)
        self.assertRaises(ExtractionError,_check,p)
    def test_cancel_before_read(self):
        self.assertEqual(extract_batch([EXCEL],self.service,None,cancelled=lambda:True),([],[],[]))
    def test_final_confirmation_and_duplicate_prevention(self):
        r=reviewed_recipe(self.draft()); a=analyze_recipes(self.service,[r,r]); self.assertEqual(len(a.new_recipes),1); self.assertEqual(self.repo.list_recipes(MealType.COMIDA),[])
        self.service.apply(a); self.assertEqual(len(analyze_recipes(self.service,[r]).unchanged_recipes),1)
    def test_conflicting_versions_rejected(self):
        d=self.draft(); r=reviewed_recipe(d); d.kcal='451'; r2=reviewed_recipe(d); a=analyze_recipes(self.service,[r,r2]); self.assertTrue(a.has_errors); self.assertRaises(ValueError,self.service.apply,a)
    def test_existing_excel_regression(self):
        _,rs,err=extract_batch([EXCEL],self.service,None); self.assertFalse(err); a=analyze_recipes(self.service,rs); self.assertEqual(len(a.new_recipes),21); self.service.apply(a)
        self.assertEqual(len(analyze_recipes(self.service,rs).unchanged_recipes),21)
    def test_existing_36_recipes_plan_pantry_preserved(self):
        a=self.service.analyze(str(EXCEL)); self.service.apply(a)
        base=a.recipes[0]; extra=[]
        for kind,n in ((MealType.COMIDA,8),(MealType.CENA,7)):
            for i in range(n):
                name=f'Fixture adicional {kind.value} {i}'; key=canonical_text(name)
                extra.append(replace(base,meal_type=kind,name=name,name_key=key,fingerprint=ImportService._fingerprint(kind,key,base.kcal,base.ingredients)))
        self.service.apply(analyze_recipes(self.service,extra))
        c=[r['id'] for r in self.repo.list_recipes(MealType.COMIDA)]; d=[r['id'] for r in self.repo.list_recipes(MealType.CENA)]
        self.assertEqual((len(c),len(d)),(19,17))
        plans=SQLiteActiveWeeklyPlanRepository(self.db,self.log); plans.replace_active(make_plan(c,d,seed=123))
        stock=SQLiteActivePlanPantryRepository(self.db,self.log); stock.replace_for_plan([PantryEntry('fixture',RequirementKind.PANTRY,have=True)])
        def snapshot():
            with closing(sqlite3.connect(self.db)) as conn:
                return [conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in ('recipes','recipe_ingredients','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry','schema_migrations')]
        before=snapshot(); repo=RecipeRepository(self.db,self.log); service=ImportService(repo,self.log)
        _,rs,err=extract_batch([EXCEL],service,None); self.assertFalse(err); service.apply(analyze_recipes(service,rs)); self.assertEqual(snapshot(),before)
        service.apply(analyze_recipes(service,[reviewed_recipe(self.draft())])); after=snapshot(); self.assertEqual(after[2:],before[2:]); self.assertEqual(len(after[0]),37)
        self.assertEqual([row for row in after[0] if row[0] in c+d],before[0])

if __name__=='__main__': unittest.main()
