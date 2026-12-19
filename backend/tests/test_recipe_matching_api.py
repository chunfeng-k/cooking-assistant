from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.recipes import get_recipe_explainer
from app.main import app
from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.models.ingredient import Ingredient, IngredientSubstitution
from app.models.recipe import Recipe, RecipeIngredient
from app.repositories import (
    IngredientRepository,
    IngredientSubstitutionRepository,
    RecipeIngredientRepository,
    RecipeRepository,
)
from app.schemas.recipe_match import RecipeMatchSummary
from app.services.recipe_matching import RecipeExplanationResult


def _ingredient(session: Session, label: str) -> Ingredient:
    return IngredientRepository(session).add(Ingredient(canonical_name=f"{label}-{uuid4().hex}"))


def _create_recipe(
    session: Session,
    name: str,
    requirements: list[tuple[Ingredient, IngredientRole, Decimal | None, Unit | None]],
    *,
    source_type: SourceType = SourceType.CURATED,
    verification_status: VerificationStatus = VerificationStatus.VERIFIED,
    cooking_time_minutes: int | None = 15,
) -> Recipe:
    recipe = RecipeRepository(session).add(
        Recipe(
            name=name,
            source_type=source_type,
            verification_status=verification_status,
            extraction_status=ExtractionStatus.NOT_APPLICABLE,
            cooking_time_minutes=cooking_time_minutes,
            servings=2,
        )
    )
    for ingredient, role, quantity, unit in requirements:
        RecipeIngredientRepository(session).add(
            RecipeIngredient(
                recipe_id=recipe.id,
                ingredient_id=ingredient.id,
                role=role,
                quantity=quantity,
                unit=unit,
            )
        )
    session.flush()
    return recipe


def _authenticate(api_client: TestClient) -> dict[str, str]:
    response = api_client.post("/api/v1/sessions")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _save_inventory(
    api_client: TestClient,
    headers: dict[str, str],
    items: list[dict[str, object]],
) -> None:
    response = api_client.post(
        "/api/v1/inventory/items",
        json={"items": items},
        headers=headers,
    )
    assert response.status_code == 200


def _inventory_item(
    ingredient: Ingredient,
    quantity: str,
    unit: str,
) -> dict[str, object]:
    return {
        "ingredient_id": str(ingredient.id),
        "quantity": quantity,
        "unit": unit,
        "quantity_status": "known",
        "expiry_date": None,
    }


def test_recommend_api_only_returns_curated_verified_recipes(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "测试鸡胸肉")
    salt = _ingredient(db_session, "测试盐")
    recipe = _create_recipe(
        db_session,
        f"测试推荐-{uuid4().hex}",
        [
            (chicken, IngredientRole.REQUIRED, Decimal("300"), Unit.GRAM),
            (salt, IngredientRole.SEASONING, Decimal("3"), Unit.GRAM),
        ],
    )
    llm_recipe = _create_recipe(
        db_session,
        f"测试LLM候选-{uuid4().hex}",
        [(chicken, IngredientRole.REQUIRED, Decimal("300"), Unit.GRAM)],
        source_type=SourceType.LLM_GENERATED,
        verification_status=VerificationStatus.VERIFIED,
    )
    draft_recipe = _create_recipe(
        db_session,
        f"测试草稿-{uuid4().hex}",
        [(chicken, IngredientRole.REQUIRED, Decimal("300"), Unit.GRAM)],
        verification_status=VerificationStatus.DRAFT,
    )
    headers = _authenticate(api_client)
    _save_inventory(
        api_client,
        headers,
        [
            _inventory_item(chicken, "500", "g"),
            _inventory_item(salt, "5", "g"),
        ],
    )

    response = api_client.post(
        "/api/v1/recipes/recommend",
        json={"limit": 50},
        headers=headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["degraded"] is False
    items = payload["items"]
    by_id = {item["id"]: item for item in items}
    assert str(recipe.id) in by_id
    assert by_id[str(recipe.id)]["name"] == recipe.name
    assert by_id[str(recipe.id)]["source_type"] == "curated"
    assert by_id[str(recipe.id)]["verification_status"] == "verified"
    assert by_id[str(recipe.id)]["match_status"] == "ready"
    assert by_id[str(recipe.id)]["explanation"]
    assert str(llm_recipe.id) not in by_id
    assert str(draft_recipe.id) not in by_id
    assert all(
        item["source_type"] == "curated" and item["verification_status"] == "verified"
        for item in items
    )


def test_recommend_api_filters_by_cooking_time(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ingredient = _ingredient(db_session, "测试速度食材")
    fast = _create_recipe(
        db_session,
        f"测试快手菜-{uuid4().hex}",
        [(ingredient, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
        cooking_time_minutes=10,
    )
    slow = _create_recipe(
        db_session,
        f"测试慢菜-{uuid4().hex}",
        [(ingredient, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
        cooking_time_minutes=60,
    )
    unknown_time = _create_recipe(
        db_session,
        f"测试时间未知-{uuid4().hex}",
        [(ingredient, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
        cooking_time_minutes=None,
    )
    headers = _authenticate(api_client)

    response = api_client.post(
        "/api/v1/recipes/recommend",
        json={"limit": 50, "preferences": {"max_cooking_time_minutes": 30}},
        headers=headers,
    )

    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["items"]}
    assert str(fast.id) in ids
    assert str(slow.id) not in ids
    assert str(unknown_time.id) not in ids


def test_single_recipe_match_returns_missing_required_then_ready(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "测试单品鸡胸肉")
    recipe = _create_recipe(
        db_session,
        f"测试单品菜-{uuid4().hex}",
        [(chicken, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
    )
    headers = _authenticate(api_client)

    first = api_client.get(f"/api/v1/recipes/{recipe.id}/match", headers=headers)

    assert first.status_code == 200
    first_payload = first.json()
    assert first_payload["id"] == str(recipe.id)
    assert first_payload["name"] == recipe.name
    assert first_payload["match_status"] == "missing_required"
    assert first_payload["missing_required_ingredients"][0]["status"] == "missing"
    assert first_payload["degraded"] is False

    _save_inventory(
        api_client,
        headers,
        [_inventory_item(chicken, "150", "g")],
    )
    second = api_client.get(f"/api/v1/recipes/{recipe.id}/match", headers=headers)

    assert second.status_code == 200
    assert second.json()["match_status"] == "ready"
    assert second.json()["missing_required_ingredients"] == []


def test_match_api_requires_auth_returns_404_and_uses_current_user_inventory(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "测试隔离鸡胸肉")
    recipe = _create_recipe(
        db_session,
        f"测试隔离菜-{uuid4().hex}",
        [(chicken, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
    )

    unauthorized = api_client.get(f"/api/v1/recipes/{recipe.id}/match")
    assert unauthorized.status_code == 401
    missing = api_client.get(f"/api/v1/recipes/{uuid4()}/match", headers=_authenticate(api_client))
    assert missing.status_code == 404

    first_headers = _authenticate(api_client)
    second_headers = _authenticate(api_client)
    _save_inventory(
        api_client,
        first_headers,
        [_inventory_item(chicken, "150", "g")],
    )

    first_match = api_client.get(
        f"/api/v1/recipes/{recipe.id}/match",
        headers=first_headers,
    )
    second_match = api_client.get(
        f"/api/v1/recipes/{recipe.id}/match",
        headers=second_headers,
    )

    assert first_match.status_code == 200
    assert first_match.json()["match_status"] == "ready"
    assert second_match.status_code == 200
    assert second_match.json()["match_status"] == "missing_required"


def test_reviewed_substitution_is_reported_and_unreviewed_is_ignored(
    api_client: TestClient,
    db_session: Session,
) -> None:
    required = _ingredient(db_session, "测试替代主食材")
    reviewed_substitute = _ingredient(db_session, "测试替代食材")
    unreviewed_substitute = _ingredient(db_session, "测试未审核替代食材")
    recipe = _create_recipe(
        db_session,
        f"测试替代菜-{uuid4().hex}",
        [(required, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
    )
    substitutions = IngredientSubstitutionRepository(db_session)
    substitutions.add(
        IngredientSubstitution(
            ingredient_id=required.id,
            substitute_ingredient_id=reviewed_substitute.id,
            is_reviewed=True,
        )
    )
    substitutions.add(
        IngredientSubstitution(
            ingredient_id=required.id,
            substitute_ingredient_id=unreviewed_substitute.id,
            is_reviewed=False,
        )
    )
    headers = _authenticate(api_client)
    _save_inventory(
        api_client,
        headers,
        [
            _inventory_item(reviewed_substitute, "200", "g"),
            _inventory_item(unreviewed_substitute, "200", "g"),
        ],
    )

    response = api_client.get(f"/api/v1/recipes/{recipe.id}/match", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["match_status"] == "adaptable"
    assert payload["substitutable_ingredients"][0]["ingredient_id"] == str(required.id)
    substitutes = payload["substitutable_ingredients"][0]["substitutes"]
    assert [item["ingredient_id"] for item in substitutes] == [str(reviewed_substitute.id)]
    assert substitutes[0]["canonical_name"] == reviewed_substitute.canonical_name


def test_recommend_api_handles_empty_recipe_pool(
    api_client: TestClient,
    monkeypatch,
) -> None:
    headers = _authenticate(api_client)
    monkeypatch.setattr(
        RecipeRepository,
        "list_recommendable_with_ingredients",
        lambda self: [],
    )

    response = api_client.post(
        "/api/v1/recipes/recommend",
        json={"limit": 5},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == {"items": [], "degraded": False}


def test_recommend_api_validates_limit(api_client: TestClient) -> None:
    headers = _authenticate(api_client)

    response = api_client.post(
        "/api/v1/recipes/recommend",
        json={"limit": 0},
        headers=headers,
    )

    assert response.status_code == 422


class FakeRecipeExplainer:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[list[RecipeMatchSummary]] = []

    def explain(self, summaries):
        self.calls.append(list(summaries))
        if self.fail:
            return RecipeExplanationResult(explanations={}, degraded=True)
        return RecipeExplanationResult(
            explanations={summary.id: f"AI 解释：{summary.name}" for summary in summaries},
            degraded=False,
        )


def test_recommend_api_applies_llm_explanation_without_changing_match_facts(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ingredient = _ingredient(db_session, "测试解释食材")
    recipe = _create_recipe(
        db_session,
        f"测试解释菜-{uuid4().hex}",
        [(ingredient, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
    )
    headers = _authenticate(api_client)
    _save_inventory(
        api_client,
        headers,
        [_inventory_item(ingredient, "200", "g")],
    )
    baseline = api_client.post(
        "/api/v1/recipes/recommend",
        json={"limit": 50},
        headers=headers,
    )
    baseline_item = next(item for item in baseline.json()["items"] if item["id"] == str(recipe.id))

    explainer = FakeRecipeExplainer()
    app.dependency_overrides[get_recipe_explainer] = lambda: explainer
    response = api_client.post(
        "/api/v1/recipes/recommend",
        json={"limit": 50},
        headers=headers,
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["degraded"] is False
    item = next(item for item in payload["items"] if item["id"] == str(recipe.id))
    assert item["explanation"] == f"AI 解释：{recipe.name}"
    assert {key: value for key, value in item.items() if key != "explanation"} == {
        key: value for key, value in baseline_item.items() if key != "explanation"
    }
    assert explainer.calls
    assert all(summary.id for summary in explainer.calls[0])


def test_match_api_degrades_to_deterministic_explanation_when_llm_fails(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ingredient = _ingredient(db_session, "测试解释降级")
    recipe = _create_recipe(
        db_session,
        f"测试解释降级菜-{uuid4().hex}",
        [(ingredient, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM)],
    )
    headers = _authenticate(api_client)
    baseline = api_client.get(f"/api/v1/recipes/{recipe.id}/match", headers=headers)
    deterministic_explanation = baseline.json()["explanation"]

    explainer = FakeRecipeExplainer(fail=True)
    app.dependency_overrides[get_recipe_explainer] = lambda: explainer
    response = api_client.get(f"/api/v1/recipes/{recipe.id}/match", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["degraded"] is True
    assert payload["explanation"] == deterministic_explanation
    assert payload["match_status"] == "missing_required"
    assert payload["missing_required_ingredients"][0]["status"] == "missing"
    assert explainer.calls
