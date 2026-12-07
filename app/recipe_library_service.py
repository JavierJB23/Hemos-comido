"""Recipe library operations; no UI or plan generation dependencies."""
from dataclasses import replace
from .models import MealType
from .recipe_extraction import RecipeDraft, IngredientDraft, reviewed_recipe

class RecipeLibraryService:
    def __init__(self, repository):
        self.repository = repository

    def draft_for(self, rid):
        data = self.repository.get_recipe(rid)
        if data is None:
            raise ValueError('La receta ya no existe.')
        r, rows = data
        note = self.repository.note_for(rid)
        return RecipeDraft('Biblioteca', r['name'], '' if r['kcal'] is None else str(r['kcal']), MealType(r['meal_type']),
            [IngredientDraft(i['name'], i['quantity_value'] or '', i['unit_raw'] or '', i['raw_text']) for i in rows],
            preparation=note.content if note else '', replace_preparation=True, allow_unitless=True, preparation_format=note.format if note else 'plain')

    def edit(self, rid, recipe):
        self.repository.edit_recipe(rid, replace(recipe, replace_preparation=True))

    def delete(self, rid):
        self.repository.delete_recipe(rid)

    def active(self, rid):
        return self.repository.is_active(rid)

    def existing_preparation(self, recipe):
        rid = self.repository.find_recipe_id(recipe.meal_type, recipe.name_key)
        return None if rid is None else self.repository.note_for(rid)
