"""Conservative recipe drafts and final review, without changing BLOCK 01 parser."""
from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, localcontext
from pathlib import Path

from .document_extraction import extract_text, _check
from .ingredient_parser import canonical_text, normalize_unit, decimal_text
from .import_service import ImportService
from .models import Ingredient, ImportAnalysis, ImportIssue, MealType, Recipe
from .culinary import culinary_amount, AMOUNT_PATTERN, original_amount

UNIT_ALIASES = {'kilogramos':'kg','kilogramo':'kg','kilos':'kg','kilo':'kg','litros':'l','litro':'l',
                'gr':'g','grs':'g','cucharadas':'cucharada','cucharaditas':'cucharadita','lonchas':'loncha'}
UNITS = r'(?:kilogramos?|kilos?|kg|gramos?|grs?\.?|g|mililitros?|ml|litros?|l|unidad(?:es)?|uds?\.?|rebanadas?|cucharaditas?|cucharadas?|lonchas?|piezas?|latas?|botes?|tazas?|dientes?)'
NUM = r'(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?|[¼½¾⅓⅔])'
PAIR = re.compile(rf'(?P<q>{NUM})\s*(?P<u>{UNITS})(?!\w)',re.I)
JOINT = re.compile(r'cantidades\s+para\s+(?:dos|2)|juntos\s*,?\s*mejor',re.I)
JOINT_EXPLICIT = re.compile(r'cantidades\s+para\s+(?:dos|2)',re.I)
STOP = re.compile(r'^\s*(?:preparaci[oó]n|instrucciones|elaboraci[oó]n|paso\s+\d|(?:(?:cantidades|ingredientes)\s+)?individual(?:es)?|para\s+una\s+persona|(?:cantidades\s+(?:de|para)\s+)?(?:javi|alba)\b|prote[ií]nas\b|carbohidratos\b|grasas\b|macronutrientes\b|informaci[oó]n nutricional\b)',re.I)
META = re.compile(r'(?:\b(?:kcal|calor[ií]as|saciedad|minutos|tiempo de preparaci[oó]n)\b|\d\s*(?:kcal|min(?:utos)?)\b|\bsaciedad\s*(?:alta|media|baja)\b)',re.I)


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
    original: Ingredient | None = None
    original_fields: tuple | None = None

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
    preparation: str = ""
    replace_preparation: bool = False
    allow_unitless: bool = False
    preparation_format: str = "plain"
    allow_unquantified: bool = False


# Unambiguous list glyphs; dashes/signs before digits are not list markers.
LIST_MARKER = re.compile(r'^\s*(?:[•●▪◦○‣∙·‧*]+\s*|[–—−-]+\s*(?=[^\W\d_])|[»+¢]\s+(?=[^\W\d_]))')
# OCR can return several punctuation/symbol code points for one bullet.
# Only detached clusters at the start of quantified ingredient rows qualify.
# Keep syntax that can carry meaning (quotes, grouping, fractions, etc.).
_NON_MARKER = frozenset("\"'`#%&@:/\\()[]{}<>±=~_")


def _symbol_marker_end(line):
    """Length of a detached Unicode symbol cluster before a named ingredient."""
    pos = 0
    count = 0
    end = 0
    for ch in line:
        if ch.isspace() or (count and ch == '\u200b'):
            pos += 1
            continue
        # Variation selectors belong to the preceding decorative glyph.
        if count and (0xFE00 <= ord(ch) <= 0xFE0F or 0xE0100 <= ord(ch) <= 0xE01EF):
            pos += 1
            end = pos
            continue
        category = unicodedata.category(ch)
        if ch in _NON_MARKER or category not in {'Po', 'Pd', 'Pi', 'Pf', 'So', 'Sc', 'Sk', 'Sm'}:
            break
        count += 1
        if count > 8:
            return 0
        pos += 1
        end = pos
    if not count or pos == end or pos >= len(line) or not line[pos].isalpha():
        return 0
    # The remainder must look like a named, quantified ingredient, not prose
    # or a detached sign preceding a numeric amount.
    match = PAIR.search(line, pos)
    if match is None:
        qualitative = AL_GUSTO.search(line, pos)
        if qualitative is None or not line[pos:qualitative.start()].strip(' :'):
            return 0
    elif not line[pos:match.start()].strip(' :'):
        return 0
    return pos


# Deliberately narrow: a standalone misread bullet followed by a known food
# word with initial capital, in a quantified OCR ingredient list.
OCR_MARKER = re.compile(r'^\s*([eo])\s+(?=[^\W\d_])')
OCR_FOODS = frozenset('pechuga pechugas pollo pavo calabacín calabacines tomate tomates garbanzo garbanzos cebolla cebollas patata patatas aceite salmón merluza bacalao huevo huevos edamame espárragos endivias zanahoria zanahorias arroz pasta lentejas alubias pimiento pimientos ajo sal agua yogur queso'.split())


# Known culinary phrases, not a closed list of permitted ingredients. Repair
# only exact joined tokens of these phrases; never split an unknown word.
CULINARY_PHRASES = (
    'ajo en polvo', 'cebolla en polvo', 'pimentón en polvo', 'jengibre en polvo',
    'sal yodada', 'sal marina', 'sal fina', 'sal gruesa',
    'tomillo seco', 'orégano seco', 'perejil seco', 'romero seco', 'albahaca seca',
    'eneldo seco', 'laurel seco', 'pimienta negra', 'pimienta blanca',
    'aceite de oliva', 'aceite de oliva virgen extra', 'vinagre de manzana',
    'queso emmental', 'queso fresco', 'pechuga de pollo', 'tomate cherry',
    'harina de trigo', 'pan rallado', 'leche desnatada', 'a la plancha',
    'a la parrilla', 'al horno', 'al vapor', 'al baño maría',
)
# Include contiguous groups of two or more words (e.g. "ala plancha"),
# but only if a joined token maps to one unambiguous culinary phrase.
_JOINED = {}
for _phrase in CULINARY_PHRASES:
    _words = _phrase.split()
    for _i in range(len(_words)):
        for _j in range(_i + 2, len(_words) + 1):
            _part = ' '.join(_words[_i:_j])
            # Very short joins can be real words ("ala", "al", "del").
            if len(_part.replace(' ', '')) < 6:
                continue
            _JOINED.setdefault(_part.replace(' ', ''), set()).add(_part)
_JOINED = {k: next(iter(v)) for k, v in _JOINED.items() if len(v) == 1}
_JOINED_RE = re.compile(r'(?<![\w-])(?:' + '|'.join(map(re.escape, sorted(_JOINED, key=len, reverse=True))) + r')(?![\w-])', re.I)


def _repair_words(text):
    def expand(match):
        token = match.group()
        corrected = _JOINED.get(token.casefold())
        if corrected is None: return token
        if token.isupper(): return corrected.upper()
        if token[0].isupper() and token[1:].islower(): return corrected.capitalize()
        if token.islower(): return corrected
        return token  # Preserve mixed-case brands/denominations.
    text = _JOINED_RE.sub(expand, text)
    # "ala" alone is legitimate (e.g. an ala de pollo). Only fix when
    # the complete cooking expression makes the intended spacing clear.
    return re.sub(r'(?<![\w-])ala(?=\s+(?:plancha|parrilla)\b)', 'a la', text, flags=re.I)


AL_GUSTO = re.compile(r'(?<!\w)al\s*gusto\s*[.]?\s*$', re.I)
# The ambiguous l/I is interpreted as 1 only in a colon-delimited quantity
# followed by a count unit and, optionally, an explicit mass equivalence.
COUNT_OCR = re.compile(r'(:\s*)(?:l|I|1)\s*(unidad(?:es)?)(?=\s*(?:\([^()]*\))?\s*$)')


def _row_has_amount(line):
    return bool(PAIR.search(line) or AL_GUSTO.search(line) or COUNT_OCR.search(line))


def _ingredient(line, *, ocr_list=False, list_evidence=False, strong_letter_evidence=False):
    clean = line.strip()
    # First handle mixed/repeated detached symbols as a cluster. Restrict this
    # broader rule to OCR-capable sources in an identified ingredient section.
    end = _symbol_marker_end(clean) if ocr_list else 0
    if end:
        clean = clean[end:]
    else:
        while (match := LIST_MARKER.match(clean)):
            clean = clean[match.end():].strip()
    marker = OCR_MARKER.match(clean)
    if ocr_list and marker:
        candidate = clean[marker.end():]
        food = re.match(r'[^\W\d_]+', candidate, re.UNICODE)
        # Whole-list evidence extends to unknown foods and qualitative amounts.
        # Keep the older narrow fallback for isolated, well-known quantified rows.
        if _row_has_amount(candidate) and (strong_letter_evidence or
            (PAIR.search(candidate) and food and food.group()[0].isupper()
             and food.group().casefold() in OCR_FOODS and (marker.group(1) == 'e' or list_evidence))):
            clean = candidate
    if ocr_list:
        clean = COUNT_OCR.sub(r'\g<1>1 \2', clean)
    qualitative = AL_GUSTO.search(clean)
    if qualitative:
        name = clean[:qualitative.start()].strip(' :')
        if name and not PAIR.search(name):
            return IngredientDraft(_repair_words(name) if ocr_list else name, '', 'al gusto', line)
    # Explicit count + named product, with weight per item or total in parentheses.
    # Keep the whole original line so the culinary engine can recover the weight.
    m=re.fullmatch(r'(\d+(?:[.,]\d+)?)\s+([^\d:()]+?)\s*\(\s*(\d+(?:[.,]\d+)?)\s*(g|gramos?|kg|ml)\s*(?:en total)?\s*\)',clean,re.I)
    if m and not re.search(r'\b'+UNITS+r'$' ,m.group(2).strip(),re.I):
        from .culinary import identity
        n=m.group(2).strip()
        if identity(n)[3]:return IngredientDraft(n,m.group(1),'unidad',line)
    m=re.fullmatch(r'(\d+(?:[.,]\d+)?)\s+(yogures?(?:\s+(?:natural(?:es)?|proteicos?|griegos?|desnatados?))?|tarrinas? de yogur(?:\s+(?:natural|proteico|griego|desnatado))?)\s+de\s+(\d+(?:[.,]\d+)?)\s*(g|gramos?|kg)(?:\s+cada un[oa])?',clean,re.I)
    if m:
        name=re.sub(r'^tarrinas? de ','',m.group(2),flags=re.I)
        return IngredientDraft(name,m.group(1),'unidad',line)
    m=re.fullmatch(r'(\d+(?:[.,]\d+)?)\s+(tazas?|vasos?)\s+de\s+(\d+(?:[.,]\d+)?)\s*(ml|mililitros?)\s+de\s+(.+)',clean,re.I)
    if m:return IngredientDraft(m.group(5),decimal_text(culinary_amount(m.group(1))[0]*culinary_amount(m.group(3))[0]),'ml',line)
    # A spoon/cup plus half (before the normal parser can mistake 'y media' for a food).
    m=re.fullmatch(r'(un|una|uno|dos|tres|\d+)\s+(cucharadas?|cucharaditas?|tazas?|vasos?|puñados?)\s+y\s+medi[oa]\s+(?:de\s+)?(.+)',clean,re.I)
    if m:return IngredientDraft(m.group(3),decimal_text(culinary_amount(m.group(1))[0]+Decimal('0.5')),unit(m.group(2)),line)
    # A bare half of a known food is a physical half-unit.
    m=re.fullmatch(r'(medio|media|un cuarto|tres cuartos|[¼½¾⅓⅔])\s+(?:de\s+)?(.+)',clean,re.I)
    if m:
        from .culinary import identity
        if identity(m.group(2))[3]:return IngredientDraft(m.group(2),decimal_text(culinary_amount(m.group(1))[0]),'unidad',line)
    extended = re.compile(r'(?P<q>'+AMOUNT_PATTERN+r')\s*(?P<u>cucharadas?\s+(?:soperas?|rasas?|colmadas?)|cucharaditas?\s+(?:rasas?|colmadas?|de cafe|de café|de postre)|filetes?\s+(?:pequeñ[oa]s?|grandes?|median[oa]s?|finos?|gruesos?)|vasos?\s+(?:pequeños?|grandes?)|tazas?\s+(?:metricas?|métricas?|estadounidenses?)|filetes?|lomos?|rodajas?|puñados?|pizcas?|chorritos?|docenas?|tarrinas?|tarros?|paquetes?|sobres?|briks?|botellas?|bandejas?|bolsas?|ramas?|hojas?|manojos?|cabezas?|tallos?|ramilletes?|racimos?|bolas?|láminas?|laminas?|nidos?|tiras?|tacos?|dados?|gajos?|cuñas?|porciones?|tabletas?|anillas?|tentáculos?|tentaculos?|envases?|cdas?|cdtas?|tbsp|tsp|cup|cl|dl|cc|mg|'+UNITS[3:-1]+r')(?!\w)',re.I)
    matches = list(extended.finditer(clean))
    if not matches:
        from .culinary import identity
        m=re.fullmatch(r'(\d+(?:[.,]\d+)?|un|una|dos|tres)\s+(.+)',clean,re.I)
        if m and identity(m.group(2))[3]:
            amount={'un':'1','una':'1','dos':'2','tres':'3'}.get(m.group(1).lower(),m.group(1))
            return IngredientDraft(m.group(2),amount,'unidad',line)
        name = clean.rstrip(':')
        return IngredientDraft(_repair_words(name) if ocr_list else name,'','',line)
    first = matches[0]
    if first.start() and (clean[first.start()-1] in '-−/.,' or re.search(r'[-−]\s*$', clean[:first.start()])):
        return IngredientDraft(clean,'','',line)
    name = clean[:first.start()].strip(' :–—-')
    if not name:
        name = re.sub(r'^de\s+', '', clean[first.end():].split('(')[0].strip(' :–—-'), flags=re.I)
    if ocr_list:
        name = _repair_words(name)
    # Explicit parenthetic alternatives only; never sum representations.
    selected = first
    if len(matches) > 1:
        if len(matches)==2 and re.search(r'(?:cada un[oa]|escurrid[oa]s?|en total)\s*\)?$',clean,re.I):
            if not first.start():name=re.sub(r'^de\s+','',clean[first.end():matches[1].start()].strip(' :–—-('),flags=re.I).removesuffix(' de').strip()
            return IngredientDraft(name,first.group('q'),unit(first.group('u')) or '',line)
        if len(matches) != 2 or not re.search(r'\(\s*'+re.escape(matches[1].group(0))+r'\s*\)\s*$', clean, re.I):
            return IngredientDraft(name,'','',line)
        key = canonical_text(name)
        preferred = 'g' if any(x in key for x in ('tomate cherry','yogur','pechuga de pollo')) else 'ml' if 'aceite' in key else 'unidad' if re.search(r'\b(patatas?|calabac[ií]n|calabacines|cebollas?|huevos?|tomates?)\b',key) else None
        if preferred:
            selected = next((m for m in matches if unit(m.group('u'))==preferred),first)
    try:
        value, estimated=culinary_amount(selected.group('q'))
        q = decimal_text(value) or ''
    except (ValueError, InvalidOperation, ZeroDivisionError):
        q = ''
    return IngredientDraft(name,q,unit(selected.group('u')) or '',line)


INGREDIENT_HEADING = re.compile(r'^ingredientes(?:\s+(?:para|de)\b.*)?\s*:?$', re.I)
PREPARATION_HEADING = re.compile(r'^(?:c[oó]mo\s+(?:hacer|preparar)\b|preparaci[oó]n\b|elaboraci[oó]n\b|instrucciones\b)', re.I)
TITLE_FROM_HEADING = re.compile(r'^(?:ingredientes\s+para\s+(?:hacer|preparar)|c[oó]mo\s+(?:hacer|preparar)|preparaci[oó]n\s+de)\s+(.+?)\s*:?$', re.I)


def identify_recipe(text, source, meal_type=None):
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    draft = RecipeDraft(source, meal_type=meal_type, source_text=text)
    # Generic app label can acquire stray decorative OCR punctuation. Join
    # consecutive title lines only with explicit label or continuation evidence.
    ocr_source = Path(source).suffix.lower() in {'.png','.jpg','.jpeg','.webp','.pdf'}
    candidates = []
    generic_label = False
    inferred = {canonical_text(m.group(1).strip()): m.group(1).strip() for line in lines if (m := TITLE_FROM_HEADING.match(line))}
    for line in lines:
        if INGREDIENT_HEADING.match(line) or PREPARATION_HEADING.match(line) or JOINT.search(line) or PAIR.search(line):
            break
        if re.fullmatch(r'receta[\W_]*', line, re.I):
            generic_label = True
            continue
        if META.search(line) or STOP.search(line):
            if candidates: break
            continue
        if re.fullmatch(r'comida y cena|comida|cena|dulces', line, re.I):
            continue
        candidate = re.sub(r'^receta\s*:\s*','',line,flags=re.I)
        if not candidates:
            candidates.append(candidate)
        elif ocr_source and len(candidates) < 4 and len(' '.join(candidates + [candidate])) <= 200 and (
            candidate[0].islower() or re.search(r'\b(?:de|del|con|y|en|a|la|al|para)\s*$', candidates[-1], re.I)
            or (generic_label and len(candidates) == 1 and not re.search(r'[.!?]$', candidates[-1]))):
            candidates.append(candidate)
        else:
            break
    title = ' '.join(candidates) if candidates else (next(iter(inferred.values())) if len(inferred)==1 else '')
    if ocr_source: title = _repair_words(title)
    draft.name = title[:1].upper()+title[1:] if title else ''
    prep_index = next((i for i,x in enumerate(lines) if PREPARATION_HEADING.match(x)), None)
    if prep_index is not None:
        steps = []
        for line in lines[prep_index+1:]:
            if INGREDIENT_HEADING.match(line) or JOINT.search(line) or re.match(r'^informaci[oó]n nutricional\b|^macronutrientes\b', line, re.I):
                break
            steps.append(line)
        draft.preparation = '\n\n'.join(steps)
    else:
        draft.preparation = ''
    kcal_tokens = re.findall(r'(?<![\w.,])([+−-]?\d+(?:[.,]\d+)?)\s*kcal\b',text,re.I) + re.findall(r'\bkcal\s*:\s*([+−-]?\d+(?:[.,]\d+)?)',text,re.I)
    try:
        kcal_values = {quantity(token) for token in kcal_tokens}
    except (ValueError, ArithmeticError):
        kcal_values = set()
    if len(kcal_values)==1: draft.kcal=decimal_text(next(iter(kcal_values)))
    else: draft.warnings.append('Kcal ausentes o ambiguas: revisar (opcional).')
    joints = [i for i,x in enumerate(lines) if JOINT.search(x)]
    explicit = [i for i in joints if JOINT_EXPLICIT.search(lines[i])]
    sections = (explicit or joints) if joints else [i for i,x in enumerate(lines) if INGREDIENT_HEADING.fullmatch(x)]
    if sections:
        start = sections[0]+1
        if len(sections)>1: draft.warnings.append('Varias secciones conjuntas: revisar la primera; importa una receta por documento en este checkpoint.')
        rows = []
        for line in lines[start:]:
            if JOINT.search(line) or re.fullmatch(r'ingredientes\s*:?|comida|cena',line.casefold()):
                if rows: break
                continue
            if STOP.search(line) or PREPARATION_HEADING.match(line): break
            if not META.search(line): rows.append(line)
        # Letter cleanup only for OCR-capable sources in an explicit ingredient section.
        # For ambiguous 'o' require additional list-marker evidence; retain the raw line.
        ocr_list = ocr_source
        list_evidence = any(LIST_MARKER.match(x) or (ocr_list and _symbol_marker_end(x)) for x in rows) or sum(bool(OCR_MARKER.match(x)) for x in rows) >= 2
        # A recurring detached letter on a majority of recognizable ingredient
        # rows is evidence of bullets, even for foods outside the vocabulary.
        shaped = [x for x in rows if _row_has_amount(x)]
        repeated = {letter for letter in ('e', 'o') if
                    sum(bool((m := OCR_MARKER.match(x)) and m.group(1) == letter) for x in shaped) >= 2
                    and sum(bool((m := OCR_MARKER.match(x)) and m.group(1) == letter) for x in shaped) * 2 > len(rows)}
        draft.ingredients = [_ingredient(x, ocr_list=ocr_list, list_evidence=list_evidence,
                             strong_letter_evidence=bool((m := OCR_MARKER.match(x)) and m.group(1) in repeated)) for x in rows]
        if ocr_list and any(OCR_MARKER.match(x.name) for x in draft.ingredients):
            draft.warnings.append('Posible marcador de lista ambiguo: revisa el nombre del ingrediente.')
    else:
        # Unstructured documents: avoid claiming that arbitrary prose is ingredients.
        draft.ingredients = [_ingredient(x) for x in lines if PAIR.search(x) and not META.search(x) and not STOP.search(x) and not PREPARATION_HEADING.match(x)]
        draft.warnings.append('Sin sección de ingredientes inequívoca: revisar todo el contenido.')
    if not draft.ingredients: draft.warnings.append('No se detectaron ingredientes; añádelos manualmente.')
    if any(not x.quantity and x.unit!='al gusto' for x in draft.ingredients): draft.warnings.append('Hay cantidades sin interpretar.')
    if not draft.name: draft.warnings.append('Nombre no detectado.')
    return draft


def reviewed_ingredient(row, i, allow_unitless=False, allow_unquantified=False):
    from dataclasses import replace
    from .culinary import key
    fields=(row.name,row.quantity,row.unit,row.raw)
    if row.original is not None and row.original_fields==fields:
        return replace(row.original,position=i)
    # Explicit source text from an existing ingredient must not outlive edits.
    if row.original_fields is not None and fields[:3]!=row.original_fields[:3]:
        row=replace(row,raw='')
    n=' '.join(row.name.split())
    u=unit(row.unit.strip()) if row.unit.strip() else None
    if not n: raise ValueError(f'Ingrediente {i}: falta nombre.')
    amount=row.quantity.strip()
    unit_raw=row.unit.strip() or None
    if allow_unquantified and amount in ('-', '—', '–'):
        amount=''
    try: numeric_amount=culinary_amount(amount) if amount else None
    except (ValueError,InvalidOperation): numeric_amount=None
    if allow_unquantified and numeric_amount is None and amount and amount[0].isalpha() and not any(c.isdigit() for c in amount) and amount.casefold() not in ('nan','inf','infinity'):
        # Qualitative amounts have no numerical value. Store their wording in
        # the existing unit/raw fields so the library and shopping keep it.
        if unit_raw and unit(unit_raw)!=unit(amount):
            raise ValueError(f'Ingrediente {i}: para una cantidad textual deja la unidad vacía o escribe el texto en Unidad.')
        unit_raw=amount;u=unit(amount);amount=''
    qualitative=key(unit_raw) in ('al gusto','opcional','cantidad necesaria','sin cantidad indicada','c/n','algusto')
    if amount and qualitative:
        raise ValueError(f'Ingrediente {i}: borra la cantidad numérica para usar una unidad cualitativa.')
    if amount:
        q=culinary_amount(amount)[0]
        if not u and not allow_unitless: raise ValueError(f'Ingrediente {i}: falta unidad.')
    elif qualitative or allow_unquantified: q=None
    else: raise ValueError(f'Ingrediente {i}: revisa cantidad o usa al gusto si corresponde a la fuente.')
    raw=row.raw or (f'{n}: {amount} {unit_raw or ""}'.strip().rstrip(':') if allow_unquantified else f'{n}: {row.quantity} {row.unit}'.strip())
    return Ingredient(i,raw,n,q,unit_raw,u)


def reviewed_recipe(draft):
    from .unicode_names import valid_name
    if not valid_name(draft.name): raise ValueError("Nombre de receta no válido.")
    name = ' '.join(draft.name.split())
    if not name or not isinstance(draft.meal_type,MealType): raise ValueError('Faltan nombre o categoría de la receta.')
    kcal=None if draft.kcal.strip() in ("", "-") else quantity(draft.kcal)
    ingredients=[]
    for i,row in enumerate(draft.ingredients,1):
        ingredients.append(reviewed_ingredient(row,i,draft.allow_unitless,draft.allow_unquantified))
    if not ingredients: raise ValueError('La receta no tiene ingredientes.')
    key=canonical_text(name)
    return Recipe(draft.meal_type,name,key,kcal,tuple(ingredients),ImportService._fingerprint(draft.meal_type,key,kcal,ingredients),draft.preparation,draft.replace_preparation,draft.preparation_format)


def analyze_recipes(service, recipes):
    analysis=ImportAnalysis('Importación múltiple revisada')
    seen={}
    ImportService.check_selection(analysis,recipes)
    for recipe in recipes:
        try:
            incoming=recipe
            recipe=service.repository.import_target(recipe)
            if (incoming.meal_type,incoming.name)!=(recipe.meal_type,recipe.name):
                analysis.issues.append(ImportIssue("WARNING",recipe.meal_type,None,incoming.name, f"Coincidencia: se conserva «{recipe.name}» ({recipe.meal_type.value}). Para cambiar categoría o nombre, usa HEMOS EDITADO."))
        except ValueError as exc:
            analysis.issues.append(ImportIssue("ERROR",recipe.meal_type,None,recipe.name,str(exc)))
            continue
        k=(recipe.meal_type, recipe.name_key)
        if k in seen:
            prior=seen[k]
            if prior.fingerprint!=recipe.fingerprint or (prior.preparation is not None and recipe.preparation is not None and (prior.preparation, prior.preparation_format) != (recipe.preparation, recipe.preparation_format)):
                analysis.issues.append(ImportIssue('ERROR',recipe.meal_type,None,recipe.name,'Dos versiones distintas de la misma receta en esta selección. Descarta una.'))
            elif prior.preparation is None and recipe.preparation is not None:
                seen[k]=recipe
            continue
        seen[k]=recipe
    for k,recipe in seen.items():
        analysis.recipes.append(recipe)
        analysis.detected_counts[recipe.meal_type]+=1
        old=service.repository.fingerprint_for(*k)
        rid=service.repository.find_recipe_id(*k) if old is not None else None
        existing_note=service.repository.note_for(rid) if rid is not None else None
        note_change=recipe.preparation is not None and (existing_note is None or (recipe.preparation, recipe.preparation_format) != (existing_note.content, existing_note.format)) and (existing_note is None or recipe.replace_preparation)
        target=analysis.new_recipes if old is None else analysis.unchanged_recipes if old==recipe.fingerprint and not note_change else analysis.updated_recipes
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
