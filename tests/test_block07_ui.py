"""Real Qt controls and background TCP integration. Run in Windows CI."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import sqlite3,time,unittest
from contextlib import closing
from PySide6.QtWidgets import QApplication
from app.peer_sync import SyncStore
from app.peer_transport import Pairing,PeerEndpoint,set_pairing
from app.peer_sync_ui import SyncController
from app.ui import OLIVE
from test_block05 import synthetic,START,C,D
import test_ui

class PeerUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication(['hc07'])
    def window(self,seed=False):
        tmp,w=test_ui.Block02UiTests().build_window()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(self.close_window,w)
        if seed:
            w.repository.apply_import([synthetic(k,i) for k in (C,D) for i in range(10)],[])
            w.planning_service.generate_and_persist(START,91,period_type='monthly')
        w.resize(1440,850);w.show();self.app.processEvents()
        return w
    def close_window(self,w):
        if w.sync_controller:
            w.sync_controller.close();w.sync_controller.applying=False;w.stack.setEnabled(True)
        w.close();w.deleteLater();self.app.processEvents()
    def until(self,fn,timeout=15):
        limit=time.monotonic()+timeout
        while time.monotonic()<limit:
            self.app.processEvents()
            if fn():return
            time.sleep(.01)
        self.fail('La sincronización Qt no alcanzó el estado esperado')
    def attach(self,w,store):
        def factory(s,p,l):return PeerEndpoint(s,p,l,host='127.0.0.1',port=0,discovery=False)
        w.sync_controller=SyncController(w,store,endpoint_factory=factory)
        return w.sync_controller
    def pair(self):
        a,b=self.window(True),self.window()
        sa,sb=SyncStore(a.repository.path),SyncStore(b.repository.path);pair=Pairing.generate()
        set_pairing(sa,pair,creator=True);set_pairing(sb,pair)
        ca,cb=self.attach(a,sa),self.attach(b,sb)
        self.until(lambda:ca.endpoint is not None and cb.endpoint is not None)
        ca.endpoint.remember(sb.device(),'127.0.0.1',cb.endpoint.port)
        cb.endpoint.remember(sa.device(),'127.0.0.1',ca.endpoint.port)
        ca.next_sync=cb.next_sync=0
        self.until(lambda:ca._status==cb._status=='Sincronizado')
        return a,b,ca,cb
    def test_local_mode_does_not_create_sync_tables(self):
        w=self.window(True);c=self.attach(w,SyncStore(w.repository.path))
        self.assertEqual(c._status,'Modo local');self.assertIsNone(c.endpoint)
        with closing(sqlite3.connect(w.repository.path)) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='hc_sync_meta'").fetchone())
    def test_monthly_navigation_bold_selected_and_no_writes(self):
        w=self.window(True);w.show_period('monthly');p=w.weekly_page
        before=w.planning_service.load_active()
        self.assertTrue(p.page_label.font().bold());self.assertIn('font-weight:bold',p.page_label.styleSheet())
        for i in [1,2,4,0]:
            p.page_buttons[i].click();self.app.processEvents()
            self.assertEqual(p.page_index,i);self.assertEqual([x.isChecked() for x in p.page_buttons],[j==i for j in range(5)])
            self.assertIn('QPushButton:checked',p.page_buttons[i].styleSheet());self.assertIn('background:'+OLIVE,p.page_buttons[i].styleSheet())
            self.assertEqual(sum(not c.isHidden() for c in p.day_cards),2 if i==4 else 7)
        p.next_page.click();self.assertTrue(p.page_buttons[1].isChecked());p.prev_page.click();self.assertTrue(p.page_buttons[0].isChecked())
        self.assertEqual(w.planning_service.load_active(),before)
    def test_biweekly_and_weekly_navigation(self):
        w=self.window(True)
        w.planning_service.generate_and_persist(START,92,period_type='biweekly');w.show_period('biweekly');p=w.weekly_page
        p.next_page.click();self.app.processEvents();self.assertTrue(p.page_buttons[1].isChecked());self.assertTrue(p.page_label.font().bold());self.assertFalse(p.next_page.isEnabled())
        self.assertTrue(all(b.isHidden() for b in p.page_buttons[2:]))
        w.planning_service.generate_and_persist(START,93,period_type='weekly');w.show_period('weekly');self.app.processEvents();self.assertTrue(p.page_navigation.isHidden())
    def test_automatic_tcp_sync_refreshes_visible_plan_and_keeps_page(self):
        a,b,ca,cb=self.pair();a.show_period('monthly');b.show_period('monthly');b.weekly_page.page_buttons[2].click()
        a.weekly_page.page_buttons[2].click();a.weekly_page.day_cards[0].lock_buttons[C].click()
        self.until(lambda:b.weekly_page.day_cards[0].lock_buttons[C].isChecked() and ca._status==cb._status=='Sincronizado')
        self.assertEqual(b.weekly_page.page_index,2);self.assertEqual(b.weekly_page.lock_count.text(),'1 de 60 recetas bloqueadas')
        b.weekly_page.day_cards[1].lock_buttons[D].click()
        self.until(lambda:a.weekly_page.day_cards[1].lock_buttons[D].isChecked() and ca._status==cb._status=='Sincronizado')
        self.assertEqual(a.weekly_page.lock_count.text(),'2 de 60 recetas bloqueadas')
    def test_remote_updates_deferred_while_pantry_form_dirty(self):
        a,b,ca,cb=self.pair();b.show_pantry();p=b.pantry_page
        edit=next(iter(p.quantity_inputs.values()));edit.setText('3');self.assertTrue(p.sync_dirty)
        recipe=synthetic(C,99);a.repository.apply_import([recipe],[])
        self.until(lambda:cb.pending is not None)
        self.assertIsNone(b.repository.find_recipe_id(C,recipe.name_key));self.assertEqual(edit.text(),'3')
        b.show_home()
        self.until(lambda:b.repository.find_recipe_id(C,recipe.name_key) is not None and cb._status=='Sincronizado')
        self.assertTrue(b.stack.isEnabled())
