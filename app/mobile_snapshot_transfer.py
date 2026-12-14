"""Independent, read-only temporary LAN transfer. CORS only on the FIX01 direct route; no uploads."""
from __future__ import annotations

from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import secrets
import socket
import threading
import time
from datetime import date
from urllib.parse import urlsplit

from .mobile_snapshot import validate_snapshot, filename
from .shopping_export import _json
from .mobile_transfer import local_ipv4
from .mobile_snapshot_qr import session_code

PWA_ORIGIN = "https://javierjb23.github.io"

TTL=900
PRIVATE_NETS=tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))


def private(addr):
    try: return any(ipaddress.ip_address(addr) in n for n in PRIVATE_NETS)
    except ValueError: return False


class SnapshotSession:
    def __init__(self, packet, *, host=None, clock=time.monotonic, ttl=TTL, demo=False):
        self.data=_json(validate_snapshot(packet)); self.filename=("ENSAYO_" if demo else "")+filename(packet)
        plan=packet['plan']; mode={"weekly":"SEMANAL","biweekly":"BISEMANAL","monthly":"MENSUAL"}[plan["period_type"]]
        start=date.fromisoformat(plan["start_date"]).strftime("%d/%m/%Y"); end=date.fromisoformat(plan["end_date"]).strftime("%d/%m/%Y")
        self.summary=("ENSAYO · " if demo else "")+f"{mode} · {start} — {end} · {len(packet['recipes'])} recetas"
        self.clock=clock; self.ttl=ttl; self.token=secrets.token_urlsafe(32); self.deadline=0
        self.host=host or local_ipv4(); self.server=None; self.thread=None; self.timer=None
        self.lock=threading.Lock(); self.downloads=0; self.closed=False; self._diagnostic_counts={}
        self.connections=set(); self.capacity=threading.BoundedSemaphore(4)
        # Explicit loopback accepted only for development/tests.
        if self.host!='127.0.0.1' and not private(self.host): raise ValueError('Conecta el PC a una red privada de confianza.')

    def diagnostic_counts(self):
        """Aggregate method/status only; never record IPs, tokens, URLs or content."""
        with self.lock:return dict(self._diagnostic_counts)

    @property
    def remaining(self):
        return max(0,int(self.deadline-self.clock())) if not self.closed else 0

    def start(self):
        if self.closed or self.server is not None: raise RuntimeError('Sesión ya utilizada.')
        session=self
        class Server(ThreadingHTTPServer):
            daemon_threads=True
            request_queue_size=8
            def process_request(self,request,client_address):
                if not session.capacity.acquire(blocking=False):self.shutdown_request(request);return
                with session.lock:
                    if session.closed:session.capacity.release();self.shutdown_request(request);return
                    session.connections.add(request)
                try:super().process_request(request,client_address)
                except BaseException:
                    with session.lock:session.connections.discard(request)
                    session.capacity.release();self.shutdown_request(request);raise
            def process_request_thread(self,request,client_address):
                try:super().process_request_thread(request,client_address)
                finally:
                    with session.lock:session.connections.discard(request)
                    session.capacity.release()
            def handle_error(self,request,client_address): pass  # no sensitive URLs in logs
            def get_request(self):
                s,a=super().get_request(); s.settimeout(8); return s,a
        class Handler(BaseHTTPRequestHandler):
            protocol_version='HTTP/1.0'
            def log_message(self,*args): pass
            def reply(self,status,body=b'',mime='text/plain; charset=utf-8',attachment=False,cors=False,preflight=False):
                if self.command in ('OPTIONS','GET'):
                    with session.lock:
                        key=(self.command,status);session._diagnostic_counts[key]=session._diagnostic_counts.get(key,0)+1
                self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Content-Length',str(len(body)))
                self.send_header('Cache-Control','no-store'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
                self.send_header('Connection','close')
                if cors:
                    self.send_header('Access-Control-Allow-Origin',PWA_ORIGIN); self.send_header('Vary','Origin')
                    if preflight:
                        self.send_header('Access-Control-Allow-Methods','GET')
                        if self.headers.get('Access-Control-Request-Private-Network')=='true':self.send_header('Access-Control-Allow-Private-Network','true')
                if attachment:self.send_header('Content-Disposition',f'attachment; filename="{session.filename}"')
                self.end_headers(); self.wfile.write(body); self.close_connection=True
            def direct_path(self):
                return secrets.compare_digest(self.path.encode('utf-8'),f'/snapshot/{session.token}/direct'.encode('ascii'))
            def direct_auth(self):
                return (self.headers.get_all('Host')==[session.authority] and
                    self.headers.get_all('Origin')==[PWA_ORIGIN] and
                    (self.client_address[0]=='127.0.0.1' or private(self.client_address[0])) and
                    not self.headers.get('Transfer-Encoding') and self.headers.get('Content-Length') in (None,'0'))
            def do_OPTIONS(self):
                if not self.direct_path():return self.reply(405)
                if not self.direct_auth():return self.reply(403)
                if session.closed or session.clock()>=session.deadline:return self.reply(410,cors=True)
                if self.headers.get_all('Access-Control-Request-Method')!=['GET'] or self.headers.get('Access-Control-Request-Headers') or self.headers.get('Access-Control-Request-Private-Network') not in (None,'true'):return self.reply(403)
                return self.reply(204,cors=True,preflight=True)
            def do_GET(self):
                try:
                    if self.direct_path():
                        if not self.direct_auth():return self.reply(403)
                        if session.closed or session.clock()>=session.deadline:return self.reply(410,cors=True)
                        self.reply(200,session.data,'application/json; charset=utf-8',cors=True)
                        with session.lock:session.downloads+=1
                        return
                    if self.headers.get_all('Host')!=[session.authority] or self.headers.get('Origin') not in (None,session.origin):
                        return self.reply(403,b'Acceso no autorizado.')
                    if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Length') not in (None,'0'):
                        return self.reply(400,b'Solicitud no valida.')
                    if self.client_address[0]!='127.0.0.1' and not private(self.client_address[0]):return self.reply(403)
                    u=urlsplit(self.path)
                    if u.scheme or u.netloc or u.query or u.fragment:return self.reply(404)
                    parts=u.path.split('/')
                    if len(parts)!=4 or parts[:2]!=['','snapshot'] or not secrets.compare_digest(parts[2].encode('utf-8'),session.token.encode('ascii')) or parts[3] not in ('','data'):
                        return self.reply(404)
                    if session.closed or session.clock()>=session.deadline:return self.reply(410,b'Sesion caducada.')
                    if parts[3]=='data':
                        self.reply(200,session.data,'application/json; charset=utf-8',True)
                        with session.lock:session.downloads+=1
                        return
                    page=f'''<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hemos Comido · Actualizar</title><style>body{{font:17px system-ui;background:#f7f1e7;color:#4d563c;margin:24px;line-height:1.55}}a{{display:block;background:#4d563c;color:white;border-radius:12px;padding:15px;text-align:center}}</style><h1>HEMOS ACTUALIZADO</h1><p>{escape(session.summary)}</p><p>Solo en tu Wi-Fi doméstica de confianza. Esta descarga local HTTP no está cifrada.</p><a href="data" download>DESCARGAR DATOS</a><p>Importa el archivo en Hemos Comido.</p></html>'''
                    self.reply(200,page.encode('utf-8'),'text/html; charset=utf-8')
                except (OSError,ValueError,UnicodeError): self.close_connection=True
            def reject(self):self.reply(405,b'Operacion no permitida.')
            do_POST=do_PUT=do_DELETE=do_PATCH=do_HEAD=reject
        self.server=Server((self.host,0),Handler)
        self.authority=f'{self.host}:{self.server.server_port}'; self.origin='http://'+self.authority
        self.deadline=self.clock()+self.ttl
        self.thread=threading.Thread(target=self.server.serve_forever,kwargs={'poll_interval':0.1},daemon=True); self.thread.start()
        self.timer=threading.Timer(self.ttl,self.close); self.timer.daemon=True; self.timer.start()
        return f'{self.origin}/snapshot/{self.token}/'

    def qr_code(self, demo=False):
        if not self.server or self.closed or self.remaining<=0:raise ValueError("Sesión caducada.")
        return session_code(self.host,self.server.server_port,self.token,self.data,demo)

    def close(self):
        with self.lock:
            if self.closed:return
            self.closed=True; server=self.server; timer=self.timer; connections=tuple(self.connections)
        for conn in connections:
            try:conn.shutdown(socket.SHUT_RDWR)
            except OSError:pass
        if timer:timer.cancel()
        if server:server.shutdown();server.server_close()
        if self.thread and self.thread is not threading.current_thread():self.thread.join(timeout=1)

    def __enter__(self):self.start();return self
    def __exit__(self,*args):self.close()
