"""Shared ingredient editor: transient, editable unit selector and real preview."""
from dataclasses import replace
from PySide6.QtCore import Qt, QTimer, QEvent, QPersistentModelIndex
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemDelegate, QAbstractItemView, QTableWidget,
    QStyledItemDelegate, QComboBox, QCompleter, QLineEdit, QTableWidgetItem, QLabel, QApplication)
from .modern_controls import ModernComboBox
from .recipe_extraction import IngredientDraft
from .unit_editing import options_for, matching_options, preview


class UnitCompleter(QCompleter):
    """One visible suggestion per option; alias search is accent-insensitive."""
    def __init__(self, combo, name):
        super().__init__(combo)
        self.name=name
        self.matches=QStandardItemModel(self)
        self.setModel(self.matches)
        self.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.setMaxVisibleItems(8)
        combo.lineEdit().textEdited.connect(self.refill)

    def refill(self,text):
        self.matches.clear()
        for o in matching_options(self.name,text) if text.strip() else ():
            self.matches.appendRow(QStandardItem(o.value))
        if self.matches.rowCount():
            self.setCompletionPrefix(text);self.complete()
        else:self.popup().hide()


class UnitCombo(ModernComboBox):
    def __init__(self, parent, name):
        super().__init__(parent)
        self.setObjectName('ingredientUnitEditor')
        self.setAccessibleName('Unidad del ingrediente')
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMaxVisibleItems(10)
        self.setStyleSheet(self.styleSheet()+'''
QComboBox#ingredientUnitEditor {padding:0px 25px 0px 4px;min-height:0px;border-radius:5px;}
QComboBox#ingredientUnitEditor QLineEdit {border:0;padding:0px;background:transparent;}
''')
        for o in options_for(name):
            self.addItem(o.value)
            self.setItemData(self.count()-1, o.group+(' · Equivalencia específica disponible' if o.specific else ' · Recomendada' if o.recommended else '') if o.value else 'Sin unidad', Qt.ItemDataRole.ToolTipRole)
        self.lineEdit().setPlaceholderText('Elegir unidad')
        # Completion candidates have a separate filtered model. Attach it to
        # the line edit, not to the combo index mapping.
        self.setCompleter(None)
        self.unit_completer=UnitCompleter(self,name)
        self.lineEdit().setCompleter(self.unit_completer)


class IngredientDelegate(QStyledItemDelegate):
    def __init__(self, table):
        super().__init__(table); self.table=table

    def createEditor(self,parent,option,index):
        if index.column()==2:
            name=index.siblingAtColumn(0).data(Qt.ItemDataRole.EditRole) or ''
            editor=UnitCombo(parent,name)
            # Popup key events can arrive at either the view or its viewport.
            for widget in (editor.lineEdit(), editor.view(), editor.view().viewport(),
                           editor.unit_completer.popup(), editor.unit_completer.popup().viewport()):
                widget.installEventFilter(self)
            editor.lineEdit().textChanged.connect(self.table.schedule_preview)
        else:
            editor=super().createEditor(parent,option,index)
            if isinstance(editor,QLineEdit):editor.textChanged.connect(self.table.schedule_preview)
        if editor is not None:self.table.track_editor(editor,index)
        return editor

    def setEditorData(self,editor,index):
        if isinstance(editor,UnitCombo):
            text=index.data(Qt.ItemDataRole.EditRole) or ''
            editor.setCurrentIndex(editor.findText(text,Qt.MatchFlag.MatchExactly))
            editor.setEditText(text)
            editor.lineEdit().selectAll()
        else:super().setEditorData(editor,index)

    def setModelData(self,editor,model,index):
        if isinstance(editor,UnitCombo):
            model.setData(index,editor.lineEdit().text(),Qt.ItemDataRole.EditRole)
        else:super().setModelData(editor,model,index)

    def eventFilter(self,obj,event):
        editor=self.table.active_editor
        if editor is None:
            return False
        combo=isinstance(editor,UnitCombo)
        if combo:
            pop=editor.unit_completer.popup()
            view=editor.view()
            owned=obj in (editor,editor.lineEdit(),pop,pop.viewport(),view,view.viewport())
        else:
            owned=obj is editor
        # A closed editor may still receive queued focus/key events until Qt
        # deletes it. Never feed these into the base delegate as a new session.
        if not owned or self.table._transition:
            return False
        event_type=event.type()
        if event_type in (QEvent.Type.ShortcutOverride,QEvent.Type.KeyPress):
            k=event.key()
            if k in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab):
                if event_type==QEvent.Type.ShortcutOverride:
                    event.accept();return True
                backwards=(k==Qt.Key.Key_Backtab or bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                # One path for ordinary line edits and combos, independent of
                # the native visual cursor and popup focus restoration.
                self.table.navigate_editor(editor,-1 if backwards else 1)
                event.accept();return True
        if combo:
            if event_type==QEvent.Type.KeyPress:
                k=event.key()
                if k==Qt.Key.Key_Escape:
                    if pop.isVisible():pop.hide();return True
                    if view.isVisible():editor.hidePopup();return True
                    self.closeEditor.emit(editor,QAbstractItemDelegate.EndEditHint.RevertModelCache);return True
                if k in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and pop.isVisible():
                    # Confirm only an explicit keyboard selection, not the first
                    # suggestion on focus loss. The actual text is the model value.
                    selected=pop.currentIndex()
                    if selected.isValid():editor.setEditText(str(selected.data()))
                    self.table.finish_edit()
                    return True
                if k in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and not view.isVisible():
                    self.table.finish_edit();return True
            if event_type==QEvent.Type.FocusOut and obj in (editor,editor.lineEdit()):
                # Defer only for this exact editor session, never its successor.
                if event.reason()!=Qt.FocusReason.PopupFocusReason:
                    token=self.table._editor_token
                    QTimer.singleShot(0,lambda t=token:self.commit_if_outside(t))
                return False
            # Never let the base delegate treat the child or popup as an editor.
            if obj is not editor:return False
        return super().eventFilter(obj,event)

    def commit_if_outside(self,token):
        if token is not self.table._editor_token or self.table._transition:return
        editor=self.table.active_editor
        if not isinstance(editor,UnitCombo):return
        focus=QApplication.focusWidget()
        if focus is editor or (focus is not None and editor.isAncestorOf(focus)):return
        if editor.view().isVisible() or editor.unit_completer.popup().isVisible():return
        self.table.finish_edit()


class IngredientTable(QTableWidget):
    def __init__(self,rows,columns,parent=None):
        super().__init__(rows,columns,parent)
        self.active_editor=None;self.active_index=None;self._editor_token=None
        self._transition=False
        self.setItemDelegate(IngredientDelegate(self))
        self.preview_label=QLabel('Selecciona un ingrediente para consultar su equivalencia.',self)
        self.preview_label.setWordWrap(True)
        self.preview_label.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_label.setStyleSheet('color:#746d58;font-size:11px;')
        self.preview_label.setAccessibleName('Equivalencia orientativa del ingrediente')
        self._preview_timer=QTimer(self);self._preview_timer.setSingleShot(True);self._preview_timer.setInterval(60)
        self._preview_timer.timeout.connect(self.update_preview)
        self.currentCellChanged.connect(self.schedule_preview);self.itemChanged.connect(self.schedule_preview)

    def track_editor(self,editor,index):
        token=object();self._editor_token=token;self.active_editor=editor;self.active_index=QPersistentModelIndex(index)
        def clear(*args):
            if self._editor_token is token:
                self.active_editor=None;self.active_index=None;self._editor_token=None
        editor.destroyed.connect(clear)

    def closeEditor(self,editor,hint):
        # Never let an obsolete navigation hint move a newly opened cell.
        if self.active_editor is not editor:return
        self.active_editor=None;self.active_index=None;self._editor_token=None
        super().closeEditor(editor,hint)
        self.schedule_preview()

    def _commit_and_close(self,editor):
        # Commit before dismissing either popup: hiding a popup is not an
        # explicit selection and may restore focus or alter its highlight.
        self.commitData(editor)
        if isinstance(editor,UnitCombo) and self.active_editor is editor:
            pop=editor.unit_completer.popup()
            if pop.isVisible():pop.hide()
            if editor.view().isVisible():editor.hidePopup()
        if self.active_editor is editor:
            self.closeEditor(editor,QAbstractItemDelegate.EndEditHint.NoHint)

    def navigate_editor(self,editor,direction):
        if self._transition or self.active_editor is not editor:return
        origin=self.active_index
        if origin is None or not origin.isValid():return
        # Compute the destination from the real editing index BEFORE commit
        # and close. All three columns are editable, in row-major order.
        columns=self.columnCount();rows=self.rowCount()
        if not columns or not rows:return
        offset=origin.row()*columns+origin.column()
        destination=(offset+direction)%(rows*columns)
        row,column=divmod(destination,columns)
        item=self.item(row,column)
        if item is None:return
        self._transition=True
        try:
            self._commit_and_close(editor)
            if self.active_editor is not None:return
            self.setFocus(Qt.FocusReason.BacktabFocusReason if direction<0 else Qt.FocusReason.TabFocusReason)
            self.setCurrentCell(row,column)
            self.scrollToItem(item)
            self.editItem(item)
        finally:self._transition=False

    def finish_edit(self):
        # Programmatic button.click() need not transfer focus from the line edit.
        editor=self.active_editor
        if editor is None or self._transition:return
        self._transition=True
        try:self._commit_and_close(editor)
        finally:self._transition=False

    def add_draft(self,row):
        r=self.rowCount();self.insertRow(r)
        for c,v in enumerate((row.name,row.quantity,row.unit)):
            item=QTableWidgetItem(v)
            if c==0:item.setData(Qt.ItemDataRole.UserRole,replace(row))
            self.setItem(r,c,item)
        return r

    def draft_row(self,r,*,live=False):
        values=[self.item(r,c).text() if self.item(r,c) else '' for c in range(3)]
        if live and self.active_editor is not None and self.active_index is not None and self.active_index.isValid() and self.active_index.row()==r:
            editor=self.active_editor; c=self.active_index.column()
            if isinstance(editor,UnitCombo):values[c]=editor.lineEdit().text()
            elif isinstance(editor,QLineEdit):values[c]=editor.text()
        first=self.item(r,0); baseline=first.data(Qt.ItemDataRole.UserRole) if first else None
        if isinstance(baseline,IngredientDraft) and tuple(values)==(baseline.name,baseline.quantity,baseline.unit):
            return replace(baseline)
        return IngredientDraft(*values)

    def schedule_preview(self,*args):self._preview_timer.start()

    def update_preview(self):
        r=self.currentRow()
        if r<0 or r>=self.rowCount():
            self.preview_label.setText('Selecciona un ingrediente para consultar su equivalencia.');self.preview_label.setToolTip('');return
        p=preview(self.draft_row(r,live=True));self.preview_label.setText(p.text);self.preview_label.setToolTip(p.detail)

    def edit_ingredient(self,row):
        item=self.item(row,0);self.setCurrentCell(row,0);self.scrollToItem(item);self.setFocus();self.editItem(item)
