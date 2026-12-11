"""Qt boundary for the peer service. Network and database merge work stay off Qt.

Remote writes are deferred during modal dialogs, active recipe drafts, pantry
forms, mobile uploads and generation. A completed merge refreshes the view only
on the GUI thread. This is intentionally conservative about unsaved local edits.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from html import escape
import logging
import sqlite3
import time

from PySide6.QtCore import QObject, QTimer, Qt, QEvent, QSignalBlocker, QTextBoundaryFinder
from PySide6.QtWidgets import (QApplication,QDialog,QHBoxLayout,QVBoxLayout,QLabel,
    QLineEdit,QTextBrowser,QPushButton,QWidget,QComboBox)
from .dialogs import QMessageBox, QInputDialog
from .peer_sync import SyncStore, SyncConflict
from .peer_transport import (Pairing,PeerEndpoint,load_pairing,set_pairing,is_paused,
                            pause_pairing,resume_pairing,read_names,save_name,clean_name,IncompatiblePeer)
from .ui import SOFT_BUTTON_STYLE, PRIMARY_BUTTON_STYLE, OLIVE, CREAM, TEXT, _display_number, _qdate
from .models import MealType, LIBRARY_TYPES
from .rich_text_editor import PassiveDocument
from .recipe_notes import safe_html

TITLE='Hemos Comido — v0.1 BLOCK 10 BUILD01'


def _summary(state, gids=None, include_plan=True):
    out=[]; recipes=state['recipes']
    for gid in sorted(gids if gids is not None else recipes):
        r=recipes.get(gid)
        if r is None:
            out.append('<p>Receta eliminada o no disponible en esta versión.</p>');continue
        core=r['core']; out.append('<h4>'+escape(f"{core['meal_type']} · {core['name']} · {core['kcal'] if core['kcal'] is not None else 'Sin kcal'}")+'</h4>')
        out.append('<ul>')
        for i in r['ingredients']:
            q='Sin cantidad' if i['quantity_value'] is None else i['quantity_value']
            out.append('<li>'+escape(f"{i['name']} · {q} {i['unit_normalized'] or ''}")+'</li>')
        out.append('</ul>')
        if r['note']:
            note=r['note'];value=note['content'];out.append('<p><b>Anotaciones:</b></p>')
            out.append(safe_html(value) if note['content_format']=='html' else '<p>'+escape(value).replace('\n','<br>')+'</p>')
        out.append('<hr>')
    p=state['plan']
    if include_plan:
        out.append('<h3>PLAN ACTIVO</h3>')
        if p:
            out.append('<p>'+escape(f"{p['header']['period_type']} · {p['header']['start_date']} · {len(p['slots'])} recetas")+'</p>')
            for k,slot in sorted(p['slots'].items(),key=lambda x:(int(x[0].split(':')[0]),x[0].split(':')[1]!='COMIDA')):
                r=recipes.get(slot['recipe']);name=r['core']['name'] if r else 'Receta no disponible'
                out.append('<p>'+escape(f"{slot['date']} · {k.split(':')[1]} · {name}"+(' [BLOQUEADA]' if slot['locked'] else ''))+'</p>')
            out.append('<h3>ALMACENADO</h3>')
            for k,stock in sorted(p['stock'].items()):
                out.append('<p>'+escape(f"{k}: "+('Sí' if stock['boolean_have'] else f"{stock['available_quantity']} {stock['unit'] or ''}"))+'</p>')
        else: out.append('<p>Sin plan activo</p>')
    return ''.join(out) or '<p>Sin diferencias de biblioteca.</p>'


def _elide_name(label, name, width=110):
    """Elide whole graphemes (Qt offsets are UTF-16, not Python code points)."""
    metrics=label.fontMetrics()
    if metrics.horizontalAdvance(name)<=width:return name
    finder=QTextBoundaryFinder(QTextBoundaryFinder.BoundaryType.Grapheme,name)
    finder.toStart(); raw=name.encode('utf-16-le'); best=''
    while True:
        pos=finder.toNextBoundary()
        if pos<0:break
        try:prefix=raw[:2*pos].decode('utf-16-le')
        except UnicodeDecodeError:continue
        if metrics.horizontalAdvance(prefix+'…')<=width:best=prefix
        else:break
    return best+'…'


class PresencePanel(QWidget):
    """One compact panel embedded in the current page; no window-level strip."""
    def __init__(self,window,open_dialog):
        super().__init__(window);self.setObjectName('EmbeddedPeerPresence');self.setFixedSize(154,44)
        self.setStyleSheet('QWidget#EmbeddedPeerPresence {background:transparent;}')
        layout=QHBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(0)
        self.button=QPushButton(self);self.button.setObjectName('PeerPresencePanel');self.button.setFixedSize(154,44)
        self.button.setStyleSheet('QPushButton#PeerPresencePanel {background:#fffaf2;border:1px solid #ded2c2;border-radius:8px;} QPushButton#PeerPresencePanel:hover {border-color:#879476;}')
        self.button.clicked.connect(open_dialog);self.button.setAccessibleName('HEMOS CONECTADO')
        col=QVBoxLayout(self.button);col.setContentsMargins(10,2,9,2);col.setSpacing(0)
        self.names=[];self.dots=[];self.values=[None,None];self.tip=None
        for _ in range(2):
            row=QHBoxLayout();row.setContentsMargins(0,0,0,0);row.setSpacing(5)
            label=QLabel();label.setTextFormat(Qt.TextFormat.PlainText);label.setStyleSheet('color:#4d563c;font-size:12px;background:transparent;');label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            dot=QLabel('●');dot.setFixedWidth(14);dot.setAlignment(Qt.AlignmentFlag.AlignCenter);dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(label,1);row.addWidget(dot);col.addLayout(row);self.names.append(label);self.dots.append(dot)
        layout.addWidget(self.button);self.hide()

    def render(self,linked,local,remote,local_on,remote_on,status):
        if self.isHidden()==linked:self.setVisible(linked)
        for i,(name,on) in enumerate(((local or 'Este PC',local_on),(remote or 'Otro PC',remote_on))):
            old=self.values[i]
            if old is None or old[0]!=name:
                self.names[i].setText(_elide_name(self.names[i],name))
            if old is None or old[1]!=on:
                self.dots[i].setStyleSheet('font-size:13px;background:transparent;color:'+('#56846a' if on else '#bd514a'))
            self.values[i]=(name,on)
        tip=f'{local or "Este PC"}: {"disponible" if local_on else "no disponible"}\n{remote or "Otro PC"}: {"disponible" if remote_on else "no disponible"}\n{status}'
        if tip!=self.tip:self.button.setToolTip(tip);self.tip=tip


class SyncController(QObject):
    def __init__(self,window,store:SyncStore,logger=None,*,endpoint_factory=PeerEndpoint):
        super().__init__(window);self.window=window;self.store=store;self.logger=logger or logging.getLogger(__name__)
        self.endpoint_factory=endpoint_factory;self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='hc-sync')
        self.endpoint=None;self.pairing=None;self.future=None;self.task=None;self.pending=None;self.conflict=None;self._resolution=None;self._queued_action=None;self._action_in_progress=False
        self.metadata_error=False
        try:self.pairing=load_pairing(store);paused=bool(self.pairing and is_paused(store))
        except Exception as exc:
            self.metadata_error=True;paused=False;self.logger.warning('Metadatos de sincronización no disponibles (%s); modo local',type(exc).__name__)
        self.applying=False;self.closed=False;self.dialog_open=False;self.next_sync=0.;self.retry_delay=2.;self._status=None;self._show_invitation=False
        self.stats=dict(checks=0,reconciles=0,refreshes=0,status_changes=0,presence_changes=0)
        self._presence_key=None;self._names=('', '');self._pressed=False;self._last_input=0.
        if self.pairing and not self.metadata_error:
            try:self._names=read_names(store)
            except Exception:self.logger.warning('No se pudieron leer los nombres de presencia')
        self.presence_panel=PresencePanel(window,self.open_dialog)
        self._presence_host=None;self._presence_layout=None
        window.stack.currentChanged.connect(self._mount_presence)
        self._mount_presence()
        QApplication.instance().installEventFilter(self)
        self.timer=QTimer(self);self.timer.setInterval(150);self.timer.timeout.connect(self.tick);self.timer.start()
        window.home_page.connect_requested.connect(self.open_dialog)
        window.shopping_page.sync_store=None if self.metadata_error else store
        self._set_status('Sincronización no disponible · modo local' if self.metadata_error else 'Modo local')
        if self.pairing and not paused: self._start(self.pairing)
        elif self.pairing:self._set_status('Sincronización pausada')

    def _mount_presence(self,*_):
        """Move the same widget only on navigation or responsive layout changes."""
        w=self.window;page=w.stack.currentWidget();panel=self.presence_panel
        if page is None:return
        linked=bool(self.pairing)
        if w.home_page.sync_button.isHidden()==(not linked):
            w.home_page.sync_button.setVisible(not linked)
        layout=None
        if page is not w.home_page:
            layout=page.presence_header
            if page is w.weekly_page and page.width()<900:
                layout=page.presence_overflow
        overflow=page is w.weekly_page and layout is w.weekly_page.presence_overflow
        if w.weekly_page.presence_overflow_host.isHidden()==(overflow and linked):
            w.weekly_page.presence_overflow_host.setVisible(overflow and linked)
        if page is not self._presence_host or layout is not self._presence_layout:
            if self._presence_layout is not None:self._presence_layout.removeWidget(panel)
            panel.hide();panel.setParent(page)
            if layout is not None:layout.addWidget(panel,0,Qt.AlignmentFlag.AlignVCenter)
            self._presence_host=page;self._presence_layout=layout
            panel.setVisible(linked)
        if page is w.home_page:
            panel.move(max(12,page.width()-panel.width()-14),12);panel.raise_()
        if panel.isHidden()==linked:panel.setVisible(linked)

    def _set_status(self,status):
        if status==self._status:return
        self._status=status;self.stats['status_changes']+=1
        # Stable title and button geometry. Presence is independent of data status.
        self.window.home_page.sync_button.setToolTip(status)

    def _update_presence(self):
        local_on=self.endpoint is not None and self.endpoint.available()
        if self.endpoint is not None:
            local,remote,remote_on=self.endpoint.presence();self._names=local,remote
        else:local,remote=self._names;remote_on=False
        key=(bool(self.pairing),local,remote,local_on,remote_on,self._status or '')
        if key!=self._presence_key:
            if self._presence_key is None or key[0]!=self._presence_key[0]:self._mount_presence()
            if self._presence_key is None or key[:5]!=self._presence_key[:5]:
                self.stats['presence_changes']+=1
                self.logger.info('Presencia local=%s remoto=%s',local_on,remote_on)
            self.presence_panel.render(*key);self._presence_key=key

    def eventFilter(self,obj,event):
        # Do not replace a control between press and release (including Qt test events).
        kind=event.type()
        if kind==QEvent.Type.Resize and obj is self.window.stack.currentWidget():
            self._mount_presence()
        if isinstance(obj,QWidget) and (obj is self.window or self.window.isAncestorOf(obj)):
            if kind==QEvent.Type.MouseButtonPress:self._pressed=True
            elif kind==QEvent.Type.MouseButtonRelease:self._pressed=False
            elif kind in (QEvent.Type.KeyPress,QEvent.Type.InputMethod):self._last_input=time.monotonic()
        if kind==QEvent.Type.WindowDeactivate and obj is self.window:self._pressed=False
        if kind==QEvent.Type.UngrabMouse and isinstance(obj,QWidget) and self.window.isAncestorOf(obj):self._pressed=False
        return False

    def _submit(self,task,fn):
        if self.future is not None or self.closed:return False
        self.task=task;self.future=self.executor.submit(fn);return True

    def _make_endpoint(self,pair):
        endpoint=self.endpoint_factory(self.store,pair,self.logger)
        endpoint.start();endpoint.check_network()
        return endpoint

    def _start(self,pair):
        self._set_status('Buscando otro ordenador…');self._submit('start',lambda:self._make_endpoint(pair))

    def _configure(self,pair,creator=False,replace=False,show_code=False):
        old=self.endpoint; self.endpoint=None;self.pending=None;self.conflict=None;self._resolution=None;self._show_invitation=show_code
        def work():
            if old:old.close()
            if replace:self.store.backup()
            set_pairing(self.store,pair,creator=creator,replace=replace)
            return self._make_endpoint(pair)
        self.pairing=pair;self._names=(self._names[0],'');self._set_status('Preparando conexión…');self._submit('start',work)

    def _fetch(self):
        e=self.endpoint;head=self.store.capture();confirmed=self.store.confirmation()
        candidate=e.candidate() or e.last_peer()
        if not candidate:
            e.check_network();return head,confirmed,None,False
        device,ip,port=candidate
        try:
            packet=e.pull(ip,port,device)
            # Persist validated remote history on the worker, even with an active
            # draft. Functional data are never applied by this phase.
            head,confirmed,needs=self.store.stage_exchange(packet)
            return head,confirmed,{'head':packet['head'],'revisions':[]},needs
        except (OSError,ConnectionError,TimeoutError) as exc:
            e.check_network();self.logger.debug('Sin conexión con el otro PC (%s)',type(exc).__name__);return head,confirmed,None,False

    def _safe(self):
        w=self.window;lib=w.library_page;weekly=w.weekly_page
        if self._pressed or QApplication.mouseButtons()!=Qt.MouseButton.NoButton or time.monotonic()-self._last_input<.35:return False
        if self.dialog_open or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:return False
        if weekly._editing_plan or weekly._generation_future is not None:return False
        if lib.mobile_controller is not None and lib.mobile_controller.delivering:return False
        if lib.mobile_service is not None:
            status=lib.mobile_service.manager.status()
            if status.get('active') or status.get('processing') or status.get('count'):return False
        if lib.notes_controller.store.pending:return False
        current=w.stack.currentWidget()
        if current is w.pantry_page:
            if current.sync_dirty:return False
            focus=QApplication.focusWidget()
            if isinstance(focus,(QLineEdit,QComboBox)) and current.isAncestorOf(focus):return False
        if current is lib:
            focus=QApplication.focusWidget()
            if focus is not None and (focus is lib.notes_preview or lib.notes_preview.isAncestorOf(focus)):return False
        return True

    def _apply(self,packet,prefer=None,heads=None):
        if not self._safe():return False
        # Only an actual reconciliation reaches this path. Serialize the commit and
        # view update on Qt, without processing nested events or disabling the stack.
        # Network and idle capture remain on the worker. A local UI write cannot
        # interleave between the SQLite commit and the corresponding view refresh.
        self.applying=True;self.pending=None;self.stats['reconciles']+=1;started=time.monotonic()
        try:
            if prefer:self.store.backup()
            r=self.store.reconcile(packet,prefer,heads,timeout=.15,confirm_equal=True)
            self.conflict=None
            if r['changed']:self._refresh_safely(r.get('changes'))
            self._set_status('Sincronizado' if r['head']==r['peer_head'] else 'Cambios pendientes de confirmar')
            self.next_sync=time.monotonic()+1.
        except SyncConflict as exc:
            self.conflict=exc
            if exc.changed:self._refresh_safely(exc.changes)
            self._set_status('Cambios en conflicto');self.next_sync=time.monotonic()+2.
        except sqlite3.OperationalError as exc:
            if 'locked' in str(exc).lower() or 'busy' in str(exc).lower():
                self.pending=packet;self._set_status('Cambios recibidos · pendientes de aplicar');self.next_sync=time.monotonic()+2.
                return False
            self.logger.warning('Sincronización local no completada (OperationalError)');self._set_status('No se ha podido sincronizar');self.next_sync=time.monotonic()+2.
        except Exception as exc:
            self.logger.warning('Sincronización local no completada (%s)',type(exc).__name__)
            self._set_status('No se ha podido sincronizar');self.next_sync=time.monotonic()+2.
        finally:
            self.applying=False
            self.logger.info('Reconciliación local %.1f ms; contadores %s',(time.monotonic()-started)*1000,self.stats)
        return True

    def _refresh_view(self,changes=None):
        w=self.window;current=w.stack.currentWidget();changes=changes or dict(plan=True,shopping=True,detail_ids=None,note_ids=None)
        if current is w.weekly_page and changes['plan']:
            return current.sync_plan(w.planning_service.load_active())
        if current is w.library_page:
            lib=current;rid=lib.selected_recipe_id();detail=changes['detail_ids'];notes=changes['note_ids'];updated=False
            if detail is None or detail:
                for idx,kind in enumerate(LIBRARY_TYPES):
                    table=lib.tables[kind];rows=lib.repository.list_recipes(kind)
                    before=[(table.item(i,0).data(Qt.ItemDataRole.UserRole),table.item(i,0).text(),table.item(i,1).text(),table.item(i,2).text()) for i in range(table.rowCount())]
                    after=[(r['id'],r['name'],_display_number(r['kcal']),str(r['ingredient_count'])) for r in rows]
                    if before==after:continue
                    selected=table.selected_recipe_id();scroll=table.verticalScrollBar().value();horizontal=table.horizontalScrollBar().value()
                    blocker=QSignalBlocker(table)
                    table.populate(rows)
                    for i,r in enumerate(rows):
                        if r['id']==selected:table.selectRow(i);break
                    del blocker
                    table.verticalScrollBar().setValue(scroll);table.horizontalScrollBar().setValue(horizontal)
                    tab_text=f'{kind.value} ({len(rows)})'
                    if lib.tabs.tabText(idx)!=tab_text:lib.tabs.setTabText(idx,tab_text)
                    updated=True
            new_id=lib.selected_recipe_id()
            if new_id!=rid or (rid is not None and (detail is None or rid in detail)):
                lib.show_selected_recipe();updated=True
            if new_id is not None and new_id==rid and (notes is None or rid in notes):
                lib.notes_controller.reload();updated=True
            return updated
        if current in (w.pantry_page,w.shopping_page) and changes['shopping']:
            if w.planning_service.load_active() is None:w.show_home();return True
            return current.sync_refresh()
        return False

    def _refresh_safely(self,changes=None):
        try:
            if self._refresh_view(changes):
                self.stats['refreshes']+=1
                if changes:self.logger.info('Actualización visual: plan=%s compra=%s detalles=%d notas=%d',changes['plan'],changes['shopping'],len(changes['detail_ids']),len(changes['note_ids']))
        except Exception as exc:
            self.logger.warning('Datos sincronizados, no se pudo refrescar la vista (%s)',type(exc).__name__)
            # Never leave an editable stale form after an unexpected refresh failure.
            self.window._normal_window_limits();self.window.stack.setCurrentWidget(self.window.home_page)

    def tick(self):
        if self.closed or self.applying:return
        self._update_presence()  # independent of network tasks or data conflicts
        if self.future is not None:
            if not self.future.done():return
            future,task=self.future,self.task;self.future=None;self.task=None
            try:
                result=future.result()
                if task=='start':
                    self.endpoint=result;self.pairing=result.pairing;self.next_sync=0;self.retry_delay=2.;self._set_status('Buscando otro ordenador…')
                    if self._show_invitation:
                        self._show_invitation=False;QTimer.singleShot(0,self.open_dialog)
                elif task=='stop':self._set_status('Sincronización pausada')
                elif task=='backup':self._set_status('Copia de seguridad creada')
                elif task=='address':self.next_sync=0
                elif task=='fetch':
                    local,confirmed,packet,needs=result;self.stats['checks']+=1
                    if self.stats['checks']%30==0:self.logger.info('Sincronización periódica: %s',self.stats)
                    if packet is None:
                        self._set_status('Otro ordenador no disponible'+(' · Cambios pendientes' if local!=confirmed or self.pending is not None else ''))
                        self.next_sync=time.monotonic()+self.retry_delay;self.retry_delay=min(15.,self.retry_delay*1.5)
                    else:
                        self.retry_delay=2.;self.next_sync=time.monotonic()+2.
                        if self._resolution is not None and tuple(self._resolution[1])!=(local,packet['head']):
                            self._resolution=None;self.conflict=None
                        if not needs:
                            self.pending=None;self.conflict=None;self._resolution=None
                            self._set_status('Sincronizado' if local==confirmed==packet['head'] else 'Cambios pendientes de confirmar')
                        else:
                            self.pending=packet
                            if self._resolution is not None:
                                prefer,heads=self._resolution
                                if self._apply(packet,prefer,heads):self._resolution=None
                            elif self.conflict is not None and self.conflict.heads==(local,packet['head']):
                                self._set_status('Cambios en conflicto')
                            else:
                                self.conflict=None
                                if not self._apply(packet):self._set_status('Cambios recibidos · pendientes de aplicar')
            except Exception as exc:
                self.logger.warning('Sincronización local no completada (%s)',type(exc).__name__)
                self._set_status(str(exc) if isinstance(exc, IncompatiblePeer) else 'No se ha podido sincronizar');self.next_sync=time.monotonic()+2.
                if task=='start':
                    try:self.pairing=load_pairing(self.store)
                    except Exception:self.metadata_error=True;self.pairing=None;self.window.shopping_page.sync_store=None
        if self.future is not None or self._action_in_progress:return
        if self._queued_action is not None:
            action=self._queued_action;self._queued_action=None;self._execute_action(action);return
        if self.endpoint is None:return
        # A deferred packet is never applied later as-is: the next fresh pull
        # supplies the current remote head, and reconcile captures latest local data.
        if time.monotonic()>=self.next_sync:self._submit('fetch',self._fetch)

    def _question(self,text):
        return QMessageBox.question(self.window,'HEMOS CONECTADO',text,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes

    def _dialog(self,title):
        d=QDialog(self.window);d.setWindowTitle(title);d.setMinimumWidth(540)
        d.setStyleSheet(f'QDialog {{background:{CREAM};color:{TEXT};}} QLabel {{color:{OLIVE};}}'+SOFT_BUTTON_STYLE)
        l=QVBoxLayout(d);l.setContentsMargins(22,20,22,20);l.setSpacing(12);return d,l

    def _button(self,layout,label,fn,primary=False):
        b=QPushButton(label);b.setStyleSheet(PRIMARY_BUTTON_STYLE if primary else SOFT_BUTTON_STYLE);b.clicked.connect(fn);layout.addWidget(b);return b

    def open_dialog(self):
        if self.closed or self.dialog_open or self.applying or self._queued_action is not None or self._action_in_progress:return
        if self.metadata_error:
            QMessageBox.warning(self.window,'HEMOS CONECTADO','No se han podido leer los datos de vinculación. Puedes seguir utilizando HEMOS COMIDO localmente. Conserva una copia de tu carpeta de datos antes de intentar reparar la conexión.');return
        self.dialog_open=True;action=[None];d,l=self._dialog('HEMOS CONECTADO')
        heading=QLabel('HEMOS CONECTADO');heading.setStyleSheet('font-size:23px;font-weight:800;');heading.setAlignment(Qt.AlignmentFlag.AlignCenter);l.addWidget(heading)
        status=QLabel(self._status);status.setWordWrap(True);l.addWidget(status)
        desc=QLabel('Tus datos permanecen en este ordenador. Los dos equipos pueden trabajar aunque el otro esté apagado.');desc.setWordWrap(True);l.addWidget(desc)
        def select(kind,arg=None):action[:]=[(kind,arg)];d.accept()
        controls=[]
        if not self.pairing:
            controls.append(self._button(l,'CREAR NUESTRO HOGAR',lambda:select('create'),True))
            controls.append(self._button(l,'VINCULAR ESTE ORDENADOR',lambda:select('join')))
        else:
            controls.append(self._button(l,'IDENTIFICAR ESTE ORDENADOR',lambda:select('name')))
            if not self.store.peer():
                label=QLabel('Copia este código privado en el otro ordenador. No lo compartas con terceros.');label.setWordWrap(True);l.addWidget(label)
                code=QLineEdit(self.pairing.code());code.setReadOnly(True);l.addWidget(code)
                self._button(l,'COPIAR CÓDIGO',lambda:QApplication.clipboard().setText(code.text()))
            if self.endpoint:
                hint=getattr(self.endpoint,'local_hint','')
                if hint:l.addWidget(QLabel('Dirección alternativa de este ordenador: '+hint))
                controls.append(self._button(l,'SINCRONIZAR AHORA',lambda:select('sync'),True))
                controls.append(self._button(l,'PAUSAR SINCRONIZACIÓN',lambda:select('pause')))
                controls.append(self._button(l,'DIRECCIÓN ALTERNATIVA',lambda:select('address')))
            else:controls.append(self._button(l,'REANUDAR / RECONECTAR',lambda:select('resume'),True))
            controls.append(self._button(l,'NUEVA INVITACIÓN (REEMPLAZAR OTRO PC)',lambda:select('rotate')))
            controls.append(self._button(l,'INTRODUCIR INVITACIÓN RENOVADA',lambda:select('rejoin')))
            controls.append(self._button(l,'CREAR COPIA DE SEGURIDAD',lambda:select('backup')))
            if self.conflict and self.conflict.heads:
                controls.append(self._button(l,'REVISAR CAMBIOS EN CONFLICTO',lambda:select('conflict'),True))
        self._button(l,'CERRAR',d.reject)
        timer=QTimer(d);timer.setInterval(150)
        def update():
            if status.text()!=self._status:status.setText(self._status)
            for b in controls:
                enabled=self.future is None or self.task=='fetch'
                if b.isEnabled()!=enabled:b.setEnabled(enabled)
        timer.timeout.connect(update);update();timer.start()
        try:d.exec()
        finally:timer.stop();self.dialog_open=False;d.deleteLater()
        if action[0] is None:return
        if self.future is not None:self._queued_action=action[0];return
        self._execute_action(action[0])

    def _execute_action(self,action):
        kind,_=action
        self._action_in_progress=True;self.dialog_open=True
        try:
            if kind=='create':
                if self._question('¿Crear un hogar compartido con los datos de este ordenador? Se hará una copia de seguridad antes de vincular. Los datos no se enviarán hasta conectar un ordenador autorizado.'):
                    self._configure(Pairing.generate(),creator=True,show_code=True)
            elif kind in ('join','rejoin'):
                code,ok=QInputDialog.getText(self.window,'Vincular ordenador','Introduce el código privado del otro ordenador:')
                if not ok:return
                try:pair=Pairing.parse(code)
                except ValueError:QMessageBox.warning(self.window,'HEMOS CONECTADO','El código no es válido.');return
                if self._question('¿Vincular este ordenador? Se conservará una copia de seguridad. Se combinarán los cambios compatibles y se pedirá tu decisión ante conflictos. No se sobrescribirá una base completa.'):
                    self._configure(pair,replace=kind=='rejoin')
            elif kind=='rotate':
                if self._question('¿Reemplazar la invitación? El otro ordenador perderá el acceso hasta que introduzca el código nuevo. Todos tus datos locales se conservan.'):
                    self._configure(Pairing(self.pairing.house,Pairing.generate().secret),replace=True,show_code=True)
            elif kind=='pause':
                old=self.endpoint;self.endpoint=None;self.pending=None;self.conflict=None;self._resolution=None
                def stop():
                    old.close();pause_pairing(self.store)
                self._submit('stop',stop);self._set_status('Sincronización pausada')
            elif kind=='resume':
                pair=self.pairing
                def work():resume_pairing(self.store);return self._make_endpoint(pair)
                self._submit('start',work);self._set_status('Buscando otro ordenador…')
            elif kind=='address':
                ip,ok=QInputDialog.getText(self.window,'Dirección alternativa','Introduce la IPv4 privada mostrada por el otro ordenador (solo si no se localiza automáticamente):')
                if ok:
                    from .peer_transport import local_address
                    if not local_address(ip.strip()):QMessageBox.warning(self.window,'HEMOS CONECTADO','Introduce una dirección de red local válida.');return
                    self._submit('address',lambda:self.endpoint.set_manual_address(ip.strip()))
            elif kind=='name':
                self._action_in_progress=False  # naming does not replace the endpoint
                value,ok=QInputDialog.getText(self.window,'Identificar este ordenador','Nombre (máximo 32 caracteres):',text=self._names[0])
                if ok:
                    try:
                        value=clean_name(value)
                        if self.endpoint:self.endpoint.set_name(value)
                        else:save_name(self.store,value)
                        self._names=(value,self._names[1]);self.next_sync=0
                    except ValueError:QMessageBox.warning(self.window,'HEMOS CONECTADO','Introduce un nombre de hasta 32 caracteres, sin caracteres de control.')
                    except sqlite3.Error:QMessageBox.warning(self.window,'HEMOS CONECTADO','No se ha podido guardar el nombre. Inténtalo de nuevo.')
            elif kind=='sync':self.next_sync=0
            elif kind=='backup':self._submit('backup',self.store.backup)
            elif kind=='conflict':
                self._action_in_progress=False;self.dialog_open=False;self.review_conflict()
        finally:self.dialog_open=False;self._action_in_progress=False

    def review_conflict(self):
        conflict=self.conflict
        if not conflict or not conflict.heads:return
        try:local,remote=self.store.conflict_states(conflict.heads)
        except Exception:QMessageBox.warning(self.window,'HEMOS CONECTADO','No se han podido recuperar las dos versiones.');return
        gids={k for k in set(local['recipes'])|set(remote['recipes']) if local['recipes'].get(k)!=remote['recipes'].get(k)}
        d,l=self._dialog('Revisar cambios');d.resize(950,620);message=QLabel('\n'.join(conflict.conflicts)+'\n\nLos cambios independientes se conservarán. Si hay un conflicto de menú, se elegirá el plan completo con sus bloqueos y existencias. Decide únicamente desde uno de los dos equipos.');message.setTextFormat(Qt.TextFormat.PlainText);message.setWordWrap(True);l.addWidget(message)
        row=QHBoxLayout();l.addLayout(row,1)
        for name,state in [('Este ordenador',local),('Otro ordenador',remote)]:
            col=QVBoxLayout();row.addLayout(col,1);col.addWidget(QLabel(name));view=QTextBrowser();view.setDocument(PassiveDocument(view));view.setOpenLinks(False);view.setOpenExternalLinks(False);view.setHtml(_summary(state,gids,local['plan']!=remote['plan']));col.addWidget(view)
        choice=[None]
        def choose(v):choice[0]=v;d.accept()
        self._button(l,'CONSERVAR MI VERSIÓN DE LOS CONFLICTOS',lambda:choose('local'))
        self._button(l,'CONSERVAR LA VERSIÓN DEL OTRO PC EN LOS CONFLICTOS',lambda:choose('remote'))
        self._button(l,'DECIDIR MÁS TARDE',d.reject)
        self.dialog_open=True
        try:d.exec()
        finally:self.dialog_open=False;d.deleteLater()
        self.dialog_open=True
        try:confirmed=bool(choice[0] and self._question('¿Confirmar esta resolución? Se creará una copia de seguridad. Si los datos cambian antes de aplicarla, se solicitará revisar otra vez.'))
        finally:self.dialog_open=False
        if confirmed:
            # Confirm both heads on a fresh authenticated round trip before committing.
            self._resolution=(choice[0],conflict.heads);self.next_sync=0

    def close(self):
        if self.closed:return
        self.closed=True;self.timer.stop();QApplication.instance().removeEventFilter(self)
        self.logger.info("Contadores finales de sincronización %s",self.stats)
        # Called after Qt event loop. Finish real writes, do not abandon SQLite.
        self.executor.shutdown(wait=True,cancel_futures=False)
        if self.future is not None and self.task=='start':
            try:self.endpoint=self.future.result()
            except Exception:pass
        if self.endpoint:self.endpoint.close();self.endpoint=None
