from fastapi import APIRouter

from app.api.deps import CurrentUser, SessionDep
from app.schemas.ingredient_parse import IngredientParseRequest, IngredientParseResult
from app.services.ingredient_parsing import IngredientParseService

router = APIRouter(prefix="/api/v1", tags=["ingredients"])


@router.post("/ingredients/parse", response_model=IngredientParseResult)
def parse_ingredients(
    request: IngredientParseRequest,
    _current_user: CurrentUser,
    session: SessionDep,
) -> IngredientParseResult:
    """Parse ingredient text into candidates without writing inventory."""

    return IngredientParseService(session).parse(request.text)
