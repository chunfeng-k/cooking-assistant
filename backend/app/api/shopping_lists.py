from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, SessionDep
from app.core.exceptions import ApiError
from app.models.enums import ShoppingListStatus
from app.models.shopping_list import ShoppingList, ShoppingListItem
from app.schemas.inventory import format_quantity
from app.schemas.shopping_list import (
    OptionalSuggestionResponse,
    ShoppingListCreateRequest,
    ShoppingListItemResponse,
    ShoppingListItemUpdateRequest,
    ShoppingListListResponse,
    ShoppingListResponse,
    ShoppingListSummaryResponse,
)
from app.services.shopping_list import (
    ShoppingListItemNotFoundError,
    ShoppingListRecipeNotFoundError,
    ShoppingListService,
)

router = APIRouter(prefix="/api/v1", tags=["shopping-lists"])


def _item_response(item: ShoppingListItem) -> ShoppingListItemResponse:
    return ShoppingListItemResponse(
        id=item.id,
        ingredient_id=item.ingredient_id,
        canonical_name=item.ingredient.canonical_name,
        role=item.role,
        required_quantity=format_quantity(item.required_quantity),
        unit=item.unit,
        amount_text=item.amount_text,
        item_status=item.item_status,
        reason=item.reason,
        purchased=item.purchased,
    )


def _list_response(entity: ShoppingList) -> ShoppingListResponse:
    items = sorted(
        entity.items,
        key=lambda item: (item.ingredient.canonical_name, str(item.id)),
    )
    return ShoppingListResponse(
        id=entity.id,
        recipe_id=entity.recipe_id,
        recipe_name=entity.recipe_name_snapshot,
        status=entity.status,
        source_servings=entity.source_servings,
        source_type=entity.recipe_source_type,
        verification_status=entity.recipe_verification_status,
        items=[_item_response(item) for item in items],
        optional_suggestions=[
            OptionalSuggestionResponse.model_validate(suggestion)
            for suggestion in entity.optional_suggestions
        ],
    )


@router.post(
    "/shopping-lists",
    response_model=ShoppingListResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_shopping_list(
    payload: ShoppingListCreateRequest,
    current_user: CurrentUser,
    session: SessionDep,
) -> ShoppingListResponse:
    """Create a shopping-list snapshot after the user confirms the recipe and servings."""

    service = ShoppingListService(session)
    try:
        entity = service.create(current_user, payload)
    except ShoppingListRecipeNotFoundError as exc:
        raise ApiError(
            code="NOT_FOUND",
            message="菜谱不存在",
            status_code=404,
        ) from exc
    session.commit()
    return _list_response(entity)


@router.get("/shopping-lists", response_model=ShoppingListListResponse)
def list_shopping_lists(
    current_user: CurrentUser,
    session: SessionDep,
    status: ShoppingListStatus | None = None,
) -> ShoppingListListResponse:
    """List current-user shopping lists, optionally filtered by status."""

    entities = ShoppingListService(session).list_for_user(current_user, status)
    return ShoppingListListResponse(
        items=[
            ShoppingListSummaryResponse(
                id=entity.id,
                recipe_name=entity.recipe_name_snapshot,
                status=entity.status,
                source_servings=entity.source_servings,
                created_at=entity.created_at,
                item_count=len(entity.items),
            )
            for entity in entities
        ]
    )


@router.get("/shopping-lists/{list_id}", response_model=ShoppingListResponse)
def get_shopping_list(
    list_id: UUID,
    current_user: CurrentUser,
    session: SessionDep,
) -> ShoppingListResponse:
    """Return one current-user shopping list and its stored snapshot."""

    entity = ShoppingListService(session).get_for_user(current_user, list_id)
    if entity is None:
        raise ApiError(
            code="NOT_FOUND",
            message="采购清单不存在",
            status_code=404,
        )
    return _list_response(entity)


@router.patch(
    "/shopping-lists/{list_id}/items/{item_id}",
    response_model=ShoppingListItemResponse,
)
def update_shopping_list_item(
    list_id: UUID,
    item_id: UUID,
    payload: ShoppingListItemUpdateRequest,
    current_user: CurrentUser,
    session: SessionDep,
) -> ShoppingListItemResponse:
    """Update only the purchased flag of an item in the current user's list."""

    service = ShoppingListService(session)
    try:
        item = service.set_item_purchased(
            current_user,
            list_id,
            item_id,
            payload.purchased,
        )
    except ShoppingListItemNotFoundError as exc:
        raise ApiError(
            code="NOT_FOUND",
            message="清单项不存在",
            status_code=404,
        ) from exc
    session.commit()
    return _item_response(item)
