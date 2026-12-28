"""Read-only committed snapshot for BLOCK 11. Never writes to SQLite."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import logging
import re
import sqlite3
import os
import tempfile
import uuid

from .culinary import CATALOG_VERSION
from .pantry_catalog import PantryCatalog
from .planning_models import PERIOD_DAYS
from .planning_repository import SQLiteActiveWeeklyPlanRepository
from .recipe_notes import safe_html
from .shopping_export import _json, _id, export_list, validate_export
from .shopping_models import PantryEntry, RequirementKind
from .shopping_repository import SQLiteShoppingIngredientRepository
from .shopping_service import ShoppingRequirementService, ShoppingListService, reconcile_stock, display_quantity

FORMAT = 'HC-MOBILE-SNAPSHOT'
VERSION = 1
MAX_BYTES = 10 * 1024 * 1024
HEX = re.compile(r'[a-f0-9]{64}\Z')
QUANTITY = re.compile(r'\d{1,40}(?:\.\d{1,40})?\Z')
KINDS = {k.value for k in RequirementKind}


def require(ok, message='Paquete móvil no válido.'):
    if not ok:
        raise ValueError(message)


def number(value):
    if value is None or value == '':
        return None
    n = Decimal(str(value))
    require(n.is_finite() and n >= 0, 'Cantidad inválida.')
    s = format(n, 'f')
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    s = '0' if n == 0 else s
    require(QUANTITY.fullmatch(s), 'Cantidad fuera de límites.')
    return s


def _text(v, limit, nullable=False, nonempty=False):
    return (nullable and v is None) or (isinstance(v, str) and len(v) <= limit and (not nonempty or bool(v.strip())) and not any(0xD800 <= ord(c) <= 0xDFFF for c in v))


def _fields(v, keys):
    require(isinstance(v, dict) and set(v) == set(keys.split()))


def _quantity(v):
    require(v is None or (isinstance(v, str) and QUANTITY.fullmatch(v)), 'Cantidad no válida.')


def _hash(v):
    require(isinstance(v, str) and HEX.fullmatch(v), 'Identidad no válida.')


def _date(v):
    require(isinstance(v, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', v))
    return date.fromisoformat(v)


def _time(v):
    require(isinstance(v, str) and len(v) <= 40 and datetime.fromisoformat(v).tzinfo is not None, 'Fecha de captura no válida.')


def logical_content(packet):
    # Exclude receiving/capture metadata. The legacy list itself is unchanged.
    data = {k: packet[k] for k in ('format','schema_version','catalog_version','plan','recipes','pantry','shopping','shopping_presentation')}
    data['shopping'] = {k: v for k,v in packet['shopping'].items() if k != 'created_at'}
    return data


def seal(packet):
    p = dict(packet)
    p['snapshot_id'] = _id(logical_content(p))
    p['integrity'] = _id({k:v for k,v in p.items() if k != 'integrity'})
    return p


def validate_rations(mask, count):
    # Fixed-width hex nibbles, bit 0 first; chronological COMIDA then CENA.
    import re
    require(isinstance(mask,str) and len(mask)==(count+3)//4 and re.fullmatch(r'[0-9a-f]+',mask))
    if count%4: require(int(mask[-1],16)<(1<<(count%4)))
    return mask


def encode_rations(slots):
    flags=[s.ration_stored for s in sorted(slots,key=lambda s:(s.slot_date,0 if s.meal_type.value=='COMIDA' else 1))]
    return ''.join(format(sum(int(flag)<<j for j,flag in enumerate(flags[i:i+4])),'x') for i in range(0,len(flags),4))


def validate_rations_used(mask,count):
    require(isinstance(mask,str) and len(mask)==(count+1)//2 and re.fullmatch(r'[0-9a-f]+',mask))
    for ch in mask:
        value=int(ch,16);require((value&3)!=3 and (value>>2)!=3)
    if count%2:require(int(mask[-1],16)<4)
    return mask

def encode_rations_used(slots):
    values=[s.covered_rations for s in sorted(slots,key=lambda s:(s.slot_date,0 if s.meal_type.value=="COMIDA" else 1))]
    return "".join(format(sum(v<<(2*j) for j,v in enumerate(values[i:i+2])),"x") for i in range(0,len(values),2))


def validate_rations_v4(mask,count):
    require(isinstance(mask,str) and len(mask)==count and re.fullmatch(r'[0-9a]+',mask))
    return mask

def encode_rations_v4(slots):
    values=[s.covered_rations for s in sorted(slots,key=lambda s:(s.slot_date,0 if s.meal_type.value=="COMIDA" else 1))]
    return validate_rations_v4("".join(format(v,"x") for v in values),len(values))

def validate_snapshot(p):
    _fields(p, 'format schema_version catalog_version source captured_at plan recipes pantry shopping shopping_presentation snapshot_id integrity')
    require(p['format']==FORMAT and type(p['schema_version']) is int and p['schema_version']==VERSION, 'Versión de datos incompatible.')
    require(type(p['catalog_version']) is int and 1 <= p['catalog_version'] <= 999)
    _fields(p['source'], 'id label'); _hash(p['source']['id']); require(_text(p['source']['label'], 100, nonempty=True))
    _time(p['captured_at']); _hash(p['snapshot_id']); _hash(p['integrity'])
    plan=p['plan']; _fields(plan,'plan_id period_type start_date end_date slots'+(' rations' if 'rations' in plan else ' rations_used' if 'rations_used' in plan else ' rations_v4' if 'rations_v4' in plan else '')); _hash(plan['plan_id'])
    mode=plan['period_type']; require(isinstance(mode,str) and mode in PERIOD_DAYS)
    start,end=_date(plan['start_date']),_date(plan['end_date']); require(end-start==timedelta(days=PERIOD_DAYS[mode]-1))
    recipes=p['recipes']; require(isinstance(recipes, list) and 1<=len(recipes)<=60)
    by_id={}
    for r in recipes:
        _fields(r,'id name category kcal ingredients preparation'); _hash(r['id']); require(r['id'] not in by_id)
        require(_text(r['name'],500,nonempty=True) and r['category'] in ('COMIDA','CENA','COMIDA Y CENA'))
        _quantity(r['kcal']); require(isinstance(r['ingredients'],list) and len(r['ingredients'])<=500)
        for i in r['ingredients']:
            _fields(i,'name quantity unit raw_text parse_status'); require(_text(i['name'],500,nonempty=True)); _quantity(i['quantity'])
            require(_text(i['unit'],100,nullable=True) and _text(i['raw_text'],4000) and _text(i['parse_status'],100))
        n=r['preparation']; _fields(n,'format content'); require(n['format'] in ('plain','html') and _text(n['content'],250000))
        if n['format']=='html': require(safe_html(n['content'])==n['content'], 'Preparación HTML no admitida.')
        by_id[r['id']]=r
    if 'rations' in plan: validate_rations(plan['rations'],2*PERIOD_DAYS[mode])
    if 'rations_used' in plan: validate_rations_used(plan['rations_used'],2*PERIOD_DAYS[mode])
    if 'rations_v4' in plan: validate_rations_v4(plan['rations_v4'],2*PERIOD_DAYS[mode])
    slots=plan['slots']; require(isinstance(slots,list) and len(slots)==2*PERIOD_DAYS[mode]); seen=set(); perday=set(); used=set()
    for s in slots:
        _fields(s,'date meal recipe_id locked'); d=_date(s['date']); require(start<=d<=end and s['meal'] in ('COMIDA','CENA') and type(s['locked']) is bool)
        _hash(s['recipe_id']); r=by_id.get(s['recipe_id']); require(r is not None and r['category'] in (s['meal'],'COMIDA Y CENA'))
        key=(d,s['meal']); day_recipe=(d,s['recipe_id']); require(key not in seen and day_recipe not in perday)
        seen.add(key); perday.add(day_recipe); used.add(s['recipe_id'])
    require(used==set(by_id))
    rows=p['pantry']; require(isinstance(rows,list) and len(rows)<=4000); seen=set()
    for r in rows:
        _fields(r,'id group name kind required available unit dimension have approximate stock_approximate review_required missing detail')
        _hash(r['id']); _hash(r['group']); require(r['id'] not in seen); seen.add(r['id'])
        require(_text(r['name'],500,nonempty=True) and r['kind'] in KINDS and _text(r['unit'],100,nullable=True) and _text(r['dimension'],200,nullable=True))
        for k in ('required','available','missing'): _quantity(r[k])
        for k in ('approximate','stock_approximate','review_required'): require(type(r[k]) is bool)
        require(r['have'] is None or type(r['have']) is bool); require(_text(r['detail'],4000,nullable=True))
        if r['kind']=='QUANTIFIED':
            require(r['required'] is not None and r['have'] is None and (r['available'] is not None or r['review_required']))
        else: require(r['required'] is None and r['available'] is None and r['missing'] is None)
        if r['review_required']: require(r['missing'] is None and r['available'] is None)
    shopping=p['shopping']; validate_export(shopping)
    for k in ('plan_id','period_type','start_date','end_date'): require(shopping[k]==plan[k])
    meta=p['shopping_presentation']; _fields(meta,'version items'); require(type(meta['version']) is int and meta['version']==1 and isinstance(meta['items'],dict))
    require(set(meta['items'])=={i['item_id'] for i in shopping['items']})
    for i in meta['items'].values():
        _fields(i,'approximate'); require(type(i['approximate']) is bool)
    require(p['snapshot_id']==_id(logical_content(p)) and p['integrity']==_id({k:v for k,v in p.items() if k!='integrity'}),'Huella de integridad incorrecta.')
    require(len(_json(p))<=MAX_BYTES,'Paquete demasiado grande.')
    return p


def parse_snapshot(raw):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_BYTES,'Paquete demasiado grande o vacío.')
    def pairs(xs):
        d={}
        for k,v in xs:
            require(k not in d,'Campo duplicado.')
            d[k]=v
        return d
    try:
        p=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_constant=lambda _: require(False))
        require(_json(p)==raw,'Formato de archivo no canónico.')
        return validate_snapshot(p)
    except (TypeError, KeyError, OverflowError, UnicodeError, RecursionError, AttributeError) as exc:
        raise ValueError('Paquete móvil no válido.') from exc


def local_source_id(path):
    # A separate installation identifier, not a path, username or pairing secret.
    file=Path(path).with_name('mobile_snapshot_origin.txt')
    try:
        value=file.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        value=uuid.uuid4().hex
        try:
            with file.open('x',encoding='ascii') as f: f.write(value+'\n')
        except FileExistsError:
            value=file.read_text(encoding='ascii').strip()
    require(re.fullmatch(r'[a-f0-9]{32}',value),'Identidad móvil local inválida.')
    return _id(['hc-mobile-source',value])


class _ReadIngredients:
    def __init__(self, conn): self.conn=conn
    def ingredients_for_recipe_ids(self, ids):
        return SQLiteShoppingIngredientRepository.read_ingredients(self.conn,ids)


def _stock(conn):
    return {r['item_key']:PantryEntry(r['item_key'], RequirementKind(r['entry_kind']),
            None if r['available_quantity'] in (None,'') else Decimal(r['available_quantity']),
            bool(r['boolean_have']), r['unit']) for r in conn.execute('SELECT * FROM active_plan_pantry WHERE plan_id=1')}


def capture(path, *, source_label='Este PC', source_id=None, captured_at=None, logger=None, item_preimages=None):
    """One read transaction; no temporary DB copies or calls that create sync IDs."""
    path=Path(path); logger=logger or logging.getLogger(__name__)
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as conn:
        conn.row_factory=sqlite3.Row; conn.execute('PRAGMA query_only=ON'); conn.execute('BEGIN')
        plan=SQLiteActiveWeeklyPlanRepository(path,logger)._load(conn)
        if plan is None: raise ValueError('No hay PLAN ACTIVO. No se modificarán las copias del móvil.')
        ids=sorted({s.recipe_id for s in plan.slots}); keys={}; global_ids={}
        linked=conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hc_sync_identity'").fetchone()
        if linked:
            for r in conn.execute('SELECT local_id, global_id, export_id FROM hc_sync_identity'):
                keys[r['local_id']]=json.loads(r['export_id']); global_ids[r['local_id']]=_id(['shared-recipe',r['global_id']])
            require(all(r in keys for r in ids),'Identidad compartida pendiente. Espera a la sincronización antes de exportar.')
            device=conn.execute("SELECT value FROM hc_sync_meta WHERE key='device'").fetchone()
            source_id=_id(['hc-mobile-source',device[0]]) if device else source_id
        source_id=source_id or local_source_id(path)
        if not linked:
            global_ids={r:_id(['local-recipe',source_id,r]) for r in ids}
        recipes=[]
        for rid in ids:
            r=conn.execute('SELECT name, meal_type, kcal FROM recipes WHERE id=?',(rid,)).fetchone()
            n=conn.execute('SELECT content,content_format FROM recipe_notes WHERE recipe_id=?',(rid,)).fetchone()
            content=n['content'] if n else ''; fmt=n['content_format'] if n else 'plain'
            if fmt=='html': content=safe_html(content)
            ingredients=[dict(name=i['name'],quantity=number(i['quantity_value']),unit=i['unit_raw'] if i['unit_raw'] is not None else i['unit_normalized'],raw_text=i['raw_text'],parse_status=i['parse_status']) for i in conn.execute('SELECT * FROM recipe_ingredients WHERE recipe_id=? ORDER BY position',(rid,))]
            recipes.append(dict(id=global_ids[rid],name=r['name'],category=r['meal_type'],kcal=number(r['kcal']),ingredients=ingredients,preparation=dict(format=fmt,content=content)))
        requirements=ShoppingRequirementService(_ReadIngredients(conn),PantryCatalog(),logger).build(plan.slots)
        stored=reconcile_stock(requirements,_stock(conn))
        if item_preimages is not None:
            item_preimages.update({_id(r.key):r.key for r in requirements})
        # The existing service refuses an unresolved pantry review. Never invent a purchase.
        shopping=ShoppingListService().build(requirements,stored)
        now=captured_at or datetime.now(timezone.utc)
        legacy=export_list(plan,shopping,recipe_keys=keys if linked else None,created_at=now)
        missing={i.key:i.quantity for i in shopping.items}
        pantry=[]
        for r in requirements:
            e=stored.get(r.key); review=bool(e and e.review_required)
            pantry.append(dict(id=_id(r.key),group=_id(['display-name',r.display_name]),name=r.display_name,kind=r.kind.value,
                required=number(r.required_quantity),available=number(e.available_quantity) if e and not review else None,
                unit=r.unit,dimension=r.dimension,have=bool(e and e.have) if r.kind==RequirementKind.PANTRY and not review else None,
                approximate=r.approximate,stock_approximate=bool(e and e.approximate),review_required=review,
                missing=number(missing.get(r.key,Decimal(0))) if r.kind==RequirementKind.QUANTIFIED and not review else None,
                detail=r.raw_texts[0] if r.kind==RequirementKind.UNQUANTIFIED and r.raw_texts else None))
        p=dict(format=FORMAT,schema_version=VERSION,catalog_version=CATALOG_VERSION,source=dict(id=source_id,label=source_label),captured_at=now.isoformat(),
               plan=dict(plan_id=legacy['plan_id'],period_type=plan.period_type,start_date=plan.start_date.isoformat(),end_date=plan.end_date.isoformat(),rations_v4=encode_rations_v4(plan.slots),slots=[dict(date=s.slot_date.isoformat(),meal=s.meal_type.value,recipe_id=global_ids[s.recipe_id],locked=s.is_locked) for s in plan.slots]),
               recipes=sorted(recipes,key=lambda r:r['id']),pantry=pantry,shopping=legacy,
               shopping_presentation=dict(version=1,items={_id(i.key):dict(approximate=i.approximate) for i in shopping.items}))
    return validate_snapshot(seal(p))


def filename(p):
    return f"HemosComido_{p['plan']['start_date']}_{p['plan']['period_type']}.hcdata.json"


def save_file(path, packet):
    data=_json(validate_snapshot(packet)); dest=Path(path)
    fd,tmp=tempfile.mkstemp(prefix='.hcdata-',dir=dest.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,dest)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
