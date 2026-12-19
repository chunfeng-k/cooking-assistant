from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from app.models.enums import ExtractionStatus, SourceType
from app.models.recipe import Recipe
from app.schemas.recipe_discovery import (
    RecipeCandidate,
    RecipeDiscoveryQuery,
    RecipeDiscoveryResult,
    RecipeSourceMetadata,
)


class RecipeSourceUnavailableError(Exception):
    """Raised by one discovery source when it cannot produce candidates."""


class RecipeDiscoveryRepository(Protocol):
    """Repository operations needed by the internal curated recipe source."""

    def search_curated(self, query: str, limit: int) -> Sequence[Recipe]:
        """Return verified curated recipes matching the query."""


class RecipeCandidateProvider(Protocol):
    """One source of recipe discovery candidates."""

    source_type: SourceType

    def discover(self, query: str, limit: int) -> list[RecipeCandidate]:
        """Return candidate recipes from this source."""


class RecipeSourceStrategy(Protocol):
    """Ordered strategy that chooses sources and applies fallback."""

    def discover(self, request: RecipeDiscoveryQuery) -> RecipeDiscoveryResult:
        """Return candidates and source degradation information."""


class OrderedRecipeSourceStrategy:
    """Try configured sources in order and degrade explicitly on failures."""

    def __init__(self, providers: Sequence[RecipeCandidateProvider]) -> None:
        self._providers = tuple(providers)

    def discover(self, request: RecipeDiscoveryQuery) -> RecipeDiscoveryResult:
        """Return the first non-empty source or an explicit no-result/degraded result."""

        errors: list[str] = []
        for provider in self._providers:
            try:
                candidates = provider.discover(request.query, request.limit)
            except RecipeSourceUnavailableError as exc:
                errors.append(str(exc))
                continue
            if candidates:
                return RecipeDiscoveryResult(
                    candidates=candidates[: request.limit],
                    degraded=bool(errors),
                    message="；".join(errors) if errors else None,
                )
        if errors:
            return RecipeDiscoveryResult(
                degraded=True,
                message="；".join(errors),
            )
        return RecipeDiscoveryResult(degraded=False, message="未找到匹配的菜谱")


class RecipeDiscoveryService:
    """Application service for discovering recipes through an ordered source strategy."""

    def __init__(self, strategy: RecipeSourceStrategy) -> None:
        self._strategy = strategy

    def discover(self, request: RecipeDiscoveryQuery) -> RecipeDiscoveryResult:
        """Run the configured strategy for a discovery request."""

        return self._strategy.discover(request)


class CuratedRecipeProvider:
    """Discover already verified curated recipes without a session dependency."""

    source_type = SourceType.CURATED

    def __init__(self, repository: RecipeDiscoveryRepository) -> None:
        self._repository = repository

    def discover(self, query: str, limit: int) -> list[RecipeCandidate]:
        """Return verified curated candidates matching the query."""

        recipes = self._repository.search_curated(query, limit)
        return [_candidate_from_recipe(recipe) for recipe in recipes]


def _candidate_from_recipe(recipe: Recipe) -> RecipeCandidate:
    return RecipeCandidate(
        id=recipe.id,
        name=recipe.name,
        source_type=recipe.source_type,
        verification_status=recipe.verification_status,
        source=RecipeSourceMetadata(
            reference=recipe.source_reference,
            url=recipe.source_url,
            title=recipe.source_title,
            retrieved_at=recipe.retrieved_at,
            extraction_status=recipe.extraction_status or ExtractionStatus.NOT_APPLICABLE,
        ),
        warning=None,
    )
