from decimal import Decimal
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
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


def _ingredient(session: Session, label: str) -> Ingredient:
    return IngredientRepository(session).add(Ingredient(canonical_name=f"{label}-{uuid4().hex}"))


def _create_recipe(
    session: Session,
    name: str,
    requirements: list[tuple[Ingredient, IngredientRole, Decimal | None, Unit | None, str | None]],
    *,
    source_type: SourceType = SourceType.CURATED,
    verification_status: VerificationStatus = VerificationStatus.VERIFIED,
    servings: int | None = 2,
) -> Recipe:
    recipe = RecipeRepository(session).add(
        Recipe(
            name=name,
            source_type=source_type,
            verification_status=verification_status,
            extraction_status=ExtractionStatus.NOT_APPLICABLE,
            cooking_time_minutes=15,
            servings=servings,
        )
    )
    for ingredient, role, quantity, unit, amount_text in requirements:
        RecipeIngredientRepository(session).add(
            RecipeIngredient(
                recipe_id=recipe.id,
                ingredient_id=ingredient.id,
                role=role,
                quantity=quantity,
                unit=unit,
                amount_text=amount_text,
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


def test_create_shopping_list_scales_required_and_keeps_optional_as_suggestion(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "采购鸡胸肉")
    salt = _ingredient(db_session, "采购盐")
    scallion = _ingredient(db_session, "采购小葱")
    recipe = _create_recipe(
        db_session,
        f"采购测试菜-{uuid4().hex}",
        [
            (chicken, IngredientRole.REQUIRED, Decimal("300"), Unit.GRAM, None),
            (salt, IngredientRole.SEASONING, None, None, "适量"),
            (scallion, IngredientRole.OPTIONAL, Decimal("5"), Unit.GRAM, None),
        ],
    )
    headers = _authenticate(api_client)
    _save_inventory(
        api_client,
        headers,
        [_inventory_item(chicken, "100", "g")],
    )

    response = api_client.post(
        "/api/v1/shopping-lists",
        json={"recipe_id": str(recipe.id), "servings": 3},
        headers=headers,
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["id"]
    assert payload["recipe_id"] == str(recipe.id)
    assert payload["recipe_name"] == recipe.name
    assert payload["status"] == "active"
    assert payload["source_servings"] == 3
    assert payload["source_type"] == "curated"
    assert payload["verification_status"] == "verified"
    items = {item["ingredient_id"]: item for item in payload["items"]}
    assert items[str(chicken.id)]["required_quantity"] == "350"
    assert items[str(chicken.id)]["unit"] == "g"
    assert items[str(chicken.id)]["item_status"] == "to_buy"
    assert items[str(salt.id)]["required_quantity"] is None
    assert items[str(salt.id)]["amount_text"] == "适量"
    assert items[str(salt.id)]["item_status"] == "to_buy"
    assert str(scallion.id) not in items
    assert payload["optional_suggestions"] == [
        {
            "ingredient_id": str(scallion.id),
            "canonical_name": scallion.canonical_name,
            "status": "optional_missing",
        }
    ]


def test_shopping_list_snapshot_survives_recipe_update_and_deletion(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "快照鸡胸肉")
    scallion = _ingredient(db_session, "快照小葱")
    recipe = _create_recipe(
        db_session,
        f"快照测试菜-{uuid4().hex}",
        [
            (chicken, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM, None),
            (scallion, IngredientRole.OPTIONAL, Decimal("5"), Unit.GRAM, None),
        ],
    )
    recipe_name = recipe.name
    headers = _authenticate(api_client)
    created = api_client.post(
        "/api/v1/shopping-lists",
        json={"recipe_id": str(recipe.id), "servings": 2},
        headers=headers,
    )
    assert created.status_code == 201
    list_id = created.json()["id"]

    recipe_ingredients = RecipeRepository(db_session).get_with_ingredients(recipe.id)
    assert recipe_ingredients is not None
    required = next(
        item for item in recipe_ingredients.ingredients if item.ingredient_id == chicken.id
    )
    optional = next(
        item for item in recipe_ingredients.ingredients if item.ingredient_id == scallion.id
    )
    required.quantity = Decimal("200")
    db_session.delete(optional)
    db_session.flush()
    db_session.expire_all()

    after_update = api_client.get(f"/api/v1/shopping-lists/{list_id}", headers=headers)
    assert after_update.status_code == 200
    assert after_update.json()["items"][0]["required_quantity"] == "100"
    assert after_update.json()["optional_suggestions"][0]["canonical_name"] == (
        scallion.canonical_name
    )

    recipe_repository = RecipeRepository(db_session)
    loaded_recipe = recipe_repository.get_with_ingredients(recipe.id)
    assert loaded_recipe is not None
    recipe_repository.delete(loaded_recipe)
    db_session.expire_all()

    after_recipe_delete = api_client.get(
        f"/api/v1/shopping-lists/{list_id}",
        headers=headers,
    )
    assert after_recipe_delete.status_code == 200
    assert after_recipe_delete.json()["recipe_id"] is None
    assert after_recipe_delete.json()["recipe_name"] == recipe_name
    assert after_recipe_delete.json()["items"][0]["required_quantity"] == "100"


def test_create_is_idempotent_for_same_user_and_client_request_id(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "幂等鸡胸肉")
    recipe = _create_recipe(
        db_session,
        f"幂等测试菜-{uuid4().hex}",
        [(chicken, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM, None)],
    )
    headers = _authenticate(api_client)
    other_headers = _authenticate(api_client)
    client_request_id = str(uuid4())
    body = {
        "recipe_id": str(recipe.id),
        "servings": 2,
        "client_request_id": client_request_id,
    }

    first = api_client.post("/api/v1/shopping-lists", json=body, headers=headers)
    second = api_client.post("/api/v1/shopping-lists", json=body, headers=headers)
    other_user = api_client.post("/api/v1/shopping-lists", json=body, headers=other_headers)

    assert first.status_code == 201
    assert second.status_code == 201
    assert other_user.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert other_user.json()["id"] != first.json()["id"]
    lists = api_client.get("/api/v1/shopping-lists", headers=headers)
    assert lists.status_code == 200
    assert len(lists.json()["items"]) == 1


def test_list_summary_filters_and_item_purchase_update_do_not_touch_other_users(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "隔离鸡胸肉")
    recipe = _create_recipe(
        db_session,
        f"隔离测试菜-{uuid4().hex}",
        [(chicken, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM, None)],
    )
    headers = _authenticate(api_client)
    other_headers = _authenticate(api_client)
    created = api_client.post(
        "/api/v1/shopping-lists",
        json={"recipe_id": str(recipe.id), "servings": 2},
        headers=headers,
    )
    assert created.status_code == 201
    list_id = created.json()["id"]
    item_id = created.json()["items"][0]["id"]

    summaries = api_client.get("/api/v1/shopping-lists", headers=headers)
    assert summaries.status_code == 200
    assert summaries.json()["items"][0]["id"] == list_id
    assert summaries.json()["items"][0]["item_count"] == 1
    active = api_client.get("/api/v1/shopping-lists?status=active", headers=headers)
    completed = api_client.get("/api/v1/shopping-lists?status=completed", headers=headers)
    assert len(active.json()["items"]) == 1
    assert completed.json()["items"] == []

    other_detail = api_client.get(f"/api/v1/shopping-lists/{list_id}", headers=other_headers)
    other_patch = api_client.patch(
        f"/api/v1/shopping-lists/{list_id}/items/{item_id}",
        json={"purchased": True},
        headers=other_headers,
    )
    assert other_detail.status_code == 404
    assert other_patch.status_code == 404
    assert api_client.get("/api/v1/shopping-lists", headers=other_headers).json()["items"] == []

    patched = api_client.patch(
        f"/api/v1/shopping-lists/{list_id}/items/{item_id}",
        json={"purchased": True},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["purchased"] is True
    assert (
        api_client.get("/api/v1/shopping-lists", headers=headers).json()["items"][0]["item_count"]
        == 1
    )
    assert api_client.get("/api/v1/inventory", headers=headers).json()["items"] == []


def test_unverified_recipe_items_are_needs_confirmation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    chicken = _ingredient(db_session, "未审核鸡胸肉")
    recipe = _create_recipe(
        db_session,
        f"未审核采购菜-{uuid4().hex}",
        [(chicken, IngredientRole.REQUIRED, Decimal("100"), Unit.GRAM, None)],
        source_type=SourceType.LLM_GENERATED,
        verification_status=VerificationStatus.DRAFT,
    )
    headers = _authenticate(api_client)
    _save_inventory(api_client, headers, [_inventory_item(chicken, "500", "g")])

    response = api_client.post(
        "/api/v1/shopping-lists",
        json={"recipe_id": str(recipe.id), "servings": 2},
        headers=headers,
    )

    assert response.status_code == 201
    item = response.json()["items"][0]
    assert item["item_status"] == "needs_confirmation"
    assert item["reason"] == "recipe_unverified"
    assert item["required_quantity"] is None


def test_shopping_list_api_requires_auth_and_validates_input(
    api_client: TestClient,
) -> None:
    headers = _authenticate(api_client)
    missing = api_client.get(f"/api/v1/shopping-lists/{uuid4()}", headers=headers)
    unauthorized = api_client.get("/api/v1/shopping-lists")
    invalid_servings = api_client.post(
        "/api/v1/shopping-lists",
        json={"recipe_id": str(uuid4()), "servings": 0},
        headers=headers,
    )
    unknown_recipe = api_client.post(
        "/api/v1/shopping-lists",
        json={"recipe_id": str(uuid4()), "servings": 2},
        headers=headers,
    )

    assert missing.status_code == 404
    assert unauthorized.status_code == 401
    assert invalid_servings.status_code == 422
    assert unknown_recipe.status_code == 404
