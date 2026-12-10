"""Small shared Qt table helper for explicit ingredient entry and commit."""
from PySide6.QtWidgets import QAbstractItemDelegate, QAbstractItemView, QTableWidget


class IngredientTable(QTableWidget):
    def finish_edit(self):
        # Also handles programmatic button.click(): unlike a mouse click it
        # does not necessarily transfer focus and commit the transient editor.
        if self.state() != QAbstractItemView.State.EditingState:
            return
        editor = self.indexWidget(self.currentIndex())
        if editor is not None:
            self.commitData(editor)
            self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)

    def edit_ingredient(self, row):
        item = self.item(row, 0)
        self.setCurrentCell(row, 0)
        self.scrollToItem(item)
        self.setFocus()
        self.editItem(item)
