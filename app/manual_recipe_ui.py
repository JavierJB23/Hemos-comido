"""Manual recipe entry: same model, HTML editor and transactional library service."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,
    QTableWidgetItem,QHeaderView,QAbstractItemView,QSplitter,QWidget)
from .dialogs import QMessageBox
from .ingredient_table import IngredientTable
from .branding import application_icon
from .import_review_ui import STYLE,button
from .modern_controls import ModernComboBox
from .models import MealType, RECIPE_TYPES
from .recipe_extraction import RecipeDraft,IngredientDraft
from .rich_text_editor import RichTextEditor


class ManualRecipeDialog(QDialog):
    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service=service;self.recipe_id=None
        self.setWindowTitle('HEMOS REDACTADO');self.setWindowIcon(application_icon())
        self.setStyleSheet(STYLE+'QTableWidget::item {padding:5px;}')
        self.setMinimumSize(720,550);self.resize(920,740)
        root=QVBoxLayout(self);root.setContentsMargins(24,18,24,18);root.setSpacing(10)
        title=QLabel('HEMOS REDACTADO');title.setStyleSheet('font-size:25px;font-weight:800;color:#4d563c;');root.addWidget(title)
        subtitle=QLabel('Una nueva receta para nuestra biblioteca');subtitle.setStyleSheet('color:#746d58;font-size:13px;');root.addWidget(subtitle)
        form=QHBoxLayout()
        self.name=QLineEdit(); self.name.setMaxLength(1000000);self.name.setPlaceholderText('Nombre de la receta');self.name.setAccessibleName('Nombre de la receta')
        self.kind=ModernComboBox();self.kind.addItems(['Elegir categoría']+[k.value for k in RECIPE_TYPES]);self.kind.setAccessibleName('Categoría')
        self.kcal=QLineEdit();self.kcal.setPlaceholderText('Opcional');self.kcal.setMaximumWidth(105);self.kcal.setAccessibleName('Kcal')
        for label,widget,stretch in [('Nombre',self.name,1),('Categoría',self.kind,0),('Kcal',self.kcal,0)]:
            column=QVBoxLayout();column.setSpacing(4);column.addWidget(QLabel(label));column.addWidget(widget);form.addLayout(column,stretch)
        root.addLayout(form)
        split=QSplitter(Qt.Orientation.Vertical);split.setChildrenCollapsible(False);split.setHandleWidth(8)
        ingredients=QWidget();il=QVBoxLayout(ingredients);il.setContentsMargins(0,0,0,0);il.setSpacing(5)
        heading=QHBoxLayout();label=QLabel('INGREDIENTES');label.setStyleSheet('font-weight:750;color:#4d563c;');heading.addWidget(label);heading.addStretch()
        self.add_button=button('+ Ingrediente');self.remove_button=button('Eliminar fila');heading.addWidget(self.add_button);heading.addWidget(self.remove_button);il.addLayout(heading)
        self.table=IngredientTable(0,3);self.table.setHorizontalHeaderLabels(['Ingrediente','Cantidad','Unidad']);self.table.verticalHeader().hide();self.table.setAlternatingRowColors(True);self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked|QAbstractItemView.EditTrigger.SelectedClicked|QAbstractItemView.EditTrigger.EditKeyPressed|QAbstractItemView.EditTrigger.AnyKeyPressed)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        for c in (1,2):self.table.horizontalHeader().setSectionResizeMode(c,QHeaderView.ResizeMode.Interactive);self.table.setColumnWidth(c,150)
        self.table.verticalHeader().setDefaultSectionSize(34);self.table.setMinimumHeight(100);il.addWidget(self.table,1)
        hint=QLabel('Cantidad opcional: escribe un número, «al gusto», «opcional» o déjala vacía.');hint.setWordWrap(True);hint.setStyleSheet('color:#746d58;font-size:11px;');il.addWidget(hint)
        split.addWidget(ingredients)
        preparation=QWidget();pl=QVBoxLayout(preparation);pl.setContentsMargins(0,0,0,0);pl.setSpacing(5)
        label=QLabel('PREPARACIÓN Y ANOTACIONES');label.setStyleSheet('font-weight:750;color:#4d563c;');pl.addWidget(label)
        self.preparation=RichTextEditor();self.preparation.edit.setPlaceholderText('Paso a paso, consejos y observaciones…');pl.addWidget(self.preparation,1)
        preparation.setMinimumHeight(180);split.addWidget(preparation);split.setSizes([250,300]);root.addWidget(split,1)
        actions=QHBoxLayout();actions.addStretch();self.cancel_button=button('CANCELAR');self.save_button=button('GUARDAR RECETA',True);actions.addWidget(self.cancel_button);actions.addWidget(self.save_button);root.addLayout(actions)
        self.add_button.clicked.connect(lambda: self.add_row(edit=True));self.remove_button.clicked.connect(self.remove_rows);self.cancel_button.clicked.connect(self.reject);self.save_button.clicked.connect(self.save_recipe)
        for b in (self.add_button,self.remove_button,self.cancel_button,self.save_button):b.setAutoDefault(False)
        self.add_row();self.name.setFocus()

    def add_row(self, *, edit=False):
        self.table.finish_edit()
        r=self.table.rowCount();self.table.insertRow(r)
        for c in range(3):self.table.setItem(r,c,QTableWidgetItem(''))
        self.table.setCurrentCell(r,0)
        if edit:self.table.edit_ingredient(r)

    def remove_rows(self):
        self.table.finish_edit()
        for r in sorted({i.row() for i in self.table.selectedIndexes()},reverse=True):self.table.removeRow(r)
        if self.table.rowCount()==0:self.add_row()

    def draft(self):
        rows=[]
        for r in range(self.table.rowCount()):
            values=[self.table.item(r,c).text().strip() if self.table.item(r,c) else '' for c in range(3)]
            if any(values):rows.append(IngredientDraft(*values))
        note=self.preparation.note()
        return RecipeDraft('HEMOS REDACTADO',self.name.text(),self.kcal.text(),MealType(self.kind.currentText()) if self.kind.currentIndex()>0 else None,rows,preparation=note.content,preparation_format=note.format,allow_unitless=True,allow_unquantified=True)

    def save_recipe(self):
        if self.recipe_id is not None:return
        self.table.finish_edit()
        # Read the committed values, including the last active cell.
        try:
            self.recipe_id=self.service.create(self.draft())
        except Exception as exc:
            QMessageBox.warning(self,'HEMOS REDACTADO',str(exc));return
        self.accept()

    def reject(self):
        self.table.finish_edit()
        # Never save incomplete drafts or a partially populated recipe.
        if self.recipe_id is None and (self.name.text().strip() or self.kcal.text().strip() or self.kind.currentIndex()>0 or self.preparation.toPlainText().strip() or any(self.table.item(r,c) and self.table.item(r,c).text().strip() for r in range(self.table.rowCount()) for c in range(3))):
            if QMessageBox.question(self,'HEMOS REDACTADO','¿Descartamos la receta sin guardar?',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        super().reject()
