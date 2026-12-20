from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.providers.ingredient_parse_llm import build_ingredient_parse_fallback
from app.providers.ingredient_research import build_ingredient_researcher
from app.services.ingredient_parsing import IngredientParseService


def build_ingredient_parse_service(
    session: Session,
    settings: Settings | None = None,
) -> IngredientParseService:
    """Build the parse service with optional LLM fallback and new-ingredient research."""

    resolved = settings or get_settings()
    return IngredientParseService(
        session,
        fallback=build_ingredient_parse_fallback(resolved),
        researcher=build_ingredient_researcher(resolved),
    )
