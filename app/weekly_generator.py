from __future__ import annotations

import random
from collections import Counter
from itertools import product
from dataclasses import replace
from dataclasses import dataclass
from datetime import date, timedelta

from .models import MealType, eligible
from .planning_models import PlanSlot, RecipeProfile, WeeklyPlan, period_days
from .scoring import WeekScorer


class GenerationError(RuntimeError):
    pass


@dataclass(frozen=True)
class GeneratorConfig:
    candidate_count: int = 2000
    elite_fraction: float = 0.05


class WeeklyPlanGenerator:
    def __init__(self, scorer: WeekScorer | None = None, config: GeneratorConfig | None = None):
        self.scorer = scorer or WeekScorer()
        self.config = config or GeneratorConfig()

    def generate(
        self,
        start_date: date,
        comida_profiles: list[RecipeProfile],
        cena_profiles: list[RecipeProfile],
        generation_seed: int,
        fixed_slots: tuple[PlanSlot, ...] = (),
        previous_plan: WeeklyPlan | None = None,
        period_type: str = "weekly",
    ) -> WeeklyPlan:
        days = period_days(period_type)
        if not comida_profiles:
            raise GenerationError("No hay recetas de COMIDA disponibles")
        if not cena_profiles:
            raise GenerationError("No hay recetas de CENA disponibles")
        if any(not eligible(p.recipe.meal_type,MealType.COMIDA) for p in comida_profiles):
            raise GenerationError("El pool COMIDA contiene una receta de otro tipo")
        if any(not eligible(p.recipe.meal_type,MealType.CENA) for p in cena_profiles):
            raise GenerationError("El pool CENA contiene una receta de otro tipo")

        comida_profiles = sorted(comida_profiles, key=lambda p: p.recipe.recipe_id)
        cena_profiles = sorted(cena_profiles, key=lambda p: p.recipe.recipe_id)
        rng = random.Random(int(generation_seed))

        fixed = {MealType.COMIDA: {}, MealType.CENA: {}}
        for slot in fixed_slots:
            if slot.meal_type not in fixed or not 0 <= slot.day_index < days or slot.slot_date != start_date + timedelta(days=slot.day_index) or slot.day_index in fixed[slot.meal_type]:
                raise GenerationError("Posición bloqueada inválida")
            fixed[slot.meal_type][slot.day_index] = slot.recipe_id
        shared = bool({p.recipe.recipe_id for p in comida_profiles} & {p.recipe.recipe_id for p in cena_profiles})
        pair_builder = self._paired_builder(comida_profiles,cena_profiles,fixed,days) if shared else None
        builders = [] if shared else [self._long_builder(pool, fixed[kind], days) if days != 7 else (self._fixed_builder(pool, fixed[kind]) if fixed[kind] else None)
                    for pool, kind in ((comida_profiles, MealType.COMIDA), (cena_profiles, MealType.CENA))]
        availability = self._availability_context(comida_profiles, cena_profiles)
        candidates: dict[tuple[int, ...], tuple[float, list[RecipeProfile], dict[str, int]]] = {}
        attempts = max(self.config.candidate_count if days == 7 else min(self.config.candidate_count, 240), 1)
        score_cache = {}
        for _ in range(attempts):
            if shared:
                comidas,cenas=pair_builder(rng)
            else:
                comidas = builders[0](rng) if builders[0] else self._build_sequence(comida_profiles, rng)
                cenas = builders[1](rng) if builders[1] else self._build_sequence(cena_profiles, rng)
            chronological: list[RecipeProfile] = []
            signature: list[int] = []
            for day in range(days):
                chronological.extend((comidas[day], cenas[day]))
                signature.extend((comidas[day].recipe.recipe_id, cenas[day].recipe.recipe_id))
            if any(signature[i]==signature[i+1] for i in range(0,len(signature),2)):
                continue
            sig = tuple(signature)
            if sig in candidates:
                continue
            score, group_counts = self._score_period(chronological, availability, score_cache)
            candidates[sig] = (score, chronological, group_counts)

        if not candidates:
            raise GenerationError("No se pudo construir ningún menú candidato")

        if previous_plan is not None:
            old = tuple(s.recipe_id for s in sorted(previous_plan.slots,key=lambda s:(s.day_index,s.meal_type != MealType.COMIDA)))
            if len(candidates) > 1 and old in candidates:
                # Prefer actual variation if it is in the existing elite, not at arbitrary nutritional cost.
                best = min(v[0] for v in candidates.values())
                if candidates[old][0] > best or any(k != old and v[0] <= candidates[old][0] + 2.0 for k,v in candidates.items()):
                    del candidates[old]
        ranked = sorted(candidates.items(), key=lambda item: (item[1][0], item[0]))
        elite_count = max(1, int(len(ranked) * self.config.elite_fraction))
        elite_count = min(elite_count, len(ranked))
        # RNG separado derivado de la seed para que la selección final sea reproducible
        # aunque en el futuro cambie el número de llamadas del constructor de candidatos.
        elite_rng = random.Random(int(generation_seed) ^ 0x5EEDC0DE)
        signature, (score, chronological, group_counts) = elite_rng.choice(ranked[:elite_count])

        slots: list[PlanSlot] = []
        for day in range(days):
            slot_date = start_date + timedelta(days=day)
            comida = chronological[day * 2]
            cena = chronological[day * 2 + 1]
            slots.append(PlanSlot(day, slot_date, MealType.COMIDA, comida.recipe.recipe_id, comida.recipe.name, day in fixed[MealType.COMIDA]))
            slots.append(PlanSlot(day, slot_date, MealType.CENA, cena.recipe.recipe_id, cena.recipe.name, day in fixed[MealType.CENA]))

        return WeeklyPlan(
            start_date=start_date,
            generation_seed=int(generation_seed),
            slots=tuple(slots),
            score=score,
            candidates_evaluated=len(candidates),
            group_counts=group_counts,
            period_type=period_type,
        )


    def _paired_builder(self, comidas, cenas, fixed, days):
        pools=[{p.recipe.recipe_id:p for p in pool} for pool in (comidas,cenas)]
        locks=[fixed[MealType.COMIDA],fixed[MealType.CENA]]
        options=[]
        for day in range(days):
            choices=[(locks[i][day],) if day in locks[i] else tuple(pools[i]) for i in range(2)]
            if any(not c or any(r not in pools[i] for r in c) for i,c in enumerate(choices)) or (len(choices[0])==len(choices[1])==1 and choices[0]==choices[1]):
                raise GenerationError("No hay dos recetas diferentes compatibles para el día " + str(day+1))
            options.append(choices)
        def build(rng):
            counts=[Counter(x.values()) for x in locks]
            total=counts[0]+counts[1]
            chosen=[dict(x) for x in locks]
            for day,choices in enumerate(options):
                def rank(i,rid):
                    if day in locks[i]:return (0,0,0)
                    return (counts[i][rid],total[rid],int(chosen[i].get(day-1)==rid or chosen[i].get(day+1)==rid))
                ranks=[{rid:rank(i,rid) for rid in c} for i,c in enumerate(choices)]
                def best(i,exclude=None):
                    keys=[r for r in choices[i] if r!=exclude]
                    if not keys:return None
                    val=min(ranks[i][r] for r in keys)
                    return rng.choice([r for r in keys if ranks[i][r]==val])
                a,b=best(0),best(1)
                if a==b:
                    aa,bb=best(0,a),best(1,b)
                    possible=[pair for pair in ((aa,b),(a,bb)) if None not in pair]
                    def cost(pair):return tuple(x+y for x,y in zip(ranks[0][pair[0]],ranks[1][pair[1]]))
                    lowest=min(map(cost,possible));a,b=rng.choice([x for x in possible if cost(x)==lowest])
                for i,rid in enumerate((a,b)):
                    if day not in locks[i]:
                        chosen[i][day]=rid; counts[i][rid]+=1; total[rid]+=1
            # Restore the former no-repeat guarantee for sufficiently large pools
            # whenever an assignment exists against the other slot and fixed locks.
            # Augmenting paths are bounded by the number of dates; no random retries.
            for i in range(2):
                if len(pools[i])<days:continue
                free=[d for d in range(days) if d not in locks[i]]
                used=set(locks[i].values()); available=[r for r in pools[i] if r not in used]
                current=[chosen[i][d] for d in free]
                if len(set(current))==len(current) and not (set(current)&used):continue
                match={}
                orders={}
                for d in free:
                    choices=[r for r in available if r!=chosen[1-i][d]];rng.shuffle(choices)
                    choices.sort(key=lambda r:(r!=chosen[i][d],total[r]));orders[d]=choices
                def augment(d,visited):
                    for rid in orders[d]:
                        if rid in visited:continue
                        visited.add(rid)
                        if rid not in match or augment(match[rid],visited):
                            match[rid]=d;return True
                    return False
                if all(augment(d,set()) for d in free):
                    for rid,d in match.items():chosen[i][d]=rid
            return tuple([pools[i][chosen[i][day]] for day in range(days)] for i in range(2))
        return build

    @staticmethod
    def repetition_rank(ids):
        """Minimum repetition and same-pool adjacency; nutrition remains in WeekScorer."""
        counts = Counter(ids)
        return (sum(n*n for n in counts.values()), sum(a==b for a,b in zip(ids,ids[1:])))

    def _fixed_builder(self, profiles, fixed):
        by_id = {p.recipe.recipe_id:p for p in profiles}
        if any(rid not in by_id for rid in fixed.values()):
            raise GenerationError("Una receta bloqueada ya no está disponible")
        free = [i for i in range(7) if i not in fixed]
        if len(profiles) >= 7:
            # Never add duplicates; pre-existing fixed duplicates are unavoidable.
            available = [rid for rid in by_id if rid not in fixed.values()]
            def build(rng):
                ids = dict(fixed)
                ids.update(zip(free,rng.sample(available,len(free))))
                return [by_id[ids[i]] for i in range(7)]
            return build
        best = None
        sequences = []
        for values in product(by_id,repeat=len(free)):
            ids = dict(fixed); ids.update(zip(free,values))
            seq = tuple(ids[i] for i in range(7))
            rank = self.repetition_rank(seq)
            if best is None or rank < best:
                best, sequences = rank, [seq]
            elif rank == best:
                sequences.append(seq)
        return lambda rng: [by_id[rid] for rid in rng.choice(sequences)]

    def substitute(self, plan, slot_date, meal_type, comida_profiles, cena_profiles, seed, recent=()):
        slots = sorted(plan.slots,key=lambda s:(s.day_index,s.meal_type != MealType.COMIDA))
        index = next((i for i,s in enumerate(slots) if (s.slot_date,s.meal_type)==(slot_date,meal_type)),None)
        if index is None:
            raise GenerationError("No existe esa posición del menú")
        target = slots[index]
        if target.is_locked:
            raise GenerationError("Receta bloqueada. Desbloquéala primero.")
        pool = comida_profiles if meal_type == MealType.COMIDA else cena_profiles
        by_id = {p.recipe.recipe_id:p for p in comida_profiles+cena_profiles}
        if any(s.recipe_id not in by_id or not eligible(by_id[s.recipe_id].recipe.meal_type,s.meal_type) for s in slots):
            raise GenerationError("Una receta del menú ya no está disponible")
        original = [s.recipe_id for s in slots if s.meal_type==meal_type]
        original_rank = self.repetition_rank(original) if plan.days == 7 else self._long_rank(original)
        availability = self._availability_context(comida_profiles,cena_profiles)
        candidates = []
        score_cache = {}
        other = next(s.recipe_id for s in slots if s.slot_date==slot_date and s.meal_type!=meal_type)
        for profile in sorted(pool,key=lambda p:p.recipe.recipe_id):
            rid = profile.recipe.recipe_id
            if rid in (target.recipe_id,other) or not eligible(profile.recipe.meal_type,meal_type):
                continue
            ids = list(original); ids[target.day_index] = rid
            rank = self.repetition_rank(ids) if plan.days == 7 else self._long_rank(ids)
            if plan.days == 7 and rank > original_rank:
                continue
            if len(pool)>=plan.days and rid in [s.recipe_id for i,s in enumerate(slots) if i!=index and s.meal_type==meal_type]:
                continue
            chronological = [by_id[s.recipe_id] if i!=index else profile for i,s in enumerate(slots)]
            score, counts = self._score_period(chronological, availability, score_cache)
            candidates.append((rank,score,rid,profile,counts))
        if not candidates:
            raise GenerationError("No hay otra receta disponible que pueda sustituir esta " + ("comida." if meal_type==MealType.COMIDA else "cena."))
        best_rank = min(c[0] for c in candidates)
        ranked = sorted((c for c in candidates if c[0]==best_rank),key=lambda c:(c[1],c[2]))
        # Prefer diversity among comparably good alternatives; never forbid a valid sole option.
        elite = [c for c in ranked if c[1] <= ranked[0][1]+2.0]
        fresh = [c for c in ranked if c[2] not in recent]
        # If all of the closest alternatives are recent, consider the best unused one.
        varied = [c for c in fresh if c[1] <= fresh[0][1]+2.0] if fresh else []
        _,score,rid,profile,counts = random.Random(int(seed)).choice(varied or elite)
        slots[index] = replace(target,recipe_id=rid,recipe_name=profile.recipe.name)
        return WeeklyPlan(plan.start_date,int(seed),tuple(slots),score,len(candidates),counts,plan.period_type)

    @staticmethod
    def _long_rank(ids):
        counts = Counter(ids)
        last = {}
        proximity = 0
        for i, rid in enumerate(ids):
            if rid in last:
                proximity += max(0, 7-(i-last[rid])) ** 2
            last[rid] = i
        return sum(n*n for n in counts.values()), proximity

    def _long_builder(self, profiles, fixed, days):
        by_id = {p.recipe.recipe_id:p for p in profiles}
        if any(r not in by_id for r in fixed.values()):
            raise GenerationError("Una receta bloqueada ya no está disponible")
        def build(rng):
            ids = dict(fixed)
            counts = Counter(fixed.values())
            for i in range(days):
                if i in ids:
                    continue
                low = min(counts[r] for r in by_id)
                choices = [r for r in by_id if counts[r] == low]
                # Choose among the least-used recipes, favouring distance to both
                # earlier assignments and future fixed positions.
                distances = {r:min((abs(i-j) for j,v in ids.items() if v==r),default=days) for r in choices}
                best = max(distances.values())
                threshold = min(best, max(2, min(7, len(by_id)//2)))
                rid = rng.choice([r for r in choices if distances[r] >= threshold])
                ids[i]=rid; counts[rid]+=1
            return [by_id[ids[i]] for i in range(days)]
        return build

    def _score_period(self, chronological, availability, cache):
        if len(chronological)==14:
            return self.scorer.score(chronological, availability=availability)
        # Every seven-day rolling window uses the unchanged weekly scoring.
        # Include the final two days through the final full window, no short-week quotas.
        # Equal mean normalizes length; cross-page boundaries are evaluated naturally.
        scores=[]
        for start in range(0,len(chronological)-13,2):
            window=chronological[start:start+14]
            key=tuple(p.recipe.recipe_id for p in window)
            if key not in cache:
                cache[key]=self.scorer.score(window,availability=availability)[0]
            scores.append(cache[key])
        counts=Counter(g.value for profile in chronological for g in profile.groups)
        return round(sum(scores)/len(scores),4),dict(counts)

    @staticmethod
    def _availability_context(
        comida_profiles: list[RecipeProfile],
        cena_profiles: list[RecipeProfile],
    ) -> dict:
        from .planning_models import NutritionGroup

        def bounds(pool: list[RecipeProfile], group: NutritionGroup) -> tuple[int, int]:
            n = len(pool)
            with_group = sum(profile.has(group) for profile in pool)
            if n >= 7:
                minimum = max(0, 7 - (n - with_group))
                maximum = min(7, with_group)
                return minimum, maximum
            # En pools pequeños hay repetición. Para no fingir precisión sobre el reparto
            # exacto, conservamos límites seguros.
            if with_group == 0:
                return 0, 0
            if with_group == n:
                return 7, 7
            return 0, 7

        result = {}
        for group in NutritionGroup:
            cmin, cmax = bounds(comida_profiles, group)
            emin, emax = bounds(cena_profiles, group)
            result[group] = (cmin + emin, cmax + emax)
        return result

    def _build_sequence(self, profiles: list[RecipeProfile], rng: random.Random) -> list[RecipeProfile]:
        if len(profiles) >= 7:
            result = rng.sample(profiles, 7)
            rng.shuffle(result)
            return result

        # Reparte exactamente 7 usos de la forma más uniforme posible.
        shuffled = list(profiles)
        rng.shuffle(shuffled)
        base, remainder = divmod(7, len(shuffled))
        counts = {p.recipe.recipe_id: base for p in shuffled}
        for profile in shuffled[:remainder]:
            counts[profile.recipe.recipe_id] += 1

        remaining = counts.copy()
        result: list[RecipeProfile] = []
        previous_id: int | None = None
        profile_by_id = {p.recipe.recipe_id: p for p in shuffled}
        for _ in range(7):
            options = [rid for rid, count in remaining.items() if count > 0 and rid != previous_id]
            if not options:
                options = [rid for rid, count in remaining.items() if count > 0]
            max_count = max(remaining[rid] for rid in options)
            best = [rid for rid in options if remaining[rid] == max_count]
            rid = rng.choice(best)
            result.append(profile_by_id[rid])
            remaining[rid] -= 1
            previous_id = rid
        return result
