from __future__ import annotations

import logging
import secrets
from collections import deque
from dataclasses import replace
from datetime import date

from .classification import RecipeClassifier
from .models import MealType
from .planning_models import WeeklyPlan, period_days
from .planning_ports import ActiveWeeklyPlanPort, RecipeCatalogPort
from .weekly_generator import WeeklyPlanGenerator, GenerationError


class WeeklyPlanningService:
    def __init__(self, recipe_catalog: RecipeCatalogPort, active_plan_repository: ActiveWeeklyPlanPort,
                 classifier: RecipeClassifier, generator: WeeklyPlanGenerator, logger: logging.Logger):
        self.recipe_catalog = recipe_catalog
        self.active_plan_repository = active_plan_repository
        self.classifier = classifier
        self.generator = generator
        self.logger = logger
        self._recent = {}

    def load_active(self) -> WeeklyPlan | None:
        return self.active_plan_repository.load_active()

    def _require_active(self):
        plan = self.load_active()
        if plan is None:
            raise GenerationError("No existe un menú activo")
        return plan

    @staticmethod
    def _seed(seed):
        return int(seed if seed is not None else secrets.randbelow(2**63 - 1))

    def _profiles(self):
        return tuple(self.classifier.classify_many(self.recipe_catalog.list_catalog_recipes(kind))
                     for kind in (MealType.COMIDA, MealType.CENA))

    @staticmethod
    def _check_expected(active, expected):
        if expected is not None and (active is None or
                (active.period_key,active.generation_seed,active.slots) !=
                (expected.period_key,expected.generation_seed,expected.slots)):
            raise GenerationError("El menú activo ha cambiado; vuelve a intentarlo.")

    def set_locked(self, slot_date, meal_type, locked, *, expected=None):
        active = self._require_active()
        self._check_expected(active,expected)
        if not any((s.slot_date,s.meal_type)==(slot_date,meal_type) for s in active.slots):
            raise GenerationError("No existe esa posición del menú")
        slots = tuple(replace(s,is_locked=bool(locked)) if (s.slot_date,s.meal_type)==(slot_date,meal_type) else s for s in active.slots)
        return self._persist_edit(active,replace(active,slots=slots))

    def set_all_locked(self, locked, *, expected=None):
        active = self._require_active()
        self._check_expected(active,expected)
        return self._persist_edit(active,replace(active,slots=tuple(replace(s,is_locked=bool(locked)) for s in active.slots)))

    def _persist_edit(self, active, plan):
        self.active_plan_repository.update_active(active,plan)
        return self._require_active()

    def substitute(self, slot_date, meal_type, generation_seed=None, *, expected=None):
        active = self._require_active()
        self._check_expected(active,expected)
        key = (active.period_key,slot_date,meal_type)
        target = next((s for s in active.slots if (s.slot_date,s.meal_type)==(slot_date,meal_type)),None)
        if target is None or target.is_locked:
            raise GenerationError("Receta bloqueada" if target else "No existe esa posición del menú")
        recent = self._recent.get(key,()) if generation_seed is None else ()
        plan = self.generator.substitute(active,slot_date,meal_type,*self._profiles(),self._seed(generation_seed),recent)
        saved = self._persist_edit(active,plan)
        self._recent.setdefault(key,deque(maxlen=4)).append(target.recipe_id)
        self.logger.info("Sustitución individual | fecha=%s | tipo=%s | seed=%s | score=%s",slot_date,meal_type.value,plan.generation_seed,plan.score)
        return saved

    def generate_and_persist(self, start_date: date, generation_seed: int | None = None, *, expected=None, period_type="weekly") -> WeeklyPlan:
        active = self.load_active()
        self._check_expected(active,expected)
        period_days(period_type)
        same = active is not None and active.period_key == (period_type,start_date)
        fixed = tuple(s for s in active.slots if s.is_locked) if same else ()
        if same and len(fixed)==len(active.slots):
            return active
        seed = self._seed(generation_seed)
        comidas,cenas = self._profiles()
        self.logger.info("Generación iniciada | modalidad=%s | fecha=%s | seed=%s | pool COMIDA=%d | pool CENA=%d | fijos=%d",period_type,start_date,seed,len(comidas),len(cenas),len(fixed))
        plan = self.generator.generate(start_date,comidas,cenas,seed,fixed_slots=fixed,previous_plan=active if same else None,period_type=period_type)
        self.logger.info("Generación resuelta | candidatos=%d | score=%.4f",plan.candidates_evaluated,float(plan.score or 0))
        for slot in plan.slots:
            self.logger.info("Slot del plan | %s | %s | recipe_id=%d | %s | bloqueado=%s",slot.slot_date,slot.meal_type.value,slot.recipe_id,slot.recipe_name,slot.is_locked)
        if same:
            # A no-op keeps the seed and identity of the already exported purchase.
            if all(a.recipe_id==b.recipe_id for a,b in zip(active.slots,plan.slots)):
                return active
            saved = self._persist_edit(active,plan)
        else:
            self.active_plan_repository.replace_active(plan,expected=active)
            saved = self._require_active()
        self._recent.clear()
        return replace(saved,score=plan.score,candidates_evaluated=plan.candidates_evaluated,group_counts=plan.group_counts)
