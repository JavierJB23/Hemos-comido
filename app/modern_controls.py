from PySide6.QtWidgets import QComboBox, QListView
from .resources import resource_path

class ModernComboBox(QComboBox):
    """A closed combo never changes while its parent list is scrolled."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setView(QListView(self))
        arrow = resource_path('assets/icons/chevron.svg').as_posix()
        self.setStyleSheet('''QComboBox {background:#fffaf1;color:#3f4635;border:1px solid #ded2c2;border-radius:10px;padding:5px 31px 5px 10px;min-height:23px;}
QComboBox:hover {border-color:#b48e69;} QComboBox:focus {border:1px solid #4d563c;}
QComboBox:disabled {background:#ece8df;color:#928d80;}
QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;width:28px;border:none;background:transparent;}
QComboBox::down-arrow {image:url("''' + arrow + '''");width:16px;height:16px;}
QComboBox QAbstractItemView {background:#fffaf1;color:#3f4635;border:1px solid #ded2c2;outline:0;selection-background-color:#e4d7c5;selection-color:#3f4635;padding:3px;}
QComboBox QAbstractItemView::item {min-height:28px;padding:4px 8px;}
''')
    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            event.ignore()
