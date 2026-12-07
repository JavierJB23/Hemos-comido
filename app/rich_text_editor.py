"""One Qt notes editor, shared by live and provisional contexts."""
from PySide6.QtCore import Qt, Signal, QSize, QByteArray, QRect
from PySide6.QtGui import (QFont, QTextCharFormat, QTextListFormat,
                           QTextCursor, QTextDocument, QKeySequence, QPixmap, QPainter, QIcon, QColor)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QWidget, QTextEdit, QToolButton,
                               QVBoxLayout, QHBoxLayout, QLabel, QSizePolicy, QStyle,
                               QStyleOptionComboBox, QStylePainter)
from .modern_controls import ModernComboBox
from .recipe_notes import RecipeNote, safe_html

SIZES = (10,11,12,14,16,18,20,24,28)
DASH = '– '
A = Qt.AlignmentFlag
L = QTextListFormat.Style

_ICON_PATHS={
    'italic':'M11 4h8M3 18h8M15 4L7 18',
    'left':'M3 5h16M3 9h10M3 13h16M3 17h10',
    'center':'M3 5h16M6 9h10M3 13h16M6 17h10',
    'right':'M3 5h16M9 9h10M3 13h16M9 17h10',
    'justify':'M3 5h16M3 9h16M3 13h16M3 17h16',
    'bullet':'M8 5h12M8 11h12M8 17h12M3 5h.2M3 11h.2M3 17h.2',
    'number':'M8 5h12M8 11h12M8 17h12M2 3l2-1v6M2 10h3l-3 4h3M2 17h3l-2 2 2 1H2',
    'dash':'M2 5h3M8 5h12M2 11h3M8 11h12M2 17h3M8 17h12',
    'undo':'M8 4 3 9l5 5M3 9h9c5 0 7 3 7 8',
    'redo':'M14 4l5 5-5 5M19 9h-9c-5 0-7 3-7 8',
    'clear':'M3 4h13M10 4v13M6 17h8M15 12l5 5M20 12l-5 5',
    'expand':'M3 9V3h6M13 3h6v6M19 13v6h-6M9 19H3v-6',
}

def _icon(key):
    path=_ICON_PATHS[key]
    data=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 22 22"><path d="{path}" fill="none" stroke="#4d563c" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    pix=QPixmap(44,44); pix.fill(Qt.GlobalColor.transparent)
    renderer=QSvgRenderer(QByteArray(data.encode('ascii'))); painter=QPainter(pix)
    try: renderer.render(painter)
    finally: painter.end()
    return QIcon(pix)

class PassiveDocument(QTextDocument):
    def loadResource(self, resource_type, name):
        # Never resolve file://, http://, embedded images or other document resources.
        return None

class NotesTextEdit(QTextEdit):
    def __init__(self, owner):
        super().__init__(owner); self.owner=owner
        self.setDocument(PassiveDocument(self)); self.setAcceptRichText(True)
        font=QFont(QApplication.font()); font.setPointSize(12); self.setFont(font); self.document().setDefaultFont(font)
        self.setPlaceholderText('Escribe aquí la preparación, consejos o anotaciones de esta receta…')
        self.setStyleSheet('QTextEdit {background:#fffaf2;color:#3f4635;border:1px solid #ded2c2;border-radius:10px;padding:7px;selection-background-color:#dbe0cb;selection-color:#3f4635;} QTextEdit:focus {border:1px solid #788264;}')
        self.setMinimumHeight(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Ignored)
    def insertFromMimeData(self, source):
        if self.isReadOnly(): return
        if source.hasHtml():
            html=safe_html(source.html())
            if html.strip():
                cursor=self.textCursor(); cursor.insertHtml(html); self.setTextCursor(cursor); return
        if source.hasText(): self.insertPlainText(source.text())
    def canInsertFromMimeData(self, source):
        return source.hasText() or source.hasHtml()
    def keyPressEvent(self,event):
        if self.isReadOnly():
            super().keyPressEvent(event); return
        mods=event.modifiers(); key=event.key()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if key in (Qt.Key.Key_B,Qt.Key.Key_I,Qt.Key.Key_U):
                self.owner.toggle_character({Qt.Key.Key_B:'bold',Qt.Key.Key_I:'italic',Qt.Key.Key_U:'underline'}[key]); return
            if key==Qt.Key.Key_V and mods & Qt.KeyboardModifier.ShiftModifier:
                self.insertPlainText(QApplication.clipboard().text()); return
            if event.matches(QKeySequence.StandardKey.Redo): self.redo(); return
            if event.matches(QKeySequence.StandardKey.Undo): self.undo(); return
        if key in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and not (mods & (Qt.KeyboardModifier.ShiftModifier|Qt.KeyboardModifier.ControlModifier)):
            c=self.textCursor(); block=c.block(); text=block.text(); lst=c.currentList()
            if lst is not None and not text.strip():
                c.beginEditBlock(); lst.remove(block); fmt=c.blockFormat(); fmt.setIndent(0); c.setBlockFormat(fmt); c.endEditBlock(); self.setTextCursor(c); return
            if lst is not None and not c.hasSelection():
                c.beginEditBlock(); bf=c.blockFormat(); c.insertBlock(bf,c.charFormat())
                if c.currentList() is None: lst.add(c.block())
                c.endEditBlock(); self.setTextCursor(c); return
            if lst is None and block.blockFormat().indent()==1 and text.startswith(DASH):
                if not text[len(DASH):].strip():
                    c.beginEditBlock(); c.movePosition(QTextCursor.MoveOperation.StartOfBlock); c.movePosition(QTextCursor.MoveOperation.EndOfBlock,QTextCursor.MoveMode.KeepAnchor); c.removeSelectedText(); fmt=c.blockFormat(); fmt.setIndent(0); c.setBlockFormat(fmt); c.endEditBlock(); self.setTextCursor(c); return
                c.beginEditBlock(); bf=c.blockFormat(); c.insertBlock(bf,c.charFormat()); c.insertText(DASH); c.endEditBlock(); self.setTextCursor(c); return
        super().keyPressEvent(event)

class FontSizeCombo(ModernComboBox):
    """The small numeric combo reserves its own text area, independently of native QSS label geometry."""
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setStyleSheet(self.styleSheet().replace('padding:5px 31px 5px 10px','padding:3px 4px').replace('width:28px','width:24px'))
        self.setMinimumHeight(32)
        self.setFixedWidth(max(88,self.fontMetrics().horizontalAdvance('28.50')+42))

    def label_rect(self):
        opt=QStyleOptionComboBox(); self.initStyleOption(opt)
        arrow=self.style().subControlRect(QStyle.ComplexControl.CC_ComboBox,opt,QStyle.SubControl.SC_ComboBoxArrow,self)
        right=arrow.left()-4 if arrow.isValid() and arrow.left()>self.width()//2 else self.width()-28
        return QRect(8,2,max(1,right-8),max(1,self.height()-4))

    def paintEvent(self,event):
        opt=QStyleOptionComboBox(); self.initStyleOption(opt)
        painter=QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox,opt)
        painter.setPen(QColor('#3f4635' if self.isEnabled() else '#928d80'))
        painter.setFont(self.font())
        painter.drawText(self.label_rect(),Qt.AlignmentFlag.AlignCenter,self.currentText())
        painter.end()


class AdaptiveNotesToolbar(QWidget):
    """Two groups, one row when they fit; otherwise wrap without hiding controls."""
    height_changed=Signal()
    def __init__(self,parent=None):
        super().__init__(parent)
        self.groups=[QWidget(self),QWidget(self)]
        self.rows=[]
        for group in self.groups:
            row=QHBoxLayout(group); row.setContentsMargins(0,0,0,0); row.setSpacing(2); self.rows.append(row)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        self.row_count=2

    def minimumSizeHint(self):
        sizes=[g.sizeHint() for g in self.groups]
        return QSize(max(s.width() for s in sizes)+8, sum(s.height() for s in sizes)+8)

    def sizeHint(self):
        sizes=[g.sizeHint() for g in self.groups]
        return QSize(max(s.width() for s in sizes)+8, self.height())

    def reflow(self):
        a,b=self.groups; sa,sb=a.sizeHint(),b.sizeHint(); gap=10
        one=sa.width()+sb.width()+gap+8<=self.width()
        rows=1 if one else 2
        h=max(sa.height(),sb.height())+6 if one else sa.height()+sb.height()+8
        a.setGeometry(4,3,sa.width(),sa.height())
        b.setGeometry(4+sa.width()+gap if one else 4,3 if one else 5+sa.height(),sb.width(),sb.height())
        self.row_count=rows
        if self.height()!=h or self.minimumHeight()!=h:
            self.setFixedHeight(h); self.height_changed.emit()

    def resizeEvent(self,event):
        super().resizeEvent(event); self.reflow()

    def showEvent(self,event):
        super().showEvent(event); self.reflow()


class RichTextEditor(QWidget):
    textChanged=Signal()
    expand_requested=Signal()
    def __init__(self,parent=None,expand=False,status=False):
        super().__init__(parent)
        self.setObjectName('RichTextEditor'); self._loading=False; self._syncing=False
        root=QVBoxLayout(self); root.setContentsMargins(0,0,0,0); root.setSpacing(4)
        self.toolbar=AdaptiveNotesToolbar(self); self.toolbar.setObjectName('NotesToolbar')
        self.toolbar.setStyleSheet('QWidget#NotesToolbar {background:#f5eee2;border:1px solid #ded2c2;border-radius:9px;} QToolButton {background:transparent;color:#4d563c;border:1px solid transparent;border-radius:6px;padding:2px;font-size:15px;} QToolButton:hover {background:#e8dfd0;} QToolButton:checked {background:#dce1cb;border-color:#aab597;} QToolButton:focus {border-color:#788264;} QToolButton:disabled {color:#ada99c;}')
        first,second=self.toolbar.rows
        self.edit=NotesTextEdit(self); self.buttons={}
        self.size=FontSizeCombo(self.toolbar); self.size.addItems([str(x) for x in SIZES]); self.size.setAccessibleName('Tamaño de letra'); self.size.setToolTip('Tamaño de letra'); first.addWidget(self.size)
        self.size.currentTextChanged.connect(self.change_size)
        self.size.textActivated.connect(self.change_size)
        self._tool(first,'bold','B','Negrita (Ctrl+B)',lambda:self.toggle_character('bold'),True,bold=True)
        self._tool(first,'italic','I','Cursiva (Ctrl+I)',lambda:self.toggle_character('italic'),True,italic=True)
        self._tool(first,'underline','U','Subrayado (Ctrl+U)',lambda:self.toggle_character('underline'),True,underline=True)
        self._tool(first,'bullet','•≡','Lista con viñetas',lambda:self.change_list('bullet'),True)
        self._tool(first,'number','1≡','Lista numerada',lambda:self.change_list('number'),True)
        self._tool(first,'dash','–≡','Lista con guiones',lambda:self.change_list('dash'),True)
        for key,text,tip,align in [('left','≡','Alinear a la izquierda',A.AlignLeft),('center','≡','Centrar',A.AlignHCenter),('right','≡','Alinear a la derecha',A.AlignRight),('justify','☰','Justificar',A.AlignJustify)]:
            self._tool(second,key,text,tip,lambda v=align:self.align(v),True)
        self.buttons['left'].setText('≡←'); self.buttons['center'].setText('≡'); self.buttons['right'].setText('→≡')
        self._tool(second,'undo','↶','Deshacer (Ctrl+Z)',self.edit.undo)
        self._tool(second,'redo','↷','Rehacer (Ctrl+Y)',self.edit.redo)
        self._tool(second,'clear','T×','Quitar formato',self.clear_format)
        if expand: self._tool(second,'expand','⤢','Ampliar preparación y anotaciones',self.expand_requested.emit)
        self.toolbar.reflow()
        root.addWidget(self.toolbar); root.addWidget(self.edit,1)
        self.status=QLabel(''); self.status.setStyleSheet('color:#687454;font-size:11px;background:transparent;'); self.status.setWordWrap(True)
        self.retry=QToolButton(); self.retry.setText('Reintentar'); self.retry.setToolTip('Reintentar el guardado'); self.retry.hide()
        status_row=QHBoxLayout(); status_row.addWidget(self.status,1); status_row.addWidget(self.retry); root.addLayout(status_row)
        self.status.setVisible(status)
        self.edit.textChanged.connect(self._changed); self.edit.cursorPositionChanged.connect(self.sync); self.edit.currentCharFormatChanged.connect(self.sync)
        self.edit.undoAvailable.connect(lambda _:self.sync()); self.edit.redoAvailable.connect(lambda _:self.sync())
        self._original=RecipeNote(); self._original_html=''; self.load_note(RecipeNote())
    def _tool(self,row,key,text,tip,fn,check=False,**fontstyle):
        b=QToolButton(self.toolbar); b.setText(text); b.setToolTip(tip); b.setAccessibleName(tip); b.setCheckable(check); b.setFixedSize(29,27)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        if key in _ICON_PATHS:
            b.setIcon(_icon(key)); b.setIconSize(QSize(19,19)); b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        if fontstyle:
            f=b.font(); f.setBold(fontstyle.get('bold',False)); f.setItalic(fontstyle.get('italic',False)); f.setUnderline(fontstyle.get('underline',False)); b.setFont(f)
        b.clicked.connect(lambda _checked=False:fn()); row.addWidget(b); self.buttons[key]=b
    def _changed(self):
        if not self._loading: self.textChanged.emit()
        self.sync()
    def _format(self,fmt):
        c=self.edit.textCursor()
        if c.hasSelection(): c.mergeCharFormat(fmt); self.edit.setTextCursor(c)
        else: self.edit.mergeCurrentCharFormat(fmt)
        self.edit.setFocus(); self.sync()
    def toggle_character(self,which):
        fmt=QTextCharFormat(); current=self.edit.currentCharFormat()
        if which=='bold': fmt.setFontWeight(QFont.Weight.Normal if current.fontWeight()>=QFont.Weight.Bold else QFont.Weight.Bold)
        elif which=='italic': fmt.setFontItalic(not current.fontItalic())
        else: fmt.setFontUnderline(not current.fontUnderline())
        self._format(fmt)
    def change_size(self,value):
        if self._loading or self._syncing or not value: return
        fmt=QTextCharFormat(); fmt.setFontPointSize(float(value)); self._format(fmt)
    def _blocks(self):
        c=self.edit.textCursor(); start=c.selectionStart(); end=c.selectionEnd(); doc=self.edit.document(); block=doc.findBlock(start); result=[]
        while block.isValid():
            result.append(block)
            if not block.next().isValid() or block.next().position()>=end: break
            block=block.next()
        return result
    def _list_kind(self):
        c=self.edit.textCursor(); lst=c.currentList()
        if lst is not None: return 'number' if lst.format().style() in (L.ListDecimal,L.ListLowerAlpha,L.ListUpperAlpha,L.ListLowerRoman,L.ListUpperRoman) else 'bullet'
        return 'dash' if c.blockFormat().indent()==1 and c.block().text().startswith(DASH) else None
    def change_list(self,kind):
        c=self.edit.textCursor(); blocks=self._blocks(); turn_off=self._list_kind()==kind
        c.beginEditBlock()
        for block in reversed(blocks):
            bc=QTextCursor(block); lst=bc.currentList()
            if lst is not None: lst.remove(block); bf=bc.blockFormat(); bf.setIndent(0); bc.setBlockFormat(bf)
            if block.blockFormat().indent()==1 and block.text().startswith(DASH):
                bc.movePosition(QTextCursor.MoveOperation.StartOfBlock); bc.movePosition(QTextCursor.MoveOperation.Right,QTextCursor.MoveMode.KeepAnchor,len(DASH)); bc.removeSelectedText(); bf=bc.blockFormat(); bf.setIndent(0); bc.setBlockFormat(bf)
            if kind=='dash' and not turn_off:
                bc.movePosition(QTextCursor.MoveOperation.StartOfBlock); bf=bc.blockFormat(); bf.setIndent(1); bc.setBlockFormat(bf); bc.insertText(DASH)
        if not turn_off and kind!='dash':
            fmt=QTextListFormat(); fmt.setStyle(L.ListDecimal if kind=='number' else L.ListDisc); fmt.setIndent(1); c.createList(fmt)
        c.endEditBlock(); self.edit.setTextCursor(c); self.edit.setFocus(); self.sync()
    def align(self,alignment): self.edit.setAlignment(alignment); self.edit.setFocus(); self.sync()
    def clear_format(self):
        c=self.edit.textCursor(); fmt=QTextCharFormat(); fmt.setFont(self.edit.document().defaultFont()); fmt.setFontWeight(QFont.Weight.Normal); fmt.setFontItalic(False); fmt.setFontUnderline(False)
        if c.hasSelection():
            start,end=c.selectionStart(),c.selectionEnd(); blocks=self._blocks(); c.beginEditBlock(); c.setCharFormat(fmt)
            for block in reversed(blocks):
                if start<=block.position() and end>=block.position()+block.length()-1:
                    bc=QTextCursor(block); lst=bc.currentList()
                    if lst is not None: lst.remove(block)
                    if block.blockFormat().indent()==1 and block.text().startswith(DASH):
                        bc.movePosition(QTextCursor.MoveOperation.StartOfBlock); bc.movePosition(QTextCursor.MoveOperation.Right,QTextCursor.MoveMode.KeepAnchor,len(DASH)); bc.removeSelectedText()
                    bf=bc.blockFormat(); bf.setIndent(0); bf.setAlignment(A.AlignLeft); bc.setBlockFormat(bf)
            c.endEditBlock(); self.edit.setTextCursor(c)
        else: self.edit.setCurrentCharFormat(fmt)
        self.edit.setFocus(); self.sync()
    def sync(self,*_):
        if self._syncing: return
        self._syncing=True
        try:
            f=self.edit.currentCharFormat(); align=self.edit.alignment(); kind=self._list_kind()
            for k,v in {'bold':f.fontWeight()>=QFont.Weight.Bold,'italic':f.fontItalic(),'underline':f.fontUnderline(),'bullet':kind=='bullet','number':kind=='number','dash':kind=='dash','left':bool(align&A.AlignLeft),'center':bool(align&A.AlignHCenter),'right':bool(align&A.AlignRight),'justify':bool(align&A.AlignJustify)}.items(): self.buttons[k].setChecked(v)
            n=f.fontPointSize() or self.edit.document().defaultFont().pointSizeF() or 12
            label=f'{n:.2f}'.rstrip('0').rstrip('.')
            previous=self.size.blockSignals(True)
            try:
                if self.size.findText(label)<0: self.size.addItem(label)
                self.size.setCurrentText(label)
                for i in range(self.size.count()-1,len(SIZES)-1,-1):
                    if self.size.itemText(i)!=label: self.size.removeItem(i)
                self.size.update()
            finally: self.size.blockSignals(previous)
            self.buttons['undo'].setEnabled(self.edit.document().isUndoAvailable()); self.buttons['redo'].setEnabled(self.edit.document().isRedoAvailable())
        finally: self._syncing=False
    def load_note(self,note):
        self._loading=True
        try:
            if note.format=='html': self.edit.setHtml(safe_html(note.content))
            else:
                self.edit.setPlainText(note.content)
                self.edit.setCurrentCharFormat(QTextCharFormat())
            self._original=note; self._original_html=self.edit.document().toHtml(); self.edit.document().setModified(False)
        finally: self._loading=False
        self.sync()
    def note(self):
        doc=self.edit.document(); plain=doc.toRawText().replace("\u2029","\n").replace("\u2028","\n"); html=doc.toHtml()
        if html==self._original_html: return self._original
        if not plain.strip(): return RecipeNote(plain)
        # Plain content remains plain, including old literal markup. Only real formatting uses HTML.
        default_size=doc.defaultFont().pointSizeF()
        block=doc.begin(); formatted=False
        while block.isValid():
            bf=block.blockFormat()
            if block.textList() is not None or bf.indent() or bf.alignment() & (A.AlignHCenter|A.AlignRight|A.AlignJustify):
                formatted=True; break
            it=block.begin()
            while not it.atEnd():
                fragment=it.fragment(); f=fragment.charFormat()
                if fragment.isValid() and (f.fontWeight()!=QFont.Weight.Normal or f.fontItalic() or f.fontUnderline() or f.fontPointSize() not in (0,default_size)):
                    formatted=True; break
                it+=1
            if formatted: break
            block=block.next()
        if not formatted: return RecipeNote(plain)
        return RecipeNote(safe_html(html),'html')
    def setPlainText(self,text):
        self.edit.setPlainText(text); self.edit.setCurrentCharFormat(QTextCharFormat())
    def toPlainText(self): return self.edit.toPlainText()
    def placeholderText(self): return self.edit.placeholderText()
    def isReadOnly(self): return self.edit.isReadOnly()
    def clear(self): self.edit.clear()
    def set_editable(self, enabled):
        self.edit.setReadOnly(not enabled); self.toolbar.setEnabled(enabled)
    def min_notes_height(self): return self.toolbar.sizeHint().height()+self.status.sizeHint().height()+self.edit.fontMetrics().lineSpacing()*3+18
    def set_save_state(self,state,failed=False):
        self.status.setText(state); self.status.setStyleSheet(f'color:{"#a25c3b" if failed else "#687454"};font-size:11px;background:transparent;'); self.retry.setVisible(failed)
