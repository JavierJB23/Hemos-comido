"""Deterministic offline culinary identity and conversion; no recipe writes."""
from dataclasses import dataclass, replace
from decimal import Decimal as D, InvalidOperation
from functools import lru_cache
import json,re,unicodedata,hashlib
from .resources import resource_path
from .pantry_catalog import accentless_key
CATALOG_VERSION=2
CATALOG_SHA256='ebe95a816d15acb3e7330f19f82510bd9473e49ed638fcc00164078ac306d6ea'

def key(s):
    # Keep meaningful punctuation inside names (e.g. 0%, gluten-free).
    return accentless_key(s or '').strip(' .,:;')

@dataclass(frozen=True)
class UnitSpec:
    dimension:str
    base_unit:str
    factor:D
    normalized_unit:str
    kind:str='exact'

UNITS={}
def units(dim,base,factor,aliases,kind='exact'):
    for a in aliases.split('|'):
        UNITS[key(a)]=UnitSpec(dim,base,D(str(factor)),base,kind)
units('mass','g',1,'g|gr|grs|gramo|gramos')
units('mass','g',1000,'kg|kilo|kilos|kilogramo|kilogramos')
units('mass','g','.001','mg|miligramo|miligramos')
units('mass','g','453.59237','lb|libra|libras')
units('mass','g','28.349523125','oz|onza de masa|onzas de masa')
units('volume','ml',1,'ml|mililitro|mililitros|cc|cm3|cm³')
units('volume','ml',10,'cl|centilitro|centilitros')
units('volume','ml',100,'dl|decilitro|decilitros')
units('volume','ml',1000,'l|litro|litros')
units('count','unidades',1,'unidad|unidades|ud|uds|pieza|piezas')
units('count','unidades',12,'docena|docenas')
units('count','unidades',6,'media docena|medias docenas')
units('volume','ml',15,'cucharada|cucharadas|cucharada sopera|cucharadas soperas|cucharada rasa|cucharadas rasas|cda|cdas|tbsp','conventional')
units('volume','ml',5,'cucharadita|cucharaditas|cucharadita rasa|cucharaditas rasas|cdta|cdtas|cdita|cditas|tsp','conventional')
units('volume','ml',250,'taza|tazas|taza metrica','conventional')
units('volume','ml',240,'cup|cups|taza estadounidense','conventional')
units('volume','ml',200,'vaso|vasos','approximate')
PHYSICAL={'filete':'filetes','lomo':'lomos','rodaja':'rodajas','loncha':'lonchas','rebanada':'rebanadas','porcion':'porciones','diente':'dientes','cabeza':'cabezas','tallo':'tallos','rama':'ramas','ramita':'ramitas','hoja':'hojas','manojo':'manojos','ramillete':'ramilletes','racimo':'racimos','bola':'bolas','lamina':'láminas','nido':'nidos','tira':'tiras','taco':'tacos','dado':'dados','gajo':'gajos','cuña':'cuñas','puñado':'puñados','pizca':'pizcas','pellizco':'pellizcos','chorrito':'chorritos','chorro':'chorros','lata':'latas','bote':'botes','tarro':'tarros','bolsa':'bolsas','bandeja':'bandejas','paquete':'paquetes','sobre':'sobres','brik':'briks','brick':'briks','botella':'botellas','tarrina':'tarrinas','tableta':'tabletas','cucharada colmada':'cucharadas colmadas','onza':'onzas','anilla':'anillas','tentaculo':'tentáculos','chuleta':'chuletas','hamburguesa':'hamburguesas','albondiga':'albóndigas','envase':'envases','cucharadita de cafe':'cucharaditas de café','cucharadita de postre':'cucharaditas de postre','cuchara de postre':'cucharas de postre','cucharadita colmada':'cucharaditas colmadas','punta de cuchillo':'puntas de cuchillo','barra':'barras'}
for singular,plural in PHYSICAL.items():
    units('unit:'+key(plural),plural,1,singular+'|'+plural)
# Distinguish unspecified household coffee/dessert spoons from measuring spoons.
# Preserve old dimension identifiers for nonstandard units, with aliases unified.
def unit_spec(unit):
    k=key(unit)
    return UNITS.get(k,UnitSpec('unit:'+k if k else 'unitless',k,D(1),k))

@lru_cache(maxsize=1)
def catalog():
    return load_catalog(resource_path('assets/culinary_catalog.json'))


def load_catalog(path, *, report=False):
    # Git on Windows can expand LF to CRLF. Only normalize that transport
    # representation; keep the fixed digest and reject all other changes.
    if report:
        print(f'Ruta: {path.resolve()}',flush=True)
        print(f'Versión esperada: {CATALOG_VERSION}',flush=True)
    data=path.read_bytes()
    canonical_data=data.replace(b'\r\n',b'\n')
    normalized_sha=hashlib.sha256(canonical_data).hexdigest()
    if report:
        print(f'Tamaño: {len(data)} bytes',flush=True)
        print(f'SHA-256 original: {hashlib.sha256(data).hexdigest()}',flush=True)
        print(f'SHA-256 normalizado: {normalized_sha}',flush=True)
        print(f'SHA-256 esperado: {CATALOG_SHA256}',flush=True)
    if normalized_sha!=CATALOG_SHA256:raise ValueError('El catálogo culinario no corresponde a esta compilación.')
    obj=json.loads(canonical_data)
    if obj['version']!=CATALOG_VERSION:raise ValueError('Catálogo incompatible')
    index={}; records={}
    for r in obj['ingredients']:
        i=r['id']
        if i in records:raise ValueError('Identidad repetida: '+i)
        records[i]=r
        for a in [r['name'],*r['aliases']]:
            k=key(a)
            if k in index and index[k]!=i:raise ValueError('Alias ambiguo: '+k)
            index[k]=i
        for u,f in r['factors'].items():
            v=D(f['factor'])
            if not v.is_finite() or not 0<v<=10000 or f['target'] not in ('g','ml') or not f['source']:raise ValueError('Factor inválido: '+i)
            base=u.removesuffix(' pequeña').removesuffix(' grande')
            if key(base) not in UNITS or base in ('g','ml') or (base in ('filetes','lonchas','dientes','puñados','cucharadas') and v>({'filetes':600,'lonchas':150,'dientes':30,'puñados':200,'cucharadas':100}[base])):raise ValueError('Unidad o magnitud incoherente: '+i+' '+u)
        if 'density' in r:
            v=D(r['density']['factor'])
            if not v.is_finite() or not 0<v<=3 or not r['density']['source']:raise ValueError('Densidad inválida: '+i)
    for i,r in records.items():
        if 'context_identity' in r:
            dest=records.get(r['context_identity'])
            if not dest or dest is r or 'context_identity' in dest or dest['family']!=r['family']:
                raise ValueError('Contexto incompatible o circular: '+i)
            if key(r.get('implicit_unit','')) not in UNITS:raise ValueError('Medida contextual inválida: '+i)
    if report:
        print(f"Validación correcta | Versión: {obj['version']} | Identidades: {len(records)}",flush=True)
    return records,index

SIZE=re.compile(r'\s+(muy pequen[oa]s?|muy grandes?|pequen[oa]s?|median[oa]s?|normales?|normal|grandes?)$')
@lru_cache(maxsize=8192)
def identity(name):
    records,index=catalog(); k=key(name)
    size=''; r=records.get(index.get(k,''))
    if r is None:
        m=SIZE.search(k)
        if m and k[:m.start()] in index:
            candidate=records[index[k[:m.start()]]]; s=m.group(1)
            size=' pequeña' if s.startswith('pequen') else ' grande' if s.startswith('grande') else '' if s.startswith(('median','normal')) else ' '+s
            # Only collapse sizes that have an explicit factor or standard size.
            if 'unidades'+size in candidate['factors']:
                r=candidate
    if r:return r['id'],r['name'],size,r
    return k,name.strip(),'',{}

def context_identity(name):
    """Resolve product separately from presentation of the measure. No menu-dependent inference."""
    i,display,size,r=identity(name)
    target=r.get('context_identity')
    if target:
        dest=catalog()[0][target]
        return target,dest['name'],size,dest,r.get('implicit_unit','')
    return i,display,size,r,''

@dataclass(frozen=True)
class Measure:
    identity:str
    name:str
    quantity:D|None
    unit:str
    dimension:str
    approximate:bool=False
    detail:str=''
    size:str=''
    source_unit:str=''
    source_quantity:D|None=None
    blocked:bool=False

# Explicit weight only for clear parentheses / each / total. If net only in canned goods,
# retain original measure instead of assuming drained weight.
EXPLICIT=re.compile(r'\(\s*(\d+(?:[.,]\d+)?)\s*(kg|g|gr(?:amos?)?|ml|l|litros?)\s*(escurrid[oa]s?|en total|cada un[oa])?\s*\)\s*$',re.I)
EACH=re.compile(r'\bde\s+(\d+(?:[.,]\d+)?)\s*(kg|g|gr(?:amos?)?|ml|l)\s*(escurrid[oa]s?)?\s*(cada un[oa])?\s*$',re.I)
RANGE=re.compile(r'(?<!\d)(\d+(?:[.,]\d+)?)\s*(?:[-–]|\ba\b|\bo\b|\by\b)\s*(\d+(?:[.,]\d+)?)(?=\s*[a-záéíóú])',re.I)

def _decimal(s):return D(s.replace(',','.'))
def parse_measure(ing):
    n=ing.name; q=ing.quantity; u=ing.unit_raw or ing.unit_normalized or ''; raw=ing.raw_text or ''
    i,display,size,r,implicit=context_identity(n); spec=unit_spec(u); approx=False; detail=''
    if implicit and spec.dimension=='count':
        spec=replace(unit_spec(implicit),factor=spec.factor)
    um=SIZE.search(key(u))
    if um:
        base=unit_spec(key(u)[:um.start()]); sz=um.group(1)
        suffix=' pequeña' if sz.startswith('pequen') else ' grande' if sz.startswith('grande') else '' if sz.startswith(('median','normal')) else ' '+sz
        if base.base_unit+suffix in r.get('factors',{}):spec=base;size=suffix
    # Raw alternatives may be stale after editing; require the explicit primary
    # quantity/unit in raw to agree with the structured value, or a mass alternative
    # already chosen by the import parser. Current structured value has priority.
    m=EXPLICIT.search(raw) or EACH.search(raw)
    if m and q is not None:
        explicit=unit_spec(m.group(2)); x=_decimal(m.group(1)); qualifier=' '.join(z or '' for z in m.groups()[2:])
        prefix=raw[:m.start()]; primary=re.search(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*([^\d:()]+)',prefix.split(':',1)[-1])
        compatible=primary and _decimal(primary.group(1))==q and (key(u) in key(primary.group(2)) or unit_spec(u).dimension=='count' or key(spec.base_unit) in key(primary.group(2)))
        canned=any(w in key(prefix) for w in ('lata','bote','tarro','conserva')) or spec.base_unit in ('latas','botes','tarros')
        if compatible and (not canned or 'escurrid' in qualifier):
            if canned and i in ('atún','atun','atún en conserva','atun en conserva'):
                i,display,size,r=identity('Atún escurrido')
            each=bool('cada' in qualifier or (m.re is EACH and spec.base_unit in ('unidades','latas','botes','tarros','tazas','tarrinas','filetes','lomos','rodajas')))
            if m.re is EXPLICIT or each or 'total' in qualifier:
                return Measure(i,display,x*explicit.factor*(q if each else 1),explicit.base_unit,explicit.dimension,False,raw+' → peso explícito',size)
    if spec.base_unit in ('latas','botes','tarros') and i in ('atún','atun'):
        i,display,size,r=identity('Atún en conserva')
    if q is None or key(u) in ('al gusto','opcional','cantidad necesaria','sin cantidad indicada','c/n','algusto'):
        return Measure(i,display,None,u,'qualitative',False,raw,size)
    if not q.is_finite() or q<0:return Measure(i,display,None,u,'qualitative',False,raw,size)
    if spec.kind!='exact':approx=True
    original=original_amount(raw,q)
    if original:
        _,estimated=culinary_amount(original);approx|=estimated
        if estimated:detail=raw+' → estimación de cantidad'
    if spec.kind!='exact' or spec.factor!=1:detail=f'{raw} → {q*spec.factor} {spec.base_unit} ({spec.kind})'
    # Keep raw unknown measures; known conventional volumes are valid even for unknown solids.
    source_unit='cucharadas' if spec.kind=='conventional' and spec.factor==15 else 'cucharaditas' if spec.kind=='conventional' and spec.factor==5 else ''
    blocked=spec.base_unit in ('latas','botes','tarros') and bool(re.search(r'\b(?:net[oa]s?|brut[oa]s?)\b',key(raw))) and 'escurrid' not in key(raw)
    return Measure(i,display,q*spec.factor,spec.base_unit,spec.dimension,approx,detail,'' if spec.dimension in ('mass','volume') else size,source_unit,q if source_unit else None,blocked)

def convert(m,target):
    """Direct factor, density, then 1:1 ONLY between mass and volume."""
    if m.quantity is None:return None
    if m.unit==target and (not m.size or target in ('g','ml')):
        return replace(m,size='') if target in ('g','ml') else m
    if m.blocked:return None
    r=catalog()[0].get(m.identity,{})
    factors=r.get('factors',{})
    direct=factors.get(m.source_unit) if m.source_unit and m.source_quantity is not None else None
    if direct and target=='g' and direct['target']=='g':
        factor=D(direct['factor']);return Measure(m.identity,m.name,m.source_quantity*factor,'g','mass',True,f'{m.detail or m.name} · {m.source_quantity} {m.source_unit} × {factor} g/{m.source_unit} · {direct["source"]}')
    f=factors.get(m.unit+m.size)
    if f:
        factor=D(f['factor']); dest=f['target']
        intermediate=Measure(m.identity,m.name,m.quantity*factor,dest,'mass' if dest=='g' else 'volume',True,f'{m.detail or str(m.quantity)+" "+m.unit} × {factor} {dest}/{m.unit} · {f["source"]}')
        if dest==target:return intermediate
        if target in ('g','ml'):return convert(intermediate,target)
    inverse=factors.get(target)
    if inverse and inverse['target']==m.unit and not m.size:
        factor=D(inverse['factor']);spec=unit_spec(target)
        return Measure(m.identity,m.name,m.quantity/factor,target,spec.dimension,True,f'{m.detail or str(m.quantity)+" "+m.unit} ÷ {factor} · {inverse["source"]}')
    if (m.unit,target) in (('ml','g'),('g','ml')):
        density=r.get('density')
        factor=D(density['factor']) if density else D(1)
        q=m.quantity*factor if target=='g' else m.quantity/factor
        reason=f'densidad {factor} g/ml · {density["source"]}' if density else 'respaldo universal 1:1 (1 ml ≈ 1 g; aproximación doméstica, no densidad verificada)'
        return Measure(m.identity,m.name,q,target,'mass' if target=='g' else 'volume',True,f'{m.detail or str(m.quantity)+" "+m.unit} · {reason} → {q} {target}')
    return None


def aggregate(measures):
    if not measures:return []
    r=catalog()[0].get(measures[0].identity,{})
    unitset={m.unit for m in measures}
    target='ml' if r.get('preferred_unit')=='ml' else 'g'
    if len(unitset)==1 and not any(m.size for m in measures):
        if unitset.issubset({'puñados','pizcas','chorritos','cucharadas colmadas','cucharaditas colmadas','pellizcos','chorros'}):
            return [convert(m,target) or m for m in measures]
        if unitset!={'ml'} or target=='ml' or not all(m.approximate for m in measures) or not (r.get('density') or any(r.get('factors',{}).get(m.source_unit) for m in measures)):
            return measures
        return [convert(m,'g') or m for m in measures]
    if unitset.intersection(('g','ml'))=={'ml'} and not any(convert(m,'ml') for m in measures if m.unit not in ('g','ml')):
        return measures
    return [convert(m,target) or m for m in measures]


def culinary_amount(text):
    """Return (value, estimated). Only explicit numeric expressions; never infer al gusto."""
    from decimal import localcontext
    v=str(text).strip().lower().replace(',', '.')
    v=re.sub(r'(?<=\d)([¼½¾⅓⅔])',r' \1',v)
    for a,b in {'¼':'1/4','½':'1/2','¾':'3/4','⅓':'1/3','⅔':'2/3'}.items():v=v.replace(a,b)
    words={'un':'1','una':'1','uno':'1','dos':'2','tres':'3','cuatro':'4','cinco':'5','seis':'6','siete':'7','ocho':'8','nueve':'9','diez':'10','medio':'0.5','media':'0.5','un cuarto':'0.25','tres cuartos':'0.75','una y media':'1.5','uno y medio':'1.5','dos y media':'2.5','dos y medio':'2.5'}
    v=words.get(v,v)
    approx=False
    if v.startswith('aproximadamente '):v=v[16:].strip();approx=True
    m=re.fullmatch(r'(?:entre )?(\d+(?:\.\d+)?)\s*(?:[-–]| a | o | y )\s*(\d+(?:\.\d+)?)',v)
    if m:
        a,b=map(D,m.groups())
        if a>b:raise ValueError('Intervalo invertido')
        q=(a+b)/2;approx=True
    elif (m:=re.fullmatch(r'(?:(\d+)\s+)?(\d+)/(\d+)',v)):
        a,b,c=m.groups()
        if not int(c):raise ValueError('Fracción inválida')
        with localcontext() as ctx:
            ctx.prec=40
            q=D(a or 0)+D(b)/D(c); rounded=q.quantize(D('0.000000000001'));approx=q!=rounded;q=rounded
    elif re.fullmatch(r'\d+(?:\.\d+)?',v):q=D(v)
    else:raise ValueError('Introduce una cantidad numérica válida.')
    if not q.is_finite() or not 0<=q<=D('10000000') or q.as_tuple().exponent < -12:raise ValueError('Cantidad no válida.')
    return q,approx

AMOUNT_PATTERN=r'(?:aproximadamente\s+\d+(?:[.,]\d+)?|(?:entre\s+)?\d+(?:[.,]\d+)?\s*(?:[-–]|\s+a\s+|\s+o\s+|\s+y\s+)\s*\d+(?:[.,]\d+)?|\d+\s+\d+/\d+|\d+/\d+|\d*\s*[¼½¾⅓⅔]|una y media|dos y media|un cuarto|tres cuartos|medio|media|\b(?:un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)\b|\d+(?:[.,]\d+)?)'

def original_amount(raw,quantity):
    """Recover original expression only when consistent with saved numeric amount."""
    if quantity is None or not raw:return None
    pattern=re.compile(r'(?<![\w.,/])('+AMOUNT_PATTERN+r')(?![\d/.,])',re.I)
    for m in pattern.finditer(raw):
        try:q,a=culinary_amount(m.group(1))
        except (ValueError,InvalidOperation):continue
        if q==D(str(quantity)) and (a or '/' in m.group(1) or any(c in m.group(1) for c in '¼½¾⅓⅔') or m.group(1)[0].isalpha()):return m.group(1)
    return None
