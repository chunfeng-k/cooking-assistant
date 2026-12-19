from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.ingredient import Ingredient
from app.repositories import IngredientRepository
from app.schemas.ingredient import IngredientSearchItem, IngredientSearchResponse
from app.services.aliases import normalize_alias


@dataclass(frozen=True, slots=True)
class _MatchedIngredient:
    rank: int
    item: IngredientSearchItem


class IngredientSearchService:
    """Read-only ingredient search over canonical names and aliases."""

    def __init__(self, session: Session) -> None:
        self._ingredients = IngredientRepository(session)

    def search(self, query: str, limit: int) -> IngredientSearchResponse:
        """Find ingredients whose canonical name or alias contains the query."""

        normalized_query = normalize_alias(query)
        matches: list[_MatchedIngredient] = []
        for ingredient in self._ingredients.list_with_aliases():
            match = _match_ingredient(ingredient, normalized_query)
            if match is not None:
                matches.append(match)

        matches.sort(
            key=lambda match: (
                match.rank,
                match.item.canonical_name,
                str(match.item.ingredient_id),
            )
        )
        return IngredientSearchResponse(items=[match.item for match in matches[:limit]])


def _match_ingredient(
    ingredient: Ingredient,
    normalized_query: str,
) -> _MatchedIngredient | None:
    canonical_name = normalize_alias(ingredient.canonical_name)
    best_rank: int | None = None
    matched_alias: str | None = None

    if canonical_name == normalized_query:
        best_rank = 0
    elif normalized_query in canonical_name:
        best_rank = 2

    candidate_aliases: list[tuple[int, str, str]] = []
    for alias in ingredient.aliases:
        normalized_alias = normalize_alias(alias.alias)
        if normalized_alias == normalized_query:
            candidate_aliases.append((1, normalized_alias, alias.alias))
        elif normalized_query in normalized_alias:
            candidate_aliases.append((3, normalized_alias, alias.alias))

    if candidate_aliases:
        rank, _normalized, alias_text = min(
            candidate_aliases,
            key=lambda candidate: (candidate[0], len(candidate[1]), candidate[2]),
        )
        if best_rank is None or rank < best_rank:
            best_rank = rank
            matched_alias = alias_text

    if best_rank is None:
        return None

    return _MatchedIngredient(
        rank=best_rank,
        item=IngredientSearchItem(
            ingredient_id=ingredient.id,
            canonical_name=ingredient.canonical_name,
            matched_alias=matched_alias,
            category=ingredient.category,
            default_unit=ingredient.default_unit,
        ),
    )
