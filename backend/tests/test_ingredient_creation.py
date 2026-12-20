from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.ingredients import get_confirmed_ingredient_seed_store
from app.main import app
from app.models.enums import QuantityStatus, Unit
from app.models.ingredient import IngredientAlias
from app.repositories import (
    IngredientAliasRepository,
    IngredientRepository,
)
from app.schemas.ingredient_creation import ConfirmNewIngredientRequest
from app.schemas.seeds import IngredientSeed
from app.seed import (
    CONFIRMED_INGREDIENTS_FILENAME,
    load_confirmed_ingredient_seeds,
    seed_ingredients,
)
from app.services.aliases import normalize_alias
from app.services.ingredient_creation import (
    IngredientConflictError,
    IngredientCreationService,
)
from app.services.ingredient_seed_store import ConfirmedIngredientSeedStore
from app.services.inventory import InventoryService
from app.services.sessions import SessionService

TEST_CANONICAL_NAME = "自动化测试腊肉"
TEST_ALIAS = "自动化测试腊猪肉"


def _store(tmp_path: Path) -> tuple[ConfirmedIngredientSeedStore, Path]:
    path = tmp_path / CONFIRMED_INGREDIENTS_FILENAME
    return ConfirmedIngredientSeedStore(path), path


def _request(
    *,
    canonical_name: str = TEST_CANONICAL_NAME,
    aliases: list[str] | None = None,
) -> ConfirmNewIngredientRequest:
    return ConfirmNewIngredientRequest(
        canonical_name=canonical_name,
        category="腌腊肉制品",
        default_unit=Unit.GRAM,
        aliases=aliases if aliases is not None else [TEST_ALIAS],
        quantity=Decimal("500"),
        unit=Unit.GRAM,
        quantity_status=QuantityStatus.KNOWN,
    )


def _authenticate(api_client: TestClient) -> tuple[dict[str, str], str]:
    response = api_client.post("/api/v1/sessions")
    assert response.status_code == 201
    token = response.json()["token"]
    return {"Authorization": f"Bearer {token}"}, token


def test_confirmed_ingredient_creates_catalog_alias_inventory_and_seed(
    db_session: Session,
    tmp_path: Path,
) -> None:
    user = SessionService(db_session).create_anonymous_session().user
    store, path = _store(tmp_path)

    result = IngredientCreationService(db_session, seed_store=store).confirm_new_ingredient(
        user,
        _request(),
    )

    ingredient = IngredientRepository(db_session).get_by_canonical_name(TEST_CANONICAL_NAME)
    assert ingredient is not None
    assert result.ingredient_id == ingredient.id
    assert result.aliases == [TEST_ALIAS]
    alias = IngredientAliasRepository(db_session).get_by_alias(
        normalize_alias(TEST_ALIAS),
        "zh-CN",
    )
    assert alias is not None
    assert alias.ingredient_id == ingredient.id
    inventory = InventoryService(db_session).list_items(user)
    assert len(inventory) == 1
    assert inventory[0].ingredient_id == ingredient.id
    assert inventory[0].quantity == Decimal("500")
    assert inventory[0].unit is Unit.GRAM
    persisted = load_confirmed_ingredient_seeds(path)
    assert [seed.canonical_name for seed in persisted] == [TEST_CANONICAL_NAME]
    assert persisted[0].default_unit is Unit.GRAM


def test_confirmed_ingredient_rejects_existing_canonical_and_alias_conflicts(
    db_session: Session,
    tmp_path: Path,
) -> None:
    user = SessionService(db_session).create_anonymous_session().user
    store, _ = _store(tmp_path)
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="自动化测试已有腊肉",
                category="腌腊肉制品",
                default_unit=Unit.GRAM,
            ),
            IngredientSeed(
                canonical_name="自动化测试猪肉",
                category="肉禽蛋",
                default_unit=Unit.GRAM,
                aliases=[],
            ),
        ],
    )
    service = IngredientCreationService(db_session, seed_store=store)

    with pytest.raises(IngredientConflictError):
        service.confirm_new_ingredient(
            user,
            _request(canonical_name="自动化测试已有腊肉"),
        )

    # A new canonical name must not steal another ingredient's existing alias.
    ingredient = IngredientRepository(db_session).get_by_canonical_name("自动化测试猪肉")
    assert ingredient is not None
    db_session.add(
        IngredientAlias(
            ingredient_id=ingredient.id,
            alias="自动化测试冲突腊肉",
            normalized_alias=normalize_alias("自动化测试冲突腊肉"),
            locale="zh-CN",
        )
    )
    db_session.flush()
    with pytest.raises(IngredientConflictError):
        service.confirm_new_ingredient(
            user,
            _request(
                canonical_name="自动化测试新腊肉",
                aliases=["自动化测试冲突腊肉"],
            ),
        )
    assert IngredientRepository(db_session).get_by_canonical_name("自动化测试新腊肉") is None


def test_confirm_api_creates_inventory_and_then_parse_recognizes_new_ingredient(
    api_client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    store, path = _store(tmp_path)
    app.dependency_overrides[get_confirmed_ingredient_seed_store] = lambda: store
    headers, _ = _authenticate(api_client)
    payload = {
        "canonical_name": TEST_CANONICAL_NAME,
        "category": "腌腊肉制品",
        "default_unit": "g",
        "aliases": [TEST_ALIAS],
        "quantity": "500",
        "unit": "g",
        "quantity_status": "known",
        "expiry_date": None,
    }

    created = api_client.post("/api/v1/ingredients/confirm", json=payload, headers=headers)
    assert created.status_code == 201
    ingredient_id = created.json()["ingredient_id"]
    assert created.json()["canonical_name"] == TEST_CANONICAL_NAME

    inventory = api_client.get("/api/v1/inventory", headers=headers)
    assert inventory.status_code == 200
    assert inventory.json()["items"][0]["ingredient_id"] == ingredient_id
    assert inventory.json()["items"][0]["quantity"] == "500"

    parsed = api_client.post(
        "/api/v1/ingredients/parse",
        json={"text": f"{TEST_CANONICAL_NAME}500克"},
        headers=headers,
    )
    assert parsed.status_code == 200
    assert parsed.json()["items"][0]["canonical_name"] == TEST_CANONICAL_NAME
    assert parsed.json()["items"][0]["status"] == "recognized"
    assert load_confirmed_ingredient_seeds(path)[0].canonical_name == TEST_CANONICAL_NAME

    duplicate = api_client.post("/api/v1/ingredients/confirm", json=payload, headers=headers)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "CONFLICT"


def test_confirm_api_requires_auth_and_valid_quantity_state(api_client: TestClient) -> None:
    unauthorized = api_client.post(
        "/api/v1/ingredients/confirm",
        json={
            "canonical_name": "自动化测试腊鱼",
            "quantity_status": "unknown",
            "aliases": [],
        },
    )
    assert unauthorized.status_code == 401

    headers, _ = _authenticate(api_client)
    invalid = api_client.post(
        "/api/v1/ingredients/confirm",
        json={
            "canonical_name": "自动化测试腊鱼",
            "quantity": "500",
            "quantity_status": "unknown",
            "aliases": [],
        },
        headers=headers,
    )
    assert invalid.status_code == 422
