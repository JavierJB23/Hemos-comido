"""HCQ2 optical transport; HCQ1 retained only for regression compatibility. No network or database access."""
import base64
import gzip
import hashlib
from .shopping_export import validate_export, _json

CHUNK = 720
MAX_PARTS = 256
PREFIX = 'HCQ1'


def encode_frames(payload):
    raw = _json(validate_export(payload))
    packed = gzip.compress(raw, compresslevel=9, mtime=0)
    encoded = base64.urlsafe_b64encode(packed).decode('ascii').rstrip('=')
    parts = [encoded[i:i+CHUNK] for i in range(0, len(encoded), CHUNK)]
    if len(parts) > MAX_PARTS:
        raise ValueError('La lista es demasiado grande para enviarla por QR.')
    digest = hashlib.sha256(packed).hexdigest()
    return [f'{PREFIX}:{digest}:{i+1}:{len(parts)}:{part}' for i, part in enumerate(parts)]


def qr_matrix(frame):
    import qrcode
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4, box_size=1)
    qr.add_data(frame, optimize=0)
    qr.make(fit=True)
    return qr.get_matrix()

# HCQ2: one optical code. The key is the preimage of the existing item_id;
# reconstructing it on the phone preserves the exact v1 payload and list_id.
class SingleQRCapacityError(ValueError):
    """The complete list cannot be represented in a single supported QR."""


MAX_SINGLE_CHARS = 3391  # QR version 40, alphanumeric mode, error correction M
BASE45 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"


def _base45(data):
    parts = []
    for i in range(0, len(data), 2):
        if i + 1 < len(data):
            n = data[i] * 256 + data[i+1]
            parts.append(BASE45[n % 45] + BASE45[(n // 45) % 45] + BASE45[n // 2025])
        else:
            n = data[i]
            parts.append(BASE45[n % 45] + BASE45[n // 45])
    return "".join(parts)


def encode_single(payload, item_keys):
    p = validate_export(payload)
    keys = tuple(item_keys)
    if len(keys) != len(p['items']):
        raise ValueError('No se pudo identificar cada producto de la lista.')
    from .shopping_export import _id
    rows = []
    for key, item in zip(keys, p['items']):
        if not isinstance(key, str) or _id(key) != item['item_id']:
            raise ValueError('No se pudo identificar cada producto de la lista.')
        rows.append([key, item['name'], item['quantity'], item['unit'], item['detail']])
    raw = _json([p['plan_id'], p['period_type'], p['start_date'], p['end_date'], p['created_at'], rows])
    if len(raw) > 2 * 1024 * 1024:
        raise SingleQRCapacityError('Esta lista es demasiado grande para enviarla mediante un único QR.')
    packed = gzip.compress(raw, compresslevel=9, mtime=0)
    frame = 'HCQ2:' + _base45(hashlib.sha256(packed).digest() + packed)
    if len(frame) > MAX_SINGLE_CHARS:
        raise SingleQRCapacityError('Esta lista es demasiado grande para enviarla mediante un único QR.')
    return frame
