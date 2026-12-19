from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    SourceType,
    Unit,
)
from app.models.ingredient import Ingredient, IngredientAlias
from app.repositories import IngredientAliasRepository, IngredientRepository
from app.schemas.recipe_proposal import ProposedIngredient, RecipeProposal
from app.services.aliases import normalize_alias
from app.services.recipe_candidate_validation import RecipeCandidateValidator


def _authenticate(api_client: TestClient) -> dict[str, str]:
    response = api_client.post("/api/v1/sessions")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _ingredient_with_alias(session: Session, alias_text: str) -> Ingredient:
    ingredient = IngredientRepository(session).add(
        Ingredient(canonical_name=f"详情标准-{uuid4().hex}", default_unit=Unit.GRAM)
    )
    IngredientAliasRepository(session).add(
        IngredientAlias(
            ingredient_id=ingredient.id,
            alias=alias_text,
            normalized_alias=normalize_alias(alias_text),
            locale="zh-CN",
        )
    )
    return ingredient


def test_external_candidate_can_be_viewed_matched_and_used_for_a_shopping_list(
    api_client: TestClient,
    db_session: Session,
) -> None:
    alias_text = f"详情鸡肉-{uuid4().hex}"
    _ingredient_with_alias(db_session, alias_text)
    proposal = RecipeProposal(
        name=f"详情候选菜-{uuid4().hex}",
        servings=2,
        cooking_time_minutes=20,
        ingredients=[
            ProposedIngredient(
                name=alias_text,
                role=IngredientRole.REQUIRED,
                quantity=Decimal("100"),
                unit=Unit.GRAM,
            )
        ],
    )
    candidate = RecipeCandidateValidator(db_session).process(
        proposal,
        source_type=SourceType.WEB_RETRIEVED,
        source_reference="deepseek-search-api",
        source_url="https://example.com/recipe",
        source_title="详情候选菜谱",
        retrieved_at=datetime(2026, 12, 19, tzinfo=UTC),
        extraction_status=ExtractionStatus.EXTRACTED,
    )
    assert candidate.id is not None
    headers = _authenticate(api_client)

    detail = api_client.get(f"/api/v1/recipes/{candidate.id}", headers=headers)
    assert detail.status_code == 200
    detail_payload = detail.json()
    assert detail_payload["verification_status"] == "draft"
    assert detail_payload["source_type"] == "web_retrieved"
    assert detail_payload["source"]["url"] == "https://example.com/recipe"
    assert detail_payload["source"]["extraction_status"] == "extracted"
    assert detail_payload["reviewed_by"] is None
    assert detail_payload["reviewed_at"] is None
    assert detail_payload["ingredients"][0]["canonical_name"]

    match = api_client.get(f"/api/v1/recipes/{candidate.id}/match", headers=headers)
    assert match.status_code == 200
    assert match.json()["match_status"] in {"missing_required", "needs_confirmation"}

    shopping = api_client.post(
        "/api/v1/shopping-lists",
        json={"recipe_id": str(candidate.id), "servings": 2},
        headers=headers,
    )
    assert shopping.status_code == 201
    assert shopping.json()["items"][0]["item_status"] == "needs_confirmation"
    assert shopping.json()["items"][0]["reason"] == "recipe_unverified"


def test_recipe_detail_requires_auth_and_returns_404_for_missing_recipe(
    api_client: TestClient,
) -> None:
    headers = _authenticate(api_client)

    unauthorized = api_client.get(f"/api/v1/recipes/{uuid4()}")
    missing = api_client.get(f"/api/v1/recipes/{uuid4()}", headers=headers)

    assert unauthorized.status_code == 401
    assert missing.status_code == 404
