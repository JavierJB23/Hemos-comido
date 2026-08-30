from __future__ import annotations

import logging
import secrets
from collections import Counter
from datetime import date

from .classification import RecipeClassifier
from .models import MealType
from .planning_models import WeeklyPlan
from .planning_ports import ActiveWeeklyPlanPort, RecipeCatalogPort
from .weekly_generator import WeeklyPlanGenerator


class WeeklyPlanningService:
    def __init__(
        self,
        recipe_catalog: RecipeCatalogPort,
        active_plan_repository: ActiveWeeklyPlanPort,
        classifier: RecipeClassifier,
        generator: WeeklyPlanGenerator,
        logger: logging.Logger,
    ):
        self.recipe_catalog = recipe_catalog
        self.active_plan_repository = active_plan_repository
        self.classifier = classifier
        self.generator = generator
        self.logger = logger

    def load_active(self) -> WeeklyPlan | None:
        return self.active_plan_repository.load_active()

    def generate_and_persist(self, start_date: date, generation_seed: int | None = None) -> WeeklyPlan:
        seed = int(generation_seed if generation_seed is not None else secrets.randbelow(2**63 - 1))
        comidas = self.recipe_catalog.list_catalog_recipes(MealType.COMIDA)
        cenas = self.recipe_catalog.list_catalog_recipes(MealType.CENA)
        self.logger.info(
            "Generación semanal iniciada | fecha=%s | seed=%s | pool COMIDA=%d | pool CENA=%d",
            start_date.strftime("%d/%m/%Y"), seed, len(comidas), len(cenas),
        )
        comida_profiles = self.classifier.classify_many(comidas)
        cena_profiles = self.classifier.classify_many(cenas)
        plan = self.generator.generate(start_date, comida_profiles, cena_profiles, seed)

        self.logger.info(
            "Generación semanal resuelta | candidatos=%d | score=%.4f",
            plan.candidates_evaluated,
            float(plan.score or 0.0),
        )
        for slot in plan.slots:
            self.logger.info(
                "Slot semanal | %s | %s | recipe_id=%d | %s",
                slot.slot_date.strftime("%d/%m/%Y"),
                slot.meal_type.value,
                slot.recipe_id,
                slot.recipe_name,
            )
        group_summary = ", ".join(f"{k}={v}" for k, v in sorted(plan.group_counts.items())) or "sin grupos"
        self.logger.info("Conteo nutricional semanal | %s", group_summary)
        self.active_plan_repository.replace_active(plan)
        return plan
