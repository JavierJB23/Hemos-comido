"""Qt UI checks for grouping, traceability, stock review and layout."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from decimal import Decimal as D
from datetime import date
from PySide6.QtWidgets import QApplication,QLabel
from app.models import MealType
from app.recipe_extraction import RecipeDraft,IngredientDraft
from app.shopping_models import PantryEntry,RequirementKind
from test_block08_ui import ModalWatchdog
import test_ui

class CulinaryQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc10'])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp,self.w=test_ui.Block02UiTests().build_window();self.w.resize(1440,850);self.w.show();self.app.processEvents()
        for n,ings in [('A',[IngredientDraft('Pollo','2','filetes'),IngredientDraft('Carne picada pollo','250','g')]),('B',[IngredientDraft('Pollo','200','g'),IngredientDraft('Carne picada de pollo','500','g')])]:
            self.w.library_page.library_service.create(RecipeDraft('manual','🍗 '+n,'',MealType.SHARED,ings))
        self.w.planning_service.generate_and_persist(date(2027,1,1),42)
    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def test_grouped_requirements_approx_tooltip_and_purchase(self):
        self.w.show_pantry();self.w.pantry_page.ingredients_button.click();self.app.processEvents();page=self.w.pantry_page
        self.assertEqual(len(page.requirements),2);self.assertEqual(len(page.quantity_inputs),2)
        q=next(r for r in page.requirements if r.display_name=='Pollo');self.assertEqual(q.required_quantity,D(3220));self.assertTrue(q.approximate)
        labs=[x for x in page.findChildren(QLabel) if '≈' in x.text()];self.assertTrue(any('130' in x.toolTip() for x in labs))
        self.w.shopping_service.save_pantry([PantryEntry(q.key,q.kind,D(100),unit=q.unit)])
        self.w.show_shopping();self.app.processEvents();p=self.w.shopping_page
        self.assertTrue(any('≈' in x.text() for x in p.findChildren(QLabel)));self.assertTrue(p.export_snapshot['items'])
    def test_legacy_stock_review_keeps_values_visible(self):
        service=self.w.shopping_service;repo=service.pantry_service.repository
        repo.replace_for_plan([PantryEntry('ingredient:carne picada pollo:mass',RequirementKind.QUANTIFIED,D(100),unit='g'),PantryEntry('ingredient:carne picada de pollo:mass',RequirementKind.QUANTIFIED,D(200),unit='g')]);self.w.show_pantry();self.w.pantry_page.ingredients_button.click();self.app.processEvents();page=self.w.pantry_page
        edit=page.quantity_inputs['ingredient:carne picada de pollo:mass'];self.assertEqual(edit.placeholderText(),'Revisar');self.assertIn('100',edit.toolTip());self.assertIn('200',edit.toolTip())
        self.w.show_shopping();self.app.processEvents();self.assertIsNone(self.w.shopping_page.export_snapshot);self.assertIn('Revisa',self.w.shopping_page.transfer_status.text())
    def test_layout_and_no_reconstruction_on_unchanged_data(self):
        self.w.show_pantry();self.w.pantry_page.ingredients_button.click();page=self.w.pantry_page;self.app.processEvents();inputs=dict(page.quantity_inputs)
        self.assertFalse(page.sync_refresh());self.assertEqual(page.quantity_inputs,inputs)
        for size in [(1024,720),(1440,850)]:
            self.w.resize(*size);self.app.processEvents();self.assertTrue(page.scroll.widgetResizable());self.assertTrue(all(x.width()>0 for x in inputs.values()))
    def test_fix01_visual_group_preserves_independent_fields_and_qr(self):
        from PySide6.QtWidgets import QFrame
        service=self.w.library_page.library_service
        # Add an isolated active plan with two recipes sharing an unknown product.
        from app.planning_models import PlanSlot,WeeklyPlan
        from datetime import timedelta
        a=service.create(RecipeDraft('manual','Grupo A','',MealType.SHARED,[IngredientDraft('Producto desconocido especial','200','g'),IngredientDraft('Clara de huevo','630','g')]))
        b=service.create(RecipeDraft('manual','Grupo B','',MealType.SHARED,[IngredientDraft('Producto desconocido especial','2','piezas'),IngredientDraft('Claras de huevo','7','unidades')]))
        start=date(2027,2,1);slots=tuple(PlanSlot(i,start+timedelta(days=i),meal,rid,'Grupo') for i in range(7) for meal,rid in ((MealType.COMIDA,a),(MealType.CENA,b)))
        self.w.shopping_service.active_plan_repository.replace_active(WeeklyPlan(start,42,slots))
        self.w.show_pantry();self.w.pantry_page.ingredients_button.click();self.app.processEvents();page=self.w.pantry_page
        self.assertEqual(len([k for k in page.quantity_inputs if 'producto desconocido especial' in k]),2)
        self.assertTrue(page.findChildren(QFrame,'CulinaryIngredientGroup'))
        self.w.show_shopping();self.app.processEvents();p=self.w.shopping_page
        self.assertTrue(p.findChildren(QFrame,'CulinaryIngredientGroup'));self.assertEqual(sum(i['name']=='Producto desconocido especial' for i in p.export_snapshot['items']),2)
