"""Qt front end for PC import. Extraction and validation remain in services."""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal, Qt, QSize
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer
from .dialogs import QMessageBox
from .ingredient_table import IngredientTable
from .modern_controls import ModernComboBox
from .resources import resource_path
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QComboBox, QLineEdit, QTableWidgetItem, QHeaderView, QPlainTextEdit,
    QProgressBar, QSplitter, QAbstractItemView, QToolButton, QTabWidget)
from .models import MealType, RECIPE_TYPES
from .rich_text_editor import RichTextEditor
from .recipe_notes import RecipeNote
from .recipe_extraction import IngredientDraft, extract_batch, reviewed_recipe

STYLE = '''QDialog {background:#f7f1e7;color:#3f4635;}
QLabel {color:#3f4635;}
QPushButton {background:#fffaf2;color:#4d563c;border:1px solid #ded2c2;border-radius:12px;padding:9px 16px;font-weight:650;}
QPushButton:hover {background:#ede5d7;}
QPushButton:disabled {color:#a7a399;background:#eeeae2;}
QPushButton#primary {background:#4d563c;color:white;}
QPushButton#primary:hover {background:#657054;}
QLineEdit,QComboBox,QPlainTextEdit,QTableWidget {background:#fffdf8;color:#3f4635;border:1px solid #ded2c2;border-radius:8px;padding:5px;selection-background-color:#e4d7c5;selection-color:#3f4635;}
QHeaderView::section {background:#eae2d4;color:#4d563c;border:0;padding:7px;}
'''


def vector_icon(relative):
    renderer = QSvgRenderer(str(resource_path(relative)))
    pixmap = QPixmap(124, 124)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    return QIcon(pixmap) if renderer.isValid() else QIcon()


def button(text, primary=False):
    b = QPushButton(text)
    if primary: b.setObjectName('primary')
    return b


class SourceChoiceDialog(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle('HEMOS PENSADO')
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(420)
        self.source = None
        layout=QVBoxLayout(self); layout.setContentsMargins(26,24,26,24); layout.setSpacing(14)
        title=QLabel('¿Desde dónde cargamos las recetas?'); title.setStyleSheet('font-size:20px;font-weight:700;')
        layout.addWidget(title)
        row=QHBoxLayout(); row.setSpacing(18)
        self.pc_button=QToolButton(); self.mobile_button=QToolButton()
        for b, label, asset in ((self.pc_button,'CARGAR DESDE PC','monitor.svg'),(self.mobile_button,'CARGAR DESDE MÓVIL','mobile.svg')):
            b.setText(label); b.setAccessibleName(label); b.setIcon(vector_icon('assets/icons/'+asset))
            b.setIconSize(QSize(62,62)); b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setFixedSize(210,190)
            b.setStyleSheet('QToolButton {background:#fffaf2;color:#4d563c;border:1px solid #ded2c2;border-radius:18px;font-size:14px;font-weight:650;padding:12px;} QToolButton:hover {background:#ede5d7;border-color:#a29d82;} QToolButton:disabled {background:#eeeae2;color:#928d80;}')
            row.addWidget(b)
        layout.addLayout(row)
        self.mobile_button.setEnabled(True)
        note=QLabel('PC y móvil deben estar en la misma red privada para la carga por QR.')
        note.setWordWrap(True)
        cancel=button('CANCELAR')
        layout.addWidget(note); layout.addWidget(cancel)
        self.pc_button.clicked.connect(self.choose_pc); self.mobile_button.clicked.connect(self.choose_mobile); cancel.clicked.connect(self.reject)
    def choose_pc(self):
        self.source='pc'; self.accept()
    def choose_mobile(self):
        self.source='mobile'; self.accept()


class MealChoiceDialog(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent); self.setStyleSheet(STYLE); self.setWindowTitle('Tipo de receta')
        self.meal_type=None
        layout=QVBoxLayout(self); layout.setContentsMargins(24,22,24,22); layout.setSpacing(12)
        label=QLabel('¿A qué grupo pertenecen los documentos e imágenes?\nPodrás corregir cada receta en la revisión. Los Excel conservan su propio grupo.')
        label.setWordWrap(True); layout.addWidget(label)
        row=QHBoxLayout()
        for kind in RECIPE_TYPES:
            b=button(kind.value,True); b.clicked.connect(lambda checked=False,k=kind:self.choose(k)); row.addWidget(b)
        layout.addLayout(row)
        cancel=button('CANCELAR'); cancel.clicked.connect(self.reject); layout.addWidget(cancel)
    def choose(self,kind): self.meal_type=kind; self.accept()


class ExtractionWorker(QThread):
    progress=Signal(int,int,str)
    result=Signal(object)
    failed=Signal(str)
    def __init__(self,paths,service,default,parent=None):
        super().__init__(parent); self.paths=paths; self.service=service; self.default=default
    def run(self):
        try:
            self.result.emit(extract_batch(self.paths,self.service,self.default,
                self.progress.emit,self.isInterruptionRequested))
        except Exception as exc:
            self.failed.emit(str(exc))


class ExtractionDialog(QDialog):
    def __init__(self,paths,service,default,parent=None):
        super().__init__(parent); self.setStyleSheet(STYLE); self.setWindowTitle('Leyendo recetas')
        self.setMinimumWidth(440); self.outcome=None; self.error=None; self.cancelled=False
        layout=QVBoxLayout(self); layout.setContentsMargins(24,24,24,24)
        self.label=QLabel('Preparando lectura…'); self.label.setWordWrap(True); layout.addWidget(self.label)
        self.bar=QProgressBar(); self.bar.setRange(0,len(paths)); layout.addWidget(self.bar)
        self.cancel_button=button('CANCELAR'); layout.addWidget(self.cancel_button)
        self.worker=ExtractionWorker(paths,service,default,self)
        self.worker.progress.connect(self.update_progress); self.worker.result.connect(self.set_result)
        self.worker.failed.connect(self.set_error); self.worker.finished.connect(self.done_worker)
        self.cancel_button.clicked.connect(self.cancel); self.worker.start()
    def update_progress(self,i,n,p):
        if not self.cancelled:
            self.label.setText(f'Procesando archivo {i} de {n}…\n{p}'); self.bar.setValue(i-1)
    def set_result(self,result): self.outcome=result
    def set_error(self,error): self.error=error
    def done_worker(self):
        self.worker.wait(); self.bar.setValue(self.bar.maximum())
        if self.cancelled or self.error: super().reject()
        else: self.accept()
    def cancel(self):
        self.cancelled=True; self.worker.requestInterruption(); self.cancel_button.setEnabled(False)
        self.label.setText('Cancelando al terminar la lectura en curso…')
    def reject(self):
        if self.worker.isRunning(): self.cancel()
        else: super().reject()
    def closeEvent(self,event):
        if self.worker.isRunning(): self.cancel(); event.ignore()
        else: super().closeEvent(event)


class RecipeReviewDialog(QDialog):
    def __init__(self,drafts,parent=None,edit_mode=False):
        super().__init__(parent); self.setStyleSheet(STYLE); self.setWindowTitle('Revisión de recetas')
        self.resize(1000,690); self.setMinimumSize(780,530)
        self.drafts=drafts; self.edit_mode=edit_mode; self.index=0; self.states=['Pendiente']*len(drafts); self.approved_recipes=[]
        layout=QVBoxLayout(self); layout.setContentsMargins(20,18,20,18); layout.setSpacing(9)
        self.heading=QLabel(); self.heading.setStyleSheet('font-size:19px;font-weight:700;'); layout.addWidget(self.heading)
        self.warning=QLabel(); self.warning.setWordWrap(True); self.warning.setStyleSheet('color:#98633d;'); layout.addWidget(self.warning)
        nav=QHBoxLayout(); self.previous=button('← Anterior'); self.next=button('Siguiente →'); self.state=QLabel()
        self.state.setStyleSheet('font-size:13px;font-weight:650;'); nav.addWidget(self.previous); nav.addWidget(self.state,1); nav.addWidget(self.next); layout.addLayout(nav)
        form=QHBoxLayout(); self.name=QLineEdit(); self.name.setMaxLength(1000000); self.name.setPlaceholderText('Nombre de receta'); self.name.setAccessibleName('Nombre de receta')
        self.kind=ModernComboBox(); self.kind.addItems(['Elegir tipo']+[kind.value for kind in RECIPE_TYPES]); self.kind.setAccessibleName('Tipo de receta')
        self.kcal=QLineEdit(); self.kcal.setPlaceholderText('Opcional'); self.kcal.setAccessibleName('Kcal'); self.kcal.setMaximumWidth(110)
        form.addWidget(QLabel('Receta')); form.addWidget(self.name,1); form.addWidget(self.kind); form.addWidget(QLabel('Kcal')); form.addWidget(self.kcal); layout.addLayout(form)
        split=QSplitter(Qt.Orientation.Horizontal)
        self.table=IngredientTable(0,4); self.table.setHorizontalHeaderLabels(['Ingrediente','Cantidad','Unidad','Texto de origen'])
        self.table.verticalHeader().hide(); self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        for col in (1,2): self.table.horizontalHeader().setSectionResizeMode(col,QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        split.addWidget(self.table)
        self.text_tabs=QTabWidget()
        self.preparation=RichTextEditor()
        self.raw=QPlainTextEdit(); self.raw.setReadOnly(True); self.raw.setPlaceholderText('Texto extraído del archivo')
        self.text_tabs.addTab(self.preparation,'Preparación y anotaciones'); self.text_tabs.addTab(self.raw,'Texto original')
        split.addWidget(self.text_tabs); split.setSizes([590,390]); layout.addWidget(split,1)
        rows=QHBoxLayout(); add=button('+ Ingrediente'); delete=button('Eliminar fila'); rows.addWidget(add); rows.addWidget(delete); rows.addStretch(); layout.addLayout(rows)
        actions=QHBoxLayout(); self.discard=button('DESCARTAR RECETA'); self.approve=button('APROBAR RECETA',True); cancel=button('CANCELAR')
        for b in (self.discard,self.approve,cancel): actions.addWidget(b)
        layout.addLayout(actions)
        self.previous.clicked.connect(lambda:self.navigate(-1)); self.next.clicked.connect(lambda:self.navigate(1)); add.clicked.connect(lambda:self.add_row(IngredientDraft(), edit=True)); delete.clicked.connect(self.remove_rows)
        self.approve.clicked.connect(self.approve_current); self.discard.clicked.connect(self.discard_current); cancel.clicked.connect(self.reject)
        self.name.textChanged.connect(self.mark_pending); self.kcal.textChanged.connect(self.mark_pending); self.kind.currentIndexChanged.connect(self.mark_pending); self.table.itemChanged.connect(self.mark_pending); self.preparation.textChanged.connect(self.mark_pending)
        self._loading=False; self.load_current()
        if edit_mode:
            self.setWindowTitle('HEMOS EDITADO'); self.previous.hide(); self.next.hide(); self.state.hide(); self.discard.hide()
            self.text_tabs.setTabVisible(1,False); self.approve.setText('GUARDAR CAMBIOS')
            self.approve.clicked.disconnect(self.approve_current); self.approve.clicked.connect(self.save_edit)
    def save_edit(self):
        self.capture()
        try: self.approved_recipes=[reviewed_recipe(self.drafts[0])]
        except Exception as exc: QMessageBox.warning(self,'Revisar receta',str(exc)); return
        self.accept()
    def mark_pending(self,*args):
        if not getattr(self,'_loading',True):
            self.states[self.index]='Pendiente'; self.update_state()
    def add_row(self,row, *, edit=False):
        if edit:self.table.finish_edit()
        r=self.table.rowCount(); self.table.insertRow(r)
        for c,v in enumerate((row.name,row.quantity,row.unit,row.raw)):
            item=QTableWidgetItem(v)
            if c==3: item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if c==0: item.setData(Qt.ItemDataRole.UserRole, [row.name,row.quantity,row.unit])
            self.table.setItem(r,c,item)
        self.mark_pending()
        if edit:self.table.edit_ingredient(r)
    def remove_rows(self):
        self.table.finish_edit()
        for r in sorted({i.row() for i in self.table.selectedIndexes()},reverse=True): self.table.removeRow(r)
        self.mark_pending()
    def capture(self):
        self.table.finish_edit()
        d=self.drafts[self.index]; d.name=self.name.text(); d.kcal=self.kcal.text(); d.meal_type=MealType(self.kind.currentText()) if self.kind.currentIndex() else None
        note=self.preparation.note(); d.preparation=note.content; d.preparation_format=note.format
        rows=[]
        for r in range(self.table.rowCount()):
            values=[self.table.item(r,c).text() if self.table.item(r,c) else '' for c in range(4)]
            first=self.table.item(r,0)
            if self.edit_mode and first is not None and first.data(Qt.ItemDataRole.UserRole)!=values[:3]:
                values[3]=''  # regenerate stale source text when editing structured fields
            rows.append(IngredientDraft(*values))
        d.ingredients=rows
    def load_current(self):
        self._loading=True; d=self.drafts[self.index]
        self.heading.setText(f'Receta {self.index+1} de {len(self.drafts)} · {d.source}')
        self.warning.setText(' · '.join(d.warnings) or 'Comprueba los datos con el documento antes de aprobar.')
        self.name.setText(d.name); self.kcal.setText(d.kcal); self.kind.setCurrentIndex(0 if d.meal_type is None else self.kind.findText(d.meal_type.value))
        self.raw.setPlainText(d.source_text); self.preparation.load_note(RecipeNote(d.preparation,d.preparation_format)); self.table.setRowCount(0)
        for row in d.ingredients: self.add_row(row)
        self._loading=False; self.previous.setEnabled(self.index>0); self.next.setEnabled(self.index+1<len(self.drafts)); self.update_state()
    def update_state(self):
        self.state.setText(f'{self.states[self.index]} · Aprobadas: {self.states.count("Aprobada")} · Descartadas: {self.states.count("Descartada")} · Pendientes: {self.states.count("Pendiente")}')
    def navigate(self,delta):
        target = self.index + delta
        if 0 <= target < len(self.drafts):
            self.capture(); self.index=target; self.load_current()
    def approve_current(self):
        self.capture()
        try: reviewed_recipe(self.drafts[self.index])
        except Exception as exc: QMessageBox.warning(self,'Revisar receta',str(exc)); return
        self.states[self.index]='Aprobada'; self.advance_or_finish()
    def discard_current(self):
        self.capture(); self.states[self.index]='Descartada'; self.advance_or_finish()
    def advance_or_finish(self):
        # Scan the remaining pending decisions circularly. Manual navigation
        # does not make decisions, so a pending draft may precede this one.
        for offset in range(1, len(self.drafts)+1):
            target = (self.index + offset) % len(self.drafts)
            if self.states[target] == 'Pendiente':
                self.index = target
                self.load_current()
                return
        self.update_state()
        approved = []
        for i, (draft, state) in enumerate(zip(self.drafts, self.states)):
            if state == 'Aprobada':
                try:
                    approved.append(reviewed_recipe(draft))
                except Exception as exc:
                    self.states[i] = 'Pendiente'; self.index = i; self.load_current()
                    QMessageBox.warning(self,'Revisar receta',str(exc)); return
        self.approved_recipes = approved
        self.accept()

    def reject(self):
        self.approved_recipes = []
        super().reject()
