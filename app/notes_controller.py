"""A single debounce timer; snapshots are keyed to the recipe before any navigation."""
from PySide6.QtCore import QObject, QTimer
from .recipe_notes import PendingNotes, RecipeNote

class RecipeNotesController(QObject):
    def __init__(self, service, editor, logger, parent=None):
        super().__init__(parent); self.store=PendingNotes(service); self.logger=logger; self.editor=None; self.rid=None
        self.timer=QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(750); self.timer.timeout.connect(self.flush)
        self.bind(editor,None)
    def bind(self,editor,rid):
        if self.editor is not None:
            self.editor.textChanged.disconnect(self.changed); self.editor.retry.clicked.disconnect(self.flush)
        self.editor=editor; self.rid=rid
        editor.load_note(self.store.load(rid) if rid is not None else RecipeNote()); editor.set_editable(rid is not None)
        editor.textChanged.connect(self.changed); editor.retry.clicked.connect(self.flush); self.status(bool(self.store.pending))
    def select(self,rid):
        if rid==self.rid: return
        self.flush(); self.bind(self.editor,rid)
    def reload(self):
        self.bind(self.editor,self.rid)
    def changed(self):
        if self.rid is None: return
        self.store.stage(self.rid,self.editor.note()); self.editor.set_save_state('Guardando…'); self.timer.start()
    def status(self,failed=False):
        if self.store.pending:
            self.editor.set_save_state('No se pudieron guardar los cambios. Reintentar.' if failed else 'Guardando…',failed)
        else: self.editor.set_save_state('Cambios guardados' if self.rid is not None else '')
    def flush(self,*_):
        self.timer.stop(); errors=self.store.flush()
        for rid,error in errors.items(): self.logger.error('No se pudieron guardar anotaciones recipe_id=%s: %s',rid,error)
        self.status(bool(errors)); return not errors
