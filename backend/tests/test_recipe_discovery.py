from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.orm import Session

from app.models.enums import (
    ExtractionStatus,
    SourceType,
    VerificationStatus,
)
from app.models.recipe import Recipe
from app.repositories import RecipeRepository
from app.schemas.recipe_discovery import (
    RecipeDiscoveryQuery,
    RecipeDiscoveryResult,
)
from app.services.recipe_discovery import CuratedRecipeProvider


class FakeRecipeRepository:
    def __init__(self, recipes: list[Recipe]) -> None:
        self.recipes = recipes
        self.calls: list[tuple[str, int]] = []

    def search_curated(self, query: str, limit: int) -> list[Recipe]:
        self.calls.append((query, limit))
        return self.recipes[:limit]


def _recipe(
    name: str,
    *,
    source_type: SourceType = SourceType.CURATED,
    verification_status: VerificationStatus = VerificationStatus.VERIFIED,
    description: str | None = None,
    source_reference: str | None = "测试来源",
) -> Recipe:
    return Recipe(
        id=uuid4(),
        name=name,
        description=description,
        source_type=source_type,
        verification_status=verification_status,
        source_reference=source_reference,
        source_url="https://example.test/recipe"
        if source_type is SourceType.WEB_RETRIEVED
        else None,
        source_title=name if source_type is SourceType.WEB_RETRIEVED else None,
        retrieved_at=datetime(2026, 12, 19, tzinfo=UTC)
        if source_type is SourceType.WEB_RETRIEVED
        else None,
        extraction_status=ExtractionStatus.PARTIAL
        if source_type is SourceType.WEB_RETRIEVED
        else ExtractionStatus.NOT_APPLICABLE,
    )


def test_curated_provider_converts_candidates_with_source_metadata() -> None:
    recipe = _recipe(
        "番茄炒蛋",
        source_reference="种子菜谱-2026-12",
    )
    repository = FakeRecipeRepository([recipe])
    provider = CuratedRecipeProvider(repository)

    candidates = provider.discover("番茄", 5)

    assert repository.calls == [("番茄", 5)]
    assert provider.source_type is SourceType.CURATED
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.id == recipe.id
    assert candidate.name == "番茄炒蛋"
    assert candidate.source_type is SourceType.CURATED
    assert candidate.verification_status is VerificationStatus.VERIFIED
    assert candidate.source.reference == "种子菜谱-2026-12"
    assert candidate.source.url is None
    assert candidate.source.extraction_status is ExtractionStatus.NOT_APPLICABLE
    assert candidate.warning is None


def test_recipe_discovery_query_and_result_schemas() -> None:
    query = RecipeDiscoveryQuery(query="番茄", limit=5)
    result = RecipeDiscoveryResult()

    assert query.query == "番茄"
    assert query.limit == 5
    assert result.candidates == []
    assert result.degraded is False
    assert result.message is None


def test_curated_repository_search_filters_and_orders(db_session: Session) -> None:
    repository = RecipeRepository(db_session)
    first = repository.add(
        _recipe(
            "A 测试发现番茄炒蛋",
            description="家常菜",
            source_reference="种子A",
        )
    )
    second = repository.add(
        _recipe(
            "B 测试发现番茄汤",
            description="汤品",
            source_reference="种子B",
        )
    )
    repository.add(
        _recipe(
            "C 测试发现番茄炒蛋",
            source_type=SourceType.LLM_GENERATED,
            verification_status=VerificationStatus.DRAFT,
        )
    )
    repository.add(
        _recipe(
            "D 测试发现番茄炒蛋",
            verification_status=VerificationStatus.DRAFT,
        )
    )
    described = repository.add(
        _recipe(
            "E 测试发现其他菜",
            description="测试发现番茄口味",
            source_reference="种子E",
        )
    )

    matches = repository.search_curated("测试发现番茄", 10)

    assert [recipe.id for recipe in matches] == [first.id, second.id, described.id]
    assert all(
        recipe.source_type is SourceType.CURATED
        and recipe.verification_status is VerificationStatus.VERIFIED
        for recipe in matches
    )
    flavored = repository.search_curated("测试发现番茄口味", 10)
    assert [recipe.id for recipe in flavored] == [described.id]
