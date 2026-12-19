"""SQLAlchemy ORM models.

Importing this package registers every model with ``Base.metadata`` so that
Alembic and repository code can see the complete schema.
"""

from app.models.base import Base
from app.models.ingredient import Ingredient, IngredientAlias, IngredientSubstitution
from app.models.recipe import Recipe, RecipeIngredient
from app.models.shopping_list import ShoppingList, ShoppingListItem
from app.models.user import User, UserInventory

__all__ = [
    "Base",
    "Ingredient",
    "IngredientAlias",
    "IngredientSubstitution",
    "Recipe",
    "RecipeIngredient",
    "ShoppingList",
    "ShoppingListItem",
    "User",
    "UserInventory",
]
