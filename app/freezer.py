"""BLOCK 13: persistent portions and plan commitments.

The available balance excludes commitments, including completed/accounted
periods. All mutation helpers accept the caller's SQLite transaction.
"""
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timezone, date
import json
import uuid
import sqlite3

MAX_BALANCE = 2**31-1

def now():
    return datetime.now(timezone.utc).isoformat()

def key(slot):
    return slot.slot_date.isoformat()+'|'+slot.meal_type.value

def read(conn):
    return {r[0]:json.loads(r[1]) for r in conn.execute('SELECT recipe_id,data FROM freezer_inventory')}

def empty(name):
    return dict(name=name,available=0,commitments={},moves=[])

def write(conn,rid,data):
    if not 0<=data['available']<=MAX_BALANCE:
        raise ValueError('No hay suficientes raciones disponibles o el saldo excede el límite.')
    conn.execute('INSERT INTO freezer_inventory VALUES (?,?) ON CONFLICT(recipe_id) DO UPDATE SET data=excluded.data',
                 (rid,json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':'))))

def movement(data,delta,kind,position=None):
    if delta:
        data['moves'].append(dict(id=uuid.uuid4().hex,delta=delta,kind=kind,position=position,at=now()))

def change_commitment(conn,slot,count,plan):
    rows=read(conn);rid=slot.recipe_id;k=key(slot)
    data=rows.get(rid,empty(slot.recipe_name));old=data['commitments'].get(k)
    prior=old['count'] if old else 0
    if prior==count:return
    data['available']+=prior-count
    if count:
        data['commitments'][k]=dict(count=count,start=plan.start_date.isoformat(),end=plan.end_date.isoformat(),at=now())
    else:data['commitments'].pop(k,None)
    movement(data,prior-count,'compromiso',k)
    write(conn,rid,data)

def active_totals(plan):
    totals=defaultdict(int)
    if plan:
        for s in plan.slots:totals[s.recipe_id]+=s.frozen_used
    return totals

def _fixed(current,draft):
    """Manual choices override persisted commitments; other commitments stay fixed."""
    overrides={key(s):s for s in draft.slots if s.ration_manual} if draft else {}
    return {key(s):overrides.get(key(s),s) for s in current.slots
            if key(s) in overrides or s.ration_manual or s.frozen_used}

def propose(current,balances,draft=None):
    """Pure preview; actual stock plus existing active commitments is the budget."""
    fixed=_fixed(current,draft)
    budget=defaultdict(int,balances)
    for rid,n in active_totals(current).items():budget[rid]+=n
    for s in fixed.values():budget[s.recipe_id]-=s.frozen_used
    if any(n<0 for n in budget.values()):
        raise ValueError('No hay suficientes raciones congeladas para todas las apariciones.')
    result=dict(fixed)
    for s in sorted(current.slots,key=lambda x:(x.slot_date,0 if x.meal_type.value=="COMIDA" else 1)):
        k=key(s)
        if k not in fixed:
            n=min(2,budget[s.recipe_id])
            budget[s.recipe_id]-=n
            result[k]=replace(s,frozen_used=n,ration_stored=s.ration_stored and n==0)
    return replace(current,slots=tuple(result[key(s)] for s in current.slots))

def manual_capacity(current,draft,balances,slot):
    fixed=_fixed(current,draft)
    total=balances.get(slot.recipe_id,0)+active_totals(current)[slot.recipe_id]
    reserved=sum(s.frozen_used for k,s in fixed.items()
                 if s.recipe_id==slot.recipe_id and k!=key(slot))
    return max(0,min(10,total-reserved))

def manual_changes(current,draft):
    return any(b.ration_manual and a!=b for a,b in zip(current.slots,draft.slots))

def validate_draft(current,draft,rows):
    if current.period_key!=draft.period_key or current.generation_seed!=draft.generation_seed:
        raise ValueError('El menú ha cambiado.')
    if len(current.slots)!=len(draft.slots):raise ValueError('Menú incompleto.')
    for a,b in zip(current.slots,draft.slots):
        if replace(a,ration_stored=b.ration_stored,frozen_used=b.frozen_used,ration_manual=b.ration_manual)!=b:
            raise ValueError('El menú ha cambiado.')
        if type(b.ration_manual) is not bool or (b.ration_manual and b.ration_stored) or type(b.frozen_used) is not int or not 0<=b.frozen_used<=10 or (b.ration_stored and (not a.ration_stored or b.frozen_used)):
            raise ValueError('Selección de raciones no válida.')
    for s in current.slots:
        recorded=rows.get(s.recipe_id,{}).get("commitments",{}).get(key(s),{}).get("count",0)
        if recorded!=s.frozen_used:raise ValueError("El compromiso registrado no coincide con el menú.")
    old,new=active_totals(current),active_totals(draft)
    for rid,n in new.items():
        if n>old[rid]+rows.get(rid,{}).get('available',0):
            raise ValueError('No hay suficientes raciones congeladas para todas las apariciones.')

def apply_draft(conn,current,draft):
    validate_draft(current,draft,read(conn))
    # Release first, then consume, so redistributing a shared balance is safe.
    pairs=list(zip(current.slots,draft.slots))
    for a,b in sorted(pairs,key=lambda p:p[1].frozen_used-p[0].frozen_used):
        if a.frozen_used!=b.frozen_used:change_commitment(conn,a,b.frozen_used,current)
        if (a.frozen_used,a.ration_stored,a.ration_manual)!=(b.frozen_used,b.ration_stored,b.ration_manual):
            conn.execute('UPDATE active_weekly_plan_slots SET frozen_used=?,ration_stored=?,ration_manual=? WHERE plan_id=1 AND slot_date=? AND meal_type=?',
                         (b.frozen_used,int(b.ration_stored),int(b.ration_manual),b.slot_date.isoformat(),b.meal_type.value))

def release_replaced(conn,old,plan):
    """Only release active positions inside the new period that were replaced."""
    new={key(s):s for s in plan.slots}
    if old:
        for a in old.slots:
            b=new.get(key(a))
            if b and a.recipe_id!=b.recipe_id and a.frozen_used:
                change_commitment(conn,a,0,old)

def prepare_replacement(conn,old,plan,allow_history=False):
    old_slots={key(s):s for s in old.slots} if old else {}
    rows=read(conn)
    by_position=defaultdict(set)
    for rid,data in rows.items():
        for k in data['commitments']:by_position[k].add(rid)
    out=[]
    for s in plan.slots:
        k=key(s);a=old_slots.get(k)
        historical=by_position[k]-({a.recipe_id} if a else set())
        if historical-{s.recipe_id} and not allow_history:
            raise ValueError('Hay gastos históricos en fechas coincidentes. Confirma su conservación antes de generar el menú.')
        previous=rows.get(s.recipe_id,{}).get('commitments',{}).get(k)
        out.append(replace(s,frozen_used=previous['count'] if previous else 0,
                           ration_stored=bool(a and a.recipe_id==s.recipe_id and a.ration_stored and not previous),
                           ration_manual=bool(a and a.recipe_id==s.recipe_id and a.ration_manual)))
    release_replaced(conn,old,plan)
    return replace(plan,slots=tuple(out))

def historical_overlap(conn,start,end):
    active={(r[0]+'|'+r[1],r[2]) for r in conn.execute('SELECT slot_date,meal_type,recipe_id FROM active_weekly_plan_slots')}
    return any(start.isoformat()<=k[:10]<=end.isoformat() and (k,rid) not in active
               for rid,data in read(conn).items() for k in data['commitments'])

def last_expense(data):
    entries=list(data['commitments'].values())
    if not entries:return None
    latest=max(entries,key=lambda x:(x['at'],x['start'],x['end']))
    return (sum(x['count'] for x in entries if (x['start'],x['end'])==(latest['start'],latest['end'])),
            latest['start'],latest['end'])

class FreezerRepository:
    def __init__(self,path):self.path=path
    def connect(self):
        c=sqlite3.connect(self.path);c.row_factory=sqlite3.Row;c.execute('PRAGMA foreign_keys=ON');return c
    def inventory(self):
        c=self.connect()
        try:
            rows=read(c)
            return [(r["id"],r["name"],rows.get(r["id"],empty(r["name"]))) for r in c.execute("SELECT id,name FROM recipes ORDER BY name COLLATE NOCASE,id")]
        finally:c.close()
    def balances(self):
        c=self.connect()
        try:return {rid:d['available'] for rid,d in read(c).items()}
        finally:c.close()
    def set_balance(self,rid,value,*,expected=None):
        if type(value) is not int or not 0<=value<=MAX_BALANCE:raise ValueError('Introduce un número entero de raciones no negativo.')
        c=self.connect()
        try:
            c.execute('BEGIN IMMEDIATE')
            recipe=c.execute('SELECT name FROM recipes WHERE id=?',(rid,)).fetchone()
            if recipe is None:raise ValueError('La receta ya no existe.')
            data=read(c).get(rid,empty(recipe[0]))
            if expected is not None and data['available']!=expected:raise ValueError('El saldo ha cambiado. Revisa las existencias antes de editar.')
            delta=value-data['available']
            if delta:
                data['available']=value;data['name']=recipe[0];movement(data,delta,'ajuste');write(c,rid,data)
            c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
    def overlaps(self,start,end):
        c=self.connect()
        try:return historical_overlap(c,start,end)
        finally:c.close()
