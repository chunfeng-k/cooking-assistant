from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.exc import IntegrityError

from app.api.deps import CurrentUser, SessionDep
from app.core.exceptions import ApiError
from app.schemas.ingredient import IngredientSearchResponse
from app.schemas.ingredient_creation import (
    ConfirmNewIngredientRequest,
    IngredientCreatedResponse,
)
from app.schemas.ingredient_parse import IngredientParseRequest, IngredientParseResult
from app.schemas.ingredient_substitution import (
    AdoptedSubstitutionResponse,
    AdoptSubstitutionRequest,
)
from app.services.ingredient_creation import (
    IngredientConflictError,
    IngredientCreationService,
)
from app.services.ingredient_parse_runtime import build_ingredient_parse_service
from app.services.ingredient_search import IngredientSearchService
from app.services.ingredient_seed_store import (
    ConfirmedIngredientSeedStore,
    ConfirmedIngredientSubstitutionSeedStore,
    IngredientSeedStoreError,
)
from app.services.ingredient_substitution_adoption import (
    IngredientSubstitutionAdoptionService,
    IngredientSubstitutionNotFoundError,
    IngredientSubstitutionUnavailableError,
)

router = APIRouter(prefix="/api/v1", tags=["ingredients"])


def get_confirmed_ingredient_seed_store() -> ConfirmedIngredientSeedStore:
    """Build the runtime confirmed-ingredient seed store."""

    return ConfirmedIngredientSeedStore()


ConfirmedIngredientSeedStoreDep = Annotated[
    ConfirmedIngredientSeedStore,
    Depends(get_confirmed_ingredient_seed_store),
]


def get_confirmed_ingredient_substitution_seed_store() -> ConfirmedIngredientSubstitutionSeedStore:
    """Build the runtime store for user-adopted substitution seeds."""

    return ConfirmedIngredientSubstitutionSeedStore()


ConfirmedIngredientSubstitutionSeedStoreDep = Annotated[
    ConfirmedIngredientSubstitutionSeedStore,
    Depends(get_confirmed_ingredient_substitution_seed_store),
]


@router.get("/ingredients", response_model=IngredientSearchResponse)
def search_ingredients(
    q: Annotated[str, Query(min_length=1, max_length=100)],
    _current_user: CurrentUser,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> IngredientSearchResponse:
    """Search standard ingredients by canonical name or alias."""

    if not q.strip():
        raise ApiError(
            code="VALIDATION_ERROR",
            message="食材查询词不能为空",
            status_code=422,
        )
    return IngredientSearchService(session).search(q, limit)


@router.post("/ingredients/parse", response_model=IngredientParseResult)
def parse_ingredients(
    request: IngredientParseRequest,
    _current_user: CurrentUser,
    session: SessionDep,
) -> IngredientParseResult:
    """Parse ingredient text into candidates without writing inventory."""

    return build_ingredient_parse_service(session).parse(request.text)


@router.post(
    "/ingredients/confirm",
    response_model=IngredientCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
def confirm_new_ingredient(
    payload: ConfirmNewIngredientRequest,
    current_user: CurrentUser,
    session: SessionDep,
    seed_store: ConfirmedIngredientSeedStoreDep,
) -> IngredientCreatedResponse:
    """Create a user-confirmed standard ingredient and save it to their inventory."""

    service = IngredientCreationService(session, seed_store=seed_store)
    try:
        result = service.confirm_new_ingredient(current_user, payload)
    except IngredientConflictError as exc:
        session.rollback()
        raise ApiError(
            code="CONFLICT",
            message=str(exc),
            status_code=409,
        ) from exc
    except IngredientSeedStoreError as exc:
        session.rollback()
        raise ApiError(
            code="INGREDIENT_SEED_UNAVAILABLE",
            message="无法更新确认种子库，食材未创建",
            status_code=503,
        ) from exc
    except IntegrityError as exc:
        session.rollback()
        raise ApiError(
            code="CONFLICT",
            message="食材或别名已存在，请重新解析后确认",
            status_code=409,
        ) from exc
    session.commit()
    return result


@router.post(
    "/ingredients/substitutions",
    response_model=AdoptedSubstitutionResponse,
    status_code=status.HTTP_201_CREATED,
)
def adopt_ingredient_substitution(
    payload: AdoptSubstitutionRequest,
    current_user: CurrentUser,
    session: SessionDep,
    seed_store: ConfirmedIngredientSubstitutionSeedStoreDep,
) -> AdoptedSubstitutionResponse:
    """Save an explicitly adopted substitution rule and use it in matching."""

    service = IngredientSubstitutionAdoptionService(session, seed_store=seed_store)
    try:
        result = service.adopt(current_user, payload)
    except IngredientSubstitutionNotFoundError as exc:
        session.rollback()
        raise ApiError(code="NOT_FOUND", message=str(exc), status_code=404) from exc
    except IngredientSubstitutionUnavailableError as exc:
        session.rollback()
        raise ApiError(
            code="VALIDATION_ERROR",
            message=str(exc),
            status_code=422,
            details=[{"field": "substitute_ingredient_id", "reason": str(exc)}],
        ) from exc
    except IngredientSeedStoreError as exc:
        session.rollback()
        raise ApiError(
            code="INGREDIENT_SEED_UNAVAILABLE",
            message="无法更新确认种子库，替代规则未保存",
            status_code=503,
        ) from exc
    except IntegrityError as exc:
        session.rollback()
        raise ApiError(
            code="CONFLICT",
            message="替代规则已存在或发生冲突，请刷新后重试",
            status_code=409,
        ) from exc
    session.commit()
    return result
