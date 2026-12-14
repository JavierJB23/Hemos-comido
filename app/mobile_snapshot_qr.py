"""FIX01 transport only; HC-MOBILE-SNAPSHOT v1 is unchanged."""
import base64
import gzip
import hashlib
import ipaddress
import math
import re
import zlib
from .mobile_snapshot import validate_snapshot, parse_snapshot, MAX_BYTES
from .shopping_export import _json

CHUNK = 900  # base64url chars, QR error correction M
MAX_FRAMES = 256
MAX_ENCODED = CHUNK * MAX_FRAMES
MAX_COMPRESSED = MAX_ENCODED * 3 // 4
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')
FRAME = re.compile(r'HCD1:([rd]):([0-9a-f]{64}):([1-9][0-9]{0,2}):([1-9][0-9]{0,2}):([A-Za-z0-9_-]{1,900})\Z')
NETS = tuple(ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))


def session_code(host, port, token, data, demo=False):
    addr = ipaddress.IPv4Address(host)
    if str(addr) != host or not any(addr in n for n in NETS) or not 1 <= port <= 65535 or not TOKEN.fullmatch(token):
        raise ValueError('Sesión de red privada no válida.')
    return f'HCS1:{"d" if demo else "r"}:{host}:{port}:{token}:{hashlib.sha256(data).hexdigest()}'


def encode_frames(packet, demo=False):
    raw = _json(validate_snapshot(packet))
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    encoded = base64.urlsafe_b64encode(compressed).decode('ascii').rstrip('=')
    total = math.ceil(len(encoded) / CHUNK)
    if total > MAX_FRAMES:
        raise ValueError(f'La copia necesita {total} QR. Máximo: {MAX_FRAMES}. Usa Wi-Fi o GUARDAR ARCHIVO.')
    digest = hashlib.sha256(compressed).hexdigest()
    return [f'HCD1:{"d" if demo else "r"}:{digest}:{i+1}:{total}:{encoded[i*CHUNK:(i+1)*CHUNK]}' for i in range(total)]


class Collector:
    """Reference decoder for interoperability and bounded tests; not used by Qt."""
    def __init__(self):
        self.key = None
        self.parts = {}
    def add(self, frame):
        m = FRAME.fullmatch(frame) if isinstance(frame, str) else None
        if not m: raise ValueError('QR no válido.')
        mode, digest, i, total, part = m.groups(); i, total = int(i), int(total)
        if not 1 <= i <= total <= MAX_FRAMES or (i < total and len(part) != CHUNK): raise ValueError('Fragmento no válido.')
        key = (mode, digest, total)
        if self.key is not None and key != self.key: raise ValueError('Otra transferencia.')
        if i in self.parts and self.parts[i] != part: raise ValueError('Fragmento en conflicto.')
        self.key = key; self.parts[i] = part
        if len(self.parts) != total: return None
        try:
            encoded = ''.join(self.parts[j] for j in range(1,total+1))
            compressed = base64.b64decode(encoded+'='*(-len(encoded)%4), altchars=b'-_', validate=True)
            if len(compressed) > MAX_COMPRESSED or hashlib.sha256(compressed).hexdigest() != digest: raise ValueError('Huella QR incorrecta.')
            obj = zlib.decompressobj(wbits=31)
            raw = obj.decompress(compressed, MAX_BYTES+1)
            if len(raw)>MAX_BYTES or obj.unconsumed_tail or not obj.eof or obj.unused_data: raise ValueError('Compresión no válida.')
            return parse_snapshot(raw)
        except (zlib.error,UnicodeError) as exc:
            raise ValueError('Compresión no válida.') from exc
        finally:
            self.key=None; self.parts.clear()
