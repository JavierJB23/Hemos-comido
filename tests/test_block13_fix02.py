"""FIX02 acceptance: real Qt clicks and SQLite ledger, real loopback TCP."""
import os, json, sqlite3, tempfile, unittest
from contextlib import closing
from datetime import timedelta
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QInputDialog,QLabel
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from app.dialogs import QMessageBox
from app.ui import MainWindow,ManualPlanDialog
from app.import_service import ImportService
from app.recipe_library_service import RecipeLibraryService
from app.recipe_extraction import RecipeDraft,IngredientDraft
from app.models import MealType
from app.freezer import propose,last_expense
from app.mobile_snapshot import capture
from app.mobile_compact import project,encode
from app.shopping_models import PantryEntry,RequirementKind
from app.repository import RecipeRepository
from app.peer_sync import SyncStore
from app.peer_transport import Pairing,PeerEndpoint,set_pairing
from test_block08_ui import ModalWatchdog
from test_block12 import setup,services,START,C,N,LOG,STAMP,ORIGIN
import test_ui

def entries(req):
    return [PantryEntry(r.key,r.kind,D(0) if r.kind==RequirementKind.QUANTIFIED else None,unit=r.unit)
            for r in req if r.kind!=RequirementKind.UNQUANTIFIED]

def save(shop,old,draft):
    _,req,st=shop.draft_context(draft)
    shop.save_draft(old,draft,entries(req),(draft.period_key,req,st))

def fixture(repo,plans,ids,assignments):
    old=plans.load_active()
    slots=tuple(replace(s,recipe_id=(rid:=assignments.get((s.day_index,s.meal_type),ids[4] if s.meal_type==C else ids[3])),
                        recipe_name=repo.get_recipe(rid)[0]['name'])
                for s in old.slots)
    plans.replace_active(replace(old,slots=slots))

def recipe(repo,name,ingredient):
    return RecipeLibraryService(repo).create(RecipeDraft("manual",name,"",MealType.SHARED,[IngredientDraft(ingredient,"200","g")]))

class Fix02Qt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication(['hc13fix02'])
    def setUp(self):
        self.guard=ModalWatchdog();self.addCleanup(self.guard.close)
        self.tmp,self.w=test_ui.Block02UiTests().build_window()
        *_,self.ids=setup(self.w.repository.path)
        self.repo=self.w.repository;self.shop=self.w.shopping_service;self.plans=self.shop.active_plan_repository
        self.curry=recipe(self.repo,"Pollo al curry","Arroz")
        self.cous=recipe(self.repo,"Cous cous","Cuscús")
        self.f=self.shop.freezer()
        self.w.resize(1440,850);self.w.show();self.app.processEvents()
    def tearDown(self):
        self.w.close();self.w.deleteLater();self.app.processEvents();self.tmp.cleanup()
    def click(self,widget):
        QTest.mouseClick(widget,Qt.MouseButton.LeftButton);self.app.processEvents()
    def cap(self,name):
        dest=os.environ.get('HC_SCREEN_DIR')
        if dest:
            QTest.qWait(180);self.app.processEvents()
            self.assertTrue(self.w.grab().save(str(Path(dest)/(name+'.png'))))
    def menu(self,assign):
        fixture(self.repo,self.plans,self.ids,assign);self.w.show_weekly();self.app.processEvents()
    def stock(self,name,n):
        self.w.show_weekly();self.app.processEvents();self.click(self.w.weekly_page.freezer_button);p=self.w.freezer_page
        p.search.setText(name);self.app.processEvents();self.assertEqual(p.table.rowCount(),1)
        self.guard.run(lambda:QTest.mouseClick(p.table.viewport(),Qt.MouseButton.LeftButton,pos=p.table.visualItemRect(p.table.item(0,1)).center()),QInputDialog,'HEMOS CONGELADO',lambda d:(d.setIntValue(n),d.accept()))
        self.assertEqual(p.table.item(0,1).text(),str(n))
        self.click(p.back_button)
    def freezer_verify(self,name,n,spent=None,photo=None):
        self.w.show_weekly();self.app.processEvents();self.click(self.w.weekly_page.freezer_button);p=self.w.freezer_page
        p.search.setText(name);self.app.processEvents()
        self.assertEqual(p.table.rowCount(),1);self.assertEqual(p.table.item(0,1).text(),str(n))
        if spent is not None:self.assertIn(f'{spent} raciones',p.table.item(0,2).text())
        if photo:self.cap(photo)
        self.click(p.back_button)
    def open_rations(self):
        self.w.show_weekly();self.app.processEvents();self.click(self.w.weekly_page.pantry_button)
        self.assertEqual(self.w.pantry_page.step,'rations')
        return self.w.pantry_page
    def check(self,p,day,meal,stock,used):
        k=(START+timedelta(days=day),meal)
        self.assertEqual(p._frozen_labels[k].text(),str(stock));self.assertEqual(p.ration_inputs[k].currentData(),used)
        self.assertEqual([p.ration_inputs[k].itemData(i) for i in range(11)],list(range(11)))
    def commit(self,p):
        self.click(p.ingredients_button)
        self.guard.run(lambda:self.click(p.save_button),QMessageBox,'HEMOS ALMACENADO',lambda d:d.button(QMessageBox.StandardButton.Ok).click())
        self.assertFalse(p.sync_dirty)
    def choose(self,p,day,meal,n):
        combo=p.ration_inputs[START+timedelta(days=day),meal]
        self.click(combo);view=combo.view();QTest.qWait(350);self.app.processEvents()
        self.assertTrue(view.isVisible());idx=combo.model().index(n,0);view.scrollTo(idx);self.app.processEvents()
        QTest.mouseMove(view.viewport(),view.visualRect(idx).center());QTest.qWait(30)
        QTest.mouseClick(view.viewport(),Qt.MouseButton.LeftButton,pos=view.visualRect(idx).center());self.app.processEvents()
        self.assertEqual(combo.currentData(),n)
    def change(self,day,meal,name):
        self.w.show_weekly();self.app.processEvents();card=self.w.weekly_page.day_cards[day]
        def confirm(d):
            d.search.setText(name);self.assertEqual(d.table.rowCount(),1);d.table.selectRow(0);d.confirm.click()
        self.guard.run(lambda:self.click(card.manual_buttons[meal]),ManualPlanDialog,'EDITAR MENÚ',confirm)
    def snapshot(self,label):
        p=capture(self.repo.path,source_id=ORIGIN,captured_at=STAMP)
        dest=os.environ.get('HC_SCREEN_DIR')
        if dest:
            w=project(p);frame=encode(w)
            import qrcode
            qrcode.make(frame).save(str(Path(dest)/(label+'.qr.png')))
            Path(dest,label+'.json').write_text(json.dumps(dict(packet=p,frame=frame,wire=w),ensure_ascii=False),encoding='utf-8')
        return p
    def test_A_two_recipes_save_without_selecting(self):
        self.menu({(0,C):self.cous,(1,N):self.ids[0]})
        self.stock('cous cous',8);self.stock('fajitas',8)
        self.freezer_verify('cous cous',8,photo='A1_cous_antes')
        p=self.open_rations();self.check(p,0,C,8,2);self.check(p,1,N,8,2)
        self.cap('A2_dos_propuestas');self.assertEqual(self.f.balances()[self.cous],8)
        self.assertEqual(self.snapshot('A_antes')['plan']['rations_v4'],'0'*14)
        self.commit(p)
        for rid in (self.cous,self.ids[0]):
            self.assertEqual(self.f.balances()[rid],6)
            data=next(x[2] for x in self.f.inventory() if x[0]==rid)
            self.assertEqual(last_expense(data),(2,START.isoformat(),(START+timedelta(days=6)).isoformat()))
        self.assertEqual(self.snapshot('A_despues')['plan']['rations_v4'],'2002'+'0'*10)
        self.click(p.back_button);self.freezer_verify('cous cous',6,2,'A3_cous_despues')
        self.freezer_verify('fajitas',6,2,'A4_fajitas_despues')
        self.assertNotIn('cuscús',{x.display_name.lower() for x in self.shop.build_active_shopping_list()[1].items})
    def test_B_C_new_appearances_and_repeated_save(self):
        self.menu({(0,C):self.curry});self.stock('pollo al curry',7)
        p=self.open_rations();self.check(p,0,C,7,2);self.cap('B1_una_aparicion')
        # No commitment yet; two real manual edits from the planning screen.
        self.click(p.back_button)
        self.change(1,N,'pollo al curry');self.change(2,C,'pollo al curry')
        self.cap('B2_menu_modificado')
        p=self.open_rations()
        for day,meal in ((0,C),(1,N),(2,C)):self.check(p,day,meal,7,2)
        self.cap('B3_tres_propuestas');self.assertEqual(self.f.balances()[self.curry],7)
        self.commit(p);self.assertEqual(self.f.balances()[self.curry],1)
        self.snapshot('B_despues')
        data=next(x[2] for x in self.f.inventory() if x[0]==self.curry)
        self.guard.run(lambda:self.click(p.save_button),QMessageBox,'HEMOS ALMACENADO',lambda d:d.button(QMessageBox.StandardButton.Ok).click())
        self.assertEqual(next(x[2] for x in self.f.inventory() if x[0]==self.curry),data)
        self.click(p.back_button);self.freezer_verify('pollo al curry',1,6,'B4_gasto_seis')
        p=self.open_rations()
        for day,meal in ((0,C),(1,N),(2,C)):self.check(p,day,meal,1,2)
        self.commit(p);self.assertEqual(self.f.balances()[self.curry],1)
    def test_D_insufficient_2_2_1_and_half_purchase(self):
        self.menu({(0,C):self.curry,(1,N):self.curry,(2,C):self.curry});self.stock('pollo al curry',5)
        p=self.open_rations()
        for day,meal,n in ((0,C,2),(1,N,2),(2,C,1)):self.check(p,day,meal,5,n)
        self.cap('D1_reparto_2_2_1');self.commit(p)
        self.assertEqual(self.f.balances()[self.curry],0)
        buy={r.display_name.lower():r.quantity for r in self.shop.build_active_shopping_list()[1].items}
        self.assertEqual(buy['arroz'],D(100));self.snapshot('D_despues')
        self.click(p.back_button);self.freezer_verify('pollo al curry',0,5,'D2_saldo_cero')
        self.click(self.w.weekly_page.shopping_button);self.cap('D3_compra_media_receta')
    def test_E_manual_zero_survives_restart(self):
        self.menu({(0,C):self.ids[2]});self.stock('lasaña',8)
        p=self.open_rations();self.check(p,0,C,8,2);self.choose(p,0,C,0)
        self.cap('E1_cero_manual');self.commit(p);self.assertEqual(self.f.balances()[self.ids[2]],8)
        self.assertTrue(self.plans.load_active().slots[0].ration_manual)
        self.assertEqual({i.display_name.lower():i.quantity for i in self.shop.build_active_shopping_list()[1].items}['pasta'],D(120))
        self.snapshot('E_despues')
        db=self.repo.path;self.w.close();self.w.deleteLater();self.app.processEvents()
        self.repo,self.plans,_,self.shop,planning=services(db);self.f=self.shop.freezer()
        self.w=MainWindow(self.repo,ImportService(self.repo,LOG),planning,self.shop,LOG)
        self.w.resize(1440,850);self.w.show();self.app.processEvents()
        p=self.open_rations();self.check(p,0,C,8,0);self.cap('E2_cero_reinicio')
    def test_F_legacy_yes_without_selection(self):
        self.menu({(0,C):self.cous});self.stock('cous cous',8)
        self.shop.set_ration(self.plans.load_active(),START,C,True)
        p=self.open_rations();self.check(p,0,C,8,2);self.assertTrue(self.plans.load_active().slots[0].ration_stored)
        self.cap('F1_si_migrado');self.commit(p)
        s=self.plans.load_active().slots[0]
        self.assertEqual(s.frozen_used,2);self.assertFalse(s.ration_stored);self.assertEqual(self.f.balances()[self.cous],6)
        self.click(p.back_button);self.freezer_verify('cous cous',6,2,'F2_gasto')
    def test_G_stock_change_after_initial_zero(self):
        self.menu({(0,C):self.curry});p=self.open_rations();self.check(p,0,C,0,0)
        self.cap('G1_sin_stock');self.click(p.back_button)
        self.stock('pollo al curry',3);p=self.open_rations();self.check(p,0,C,3,2)
        self.cap('G2_propuesta_recalculada');self.commit(p);self.assertEqual(self.f.balances()[self.curry],1)
        self.click(p.back_button);self.freezer_verify('pollo al curry',1,2,'G3_saldo_uno')
    def test_J_sync_refresh_recalculates_clean_preview(self):
        self.menu({(0,C):self.curry});p=self.open_rations();self.check(p,0,C,0,0)
        self.assertFalse(p.sync_dirty)
        db=self.repo.path.with_name('peer.db');_,other_plans,_,other_shop,_=services(db)
        a,b=SyncStore(self.repo.path),SyncStore(db)
        pair=Pairing.generate();set_pairing(a,pair,creator=True);set_pairing(b,Pairing.parse(pair.code()))
        ea,eb=PeerEndpoint(a,pair,LOG,host='127.0.0.1',port=0,discovery=False),PeerEndpoint(b,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        self.addCleanup(ea.close);self.addCleanup(eb.close);ea.start();eb.start()
        b.reconcile(eb.pull('127.0.0.1',ea.port));a.reconcile(ea.pull('127.0.0.1',eb.port))
        rid=other_plans.load_active().slots[0].recipe_id
        other_shop.freezer().set_balance(rid,3)
        result=a.reconcile(ea.pull('127.0.0.1',eb.port))
        self.assertTrue(result['changes']['freezer']);self.assertTrue(p.sync_refresh())
        self.check(p,0,C,3,2);self.assertFalse(p.sync_dirty)
        self.assertEqual(self.f.balances()[self.curry],3)
        self.cap('J_sync_propuesta_recalculada')
        self.commit(p)
        b.reconcile(eb.pull('127.0.0.1',ea.port))
        self.assertEqual(other_shop.freezer().balances()[rid],1)

    def test_I_save_then_new_positions_and_reset(self):
        self.menu({(0,C):self.curry});self.stock('pollo al curry',8)
        p=self.open_rations();self.commit(p);self.assertEqual(self.f.balances()[self.curry],6)
        self.click(p.back_button);self.change(1,N,'pollo al curry');p=self.open_rations()
        self.check(p,0,C,6,2);self.check(p,1,N,6,2);self.commit(p);self.assertEqual(self.f.balances()[self.curry],4)
        # Real transactional reset exercised through service, UI regression covers confirmation.
        self.shop.reset_active_pantry()
        self.assertEqual(self.f.balances()[self.curry],8);self.assertFalse(any(s.frozen_used or s.ration_manual for s in self.plans.load_active().slots))
        p=self.open_rations();self.check(p,0,C,8,2);self.assertEqual(self.f.balances()[self.curry],8)

class Fix02Core(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.db=Path(tmp.name)/'a.db'
        self.repo,self.plans,_,self.shop,self.svc,self.ids=setup(self.db)
        self.curry=recipe(self.repo,'Pollo al curry','Arroz');self.f=self.shop.freezer()
    def test_H_real_TCP_and_manual_zero(self):
        fixture(self.repo,self.plans,self.ids,{(0,C):self.curry,(1,N):self.curry})
        self.f.set_balance(self.curry,8)
        db=self.db.with_name('b.db');rb,pb,_,sb,_=services(db)
        a,b=SyncStore(self.db),SyncStore(db)
        pair=Pairing.generate();set_pairing(a,pair,creator=True);set_pairing(b,Pairing.parse(pair.code()))
        ea,eb=PeerEndpoint(a,pair,LOG,host='127.0.0.1',port=0,discovery=False),PeerEndpoint(b,pair,LOG,host='127.0.0.1',port=0,discovery=False)
        self.addCleanup(ea.close);self.addCleanup(eb.close);ea.start();eb.start()
        def sync():
            for _ in range(3):
                b.reconcile(eb.pull('127.0.0.1',ea.port));a.reconcile(ea.pull('127.0.0.1',eb.port))
            self.assertEqual(a.state(),b.state())
        sync();rid=pb.load_active().slots[0].recipe_id
        old=self.plans.load_active();draft=propose(old,self.f.balances());save(self.shop,old,draft);sync()
        self.assertEqual(sb.freezer().balances()[rid],4)
        old=pb.load_active();manual=replace(old,slots=(replace(old.slots[0],frozen_used=0,ration_manual=True),)+old.slots[1:])
        save(sb,old,propose(old,sb.freezer().balances(),manual));sync()
        self.assertEqual(self.f.balances()[self.curry],6)
        self.assertTrue(self.plans.load_active().slots[0].ration_manual)
        self.assertEqual(propose(self.plans.load_active(),self.f.balances()).slots[0].frozen_used,0)
        ledger=next(x[2] for x in self.f.inventory() if x[0]==self.curry)
        sync();self.assertEqual(next(x[2] for x in self.f.inventory() if x[0]==self.curry),ledger)
        self.assertEqual(len(ledger['moves']),4)
    def test_manual_priority_stale_and_legacy_partial_or_none(self):
        fixture(self.repo,self.plans,self.ids,{(0,C):self.curry,(1,N):self.curry,(2,C):self.curry})
        self.f.set_balance(self.curry,5)
        old=self.plans.load_active();draft=propose(old,self.f.balances())
        self.assertEqual([draft.slots[i].frozen_used for i in (0,3,4)],[2,2,1])
        manual=replace(draft,slots=tuple(replace(s,frozen_used=5,ration_manual=True) if i==4 else s for i,s in enumerate(draft.slots)))
        draft=propose(old,self.f.balances(),manual)
        self.assertEqual([draft.slots[i].frozen_used for i in (0,3,4)],[0,0,5])
        _,req,st=self.shop.draft_context(draft)
        self.f.set_balance(self.curry,6)
        with self.assertRaises(ValueError):self.shop.save_draft(old,draft,entries(req),(draft.period_key,req,st),expected_balances={self.curry:5})
        self.assertEqual(self.f.balances()[self.curry],6)
        self.f.set_balance(self.curry,1)
        self.shop.set_ration(old,START,C,True);old=self.plans.load_active()
        self.shop.set_ration(old,START+timedelta(days=1),N,True);old=self.plans.load_active()
        draft=propose(old,self.f.balances())
        self.assertEqual(draft.slots[0].frozen_used,1);self.assertFalse(draft.slots[0].ration_stored)
        self.assertEqual(draft.slots[3].frozen_used,0);self.assertTrue(draft.slots[3].ration_stored)
        save(self.shop,old,draft);self.assertEqual(self.f.balances()[self.curry],0)
    def test_manual_origin_preserved_only_for_intact_position(self):
        fixture(self.repo,self.plans,self.ids,{(0,C):self.curry,(1,N):self.curry})
        self.f.set_balance(self.curry,8)
        old=self.plans.load_active();draft=propose(old,self.f.balances())
        manual=replace(draft,slots=(replace(draft.slots[0],frozen_used=0,ration_manual=True),)+draft.slots[1:])
        save(self.shop,old,propose(old,self.f.balances(),manual))
        old=self.plans.load_active()
        self.assertTrue(old.slots[0].ration_manual);self.assertEqual(old.slots[3].frozen_used,2)
        # Replacing/regenerating with the same positions retains both kinds.
        self.plans.replace_active(replace(old,generation_seed=old.generation_seed+1))
        old=self.plans.load_active()
        self.assertTrue(old.slots[0].ration_manual);self.assertEqual(old.slots[3].frozen_used,2)
        self.svc.substitute_manual(START,C,self.ids[2])
        self.assertFalse(self.plans.load_active().slots[0].ration_manual)
        self.svc.substitute_manual(START,C,self.curry)
        old=self.plans.load_active();self.assertFalse(old.slots[0].ration_manual)
        self.assertEqual(propose(old,self.f.balances()).slots[0].frozen_used,2)
        self.assertEqual(self.f.balances()[self.curry],6)
    def test_v10_upgrade_preserves_ledger_and_saved_commitment(self):
        fixture(self.repo,self.plans,self.ids,{(0,C):self.curry})
        self.f.set_balance(self.curry,8);old=self.plans.load_active();save(self.shop,old,propose(old,self.f.balances()))
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('ALTER TABLE active_weekly_plan_slots DROP COLUMN ration_manual');c.execute('DELETE FROM schema_migrations WHERE version=11');c.commit()
            tables=('recipes','recipe_ingredients','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry','freezer_inventory')
            before={t:c.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall() for t in tables}
        RecipeRepository(self.db,LOG)
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0],11)
            for t,rows in before.items():
                self.assertEqual(c.execute('SELECT * FROM '+t+' ORDER BY 1').fetchall(),[r+(0,) for r in rows] if t=='active_weekly_plan_slots' else rows)
            self.assertEqual(c.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertFalse(c.execute('PRAGMA foreign_key_check').fetchall())
        self.assertTrue(list(self.db.parent.glob('a.db.pre-v11-*.bak')))
        self.assertEqual(self.f.balances()[self.curry],6)
        old=self.plans.load_active();self.assertEqual(propose(old,self.f.balances()),old)
        save(self.shop,old,propose(old,self.f.balances()));self.assertEqual(self.f.balances()[self.curry],6)

if __name__=='__main__':unittest.main()
