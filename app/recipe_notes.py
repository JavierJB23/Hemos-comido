"""Versioned note value and safe document HTML, independent of Qt and SQLite."""
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
import re

@dataclass(frozen=True)
class RecipeNote:
    content: str = ''
    format: str = 'plain'

    def __post_init__(self):
        if not isinstance(self.content, str):
            raise TypeError('Las anotaciones deben ser texto')
        if self.format not in ('plain', 'html'):
            raise ValueError('Formato de anotaciones desconocido')

# Only passive formatting. Never pass URLs, images, fonts, scripts or arbitrary CSS to Qt.
_TAGS = {'p','div','span','b','strong','i','em','u','br','ol','ul','li','h1','h2','h3','h4','h5','h6','pre'}
_SKIP = {'head','script','style','iframe','object','embed','svg','math','template','noscript','video','audio'}

def _css(style):
    out = []
    for item in style.split(';'):
        key, sep, value = item.partition(':')
        if not sep: continue
        key, value = key.strip().lower(), value.strip().lower()
        if key == 'font-size':
            m = re.fullmatch(r'(\d+(?:\.\d+)?)(pt|px)',value)
            if m:
                n = float(m[1]) * (0.75 if m[2]=='px' else 1)
                out.append(f'font-size:{min(28,max(10,n)):g}pt')
        elif key == 'font-weight' and re.fullmatch(r'normal|bold|[1-9]00',value): out.append(f'{key}:{value}')
        elif key == 'font-style' and value in ('normal','italic','oblique'): out.append(f'{key}:{value}')
        elif key == 'text-decoration' and value in ('none','underline'): out.append(f'{key}:{value}')
        elif key == 'text-align' and value in ('left','right','center','justify'): out.append(f'{key}:{value}')
        elif key == 'white-space' and value in ('pre','pre-wrap','normal'): out.append(f'{key}:{value}')
        elif key == 'list-style-type' and value in ('disc','circle','square','decimal','lower-alpha','upper-alpha','lower-roman','upper-roman'): out.append(f'{key}:{value}')
        elif key in ('-qt-list-indent','-qt-block-indent') and re.fullmatch('[0-9]',value): out.append(f'{key}:{value}')
        elif key == '-qt-paragraph-type' and value == 'empty': out.append(f'{key}:{value}')
        elif key in ('margin-top','margin-bottom','margin-left','margin-right','text-indent') and re.fullmatch(r'0(?:px|pt)?',value): out.append(f'{key}:{value}')
    return ';'.join(out)

class _SafeHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.parts=[]; self.skip=[]; self.stack=[]
    def handle_starttag(self, tag, attrs):
        if self.skip:
            if tag in _SKIP and tag != 'embed': self.skip.append(tag)
            return
        if tag in _SKIP:
            if tag != 'embed': self.skip.append(tag)
            return
        if tag not in _TAGS: return
        attrs=dict(attrs); safe=[]
        css=_css(attrs.get('style') or '')
        if tag in ('p','li','pre') and 'white-space:' not in css:
            css = ';'.join(filter(None, (css, 'white-space:pre-wrap')))
        if css: safe.append(('style',css))
        if attrs.get('align') in ('left','right','center','justify'): safe.append(('align',attrs['align']))
        if tag=='ol' and re.fullmatch(r'\d{1,5}',attrs.get('start') or ''): safe.append(('start',attrs['start']))
        if tag in ('ul','ol') and attrs.get('type') in ('disc','circle','square','1','a','A','i','I'): safe.append(('type',attrs['type']))
        self.parts.append('<'+tag+''.join(f' {k}="{escape(v,quote=True)}"' for k,v in safe)+'>')
        if tag!='br': self.stack.append(tag)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag!='br': self.handle_endtag(tag)
    def handle_endtag(self,tag):
        if self.skip:
            if tag==self.skip[-1]: self.skip.pop()
            return
        if tag in self.stack:
            while self.stack:
                current=self.stack.pop(); self.parts.append('</'+current+'>')
                if current==tag: break
    def handle_data(self,data):
        if not self.skip and (data.strip() or (self.stack and self.stack[-1] not in ('ul','ol'))):
            self.parts.append(escape(data,quote=False))

def safe_html(content):
    parser=_SafeHTML(); parser.feed(content); parser.close()
    return ''.join(parser.parts + ['</'+tag+'>' for tag in reversed(parser.stack)])

class RecipeNotesService:
    def __init__(self, repository): self.repository=repository
    def load(self, rid): return self.repository.note_for(rid) or RecipeNote()
    def save(self,rid,note): self.repository.save_note(rid,note)

class PendingNotes:
    """Drafts keyed by the ID captured at edit time. Failed writes stay pending."""
    def __init__(self, service): self.service=service; self.pending={}
    def load(self,rid): return self.pending[rid] if rid in self.pending else self.service.load(rid)
    def stage(self,rid,note):
        if rid is not None: self.pending[rid]=note
    def flush(self):
        errors={}
        for rid,note in list(self.pending.items()):
            try: self.service.save(rid,note)
            except Exception as exc: errors[rid]=exc
            else: del self.pending[rid]
        return errors
    def discard(self,rid): self.pending.pop(rid,None)
