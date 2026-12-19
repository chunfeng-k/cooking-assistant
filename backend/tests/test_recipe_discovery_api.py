from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.recipes import get_recipe_discovery_service
from app.main import app
from app.models.enums import (
    ExtractionStatus,
    SourceType,
    VerificationStatus,
)
from app.models.recipe import Recipe
from app.repositories import RecipeRepository
from app.schemas.recipe_discovery import (
    RecipeCandidate,
    RecipeDiscoveryQuery,
    RecipeDiscoveryResult,
    RecipeSourceMetadata,
)


class FakeDiscoveryService:
    def __init__(self, result: RecipeDiscoveryResult) -> None:
        self.result = result
        self.calls: list[RecipeDiscoveryQuery] = []

    def discover(self, request: RecipeDiscoveryQuery) -> RecipeDiscoveryResult:
        self.calls.append(request)
        return self.result


def _authenticate(api_client: TestClient) -> dict[str, str]:
    response = api_client.post("/api/v1/sessions")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}


def test_discover_api_returns_curated_candidates_first(
    api_client: TestClient,
    db_session: Session,
) -> None:
    name = f"测试发现菜谱-{uuid4().hex}"
    recipe = RecipeRepository(db_session).add(
        Recipe(
            name=name,
            description="发现接口测试",
            source_type=SourceType.CURATED,
            verification_status=VerificationStatus.VERIFIED,
            extraction_status=ExtractionStatus.NOT_APPLICABLE,
            source_reference="测试种子",
        )
    )
    headers = _authenticate(api_client)

    response = api_client.post(
        "/api/v1/recipes/discover",
        json={"query": name, "limit": 5},
        headers=headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["degraded"] is False
    assert len(payload["candidates"]) == 1
    candidate = payload["candidates"][0]
    assert candidate["id"] == str(recipe.id)
    assert candidate["name"] == name
    assert candidate["source_type"] == "curated"
    assert candidate["verification_status"] == "verified"
    assert candidate["source"]["reference"] == "测试种子"
    assert candidate["pending_ingredients"] == []


def test_discover_api_returns_labeled_external_candidate_and_degradation(
    api_client: TestClient,
) -> None:
    fake_service = FakeDiscoveryService(
        RecipeDiscoveryResult(
            candidates=[
                RecipeCandidate(
                    id=None,
                    name="网页菜谱候选",
                    source_type=SourceType.WEB_RETRIEVED,
                    verification_status=VerificationStatus.DRAFT,
                    source=RecipeSourceMetadata(
                        reference="deepseek-search-api",
                        url="https://example.com/recipe",
                        title="网页标题",
                        retrieved_at=datetime(2026, 12, 19, tzinfo=UTC),
                        extraction_status=ExtractionStatus.PARTIAL,
                    ),
                    warning="未匹配标准食材：未知食材；候选未保存",
                    pending_ingredients=["未知食材"],
                )
            ],
            degraded=True,
            message="AI 生成菜谱暂不可用",
        )
    )
    app.dependency_overrides[get_recipe_discovery_service] = lambda: fake_service
    headers = _authenticate(api_client)

    response = api_client.post(
        "/api/v1/recipes/discover",
        json={"query": "测试发现", "limit": 3},
        headers=headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert fake_service.calls == [RecipeDiscoveryQuery(query="测试发现", limit=3)]
    assert payload["degraded"] is True
    assert payload["message"] == "AI 生成菜谱暂不可用"
    candidate = payload["candidates"][0]
    assert candidate["id"] is None
    assert candidate["source_type"] == "web_retrieved"
    assert candidate["verification_status"] == "draft"
    assert candidate["source"]["url"] == "https://example.com/recipe"
    assert candidate["pending_ingredients"] == ["未知食材"]


def test_discover_api_requires_auth_and_validates_query(api_client: TestClient) -> None:
    unauthorized = api_client.post(
        "/api/v1/recipes/discover",
        json={"query": "测试", "limit": 5},
    )
    headers = _authenticate(api_client)
    no_query = api_client.post(
        "/api/v1/recipes/discover",
        json={"query": "", "limit": 5},
        headers=headers,
    )
    bad_limit = api_client.post(
        "/api/v1/recipes/discover",
        json={"query": "测试", "limit": 11},
        headers=headers,
    )

    assert unauthorized.status_code == 401
    assert no_query.status_code == 422
    assert bad_limit.status_code == 422
