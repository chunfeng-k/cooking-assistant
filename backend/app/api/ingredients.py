from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, SessionDep
from app.core.config import get_settings
from app.core.exceptions import ApiError
from app.providers.ingredient_parse_llm import build_ingredient_parse_fallback
from app.schemas.ingredient import IngredientSearchResponse
from app.schemas.ingredient_parse import IngredientParseRequest, IngredientParseResult
from app.services.ingredient_parsing import IngredientParseService
from app.services.ingredient_search import IngredientSearchService

router = APIRouter(prefix="/api/v1", tags=["ingredients"])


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

    return IngredientParseService(
        session,
        fallback=build_ingredient_parse_fallback(get_settings()),
    ).parse(request.text)
