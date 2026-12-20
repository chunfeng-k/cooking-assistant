from sqlalchemy.orm import Session

from app.models.ingredient import Ingredient, IngredientAlias
from app.models.user import User
from app.repositories import IngredientAliasRepository, IngredientRepository
from app.schemas.ingredient_creation import (
    ConfirmNewIngredientRequest,
    IngredientCreatedResponse,
)
from app.schemas.inventory import InventoryItemInput
from app.schemas.seeds import IngredientAliasSeed, IngredientSeed
from app.services.aliases import normalize_alias
from app.services.ingredient_seed_store import ConfirmedIngredientSeedStore
from app.services.inventory import InventoryService


class IngredientConflictError(ValueError):
    """Raised when a confirmed new ingredient collides with the existing catalog."""


class IngredientCreationService:
    """Create a confirmed standard ingredient, aliases, inventory, and seed entry."""

    def __init__(
        self,
        session: Session,
        seed_store: ConfirmedIngredientSeedStore | None = None,
    ) -> None:
        self._session = session
        self._ingredients = IngredientRepository(session)
        self._aliases = IngredientAliasRepository(session)
        self._inventory = InventoryService(session)
        self._seed_store = seed_store or ConfirmedIngredientSeedStore()

    def confirm_new_ingredient(
        self,
        user: User,
        request: ConfirmNewIngredientRequest,
    ) -> IngredientCreatedResponse:
        """Create the ingredient and user inventory item after explicit confirmation."""

        canonical_name = request.canonical_name
        if self._ingredients.get_by_canonical_name(canonical_name) is not None:
            raise IngredientConflictError("该食材已经是标准食材")
        if self._ingredients.find_by_alias(normalize_alias(canonical_name), "zh-CN"):
            raise IngredientConflictError("该名称已有标准食材使用")

        cleaned_aliases: list[str] = []
        seen = {normalize_alias(canonical_name)}
        for alias in request.aliases:
            normalized = normalize_alias(alias)
            if normalized in seen:
                continue
            if self._aliases.get_by_alias(normalized, "zh-CN") is not None:
                raise IngredientConflictError(f"别名「{alias}」已被使用")
            if self._ingredients.get_by_canonical_name(alias) is not None:
                raise IngredientConflictError(f"别名「{alias}」与已有食材重名")
            seen.add(normalized)
            cleaned_aliases.append(alias.strip())

        ingredient = self._ingredients.add(
            Ingredient(
                canonical_name=canonical_name,
                category=request.category,
                default_unit=request.default_unit,
            )
        )
        for alias in cleaned_aliases:
            self._session.add(
                IngredientAlias(
                    ingredient_id=ingredient.id,
                    alias=alias,
                    normalized_alias=normalize_alias(alias),
                    locale="zh-CN",
                )
            )
        self._session.flush()
        self._inventory.save_items(
            user,
            [
                InventoryItemInput(
                    ingredient_id=ingredient.id,
                    quantity=request.quantity,
                    unit=request.unit,
                    quantity_status=request.quantity_status,
                    expiry_date=request.expiry_date,
                )
            ],
        )
        self._seed_store.append(
            IngredientSeed(
                canonical_name=canonical_name,
                category=request.category,
                default_unit=request.default_unit,
                aliases=[IngredientAliasSeed(alias=alias) for alias in cleaned_aliases],
            )
        )
        return IngredientCreatedResponse(
            ingredient_id=ingredient.id,
            canonical_name=canonical_name,
            category=request.category,
            default_unit=request.default_unit,
            aliases=cleaned_aliases,
        )
