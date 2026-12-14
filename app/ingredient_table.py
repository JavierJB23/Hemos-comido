"""Persistent ingredient fields and a single, in-dialog unit suggestion list.

The QTableWidget items are the draft's source of truth. Cell widgets live for
that row's lifetime, not for each keypress. No native item-editor navigation,
QCompleter popup windows, deferred focus handoffs or event replay are used.
"""
from dataclasses import replace
import logging

from PySide6.QtCore import Qt, QEvent, QPersistentModelIndex, QModelIndex, QPoint, QObject
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemView, QTableWidget, QComboBox,
    QLineEdit, QTableWidgetItem, QLabel, QApplication, QListView, QStyle,
    QStyleOptionComboBox, QFrame, QWidget)
from .modern_controls import ModernComboBox
from .recipe_extraction import IngredientDraft
from .unit_editing import options_for, matching_options, compact_preview, is_qualitative_option


log = logging.getLogger(__name__)


def _option_tip(option):
    return (option.group + (' · Equivalencia específica disponible' if option.specific
            else ' · Recomendada' if option.recommended else '')) if option.value else 'Sin unidad'


class _SuggestionView(QListView):
    """Keep the press/release transaction alive until QListView emits clicked."""
    def __init__(self, controller, parent):
        super().__init__(parent)
        self.controller = controller

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.controller.mouse_selecting = True
            log.debug('suggestions press index=%s', self.indexAt(event.position().toPoint()).row())
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        log.debug('suggestions release index=%s', self.indexAt(event.position().toPoint()).row())
        try:
            super().mouseReleaseEvent(event)
        finally:
            if event.button() == Qt.MouseButton.LeftButton:
                self.controller.mouse_selecting = False


class UnitSuggestions:
    """One ordinary child view per table, used for both search and full list.

    It is intentionally not a Qt.Popup/QCompleter or a separate window. The
    keyboard remains with the owning combo; mouse selection is explicit.
    """
    def __init__(self, table):
        self.table = table
        self.owner = None
        self.mode = None
        self.keyboard_selected = False
        self.mouse_selecting = False
        self._view = _SuggestionView(self, table.window())
        self._view.setObjectName('ingredientUnitSuggestions')
        self._view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._view.viewport().setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._view.setFrameShape(QFrame.Shape.StyledPanel)
        self._view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._view.setStyleSheet('''QListView#ingredientUnitSuggestions {background:#fffaf1;color:#3f4635;
            border:1px solid #b48e69;border-radius:5px;outline:0;selection-background-color:#e4d7c5;
            selection-color:#3f4635;} QListView#ingredientUnitSuggestions::item {min-height:26px;padding:3px 7px;}''')
        self.model = QStandardItemModel(self._view)
        self._view.setModel(self.model)
        self._view.clicked.connect(self.choose)
        self._view.hide()

    def popup(self):
        return self._view

    def show(self, combo, mode, text=''):
        name = combo.ingredient_name()
        options = matching_options(name, text) if mode == 'search' and text.strip() else (
            options_for(name) if mode == 'all' else ())
        if not options:
            self.hide(); return
        self.owner, self.mode = combo, mode
        self.mouse_selecting = False
        self.keyboard_selected = False
        self.model.clear()
        for option in options:
            item = QStandardItem(option.value)
            item.setToolTip(_option_tip(option))
            item.setEditable(False)
            self.model.appendRow(item)
        self._view.setCurrentIndex(QModelIndex())
        self._view.clearSelection()
        parent = self._view.parentWidget()
        anchor = combo.mapTo(parent, QPoint(0, 0))
        bounds = parent.rect()
        row_height = max(28, self._view.sizeHintForRow(0))
        desired = min(8 if mode == 'search' else 10, len(options)) * row_height + 6
        below = bounds.bottom() - anchor.y() - combo.height() - 3
        above = anchor.y() - 3
        use_below = below >= desired or below >= above
        height = max(1, min(desired, below if use_below else above))
        width = min(max(combo.width(), 240), max(1, bounds.width() - 6))
        x = max(3, min(anchor.x(), bounds.width() - width - 3))
        y = anchor.y() + combo.height() if use_below else anchor.y() - height
        self._view.setGeometry(x, max(0, y), width, height)
        self._view.show()
        self._view.raise_()
        log.debug('suggestions show mode=%s count=%d', mode, len(options))

    def hide(self, reason="explicit close"):
        if self.owner is not None:
            log.debug("suggestions hide mode=%s owner=%x reason=%s", self.mode, id(self.owner), reason)
        self.mouse_selecting = False
        self.owner = None
        self.mode = None
        self.keyboard_selected = False
        self._view.hide()

    def move(self, delta):
        count = self.model.rowCount()
        if not count: return
        current = self._view.currentIndex()
        row = current.row() + delta if self.keyboard_selected and current.isValid() else (0 if delta > 0 else count - 1)
        self.keyboard_selected = True
        index = self.model.index(max(0, min(count - 1, row)), 0)
        self._view.setCurrentIndex(index)
        self._view.scrollTo(index)

    def choose(self, index):
        combo = self.owner
        if (combo is None or not index.isValid() or index.model() is not self.model
                or not self._view.isVisible() or self.table._cell(combo) is not combo):
            log.debug('suggestion ignored: no live owner/index')
            return
        value = str(index.data())
        log.debug('suggestion choose owner=%x index=%d value=%r', id(combo), index.row(), value)
        self.table.confirm_unit(combo, value)
        self.hide('selection confirmed')
        combo.lineEdit().setFocus(Qt.FocusReason.OtherFocusReason)
        log.debug('suggestion confirmed explicitly')


class UnitCombo(ModernComboBox):
    def __init__(self, table, index, parent):
        super().__init__(parent)
        self._table = table
        self._ingredient_index = QPersistentModelIndex(index)
        self.unit_completer = table.suggestions  # shared controller, NOT QCompleter
        self.setObjectName('ingredientUnitEditor')
        self.setAccessibleName('Unidad del ingrediente')
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        # No native completion/index selection, including on focus loss.
        # The editable text is independent of the (empty) native item model;
        # options exist only in the shared suggestion view.
        self.setCompleter(None)
        self.lineEdit().setCompleter(None)
        self.setMaxVisibleItems(10)
        self.setMinimumWidth(0)
        self.setStyleSheet(self.styleSheet()+'''
QComboBox#ingredientUnitEditor {padding:0px 25px 0px 4px;min-height:0px;border-radius:5px;}
QComboBox#ingredientUnitEditor[hcCurrent="true"] {border-color:#75825a;}
QComboBox#ingredientUnitEditor QLineEdit {border:0;padding:0px;background:transparent;}
''')
        self.lineEdit().setPlaceholderText('Elegir unidad')
        self.lineEdit().textEdited.connect(self.search)

    def ingredient_name(self):
        idx = self._ingredient_index
        item = self._table.item(idx.row(), 0) if idx.isValid() else None
        return item.text() if item is not None else ''

    def search(self, text):
        if self._table.active_editor is self:
            self.unit_completer.show(self, 'search', text)

    def showPopup(self):
        # Override the virtual QComboBox method as well as handling its arrow
        # in the table filter. No QComboBoxPrivateContainer is shown.
        if not hasattr(self, '_table'): return
        self._table.activate_cell(self, select_all=False)
        if self.unit_completer.owner is self and self.unit_completer.mode == 'all':
            self.unit_completer.hide()
        else:
            self.unit_completer.show(self, 'all')

    def hidePopup(self):
        if hasattr(self, 'unit_completer') and self.unit_completer.owner is self:
            self.unit_completer.hide()

    def wheelEvent(self, event):
        event.ignore()


class _IngredientInputRouter(QObject):
    """One dialog-scoped keyboard router, before widget/native filters."""
    def eventFilter(self, obj, event):
        return self.parent().route_event(obj, event)


class IngredientTable(QTableWidget):
    def __init__(self, rows, columns, parent=None):
        super().__init__(rows, columns, parent)
        self.active_editor = None
        self.active_index = None
        self._editor_token = None
        self._suggestions = None
        self._filter_installed = False
        self._router = _IngredientInputRouter(self)
        self._session_start_text = None
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setTabKeyNavigation(False)
        self.preview_label = QLabel('', self)
        self.preview_label.setWordWrap(False)
        self.preview_label.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_label.setStyleSheet('color:#746d58;font-size:11px;')
        self.preview_label.setAccessibleName('Equivalencia orientativa del ingrediente')
        # A preview is a cheap, synchronous projection of the selected draft
        # row. No queued timer can outlive a row, a draft or a dialog.
        self.currentCellChanged.connect(self._selection_changed)
        self.itemChanged.connect(self._model_changed)
        self.verticalScrollBar().valueChanged.connect(self._hide_suggestions)
        self.horizontalScrollBar().valueChanged.connect(self._hide_suggestions)
        self.horizontalHeader().sectionResized.connect(self._hide_suggestions)

    @property
    def suggestions(self):
        if self._suggestions is None:
            self._suggestions = UnitSuggestions(self)
        return self._suggestions

    def showEvent(self, event):
        super().showEvent(event)
        app = QApplication.instance()
        if not self._filter_installed and app is not None:
            app.installEventFilter(self._router)
            app.focusChanged.connect(self._focus_changed)
            self._filter_installed = True
            self._focus_changed(None, app.focusWidget())
        self.update_preview('table shown')

    def hideEvent(self, event):
        self.finish_edit()
        self._clear_active()
        app = QApplication.instance()
        if self._filter_installed and app is not None:
            app.removeEventFilter(self._router)
            app.focusChanged.disconnect(self._focus_changed)
            self._filter_installed = False
        super().hideEvent(event)

    def _hide_suggestions(self, *args):
        if self._suggestions is not None: self._suggestions.hide()

    def _cell(self, obj):
        # Resolve the actual receiver, including the editable combo's child.
        # A persistent model index survives insertion/removal above its row.
        while isinstance(obj, QWidget) and obj is not self:
            idx = getattr(obj, '_ingredient_index', None)
            if idx is not None and idx.isValid() and self.cellWidget(idx.row(), idx.column()) is obj:
                return obj
            obj = obj.parentWidget()
        return None

    def _is_suggestion_widget(self, obj):
        return (self._suggestions is not None and isinstance(obj, QWidget)
                and (obj is self._suggestions.popup() or self._suggestions.popup().isAncestorOf(obj)))

    def _in_suggestions(self, obj):
        return self._is_suggestion_widget(obj) and self._suggestions.owner is not None

    def _clear_active(self):
        if self.active_editor is not None: log.debug('cell session ended')
        self.active_editor = self.active_index = self._editor_token = None
        self._session_start_text = None

    def _select(self, editor):
        idx = editor._ingredient_index
        if not idx.isValid() or self.item(idx.row(), idx.column()) is None: return False
        if self.active_editor is not editor:
            self._hide_suggestions()
            self.active_editor = editor
            self.active_index = QPersistentModelIndex(idx)
            self._editor_token = object()
            self._session_start_text = self.item(idx.row(), idx.column()).text()
            log.debug('cell session started row=%d column=%d widget=%s', idx.row(), idx.column(), type(editor).__name__)
        if (self.currentRow() != idx.row() or self.currentColumn() != idx.column()
                or not self.selectionModel().isSelected(self.model().index(idx.row(), idx.column()))):
            self.setCurrentCell(idx.row(), idx.column())
        self.update_preview('cell selected')
        return True

    @staticmethod
    def _mark_current(widget, current):
        if widget is None or widget.property('hcCurrent') == current: return
        widget.setProperty('hcCurrent', current)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

    def _selection_changed(self, row, column, previous_row, previous_column):
        if previous_row >= 0 and previous_column >= 0:
            self._mark_current(self.cellWidget(previous_row, previous_column), False)
        if row >= 0 and column >= 0:
            self._mark_current(self.cellWidget(row, column), True)
        log.debug('currentCellChanged (%d,%d)->(%d,%d)', previous_row, previous_column, row, column)
        if self.active_index is not None and (not self.active_index.isValid() or
                (row, column) != (self.active_index.row(), self.active_index.column())):
            self._hide_suggestions()
            self._clear_active()
        self.update_preview('selection changed')

    def _focus_changed(self, old, new):
        editor = self._cell(new)
        if editor is not None:
            self._select(editor)
        elif not self._in_suggestions(new):
            # Native window dispatch can temporarily report no focus; a list
            # click must complete before we discard its owner.
            if self._suggestions is not None and self._suggestions.owner is not None:
                if new is None or self._suggestions.mouse_selecting:
                    log.debug('focus change ignored during suggestion interaction')
                    return
            self._hide_suggestions()
            self._clear_active()

    def activate_cell(self, editor, *, select_all=True):
        if editor is None or not self._select(editor): return
        idx = editor._ingredient_index
        self.scrollToItem(self.item(idx.row(), idx.column()))
        target = editor.lineEdit() if isinstance(editor, UnitCombo) else editor
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        if select_all: target.selectAll()
        log.debug('activate cell (%d,%d) actual_focus=%s', idx.row(), idx.column(), type(QApplication.focusWidget()).__name__)

    def navigate_editor(self, editor, direction):
        # The only Tab/Backtab route. No closeEditor, native EditNextItem,
        # timer, queued event, replay, or widget destruction is involved.
        idx = editor._ingredient_index
        if not idx.isValid() or self._cell(editor) is not editor: return
        columns, rows = self.columnCount(), self.rowCount()
        if not columns or not rows: return
        row, column = divmod((idx.row()*columns + idx.column() + direction) % (rows*columns), columns)
        log.debug('navigate_editor (%d,%d)->(%d,%d)', idx.row(), idx.column(), row, column)
        self._hide_suggestions()
        self.activate_cell(self.cellWidget(row, column))

    def route_event(self, obj, event):
        kind = event.type()
        if kind not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick,
                        QEvent.Type.MouseButtonRelease, QEvent.Type.KeyPress, QEvent.Type.KeyRelease,
                        QEvent.Type.ShortcutOverride, QEvent.Type.WindowDeactivate):
            return False
        if not self.isVisible(): return False
        editor = self._cell(obj)
        in_list = self._in_suggestions(obj)
        if in_list: editor = self._suggestions.owner
        if kind == QEvent.Type.WindowDeactivate:
            if obj is self.window(): self._hide_suggestions()
            return False
        if kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
            # A native QWindow receives the mouse event BEFORE Qt forwards it
            # to the child widget. It is not evidence of an outside click.
            # Never hide or consume the event here; classify the QWidget delivery.
            log.debug('mouse %s receiver=%s#%x global=%s in_list=%s owner=%s',
                      kind.name, type(obj).__name__, id(obj), event.globalPosition().toPoint(),
                      in_list, id(self._suggestions.owner) if self._suggestions and self._suggestions.owner else None)
            if not isinstance(obj, QWidget):
                return False
            if in_list: return False
            # Ignored child mouse events can also propagate to the dialog.
            # An ancestor delivery within the visible list is not an outside click.
            if self._suggestions is not None and self._suggestions.owner is not None:
                view = self._suggestions.popup()
                if (view.isVisible() and obj.isAncestorOf(view)
                        and view.rect().contains(view.mapFromGlobal(event.globalPosition().toPoint()))):
                    return False
            if kind != QEvent.Type.MouseButtonRelease:
                self._hide_suggestions_if_other(editor)
                if editor is not None: self._select(editor)
            if editor is not None:
                # Handle the real arrow without opening Qt's native popup.
                if isinstance(editor, UnitCombo) and obj is editor and event.button() == Qt.MouseButton.LeftButton:
                    opt = QStyleOptionComboBox(); editor.initStyleOption(opt)
                    arrow = editor.style().subControlRect(QStyle.ComplexControl.CC_ComboBox, opt,
                              QStyle.SubControl.SC_ComboBoxArrow, editor)
                    if arrow.contains(event.position().toPoint()):
                        if kind != QEvent.Type.MouseButtonRelease: editor.showPopup()
                        event.accept(); return True
            return False
        if editor is None:
            if (kind == QEvent.Type.KeyRelease and self._is_suggestion_widget(obj)
                    and event.key() in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab, Qt.Key.Key_Escape,
                                        Qt.Key.Key_Return, Qt.Key.Key_Enter)):
                event.accept(); return True
            return False
        key = event.key()
        traversal = key in (Qt.Key.Key_Tab, Qt.Key.Key_Backtab)
        combo = isinstance(editor, UnitCombo)
        popup_keys = combo and key in (Qt.Key.Key_F4, Qt.Key.Key_Up, Qt.Key.Key_Down,
                                       Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if not traversal and not popup_keys and key not in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter): return False
        log.debug('router %s consumed key=%s modifiers=%s receiver=%s#%x',
                  kind.name, Qt.Key(key).name, event.modifiers(), type(obj).__name__, id(obj))
        if kind in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyRelease):
            event.accept(); return True
        if not in_list and self._cell(QApplication.focusWidget()) is not editor:
            # Never navigate from a widget that no longer receives input.
            log.debug('ignored stale keyboard receiver')
            event.accept(); return True
        if traversal:
            direction = -1 if key == Qt.Key.Key_Backtab or event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
            self.navigate_editor(editor, direction)
        elif key == Qt.Key.Key_F4:
            editor.showPopup()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            if self.suggestions.owner is not editor: editor.showPopup()
            self.suggestions.move(-1 if key == Qt.Key.Key_Up else 1)
        elif key == Qt.Key.Key_Escape:
            if self._suggestions is not None and self._suggestions.owner is editor:
                self._hide_suggestions()
            elif self.active_editor is editor and self._session_start_text is not None:
                # Cancel only this cell's current edit, not the whole recipe.
                if combo: editor.setEditText(self._session_start_text)
                else: editor.setText(self._session_start_text)
                target = editor.lineEdit() if combo else editor
                target.selectAll()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if combo and self.suggestions.owner is editor:
                index = self.suggestions.popup().currentIndex()
                if self.suggestions.keyboard_selected and index.isValid(): self.suggestions.choose(index)
                else: self._hide_suggestions()
            self.finish_edit()
        event.accept(); return True

    def _hide_suggestions_if_other(self, editor):
        if self._suggestions is not None and self._suggestions.owner is not editor:
            self._suggestions.hide('outside widget press')

    def confirm_unit(self, combo, value):
        """Commit a deliberate selection to the owning persistent row.

        Only this action may clear a quantity for a qualitative option.
        Typing, loading a recipe and highlighting a suggestion never do so.
        """
        idx = combo._ingredient_index
        if not idx.isValid() or self._cell(combo) is not combo:
            return
        r = idx.row()
        if not self._select(combo):
            return
        quantity = self.item(r, 1)
        unit = self.item(r, 2)
        if quantity is None or unit is None:
            return
        # Model writes propagate to the visible widgets through _model_changed.
        # Commit the unit first and update explicitly even for identical text.
        unit.setText(value)
        if combo.currentText() != value:
            combo.setEditText(value)
        self._write_item(combo)
        if is_qualitative_option(value):
            quantity.setText('')
        self._session_start_text = value
        self.update_preview('suggestion confirmed')
        draft = self.draft_row(r, live=True)
        log.debug('selection committed row=%d visible=%r model=%r draft=%r quantity=%r',
                  r, combo.currentText(), unit.text(), draft.unit, draft.quantity)

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        super().mousePressEvent(event)
        if item is not None and event.button() == Qt.MouseButton.LeftButton:
            self.activate_cell(self.cellWidget(item.row(), item.column()))

    def editItem(self, item):
        # Compatibility for callers initiating editing explicitly; the field
        # already exists and no QAbstractItemDelegate editor is opened.
        if item is not None: self.activate_cell(self.cellWidget(item.row(), item.column()))

    def finish_edit(self):
        # Every textChanged synchronously updates its item, including custom
        # units. A save never depends on focus loss or on currentIndexChanged.
        self._hide_suggestions()
        if self.active_editor is not None and self.active_index is not None and self.active_index.isValid():
            self._write_item(self.active_editor)
            item = self.item(self.active_index.row(), self.active_index.column())
            if item is not None: self._session_start_text = item.text()
        self.update_preview('edit finished')

    def _write_item(self, editor):
        idx = editor._ingredient_index
        if not idx.isValid(): return
        item = self.item(idx.row(), idx.column())
        if item is None: return
        text = editor.currentText() if isinstance(editor, UnitCombo) else editor.text()
        if item.text() != text: item.setText(text)

    def _model_changed(self, item):
        editor = self.cellWidget(item.row(), item.column())
        if isinstance(editor, UnitCombo):
            if editor.currentText() != item.text(): editor.setEditText(item.text())
        elif isinstance(editor, QLineEdit):
            if editor.text() != item.text(): editor.setText(item.text())
        if item.row() == self.currentRow():
            self.update_preview('model changed')

    def add_draft(self, row):
        r = self.rowCount(); self.insertRow(r)
        for c, value in enumerate((row.name, row.quantity, row.unit)):
            item = QTableWidgetItem(value)
            # Items remain selectable, but are never native delegate editors.
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if c == 0: item.setData(Qt.ItemDataRole.UserRole, replace(row))
            self.setItem(r, c, item)
            index = self.model().index(r, c)
            if c == 2:
                field = UnitCombo(self, index, self.viewport())
                field.setEditText(value)
                field.lineEdit().textChanged.connect(lambda _text, w=field: self._write_item(w))
            else:
                field = QLineEdit(value, self.viewport())
                field._ingredient_index = QPersistentModelIndex(index)
                field.setAccessibleName('Ingrediente' if c == 0 else 'Cantidad del ingrediente')
                field.setMinimumWidth(0)
                field.setStyleSheet('''QLineEdit {background:#fffaf1;color:#3f4635;border:1px solid transparent;
                    border-radius:4px;padding:2px 4px;} QLineEdit[hcCurrent="true"] {border-color:#75825a;}
                    QLineEdit:focus {border:1px solid #75825a;background:#fffdf8;}''')
                field.textChanged.connect(lambda _text, w=field: self._write_item(w))
            field.setAutoFillBackground(True)
            self.setCellWidget(r, c, field)
            self._mark_current(field, (r, c) == (self.currentRow(), self.currentColumn()))
            log.debug('persistent field created table=%x (%d,%d) %s#%x', id(self), r, c, type(field).__name__, id(field))
            field.destroyed.connect(lambda _obj=None, ident=id(field), table_id=id(self):
                                    log.debug('persistent field destroyed table=%x #%x', table_id, ident))
        self.update_preview('row added')
        return r

    def removeRow(self, row):
        self.finish_edit()
        self._clear_active()
        log.debug('persistent row removed %d', row)
        super().removeRow(row)
        # An untouched field may still own focus after an earlier row moves.
        editor = self._cell(QApplication.focusWidget())
        if editor is not None: self._select(editor)
        self.update_preview('row removed')

    def setRowCount(self, rows):
        if hasattr(self, '_suggestions') and rows < self.rowCount():
            self.finish_edit(); self._clear_active()
            log.debug('persistent rows resized %d -> %d', self.rowCount(), rows)
        super().setRowCount(rows)
        if hasattr(self, 'preview_label'):
            self.update_preview('row count changed')

    def draft_row(self, r, *, live=False):
        values = [self.item(r,c).text() if self.item(r,c) else '' for c in range(3)]
        first = self.item(r,0); baseline = first.data(Qt.ItemDataRole.UserRole) if first else None
        if isinstance(baseline, IngredientDraft) and tuple(values) == (baseline.name, baseline.quantity, baseline.unit):
            return replace(baseline)
        return IngredientDraft(*values)

    def update_preview(self, reason='explicit refresh'):
        """Project the current model row now, without changing focus or data.

        All input/model signals run on the GUI thread. There is no delayed
        result to overwrite the next row or a newly loaded draft. Avoid
        redundant label/layout changes during repeated focus notifications.
        """
        r = self.currentRow()
        log.debug('preview request table=%x reason=%s row=%d timer=none', id(self), reason, r)
        if not 0 <= r < self.rowCount():
            text, detail = '', ''
        else:
            row = self.draft_row(r, live=True)
            log.debug('preview input table=%x row=%d name=%r quantity=%r unit=%r',
                      id(self), r, row.name, row.quantity, row.unit)
            text, detail = compact_preview(row)
        if self.preview_label.text() != text:
            self.preview_label.setText(text)
        if self.preview_label.toolTip() != detail:
            self.preview_label.setToolTip(detail)
        log.debug('preview applied table=%x row=%d result=%r label=%r',
                  id(self), r, text, self.preview_label.text())

    def edit_ingredient(self, row): self.activate_cell(self.cellWidget(row, 0))
