from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import Unit
from app.repositories import IngredientRepository
from app.schemas.seeds import IngredientAliasSeed, IngredientSeed
from app.seed import seed_ingredients
from app.services.ingredient_search import IngredientSearchService


def _seed_search_ingredients(db_session: Session) -> None:
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="测试番茄",
                category="蔬菜",
                default_unit=Unit.PIECE,
                aliases=[IngredientAliasSeed(alias="测试西红柿")],
            ),
            IngredientSeed(
                canonical_name="测试鸡蛋",
                category="蛋类",
                default_unit=Unit.PIECE,
            ),
            IngredientSeed(
                canonical_name="测试土豆",
                category="根茎",
                default_unit=Unit.PIECE,
            ),
        ],
    )


def test_search_supports_names_aliases_sorting_and_limit(db_session: Session) -> None:
    _seed_search_ingredients(db_session)
    service = IngredientSearchService(db_session)

    canonical = service.search("测试番茄", 10)
    assert len(canonical.items) == 1
    assert canonical.items[0].canonical_name == "测试番茄"
    assert canonical.items[0].matched_alias is None

    alias = service.search("测试西红柿", 10)
    assert len(alias.items) == 1
    assert alias.items[0].canonical_name == "测试番茄"
    assert alias.items[0].matched_alias == "测试西红柿"

    partial = service.search("测试", 2)
    assert len(partial.items) == 2
    assert [item.canonical_name for item in partial.items] == sorted(
        item.canonical_name for item in partial.items
    )


def test_search_does_not_create_missing_ingredients(db_session: Session) -> None:
    _seed_search_ingredients(db_session)
    service = IngredientSearchService(db_session)
    before = len(IngredientRepository(db_session).list(limit=1000))

    result = service.search("不存在的测试食材xyz", 10)

    assert result.items == []
    assert len(IngredientRepository(db_session).list(limit=1000)) == before


def test_ingredient_search_api_requires_auth_and_validates_params(
    api_client: TestClient,
    db_session: Session,
) -> None:
    _seed_search_ingredients(db_session)

    unauthorized = api_client.get("/api/v1/ingredients", params={"q": "测试"})
    assert unauthorized.status_code == 401

    session_response = api_client.post("/api/v1/sessions")
    token = session_response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = api_client.get(
        "/api/v1/ingredients",
        params={"q": "测试西红柿", "limit": 10},
        headers=headers,
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["items"][0]["canonical_name"] == "测试番茄"
    assert payload["items"][0]["matched_alias"] == "测试西红柿"
    assert payload["items"][0]["category"] == "蔬菜"
    assert payload["items"][0]["default_unit"] == "piece"

    invalid_limit = api_client.get(
        "/api/v1/ingredients",
        params={"q": "测试", "limit": 51},
        headers=headers,
    )
    assert invalid_limit.status_code == 422

    blank_query = api_client.get(
        "/api/v1/ingredients",
        params={"q": "   "},
        headers=headers,
    )
    assert blank_query.status_code == 422
    assert blank_query.json()["error"]["code"] == "VALIDATION_ERROR"
