from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    QuantityStatus,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.models.ingredient import Ingredient
from app.models.recipe import Recipe, RecipeIngredient
from app.repositories import (
    IngredientRepository,
    RecipeIngredientRepository,
    RecipeRepository,
)
from app.schemas.inventory import InventoryItemInput
from app.schemas.recipe_discovery import (
    RecipeCandidate,
    RecipeDiscoveryQuery,
    RecipeDiscoveryResult,
    RecipeSourceMetadata,
)
from app.schemas.video import (
    VideoResultKind,
    VideoSearchMode,
    VideoSearchResponse,
    VideoSearchResult,
)
from app.services.inventory import InventoryService
from app.services.sessions import SessionService
from app.services.video_search import VideoProviderUnavailableError
from app.tools import CookingToolError, CookingToolRegistry


class FakeDiscoveryService:
    def __init__(self, result: RecipeDiscoveryResult) -> None:
        self.result = result
        self.calls: list[RecipeDiscoveryQuery] = []

    def discover(self, request: RecipeDiscoveryQuery) -> RecipeDiscoveryResult:
        self.calls.append(request)
        return self.result


class FakeVideoService:
    def __init__(
        self,
        response: VideoSearchResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def search(self, query: str, limit: int) -> VideoSearchResponse:
        self.calls.append((query, limit))
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def _user(db_session: Session):
    return SessionService(db_session).create_anonymous_session().user


def _ingredient(db_session: Session, name: str | None = None) -> Ingredient:
    return IngredientRepository(db_session).add(
        Ingredient(canonical_name=name or f"测试工具食材-{uuid4().hex}")
    )


def _recipe(
    db_session: Session,
    ingredients: list[tuple[Ingredient, IngredientRole, Decimal | None, Unit | None]],
    *,
    name: str | None = None,
) -> Recipe:
    recipe = RecipeRepository(db_session).add(
        Recipe(
            name=name or f"A测试工具菜谱-{uuid4().hex}",
            source_type=SourceType.CURATED,
            verification_status=VerificationStatus.VERIFIED,
            extraction_status=ExtractionStatus.NOT_APPLICABLE,
            servings=2,
        )
    )
    for ingredient, role, quantity, unit in ingredients:
        RecipeIngredientRepository(db_session).add(
            RecipeIngredient(
                recipe_id=recipe.id,
                ingredient_id=ingredient.id,
                role=role,
                quantity=quantity,
                unit=unit,
            )
        )
    db_session.flush()
    return recipe


def _save_inventory(db_session: Session, user, ingredient: Ingredient, quantity: Decimal) -> None:
    InventoryService(db_session).save_items(
        user,
        [
            InventoryItemInput(
                ingredient_id=ingredient.id,
                quantity=quantity,
                unit=Unit.GRAM,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    )


def _registry(db_session: Session, user, **kwargs) -> CookingToolRegistry:
    return CookingToolRegistry(session=db_session, user=user, **kwargs)


def test_tool_registry_has_only_read_only_whitelisted_tools(db_session: Session) -> None:
    user = _user(db_session)
    registry = _registry(db_session, user)
    names = {tool.name for tool in registry.tool_definitions()}

    assert names == {
        "parse_ingredients",
        "get_inventory",
        "discover_recipes",
        "recommend_recipes",
        "get_recipe_details",
        "calculate_missing_ingredients",
        "search_cooking_videos",
    }
    assert "save_inventory" not in names
    assert "create_shopping_list" not in names
    video_definition = next(
        tool for tool in registry.tool_definitions() if tool.name == "search_cooking_videos"
    )
    assert "用户确认" in video_definition.description
    inventory_definition = next(
        tool for tool in registry.tool_definitions() if tool.name == "get_inventory"
    )
    assert "user_id" not in inventory_definition.parameters.get("properties", {})
    with pytest.raises(CookingToolError) as error:
        registry.execute("save_inventory", "{}")
    assert error.value.code == "TOOL_NOT_ALLOWED"


def test_parse_ingredients_tool_returns_candidates_without_writing_inventory(
    db_session: Session,
) -> None:
    user = _user(db_session)
    _ingredient(db_session, "测试香草")
    registry = _registry(db_session, user)

    result = registry.execute("parse_ingredients", '{"text":"测试香草2个"}')

    assert result.content["items"]
    assert InventoryService(db_session).list_items(user) == []
    assert result.untrusted is False


def test_get_inventory_tool_is_scoped_to_the_current_user(db_session: Session) -> None:
    first_user = _user(db_session)
    second_user = _user(db_session)
    ingredient = _ingredient(db_session)
    _save_inventory(db_session, first_user, ingredient, Decimal("150"))
    registry = _registry(db_session, first_user)

    result = registry.execute("get_inventory", "{}")

    assert result.content["items"][0]["canonical_name"] == ingredient.canonical_name
    assert result.content["items"][0]["quantity"] == "150"
    assert result.content["items"][0]["unit"] == "g"
    assert registry.execute("get_inventory", "{}").content["items"]
    other = _registry(db_session, second_user).execute("get_inventory", "{}")
    assert other.content == {"items": []}


def test_discover_recipes_tool_reuses_service_and_keeps_real_sources(
    db_session: Session,
) -> None:
    user = _user(db_session)
    candidate = RecipeCandidate(
        id=uuid4(),
        name="网页候选",
        source_type=SourceType.WEB_RETRIEVED,
        verification_status=VerificationStatus.DRAFT,
        source=RecipeSourceMetadata(
            reference="deepseek-search-api",
            url="https://example.com/recipe",
            title="网页标题",
            retrieved_at=datetime(2026, 12, 20, tzinfo=UTC),
            extraction_status=ExtractionStatus.EXTRACTED,
        ),
        warning="网页检索/待确认",
    )
    fake = FakeDiscoveryService(RecipeDiscoveryResult(candidates=[candidate], degraded=False))
    registry = _registry(db_session, user, discovery_service=fake)

    result = registry.execute("discover_recipes", '{"query":"糖醋排骨","limit":3}')

    assert fake.calls == [RecipeDiscoveryQuery(query="糖醋排骨", limit=3)]
    assert result.untrusted is True
    assert result.content["candidates"][0]["source_type"] == "web_retrieved"
    assert result.sources[0].url == "https://example.com/recipe"
    assert result.sources[0].verification_status is VerificationStatus.DRAFT
    assert result.sources[0].warning == "网页检索/待确认"


def test_recommendation_detail_and_match_tools_reuse_existing_services(
    db_session: Session,
) -> None:
    user = _user(db_session)
    ingredient = _ingredient(db_session)
    recipe = _recipe(
        db_session,
        [(ingredient, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
    )
    _save_inventory(db_session, user, ingredient, Decimal("150"))
    registry = _registry(db_session, user)

    recommendation = registry.execute("recommend_recipes", '{"limit":20}')
    assert any(item["id"] == str(recipe.id) for item in recommendation.content["items"])
    assert any(source.title == recipe.name for source in recommendation.sources)

    detail = registry.execute("get_recipe_details", f'{{"recipe_id":"{recipe.id}"}}')
    assert detail.content["name"] == recipe.name
    assert detail.content["ingredients"][0]["canonical_name"] == ingredient.canonical_name
    assert detail.sources[0].source_type == "curated"

    match = registry.execute(
        "calculate_missing_ingredients",
        f'{{"recipe_id":"{recipe.id}"}}',
    )
    assert match.content["match_status"] == "ready"
    assert match.content["missing_required_ingredients"] == []
    assert match.untrusted is False


def test_video_tool_maps_actual_provider_links_without_generating_urls(db_session: Session) -> None:
    user = _user(db_session)
    response = VideoSearchResponse(
        mode=VideoSearchMode.PROVIDER_RESULTS,
        provider="bilibili",
        items=[
            VideoSearchResult(
                result_kind=VideoResultKind.VIDEO,
                provider="bilibili",
                title="番茄炒蛋教程",
                url="https://www.bilibili.com/video/BV1test",
            ),
            VideoSearchResult(
                result_kind=VideoResultKind.SEARCH_PAGE,
                provider="bilibili",
                title="Bilibili 搜索",
                url="https://search.bilibili.com/all?keyword=test",
            ),
        ],
    )
    fake = FakeVideoService(response=response)
    registry = _registry(db_session, user, video_service=fake)

    result = registry.execute("search_cooking_videos", '{"query":"番茄炒蛋","limit":2}')

    assert fake.calls == [("番茄炒蛋", 2)]
    assert result.untrusted is True
    assert [source.source_type for source in result.sources] == [
        "bilibili",
        "bilibili_search_page",
    ]
    assert result.sources[0].url == "https://www.bilibili.com/video/BV1test"
    assert result.sources[1].warning == "平台搜索页，不是具体视频"


def test_tool_registry_reports_argument_and_provider_errors(db_session: Session) -> None:
    user = _user(db_session)
    registry = _registry(db_session, user)
    with pytest.raises(CookingToolError) as invalid_json:
        registry.execute("get_inventory", "{")
    assert invalid_json.value.code == "TOOL_ARGUMENT_ERROR"
    with pytest.raises(CookingToolError) as invalid_schema:
        registry.execute("recommend_recipes", '{"limit":21}')
    assert invalid_schema.value.code == "TOOL_ARGUMENT_ERROR"

    failing_video = FakeVideoService(error=VideoProviderUnavailableError("down"))
    video_registry = _registry(db_session, user, video_service=failing_video)
    with pytest.raises(CookingToolError) as unavailable:
        video_registry.execute("search_cooking_videos", '{"query":"番茄炒蛋"}')
    assert unavailable.value.code == "VIDEO_UNAVAILABLE"
