from datetime import UTC, datetime, timedelta
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import Unit
from app.models.user import User
from app.repositories import IngredientRepository, UserInventoryRepository, UserRepository
from app.schemas.seeds import IngredientSeed
from app.seed import seed_ingredients
from app.services.sessions import SessionService, hash_session_token


def _seed_inventory_ingredients(db_session: Session) -> dict[str, UUID]:
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="测试鸡蛋",
                category="蛋类",
                default_unit=Unit.PIECE,
            ),
            IngredientSeed(
                canonical_name="测试番茄",
                category="蔬菜",
                default_unit=Unit.PIECE,
            ),
        ],
    )
    repository = IngredientRepository(db_session)
    eggs = repository.get_by_canonical_name("测试鸡蛋")
    tomato = repository.get_by_canonical_name("测试番茄")
    assert eggs is not None
    assert tomato is not None
    return {"eggs": eggs.id, "tomato": tomato.id}


def _authenticate(api_client: TestClient) -> tuple[dict[str, str], str]:
    response = api_client.post("/api/v1/sessions")
    assert response.status_code == 201
    token = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}, token


def test_inventory_save_upserts_and_lists(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ids = _seed_inventory_ingredients(db_session)
    headers, token = _authenticate(api_client)

    first = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                    "expiry_date": "2026-12-25",
                },
                {
                    "ingredient_id": str(ids["tomato"]),
                    "quantity": None,
                    "unit": "piece",
                    "quantity_status": "unknown",
                },
            ]
        },
    )
    assert first.status_code == 200
    first_items = first.json()["items"]
    assert [item["canonical_name"] for item in first_items] == [
        "测试鸡蛋",
        "测试番茄",
    ]
    assert first_items[0]["quantity"] == "2"
    assert first_items[0]["expiry_date"] == "2026-12-25"
    assert first_items[1]["quantity"] is None
    assert first_items[1]["quantity_status"] == "unknown"

    second = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "4",
                    "unit": "piece",
                    "quantity_status": "known",
                },
                {
                    "ingredient_id": str(ids["tomato"]),
                    "quantity": None,
                    "unit": None,
                    "quantity_status": "unknown",
                },
            ]
        },
    )
    assert second.status_code == 200
    assert second.json()["items"][0]["quantity"] == "4"
    assert second.json()["items"][0]["expiry_date"] == "2026-12-25"

    listed = api_client.get("/api/v1/inventory", headers=headers)
    assert listed.status_code == 200
    by_name = {item["canonical_name"]: item for item in listed.json()["items"]}
    assert by_name["测试鸡蛋"]["quantity"] == "4"
    assert by_name["测试番茄"]["quantity_status"] == "unknown"

    user = UserRepository(db_session).get_by_token_hash(hash_session_token(token))
    assert user is not None
    assert len(UserInventoryRepository(db_session).list_by_user(user.id)) == 2


def test_inventory_save_validates_and_rolls_back_batch(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ids = _seed_inventory_ingredients(db_session)
    headers, token = _authenticate(api_client)
    user = UserRepository(db_session).get_by_token_hash(hash_session_token(token))
    assert user is not None

    missing_unit = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": None,
                    "quantity_status": "known",
                }
            ]
        },
    )
    assert missing_unit.status_code == 422

    unknown_with_quantity = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": None,
                    "quantity_status": "unknown",
                }
            ]
        },
    )
    assert unknown_with_quantity.status_code == 422

    duplicate = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                },
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "3",
                    "unit": "piece",
                    "quantity_status": "known",
                },
            ]
        },
    )
    assert duplicate.status_code == 422

    unknown_ingredient = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                },
                {
                    "ingredient_id": "00000000-0000-0000-0000-000000000001",
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                },
            ]
        },
    )
    assert unknown_ingredient.status_code == 422
    assert unknown_ingredient.json()["error"]["code"] == "VALIDATION_ERROR"
    assert unknown_ingredient.json()["error"]["details"][0]["field"] == "items[1].ingredient_id"
    assert UserInventoryRepository(db_session).list_by_user(user.id) == []


def test_inventory_patch_preserves_quantity_state_and_expiry_semantics(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ids = _seed_inventory_ingredients(db_session)
    headers, _ = _authenticate(api_client)

    created = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                }
            ]
        },
    )
    assert created.status_code == 200
    item_id = created.json()["items"][0]["id"]

    updated = api_client.patch(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers,
        json={
            "quantity": "3",
            "unit": "piece",
            "quantity_status": "known",
            "expiry_date": "2026-12-25",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["quantity"] == "3"
    assert updated.json()["expiry_date"] == "2026-12-25"

    cleared = api_client.patch(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers,
        json={"expiry_date": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["quantity"] == "3"
    assert cleared.json()["expiry_date"] is None

    unknown = api_client.patch(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers,
        json={
            "quantity": None,
            "unit": "piece",
            "quantity_status": "unknown",
        },
    )
    assert unknown.status_code == 200
    assert unknown.json()["quantity"] is None
    assert unknown.json()["unit"] == "piece"
    assert unknown.json()["quantity_status"] == "unknown"

    partial = api_client.patch(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers,
        json={"quantity": "5"},
    )
    assert partial.status_code == 422

    empty = api_client.patch(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers,
        json={},
    )
    assert empty.status_code == 422


def test_inventory_requires_valid_session(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ids = _seed_inventory_ingredients(db_session)

    missing = api_client.get("/api/v1/inventory")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "UNAUTHORIZED"

    invalid = api_client.get(
        "/api/v1/inventory",
        headers={"Authorization": "Bearer invalid-session-token"},
    )
    assert invalid.status_code == 401

    issued = SessionService(db_session).create_anonymous_session()
    issued.user.last_active_at = datetime.now(UTC) - timedelta(days=issued.idle_timeout_days + 1)
    db_session.flush()
    expired = api_client.get(
        "/api/v1/inventory",
        headers={"Authorization": f"Bearer {issued.token}"},
    )
    assert expired.status_code == 401

    missing_write = api_client.post(
        "/api/v1/inventory/items",
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                }
            ]
        },
    )
    assert missing_write.status_code == 401


def test_deleting_session_cascades_inventory_and_invalidates_token(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ids = _seed_inventory_ingredients(db_session)
    headers, token = _authenticate(api_client)
    user = UserRepository(db_session).get_by_token_hash(hash_session_token(token))
    assert user is not None
    user_id = user.id

    created = api_client.post(
        "/api/v1/inventory/items",
        headers=headers,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                }
            ]
        },
    )
    assert created.status_code == 200

    deleted = api_client.delete("/api/v1/sessions/current", headers=headers)
    assert deleted.status_code == 204

    assert UserRepository(db_session).get_by_token_hash(hash_session_token(token)) is None
    assert db_session.get(User, user_id) is None
    assert UserInventoryRepository(db_session).list_by_user(user_id) == []

    stale = api_client.get("/api/v1/inventory", headers=headers)
    assert stale.status_code == 401

    new_headers, _ = _authenticate(api_client)
    reset = api_client.get("/api/v1/inventory", headers=new_headers)
    assert reset.status_code == 200
    assert reset.json()["items"] == []


def test_inventory_delete_and_cross_user_isolation(
    api_client: TestClient,
    db_session: Session,
) -> None:
    ids = _seed_inventory_ingredients(db_session)
    headers_a, _ = _authenticate(api_client)
    headers_b, _ = _authenticate(api_client)

    created = api_client.post(
        "/api/v1/inventory/items",
        headers=headers_a,
        json={
            "items": [
                {
                    "ingredient_id": str(ids["eggs"]),
                    "quantity": "2",
                    "unit": "piece",
                    "quantity_status": "known",
                }
            ]
        },
    )
    assert created.status_code == 200
    item_id = created.json()["items"][0]["id"]

    other_list = api_client.get("/api/v1/inventory", headers=headers_b)
    assert other_list.status_code == 200
    assert other_list.json()["items"] == []

    other_patch = api_client.patch(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers_b,
        json={"expiry_date": "2026-12-25"},
    )
    assert other_patch.status_code == 404
    assert other_patch.json()["error"]["code"] == "NOT_FOUND"

    other_delete = api_client.delete(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers_b,
    )
    assert other_delete.status_code == 404

    own_delete = api_client.delete(
        f"/api/v1/inventory/items/{item_id}",
        headers=headers_a,
    )
    assert own_delete.status_code == 204

    empty = api_client.get("/api/v1/inventory", headers=headers_a)
    assert empty.status_code == 200
    assert empty.json()["items"] == []
