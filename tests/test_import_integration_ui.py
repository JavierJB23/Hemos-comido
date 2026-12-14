"""Exercise the full production import path, not mocks of process_import_files.

A timer clicks real modal dialog controls, and a temporary real SQLite database
is inspected before and after the final confirmation. Only external file picker
and informational/confirmation message boxes are simulated (no UI blocking).
"""
import io
import logging
import os
import tempfile
import time
import traceback
import unittest
from contextlib import ExitStack, closing
from pathlib import Path
from unittest.mock import patch
import sqlite3

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QTimer, QObject, QEvent
from shiboken6 import isValid
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFileDialog, QPushButton, QLabel
from app.dialogs import QMessageBox
from app.import_review_ui import SourceChoiceDialog, MealChoiceDialog, ExtractionDialog, RecipeReviewDialog
from app.ui import RecipeLibraryPage, ImportPreviewDialog
from app.mobile_transfer import MobileTransferService
from app.mobile_transfer_ui import SessionIndicator
from app.models import MealType
from app.models import LIBRARY_TYPES
from app.repository import RecipeRepository
from app.import_service import ImportService
from app.planning_repository import SQLiteActiveWeeklyPlanRepository
from app.recipe_library_service import RecipeLibraryService
from app.recipe_extraction import reviewed_recipe
from test_persistence import make_plan

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'TEST_DATA'/'block04a'
EXCEL=ROOT/'TEST_DATA'/'recetas_aprobadas.xlsx'

class ImportIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication(['hc-import-integration'])
    def _stage(self, message):
        if self._testMethodName.startswith('test_fix02_selection_window_click'):
            print(f'[IMPORT {self._testMethodName}] {message}', flush=True)

    def setUp(self):
        self._stage('setUp: inicio')
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'db.sqlite3'
        self.log=logging.getLogger('hc.integration'); self.repo=RecipeRepository(self.db,self.log)
        self.imp=ImportService(self.repo,self.log)
        self.page=RecipeLibraryPage(self.repo,self.imp,self.log); self.page.show(); self.app.processEvents()
        self.addCleanup(self.close_page)
        self._stage('setUp: página preparada')
    def close_page(self):
        self._stage('limpieza: cerrar página y sesión')
        self.page.close_mobile(); self.page.close(); self.page.deleteLater(); self.app.processEvents()
        self._stage('limpieza: terminada')
    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as conn:
            return [conn.execute(f'SELECT * FROM {t} ORDER BY 1').fetchall() for t in ('recipes','recipe_ingredients','recipe_notes','active_weekly_plan','active_weekly_plan_slots','active_plan_pantry')]
    def count(self):
        return sum(len(self.repo.list_recipes(k)) for k in LIBRARY_TYPES)
    def run_import(self, paths, *, mobile=False, decisions=None, confirm=True, modify=None, cancel_review=False, expect_conflict=False, replace_note=False):
        self._stage(f'inicio importación: mobile={mobile}')
        before=self.snapshot(); seen=[]; messages=[]; errors=[]; handled=set(); previews=[]; indicator_dialogs=[]; transferred=[]; deadline=time.monotonic()+120
        def note(parent,title,message,*args,**kwargs):
            messages.append((title,message)); return QMessageBox.StandardButton.Ok
        def critical(parent,title,message,*args,**kwargs):
            errors.append(str(message)); return QMessageBox.StandardButton.Ok
        def question(parent,title,message,*args,**kwargs):
            messages.append((title,message)); return QMessageBox.StandardButton.Yes if replace_note and title=="Preparación y anotaciones" else QMessageBox.StandardButton.No
        # Observe Show events rather than polling for the extraction dialog:
        # a fast TXT/XLSX worker can finish before the first timer tick.
        class ObserveDialogs(QObject):
            def eventFilter(observer, obj, event):
                if event.type()==QEvent.Type.Show and isinstance(obj,(SourceChoiceDialog,MealChoiceDialog,ExtractionDialog,RecipeReviewDialog,ImportPreviewDialog)):
                    seen.append(obj)
                    self._stage('Show: '+type(obj).__name__)
                    if mobile and isinstance(obj,(MealChoiceDialog,ExtractionDialog,RecipeReviewDialog,ImportPreviewDialog)):
                        controls=obj.findChildren(SessionIndicator)
                        if len(controls)!=1 or controls[0].isHidden():
                            errors.append('Indicador ausente o duplicado: '+type(obj).__name__)
                        else: indicator_dialogs.append(type(obj).__name__)
                return False
        observer=ObserveDialogs()
        driving=False
        def drive():
            # QTest and processEvents can enter a nested event loop. Never run
            # another modal action while the current action still owns the dialog.
            nonlocal driving
            if driving:
                self._stage('drive: reentrada ignorada')
                return
            driving=True
            try:
                drive_once()
            finally:
                driving=False

        def drive_once():
            d=QApplication.activeModalWidget()
            if d is None: return
            if time.monotonic()>deadline:
                errors.append('Timeout esperando finalizar importación'); d.reject(); return
            try:
                if isinstance(d,SourceChoiceDialog) and id(d) not in handled:
                    handled.add(id(d)); d.pc_button.click()
                elif isinstance(d,MealChoiceDialog) and id(d) not in handled:
                    handled.add(id(d)); d.choose(MealType.COMIDA)
                elif isinstance(d,RecipeReviewDialog):
                    marker=(id(d),d.index)
                    if marker in handled: return
                    handled.add(marker)
                    self.assertEqual(self.snapshot(),before,'La revisión aún no debe escribir en SQLite')
                    if cancel_review and d.index==1: d.reject(); return
                    if modify:
                        self._stage(f'modify: entrada borrador {d.index}')
                        modify(d)
                        self._stage('modify: completado')
                    action=decisions[d.index] if decisions is not None else 'approve'
                    self._stage('revisión: '+action)
                    if action=='discard': d.discard.click()
                    else: d.approve.click()
                    if isValid(d) and d.isVisible() and d.index==marker[1]:
                        raise AssertionError('La aprobación no avanzó ni finalizó: '+str(d.warning.text()))
                elif isinstance(d,ImportPreviewDialog) and id(d) not in handled:
                    handled.add(id(d)); self.assertEqual(self.snapshot(),before,'SQLite cambió antes de confirmar')
                    self._stage('confirmación final: diálogo abierto, SQLite intacto')
                    previews.append('\n'.join(x.text() for x in d.findChildren(QLabel)))
                    box=d.findChild(QDialogButtonBox)
                    if expect_conflict:
                        self.assertIsNone(box.button(QDialogButtonBox.StandardButton.Ok)); box.button(QDialogButtonBox.StandardButton.Close).click()
                    else:
                        box.button(QDialogButtonBox.StandardButton.Ok if confirm else QDialogButtonBox.StandardButton.Cancel).click()
            except Exception as exc:
                errors.append(repr(exc))
                traceback.print_exc()
                if isValid(d): d.reject()
        timer=QTimer(); timer.setInterval(15); timer.timeout.connect(drive)
        with ExitStack() as stack:
            stack.enter_context(patch.object(QMessageBox,'information',side_effect=note))
            stack.enter_context(patch.object(QMessageBox,'warning',side_effect=note))
            stack.enter_context(patch.object(QMessageBox,'critical',side_effect=critical))
            stack.enter_context(patch.object(QMessageBox,'question',side_effect=question))
            if mobile:
                # Use the real session, validation, temporary files and desktop
                # controller lease. Only bind it to loopback for test isolation.
                service=self.page.mobile_service
                if service is None:
                    service=MobileTransferService(self.log,host='127.0.0.1')
                    with patch('app.mobile_transfer.MobileTransferService',return_value=service):
                        controller=self.page._ensure_mobile_controller()
                else:
                    controller=self.page._ensure_mobile_controller()
                self.assertIs(controller.service,service); controller.timer.stop(); service.open()
                m=service.manager; token=m.session.token
                raw=[(Path(p).name,Path(p).read_bytes()) for p in paths]
                batch=m.begin(token,len(raw),sum(len(b) for _,b in raw))
                for name,body in raw: transferred.append(m.receive(token,batch,name,len(body),io.BytesIO(body).read))
                m.finish(token,batch)
            else:
                stack.enter_context(patch.object(QFileDialog,'getOpenFileNames',return_value=([str(p) for p in paths],'')))
            self.app.installEventFilter(observer)
            timer.start()
            try:
                if mobile:
                    controller.tick(); self.app.processEvents()
                    # No duplicate delivery; the normal dispatch owns the lease.
                    controller.tick(); self.app.processEvents()
                    self.assertFalse(controller.processing); self.assertTrue(all(not p.exists() for p in transferred)); m.authorize(token)
                    self.assertIn('ExtractionDialog',indicator_dialogs)
                else:
                    self.page.choose_excel()
            finally:
                timer.stop(); self.app.removeEventFilter(observer)
                self._stage('controlador modal: detenido')
        self.assertEqual(errors,[],str(messages))
        expect_preview = not cancel_review and (any(Path(p).suffix.lower()=='.xlsx' for p in paths) or decisions is None or 'approve' in decisions)
        self.assertEqual(len(previews),int(expect_preview))
        self.assertEqual(sum(isinstance(d,ImportPreviewDialog) for d in seen),int(expect_preview))
        self.assertEqual(sum(isinstance(d,RecipeReviewDialog) for d in seen), int(any(Path(p).suffix.lower()!='.xlsx' for p in paths)))
        self.assertEqual(sum(isinstance(d,ExtractionDialog) for d in seen),1)
        if previews and confirm and not expect_conflict:
            self.assertTrue(any('Importación completada.' in text for _,text in messages), messages)
        if previews and (not confirm or expect_conflict): self.assertEqual(self.snapshot(),before)
        for k in LIBRARY_TYPES: self.assertEqual(self.page.tables[k].rowCount(),len(self.repo.list_recipes(k)))
        self._stage('importación: confirmación y comprobaciones de biblioteca completadas')
        return previews,messages
    def test_excel_pc_full_import_no_review_dialog(self):
        previews,_=self.run_import([EXCEL]); self.assertEqual(self.count(),21); self.assertIn('21 recetas nuevas',previews[0])
    def test_image_pc_full_import(self):
        self.run_import([DATA/'receta.png']); self.assertEqual(self.count(),1)
    def test_pdf_pc_full_import(self):
        self.run_import([DATA/'receta_texto.pdf']); self.assertEqual(self.count(),1)
    def test_word_pc_full_import(self):
        self.run_import([DATA/'galletas_de_mantequilla.docx']); self.assertEqual(self.count(),1)
    def test_txt_pc_full_import(self):
        self.run_import([DATA/'receta.txt']); self.assertEqual(self.count(),1)
    def test_excel_mobile_full_import(self):
        self.run_import([EXCEL],mobile=True); self.assertEqual(self.count(),21)
    def test_image_mobile_full_import(self):
        self.run_import([DATA/'receta.png'],mobile=True); self.assertEqual(self.count(),1)
    def test_pdf_mobile_full_import(self):
        self.run_import([DATA/'receta_texto.pdf'],mobile=True); self.assertEqual(self.count(),1)
    def test_word_mobile_full_import(self):
        self.run_import([DATA/'galletas_de_mantequilla.docx'],mobile=True); self.assertEqual(self.count(),1)
    def test_mixed_multiple_formats_and_discard(self):
        previews,_=self.run_import([EXCEL,DATA/'galletas_de_mantequilla.docx',DATA/'receta.txt',DATA/'receta.png'],decisions=['approve','approve','discard'])
        self.assertEqual(self.count(),23); self.assertIn('1 recetas descartadas',previews[0])
    def test_all_discarded_leaves_db_untouched(self):
        self.run_import([DATA/'receta.txt']); before=self.snapshot(); previews,messages=self.run_import([DATA/'receta.txt',DATA/'galletas_de_mantequilla.docx'],decisions=['discard','discard']); self.assertEqual(previews,[]); self.assertEqual(self.snapshot(),before); self.assertTrue(any('No se ha importado ninguna receta' in msg for _,msg in messages))
    def test_all_drafts_discarded_but_excel_imports(self):
        previews,_=self.run_import([EXCEL,DATA/'receta.txt'],decisions=['discard']); self.assertIn('1 recetas descartadas',previews[0]); self.assertEqual(self.count(),21)
    def test_cancel_final_keeps_provisional_changes_out(self):
        before=self.snapshot(); self.run_import([DATA/'receta.txt'],confirm=False); self.assertEqual(self.snapshot(),before)
    def test_cancel_review_keeps_mobile_session(self):
        before=self.snapshot(); previews,_=self.run_import([DATA/'receta.txt',DATA/'galletas_de_mantequilla.docx'],mobile=True,cancel_review=True); self.assertEqual(previews,[]); self.assertEqual(self.snapshot(),before); self.assertTrue(self.page.mobile_service.manager.status()['active'])
        token=self.page.mobile_service.manager.session.token
        self.run_import([DATA/'receta.txt'],mobile=True); self.assertEqual(self.count(),1); self.assertEqual(self.page.mobile_service.manager.session.token,token)
    def test_update_unchanged_note_and_plan_preserved(self):
        self.imp.apply(self.imp.analyze(str(EXCEL)))
        c=[r['id'] for r in self.repo.list_recipes(MealType.COMIDA)]; e=[r['id'] for r in self.repo.list_recipes(MealType.CENA)]
        plans=SQLiteActiveWeeklyPlanRepository(self.db,self.log); plans.replace_active(make_plan(c,e,seed=89))
        rid=c[0]; lib=RecipeLibraryService(self.repo); draft=lib.draft_for(rid); draft.preparation='Mi nota anterior'; lib.edit(rid,reviewed_recipe(draft)); self.page.refresh_library()
        before_plan=plans.load_active(); before=self.snapshot()
        previews,_=self.run_import([EXCEL]); self.assertIn('21 recetas sin cambios',previews[0]); self.assertEqual(self.snapshot(),before)
        path=Path(self.tmp.name)/'update.txt'; path.write_text(f'{draft.name}\n500 kcal\nIngredientes\nPatata: 200 g',encoding='utf-8')
        previews,_=self.run_import([path]); self.assertIn('1 recetas actualizadas',previews[0]); self.assertEqual(self.repo.preparation_for(rid),'Mi nota anterior'); self.assertEqual(plans.load_active(),before_plan); self.assertEqual(self.repo.get_recipe(rid)[0]['kcal'],500)
        path.write_text(f'{draft.name}\n510 kcal\nIngredientes\nPatata: 200 g\nPreparación\nOtra nota.',encoding='utf-8')
        self.run_import([path]); self.assertEqual(self.repo.preparation_for(rid),'Mi nota anterior'); self.assertEqual(self.repo.get_recipe(rid)[0]['kcal'],510)
    def test_conflict_blocks_final_commit(self):
        a=Path(self.tmp.name)/'a.txt'; b=Path(self.tmp.name)/'b.txt'
        a.write_text('Receta duplicada\nIngredientes\nPatata: 100 g',encoding='utf-8'); b.write_text('Receta duplicada\nIngredientes\nPatata: 200 g',encoding='utf-8')
        before=self.snapshot(); self.run_import([a,b],expect_conflict=True); self.assertEqual(self.snapshot(),before)

    def test_mobile_mixed_multiple_formats(self):
        previews,_=self.run_import([EXCEL,DATA/'galletas_de_mantequilla.docx',DATA/'receta_texto.pdf'],mobile=True)
        self.assertIn('23 recetas nuevas',previews[0]); self.assertEqual(self.count(),23)
    def test_read_error_and_valid_recipe_summary(self):
        previews,messages=self.run_import([DATA/'ilegible.txt',DATA/'receta.txt'])
        self.assertEqual(self.count(),1); self.assertIn('1 errores de lectura',previews[0]); self.assertTrue(any('Errores de lectura: 1' in msg for _,msg in messages))

    @staticmethod
    def format_note(dialog):
        dialog.preparation.setPlainText('Preparar y cocer.'); dialog.preparation.edit.selectAll(); dialog.preparation.buttons['bold'].click(); dialog.preparation.buttons['italic'].click()
    def test_rich_preparation_pc_full_commit(self):
        self.run_import([DATA/'galletas_de_mantequilla.docx'],modify=self.format_note)
        rid=self.repo.list_recipes(MealType.COMIDA)[0]['id']; note=self.repo.note_for(rid); self.assertEqual(note.format,'html'); self.assertIn('font-weight:700',note.content); self.assertIn('font-style:italic',note.content); self.assertIn('Preparar y cocer.',note.content)
    def test_rich_preparation_mobile_full_commit(self):
        self.run_import([DATA/'galletas_de_mantequilla.docx'],mobile=True,modify=self.format_note)
        rid=self.repo.list_recipes(MealType.COMIDA)[0]['id']; self.assertEqual(self.repo.note_for(rid).format,'html'); self.assertIn('Preparar y cocer.',self.repo.note_for(rid).content)
    def test_rich_preparation_cancel_preview_and_discard_do_not_persist(self):
        before=self.snapshot(); self.run_import([DATA/'receta.txt'],modify=self.format_note,confirm=False); self.assertEqual(self.snapshot(),before); self.run_import([DATA/'receta.txt'],modify=self.format_note,decisions=['discard']); self.assertEqual(self.snapshot(),before)
    def test_rich_preparation_reimport_conserve_and_explicit_replace(self):
        self.run_import([DATA/'receta.txt'],modify=self.format_note); rid=self.repo.list_recipes(MealType.COMIDA)[0]['id']; before=self.repo.note_for(rid)
        def different(d): d.preparation.setPlainText('Nuevo texto'); d.preparation.edit.selectAll(); d.preparation.buttons['underline'].click()
        self.run_import([DATA/'receta.txt'],modify=different); self.assertEqual(self.repo.note_for(rid),before)
        self.run_import([DATA/'receta.txt'],modify=different,replace_note=True); after=self.repo.note_for(rid); self.assertEqual(after.format,'html'); self.assertIn('Nuevo texto',after.content); self.assertIn('underline',after.content); self.assertNotEqual(after,before)

    def test_fix02_mobile_review_custom_unit_commits_original(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from app.ingredient_table import UnitCombo
        path=Path(self.tmp.name)/'unidades.txt';path.write_text('Receta de prueba FIX02\nIngredientes\nArroz: 2 g',encoding='utf-8')
        def modify(d):
            d.table.setCurrentCell(0,2);d.table.editItem(d.table.item(0,2));self.app.processEvents()
            combo=d.table.indexWidget(d.table.currentIndex());self.assertIsInstance(combo,UnitCombo)
            edit=combo.lineEdit();QTest.keyClick(edit,Qt.Key.Key_A,Qt.KeyboardModifier.ControlModifier);QTest.keyClicks(edit,'kg')
        self.run_import([path],mobile=True,modify=modify)
        rid=self.repo.list_recipes(MealType.COMIDA)[0]['id'];row=self.repo.get_recipe(rid)[1][0]
        self.assertEqual((row['quantity_value'],row['unit_raw']),('2','kg'));self.assertNotIn('2 g',row['raw_text'])

    def _selection_window_import_case(self, mobile, unit):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtTest import QTest
        from app.ingredient_table import UnitCombo
        from test_unit_selection_ui import open_window_units, choose_window_option
        backend=QGuiApplication.platformName().lower()
        self._stage(f'subcaso={"móvil" if mobile else "PC"}, backend={backend}')
        expected=os.environ.get('HC_EXPECT_IMPORT_BACKEND')
        if expected: self.assertEqual(backend,expected)
        if os.environ.get('HC_REQUIRE_NATIVE_SELECTION')=='1':
            self.assertEqual(backend,'windows')
        title='Selección móvil' if mobile else 'Selección PC'
        path=Path(self.tmp.name)/('mobile.txt' if mobile else 'pc.txt')
        path.write_text(title+'\nIngredientes\nArroz: 2 ml',encoding='utf-8')
        self._stage('archivo creado')
        def modify(d):
            self._stage('esperar ventana de revisión expuesta')
            self.assertTrue(QTest.qWaitForWindowExposed(d,3000),'Revisión no expuesta')
            self._stage('obtener UnitCombo')
            combo=d.table.cellWidget(0,2)
            self.assertIsInstance(combo,UnitCombo)
            open_window_units(self,combo,trace=self._stage)
            choose_window_option(self,combo,unit,trace=self._stage)
            self.assertEqual(d.table.draft_row(0).quantity,'2')
            self._stage('modelo y cantidad comprobados')
        self.run_import([path],mobile=mobile,modify=modify)
        self._stage('comprobar persistencia SQLite')
        rid=self.repo.find_recipe_id(MealType.COMIDA,title.casefold());self.assertIsNotNone(rid)
        row=self.repo.get_recipe(rid)[1][0]
        self.assertEqual((row['quantity_value'],row['unit_raw']),('2',unit))
        self._stage('persistencia SQLite OK')

    def test_fix02_selection_window_click_pc_and_mobile(self):
        for mobile,unit in ((False,'kg'),(True,'g')):
            with self.subTest(mobile=mobile):
                self._selection_window_import_case(mobile,unit)

    def test_fix02_selection_window_click_pc_only(self):
        self._selection_window_import_case(False,'kg')

    def test_fix02_selection_window_click_mobile_only(self):
        self._selection_window_import_case(True,'g')
