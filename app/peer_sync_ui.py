"""Qt boundary for the peer service. Network and database merge work stay off Qt.

Remote writes are deferred during modal dialogs, active recipe drafts, pantry
forms, mobile uploads and generation. A completed merge refreshes the view only
on the GUI thread. This is intentionally conservative about unsaved local edits.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from html import escape
import logging
import time

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtWidgets import (QApplication,QDialog,QHBoxLayout,QVBoxLayout,QLabel,
    QLineEdit,QTextBrowser,QPushButton,QMessageBox,QInputDialog)
from .peer_sync import SyncStore, SyncConflict
from .peer_transport import (Pairing,PeerEndpoint,load_pairing,set_pairing,is_paused,
                            pause_pairing,resume_pairing)
from .ui import SOFT_BUTTON_STYLE, PRIMARY_BUTTON_STYLE, OLIVE, CREAM, TEXT
from .rich_text_editor import PassiveDocument
from .recipe_notes import safe_html

TITLE='Hemos Comido — v0.1 BLOCK 07 BUILD01'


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


class SyncController(QObject):
    def __init__(self,window,store:SyncStore,logger=None,*,endpoint_factory=PeerEndpoint):
        super().__init__(window);self.window=window;self.store=store;self.logger=logger or logging.getLogger(__name__)
        self.endpoint_factory=endpoint_factory;self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='hc-sync')
        self.endpoint=None;self.pairing=None;self.future=None;self.task=None;self.pending=None;self.conflict=None
        self.metadata_error=False
        try:self.pairing=load_pairing(store);paused=bool(self.pairing and is_paused(store))
        except Exception as exc:
            self.metadata_error=True;paused=False;self.logger.warning('Metadatos de sincronización no disponibles (%s); modo local',type(exc).__name__)
        self.applying=False;self.closed=False;self.dialog_open=False;self.next_sync=0.;self.retry_delay=2.;self._status='Modo local';self._show_invitation=False
        self.timer=QTimer(self);self.timer.setInterval(150);self.timer.timeout.connect(self.tick);self.timer.start()
        window.home_page.connect_requested.connect(self.open_dialog)
        window.shopping_page.sync_store=None if self.metadata_error else store
        self._set_status('Sincronización no disponible · modo local' if self.metadata_error else 'Modo local')
        if self.pairing and not paused: self._start(self.pairing)
        elif self.pairing:self._set_status('Sincronización pausada')

    def _set_status(self,status):
        self._status=status
        self.window.home_page.sync_button.setText('HEMOS CONECTADO' if status=='Modo local' else 'HEMOS CONECTADO · '+('Pendiente' if len(status)>29 else status))
        self.window.home_page.sync_button.setToolTip(status)
        self.window.setWindowTitle(TITLE if status=='Modo local' else TITLE+' · '+status)

    def _submit(self,task,fn):
        if self.future is not None or self.closed:return False
        self.task=task;self.future=self.executor.submit(fn);return True

    def _make_endpoint(self,pair):
        endpoint=self.endpoint_factory(self.store,pair,self.logger)
        endpoint.start()
        try:
            from .mobile_transfer import local_ipv4
            endpoint.local_hint=local_ipv4()
        except Exception:endpoint.local_hint=''
        return endpoint

    def _start(self,pair):
        self._set_status('Buscando otro ordenador…');self._submit('start',lambda:self._make_endpoint(pair))

    def _configure(self,pair,creator=False,replace=False,show_code=False):
        old=self.endpoint; self.endpoint=None;self.pending=None;self.conflict=None;self._show_invitation=show_code
        def work():
            if old:old.close()
            if replace:self.store.backup()
            set_pairing(self.store,pair,creator=creator,replace=replace)
            return self._make_endpoint(pair)
        self.pairing=pair;self._set_status('Preparando conexión…');self._submit('start',work)

    def _fetch(self):
        e=self.endpoint;head=self.store.capture();confirmed=self.store.confirmation()
        candidate=e.candidate() or e.last_peer()
        if not candidate:return head,confirmed,None
        device,ip,port=candidate
        try:
            packet=e.pull(ip,port,device)
            if packet['head']==head and not packet['revisions']:
                current=self.store.capture()
                if current==head:self.store.confirm(head);confirmed=head
                head=current
            return head,confirmed,packet
        except (OSError,ConnectionError,TimeoutError) as exc:
            self.logger.debug('Sin conexión con el otro PC (%s)',type(exc).__name__);return head,confirmed,None

    def _safe(self):
        w=self.window;lib=w.library_page;weekly=w.weekly_page
        if self.dialog_open or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None:return False
        if weekly._editing_plan or weekly._generation_future is not None:return False
        if lib.mobile_controller is not None and lib.mobile_controller.delivering:return False
        if lib.mobile_service is not None:
            status=lib.mobile_service.manager.status()
            if status.get('active') or status.get('processing') or status.get('count'):return False
        if lib.notes_controller.store.pending:return False
        current=w.stack.currentWidget()
        if current is w.pantry_page and current.sync_dirty:return False  # never overwrite an unsaved stock form
        if current is lib:
            focus=QApplication.focusWidget()
            if focus is not None and (focus is lib.notes_preview or lib.notes_preview.isAncestorOf(focus)):return False
        return True

    def _apply(self,packet,prefer=None,heads=None):
        if not self._safe():return False
        self.applying=True;self.window.stack.setEnabled(False);self._set_status('Sincronizando…')
        def work():
            if prefer:self.store.backup()
            r=self.store.reconcile(packet,prefer,heads)
            if r['head']==r['peer_head']:self.store.confirm(r['head'])
            return r
        if not self._submit('apply',work):
            self.applying=False;self.window.stack.setEnabled(True);return False
        self.pending=None;return True

    def _refresh_view(self):
        w=self.window;current=w.stack.currentWidget()
        if current is w.weekly_page:
            page=w.weekly_page;old=page.current_plan;plan=w.planning_service.load_active()
            if plan is None:page.enter(page.period_type)
            elif old is None or old.period_key!=plan.period_key:
                page.page_index=0
                page.enter(page.period_type)
            else:page.display_plan(plan)
        elif current is w.library_page:
            lib=w.library_page;rid=lib.selected_recipe_id();tab=lib.tabs.currentIndex();lib.refresh_library();lib.tabs.setCurrentIndex(tab)
            if rid is not None:
                table=lib.tabs.currentWidget()
                for i in range(table.rowCount()):
                    if table.item(i,0).data(Qt.ItemDataRole.UserRole)==rid:table.selectRow(i);break
        elif current is w.pantry_page:
            if w.planning_service.load_active() is None:w.show_home()
            else:w.pantry_page.enter()
        elif current is w.shopping_page:
            if w.planning_service.load_active() is None:w.show_home()
            else:w.shopping_page.enter()

    def _refresh_safely(self):
        try:self._refresh_view()
        except Exception as exc:
            self.logger.warning('Datos sincronizados, no se pudo refrescar la vista (%s)',type(exc).__name__)
            # Data are already committed. Leave the old form rather than edit it.
            self.window._normal_window_limits();self.window.stack.setCurrentWidget(self.window.home_page)

    def tick(self):
        if self.closed:return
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
                    local,confirmed,packet=result
                    if packet is None:
                        # Do not keep saying synchronized after loss of contact.
                        self._set_status('Otro ordenador no disponible'+(' · Cambios pendientes' if local!=confirmed else ''))
                        self.next_sync=time.monotonic()+self.retry_delay;self.retry_delay=min(15.,self.retry_delay*1.5)
                    else:
                        self.retry_delay=2.;self.next_sync=time.monotonic()+2.
                        # Identical confirmed head needs no UI interruption.
                        if local==confirmed==packet['head'] and not packet['revisions']:
                            self.pending=None;self.conflict=None;self._set_status('Sincronizado')
                        else:
                            self.pending=packet
                            if self.conflict is not None and self.conflict.heads==(local,packet['head']):
                                self._set_status('Cambios en conflicto')
                            else:
                                self.conflict=None
                                if not self._safe():self._set_status('Cambios recibidos · pendientes de aplicar')
                elif task=='apply':
                    self.conflict=None
                    if result['changed']:self._refresh_safely()
                    self._set_status('Sincronizado' if result['head']==result['peer_head'] else 'Cambios pendientes de confirmar')
                    self.next_sync=time.monotonic()+1.
            except SyncConflict as exc:
                self.conflict=exc
                if exc.changed:self._refresh_safely()
                self._set_status('Cambios en conflicto');self.next_sync=time.monotonic()+3.
            except Exception as exc:
                self.logger.warning('Sincronización local no completada (%s)',type(exc).__name__)
                self._set_status('No se ha podido sincronizar');self.next_sync=time.monotonic()+10.
                if task=='start':
                    try:self.pairing=load_pairing(self.store)
                    except Exception:self.metadata_error=True;self.pairing=None;self.window.shopping_page.sync_store=None
            finally:
                if task=='apply':self.applying=False;self.window.stack.setEnabled(True)
        if self.future is not None or self.dialog_open or self.endpoint is None:return
        if self.pending is not None and self.conflict is None and self._safe():
            if self._apply(self.pending):return
        if time.monotonic()>=self.next_sync:
            self._submit('fetch',self._fetch)

    def _question(self,text):
        return QMessageBox.question(self.window,'HEMOS CONECTADO',text,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes

    def _dialog(self,title):
        d=QDialog(self.window);d.setWindowTitle(title);d.setMinimumWidth(540)
        d.setStyleSheet(f'QDialog {{background:{CREAM};color:{TEXT};}} QLabel {{color:{OLIVE};}}'+SOFT_BUTTON_STYLE)
        l=QVBoxLayout(d);l.setContentsMargins(22,20,22,20);l.setSpacing(12);return d,l

    def _button(self,layout,label,fn,primary=False):
        b=QPushButton(label);b.setStyleSheet(PRIMARY_BUTTON_STYLE if primary else SOFT_BUTTON_STYLE);b.clicked.connect(fn);layout.addWidget(b);return b

    def open_dialog(self):
        if self.closed or self.dialog_open or self.applying:return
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
            status.setText(self._status)
            for b in controls:b.setEnabled(self.future is None)
        timer.timeout.connect(update);update();timer.start()
        try:d.exec()
        finally:timer.stop();self.dialog_open=False;d.deleteLater()
        if action[0] is None or self.future is not None:return
        kind,_=action[0]
        self.dialog_open=True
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
                old=self.endpoint;self.endpoint=None;self.pending=None;self.conflict=None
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
            elif kind=='sync':self.next_sync=0
            elif kind=='backup':self._submit('backup',self.store.backup)
            elif kind=='conflict':
                self.dialog_open=False;self.review_conflict()
        finally:self.dialog_open=False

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
            # Imported remote revisions are already durable, so only its head is needed.
            if self._apply({'head':conflict.heads[1],'revisions':[]},choice[0],conflict.heads):self.conflict=None
            else:QMessageBox.information(self.window,'HEMOS CONECTADO','Cierra las ediciones pendientes y vuelve a revisar el conflicto.')

    def close(self):
        if self.closed:return
        self.closed=True;self.timer.stop()
        # Called after Qt event loop. Finish real writes, do not abandon SQLite.
        self.executor.shutdown(wait=True,cancel_futures=False)
        if self.future is not None and self.task=='start':
            try:self.endpoint=self.future.result()
            except Exception:pass
        if self.endpoint:self.endpoint.close();self.endpoint=None
