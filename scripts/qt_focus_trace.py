"""Bounded, observational Qt focus diagnostics for selected unittest cases.

Observes Qt and the component debug logger; no focus/selection changes. No enumeration of live or partially destroyed widgets; targeted live output.
"""
from collections import deque
import logging
import sys
from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import QApplication


def describe(widget):
    # Python identity only; no C++ access during construction/destruction.
    return 'None' if widget is None else f'{type(widget).__name__}@{id(widget):x}'


class _NavigationLog(logging.Handler):
    def __init__(self, trace):
        super().__init__(logging.DEBUG)
        self.trace=trace
    def emit(self, record):
        self.trace.record('ROUTER '+record.getMessage())

class FocusTrace(QObject):
    def __init__(self, *, live=False):
        super().__init__()
        self.app=QApplication.instance()
        self.records=deque(maxlen=240)
        self.sequence=0
        self.live=live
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

    def record(self,message,key=None,modifiers=None):
        self.sequence+=1
        line=f'{self.sequence:04d} {message}'
        self.records.append(line)
        if self.live and self.sequence<=600:
            print('[Qt live] '+line,file=sys.stderr,flush=True)
        elif self.live and self.sequence==601:
            print('[Qt live] límite de 600 eventos; continúan los puntos IMPORT',file=sys.stderr,flush=True)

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
        return ('\n[Qt focus trace] '+test.id()+f' (last {len(self.records)} events)\n'
                +'\n'.join(self.records)+'\n[End Qt focus trace]\n')
