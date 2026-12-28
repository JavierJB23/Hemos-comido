"""Local-first peer synchronization. No SQLite files travel over the network.

The functional schema is v10; revision body format remains v1. Optional metadata is installed only on activation.
Each device retains its integer primary keys and immutable logical revisions.
A revision is a delta from its first parent; two-parent merges are deterministic.
"""
from __future__ import annotations

from contextlib import contextmanager, closing
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import logging
import math
from pathlib import Path
import sqlite3
import uuid
import zlib

from .recipe_notes import safe_html
from .planning_models import period_days
from .models import eligible, overlaps
from .unicode_names import decorative_key

PROTOCOL = 1
MAX_HISTORY = 20000
MAX_BYTES = 32 * 1024 * 1024
ROOT = '0' * 64
EMPTY = {'recipes': {}, 'plan': None}
RECIPE_FIELDS = ('meal_type','name','name_key','kcal','fingerprint','created_at','updated_at')
ING_FIELDS = ('position','raw_text','name','quantity_value','unit_raw','unit_normalized','parse_status')
NOTE_FIELDS = ('content','content_format','updated_at')
PLAN_FIELDS = ('start_date','generation_seed','created_at','period_type')
STOCK_FIELDS = ('entry_kind','available_quantity','boolean_have','unit')
MEALS = ('COMIDA','CENA','DULCES','COMIDA Y CENA')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def valid_uuid(value):
    return isinstance(value, str) and len(value) == 32 and all(x in '0123456789abcdef' for x in value)


def valid_hash(value):
    return isinstance(value, str) and len(value) == 64 and all(x in '0123456789abcdef' for x in value)


def require(condition, message='Datos de sincronización no válidos'):
    if not condition:
        raise ValueError(message)


def text(value, limit=20000, optional=False):
    require((optional and value is None) or (isinstance(value, str) and len(value) <= limit))


def quantity(value, optional=True):
    if optional and value is None:
        return
    text(value, 100)
    try:
        d = Decimal(value)
        require(d.is_finite() and d >= 0 and d.adjusted() < 60)
    except (InvalidOperation, TypeError):
        raise ValueError('Cantidad no válida') from None


def fields(obj, names):
    require(isinstance(obj, dict) and set(obj) == set(names))


def validate_state(state):
    fields(state, ('recipes','plan','freezer') if 'freezer' in state else ('recipes','plan'))
    recipes = state['recipes']
    require(isinstance(recipes, dict) and len(recipes) <= 10000)
    names = set(); export_ids=set(); decorated={}
    for gid, recipe in recipes.items():
        require(valid_uuid(gid)); fields(recipe, ('core','ingredients','note','export_id'))
        eid=recipe['export_id']; require((type(eid) is int and 0<eid<2**63) or eid==gid,'Identidad QR no válida'); require(eid not in export_ids,'Identidad QR duplicada'); export_ids.add(eid)
        r = recipe['core']; fields(r, RECIPE_FIELDS)
        require(r['meal_type'] in MEALS)
        for k in ('name','name_key','fingerprint','created_at','updated_at'):
            text(r[k]); require(bool(r[k]))
        kcal = r['kcal']; require(kcal is None or (type(kcal) in (float,int) and math.isfinite(kcal) and kcal >= 0))
        name = (r['meal_type'], r['name_key']); require(name not in names, 'Dos recetas tienen el mismo nombre y categoría'); names.add(name)
        dk=decorative_key(r['name_key'])
        for prior in decorated.get(dk,[]):
            if 'COMIDA Y CENA' in (prior,r['meal_type']) and overlaps(prior,r['meal_type']):
                raise ValueError('Dos recetas compartidas o compatibles tienen un nombre similar')
        decorated.setdefault(dk,[]).append(r['meal_type'])
        ings = recipe['ingredients']; require(isinstance(ings,list) and len(ings) <= 2000)
        positions = set()
        for ing in ings:
            fields(ing,ING_FIELDS)
            pos=ing['position']; require(type(pos) is int and pos >= 0 and pos not in positions); positions.add(pos)
            for k in ('raw_text','name','parse_status'): text(ing[k])
            for k in ('unit_raw','unit_normalized'): text(ing[k],500,True)
            quantity(ing['quantity_value'])
        n=recipe['note']
        if n is not None:
            fields(n,NOTE_FIELDS); text(n['content'],2_000_000); text(n['updated_at'])
            require(n['content_format'] in ('plain','html'))
            if n['content_format']=='html': require(safe_html(n['content'])==n['content'],'Anotación HTML no segura')
    freezer=state.get('freezer',{})
    require(isinstance(freezer,dict) and len(freezer)<=20000)
    for gid,data in freezer.items():
        require(valid_uuid(gid));fields(data,('name','available','commitments','moves'))
        text(data['name']);require(type(data['available']) is int and 0<=data['available']<=2**31-1)
        require(not data['available'] or gid in recipes,'Una receta eliminada conserva raciones congeladas')
        commits=data['commitments'];moves=data['moves']
        require(isinstance(commits,dict) and isinstance(moves,list) and len(moves)<=100000)
        def position(k):
            text(k,40);d,meal=k.split('|');require(date.fromisoformat(d).isoformat()==d and meal in MEALS[:2])
        for k,v in commits.items():
            position(k);fields(v,('count','start','end','at'))
            require(type(v['count']) is int and 1<=v['count']<=10)
            require(date.fromisoformat(v['start'])<=date.fromisoformat(k[:10])<=date.fromisoformat(v['end']))
            text(v['at'],40)
        seen=set();total=0;net={}
        for m in moves:
            fields(m,('id','delta','kind','position','at'));require(valid_uuid(m['id']) and m['id'] not in seen);seen.add(m['id'])
            require(type(m['delta']) is int and 0<abs(m['delta'])<=2**31-1);text(m['at'],40);total+=m['delta']
            if m['kind']=='compromiso':
                position(m['position']);require(abs(m['delta'])<=10);net[m['position']]=net.get(m['position'],0)-m['delta']
            else:require(m['kind']=='ajuste' and m['position'] is None)
        require(total==data['available'] and {k:v for k,v in net.items() if v}=={k:v['count'] for k,v in commits.items()},'Movimientos de congelador incoherentes')
    p=state['plan']
    if p is None: return
    fields(p,('instance','header','slots','stock')); require(valid_uuid(p['instance']))
    h=p['header']; fields(h,PLAN_FIELDS)
    start=date.fromisoformat(h['start_date']); days=period_days(h['period_type'])
    require(type(h['generation_seed']) is int and -(2**63)<=h['generation_seed']<2**63); text(h['created_at'])
    slots=p['slots']; require(isinstance(slots,dict) and set(slots)=={f'{i}:{k}' for i in range(days) for k in MEALS[:2]})
    for key,s in slots.items():
        fields(s,('recipe','locked','date')+tuple(x for x in ('ration_stored','frozen_used','ration_manual') if x in s)); require('ration_stored' not in s or (type(s['ration_stored']) is int and s['ration_stored']==1));require('frozen_used' not in s or (type(s['frozen_used']) is int and 1<=s['frozen_used']<=10 and 'ration_stored' not in s)); require('ration_manual' not in s or (type(s['ration_manual']) is int and s['ration_manual']==1 and 'ration_stored' not in s)); i,k=key.split(':'); require(s['date']==(start+timedelta(days=int(i))).isoformat())
        require(s['recipe'] in recipes and eligible(recipes[s['recipe']]['core']['meal_type'],k),'El plan necesita una receta eliminada o de otra categoría')
        require(type(s['locked']) is int and s['locked'] in (0,1))
        require(s.get('frozen_used',0)==freezer.get(s['recipe'],{}).get('commitments',{}).get(s['date']+'|'+k,{}).get('count',0),'Compromiso y menú no coinciden')
    for i in range(days):
        require(slots[f'{i}:COMIDA']['recipe'] != slots[f'{i}:CENA']['recipe'],'La misma receta aparece dos veces el mismo día')
    stock=p['stock']; require(isinstance(stock,dict) and len(stock)<=20000)
    for key,s in stock.items():
        text(key,2000); fields(s,STOCK_FIELDS); text(s['unit'],500,True)
        require(s['entry_kind'] in ('QUANTIFIED','PANTRY') and type(s['boolean_have']) is int and s['boolean_have'] in (0,1))
        if s['entry_kind']=='QUANTIFIED': quantity(s['available_quantity'],False); require(s['boolean_have']==0)
        else: require(s['available_quantity'] is None and s['unit'] is None)


class SyncConflict(ValueError):
    def __init__(self, conflicts, heads=None, changed=False):
        super().__init__('Hay cambios incompatibles que requieren una decisión.')
        self.conflicts=tuple(conflicts); self.heads=heads; self.changed=changed; self.changes=None


def compatible_stock_keys(state):
    """Use the production requirement builder, not a second shopping engine."""
    from .models import MealType
    from .planning_models import PlanSlot
    from .shopping_models import SourceIngredient, RequirementKind
    from .shopping_service import ShoppingRequirementService
    from .pantry_catalog import PantryCatalog
    p=state['plan']
    if p is None:return {}
    identities={gid:i+1 for i,gid in enumerate(sorted(state['recipes']))}
    data={}
    for gid,r in state['recipes'].items():
        rid=identities[gid];data[rid]=tuple(SourceIngredient(rid,i['name'],i['raw_text'],None if i['quantity_value'] is None else Decimal(i['quantity_value']),i['unit_raw'],i['unit_normalized'],i['parse_status']) for i in r['ingredients'])
    class Ingredients:
        def ingredients_for_recipe_ids(self,ids):return {rid:data[rid] for rid in set(ids)}
    slots=[]
    for k,s in p['slots'].items():
        i,meal=k.split(':');slots.append(PlanSlot(int(i),date.fromisoformat(s['date']),MealType(meal),identities[s['recipe']],state['recipes'][s['recipe']]['core']['name'],bool(s['locked'])))
    return {r.key:(r.kind.value,r.unit or '') for r in ShoppingRequirementService(Ingredients(),PantryCatalog()).build(slots) if r.kind!=RequirementKind.UNQUANTIFIED}


def merge_states(base, local, remote, prefer=None):
    """Merge only independent edits. A preference resolves actual conflicts only.

    Competing replacements of a plan are never spliced. Two independent locks
    or stock entries of the same plan may merge; simultaneous changes of recipes
    in the plan are treated conservatively as a whole-plan conflict.
    """
    require(prefer in (None,'local','remote'))
    conflicts=[]
    def pick(b,l,r,label):
        if l==r: return l
        if l==b: return r
        if r==b: return l
        conflicts.append(label)
        return r if prefer=='remote' else l
    def mapping(b,l,r,label):
        out={}
        for k in sorted(set(b)|set(l)|set(r)):
            v=pick(b.get(k),l.get(k),r.get(k),f'{label}: {k}')
            if v is not None: out[k]=v
        return out
    recs={}
    for gid in sorted(set(base['recipes'])|set(local['recipes'])|set(remote['recipes'])):
        b,l,r=(s['recipes'].get(gid) for s in (base,local,remote))
        label='Receta: '+((l or r or b)['core']['name'])
        if b is not None and l is not None and r is not None:
            # Notes may coexist with a structural edit, but the ingredient block is atomic.
            bcore,lcore,rcore=({k:x[k] for k in ('core','ingredients')} for x in (b,l,r))
            require(b['export_id']==l['export_id']==r['export_id'],'Identidad de receta modificada')
            v=dict(pick(bcore,lcore,rcore,label),note=pick(b['note'],l['note'],r['note'],'Anotaciones: '+label[8:]),export_id=b['export_id'])
        else: v=pick(b,l,r,label)
        if v is not None: recs[gid]=v
    # Distinct globally identified recipes can violate the existing name uniqueness rule.
    groups={}
    for gid,v in recs.items(): groups.setdefault((v['core']['meal_type'],v['core']['name_key']),[]).append(gid)
    for name,gids in groups.items():
        if len(gids)>1:
            conflicts.append('Recetas con el mismo nombre: '+recs[gids[0]]['core']['name'])
            side=remote if prefer=='remote' else local
            keep=[gid for gid in gids if gid in side['recipes'] and (side['recipes'][gid]['core']['meal_type'],side['recipes'][gid]['core']['name_key'])==name]
            # If selection cannot be uniquely determined, do not discard any record.
            if len(keep)!=1: raise SyncConflict(conflicts)
            for gid in gids:
                if gid!=keep[0]: del recs[gid]
    def collisions(recipes):
        groups={}
        for gid,rec in recipes.items():
            groups.setdefault(decorative_key(rec['core']['name_key']),[]).append(gid)
        out=set()
        for gids in groups.values():
            for i,a in enumerate(sorted(gids)):
                for b in sorted(gids)[i+1:]:
                    if overlaps(recipes[a]['core']['meal_type'],recipes[b]['core']['meal_type']):
                        out.add((a,b))
        return out
    for a,b in sorted(collisions(recs)-collisions(base['recipes'])):
        if a not in recs or b not in recs:continue
        conflicts.append('Recetas de nombre similar y categoría compatible: '+recs[a]['core']['name'])
        if prefer is None:raise SyncConflict(conflicts)
        side=remote if prefer=='remote' else local
        keep=[gid for gid in (a,b) if gid in side['recipes']]
        if len(keep)!=1:
            # A category edit can collide with an existing recipe on the other side.
            # Recover the chosen side's versions without silently deleting either.
            if len(keep)==2 and not overlaps(side['recipes'][a]['core']['meal_type'],side['recipes'][b]['core']['meal_type']):
                recs[a]=side['recipes'][a];recs[b]=side['recipes'][b]
            else:raise SyncConflict(conflicts)
        else:
            del recs[b if keep[0]==a else a]
    b,l,r=(s['plan'] for s in (base,local,remote))
    synthesized=False
    if l==r or l==b or r==b:
        plan=pick(b,l,r,'Plan activo')
    elif b and l and r and b['instance']==l['instance']==r['instance']:
        def assignments(p): return {k:v['recipe'] for k,v in p['slots'].items()}
        ba,la,ra=map(assignments,(b,l,r))
        if la!=ba and ra!=ba and la!=ra:
            plan=pick(b,l,r,'Dos modificaciones incompatibles del menú; elegir plan completo con bloqueos y existencias')
        else:
            before=len(conflicts)
            h=pick(b['header'],l['header'],r['header'],'Seed o cabecera del plan')
            slots=mapping(b['slots'],l['slots'],r['slots'],'Posición del menú')
            stock=mapping(b['stock'],l['stock'],r['stock'],'Almacenado')
            # If a changed slot conflicts with a lock, choose the complete plan,
            # rather than construct a plan with the wrong seed or stock.
            slot_conflict=any(x.startswith(('Posición del menú','Seed o cabecera')) for x in conflicts[before:])
            plan=(r if prefer=='remote' else l) if slot_conflict else dict(instance=b['instance'],header=h,slots=slots,stock=stock)
            synthesized=not slot_conflict
    else:
        plan=pick(b,l,r,'Dos planes activos diferentes; elegir uno completo con bloqueos y existencias')
    # A deletion/category change concurrent with use in a plan is an explicit
    # conflict, not an automatic resurrection or deletion of the active plan.
    def missing_for(p):
        if p is None:return []
        return [s['recipe'] for k,s in p['slots'].items() if s['recipe'] not in recs or not eligible(recs[s['recipe']]['core']['meal_type'],k.split(':')[1])]
    if missing_for(plan):
        conflicts.append('Una receta eliminada o cambiada de categoría pertenece al menú de la otra versión')
        if prefer is not None:
            side=remote if prefer=='remote' else local;plan=side['plan'];synthesized=False
            for gid in missing_for(plan):recs[gid]=side['recipes'][gid]
    frozen={}
    for gid in sorted(set(base.get('freezer',{}))|set(local.get('freezer',{}))|set(remote.get('freezer',{}))):
        bfree,lf,rf=(state.get('freezer',{}).get(gid) for state in (base,local,remote))
        v=None
        if bfree and lf and rf and lf!=bfree and rf!=bfree and lf!=rf:
            # Merge only independently selected positions with a common move
            # prefix and sufficient combined balance. Manual balance corrections
            # are absolute physical observations, so competing edits conflict.
            bm=bfree['moves'];lm=lf['moves'][len(bm):];rm=rf['moves'][len(bm):]
            lk={m['position'] for m in lm};rk={m['position'] for m in rm}
            balance=lf['available']+rf['available']-bfree['available']
            if lm and rm and lf['moves'][:len(bm)]==bm and rf['moves'][:len(bm)]==bm and all(m['kind']=='compromiso' for m in lm+rm) and not lk&rk and 0<=balance<=2**31-1:
                commits=deepcopy(bfree['commitments'])
                for keys,src in ((lk,lf),(rk,rf)):
                    for k in keys:
                        if k in src['commitments']:commits[k]=src['commitments'][k]
                        else:commits.pop(k,None)
                v=dict(name=bfree['name'],available=balance,commitments=commits,moves=bm+sorted(lm+rm,key=lambda x:x['id']))
        if v is None:v=pick(bfree,lf,rf,'Congelador: '+(lf or rf or bfree)['name'])
        if v is not None:frozen[gid]=v
    # A conflict in plan selection or allocation may invalidate the other side's
    # commitments. Choose the plan and the affected recipe ledgers together;
    # independent freezer records still reconcile normally.
    def coupled_ids():
        gids=set()
        for state in (base,local,remote):
            p=state['plan']
            if p:gids.update(slot['recipe'] for slot in p['slots'].values())
        return {gid for gid in gids if local.get('freezer',{}).get(gid)!=remote.get('freezer',{}).get(gid)}
    def freezer_consistent(p,f):
        if not p:return True
        return all(slot.get('frozen_used',0)==f.get(slot['recipe'],{}).get('commitments',{}).get(slot['date']+'|'+k.split(':')[1],{}).get('count',0) for k,slot in p['slots'].items())
    if not freezer_consistent(plan,frozen) or (coupled_ids() and any(x.startswith(('Plan activo','Dos planes','Dos modificaciones','Posición del menú','Seed o cabecera')) for x in conflicts)):
        conflicts.append('Menú y compromisos del congelador incompatibles; elegir juntos')
        if prefer is not None:
            side=remote if prefer=='remote' else local;plan=side['plan'];synthesized=False
            for gid in coupled_ids():
                v=side.get('freezer',{}).get(gid)
                if v is None:frozen.pop(gid,None)
                else:frozen[gid]=v
            for gid in missing_for(plan):recs[gid]=side['recipes'][gid]
    for gid,data in list(frozen.items()):
        if data['available'] and gid not in recs:
            conflicts.append('Receta eliminada con stock congelado: '+data['name'])
            if prefer is not None:
                side=remote if prefer=='remote' else local
                if gid in side['recipes']:recs[gid]=side['recipes'][gid]
                else:
                    v=side.get('freezer',{}).get(gid)
                    if v is None:frozen.pop(gid,None)
                    else:frozen[gid]=v
    if conflicts and prefer is None: raise SyncConflict(conflicts)
    result=deepcopy(dict(recipes=recs,plan=plan,**({'freezer':frozen} if frozen else {})))
    try:
        validate_state(result)
        if synthesized and plan is not None:
            valid=compatible_stock_keys(result)
            # Existing stale stock in BOTH branches is not a new conflict.
            # Newly incompatible independent stock must not survive invisibly.
            invalid=[k for k,v in plan['stock'].items() if valid.get(k)!=(v['entry_kind'],v['unit'] or '') and (l['stock'].get(k)!=r['stock'].get(k))]
            if invalid:
                conflicts.append('Existencias incompatibles con el menú combinado: '+', '.join(invalid))
                if prefer is None:raise SyncConflict(conflicts)
                result['plan']=deepcopy(r if prefer=='remote' else l);validate_state(result)
    except SyncConflict:raise
    except (ValueError,TypeError,KeyError) as exc:
        raise SyncConflict(conflicts+[str(exc)+'; resolver la receta y el plan antes de sincronizar']) from None
    return result


def make_delta(before, after):
    changes={k:after['recipes'].get(k) for k in sorted(set(before['recipes'])|set(after['recipes'])) if before['recipes'].get(k)!=after['recipes'].get(k)}
    delta={'recipes':changes}
    if before['plan']!=after['plan']: delta['plan']=after['plan']
    if before.get('freezer',{})!=after.get('freezer',{}):delta['freezer']=after.get('freezer',{})
    return delta


def apply_delta(before, delta):
    require(isinstance(delta,dict) and 'recipes' in delta and set(delta)<= {'recipes','plan','freezer'})
    require(isinstance(delta['recipes'],dict))
    out=deepcopy(before)
    for k,v in delta['recipes'].items():
        require(valid_uuid(k))
        if v is None: out['recipes'].pop(k,None)
        else: out['recipes'][k]=deepcopy(v)
    if 'plan' in delta: out['plan']=deepcopy(delta['plan'])
    if 'freezer' in delta:
        if delta['freezer']:out['freezer']=deepcopy(delta['freezer'])
        else:out.pop('freezer',None)
    validate_state(out)
    return out


def utcnow(): return datetime.now(timezone.utc).isoformat()


class SyncStore:
    def __init__(self, path: Path, logger=None):
        self.path=Path(path); self.logger=logger or logging.getLogger(__name__)

    @contextmanager
    def transaction(self, write=True, timeout=5):
        with closing(sqlite3.connect(self.path,timeout=timeout)) as c:
            c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
            c.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            try:
                yield c; c.commit()
            except BaseException:
                c.rollback(); raise

    def enabled(self):
        with self.transaction(False) as c:
            return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hc_sync_meta'").fetchone() is not None

    def backup(self):
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        target=self.path.with_name(self.path.name+'.pre-sync-'+stamp+'.bak')
        with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(target)) as dst: src.backup(dst)
        return target

    def activate(self,preserve_legacy=True):
        if self.enabled():
            with self.transaction(False) as c:require(self._get(c,'protocol')==str(PROTOCOL),'Versión de sincronización incompatible')
            return
        self.backup()
        with self.transaction() as c:
            require(c.execute('SELECT MAX(version) FROM schema_migrations').fetchone()[0]==11,'Esquema incompatible')
            for sql in (
                'CREATE TABLE hc_sync_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)',
                'CREATE TABLE hc_sync_identity(local_id INTEGER PRIMARY KEY,global_id TEXT NOT NULL UNIQUE,export_id TEXT NOT NULL UNIQUE)',
                'CREATE TABLE hc_sync_revisions(id TEXT PRIMARY KEY,body TEXT NOT NULL,state BLOB NOT NULL)',
            ): c.execute(sql)
            self._set(c,'protocol',str(PROTOCOL)); self._set(c,'head',ROOT); self._set(c,'device',uuid.uuid4().hex)
            if preserve_legacy:
                for r in c.execute('SELECT id FROM recipes').fetchall():
                    c.execute('INSERT INTO hc_sync_identity VALUES (?,?,?)',(r[0],uuid.uuid4().hex,json.dumps(r[0])))
            self._capture(c)

    @staticmethod
    def _get(c,k,default=None):
        row=c.execute('SELECT value FROM hc_sync_meta WHERE key=?',(k,)).fetchone(); return row[0] if row else default

    @staticmethod
    def _set(c,k,v):
        c.execute('INSERT INTO hc_sync_meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(k,v))

    def device(self):
        with self.transaction(False) as c: return self._get(c,'device')

    def peer(self):
        with self.transaction(False) as c: return self._get(c,'peer','')

    def peer_public(self):
        with self.transaction(False) as c: return self._get(c,'peer_public','')

    def authorize_peer(self,peer,public):
        require(valid_uuid(peer) and peer!=self.device() and valid_hash(public),'Dispositivo no válido')
        with self.transaction() as c:
            old=self._get(c,'peer',''); pinned=self._get(c,'peer_public','')
            require(not old or (old==peer and pinned==public),'Dispositivo no vinculado')
            if not old:
                self._set(c,'peer',peer);self._set(c,'peer_public',public)

    def forget_peer(self):
        with self.transaction() as c: self._set(c,'peer','');self._set(c,'peer_public','')

    def _snapshot(self,c):
        ids={r['local_id']:r['global_id'] for r in c.execute('SELECT * FROM hc_sync_identity')}
        exports={r['local_id']:json.loads(r['export_id']) for r in c.execute('SELECT * FROM hc_sync_identity')}
        recipes={}
        for r in c.execute('SELECT * FROM recipes ORDER BY id'):
            rid=r['id']
            if rid not in ids:
                ids[rid]=uuid.uuid4().hex; exports[rid]=ids[rid]; c.execute('INSERT INTO hc_sync_identity VALUES (?,?,?)',(rid,ids[rid],json.dumps(exports[rid])))
            core={k:r[k] for k in RECIPE_FIELDS}
            ingredients=[{k:i[k] for k in ING_FIELDS} for i in c.execute('SELECT * FROM recipe_ingredients WHERE recipe_id=? ORDER BY position',(rid,))]
            note=c.execute('SELECT * FROM recipe_notes WHERE recipe_id=?',(rid,)).fetchone()
            recipes[ids[rid]]=dict(core=core,ingredients=ingredients,export_id=exports[rid],note=None if note is None else {k:note[k] for k in NOTE_FIELDS})
        from .freezer import read
        frozen={}
        for rid,data in read(c).items():
            if rid not in ids:
                ids[rid]=uuid.uuid4().hex;exports[rid]=ids[rid]
                c.execute('INSERT INTO hc_sync_identity VALUES (?,?,?)',(rid,ids[rid],json.dumps(exports[rid])))
            frozen[ids[rid]]=data
        p=c.execute('SELECT * FROM active_weekly_plan WHERE id=1').fetchone()
        plan=None
        if p:
            # created_at identifies a physical replacement, not ordering across devices.
            marker=p['created_at']+'|'+p['period_type']+'|'+p['start_date']
            if self._get(c,'plan_marker')!=marker:
                self._set(c,'plan_marker',marker); self._set(c,'plan_instance',uuid.uuid4().hex)
            slots={f"{s['day_index']}:{s['meal_type']}":dict(recipe=ids[s['recipe_id']],locked=s['is_locked'],date=s['slot_date'],**({'ration_stored':1} if s['ration_stored'] else {}),**({'frozen_used':s['frozen_used']} if s['frozen_used'] else {}),**({'ration_manual':1} if s['ration_manual'] else {})) for s in c.execute('SELECT * FROM active_weekly_plan_slots WHERE plan_id=1')}
            stock={}
            for s in c.execute('SELECT * FROM active_plan_pantry WHERE plan_id=1'):
                # Explicit zero and absent stock are functionally identical. This
                # prevents two independent complete-form saves from conflicting.
                if s['entry_kind']=='PANTRY' and not s['boolean_have']: continue
                if s['entry_kind']=='QUANTIFIED' and not Decimal(s['available_quantity'] or '0'): continue
                stock[s['item_key']]={k:s[k] for k in STOCK_FIELDS}
            plan=dict(instance=self._get(c,'plan_instance'),header={k:p[k] for k in PLAN_FIELDS},slots=slots,stock=stock)
        else:
            self._set(c,'plan_marker',''); self._set(c,'plan_instance','')
        state=dict(recipes=recipes,plan=plan,**({'freezer':frozen} if frozen else {})); validate_state(state); return state

    def _state(self,c,head):
        if head==ROOT: return deepcopy(EMPTY)
        row=c.execute('SELECT state FROM hc_sync_revisions WHERE id=?',(head,)).fetchone(); require(row is not None,'Revisión desconocida')
        return json.loads(zlib.decompress(row[0]))

    def _record(self,c,parents,state):
        parents=sorted(set(parents)); before=self._state(c,parents[0]); delta=make_delta(before,state)
        body=dict(version=PROTOCOL,parents=parents,delta=delta); rid=digest(body)
        state_bytes=canonical(state); require(len(state_bytes)<=MAX_BYTES,'Estado demasiado grande para sincronizar')
        require(c.execute('SELECT count(*) FROM hc_sync_revisions').fetchone()[0]<MAX_HISTORY or c.execute('SELECT 1 FROM hc_sync_revisions WHERE id=?',(rid,)).fetchone(),'Historial demasiado grande')
        c.execute('INSERT OR IGNORE INTO hc_sync_revisions VALUES (?,?,?)',(rid,canonical(body).decode(),zlib.compress(state_bytes,3)))
        self._set(c,'head',rid); return rid

    def _capture(self,c):
        head=self._get(c,'head'); state=self._snapshot(c)
        if state!=self._state(c,head): head=self._record(c,[head],state)
        return head,state

    def capture(self):
        with self.transaction() as c: return self._capture(c)[0]

    def manifest(self):
        with self.transaction(False) as c:
            have=[r[0] for r in c.execute('SELECT id FROM hc_sync_revisions ORDER BY rowid')]
            require(len(have)<=MAX_HISTORY,'Historial demasiado grande')
            return have

    def bundle(self,have):
        require(isinstance(have,list) and len(have)<=MAX_HISTORY and all(valid_hash(x) for x in have))
        known=set(have)
        with self.transaction(False) as c:
            head=self._get(c,'head'); result={'head':head,'revisions':[]}
            for r in c.execute('SELECT id,body FROM hc_sync_revisions ORDER BY rowid'):
                if r['id'] not in known: result['revisions'].append(dict(id=r['id'],body=json.loads(r['body'])))
            require(len(result['revisions'])<=MAX_HISTORY and len(canonical(result))<=MAX_BYTES,'Historial demasiado grande')
            return result

    def _ingest(self,c,bundle):
        fields(bundle,('head','revisions')); require(valid_hash(bundle['head']))
        revs=bundle['revisions']; require(isinstance(revs,list) and len(revs)<=MAX_HISTORY and len(canonical(bundle))<=MAX_BYTES)
        for rev in revs:
            fields(rev,('id','body')); rid,body=rev['id'],rev['body']; fields(body,('version','parents','delta'))
            require(type(body['version']) is int and body['version']==PROTOCOL and valid_hash(rid) and rid==digest(body))
            parents=body['parents']; require(isinstance(parents,list) and 1<=len(parents)<=2 and all(valid_hash(x) for x in parents) and parents==sorted(set(parents)) and rid not in parents)
            if c.execute('SELECT 1 FROM hc_sync_revisions WHERE id=?',(rid,)).fetchone(): continue
            for p in parents: self._state(c,p)
            state=apply_delta(self._state(c,parents[0]),body['delta'])
            state_bytes=canonical(state); require(len(state_bytes)<=MAX_BYTES,'Estado demasiado grande para sincronizar')
            c.execute('INSERT INTO hc_sync_revisions VALUES (?,?,?)',(rid,canonical(body).decode(),zlib.compress(state_bytes,3)))
        require(c.execute('SELECT count(*) FROM hc_sync_revisions').fetchone()[0]<=MAX_HISTORY,'Historial demasiado grande')
        self._state(c,bundle['head'])
        return bundle['head']

    def _ancestry(self,c,head):
        seen=set(); queue=[head]
        while queue:
            x=queue.pop()
            if x in seen: continue
            seen.add(x)
            if x!=ROOT:
                row=c.execute('SELECT body FROM hc_sync_revisions WHERE id=?',(x,)).fetchone(); require(row is not None)
                queue.extend(json.loads(row[0])['parents'])
        return seen

    def _merge_base(self,c,la,ra):
        common=la & ra
        # Any parent of a common commit cannot be a maximal common ancestor.
        nonmax=set()
        for x in common-{ROOT}:
            row=c.execute('SELECT body FROM hc_sync_revisions WHERE id=?',(x,)).fetchone()
            nonmax.update(json.loads(row[0])['parents'])
        bases=common-nonmax
        if len(bases)!=1: raise SyncConflict(['Historiales con varias fusiones incompatibles; conservar copias y revisar antes de continuar'])
        return next(iter(bases))

    def stage_exchange(self,bundle):
        """Worker-only receipt: validate and persist history, never apply remote functional data.

        Capture latest local writes and acknowledge only an equal current head.
        An already-known ancestor needs no reconciliation or UI work.
        """
        fields(bundle,('head','revisions'));require(valid_hash(bundle['head']) and isinstance(bundle['revisions'],list))
        with self.transaction() as c:
            local,_=self._capture(c)
            if bundle['head']==local and not bundle['revisions']:
                remote=local
            else:remote=self._ingest(c,bundle)
            confirmed=self._get(c,'confirmed',ROOT)
            if remote==local:
                if confirmed!=local:self._set(c,'confirmed',local)
                return local,local,False
            return local,confirmed,remote not in self._ancestry(c,local)

    def _describe_changes(self,c,before,after):
        old,new=before['recipes'],after['recipes']
        ids={r['global_id']:r['local_id'] for r in c.execute('SELECT * FROM hc_sync_identity')}
        changed={k for k in old.keys()|new.keys() if old.get(k)!=new.get(k)}
        detail={k for k in changed if k not in old or k not in new or any(old[k][f]!=new[k][f] for f in ('core','ingredients'))}
        notes=changed-detail | {k for k in changed if k in old and k in new and old[k]['note']!=new[k]['note']}
        before_plan,after_plan=before['plan'],after['plan']
        used={slot['recipe'] for p in (before_plan,after_plan) if p for slot in p['slots'].values()}
        plan_view=lambda p:None if p is None else (p['header'],p['slots'])
        shop_view=lambda p:None if p is None else (p['header'],{k:{f:v for f,v in slot.items() if f!='locked'} for k,slot in p['slots'].items()},p['stock'])
        return dict(detail_ids={ids[k] for k in detail},note_ids={ids[k] for k in notes},
                    plan=plan_view(before_plan)!=plan_view(after_plan) or bool(detail&used),
                    shopping=shop_view(before_plan)!=shop_view(after_plan) or bool(detail&used),
                    **({"freezer":True} if before.get("freezer",{})!=after.get("freezer",{}) else {}))

    def reconcile(self,bundle,prefer=None,expected_heads=None,*,timeout=5,confirm_equal=False):
        """Capture any latest local committed changes, ingest and atomically apply.
        On a conflict, imported history stays available but functional data is untouched.
        """
        conflict=None; result=None
        with self.transaction(timeout=timeout) as c:
            local,ls=self._capture(c); remote=self._ingest(c,bundle)
            heads=(local,remote)
            if expected_heads is not None and heads!=tuple(expected_heads):
                conflict=SyncConflict(['Los datos cambiaron desde la revisión del conflicto. Volver a sincronizar.'],heads)
            else:
                la=self._ancestry(c,local); ra=self._ancestry(c,remote)
                try:
                    if remote in la: result=dict(head=local,peer_head=remote,changed=False)
                    elif local in ra:
                        rs=self._state(c,remote); self._apply(c,ls,rs); self._set(c,'head',remote); result=dict(head=remote,peer_head=remote,changed=rs!=ls)
                    else:
                        base=self._state(c,self._merge_base(c,la,ra)); rs=self._state(c,remote)
                        merged=merge_states(base,ls,rs,prefer)
                        self._apply(c,ls,merged); head=self._record(c,[local,remote],merged); result=dict(head=head,peer_head=remote,changed=merged!=ls)
                except SyncConflict as exc:
                    partial=False
                    if prefer is None and remote not in la and local not in ra and 'base' in locals() and 'rs' in locals():
                        # Merge independent library changes even while two plans
                        # await a decision, but only if the local plan remains valid.
                        try:
                            library=merge_states(*[dict(recipes=x['recipes'],plan=None) for x in (base,ls,rs)])['recipes']
                            candidate=dict(recipes=library,plan=ls['plan'],**({'freezer':ls['freezer']} if 'freezer' in ls else {}));validate_state(candidate)
                            if candidate!=ls:
                                c.execute('SAVEPOINT hc_sync_partial')
                                try:
                                    self._apply(c,ls,candidate);local=self._record(c,[local],candidate)
                                    c.execute('RELEASE hc_sync_partial');heads=(local,remote);partial=True
                                except BaseException:
                                    c.execute('ROLLBACK TO hc_sync_partial');c.execute('RELEASE hc_sync_partial');raise
                        except (SyncConflict,ValueError,TypeError,KeyError,sqlite3.IntegrityError):
                            pass  # original conflict retained; savepoint protected data
                    conflict=SyncConflict(exc.conflicts,heads,partial)
                    if partial:conflict.changes=self._describe_changes(c,ls,candidate)
                if result is not None and result["changed"]:
                    result["changes"]=self._describe_changes(c,ls,rs if local in ra else merged)
                if confirm_equal and result is not None and result["head"]==result["peer_head"] and self._get(c,"confirmed",ROOT)!=result["head"]:
                    self._set(c,"confirmed",result["head"])
        if conflict: raise conflict
        return result

    def _apply(self,c,before,after):
        validate_state(after)
        if before==after: return
        # A savepoint makes failures safe even if a future caller handles them.
        c.execute('SAVEPOINT hc_sync_apply')
        try:
            self._apply_changes(c,before,after)
            require(not c.execute('PRAGMA foreign_key_check').fetchall(),'Referencias SQLite inválidas')
            require(self._snapshot(c)==after,'No se ha podido reconstruir exactamente el estado recibido')
            c.execute('RELEASE hc_sync_apply')
        except BaseException:
            c.execute('ROLLBACK TO hc_sync_apply'); c.execute('RELEASE hc_sync_apply'); raise

    def _apply_changes(self,c,before,after):
        old,new=before['recipes'],after['recipes']; oldp,newp=before['plan'],after['plan']
        plan_changed=oldp!=newp
        if plan_changed: c.execute('DELETE FROM active_weekly_plan WHERE id=1')
        ids={r['global_id']:r['local_id'] for r in c.execute('SELECT * FROM hc_sync_identity')}
        for gid in sorted(set(old)-set(new)):
            c.execute('DELETE FROM recipes WHERE id=?',(ids[gid],))
        for gid in sorted(new):
            r=new[gid]
            if old.get(gid)==r: continue
            core=r['core']; rid=ids.get(gid)
            if gid in old:
                c.execute('UPDATE recipes SET '+','.join(k+'=?' for k in RECIPE_FIELDS)+' WHERE id=?',tuple(core[k] for k in RECIPE_FIELDS)+(rid,))
                if old[gid]['ingredients']!=r['ingredients']: c.execute('DELETE FROM recipe_ingredients WHERE recipe_id=?',(rid,))
            else:
                if rid is None:
                    rid=c.execute('INSERT INTO recipes('+','.join(RECIPE_FIELDS)+') VALUES ('+','.join('?' for _ in RECIPE_FIELDS)+')',tuple(core[k] for k in RECIPE_FIELDS)).lastrowid
                    ids[gid]=rid; c.execute('INSERT INTO hc_sync_identity VALUES (?,?,?)',(rid,gid,json.dumps(r['export_id'])))
                else:
                    c.execute('INSERT INTO recipes(id,'+','.join(RECIPE_FIELDS)+') VALUES ('+','.join('?' for _ in range(len(RECIPE_FIELDS)+1))+')',(rid,)+tuple(core[k] for k in RECIPE_FIELDS))
            if gid not in old or old[gid]['ingredients']!=r['ingredients']:
                c.executemany('INSERT INTO recipe_ingredients(recipe_id,'+','.join(ING_FIELDS)+') VALUES ('+','.join('?' for _ in range(len(ING_FIELDS)+1))+')',[(rid,)+tuple(i[k] for k in ING_FIELDS) for i in r['ingredients']])
            if gid not in old or old[gid]['note']!=r['note']:
                c.execute('DELETE FROM recipe_notes WHERE recipe_id=?',(rid,))
                if r['note'] is not None: c.execute('INSERT INTO recipe_notes(recipe_id,content,content_format,updated_at) VALUES (?,?,?,?)',(rid,)+tuple(r['note'][k] for k in NOTE_FIELDS))
        if plan_changed and newp:
            h=newp['header']; c.execute('INSERT INTO active_weekly_plan(id,start_date,generation_seed,created_at,updated_at,period_type) VALUES (1,?,?,?,?,?)',(h['start_date'],h['generation_seed'],h['created_at'],utcnow(),h['period_type']))
            self._set(c,'plan_marker',h['created_at']+'|'+h['period_type']+'|'+h['start_date']); self._set(c,'plan_instance',newp['instance'])
            for key,s in newp['slots'].items():
                i,k=key.split(':'); c.execute('INSERT INTO active_weekly_plan_slots(plan_id,day_index,slot_date,meal_type,recipe_id,is_locked,ration_stored,frozen_used,ration_manual) VALUES (1,?,?,?,?,?,?,?,?)',(int(i),s['date'],k,ids[s['recipe']],s['locked'],s.get('ration_stored',0),s.get('frozen_used',0),s.get('ration_manual',0)))
            for key,s in newp['stock'].items():
                c.execute('INSERT INTO active_plan_pantry(plan_id,item_key,entry_kind,available_quantity,boolean_have,unit) VALUES (1,?,?,?,?,?)',(key,)+tuple(s[k] for k in STOCK_FIELDS))
        from .freezer import write
        if before.get('freezer',{})!=after.get('freezer',{}):
            c.execute('DELETE FROM freezer_inventory')
            for gid,data in after.get('freezer',{}).items():
                if gid not in ids:
                    # Historical-only recipe: retain its distinct persistent identity.
                    rid=max(c.execute("SELECT COALESCE(MAX(local_id),0) FROM hc_sync_identity").fetchone()[0],
                            c.execute("SELECT COALESCE(MAX(id),0) FROM recipes").fetchone()[0],
                            (c.execute("SELECT seq FROM sqlite_sequence WHERE name='recipes'").fetchone() or [0])[0])+1
                    ids[gid]=rid;c.execute('INSERT INTO hc_sync_identity VALUES (?,?,?)',(rid,gid,json.dumps(gid)))
                    if c.execute("UPDATE sqlite_sequence SET seq=MAX(seq,?) WHERE name='recipes'",(rid,)).rowcount==0:
                        c.execute("INSERT INTO sqlite_sequence(name,seq) VALUES ('recipes',?)",(rid,))
                write(c,ids[gid],data)
        # The existing service protects recipe category even when the plan itself was unchanged.
        require(not c.execute("SELECT 1 FROM active_weekly_plan_slots s JOIN recipes r ON r.id=s.recipe_id WHERE s.meal_type<>r.meal_type AND r.meal_type<>'COMIDA Y CENA'").fetchone(),'Categoría de receta incompatible con plan')

    def state(self):
        with self.transaction() as c: return self._capture(c)[1]

    def global_recipe_ids(self):
        with self.transaction() as c:
            self._capture(c)
            return {r['local_id']:r['global_id'] for r in c.execute('SELECT * FROM hc_sync_identity')}

    def export_recipe_ids(self):
        with self.transaction() as c:
            ids={r['local_id']:json.loads(r['export_id']) for r in c.execute('SELECT * FROM hc_sync_identity')}
            for row in c.execute('SELECT id FROM recipes').fetchall():
                rid=row[0]
                if rid not in ids:
                    gid=uuid.uuid4().hex;c.execute('INSERT INTO hc_sync_identity VALUES (?,?,?)',(rid,gid,json.dumps(gid)));ids[rid]=gid
            return ids

    def confirmation(self):
        with self.transaction(False) as c: return self._get(c,'confirmed',ROOT)

    def confirm(self,head):
        with self.transaction() as c:
            if self._get(c,'head')==head and self._get(c,'confirmed',ROOT)!=head: self._set(c,'confirmed',head)

    def conflict_states(self,heads):
        with self.transaction(False) as c: return tuple(self._state(c,h) for h in heads)
