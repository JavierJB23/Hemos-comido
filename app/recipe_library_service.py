"""Recipe library operations; no UI or plan generation dependencies."""
from dataclasses import replace
from .models import MealType, Ingredient
from decimal import Decimal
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
        from .culinary import original_amount
        drafts=[]
        for i in rows:
            values=(i['name'], original_amount(i['raw_text'],i['quantity_value']) or i['quantity_value'] or '', i['unit_raw'] or '', i['raw_text'])
            original=Ingredient(i['position'],i['raw_text'],i['name'],Decimal(i['quantity_value']) if i['quantity_value'] is not None else None,i['unit_raw'],i['unit_normalized'],i['parse_status'])
            drafts.append(IngredientDraft(*values,original=original,original_fields=values))
        return RecipeDraft('Biblioteca', r['name'], '' if r['kcal'] is None else str(r['kcal']), MealType(r['meal_type']),
            drafts,
            preparation=note.content if note else '', replace_preparation=True, allow_unitless=True, preparation_format=note.format if note else 'plain', allow_unquantified=True)

    def create(self, draft):
        """New recipe only: the existing import transaction saves the whole model.

        The unique key in SQLite also guards against a concurrent duplicate.
        Manual creation never overwrites an existing recipe.
        """
        draft = replace(draft, allow_unitless=True, allow_unquantified=True)
        recipe = reviewed_recipe(draft)
        if self.repository.find_recipe_id(recipe.meal_type, recipe.name_key) is not None:
            raise ValueError('Ya existe una receta con ese nombre y categoría. Puedes abrirla en HEMOS EDITADO.')
        self.repository.apply_import([recipe], [])
        return self.repository.find_recipe_id(recipe.meal_type, recipe.name_key)

    def edit(self, rid, recipe):
        self.repository.edit_recipe(rid, replace(recipe, replace_preparation=True))

    def delete(self, rid):
        self.repository.delete_recipe(rid)

    def active(self, rid):
        return self.repository.is_active(rid)

    def existing_preparation(self, recipe):
        recipe = self.repository.import_target(recipe)
        rid = self.repository.find_recipe_id(recipe.meal_type, recipe.name_key)
        return None if rid is None else self.repository.note_for(rid)
