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
        a,b,ca,cb=self.pair();b.show_pantry();b.pantry_page.ingredients_button.click();p=b.pantry_page
        edit=next(iter(p.quantity_inputs.values()));edit.setText('3');self.assertTrue(p.sync_dirty)
        recipe=synthetic(C,99);a.repository.apply_import([recipe],[])
        self.until(lambda:cb.pending is not None)
        self.assertIsNone(b.repository.find_recipe_id(C,recipe.name_key));self.assertEqual(edit.text(),'3')
        b.show_home()
        self.until(lambda:b.repository.find_recipe_id(C,recipe.name_key) is not None and cb._status=='Sincronizado')
        self.assertTrue(b.stack.isEnabled())

    def test_idle_real_cycles_do_not_disable_refresh_or_change_title(self):
        from unittest.mock import patch
        from PySide6.QtCore import QObject,QEvent
        a,b,ca,cb=self.pair();b.show_period('monthly');p=b.weekly_page;p.page_buttons[2].click()
        b.activateWindow();p.page_buttons[2].setFocus();self.app.processEvents()
        self.until(lambda:cb._presence_key is not None and cb._presence_key[3:5]==(True,True))
        class Probe(QObject):
            def __init__(self):super().__init__();self.disabled=[];self.focus_changes=[]
            def eventFilter(self,obj,event):
                from PySide6.QtWidgets import QWidget
                if isinstance(obj,QWidget) and (obj is b.stack or b.stack.isAncestorOf(obj)):
                    if event.type()==QEvent.Type.EnabledChange:self.disabled.append(obj.isEnabled())
                    if event.type() in (QEvent.Type.FocusIn,QEvent.Type.FocusOut):self.focus_changes.append(event.type())
                return False
        probe=Probe();self.app.installEventFilter(probe)
        try:
            head=cb.store.capture();history=cb.store.manifest();stats=dict(cb.stats);title=b.windowTitle();focus=self.app.focusWidget();scroll=p.cards_scroll.verticalScrollBar().value();cards=tuple(p.day_cards)
            with patch.object(p,'display_plan',wraps=p.display_plan) as rebuild,patch.object(p,'sync_plan',wraps=p.sync_plan) as partial,patch.object(b.library_page,'refresh_library',wraps=b.library_page.refresh_library) as library:
                self.until(lambda:cb.stats['checks']>=stats['checks']+4,timeout=15)
                self.assertEqual(rebuild.call_count+partial.call_count+library.call_count,0)
            self.assertEqual(probe.disabled,[]);self.assertEqual(probe.focus_changes,[]);self.assertEqual(self.app.focusWidget(),focus)
            self.assertEqual(cb.stats['reconciles'],stats['reconciles']);self.assertEqual(cb.stats['refreshes'],stats['refreshes']);self.assertEqual(cb.stats['status_changes'],stats['status_changes']);self.assertEqual(cb.stats['presence_changes'],stats['presence_changes'])
            self.assertEqual(b.windowTitle(),title);self.assertEqual(tuple(p.day_cards),cards);self.assertEqual(p.page_index,2);self.assertEqual(p.cards_scroll.verticalScrollBar().value(),scroll)
            self.assertEqual(cb.store.capture(),head);self.assertEqual(cb.store.manifest(),history)
        finally:self.app.removeEventFilter(probe)

    def test_remote_lock_offscreen_then_visible_does_not_rebuild_cards(self):
        from unittest.mock import patch
        a,b,ca,cb=self.pair();a.show_period('monthly');b.show_period('monthly');p=b.weekly_page;p.page_buttons[2].click()
        with patch.object(p,'display_plan',wraps=p.display_plan) as rebuild,patch.object(p.day_cards[0],'set_locked',wraps=p.day_cards[0].set_locked) as lock:
            a.weekly_page.page_buttons[3].click();a.weekly_page.day_cards[0].lock_buttons[C].click()
            self.until(lambda:p.lock_count.text()=='1 de 60 recetas bloqueadas')
            self.assertEqual(lock.call_count,0);self.assertEqual(p.page_index,2)
            a.weekly_page.page_buttons[2].click();a.weekly_page.day_cards[0].lock_buttons[C].click()
            self.until(lambda:p.day_cards[0].lock_buttons[C].isChecked())
            self.assertEqual(lock.call_count,1);self.assertEqual(rebuild.call_count,0);self.assertFalse(p.day_cards[0].refresh_buttons[C].isEnabled());self.assertEqual(p.page_index,2)

    def test_remote_substitute_keeps_other_cards_and_date(self):
        from unittest.mock import patch
        a,b,ca,cb=self.pair();b.show_period('monthly');p=b.weekly_page;p.page_buttons[2].click()
        old=b.planning_service.load_active();card=p.day_cards[1];old_names=[(x.comida_label.text(),x.cena_label.text()) for x in p.day_cards];selected=p.date_edit.date()
        with patch.object(p,'display_plan',wraps=p.display_plan) as rebuild:
            new=a.planning_service.substitute(card.slot_date,D,1234)
            self.until(lambda:card.cena_label.text()==new.by_day()[15][D].recipe_name)
            self.assertNotEqual(card.cena_label.text(),old_names[1][1]);self.assertEqual(rebuild.call_count,0)
        self.assertEqual(p.page_index,2);self.assertEqual(p.date_edit.date(),selected)
        for i,x in enumerate(p.day_cards):
            self.assertEqual(x.comida_label.text(),old_names[i][0])
            if i!=1:self.assertEqual(x.cena_label.text(),old_names[i][1])
        self.assertEqual(b.planning_service.load_active().slots[31].recipe_name,new.slots[31].recipe_name)

    def test_press_and_release_survive_real_remote_update(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        a,b,ca,cb=self.pair();a.show_period('monthly');b.show_period('monthly');p=b.weekly_page
        b.activateWindow();self.app.processEvents();button=p.day_cards[0].lock_buttons[C];clicks=[];button.clicked.connect(lambda checked:clicks.append(checked))
        QTest.mousePress(button,Qt.MouseButton.LeftButton)
        try:
            a.weekly_page.day_cards[1].lock_buttons[D].click()
            self.until(lambda:cb.pending is not None)
            self.assertIs(p.day_cards[0].lock_buttons[C],button);self.assertTrue(button.isEnabled());self.assertTrue(b.stack.isEnabled());self.assertEqual(clicks,[])
        finally:QTest.mouseRelease(button,Qt.MouseButton.LeftButton)
        self.assertEqual(clicks,[True])
        self.until(lambda:p.day_cards[1].lock_buttons[D].isChecked() and p.day_cards[0].lock_buttons[C].isChecked() and ca._status==cb._status=='Sincronizado')
        self.assertEqual(p.lock_count.text(),'2 de 60 recetas bloqueadas')

    def test_notes_typing_preserves_cursor_undo_and_local_text_during_remote_pull(self):
        from PySide6.QtTest import QTest
        a,b,ca,cb=self.pair();b.show_library();lib=b.library_page;table=lib.tabs.currentWidget();table.selectRow(0);rid=lib.selected_recipe_id();edit=lib.notes_preview.edit
        b.activateWindow();edit.setFocus();self.app.processEvents();QTest.keyClicks(edit,'Texto local ');cursor=edit.textCursor().position()
        recipe=synthetic(C,401);a.repository.apply_import([recipe],[])
        self.until(lambda:cb.pending is not None)
        self.assertEqual(edit.toPlainText(),'Texto local ');self.assertEqual(edit.textCursor().position(),cursor);self.assertTrue(edit.document().isUndoAvailable());self.assertIs(self.app.focusWidget(),edit)
        QTest.keyClicks(edit,'continuado');self.assertEqual(edit.toPlainText(),'Texto local continuado');cursor=edit.textCursor().position();checks=cb.stats['checks']
        self.until(lambda:cb.stats['checks']>checks);self.assertEqual(edit.textCursor().position(),cursor);self.assertIs(self.app.focusWidget(),edit)
        lib.flush_notes();table.setFocus();self.app.processEvents()
        self.until(lambda:b.repository.find_recipe_id(C,recipe.name_key) is not None)
        self.assertEqual(lib.selected_recipe_id(),rid);self.assertIn('Texto local continuado',b.repository.note_for(rid).content);self.assertEqual(edit.toPlainText(),'Texto local continuado');self.assertTrue(edit.document().isUndoAvailable())

    def test_remote_notes_no_unrelated_refresh_and_selected_html_updates(self):
        from unittest.mock import patch
        from app.recipe_notes import RecipeNote
        from PySide6.QtCore import Qt
        a,b,ca,cb=self.pair();b.show_period('monthly');p=b.weekly_page
        rr=a.repository.list_recipes(C)[0];br=b.repository.find_recipe_id(C,rr['name'].casefold());self.assertIsNotNone(br)
        with patch.object(p,'sync_plan',wraps=p.sync_plan) as refresh:
            a.repository.save_note(rr['id'],RecipeNote('<p><b>Remoto</b></p>','html'))
            def remote_note_received():
                note=b.repository.note_for(br)
                return note is not None and 'Remoto' in note.content
            self.until(remote_note_received);self.assertEqual(refresh.call_count,0)
        b.show_library();lib=b.library_page;table=lib.tabs.currentWidget()
        for i in range(table.rowCount()):
            if table.item(i,0).data(Qt.ItemDataRole.UserRole)==br:table.selectRow(i);break
        table.setFocus();self.app.processEvents()
        with patch.object(table,'populate',wraps=table.populate) as rebuild:
            a.repository.save_note(rr['id'],RecipeNote('<p><b>Nuevo texto</b></p>','html'))
            self.until(lambda:'Nuevo texto' in lib.notes_preview.edit.toPlainText());self.assertEqual(rebuild.call_count,0)
        self.assertEqual(lib.selected_recipe_id(),br);self.assertIn('Nuevo texto',b.repository.note_for(br).content);self.assertIn('font-weight',lib.notes_preview.edit.toHtml())

    def test_remote_stock_updates_only_affected_existing_field_and_purchase(self):
        from app.shopping_models import PantryEntry,RequirementKind
        from decimal import Decimal
        from unittest.mock import patch
        a,b,ca,cb=self.pair();b.show_pantry();b.pantry_page.ingredients_button.click();p=b.pantry_page;p.back_button.setFocus();key='ingredient:huevos:count';field=p.quantity_inputs[key]
        fields=dict(p.quantity_inputs);scroll=p.scroll.verticalScrollBar().value()
        with patch.object(p,'enter',wraps=p.enter) as rebuild:
            a.shopping_service.save_pantry([PantryEntry(key,RequirementKind.QUANTIFIED,Decimal(6),unit='unidades')]);self.until(lambda:field.text()=='6')
            self.assertEqual(rebuild.call_count,0);self.assertEqual(p.quantity_inputs,fields);self.assertFalse(p.sync_dirty);self.assertEqual(p.scroll.verticalScrollBar().value(),scroll)
        b.show_shopping();a.shopping_service.save_pantry([PantryEntry(key,RequirementKind.QUANTIFIED,Decimal(8),unit='unidades')])
        self.until(lambda:b.shopping_page._sync_context[1]==a.shopping_service.build_active_shopping_list()[1])
        self.assertEqual(b.shopping_service.build_active_shopping_list()[1],a.shopping_service.build_active_shopping_list()[1])

    def test_presence_ui_names_pause_expiry_reconnect_and_geometry(self):
        from unittest.mock import patch
        from PySide6.QtCore import QPoint
        a,b,ca,cb=self.pair()
        self.until(lambda:ca.future is None)
        with patch('app.peer_sync_ui.QInputDialog.getText',return_value=('Javier',True)):ca._execute_action(('name',None))
        self.until(lambda:cb.future is None)
        with patch('app.peer_sync_ui.QInputDialog.getText',return_value=('Alba',True)):cb._execute_action(('name',None))
        self.until(lambda:ca.presence_panel.values==[('Javier',True),('Alba',True)] and cb.presence_panel.values==[('Alba',True),('Javier',True)])
        dots=tuple(ca.presence_panel.dots);styles=[x.styleSheet() for x in dots];stats=dict(ca.stats)
        self.until(lambda:ca.stats['checks']>=stats['checks']+3)
        self.assertEqual(ca.stats['presence_changes'],stats['presence_changes']);self.assertEqual([x.styleSheet() for x in dots],styles)
        for open_page in (a.show_home,lambda:a.show_period('weekly'),lambda:a.show_period('biweekly'),lambda:a.show_period('monthly'),a.show_library,a.show_pantry,a.show_shopping):
            open_page();self.app.processEvents();self.assertTrue(ca.presence_panel.isVisible());self.assertEqual(tuple(ca.presence_panel.dots),dots)
            page=a.stack.currentWidget()
            self.assertTrue(page.isAncestorOf(ca.presence_panel))
            origin=ca.presence_panel.mapTo(page,QPoint(0,0))
            from PySide6.QtCore import QRect
            self.assertTrue(page.rect().contains(QRect(origin,ca.presence_panel.size())))
            self.assertIsNone(a.menuWidget())
        a.show_period('monthly');a.resize(700,500);self.app.processEvents();self.assertTrue(ca.presence_panel.isVisible())
        page=a.weekly_page;self.assertTrue(page.isAncestorOf(ca.presence_panel));self.assertTrue(page.rect().contains(QRect(ca.presence_panel.mapTo(page,QPoint(0,0)),ca.presence_panel.size())))
        self.assertFalse(QRect(ca.presence_panel.mapTo(page,QPoint(0,0)),ca.presence_panel.size()).intersects(QRect(page.lock_actions.mapTo(page,QPoint(0,0)),page.lock_actions.size())))
        self.until(lambda:cb.future is None);cb._execute_action(('pause',None));self.until(lambda:cb.presence_panel.values[0]==('Alba',False))
        self.until(lambda:ca.presence_panel.values[1]==('Alba',False),timeout=14)
        self.until(lambda:cb.future is None);cb._execute_action(('resume',None))
        self.until(lambda:ca.presence_panel.values[1]==('Alba',True) and cb.presence_panel.values[1]==('Javier',True),timeout=20)
        self.assertEqual(tuple(ca.presence_panel.dots),dots)
        cb.close();self.until(lambda:ca.presence_panel.values[1]==('Alba',False),timeout=14)

    def test_remote_new_period_removes_obsolete_cards_and_loads_new_plan(self):
        from datetime import timedelta
        a,b,ca,cb=self.pair();b.show_period('monthly');p=b.weekly_page;p.page_buttons[2].click()
        new=a.planning_service.generate_and_persist(START+timedelta(days=4),123,period_type='biweekly')
        self.until(lambda:p.active_plan is not None and p.active_plan.period_key==new.period_key)
        self.assertIsNone(p.current_plan);self.assertTrue(all(c.isHidden() for c in p.day_cards));self.assertTrue(p.active_button.isVisible())
        b.show_current_period();self.assertEqual(p.period_type,'biweekly');self.assertEqual(p.current_plan.period_key,new.period_key);self.assertEqual(len(p.current_plan.slots),28)
        self.assertEqual(p.page_index,0)

    def test_repeated_navigation_clicks_during_idle_polls(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        a,b,ca,cb=self.pair();b.show_period('monthly');p=b.weekly_page;b.activateWindow();self.app.processEvents()
        head=cb.store.capture();checks=cb.stats['checks'];clicks=[]
        for i in [1,2,3,4,0]:
            button=p.page_buttons[i];button.clicked.connect(lambda checked,i=i:clicks.append(i))
        for i in [1,2,3,4,0]:
            QTest.mouseClick(p.page_buttons[i],Qt.MouseButton.LeftButton);self.assertEqual(p.page_index,i)
            count=cb.stats['checks'];self.until(lambda:cb.stats['checks']>count)
        self.assertEqual(clicks,[1,2,3,4,0]);self.assertEqual(cb.store.capture(),head);self.assertGreaterEqual(cb.stats['checks']-checks,5)

    def test_pantry_typing_and_independent_remote_stock_merge(self):
        from PySide6.QtTest import QTest
        from PySide6.QtCore import Qt
        from app.shopping_models import PantryEntry,RequirementKind
        from decimal import Decimal
        from unittest.mock import patch
        a,b,ca,cb=self.pair();b.show_pantry();b.pantry_page.ingredients_button.click();p=b.pantry_page;b.activateWindow();key='ingredient:huevos:count';field=p.quantity_inputs[key]
        field.setFocus();self.app.processEvents();QTest.keyClicks(field,'1');cursor=field.cursorPosition();scroll=p.scroll.verticalScrollBar().value()
        a.shopping_service.save_pantry([PantryEntry('ingredient:tomate:mass',RequirementKind.QUANTIFIED,Decimal('500.5'),unit='g')])
        self.until(lambda:cb.pending is not None)
        self.assertIs(p.quantity_inputs[key],field);self.assertEqual(field.text(),'1');self.assertEqual(field.cursorPosition(),cursor);self.assertIs(self.app.focusWidget(),field);self.assertEqual(p.scroll.verticalScrollBar().value(),scroll)
        QTest.keyClicks(field,'2');self.assertEqual(field.text(),'12')
        with patch('app.ui.QMessageBox.information') as info:p.save_button.click();self.assertEqual(info.call_count,1)
        p.back_button.setFocus();self.app.processEvents()
        self.until(lambda:ca._status==cb._status=='Sincronizado' and b.shopping_service.load_active_context()[2]['ingredient:tomate:mass'].available_quantity==Decimal('500.5'))
        self.assertEqual(b.shopping_service.load_active_context()[2][key].available_quantity,Decimal(12));self.assertEqual(a.shopping_service.load_active_context()[2][key].available_quantity,Decimal(12));self.assertIs(p.quantity_inputs[key],field);self.assertEqual(field.text(),'12')

    def test_manual_recipe_appears_remotely_without_losing_selection(self):
        from app.recipe_library_service import RecipeLibraryService
        from test_block08 import draft
        from PySide6.QtCore import Qt
        a,b,ca,cb=self.pair();b.show_library();lib=b.library_page;table=lib.tables[C]
        table.selectRow(0);selected=lib.selected_recipe_id();self.assertIsNotNone(selected)
        rid=RecipeLibraryService(a.repository).create(draft(C,'Receta manual sincronizada'))
        self.until(lambda:b.repository.find_recipe_id(C,'receta manual sincronizada') is not None and cb._status=='Sincronizado')
        br=b.repository.find_recipe_id(C,'receta manual sincronizada');self.assertEqual(lib.selected_recipe_id(),selected)
        self.assertTrue(any(table.item(i,0).data(Qt.ItemDataRole.UserRole)==br for i in range(table.rowCount())))
        self.assertEqual(a.repository.note_for(rid),b.repository.note_for(br))

    def test_remote_recipe_waits_while_manual_ingredient_editor_active(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QLineEdit
        from app.manual_recipe_ui import ManualRecipeDialog
        from app.recipe_library_service import RecipeLibraryService
        from test_block08 import draft
        a,b,ca,cb=self.pair();b.show_library()
        d=ManualRecipeDialog(b.library_page.library_service,b);d.setModal(True);d.show();d.activateWindow();self.app.processEvents()
        remote=draft(C,'Receta remota durante escritura')
        try:
            d.add_button.click();self.app.processEvents()
            editor=d.table.indexWidget(d.table.currentIndex());self.assertIsInstance(editor,QLineEdit)
            QTest.keyClicks(editor,'Pollo');self.assertEqual(editor.text(),'Pollo')
            RecipeLibraryService(a.repository).create(remote)
            self.until(lambda:cb.pending is not None)
            self.assertFalse(cb._safe());self.assertIsNone(b.repository.find_recipe_id(C,'receta remota durante escritura'))
            self.assertIs(d.table.indexWidget(d.table.currentIndex()),editor);self.assertIs(self.app.focusWidget(),editor)
            QTest.keyClicks(editor,' fresco');self.assertEqual(editor.text(),'Pollo fresco')
        finally:d.hide();d.deleteLater();self.app.processEvents()
        self.until(lambda:b.repository.find_recipe_id(C,'receta remota durante escritura') is not None and cb._status=='Sincronizado')

    def test_fix02_unit_popup_survives_remote_recipe(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from app.manual_recipe_ui import ManualRecipeDialog
        from app.recipe_library_service import RecipeLibraryService
        from app.ingredient_table import UnitCombo
        from test_block08 import draft
        a,b,ca,cb=self.pair();b.show_library()
        d=ManualRecipeDialog(b.library_page.library_service,b);d.setModal(True);d.show();d.activateWindow();self.app.processEvents()
        try:
            for col,value in enumerate(('Ternera','2','')):d.table.item(0,col).setText(value)
            d.table.setCurrentCell(0,2);d.table.editItem(d.table.item(0,2));self.app.processEvents()
            combo=d.table.indexWidget(d.table.currentIndex());self.assertIsInstance(combo,UnitCombo)
            QTest.keyClicks(combo.lineEdit(),'file');self.app.processEvents();self.assertTrue(combo.unit_completer.popup().isVisible())
            RecipeLibraryService(a.repository).create(draft(C,'Receta remota popup FIX02'))
            self.until(lambda:cb.pending is not None)
            self.assertFalse(cb._safe());self.assertIsNone(b.repository.find_recipe_id(C,'receta remota popup fix02'))
            self.assertIs(d.table.indexWidget(d.table.currentIndex()),combo);self.assertEqual(combo.lineEdit().text(),'file');self.assertTrue(combo.unit_completer.popup().isVisible())
            QTest.keyClick(combo.lineEdit(),Qt.Key.Key_Escape);self.app.processEvents();self.assertTrue(d.isVisible())
        finally:d.hide();d.deleteLater();self.app.processEvents()
        self.until(lambda:b.repository.find_recipe_id(C,'receta remota popup fix02') is not None and cb._status=='Sincronizado')
