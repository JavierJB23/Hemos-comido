"""Qt controls and real draft/save interaction, offscreen or native Qt."""
import os,unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QInputDialog
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from app.dialogs import QMessageBox
from test_block08_ui import ModalWatchdog
from test_block12 import setup,START,C,N
from datetime import timedelta
import test_ui

class Block13Ui(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc13'])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp,self.w=test_ui.Block02UiTests().build_window()
        *_,self.ids=setup(self.w.repository.path);self.w.resize(1440,850);self.w.show();self.app.processEvents()
    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def test_inventory_search_filter_and_integer_edit(self):
        self.w.show_weekly();self.w.weekly_page.freezer_button.click();p=self.w.freezer_page
        self.assertEqual(p.table.rowCount(),6)
        p.search.setText('fajitas');self.assertEqual(p.table.rowCount(),1);p.table.selectRow(0)
        def edit(dialog):
            self.assertEqual(dialog.intMinimum(),0);dialog.setIntValue(3);dialog.accept()
        self.guard.run(lambda:QTest.mouseClick(p.table.viewport(),Qt.MouseButton.LeftButton,pos=p.table.visualItemRect(p.table.item(0,1)).center()),QInputDialog,'HEMOS CONGELADO',edit)
        self.assertEqual(self.w.shopping_service.freezer().balances()[self.ids[0]],3)
        p.search.clear();p.positive.setChecked(True);self.assertEqual(p.table.rowCount(),1)
        self.assertEqual(p.table.item(0,1).text(),'3')
    def test_draft_limits_cancel_then_save(self):
        f=self.w.shopping_service.freezer();f.set_balance(self.ids[0],3)
        self.w.show_pantry();p=self.w.pantry_page
        p.ration_inputs[(START,C)].setCurrentIndex(2);p.ration_inputs[(START,C)].activated.emit(2)
        second=p.ration_inputs[(START+timedelta(days=1),C)]
        self.assertEqual([second.itemData(i) for i in range(second.count())],list(range(11)));self.assertEqual([i for i in range(second.count()) if second.model().item(i).isEnabled()],[0,1])
        second.setCurrentIndex(1);second.activated.emit(1);self.assertEqual(f.balances()[self.ids[0]],3)
        self.guard.run(p.back_button.click,QMessageBox,'HEMOS ALMACENADO',lambda d:d.button(QMessageBox.StandardButton.Yes).click())
        self.assertEqual(f.balances()[self.ids[0]],3)
        self.w.show_pantry();self.assertEqual(p.ration_inputs[(START,C)].currentText(),'2')
        p.ration_inputs[(START,C)].setCurrentIndex(2);p.ration_inputs[(START,C)].activated.emit(2);p.ingredients_button.click()
        self.guard.run(p.save_button.click,QMessageBox,'HEMOS ALMACENADO',lambda d:d.button(QMessageBox.StandardButton.Ok).click())
        self.assertEqual(f.balances()[self.ids[0]],0)
        p.rations_button.click();self.assertEqual(p.ration_inputs[(START,C)].currentText(),'2')
        p.ingredients_button.click()
        self.guard.run(p.save_button.click,QMessageBox,'HEMOS ALMACENADO',lambda d:d.button(QMessageBox.StandardButton.Ok).click())
        self.assertEqual(f.balances()[self.ids[0]],0)

if __name__=='__main__':unittest.main()
