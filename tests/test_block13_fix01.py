"""FIX01: real SQLite, Qt mouse interactions, prior-schema migration and TCP."""
import os, sqlite3, tempfile, unittest, copy
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from contextlib import closing
from datetime import timedelta
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QInputDialog,QPushButton,QLabel
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from app.dialogs import QMessageBox
from app.repository import RecipeRepository
from app.recipe_library_service import RecipeLibraryService
from app.recipe_extraction import RecipeDraft,IngredientDraft
from app.freezer import last_expense
from app.planning_models import PERIOD_DAYS
from app.peer_sync import SyncStore
from app.peer_transport import Pairing,PeerEndpoint,set_pairing
import test_block13
from test_block12 import setup,services,START,C,N,LOG
from test_block08_ui import ModalWatchdog
import test_ui

class Fix01Core(unittest.TestCase):
    def setUp(self):
        self.fixture=test_block13.Block13();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.f=self.fixture
    def test_exact_lasagna_and_idempotence_over_two(self):
        f=self.f;rid=f.ids[2]
        f.svc.substitute_manual(START,C,rid)
        f.f.set_balance(rid,8);f.save({0:5});self.assertEqual(f.available(rid),3)
        self.assertNotIn('pasta',{x.display_name.lower() for x in f.shop.load_active_context()[1]})
        f.save({0:5});self.assertEqual(f.available(rid),3)
        f.save({0:0});f.f.set_balance(rid,10)
        for n,b in [(5,5),(5,5),(8,2),(3,7),(0,10),(10,0),(0,10)]:
            f.save({0:n});self.assertEqual(f.available(rid),b)
        with self.assertRaises(ValueError):f.save({0:11})
        self.assertEqual(f.available(rid),10)
        # Compare-and-set must refuse a stale editor's confirmation.
        f.f.set_balance(rid,9,expected=10)
        with self.assertRaises(ValueError):f.f.set_balance(rid,5,expected=10)
        self.assertEqual(f.available(rid),9)
    def test_v9_migration_preserves_data_and_actual_check(self):
        db=self.f.path.with_name('v9.db')
        repo,plans,stock,shop,svc,ids=setup(db)
        shop.freezer().set_balance(ids[0],8)
        old=plans.load_active();draft=replace(old,slots=(replace(old.slots[0],frozen_used=2),)+old.slots[1:])
        _,req,st=shop.draft_context(draft)
        from app.shopping_models import PantryEntry,RequirementKind
        from decimal import Decimal
        shop.save_draft(old,draft,[PantryEntry(r.key,r.kind,Decimal(0),unit=r.unit) for r in req if r.kind==RequirementKind.QUANTIFIED])
        old=plans.load_active();shop.set_ration(old,START,N,True)
        with closing(sqlite3.connect(db)) as c:
            c.execute("ALTER TABLE active_weekly_plan_slots DROP COLUMN ration_manual")
            ddl=c.execute("SELECT sql FROM sqlite_master WHERE name='active_weekly_plan_slots'").fetchone()[0]
            c.execute(ddl.replace('"active_weekly_plan_slots"','slots_v9').replace("typeof(frozen_used)='integer' AND frozen_used BETWEEN 0 AND 10","frozen_used BETWEEN 0 AND 2"))
            c.execute("INSERT INTO slots_v9 SELECT * FROM active_weekly_plan_slots")
            c.execute("DROP TABLE active_weekly_plan_slots")
            c.execute("ALTER TABLE slots_v9 RENAME TO active_weekly_plan_slots")
            c.execute("DELETE FROM schema_migrations WHERE version>=10")
            c.commit()
        with closing(sqlite3.connect(db)) as c:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],9)
            previous={t:c.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in ('recipes','recipe_ingredients','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry','freezer_inventory')}
            with self.assertRaises(sqlite3.IntegrityError):c.execute('UPDATE active_weekly_plan_slots SET frozen_used=5 WHERE day_index=0')
        repo,plans,stock,shop,svc=services(db)
        with closing(sqlite3.connect(db)) as c:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],11)
            for t,rows in previous.items():
                actual=c.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall()
                self.assertEqual(actual,[r+(0,) for r in rows] if t=='active_weekly_plan_slots' else rows)
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(),[])
            with self.assertRaises(sqlite3.IntegrityError):c.execute('UPDATE active_weekly_plan_slots SET frozen_used=11')
            with self.assertRaises(sqlite3.IntegrityError):c.execute('UPDATE active_weekly_plan_slots SET frozen_used=1.5')
        self.assertTrue(list(db.parent.glob('v9.db.pre-v10-*.bak')))
        self.assertEqual(shop.freezer().balances()[ids[0]],6)
        self.assertTrue(plans.load_active().slots[1].ration_stored)
    def test_tcp_over_two_synced_once_and_old_pairing_retained(self):
        f=self.f;db=f.path.with_name('other.db');rb,pb,_,sb,_=services(db)
        a,b=SyncStore(f.path),SyncStore(db)
        pair=Pairing.generate();set_pairing(a,pair,creator=True);set_pairing(b,Pairing.parse(pair.code()))
        ea,eb=PeerEndpoint(a,pair,LOG,host='127.0.0.1',port=0,discovery=False),PeerEndpoint(b,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        self.addCleanup(ea.close);self.addCleanup(eb.close);ea.start();eb.start()
        def sync():
            for _ in range(3):
                b.reconcile(eb.pull('127.0.0.1',ea.port));a.reconcile(ea.pull('127.0.0.1',eb.port))
            self.assertEqual(a.state(),b.state())
        f.f.set_balance(f.ids[0],10);sync()
        for n,expected in [(5,5),(5,5),(8,2),(3,7),(0,10),(10,0)]:
            f.save({0:n});sync()
            rid=pb.load_active().slots[0].recipe_id
            self.assertEqual(sb.freezer().balances()[rid],expected)
            self.assertEqual(pb.load_active().slots[0].frozen_used,n)
            sync();self.assertEqual(sb.freezer().balances()[rid],expected)

class Fix01Qt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc13fix01'])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp,self.w=test_ui.Block02UiTests().build_window()
        *_,self.ids=setup(self.w.repository.path)
        self.w.resize(1440,850);self.w.show();self.app.processEvents()
    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def click(self,widget):
        QTest.mouseClick(widget,Qt.MouseButton.LeftButton);self.app.processEvents()
    def capture(self,name):
        dest=os.environ.get('HC_SCREEN_DIR')
        if dest:self.w.grab().save(str(Path(dest)/name))
    def choose(self,combo,n,popup=False):
        self.click(combo);view=combo.view();QTest.qWait(350);self.app.processEvents()
        self.assertTrue(view.isVisible())
        idx=combo.model().index(n,0);view.scrollTo(idx);self.app.processEvents()
        if popup and os.environ.get('HC_SCREEN_DIR'):
            view.window().grab().save(str(Path(os.environ['HC_SCREEN_DIR'])/'FIX01_desplegable.png'))
        QTest.mouseMove(view.viewport(),view.visualRect(idx).center());QTest.qWait(30);QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=view.visualRect(idx).center());self.app.processEvents()
        self.assertEqual(combo.currentData(),n)
    def test_navigation_all_periods_and_unplanned(self):
        self.assertFalse(any('CONGELADO' in b.text() for b in self.w.home_page.findChildren(QPushButton)))
        self.capture('FIX01_inicio.png')
        for mode,days in PERIOD_DAYS.items():
            self.w.show_period(mode);self.app.processEvents();p=self.w.weekly_page
            self.assertTrue(p.freezer_button.isVisible())
            self.click(p.freezer_button);self.assertIs(self.w.stack.currentWidget(),self.w.freezer_page)
            self.click(self.w.freezer_page.back_button);self.assertEqual(p.period_type,mode)
            self.assertIs(self.w.stack.currentWidget(),p)
            # Plan for each mode and test the three buttons in ordered, non-overlapping geometry.
            plans=self.w.shopping_service.active_plan_repository;old=plans.load_active()
            a,b=old.slots[:2]
            slots=tuple(replace(s,day_index=i,slot_date=START+timedelta(days=i),ration_stored=False,frozen_used=0) for i in range(days) for s in (a,b))
            plans.replace_active(replace(old,period_type=mode,slots=slots))
            self.w.show_period(mode);self.app.processEvents()
            for width,height in ((1440,850),(1050,680),(660,420)):
                self.w.resize(width,height);self.app.processEvents()
                buttons=[p.pantry_button,p.freezer_button,p.shopping_button]
                self.assertTrue(all(b.isVisible() for b in buttons))
                self.assertTrue(buttons[0].geometry().right()<buttons[1].geometry().left()<buttons[2].geometry().left())
                self.assertTrue(all(p.future_actions_slot.rect().contains(b.geometry()) for b in buttons))
            self.w.resize(1440,850);self.app.processEvents()
            if mode=='weekly':self.capture('FIX01_plan.png')
    def test_berenjenas_normal_legacy_precommitted_real_clicks(self):
        w=self.w;shop=w.shopping_service;plans=shop.active_plan_repository
        rid=RecipeLibraryService(w.repository).create(RecipeDraft("manual","Berenjenas rellenas","",C,[IngredientDraft("Berenjena","200","g")]))
        w.planning_service.substitute_manual(START,C,rid)
        freezer=shop.freezer();w.show_weekly();self.app.processEvents();self.click(w.weekly_page.freezer_button);p=w.freezer_page
        p.search.setText('berenjenas');self.app.processEvents()
        self.assertEqual(p.table.rowCount(),1)
        def click_cell(col):QTest.mouseClick(p.table.viewport(),Qt.MouseButton.LeftButton,pos=p.table.visualItemRect(p.table.item(0,col)).center())
        click_cell(0);click_cell(2);self.app.processEvents()
        self.assertIsNone(self.app.activeModalWidget())
        self.guard.run(lambda:click_cell(1),QInputDialog,'HEMOS CONGELADO',lambda d:(d.setIntValue(3),d.accept()))
        self.assertEqual(p.table.item(0,1).text(),'3');self.capture('FIX01_congelado_antes.png')
        self.guard.run(lambda:click_cell(1),QInputDialog,'HEMOS CONGELADO',lambda d:(d.setIntValue(9),d.reject()))
        self.assertEqual(p.table.item(0,1).text(),'3')
        for mode in ('normal','legacy','committed'):
            if mode=='legacy':
                # Restore balance and set old SÍ, which is not a freezer commitment.
                old=plans.load_active()
                draft=replace(old,slots=(replace(old.slots[0],frozen_used=0),)+old.slots[1:])
                _,req,st=shop.draft_context(draft)
                from app.shopping_models import PantryEntry,RequirementKind
                from decimal import Decimal
                shop.save_draft(old,draft,[PantryEntry(r.key,r.kind,Decimal(0),unit=r.unit) for r in req if r.kind==RequirementKind.QUANTIFIED])
                shop.set_ration(plans.load_active(),START,C,True)
                self.assertEqual(freezer.balances()[rid],3)
            self.click(p.back_button);self.click(w.weekly_page.pantry_button);r=w.pantry_page
            combo=r.ration_inputs[(START,C)]
            self.assertEqual(combo.count(),11);self.assertEqual([combo.itemData(i) for i in range(11)],list(range(11)))
            self.assertFalse(combo.model().item(4).isEnabled())
            if mode=='legacy':self.assertEqual(combo.currentData(),2);self.assertEqual(plans.load_active().slots[0].frozen_used,0)
            if mode!='committed':self.choose(combo,2,popup=mode=='normal')
            self.capture('FIX01_raciones.png')
            self.click(r.ingredients_button)
            self.guard.run(lambda:self.click(r.save_button),QMessageBox,'HEMOS ALMACENADO',lambda d:d.button(QMessageBox.StandardButton.Ok).click())
            self.assertEqual(freezer.balances()[rid],1)
            self.assertEqual(plans.load_active().slots[0].frozen_used,2)
            self.assertFalse(plans.load_active().slots[0].ration_stored)
            self.assertNotIn('berenjena',{x.display_name.lower() for x in shop.build_active_shopping_list()[1].items})
            self.click(r.back_button);self.click(w.weekly_page.freezer_button)
            self.assertEqual(p.table.item(0,1).text(),'1')
            self.assertIn('2 raciones',p.table.item(0,2).text())
            self.assertEqual(last_expense(next(x[2] for x in freezer.inventory() if x[0]==rid)),(2,START.isoformat(),(START+timedelta(days=6)).isoformat()))
            self.assertEqual(services(w.repository.path)[3].freezer().balances()[rid],1)
            # Verify the real purchase page and its export, not only the calculation service.
            self.click(p.back_button);self.click(w.weekly_page.shopping_button)
            self.assertIs(w.stack.currentWidget(),w.shopping_page)
            self.assertFalse(any('berenjena' in l.text().lower() for l in w.shopping_page.rows_widget.findChildren(QLabel)))
            self.assertFalse(any('berenjena' in x['name'].lower() for x in w.shopping_page.export_snapshot['items']))
            # Close/recreate the actual MainWindow from the same DB with fresh services.
            db=w.repository.path;w.close();w.deleteLater();self.app.processEvents()
            from app.ui import MainWindow
            from app.import_service import ImportService
            repo,plans,_,shop,planning=services(db)
            w=MainWindow(repo,ImportService(repo,LOG),planning,shop,LOG);self.w=w
            w.resize(1440,850);w.show();w.show_weekly();self.app.processEvents()
            self.click(w.weekly_page.freezer_button);p=w.freezer_page
            freezer=shop.freezer();p.search.setText('berenjenas');self.app.processEvents()
            self.assertEqual(p.table.item(0,1).text(),'1')
        self.capture('FIX01_congelado_despues.png')

if __name__=='__main__':unittest.main()
