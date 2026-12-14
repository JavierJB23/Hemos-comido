"""Presentation API for ingredient editing; no duplicate conversion factors.

Options retain the complete UnitSpec, not just its base dimension. Recommendations
are derived from contextual catalog records. The preview calls the same parser and
converter as shopping; it never writes a recipe or plan.
"""
from dataclasses import dataclass
from functools import lru_cache
from decimal import Decimal
from .culinary import (UNITS, PHYSICAL, key, unit_spec, context_identity,
                       parse_measure, convert, aggregate)
from .recipe_extraction import IngredientDraft, reviewed_ingredient

# Labels only. The parser supplies all semantics and factors.
_LABELS = ('g','kg','mg','libra','onza de masa','ml','cl','dl','L',
           'unidad','docena','media docena','cucharada','cucharadita',
           'taza métrica','taza estadounidense','vaso')
_ACCENTS = {'porcion':'porción','lamina':'lámina','tentaculo':'tentáculo',
            'albondiga':'albóndiga','cucharadita de cafe':'cucharadita de café'}
_QUALITATIVE = ('al gusto','opcional','cantidad necesaria','sin cantidad indicada')

def is_qualitative_option(value):
    """Only a deliberately confirmed qualitative unit clears the amount."""
    return key(value) in _QUALITATIVE


@dataclass(frozen=True)
class UnitOption:
    value: str
    aliases: tuple[str, ...]
    group: str
    recommended: bool = False
    specific: bool = False

@lru_cache(maxsize=1)
def all_options():
    groups = {}
    for alias,spec in UNITS.items():
        groups.setdefault(spec,[]).append(alias)
    opts=[]
    for label in (*_LABELS,*(_ACCENTS.get(s,s) for s in PHYSICAL),*UNITS):
        spec=UNITS.get(key(label))
        if spec not in groups: continue
        aliases=tuple(groups.pop(spec))
        group=('Masa' if spec.dimension=='mass' else 'Volumen' if spec.dimension=='volume'
               else 'Cantidad' if spec.dimension=='count' else 'Medida física o doméstica')
        opts.append(UnitOption(label,aliases,group))
    opts.extend(UnitOption(v,(key(v), 'algusto') if v=='al gusto' else (key(v),'c/n') if v=='cantidad necesaria' else (key(v),),'Sin cantidad') for v in _QUALITATIVE)
    opts.append(UnitOption('',(),'Sin unidad'))
    return tuple(opts)


@lru_cache(maxsize=512)
def options_for(name):
    from dataclasses import replace
    _,_,_,record,implicit=context_identity(name)
    factors=record.get('factors',{})
    preferred=record.get('preferred_unit','g')
    options=[]
    for order,o in enumerate(all_options()):
        spec=unit_spec(o.value)
        source=('cucharadas' if spec.kind=='conventional' and spec.factor==15 else
                'cucharaditas' if spec.kind=='conventional' and spec.factor==5 else '')
        direct=bool(spec.base_unit in factors or source in factors)
        specific=direct or bool(spec.dimension in ('mass','volume') and record.get('density'))
        if spec.dimension=='count' and implicit:
            direct |= unit_spec(implicit).base_unit in factors
            specific |= direct
        basic=(o.value in ('ml','L','cucharada','cucharadita') if preferred=='ml' else o.value in ('g','kg'))
        if preferred=='unidades' and o.value=='unidad': basic=True
        if o.value=='unidad' and 'unidades' in factors: basic=True
        recommended=bool(basic or specific or (implicit and spec==unit_spec(implicit)))
        household=preferred!='ml' and specific and o.value in ('taza métrica','taza estadounidense','cucharada','cucharadita','vaso')
        options.append((0 if basic else 1 if direct else 2 if household else 3 if recommended else 4,order,replace(o,recommended=recommended,specific=specific)))
    # Only expose sizes for which the real parser selects a catalog factor.
    for k in factors:
        for suffix,adj in ((' pequeña','pequeña'),(' grande','grande')):
            if k.endswith(suffix):
                base=k[:-len(suffix)]
                candidate=next((o for o in all_options() if unit_spec(o.value).base_unit==base and unit_spec(o.value).factor==1),None)
                if candidate:
                    label=f'{candidate.value} {adj if candidate.value=="unidad" else "pequeño" if adj=="pequeña" and not candidate.value.endswith("a") else adj}'
                    # Confirm through the real parser; never recommend an unsupported size.
                    try:
                        ing=reviewed_ingredient(IngredientDraft(name,'1',label),1,True,True)
                        m=parse_measure(ing)
                        if m.size==suffix:
                            options.append((1,len(options),UnitOption(label,(key(label),),'Tamaño',True,True)))
                    except (ValueError,ArithmeticError): pass
    return tuple(x[2] for x in sorted(options,key=lambda x:x[:2]))


def matching_options(name,text):
    prefix=key(text)
    return tuple(o for o in options_for(name) if o.value and
                 any(a.startswith(prefix) for a in (key(o.value),*o.aliases)))


def _display_unit(raw,quantity):
    # Grammar only: never replace the persisted representation.
    if quantity is None or quantity==1: return raw.strip()
    k=key(raw); spec=unit_spec(raw)
    if spec.dimension.startswith('unit:') and k in PHYSICAL:return PHYSICAL[k]
    return {'unidad':'unidades','pieza':'piezas','docena':'docenas','media docena':'medias docenas',
            'cucharada':'cucharadas','cucharadita':'cucharaditas','taza métrica':'tazas métricas',
            'taza estadounidense':'tazas estadounidenses','vaso':'vasos'}.get(raw.strip(),raw.strip())


def _fmt(q):
    return format(q.normalize(),'f').replace('.',',')

@dataclass(frozen=True)
class Preview:
    text: str
    detail: str = ''
    quantity: Decimal | None = None
    unit: str = ''
    approximate: bool = False


def preview(row):
    if not row.name.strip(): return Preview('Selecciona un ingrediente para consultar su equivalencia.')
    try:
        ing=reviewed_ingredient(row,1,True,True)
        m=parse_measure(ing)
    except (ValueError,ArithmeticError):
        return Preview('Completa o revisa la cantidad y la unidad.')
    if m.quantity is None:
        return Preview(f'{ing.unit_raw or "Sin cantidad indicada"}: cantidad no especificada.')
    if not ing.unit_raw:
        return Preview('Sin unidad: se conservará la cantidad original.',quantity=m.quantity,unit=m.unit)
    result=aggregate([m])[0]
    # When a physical measure remains the natural shopping unit, show a useful
    # optional equivalence, but never invent a physical-to-mass factor.
    if result==m and m.dimension not in ('mass','volume') and key(row.unit) not in ('docena','docenas','media docena','medias docenas'):
        record=context_identity(ing.name)[3]
        preferred='ml' if record.get('preferred_unit')=='ml' else 'g'
        result=convert(m,preferred) or m
    original=f'{row.quantity.strip()} {_display_unit(row.unit,ing.quantity)}'.strip()
    if result==m and m.dimension not in ('mass','volume') and m.quantity==ing.quantity and key(row.unit) not in ('docena','media docena'):
        return Preview('Sin equivalencia específica: se conservará la medida original.',m.detail,m.quantity,m.unit,m.approximate)
    approx='≈ ' if result.approximate else ''
    text=f'Equivalencia orientativa: {original} → {approx}{_fmt(result.quantity)} {result.unit}'
    if m.detail and 'peso explícito' in m.detail: text+=' (peso explícito)'
    elif result.approximate: text+=' (medida culinaria)' if result==m and unit_spec(row.unit).kind=='conventional' else ' (aproximada)'
    detail=(result.detail or m.detail).replace('(exact)','(exacta)').replace('(conventional)','(medida culinaria)').replace('(approximate)','(aproximada)')
    return Preview(text,detail+'\nLa compra final agrupa las cantidades compatibles del plan.',result.quantity,result.unit,result.approximate)


def compact_preview(row):
    """Visible result only; full explanation remains in a tooltip.

    Invalid, unknown and qualitative entries have no visible equivalence.
    Validation at save still uses reviewed_ingredient, unchanged.
    """
    p = preview(row)
    if p.quantity is None or not p.text.startswith('Equivalencia orientativa:'):
        return '', ''
    return (('≈ ' if p.approximate else '') + _fmt(p.quantity) + ' ' + p.unit,
            p.text + ('\n' + p.detail if p.detail else ''))
