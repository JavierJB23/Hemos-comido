"""Conservative recipe drafts and final review, without changing BLOCK 01 parser."""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

from .document_extraction import extract_text, _check
from .ingredient_parser import canonical_text, normalize_unit, decimal_text
from .import_service import ImportService
from .models import Ingredient, ImportAnalysis, ImportIssue, MealType, Recipe

UNIT_ALIASES = {'kilogramos':'kg','kilogramo':'kg','kilos':'kg','kilo':'kg','litros':'l','litro':'l',
                'gr':'g','grs':'g','cucharadas':'cucharada','cucharaditas':'cucharadita','lonchas':'loncha'}
UNITS = r'(?:kilogramos?|kilos?|kg|gramos?|grs?\.?|g|mililitros?|ml|litros?|l|unidades?|uds?\.?|rebanadas?|cucharaditas?|cucharadas?|lonchas?|piezas?|latas?|botes?|tazas?|dientes?)'
NUM = r'(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?|[¼½¾⅓⅔])'
PAIR = re.compile(rf'(?P<q>{NUM})\s*(?P<u>{UNITS})(?!\w)',re.I)
JOINT = re.compile(r'cantidades\s+para\s+(?:dos|2)|juntos\s*,?\s*mejor',re.I)
JOINT_EXPLICIT = re.compile(r'cantidades\s+para\s+(?:dos|2)',re.I)
STOP = re.compile(r'^\s*(?:preparaci[oó]n|instrucciones|elaboraci[oó]n|paso\s+\d|(?:(?:cantidades|ingredientes)\s+)?individual(?:es)?|para\s+una\s+persona|(?:cantidades\s+(?:de|para)\s+)?(?:javi|alba)\b|prote[ií]nas\b|carbohidratos\b|grasas\b|macronutrientes\b|informaci[oó]n nutricional\b)',re.I)
META = re.compile(r'\b(?:kcal|calor[ií]as|saciedad|minutos|tiempo de preparaci[oó]n)\b',re.I)


def unit(value):
    u = normalize_unit(value)
    return UNIT_ALIASES.get(u,u)


def quantity(text):
    s = str(text).strip().replace(',','.')
    fractions = {'¼':'1/4','½':'1/2','¾':'3/4','⅓':'1/3','⅔':'2/3'}
    s = fractions.get(s,s)
    if '/' in s:
        # Only exact finite decimal fractions. Repeating fractions must be reviewed.
        parts = s.split()
        integer = Decimal(parts[0]) if len(parts)==2 else Decimal(0)
        a,b = map(int,parts[-1].split('/'))
        from fractions import Fraction
        f = Fraction(a,b)
        d = f.denominator
        for p in (2,5):
            while d % p == 0: d //= p
        if d != 1: raise ValueError('Fracción no decimal exacta; revisa la cantidad.')
        with localcontext() as ctx:
            ctx.prec = 40
            val = integer + Decimal(f.numerator)/Decimal(f.denominator)
    else:
        if not re.fullmatch(r'\d+(?:\.\d+)?',s): raise ValueError('Introduce una cantidad numérica válida.')
        val = Decimal(s)
    if not val.is_finite() or val < 0 or val > Decimal('10000000'):
        raise ValueError('Cantidad no válida.')
    if len(val.as_tuple().digits)>24 or val.as_tuple().exponent < -12:
        raise ValueError('Demasiados decimales; revisa la cantidad.')
    return val


@dataclass
class IngredientDraft:
    name: str = ''
    quantity: str = ''
    unit: str = ''
    raw: str = ''

@dataclass
class RecipeDraft:
    source: str
    name: str = ''
    kcal: str = ''
    meal_type: MealType | None = None
    ingredients: list[IngredientDraft] = field(default_factory=list)
    source_text: str = ''
    warnings: list[str] = field(default_factory=list)
    approved: bool = False


def _ingredient(line):
    clean = re.sub(r'^\s*[•●▪*–—-]\s*','',line).strip()
    matches = list(PAIR.finditer(clean))
    if not matches:
        if re.search(r'\bal gusto\b',clean,re.I):
            return IngredientDraft(re.sub(r'\s*:?\s*al gusto\s*$','',clean,flags=re.I),'','al gusto',line)
        return IngredientDraft(clean.rstrip(':'),'','',line)
    first = matches[0]
    if first.start() and clean[first.start()-1] in '-−/.,':
        return IngredientDraft(clean,'','',line)
    name = clean[:first.start()].strip(' :–—-')
    if not name:
        name = clean[first.end():].split('(')[0].strip(' :–—-')
    # Explicit parenthetic alternatives only; never sum representations.
    selected = first
    if len(matches) > 1:
        if len(matches) != 2 or not re.search(r'\(\s*'+re.escape(matches[1].group(0))+r'\s*\)\s*$', clean, re.I):
            return IngredientDraft(name,'','',line)
        key = canonical_text(name)
        preferred = 'g' if any(x in key for x in ('tomate cherry','yogur','pechuga de pollo')) else 'ml' if 'aceite' in key else 'unidad' if re.search(r'\b(patatas?|calabac[ií]n|calabacines|cebollas?|huevos?|tomates?)\b',key) else None
        if preferred:
            selected = next((m for m in matches if unit(m.group('u'))==preferred),first)
    try:
        q = decimal_text(quantity(selected.group('q'))) or ''
    except (ValueError, InvalidOperation, ZeroDivisionError):
        q = ''
    return IngredientDraft(name,q,unit(selected.group('u')) or '',line)


def identify_recipe(text, source, meal_type=None):
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    draft = RecipeDraft(source, meal_type=meal_type, source_text=text)
    title = next((re.sub(r'^receta\s*:\s*','',x,flags=re.I) for x in lines if not META.search(x) and not JOINT.search(x) and not STOP.search(x) and not PAIR.search(x) and not re.fullmatch(r'ingredientes\s*:?|comida|cena|receta\s*:?',' '.join(x.casefold().split()))), '')
    draft.name = title
    kcals = set(re.findall(r'(\d+(?:[.,]\d+)?)\s*kcal\b',text,re.I) + re.findall(r'\bkcal\s*:\s*(\d+(?:[.,]\d+)?)',text,re.I))
    if len(kcals)==1: draft.kcal=next(iter(kcals))
    else: draft.warnings.append('Kcal ausentes o ambiguas: revisar.')
    joints = [i for i,x in enumerate(lines) if JOINT.search(x)]
    explicit = [i for i in joints if JOINT_EXPLICIT.search(lines[i])]
    sections = (explicit or joints) if joints else [i for i,x in enumerate(lines) if re.fullmatch(r'ingredientes\s*:?|ingredientes\s+para\s+\w+\s*:?',' '.join(x.casefold().split()))]
    if sections:
        start = sections[0]+1
        if len(sections)>1: draft.warnings.append('Varias secciones conjuntas: revisar la primera; importa una receta por documento en este checkpoint.')
        rows = []
        for line in lines[start:]:
            if JOINT.search(line) or re.fullmatch(r'ingredientes\s*:?|comida|cena',line.casefold()):
                if rows: break
                continue
            if STOP.search(line): break
            if not META.search(line): rows.append(line)
        draft.ingredients = [_ingredient(x) for x in rows]
    else:
        # Unstructured documents: avoid claiming that arbitrary prose is ingredients.
        draft.ingredients = [_ingredient(x) for x in lines if PAIR.search(x) and not META.search(x) and not STOP.search(x)]
        draft.warnings.append('Sin sección de ingredientes inequívoca: revisar todo el contenido.')
    if not draft.ingredients: draft.warnings.append('No se detectaron ingredientes; añádelos manualmente.')
    if any(not x.quantity and x.unit!='al gusto' for x in draft.ingredients): draft.warnings.append('Hay cantidades sin interpretar.')
    if not draft.name: draft.warnings.append('Nombre no detectado.')
    return draft


def reviewed_recipe(draft):
    name = ' '.join(draft.name.split())
    if not name or not isinstance(draft.meal_type,MealType): raise ValueError('Faltan nombre o tipo COMIDA/CENA.')
    kcal=quantity(draft.kcal)
    ingredients=[]
    for i, row in enumerate(draft.ingredients,1):
        n=' '.join(row.name.split())
        u=unit(row.unit.strip()) if row.unit.strip() else None
        if not n: raise ValueError(f'Ingrediente {i}: falta nombre.')
        if row.quantity.strip():
            q=quantity(row.quantity)
            if not u: raise ValueError(f'Ingrediente {i}: falta unidad.')
        elif u=='al gusto': q=None
        else: raise ValueError(f'Ingrediente {i}: revisa cantidad o usa al gusto si corresponde a la fuente.')
        raw=row.raw or f'{n}: {row.quantity} {row.unit}'.strip()
        ingredients.append(Ingredient(i,raw,n,q,row.unit.strip() or None,u))
    if not ingredients: raise ValueError('La receta no tiene ingredientes.')
    key=canonical_text(name)
    return Recipe(draft.meal_type,name,key,kcal,tuple(ingredients),ImportService._fingerprint(draft.meal_type,key,kcal,ingredients))


def analyze_recipes(service, recipes):
    analysis=ImportAnalysis('Importación múltiple revisada')
    seen={}
    for recipe in recipes:
        k=(recipe.meal_type, recipe.name_key)
        if k in seen:
            if seen[k].fingerprint!=recipe.fingerprint:
                analysis.issues.append(ImportIssue('ERROR',recipe.meal_type,None,recipe.name,'Dos versiones distintas de la misma receta en esta selección. Descarta una.'))
            continue
        seen[k]=recipe
        analysis.recipes.append(recipe)
        analysis.detected_counts[recipe.meal_type]+=1
        old=service.repository.fingerprint_for(*k)
        target=analysis.new_recipes if old is None else analysis.unchanged_recipes if old==recipe.fingerprint else analysis.updated_recipes
        target.append(recipe)
    return analysis


def extract_batch(paths, service, default_type, progress=lambda i,n,p:None, cancelled=lambda:False):
    drafts=[]; excel=[]; errors=[]
    for i,path in enumerate(paths,1):
        if cancelled(): break
        p=Path(path)
        progress(i,len(paths),p.name)
        try:
            _check(p)
            if p.suffix.lower()=='.xlsx':
                result=service.analyze(str(p))
                if result.has_errors:
                    raise ValueError('; '.join(x.message for x in result.issues[:5]))
                excel.extend(result.recipes)
            else:
                try:
                    text=extract_text(p,cancelled)
                    drafts.append(identify_recipe(text,p.name,default_type))
                except Exception as exc:
                    # Even unreadable files can be manually completed or discarded.
                    errors.append(f'{p.name}: {exc}')
                    drafts.append(RecipeDraft(p.name,meal_type=default_type,warnings=[str(exc)]))
        except Exception as exc:
            errors.append(f'{p.name}: {exc}')
    return drafts,excel,errors
