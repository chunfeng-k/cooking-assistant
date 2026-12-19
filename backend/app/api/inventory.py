from uuid import UUID

from fastapi import APIRouter, Response, status

from app.api.deps import CurrentUser, SessionDep
from app.core.exceptions import ApiError
from app.models.user import UserInventory
from app.schemas.inventory import (
    InventoryBatchRequest,
    InventoryItemResponse,
    InventoryResponse,
    InventoryUpdateRequest,
    format_quantity,
)
from app.services.inventory import (
    InventoryItemNotFoundError,
    InventoryService,
    InventoryValidationError,
)

router = APIRouter(prefix="/api/v1", tags=["inventory"])


def _inventory_item_response(entity: UserInventory) -> InventoryItemResponse:
    return InventoryItemResponse(
        id=entity.id,
        ingredient_id=entity.ingredient_id,
        canonical_name=entity.ingredient.canonical_name,
        quantity=format_quantity(entity.quantity),
        unit=entity.unit,
        quantity_status=entity.quantity_status,
        expiry_date=entity.expiry_date,
        updated_at=entity.updated_at,
    )


def _validation_error(exc: InventoryValidationError) -> ApiError:
    return ApiError(
        code="VALIDATION_ERROR",
        message=exc.message,
        status_code=422,
        details=exc.details,
    )


def _not_found_error() -> ApiError:
    return ApiError(code="NOT_FOUND", message="库存项不存在", status_code=404)


@router.post("/inventory/items", response_model=InventoryResponse)
def save_inventory_items(
    payload: InventoryBatchRequest,
    current_user: CurrentUser,
    session: SessionDep,
) -> InventoryResponse:
    """Upsert explicitly confirmed inventory items as final quantities."""

    service = InventoryService(session)
    try:
        entities = service.save_items(current_user, payload.items)
    except InventoryValidationError as exc:
        raise _validation_error(exc) from exc

    response = InventoryResponse(items=[_inventory_item_response(entity) for entity in entities])
    session.commit()
    return response


@router.get("/inventory", response_model=InventoryResponse)
def list_inventory(
    current_user: CurrentUser,
    session: SessionDep,
) -> InventoryResponse:
    """List the current anonymous user's inventory."""

    entities = InventoryService(session).list_items(current_user)
    return InventoryResponse(items=[_inventory_item_response(entity) for entity in entities])


@router.patch("/inventory/items/{item_id}", response_model=InventoryItemResponse)
def update_inventory_item(
    item_id: UUID,
    payload: InventoryUpdateRequest,
    current_user: CurrentUser,
    session: SessionDep,
) -> InventoryItemResponse:
    """Update one inventory item owned by the current anonymous user."""

    service = InventoryService(session)
    try:
        entity = service.update_item(current_user, item_id, payload)
    except InventoryValidationError as exc:
        raise _validation_error(exc) from exc
    except InventoryItemNotFoundError as exc:
        raise _not_found_error() from exc

    response = _inventory_item_response(entity)
    session.commit()
    return response


@router.delete(
    "/inventory/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_inventory_item(
    item_id: UUID,
    current_user: CurrentUser,
    session: SessionDep,
) -> Response:
    """Delete one inventory item owned by the current anonymous user."""

    service = InventoryService(session)
    try:
        service.delete_item(current_user, item_id)
    except InventoryItemNotFoundError as exc:
        raise _not_found_error() from exc

    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
