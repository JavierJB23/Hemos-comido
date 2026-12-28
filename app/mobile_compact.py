"""HCM1: single static optical consultation package; no recipe details or network.
Only preimages actually obtained from the same capture may replace a hash.
"""
from datetime import timedelta
import base64, gzip, hashlib, json, zlib, re, unicodedata
from .mobile_snapshot import validate_snapshot, validate_rations, validate_rations_used, validate_rations_v4, require, _date, _time, _text, _quantity, _hash, KINDS
from .shopping_export import _json, _id, validate_export
from .shopping_qr import _base45, BASE45, MAX_SINGLE_CHARS, qr_matrix, SingleQRCapacityError
from .planning_models import PERIOD_DAYS

MAX_RAW=2*1024*1024
MODES=('weekly','biweekly','monthly')
KINDS_ORDER=('QUANTIFIED','PANTRY','UNQUANTIFIED')
PREFIX='HCM1:'

def _short_hash(h):
    _hash(h);return base64.urlsafe_b64encode(bytes.fromhex(h)).decode().rstrip('=')

def _long_hash(s):
    require(isinstance(s,str) and re.fullmatch(r'[A-Za-z0-9_-]{43}',s))
    h=base64.b64decode(s+'=',altchars=b'-_',validate=True).hex();require(_short_hash(h)==s);return h

def _int(v,n):
    require(type(v) is int and 0<=v<n);return v

def _idx(v,a):return a[_int(v,len(a))]

def _dict(values):
    a=[]
    for x in values:
        if x not in a:a.append(x)
    return a

def _derived_key(name,kind,dimension):
    # Only use a shorthand when the real captured preimage matches byte-for-byte.
    # Deliberately limited to ASCII output; any ambiguous Unicode falls back to literal.
    key=''.join(c for c in unicodedata.normalize('NFKD',name).lower() if not unicodedata.category(c).startswith('M'))
    if not key.isascii() or any(ord(c)<32 and c not in '\t\r\n\f\v' for c in key):return None
    key=re.sub(r'[ \t\r\n\f\v]+',' ',key).strip(' \t\r\n\f\v')
    if not key:return None
    if kind=='QUANTIFIED':return 'ingredient:'+key+':'+dimension if isinstance(dimension,str) else None
    return ('pantry:' if kind=='PANTRY' else 'raw:')+key


def project(p,preimages=None,demo=False):
    validate_snapshot(p);preimages=preimages or {};plan=p['plan'];mode=plan['period_type'];start=plan['start_date']
    titles_by_id={r['id']:r['name'] for r in p['recipes']}
    slots=sorted(plan['slots'],key=lambda x:(x['date'],0 if x['meal']=='COMIDA' else 1));titles=_dict(titles_by_id[s['recipe_id']] for s in slots)
    stock=p['pantry'];items=p['shopping']['items'];names=_dict(r['name'] for r in stock+items);units=_dict([None]+[r['unit'] for r in stock+items]);dimensions=_dict([None]+[r['dimension'] for r in stock])
    rows=[];byid={}
    for r in stock:
        h=r['id'];key=preimages.get(h)
        if key is not None:require(isinstance(key,str) and _id(key)==h,'Preimagen de producto incorrecta.')
        identity=0 if key is not None and key==_derived_key(r['name'],r['kind'],r['dimension']) else [0,key] if key is not None else [1,_short_hash(h)]
        require(r['group']==_id(['display-name',r['name']]))
        flags=int(r['approximate'])|int(r['stock_approximate'])<<1|int(r['review_required'])<<2
        byid[h]=len(rows);rows.append([identity,names.index(r['name']),KINDS_ORDER.index(r['kind']),r['required'],r['available'],units.index(r['unit']),dimensions.index(r['dimension']),r['have'],flags,0 if r['missing'] is not None and r['missing']==r['required'] else r['missing'],r['detail']])
    purchase=[]
    for i in items:
        idx=byid[i['item_id']];st=stock[idx];mask=16 if p['shopping_presentation']['items'][i['item_id']]['approximate'] else 0;values=[]
        for bit,(v,default) in enumerate([(names.index(i['name']),names.index(st['name'])),(i['quantity'],st['missing']),(units.index(i['unit']),units.index(st['unit'])),(i['detail'],st['detail'])]):
            if v!=default:mask|=1<<bit;values.append(v)
        purchase.append([idx,mask,*values])
    # No recipe IDs, note content, ingredient lists or credentials. Capture time is also list creation time.
    require(p['captured_at']==p['shopping']['created_at'])
    wire=[1,demo,MODES.index(mode),start,_short_hash(plan['plan_id']),p['captured_at'],p['source']['label'],titles,[titles.index(titles_by_id[s['recipe_id']]) for s in slots],names,units,dimensions,rows,purchase]
    if "rations" in plan:
        wire[0]=2; wire.append(plan["rations"])
    elif "rations_used" in plan:
        wire[0]=3;wire.append(plan["rations_used"])
    elif "rations_v4" in plan:
        wire[0]=4;wire.append(plan["rations_v4"])
    result=_expand(wire)
    require(result['pantry']==stock and result['shopping']==p['shopping'] and result['shopping_presentation']==p['shopping_presentation'],'La proyección no coincide con Windows.')
    return wire+[_short_hash(result['snapshot_id'])]

def _expand(w):
    require(isinstance(w,list) and len(w) in (14,15) and type(w[0]) is int and w[0] in (1,2,3,4) and len(w)==(14 if w[0]==1 else 15) and type(w[1]) is bool)
    _,demo,m,start,planid,stamp,label,titles,slots,names,units,dims,rows,buy=w[:14]
    mode=_idx(m,MODES);days=PERIOD_DAYS[mode];d=_date(start);end=(d+timedelta(days=days-1)).isoformat();pid=_long_hash(planid);_time(stamp);require(_text(label,100,nonempty=True))
    for a,limit,maxn,nullable in [(titles,500,60,False),(names,500,6000,False),(units,100,6001,True),(dims,200,4001,True)]:
        require(isinstance(a,list) and len(a)<=maxn and all(_text(v,limit,nullable,not nullable) for v in a) and len(a)==len(set(a)))
    require(isinstance(slots,list) and len(slots)==days*2);require(set(_int(i,len(titles)) for i in slots)==set(range(len(titles))))
    plan=dict(plan_id=pid,period_type=mode,start_date=start,end_date=end,slots=[dict(date=(d+timedelta(days=i//2)).isoformat(),meal=('COMIDA','CENA')[i%2],title=_idx(v,titles)) for i,v in enumerate(slots)])
    if w[0]==2: plan['rations']=validate_rations(w[14],days*2)
    if w[0]==3: plan['rations_used']=validate_rations_used(w[14],days*2)
    if w[0]==4: plan['rations_v4']=validate_rations_v4(w[14],days*2)
    require(isinstance(rows,list) and len(rows)<=4000);pantry=[];seen=set()
    for row in rows:
        require(isinstance(row,list) and len(row)==11);identity,n,k,required,available,u,dim,have,flags,missing,detail=row
        kind=_idx(k,KINDS_ORDER);name=_idx(n,names);unit=_idx(u,units);dimension=_idx(dim,dims);_int(flags,8)
        if type(identity) is int and identity==0:
            key=_derived_key(name,kind,dimension);require(key is not None);h=_id(key)
        else:
            require(isinstance(identity,list) and len(identity)==2);t,v=identity;_int(t,2)
            if t==0:require(_text(v,2000,nonempty=True));h=_id(v)
            else:h=_long_hash(v)
        require(h not in seen);seen.add(h)
        if type(missing) is int and missing==0:require(required is not None);missing=required
        for q in (required,available,missing):_quantity(q)
        require(have is None or type(have) is bool);require(_text(detail,4000,True))
        review=bool(flags&4)
        if kind=='QUANTIFIED':require(required is not None and have is None and (available is not None or review))
        else:require(required is None and available is None and missing is None)
        if review:require(missing is None and available is None)
        pantry.append(dict(id=h,group=_id(['display-name',name]),name=name,kind=kind,required=required,available=available,unit=unit,dimension=dimension,have=have,approximate=bool(flags&1),stock_approximate=bool(flags&2),review_required=review,missing=missing,detail=detail))
    require(isinstance(buy,list) and len(buy)<=2000);items=[];meta={}
    for row in buy:
        require(isinstance(row,list) and 2<=len(row)<=6);i,mask,*values=row;_int(mask,32);require(len(values)==(mask&15).bit_count());st=_idx(i,pantry);h=st['id'];require(h not in meta);meta[h]={'approximate':bool(mask&16)}
        result=[st['name'],st['missing'],st['unit'],st['detail']];cursor=iter(values)
        for bit in range(4):
            if mask&(1<<bit):
                v=next(cursor);result[bit]=_idx(v,names) if bit==0 else _idx(v,units) if bit==2 else v
        name,q,unit,detail=result;items.append(dict(item_id=h,name=name,quantity=q,unit=unit,detail=detail))
    shopping=dict(schema_version=1,plan_id=pid,period_type=mode,start_date=start,end_date=end,items=items);shopping['list_id']=_id(shopping);shopping['created_at']=stamp;validate_export(shopping)
    result=dict(format='HC-MOBILE-CONSULTATION',schema_version=1,demo=demo,source={'label':label},captured_at=stamp,plan=plan,pantry=pantry,shopping=shopping,shopping_presentation={'version':1,'items':meta})
    logical={k:v for k,v in result.items() if k not in ('source','captured_at')};logical['shopping']={k:v for k,v in shopping.items() if k!='created_at'}
    result['snapshot_id']=_id(logical)
    return result

def expand(w):
    require(isinstance(w,list) and len(w) in (15,16))
    result=_expand(w[:-1]);require(_long_hash(w[-1])==result['snapshot_id'],'La proyección no coincide con su identidad.');return result

def pack(w):
    expand(w);raw=_json(w);require(len(raw)<=MAX_RAW,'Copia demasiado grande.');return gzip.compress(raw,compresslevel=9,mtime=0)

def frame_for(packed):return PREFIX+_base45(hashlib.sha256(packed).digest()+packed)

def encode(w):
    frame=frame_for(pack(w))
    if len(frame)>MAX_SINGLE_CHARS:raise SingleQRCapacityError('El menú completo no cabe en un único QR. Conserva los datos; usa recuperación por archivo si lo necesitas.')
    return frame

def decode(frame):
    require(isinstance(frame,str) and frame.startswith(PREFIX) and len(frame)<=MAX_SINGLE_CHARS)
    s=frame[len(PREFIX):];require(len(s)%3!=1);out=bytearray()
    for i in range(0,len(s),3):
        v=s[i:i+3];require(all(c in BASE45 for c in v));n=sum(BASE45.index(c)*45**j for j,c in enumerate(v));require(n<(65536 if len(v)==3 else 256));out.extend(n.to_bytes(2 if len(v)==3 else 1,'big'))
    require(len(out)>32 and hashlib.sha256(out[32:]).digest()==out[:32]);d=zlib.decompressobj(31);raw=d.decompress(out[32:],MAX_RAW+1);require(len(raw)<=MAX_RAW and d.eof and not d.unused_data and not d.unconsumed_tail)
    w=json.loads(raw.decode('utf-8'));require(_json(w)==raw);return expand(w)
