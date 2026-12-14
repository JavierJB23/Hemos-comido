"""Bounded, observational Qt focus diagnostics for selected unittest cases.

Observes Qt and the component debug logger; no focus/selection changes. Printed only on failure.
"""
from collections import deque
import logging
from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid, getCppPointer
from app.ingredient_table import IngredientTable, UnitCombo


def describe(widget):
    if widget is None:return 'None'
    try:
        if not isValid(widget):return f'{type(widget).__name__}(deleted)'
        return f'{type(widget).__name__}#{getCppPointer(widget)[0]:x}({widget.objectName()!r})'
    except (RuntimeError,TypeError,AttributeError):
        return f'{type(widget).__name__}(unavailable)'


def coordinates(index):
    return (index.row(),index.column()) if index is not None and index.isValid() else None


class _NavigationLog(logging.Handler):
    def __init__(self, trace):
        super().__init__(logging.DEBUG)
        self.trace=trace
    def emit(self, record):
        message='ROUTER '+record.getMessage()
        if 'field destroyed' in message:
            # Do not inspect potentially half-destroyed Qt objects in a destructor.
            self.trace.sequence+=1
            self.trace.records.append(f'{self.trace.sequence:04d} {message}')
        else:
            self.trace.record(message)


class FocusTrace(QObject):
    def __init__(self):
        super().__init__()
        self.app=QApplication.instance()
        self.records=deque(maxlen=240)
        self.sequence=0
        self.installed=False
        self.logger=logging.getLogger('app.ingredient_table')
        self.old_level=self.logger.level
        self.handler=_NavigationLog(self)
        self.logger.addHandler(self.handler)
        self.logger.setLevel(logging.DEBUG)
        if self.app is not None:
            self.app.installEventFilter(self)
            self.app.focusChanged.connect(self.focus_changed)
            self.installed=True

    def close(self):
        self.logger.removeHandler(self.handler)
        self.logger.setLevel(self.old_level)
        if self.installed:
            self.app.removeEventFilter(self)
            self.app.focusChanged.disconnect(self.focus_changed)
            self.installed=False

    def snapshot(self,key=None,modifiers=None):
        if self.app is None:return 'QApplication no disponible'
        states=[]
        for table in self.app.allWidgets():
            if not isinstance(table,IngredientTable) or not isValid(table) or not table.isVisible():continue
            editor=table.active_editor
            details=[f'table={describe(table)}',f'current={(table.currentRow(),table.currentColumn())}',
                     f'active_index={coordinates(table.active_index)}',f'editor={describe(editor)}',
                     f'session={id(table._editor_token):x}' if table._editor_token is not None else 'session=None',
                     'navigation=persistent', f'preview_timer=none preview_label={table.preview_label.text()!r}']
            if isinstance(editor,UnitCombo) and isValid(editor):
                details.extend([f'lineEdit={describe(editor.lineEdit())}',
                    f'suggestion_list={editor.unit_completer.popup().isVisible()}',
                    f'suggestion_mode={editor.unit_completer.mode}',
                    f'native_combo_popup={editor.view().isVisible()}'])
            if key is not None and table.active_index is not None and table.active_index.isValid():
                r,c=coordinates(table.active_index);cols=table.columnCount();rows=table.rowCount()
                if rows and cols:
                    backward=key==Qt.Key.Key_Backtab or bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
                    expected=divmod((r*cols+c+(-1 if backward else 1))%(rows*cols),cols)
                    details.append(f'key_origin={(r,c)} expected={expected}')
            states.append(' '.join(details))
        return 'focus='+describe(self.app.focusWidget())+' | '+' || '.join(states)

    def record(self,message,key=None,modifiers=None):
        self.sequence+=1
        try:self.records.append(f'{self.sequence:04d} {message} | {self.snapshot(key,modifiers)}')
        except Exception as exc:
            self.records.append(f'{self.sequence:04d} {message} | snapshot unavailable: {exc}')

    def focus_changed(self,old,new):
        self.record(f'focusChanged {describe(old)} -> {describe(new)}')

    def eventFilter(self,obj,event):
        kind=event.type()
        if kind in (QEvent.Type.FocusIn,QEvent.Type.FocusOut):
            self.record(f'{kind.name} {describe(obj)} reason={event.reason().name}')
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
            self.record(f'{kind.name} receiver={describe(obj)} pos={event.position()} global={event.globalPosition()} button={event.button()}')
        elif kind in (QEvent.Type.ShortcutOverride,QEvent.Type.KeyPress,QEvent.Type.KeyRelease):
            if event.key() in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab,Qt.Key.Key_Escape,Qt.Key.Key_F4,Qt.Key.Key_Up,Qt.Key.Key_Down,Qt.Key.Key_Return,Qt.Key.Key_Enter):
                self.record(f'{kind.name} key={Qt.Key(event.key()).name} modifiers={event.modifiers()} receiver={describe(obj)}',
                            event.key() if kind==QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Tab,Qt.Key.Key_Backtab) else None,event.modifiers())
        return False

    def failure_report(self,test):
        self.record('FINAL SNAPSHOT')
        return ('\n[Qt focus trace] '+test.id()+f' (last {len(self.records)} events)\n'
                +'\n'.join(self.records)+'\n[End Qt focus trace]\n')
