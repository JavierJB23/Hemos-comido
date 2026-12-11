"""Read-only snapshot of the existing shopping result; no calculations or SQLite writes."""
from __future__ import annotations

from datetime import datetime, timezone, date
import hashlib
import json
from urllib.parse import urlsplit
from .shopping_models import RequirementKind
from .shopping_service import display_quantity
from .config import data_dir

MAX_LIST_BYTES = 2 * 1024 * 1024
MAX_ITEMS = 2000


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _id(value):
    return hashlib.sha256(_json(value)).hexdigest()


def export_list(plan, shopping_list, *, period_type=None, end_date=None, created_at=None, recipe_keys=None):
    """Use exactly the rows rendered by Windows, including its existing display units."""
    period_type = period_type or getattr(plan, "period_type", "weekly")
    end = end_date or max((slot.slot_date for slot in plan.slots), default=plan.start_date)
    plan_id = _id([period_type, plan.start_date.isoformat(), end.isoformat(), str(plan.generation_seed),
                   sorted((s.slot_date.isoformat(), s.meal_type.value, recipe_keys[s.recipe_id] if recipe_keys is not None else s.recipe_id) for s in plan.slots)])
    items = []
    for item in shopping_list.items:
        quantity, unit, detail = None, None, None
        if item.kind == RequirementKind.QUANTIFIED and item.quantity is not None:
            quantity, unit = display_quantity(item.quantity, item.unit, item.approximate)
            quantity = quantity.replace(',', '.')
        elif item.kind == RequirementKind.UNQUANTIFIED and item.raw_texts:
            detail = item.raw_texts[0]
        items.append(dict(item_id=_id(item.key), name=item.display_name, quantity=quantity, unit=unit, detail=detail))
    content = dict(schema_version=1, plan_id=plan_id, period_type=period_type,
                   start_date=plan.start_date.isoformat(), end_date=end.isoformat(), items=items)
    payload = dict(content, list_id=_id(content), created_at=(created_at or datetime.now(timezone.utc)).isoformat())
    validate_export(payload)
    return payload


def validate_export(payload):
    import re
    if not isinstance(payload, dict) or set(payload) != {'schema_version','list_id','plan_id','period_type','start_date','end_date','created_at','items'} or type(payload.get('schema_version')) is not int or payload['schema_version'] != 1:
        raise ValueError('Formato de lista incompatible.')
    for field in ('list_id', 'plan_id'):
        if not isinstance(payload.get(field), str) or not re.fullmatch('[a-f0-9]{64}', payload[field]):
            raise ValueError('Identificador de lista no válido.')
    if payload.get('period_type') not in ('weekly', 'biweekly', 'monthly'):
        raise ValueError('Periodo no válido.')
    start, end = (date.fromisoformat(payload[field]) for field in ('start_date', 'end_date'))
    if end < start or (end-start).days > 366:
        raise ValueError('Intervalo no válido.')
    if not isinstance(payload.get('created_at'), str) or datetime.fromisoformat(payload['created_at']).tzinfo is None:
        raise ValueError('Fecha de creación no válida.')
    items = payload.get('items')
    if not isinstance(items, list) or len(items) > MAX_ITEMS:
        raise ValueError('Demasiados productos.')
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {'item_id','name','quantity','unit','detail'}:
            raise ValueError('Producto no válido.')
        key = item['item_id']
        if not isinstance(key, str) or not re.fullmatch('[a-f0-9]{64}', key) or key in seen:
            raise ValueError('Producto duplicado o no válido.')
        seen.add(key)
        if not isinstance(item['name'], str) or not item['name'].strip() or len(item['name']) > 500:
            raise ValueError('Nombre de producto no válido.')
        for field in ('unit', 'detail'):
            value = item[field]
            if value is not None and (not isinstance(value, str) or len(value) > (100 if field == 'unit' else 2000)):
                raise ValueError('Dato de producto no válido.')
        value = item['quantity']
        if value is not None and (not isinstance(value, str) or not re.fullmatch(r'\d{1,40}(?:\.\d{1,40})?', value)):
            raise ValueError('Cantidad no válida.')
    content = {k: payload[k] for k in ('schema_version','plan_id','period_type','start_date','end_date','items')}
    if payload['list_id'] != _id(content):
        raise ValueError('Identificador de contenido no válido.')
    if len(_json(payload)) > MAX_LIST_BYTES:
        raise ValueError('Lista demasiado grande.')
    return payload


class ShoppingListExportService:
    def __init__(self, shopping_service):
        self.shopping_service = shopping_service

    def build(self):
        return export_list(*self.shopping_service.build_active_shopping_list())


def filename(payload):
    return f"HEMOS_COMPRADO_{payload['start_date']}_{payload['end_date']}.json"


def validate_app_url(value):
    """Only a static HTTPS landing page; no credentials, token, query or fragment."""
    value = value.strip()
    if len(value) > 500 or any(ord(c) < 33 or ord(c) > 126 for c in value) or '\\' in value:
        raise ValueError('Introduce la dirección HTTPS de la aplicación móvil.')
    u = urlsplit(value)
    if u.scheme != 'https' or not u.hostname or u.username is not None or u.password is not None or u.query or u.fragment or u.port not in (None, 443):
        raise ValueError('Introduce una dirección HTTPS sin claves ni parámetros.')
    return value[:-len('index.html')] if value.endswith('/index.html') else value.rstrip('/') + '/'


def load_app_url():
    try:
        return validate_app_url((data_dir() / 'shopping_mobile_url.txt').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ''


def save_app_url(value):
    url = validate_app_url(value)
    path = data_dir() / 'shopping_mobile_url.txt'
    tmp = path.with_suffix('.tmp')
    tmp.write_text(url, encoding='utf-8')
    tmp.replace(path)
    return url
