"""Temporary LAN upload capability; no access to the recipe database.
Only completed, validated files can be leased to the existing import flow.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import shutil
import socket
import tempfile
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from .document_extraction import SUPPORTED, MAX_FILE, MAX_PIXELS, MAX_PAGES, _check
from .resources import resource_path

MAX_FILES = 40
MAX_TOTAL = 100 * 1024 * 1024
SESSION_SECONDS = 900
BATCH_IDLE_SECONDS = 45
TERMINAL_SECONDS = 1800
MAX_TERMINALS = 64


class TransferError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Session:
    token: str
    deadline: float


class SessionManager:
    def __init__(self, logger=None, clock=time.monotonic):
        self.clock = clock
        self.log = logger or logging.getLogger(__name__)
        self.lock = threading.RLock()
        self.session = None
        self.batch = None
        self.batch_last = 0
        self.attempts = 0
        self.pending = []
        self.leased = []
        self.receiving = False
        self.connected = False
        self.interrupted = False
        self.closed = False
        self.pc_busy = False
        self.temp = None
        self.terminals = {}
        self.shopping = None
        self.shopping_receipts = set()
        self.allow_upload = False

    def _remember_terminal(self, reason):
        if self.session:
            key = hashlib.sha256(self.session.token.encode()).digest()
            self.terminals[key] = (reason, self.clock() + TERMINAL_SECONDS)
            while len(self.terminals) > MAX_TERMINALS:
                del self.terminals[next(iter(self.terminals))]

    def _expire(self):
        now = self.clock()
        self.terminals = {k:v for k,v in self.terminals.items() if v[1] > now}
        if self.session and now >= self.session.deadline:
            self._remember_terminal("expired")
            self.interrupted = self.interrupted or bool(self.batch or self.receiving)
            self.session = None
            self.shopping = None
            self.shopping_receipts.clear()
            self.allow_upload = False
            self.batch = None
            self.connected = False
            self.log.info('Sesión móvil caducada; recibidos pendientes: %d', len(self.pending))
        if self.batch and not self.receiving and now - self.batch_last >= BATCH_IDLE_SECONDS:
            self.batch = None
            self.interrupted = True
            self.log.info('Lote móvil interrumpido; archivos válidos conservados')

    def ensure(self, allow_upload=True):
        with self.lock:
            self._expire()
            if self.closed:
                raise TransferError('Servicio cerrado.', 410)
            if self.session is None:
                self.session = Session(secrets.token_urlsafe(32), self.clock() + SESSION_SECONDS)
                self.connected = False
                self.log.info('Nueva sesión móvil (15 minutos)')
            if allow_upload:
                self.allow_upload = True
            return self.session

    def authorize(self, token):
        with self.lock:
            self._expire()
            if self.closed or not self.session or not hmac.compare_digest(self.session.token, token):
                raise TransferError('Sesión inválida o caducada. Escanea un QR nuevo.', 410)

    def connect(self, token):
        with self.lock:
            self.authorize(token)
            self.connected = True

    def status(self):
        with self.lock:
            self._expire()
            return dict(remaining=max(0, int(self.session.deadline - self.clock() + .999)) if self.session else 0,
                        connected=self.connected, receiving=self.receiving, batch=bool(self.batch),
                        active=self.session is not None, processing=bool(self.leased or self.pc_busy),
                        count=len(self.pending), interrupted=self.interrupted,
                        shopping_available=self.shopping is not None, shopping_receipts=len(self.shopping_receipts),
                        can_review=bool(self.pending) and not (self.batch or self.receiving or self.leased or self.pc_busy))

    def public_status(self, token):
        """Only a valid bearer or a bounded terminal receipt can inspect its own state."""
        with self.lock:
            self._expire()
            if self.session and hmac.compare_digest(self.session.token, token):
                st = self.status()
                return dict(state='active', remaining=st['remaining'], processing=st['processing'],
                            can_send=self.allow_upload and not (self.batch or self.receiving or self.pending or self.leased or self.pc_busy),
                            upload_allowed=self.allow_upload,
                            shopping=(dict(list_id=self.shopping[0]['list_id'], start_date=self.shopping[0]['start_date'],
                                           end_date=self.shopping[0]['end_date'], count=len(self.shopping[0]['items']),
                                           app_url=self.shopping[2]) if self.shopping else None))
            record = self.terminals.get(hashlib.sha256(token.encode()).digest())
            if record:
                return dict(state=record[0], remaining=0, processing=False, can_send=False)
            raise TransferError('Sesión no disponible. Escanea un QR nuevo.', 410)

    def prepare_shopping(self, payload, app_url):
        from .shopping_export import validate_export, validate_app_url, _json
        raw = _json(validate_export(payload))
        url = validate_app_url(app_url)
        with self.lock:
            self.ensure(allow_upload=False)
            # Snapshot, not a mutable reference to the UI or database.
            if self.shopping is None or self.shopping[0]['list_id'] != payload['list_id']:
                self.shopping_receipts.clear()
            self.shopping = (json.loads(raw), raw, url)
            return self.session

    def shopping_download(self, token, list_id):
        with self.lock:
            self.authorize(token)
            if not self.shopping or self.shopping[0]['list_id'] != list_id:
                raise TransferError('Lista no autorizada o sustituida.', 404)
            self.connected = True
            from .shopping_export import filename
            return self.shopping[1], filename(self.shopping[0])

    def shopping_received(self, token, list_id, receipt):
        with self.lock:
            self.shopping_download(token, list_id)
            if not re.fullmatch(r'[a-zA-Z0-9_-]{16,80}', receipt):
                raise TransferError('Confirmación no válida.')
            if len(self.shopping_receipts) < 100:
                self.shopping_receipts.add(receipt)
            return len(self.shopping_receipts)

    def begin(self, token, count, total):
        with self.lock:
            self.authorize(token)
            if not self.allow_upload:
                raise TransferError('La carga de recetas no está autorizada en esta sesión.', 403)
            if self.batch or self.receiving or self.pending or self.leased or self.pc_busy:
                raise TransferError('El PC está recibiendo o revisando otro lote. Inténtalo después.', 409)
            if not 1 <= count <= MAX_FILES or count + len(self.pending) > MAX_FILES:
                raise TransferError('Máximo 40 archivos pendientes por operación.')
            if not 1 <= total <= MAX_TOTAL or total + sum(s for _, s in self.pending) > MAX_TOTAL:
                raise TransferError('Máximo 100 MB pendientes por operación.', 413)
            self.batch = secrets.token_urlsafe(16)
            self.batch_last = self.clock()
            self.attempts = 0
            self.batch_count = count
            self.batch_bytes = total
            self.interrupted = False
            self.connected = True
            return self.batch

    def _check_batch(self, token, batch):
        self.authorize(token)
        if not self.batch or not re.fullmatch(r"[A-Za-z0-9_-]{22}", batch) or not hmac.compare_digest(self.batch, batch):
            raise TransferError('Lote finalizado o interrumpido. Selecciona de nuevo los archivos pendientes.', 409)

    def finish(self, token, batch):
        with self.lock:
            self._check_batch(token, batch)
            if self.receiving:
                raise TransferError('Transferencia en curso.', 409)
            self.interrupted = self.interrupted or self.attempts != self.batch_count or len(self.pending) != self.batch_count
            self.batch = None
            self.log.info('Lote móvil terminado; %d archivos pendientes de revisión', len(self.pending))
            return len(self.pending)

    def receive(self, token, batch, name, size, reader):
        with self.lock:
            self._check_batch(token, batch)
            if self.receiving:
                raise TransferError('Ya se está recibiendo un archivo.', 409)
            if self.attempts >= self.batch_count or self.attempts >= MAX_FILES:
                raise TransferError('Límite de archivos alcanzado.')
            self.attempts += 1
            self.batch_last = self.clock()
            if not 0 < size <= MAX_FILE:
                raise TransferError('Archivo vacío o superior a 25 MB.', 413)
            if size > self.batch_bytes or size + sum(s for _, s in self.pending) > MAX_TOTAL:
                raise TransferError('Límite total de 100 MB alcanzado.', 413)
            self.batch_bytes -= size
            filename = safe_filename(name)
            if self.temp is None:
                self.temp = tempfile.TemporaryDirectory(prefix='hc_mobile_')
            directory = Path(tempfile.mkdtemp(prefix='file_', dir=self.temp.name))
            path = directory / filename
            self.receiving = True
        retained = False
        try:
            deadline = time.monotonic() + 120
            remaining = size
            with path.open('xb') as f:
                while remaining:
                    with self.lock:
                        self._check_batch(token, batch)
                    if time.monotonic() >= deadline:
                        raise TransferError('Tiempo de transferencia agotado.', 408)
                    chunk = reader(min(65536, remaining))
                    if not chunk or len(chunk) > remaining:
                        raise TransferError('Transferencia incompleta.', 400)
                    f.write(chunk)
                    remaining -= len(chunk)
            validate_file(path)
            with self.lock:
                self._check_batch(token, batch)
                self.pending.append((path, size))
                retained = True
                self.log.info('Archivo móvil recibido: %s (%d bytes)', path.suffix, size)
            return path
        except (OSError, TimeoutError) as exc:
            raise TransferError('Transferencia interrumpida.', 400) from exc
        finally:
            with self.lock:
                try:
                    if not retained:
                        shutil.rmtree(directory)
                finally:
                    self.receiving = False
                    self.batch_last = self.clock()

    def pause_for_pc(self):
        # PDFium must not parse simultaneously in the HTTP and extraction workers.
        with self.lock:
            self._expire()
            if self.batch or self.receiving or self.pending or self.leased or self.pc_busy:
                return False
            self.pc_busy = True
            return True

    def resume_pc(self):
        with self.lock:
            self.pc_busy = False

    def take(self):
        with self.lock:
            if not self.status()['can_review']:
                return ()
            self.leased, self.pending = self.pending, []
            return tuple(p for p, _ in self.leased)

    def release(self):
        with self.lock:
            for path, _ in self.leased:
                shutil.rmtree(path.parent)
            self.leased = []

    def cancel(self):
        """End permissions immediately, preserving completed pending and leased files."""
        with self.lock:
            self._expire()
            self._remember_terminal('closed')
            self.interrupted = self.interrupted or bool(self.batch or self.receiving)
            self.session = self.batch = None
            self.shopping = None
            self.shopping_receipts.clear()
            self.allow_upload = False
            self.connected = False
            self.log.info('Sesión móvil finalizada explícitamente')

    def close(self):
        # Called after HTTP workers have stopped and the modal import has returned.
        with self.lock:
            self.closed = True
            self.cancel()
            self.release()
            for path, _ in self.pending:
                shutil.rmtree(path.parent)
            self.pending = []
            self.terminals.clear()
            if self.temp:
                self.temp.cleanup()
                self.temp = None


def safe_filename(name):
    if not name or len(name) > 240 or any(c in name for c in ('/', '\\', ':')) or any(ord(c) < 32 for c in name):
        raise TransferError('Nombre de archivo no válido.')
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED:
        raise TransferError('Formato no admitido (XLS, DOC y HEIC no compatibles).')
    stem = re.sub(r'[^\w .()-]', '_', Path(name).stem, flags=re.UNICODE).strip(' .')[:100]
    if not stem or stem.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}:
        stem = 'receta_' + stem
    return stem + ext


def validate_file(path):
    try:
        _check(path)
        ext = path.suffix.lower()
        if ext in {'.png','.jpg','.jpeg','.webp'}:
            from PIL import Image
            with Image.open(path) as im:
                if im.format != {'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.webp':'WEBP'}[ext] or im.width * im.height > MAX_PIXELS:
                    raise ValueError('Imagen inválida o demasiado grande')
                im.verify()
        elif ext in {'.xlsx','.docx'}:
            from defusedxml import ElementTree as ET
            with ZipFile(path) as z:
                ET.fromstring(z.read('[Content_Types].xml'))
                ET.fromstring(z.read('xl/workbook.xml' if ext == '.xlsx' else 'word/document.xml'))
        elif ext == '.pdf':
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(path))
            try:
                if not 0 < len(doc) <= MAX_PAGES:
                    raise ValueError('PDF fuera de límites')
            finally:
                doc.close()
        elif ext == '.txt':
            raw = path.read_bytes()
            try:
                text = raw.decode('utf-8-sig')
            except UnicodeDecodeError:
                text = raw.decode('cp1252')
            if not text.strip() or any(ord(c) < 32 and c not in '\n\r\t' for c in text):
                raise ValueError('Texto inválido')
    except Exception as exc:
        raise TransferError('El contenido no corresponde a un archivo compatible o supera sus límites.', 422) from exc


def local_ipv4():
    """Choose a private LAN address; UDP connect only selects a route, sends no data."""
    candidates = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(('192.0.2.1', 9))
            candidates.append(sock.getsockname()[0])
    except OSError:
        pass
    try:
        candidates.extend(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    nets = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))
    for value in candidates:
        if any(ipaddress.ip_address(value) in net for net in nets):
            return value
    raise TransferError('No se encuentra una dirección de red privada. Conecta el PC al mismo Wi-Fi o red privada que el móvil.')


class _Server(ThreadingHTTPServer):
    daemon_threads = False
    block_on_close = True
    def __init__(self, address, manager):
        self.manager = manager
        self.limit = threading.BoundedSemaphore(6)
        self.sockets = set()
        self.sockets_lock = threading.Lock()
        super().__init__(address, _Handler)

    def process_request(self, request, client_address):
        if not self.limit.acquire(blocking=False):
            self.shutdown_request(request)
            return
        request.settimeout(5)
        with self.sockets_lock:
            self.sockets.add(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            with self.sockets_lock:
                self.sockets.discard(request)
            self.limit.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self.sockets_lock:
                self.sockets.discard(request)
            self.limit.release()

    def handle_error(self, request, client_address):
        self.manager.log.warning('Error de conexión móvil (sin datos de sesión)')

    def interrupt_connections(self):
        with self.sockets_lock:
            for sock in self.sockets:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # URLs contain bearer tokens; never log them.

    def _response(self, status, body, content_type='application/json; charset=utf-8', attachment=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        if attachment:
            self.send_header('Content-Disposition', f'attachment; filename="{attachment}"')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(body)

    def _route(self):
        expected = f'{self.server.server_address[0]}:{self.server.server_address[1]}'
        if self.headers.get('Host') != expected:
            raise TransferError('Dirección no válida.', 403)
        url = urlsplit(self.path)
        match = re.fullmatch(r'/s/([A-Za-z0-9_-]{43})(?:/(begin|upload|finish|icon|status|shopping|shopping-received))?/?', url.path)
        if not match:
            raise TransferError('Ruta no disponible.', 404)
        token, op = match.groups()
        return token, op, parse_qs(url.query, max_num_fields=6)

    def _dispatch(self, post):
        try:
            token, op, q = self._route()
            manager = self.server.manager
            if not post and op == 'status':
                self._response(200, manager.public_status(token))
                return
            if not post and op is None:
                from .mobile_web import PAGE, terminal_page
                state = manager.public_status(token)['state']
                if state != 'active':
                    self._response(410, terminal_page(state).encode('utf-8'), 'text/html; charset=utf-8')
                    return
                manager.connect(token)
                self._response(200, PAGE.encode('utf-8'), 'text/html; charset=utf-8')
                return
            # Terminal receipts allow no transfer or resource permissions.
            manager.authorize(token)
            if not post and op == 'shopping':
                raw, filename = manager.shopping_download(token, q.get('id', [''])[0])
                self._response(200, raw, 'application/json; charset=utf-8', attachment=filename)
                return
            if not post and op == 'icon':
                self._response(200, resource_path('assets/AppIcon.png').read_bytes(), 'image/png')
                return
            if not post or self.headers.get('X-HC-Upload') != '1' or self.headers.get('Transfer-Encoding'):
                raise TransferError('Operación no autorizada.', 403)
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + self.headers['Host']:
                raise TransferError('Origen no autorizado.', 403)
            lengths = self.headers.get_all('Content-Length') or []
            if not lengths and op in ('begin', 'finish', 'shopping-received'):
                size = 0
            elif len(lengths) == 1 and lengths[0].isdigit():
                size = int(lengths[0])
            else:
                raise TransferError('Tamaño de transferencia no válido.', 411)
            def arg(name):
                return q[name][0]
            if op == 'shopping-received' and size == 0:
                result = {'received': manager.shopping_received(token, arg('id'), arg('receipt'))}
            elif op == 'begin' and size == 0:
                result = {'batch': manager.begin(token, int(arg('count')), int(arg('total')))}
            elif op == 'upload':
                manager.receive(token, arg('batch'), arg('name'), size, self.rfile.read1)
                result = {'received': True}
            elif op == 'finish' and size == 0:
                result = {'pending': manager.finish(token, arg('batch'))}
            else:
                raise TransferError('Operación no disponible.', 404)
            self._response(200, result)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            return
        except TransferError as exc:
            if exc.status not in (403, 404, 410):
                self.server.manager.log.info('Transferencia móvil rechazada (%d): %s', exc.status, exc)
            try:
                self._response(exc.status, {'error': str(exc)})
            except OSError:
                pass
        except (ValueError, KeyError, IndexError):
            try:
                self._response(400, {'error': 'Solicitud no válida.'})
            except OSError:
                pass
        except Exception:
            self.server.manager.log.warning('Incidencia interna durante transferencia móvil')
            try:
                self._response(500, {'error': 'No se pudo completar la transferencia.'})
            except OSError:
                pass

    def do_GET(self):
        self._dispatch(False)

    def do_POST(self):
        self._dispatch(True)


class MobileTransferService:
    def __init__(self, logger=None, *, clock=time.monotonic, host=None):
        self.manager = SessionManager(logger, clock)
        self.host = host
        self.server = None
        self.thread = None

    def open(self, allow_upload=True):
        if self.server is None:
            host = self.host or local_ipv4()
            self.server = _Server((host, 0), self.manager)
            self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .1}, daemon=True)
            self.thread.start()
            self.manager.log.info('Servidor móvil privado iniciado en %s:%d', *self.server.server_address)
        session = self.manager.ensure(allow_upload=allow_upload)
        host, port = self.server.server_address
        return f'http://{host}:{port}/s/{session.token}/'

    def open_shopping(self, payload, app_url):
        self.open(allow_upload=False)
        # prepare may legitimately replace a token that expired during preparation.
        session = self.manager.prepare_shopping(payload, app_url)
        host, port = self.server.server_address
        return f'http://{host}:{port}/s/{session.token}/'

    def close(self):
        if self.server is not None:
            self.manager.cancel()  # invalidates any running transfer before socket shutdown
            self.server.shutdown()
            self.server.interrupt_connections()
            self.server.server_close()
            self.thread.join()
            self.server = self.thread = None
        self.manager.close()


def qr_png(url):
    from io import BytesIO
    import qrcode
    from qrcode.image.pil import PilImage
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    out = BytesIO()
    qr.make_image(image_factory=PilImage, fill_color='black', back_color='white').save(out, format='PNG')
    return out.getvalue()
