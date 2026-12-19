"""Repository layer for database access.

Repositories perform data access only and leave business rules to services.
"""

from app.repositories.base import SqlAlchemyRepository
from app.repositories.ingredient import (
    IngredientAliasRepository,
    IngredientRepository,
    IngredientSubstitutionRepository,
)
from app.repositories.inventory import UserInventoryRepository
from app.repositories.recipe import RecipeIngredientRepository, RecipeRepository
from app.repositories.shopping_list import ShoppingListItemRepository, ShoppingListRepository
from app.repositories.user import UserRepository

__all__ = [
    "IngredientAliasRepository",
    "IngredientRepository",
    "IngredientSubstitutionRepository",
    "RecipeIngredientRepository",
    "RecipeRepository",
    "ShoppingListItemRepository",
    "ShoppingListRepository",
    "SqlAlchemyRepository",
    "UserInventoryRepository",
    "UserRepository",
]
