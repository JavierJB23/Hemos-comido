from __future__ import annotations

import logging
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from typing import Iterable, Sequence

from .planning_models import PlanSlot, WeeklyPlan
from .planning_ports import ActiveWeeklyPlanPort
from .pantry_catalog import PantryCatalog, accentless_key, normalized_key
from .shopping_models import (
    PantryEntry,
    RequirementKind,
    ShoppingList,
    ShoppingListItem,
    ShoppingRequirement,
    SourceIngredient,
)
from .shopping_ports import ActivePlanPantryRepository, ShoppingIngredientRepository


from .culinary import UnitSpec, unit_spec, identity, parse_measure, aggregate, convert, Measure, context_identity

def decimal_from_user(value: str) -> Decimal:
    cleaned = value.strip().replace(",", ".")
    if cleaned == "":
        return Decimal("0")
    try:
        result = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError("Introduce una cantidad numérica válida") from exc
    if not result.is_finite() or result < 0:
        raise ValueError("La cantidad no puede ser negativa")
    return result


def decimal_text_es(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value.normalize(), "f")
    return text.replace(".", ",")


def display_quantity(quantity: Decimal, unit: str | None, approximate: bool = False) -> tuple[str, str]:
    """Human-friendly display without changing the internal exact/base-unit representation."""
    if approximate and quantity >= Decimal("0.001"):
        quantity=quantity.quantize(Decimal("0.001"))
    if unit == "g" and quantity >= Decimal("1000"):
        return decimal_text_es(quantity / Decimal("1000")), "kg"
    if unit == "ml" and quantity >= Decimal("1000"):
        return decimal_text_es(quantity / Decimal("1000")), "l"
    return decimal_text_es(quantity), unit or ""


class ShoppingRequirementService:
    """Pure aggregation service. It is independent from seven-day/weekly assumptions."""

    def __init__(self, ingredient_repository: ShoppingIngredientRepository, pantry_catalog: PantryCatalog, logger=None):
        self.ingredient_repository = ingredient_repository
        self.pantry_catalog = pantry_catalog
        self.logger = logger

    def build(self, slots: Sequence[PlanSlot]) -> tuple[ShoppingRequirement, ...]:
        slots = tuple(slot for slot in slots if slot.covered_rations<2)
        recipe_ids = [slot.recipe_id for slot in slots]
        ingredients_by_recipe = self.ingredient_repository.ingredients_for_recipe_ids(recipe_ids)

        quantified = defaultdict(list)
        pantry = defaultdict(list)
        qualitative = defaultdict(list)
        for slot in slots:
            for ingredient in ingredients_by_recipe.get(slot.recipe_id, ()):
                m = parse_measure(ingredient)
                if slot.covered_rations==1 and m.quantity is not None:
                    m=replace(m,quantity=m.quantity/2,source_quantity=None if m.source_quantity is None else m.source_quantity/2,detail=(m.detail+" · 1 de 2 raciones").strip(" ·"))
                family = self.pantry_catalog.classify(m.name) or self.pantry_catalog.classify(ingredient.name)
                if m.quantity is None:
                    if family is not None:
                        fid=family.key if m.identity==accentless_key(family.display_name) else family.key+':'+m.identity
                        pantry[(fid,m.name)].append(ingredient.raw_text)
                    else:
                        qualitative[m.identity].append((m.name,ingredient.raw_text))
                else:
                    quantified[m.identity].append((m,ingredient.raw_text))
        result=[]
        for (family,name),raws in pantry.items():
            result.append(ShoppingRequirement('pantry:'+family,name,RequirementKind.PANTRY,pantry_family=family,raw_texts=tuple(sorted(set(raws)))))
        for ident,entries in quantified.items():
            groups={}
            for m,(_,raw) in zip(aggregate([m for m,_ in entries]),entries):
                dimension=m.dimension + (':'+m.size.strip() if m.size else '')
                k=f'ingredient:{ident}:{dimension}'
                g=groups.setdefault(k,[m.name,m.unit,dimension,Decimal(0),False,[],[]])
                g[0]=min(g[0],m.name);g[3]+=m.quantity;g[4]|=m.approximate;g[5].append(raw)
                g[6].append(m.detail or f'{raw} → {m.quantity} {m.unit} (cantidad original/exacta)')
            for k,(name,u,dimension,q,approx,raws,details) in groups.items():
                result.append(ShoppingRequirement(k,name,RequirementKind.QUANTIFIED,q,u,dimension,raw_texts=tuple(sorted(set(raws))),approximate=approx,conversion_details=tuple(sorted(details))))
        for ident,values in qualitative.items():
            name=min(n for n,_ in values)
            result.append(ShoppingRequirement('raw:'+ident,name,RequirementKind.UNQUANTIFIED,raw_texts=tuple(sorted({raw for _,raw in values}))))

        result.sort(key=lambda req: (accentless_key(req.display_name), req.key))
        if self.logger is not None:
            pantry_count = sum(req.kind == RequirementKind.PANTRY for req in result)
            self.logger.info(
                "Shopping requirements construidos | slots=%d | ingredientes=%d | pantry=%d",
                len(slots),
                len(result),
                pantry_count,
            )
        return tuple(result)


def _stock_name(k):
    if not k.startswith('ingredient:'):return None
    # Old dimensions for physical units contain a colon. Split at the first one.
    body=k[len('ingredient:'):]
    for marker in (':unit:',':mass',':volume',':count',':unitless'):
        if marker in body:return body.rsplit(marker,1)[0]
    return body.rsplit(':',1)[0]

def _stock_identity(k):
    name=_stock_name(k)
    return context_identity(name)[0] if name is not None else None


def stock_candidates(requirements,entry):
    exact=[r for r in requirements if r.key==entry.key and r.kind==entry.kind and (r.unit or '')==(entry.unit or '')]
    if exact:return [(exact[0],entry.available_quantity,False)]
    ident=_stock_identity(entry.key)
    if ident is None or entry.kind!=RequirementKind.QUANTIFIED:return []
    result=[]
    for r in requirements:
        if r.kind!=RequirementKind.QUANTIFIED or _stock_identity(r.key)!=ident:continue
        spec=unit_spec(entry.unit);q=entry.available_quantity or Decimal(0)
        implicit=context_identity(_stock_name(entry.key))[4]
        if implicit and spec.dimension=='count':spec=unit_spec(implicit)
        m=Measure(ident,r.display_name,q*spec.factor,spec.base_unit,spec.dimension,spec.kind!='exact')
        # Preserve the size of the original stock rather than applying the standard.
        suffix=entry.key.rsplit(':',1)[-1]
        if suffix in ('pequeña','grande'):
            if r.unit not in ('g','ml'):continue
            m=Measure(ident,r.display_name,q*spec.factor,spec.base_unit,spec.dimension,spec.kind!='exact',size=' '+suffix)
        c=convert(m,r.unit or '')
        if c is not None:result.append((r,c.quantity,c.approximate))
    return result


def reconcile_stock(requirements,saved):
    result={r.key:PantryEntry(r.key,r.kind,available_quantity=Decimal(0) if r.kind==RequirementKind.QUANTIFIED else None,unit=r.unit) for r in requirements if r.kind!=RequirementKind.UNQUANTIFIED}
    mapped=defaultdict(list)
    for e in saved.values():
        candidates=stock_candidates(requirements,e)
        if e.kind==RequirementKind.PANTRY:
            if candidates:result[e.key]=e
            elif e.have and e.key.count(':')==1:
                family=e.key.split(':')[1]
                for r in requirements:
                    f=PantryCatalog().classify(r.display_name)
                    if r.kind!=RequirementKind.UNQUANTIFIED and f and f.key==family:mapped[r.key].append((e,None,False))
            continue
        if not e.available_quantity:continue
        if len(candidates)==1:
            r,q,approx=candidates[0];mapped[r.key].append((e,q,approx))
        else:
            # Compatible name but ambiguous dimensions: flag every applicable row.
            for r in requirements:
                if r.kind==RequirementKind.QUANTIFIED and _stock_identity(r.key)==_stock_identity(e.key):
                    mapped[r.key].append((e,None,False))
    for k,values in mapped.items():
        r=result[k]
        if len(values)==1 and values[0][1] is not None:
            e,q,approx=values[0];result[k]=PantryEntry(k,r.kind,q,unit=r.unit,approximate=approx,original_stock=(e,) if e.key!=k or e.unit!=r.unit else ())
        else:
            result[k]=PantryEntry(k,r.kind,None,unit=r.unit,review_required=True,original_stock=tuple(e for e,_,_ in values))
    return result


class PantryService:
    def __init__(self, repository: ActivePlanPantryRepository, logger=None):
        self.repository = repository
        self.logger = logger

    def load(self, requirements: Sequence[ShoppingRequirement], plan_id: int = 1) -> dict[str, PantryEntry]:
        saved = self.repository.load_for_plan(plan_id)
        result = reconcile_stock(requirements,saved)
        return result

    def save(self, entries: Iterable[PantryEntry], plan_id: int = 1) -> None:
        validated: list[PantryEntry] = []
        for entry in entries:
            if entry.kind == RequirementKind.QUANTIFIED:
                quantity = entry.available_quantity or Decimal("0")
                if not quantity.is_finite() or quantity < 0:
                    raise ValueError("La cantidad almacenada no puede ser negativa")
                validated.append(
                    PantryEntry(entry.key, entry.kind, available_quantity=quantity, have=False, unit=entry.unit)
                )
            elif entry.kind == RequirementKind.PANTRY:
                validated.append(PantryEntry(entry.key, entry.kind, have=bool(entry.have)))
        self.repository.replace_for_plan(validated, plan_id)
        if self.logger is not None:
            self.logger.info("PantryService guardó %d entradas para el plan activo", len(validated))

    def reset(self, plan_id: int = 1) -> None:
        self.repository.clear_for_plan(plan_id)
        if self.logger is not None:
            self.logger.info("PantryService reseteó el almacenado del plan activo")


class ShoppingListService:
    def build(
        self,
        requirements: Sequence[ShoppingRequirement],
        stored: dict[str, PantryEntry],
    ) -> ShoppingList:
        items: list[ShoppingListItem] = []
        for requirement in requirements:
            entry = stored.get(requirement.key)
            if entry is not None and entry.review_required:
                raise ValueError('Revisa las existencias de '+requirement.display_name+' en HEMOS ALMACENADO antes de calcular la compra.')
            if requirement.kind == RequirementKind.PANTRY:
                if entry is not None and entry.have:
                    continue
                items.append(
                    ShoppingListItem(
                        key=requirement.key,
                        display_name=requirement.display_name,
                        kind=requirement.kind,
                    )
                )
                continue

            if requirement.kind == RequirementKind.UNQUANTIFIED:
                items.append(
                    ShoppingListItem(
                        key=requirement.key,
                        display_name=requirement.display_name,
                        kind=requirement.kind,
                        raw_texts=requirement.raw_texts,
                    )
                )
                continue

            if entry is not None and entry.review_required:
                raise ValueError('Revisa las existencias de '+requirement.display_name+' en HEMOS ALMACENADO antes de calcular la compra.')
            required = requirement.required_quantity or Decimal("0")
            available = Decimal("0")
            if entry is not None and entry.kind == RequirementKind.QUANTIFIED:
                # Mismatch = no discount. No implicit conversion of stored incompatible units.
                if (entry.unit or "") == (requirement.unit or ""):
                    available = entry.available_quantity or Decimal("0")
            missing = max(required - available, Decimal("0"))
            if missing == 0:
                continue
            items.append(
                ShoppingListItem(
                    key=requirement.key,
                    display_name=requirement.display_name,
                    kind=requirement.kind,
                    quantity=missing,
                    unit=requirement.unit,
                    approximate=requirement.approximate or bool(entry and entry.approximate),
                    conversion_details=requirement.conversion_details + ((f"Existencias convertidas: {entry.available_quantity} {entry.unit} (aproximado); originales: " + "; ".join(f"{e.available_quantity} {e.unit}" for e in entry.original_stock),) if entry and entry.approximate else ()),
                )
            )

        items.sort(key=lambda item: (accentless_key(item.display_name), item.key))
        return ShoppingList(tuple(items))


class ShoppingApplicationService:
    """Application façade used by UI. All maths/classification stays outside ui.py."""

    def __init__(
        self,
        active_plan_repository: ActiveWeeklyPlanPort,
        requirement_service: ShoppingRequirementService,
        pantry_service: PantryService,
        shopping_list_service: ShoppingListService,
        logger: logging.Logger,
    ) -> None:
        self.active_plan_repository = active_plan_repository
        self.requirement_service = requirement_service
        self.pantry_service = pantry_service
        self.shopping_list_service = shopping_list_service
        self.logger = logger

    def load_active_context(self) -> tuple[WeeklyPlan, tuple[ShoppingRequirement, ...], dict[str, PantryEntry]]:
        plan = self.active_plan_repository.load_active()
        if plan is None:
            raise RuntimeError("No existe un PLAN ACTIVO")
        requirements = self.requirement_service.build(plan.slots)
        stored = self.pantry_service.load(requirements)
        return plan, requirements, stored

    def freezer(self):
        from .freezer import FreezerRepository
        return FreezerRepository(self.active_plan_repository.path)

    def draft_context(self, draft):
        requirements=self.requirement_service.build(draft.slots)
        return draft,requirements,self.pantry_service.load(requirements)

    def save_draft(self, expected, draft, entries, expected_context=None, expected_balances=None):
        """One transaction for portion commitments, balance and ingredients."""
        from . import freezer
        from .shopping_repository import SQLiteShoppingIngredientRepository
        from .mobile_snapshot import _stock
        repo=self.active_plan_repository
        # Preserve the existing safety backup for converted/hidden stock.
        _,_,preview=self.draft_context(draft)
        raw_preview=self.pantry_service.repository.load_for_plan()
        if any(e.original_stock for e in preview.values()) or any(k not in preview for k in raw_preview):
            self.pantry_service.repository.backup_stock()
        c=repo._connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            current=repo._load(c)
            if current!=expected:raise ValueError("El menú activo ha cambiado; vuelve a abrir el almacenado.")
            rows=freezer.read(c)
            if expected_balances is not None and any(
                expected_balances.get(rid,0)!=rows.get(rid,{}).get('available',0)
                for rid in {s.recipe_id for s in current.slots}):
                raise ValueError("Han cambiado las raciones congeladas. Vuelve a abrir el almacenado.")
            freezer.validate_draft(current,draft,rows)
            class Ingredients:
                def ingredients_for_recipe_ids(self,ids):
                    return SQLiteShoppingIngredientRepository.read_ingredients(c,ids)
            requirements=ShoppingRequirementService(Ingredients(),self.requirement_service.pantry_catalog).build(draft.slots)
            raw=_stock(c);stored=reconcile_stock(requirements,raw)
            if expected_context is not None and (draft.period_key,requirements,stored)!=expected_context:
                raise ValueError("Han cambiado las necesidades o existencias. Vuelve a abrir el almacenado.")
            incoming={e.key:e for e in entries}
            expected_keys={r.key for r in requirements if r.kind!=RequirementKind.UNQUANTIFIED}
            if set(incoming)!=expected_keys or len(entries)!=len(incoming):
                raise ValueError("Formulario de ingredientes incompleto o desactualizado.")
            preserved=[]
            for req in requirements:
                if req.key not in incoming:continue
                e=incoming[req.key];old=stored.get(e.key)
                if e.kind!=req.kind or (e.unit or "")!=(req.unit or ""):
                    raise ValueError("Unidad o ingrediente no válido.")
                if e.kind==RequirementKind.QUANTIFIED and (e.available_quantity is None or not e.available_quantity.is_finite() or e.available_quantity<0):
                    raise ValueError("Cantidad de ingrediente no válida.")
                if old and not old.review_required and len(old.original_stock)==1 and e.available_quantity==old.available_quantity:
                    preserved.append(old.original_stock[0])
                else:preserved.append(e)
            represented=set(stored)|expected_keys
            for e in stored.values():represented.update(x.key for x in e.original_stock)
            if any(s.covered_rations for s in draft.slots):
                preserved.extend(e for k,e in raw.items() if k not in represented)
            freezer.apply_draft(c,current,draft)
            c.execute("DELETE FROM active_plan_pantry WHERE plan_id=1")
            for e in preserved:
                c.execute("INSERT INTO active_plan_pantry(plan_id,item_key,entry_kind,available_quantity,boolean_have,unit) VALUES (1,?,?,?,?,?)",
                          (e.key,e.kind.value,None if e.available_quantity is None else format(e.available_quantity.normalize(),"f"),int(e.have),e.unit))
            # Validate the resulting purchase before committing.
            self.shopping_list_service.build(requirements,reconcile_stock(requirements,_stock(c)))
            c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()

    def set_ration(self, expected, slot_date, meal_type, stored):
        self.active_plan_repository.set_ration(expected,slot_date,meal_type,stored)
        return self.active_plan_repository.load_active()

    def save_pantry(self, entries: Sequence[PantryEntry]) -> None:
        plan = self.active_plan_repository.load_active()
        if plan is None:
            raise RuntimeError("No existe un PLAN ACTIVO")
        requirements=self.requirement_service.build(plan.slots)
        current=self.pantry_service.load(requirements)
        incoming={e.key:e for e in entries}
        if any(e.review_required and (k not in incoming or (e.kind==RequirementKind.QUANTIFIED and incoming[k].available_quantity is None)) for k,e in current.items()):
            raise ValueError('Revisa todas las existencias afectadas antes de guardar.')
        saved=self.pantry_service.repository.load_for_plan()
        if any(e.original_stock for e in current.values()) or any(k not in current for k in saved):
            backup=getattr(self.pantry_service.repository,'backup_stock',None)
            if backup:backup()
        preserved=[]
        for e in entries:
            old=current.get(e.key)
            if old and not old.review_required and len(old.original_stock)==1 and e.available_quantity==old.available_quantity:
                preserved.append(old.original_stock[0])
            else:preserved.append(e)
        # A complete-form save must not erase stock temporarily hidden by prepared
        # meals. Preserve raw entries not represented by any visible requirement.
        if any(s.covered_rations for s in plan.slots):
            represented=set(current)
            for e in current.values():
                represented.update(x.key for x in e.original_stock)
            preserved.extend(e for k,e in saved.items() if k not in represented)
        self.pantry_service.save(preserved)

    def reset_active_pantry(self) -> None:
        plan = self.active_plan_repository.load_active()
        if plan is None:
            raise RuntimeError("No existe un PLAN ACTIVO")
        from . import freezer
        repo=self.active_plan_repository;c=repo._connect()
        try:
            c.execute("BEGIN IMMEDIATE")
            if repo._load(c)!=plan:raise ValueError("El menú activo ha cambiado.")
            draft=replace(plan,slots=tuple(replace(s,ration_stored=False,frozen_used=0,ration_manual=False) for s in plan.slots))
            freezer.apply_draft(c,plan,draft)
            c.execute("DELETE FROM active_plan_pantry WHERE plan_id=1")
            c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
        self.logger.info("HEMOS RECULADO aplicado al PLAN ACTIVO")

    def build_active_shopping_list(self) -> tuple[WeeklyPlan, ShoppingList]:
        plan, requirements, stored = self.load_active_context()
        result = self.shopping_list_service.build(requirements, stored)
        self.logger.info("HEMOS COMPRADO calculado | items=%d", len(result.items))
        return plan, result
