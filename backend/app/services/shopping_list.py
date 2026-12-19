from __future__ import annotations

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.enums import ShoppingListStatus
from app.models.recipe import Recipe
from app.models.shopping_list import ShoppingList, ShoppingListItem
from app.models.user import User
from app.repositories import (
    RecipeRepository,
    ShoppingListItemRepository,
    ShoppingListRepository,
)
from app.schemas.shopping_list import ShoppingListCreateRequest
from app.services.inventory import InventoryService
from app.services.shopping_list_planning import (
    ShoppingInventory,
    ShoppingRecipe,
    ShoppingRequirement,
    plan_shopping_list,
)


class ShoppingListRecipeNotFoundError(LookupError):
    """Raised when the requested recipe does not exist."""


class ShoppingListItemNotFoundError(LookupError):
    """Raised when an item is absent from the user's shopping list."""


class ShoppingListService:
    """Create, query, and update shopping-list snapshots for one anonymous user."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._recipes = RecipeRepository(session)
        self._lists = ShoppingListRepository(session)
        self._items = ShoppingListItemRepository(session)
        self._inventory = InventoryService(session)

    def create(self, user: User, request: ShoppingListCreateRequest) -> ShoppingList:
        """Create a list snapshot, returning an existing list for a repeated request id."""

        if request.client_request_id is not None:
            existing = self._lists.get_by_user_and_client_request(
                user.id,
                request.client_request_id,
            )
            if existing is not None:
                return existing

        recipe = self._recipes.get_with_ingredients(request.recipe_id)
        if recipe is None:
            raise ShoppingListRecipeNotFoundError(request.recipe_id)

        plan = plan_shopping_list(
            _recipe_snapshot(recipe),
            self._inventory_snapshot(user),
            request.servings,
        )
        shopping_list = ShoppingList(
            user_id=user.id,
            recipe_id=recipe.id,
            recipe_name_snapshot=recipe.name,
            client_request_id=request.client_request_id,
            source_servings=request.servings,
            recipe_source_type=recipe.source_type,
            recipe_verification_status=recipe.verification_status,
            recipe_servings_snapshot=recipe.servings,
            optional_suggestions=[
                {
                    "ingredient_id": str(suggestion.ingredient_id),
                    "canonical_name": suggestion.canonical_name,
                    "status": suggestion.status.value,
                }
                for suggestion in plan.optional_suggestions
            ],
            status=ShoppingListStatus.ACTIVE,
        )
        self._lists.add(shopping_list)
        for planned in plan.items:
            self._items.add(
                ShoppingListItem(
                    shopping_list_id=shopping_list.id,
                    ingredient_id=planned.ingredient_id,
                    role=planned.role,
                    required_quantity=planned.required_quantity,
                    unit=planned.unit,
                    amount_text=planned.amount_text,
                    item_status=planned.item_status,
                    reason=planned.reason,
                )
            )
        self._session.flush()
        loaded = self._lists.get_for_user(shopping_list.id, user.id)
        if loaded is None:
            raise RuntimeError("Shopping list disappeared after creation")
        return loaded

    def get_for_user(self, user: User, list_id: UUID) -> ShoppingList | None:
        """Return one current-user list with its items and suggestions."""

        return self._lists.get_for_user(list_id, user.id)

    def list_for_user(
        self,
        user: User,
        status: ShoppingListStatus | None = None,
    ) -> list[ShoppingList]:
        """Return current-user list summaries in creation order."""

        return self._lists.list_for_user(user.id, status)

    def set_item_purchased(
        self,
        user: User,
        list_id: UUID,
        item_id: UUID,
        purchased: bool,
    ) -> ShoppingListItem:
        """Update only the purchased flag of an owned list item."""

        item = self._items.get_for_user(list_id, item_id, user.id)
        if item is None:
            raise ShoppingListItemNotFoundError(item_id)
        item.purchased = purchased
        self._session.flush()
        return item

    def _inventory_snapshot(self, user: User) -> dict[UUID, ShoppingInventory]:
        return {
            item.ingredient_id: ShoppingInventory(
                quantity=item.quantity,
                unit=item.unit,
                quantity_status=item.quantity_status,
            )
            for item in self._inventory.list_items(user)
        }


def _recipe_snapshot(recipe: Recipe) -> ShoppingRecipe:
    return ShoppingRecipe(
        id=recipe.id,
        name=recipe.name,
        source_type=recipe.source_type,
        verification_status=recipe.verification_status,
        servings=recipe.servings,
        ingredients=tuple(
            ShoppingRequirement(
                ingredient_id=requirement.ingredient_id,
                canonical_name=requirement.ingredient.canonical_name,
                role=requirement.role,
                quantity=requirement.quantity,
                unit=requirement.unit,
                amount_text=requirement.amount_text,
            )
            for requirement in recipe.ingredients
        ),
    )
