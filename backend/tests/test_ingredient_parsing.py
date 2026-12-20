from __future__ import annotations

from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.enums import QuantityStatus, Unit
from app.repositories import UserInventoryRepository, UserRepository
from app.schemas.ingredient_parse import IngredientParseStatus
from app.schemas.seeds import IngredientAliasSeed, IngredientSeed
from app.seed import seed_ingredients
from app.services.aliases import normalize_alias
from app.services.ingredient_parsing import (
    DeterministicIngredientParser,
    IngredientLexicon,
    IngredientLexiconEntry,
)
from app.services.sessions import hash_session_token


def _entry(
    name: str, unit: Unit | None, ingredient_id: UUID | None = None
) -> IngredientLexiconEntry:
    return IngredientLexiconEntry(
        ingredient_id=ingredient_id or uuid4(),
        canonical_name=name,
        default_unit=unit,
    )


def _build_test_lexicon() -> tuple[IngredientLexicon, dict[str, UUID]]:
    egg = _entry("鸡蛋", Unit.PIECE)
    tomato = _entry("西红柿", Unit.PIECE)
    pork = _entry("猪肉", Unit.GRAM)
    pork_belly = _entry("五花肉", Unit.GRAM)
    salt = _entry("盐", Unit.GRAM)
    oil = _entry("食用油", Unit.MILLILITER)

    entries: dict[str, tuple[IngredientLexiconEntry, ...]] = {
        normalize_alias("鸡蛋"): (egg,),
        normalize_alias("土鸡蛋"): (egg,),
        normalize_alias("西红柿"): (tomato,),
        normalize_alias("番茄"): (tomato,),
        normalize_alias("猪肉"): (pork,),
        normalize_alias("瘦肉"): (pork,),
        normalize_alias("五花肉"): (pork_belly,),
        normalize_alias("盐"): (salt,),
        normalize_alias("食用油"): (oil,),
    }
    ids = {
        "egg": egg.ingredient_id,
        "tomato": tomato.ingredient_id,
        "pork": pork.ingredient_id,
        "pork_belly": pork_belly.ingredient_id,
        "salt": salt.ingredient_id,
        "oil": oil.ingredient_id,
    }
    return IngredientLexicon(entries=entries), ids


def test_parse_recognizes_known_items_quantities_and_aliases() -> None:
    lexicon, ids = _build_test_lexicon()
    result = DeterministicIngredientParser(lexicon).parse("鸡蛋2个、番茄3个、猪肉300克")

    assert result.needs_review is False
    assert result.message is None
    assert len(result.items) == 3

    egg, tomato, pork = result.items
    assert egg.name == "鸡蛋"
    assert egg.ingredient_id == ids["egg"]
    assert egg.canonical_name == "鸡蛋"
    assert egg.quantity == Decimal("2")
    assert egg.unit is Unit.PIECE
    assert egg.quantity_status is QuantityStatus.KNOWN
    assert egg.status is IngredientParseStatus.RECOGNIZED

    assert tomato.name == "番茄"
    assert tomato.ingredient_id == ids["tomato"]
    assert tomato.canonical_name == "西红柿"
    assert tomato.quantity == Decimal("3")
    assert tomato.unit is Unit.PIECE

    assert pork.quantity == Decimal("300")
    assert pork.unit is Unit.GRAM
    assert pork.amount_text is None


def test_parse_splits_concatenated_seasonings_without_separators() -> None:
    oil = _entry("食用油", Unit.MILLILITER)
    salt = _entry("盐", Unit.GRAM)
    vinegar = _entry("醋", Unit.MILLILITER)
    lexicon = IngredientLexicon(
        entries={
            normalize_alias("油"): (oil,),
            normalize_alias("食用油"): (oil,),
            normalize_alias("盐"): (salt,),
            normalize_alias("醋"): (vinegar,),
        }
    )

    result = DeterministicIngredientParser(lexicon).parse("油盐醋")

    assert [item.canonical_name for item in result.items] == ["食用油", "盐", "醋"]
    assert [item.raw_text for item in result.items] == ["油", "盐", "醋"]
    assert result.needs_review is False
    assert all(item.status is IngredientParseStatus.RECOGNIZED for item in result.items)


@pytest.mark.parametrize(
    ("text", "expected_quantity", "expected_unit", "expected_name"),
    [
        ("猪肉半斤", Decimal("250"), Unit.GRAM, "猪肉"),
        ("鸡蛋两个", Decimal("2"), Unit.PIECE, "鸡蛋"),
        ("五花肉1斤", Decimal("500"), Unit.GRAM, "五花肉"),
        ("食用油15ml", Decimal("15"), Unit.MILLILITER, "食用油"),
        ("鸡蛋2只", Decimal("2"), Unit.PIECE, "鸡蛋"),
        ("2个鸡蛋", Decimal("2"), Unit.PIECE, "鸡蛋"),
    ],
)
def test_parse_handles_chinese_units_and_numerals(
    text: str,
    expected_quantity: Decimal,
    expected_unit: Unit,
    expected_name: str,
) -> None:
    lexicon, _ = _build_test_lexicon()
    result = DeterministicIngredientParser(lexicon).parse(text)

    assert len(result.items) == 1
    item = result.items[0]
    assert item.name == expected_name
    assert item.quantity == expected_quantity
    assert item.unit is expected_unit
    assert item.status is IngredientParseStatus.RECOGNIZED
    assert item.quantity_status is QuantityStatus.KNOWN


def test_parse_marks_ranges_ambiguous_units_and_missing_units_for_review() -> None:
    lexicon, ids = _build_test_lexicon()
    result = DeterministicIngredientParser(lexicon).parse("鸡蛋2-3个、盐2勺、食用油15")

    assert result.needs_review is True
    assert result.message is not None
    assert len(result.items) == 3

    range_item, spoon_item, missing_unit_item = result.items
    assert range_item.ingredient_id == ids["egg"]
    assert range_item.quantity is None
    assert range_item.unit is Unit.PIECE
    assert range_item.amount_text == "2-3个"
    assert range_item.quantity_status is QuantityStatus.UNKNOWN
    assert range_item.status is IngredientParseStatus.NEEDS_REVIEW

    assert spoon_item.ingredient_id == ids["salt"]
    assert spoon_item.quantity is None
    assert spoon_item.unit is None
    assert spoon_item.amount_text == "2勺"
    assert spoon_item.quantity_status is QuantityStatus.UNKNOWN
    assert spoon_item.status is IngredientParseStatus.NEEDS_REVIEW

    assert missing_unit_item.ingredient_id == ids["oil"]
    assert missing_unit_item.quantity is None
    assert missing_unit_item.amount_text == "15"
    assert missing_unit_item.status is IngredientParseStatus.NEEDS_REVIEW


def test_parse_allows_qualitative_amounts_without_review() -> None:
    lexicon, _ = _build_test_lexicon()
    result = DeterministicIngredientParser(lexicon).parse("盐适量、食用油少许")

    assert result.needs_review is False
    assert [item.amount_text for item in result.items] == ["适量", "少许"]
    assert all(item.quantity is None for item in result.items)
    assert all(item.quantity_status is QuantityStatus.UNKNOWN for item in result.items)
    assert all(item.status is IngredientParseStatus.RECOGNIZED for item in result.items)


def test_parse_preserves_unknown_items() -> None:
    lexicon, _ = _build_test_lexicon()
    result = DeterministicIngredientParser(lexicon).parse("十三香、火龙果2个")

    assert result.needs_review is True
    assert len(result.items) == 2

    unknown_spice, unknown_fruit = result.items
    assert unknown_spice.name == "十三香"
    assert unknown_spice.ingredient_id is None
    assert unknown_spice.canonical_name is None
    assert unknown_spice.quantity is None
    assert unknown_spice.status is IngredientParseStatus.UNRECOGNIZED

    assert unknown_fruit.name == "火龙果"
    assert unknown_fruit.quantity is None
    assert unknown_fruit.amount_text == "2个"
    assert unknown_fruit.quantity_status is QuantityStatus.UNKNOWN
    assert unknown_fruit.status is IngredientParseStatus.UNRECOGNIZED


def test_parse_does_not_misparse_names_starting_with_numerals() -> None:
    lexicon, _ = _build_test_lexicon()
    parser = DeterministicIngredientParser(lexicon)

    bare_result = parser.parse("五花肉")
    assert bare_result.items[0].name == "五花肉"
    assert bare_result.items[0].quantity is None
    assert bare_result.items[0].status is IngredientParseStatus.RECOGNIZED

    quantity_result = parser.parse("五花肉300克")
    assert quantity_result.items[0].name == "五花肉"
    assert quantity_result.items[0].quantity == Decimal("300")
    assert quantity_result.items[0].status is IngredientParseStatus.RECOGNIZED

    unknown_result = parser.parse("三文鱼")
    assert unknown_result.items[0].name == "三文鱼"
    assert unknown_result.items[0].ingredient_id is None
    assert unknown_result.items[0].status is IngredientParseStatus.UNRECOGNIZED


def test_parse_handles_quantity_first_ranges() -> None:
    lexicon, _ = _build_test_lexicon()
    result = DeterministicIngredientParser(lexicon).parse("2-3个鸡蛋")

    item = result.items[0]
    assert item.name == "鸡蛋"
    assert item.quantity is None
    assert item.unit is Unit.PIECE
    assert item.amount_text == "2-3个"
    assert item.status is IngredientParseStatus.NEEDS_REVIEW


def test_parse_returns_candidates_for_ambiguous_names() -> None:
    first = _entry("西红柿", Unit.PIECE)
    second = _entry("番茄", Unit.PIECE)
    lexicon = IngredientLexicon(
        entries={
            normalize_alias("番茄"): tuple(
                sorted((first, second), key=lambda entry: entry.canonical_name)
            )
        }
    )

    result = DeterministicIngredientParser(lexicon).parse("番茄2个")

    item = result.items[0]
    assert item.ingredient_id is None
    assert item.canonical_name is None
    assert item.quantity == Decimal("2")
    assert item.unit is Unit.PIECE
    assert item.quantity_status is QuantityStatus.KNOWN
    assert item.status is IngredientParseStatus.NEEDS_REVIEW
    assert [candidate.canonical_name for candidate in item.candidates] == [
        "番茄",
        "西红柿",
    ]


def test_parse_endpoint_requires_auth_and_does_not_write_inventory(
    api_client: TestClient,
    db_session: Session,
) -> None:
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="测试鸡蛋",
                category="测试",
                default_unit=Unit.PIECE,
                aliases=[IngredientAliasSeed(alias="测试蛋")],
            ),
            IngredientSeed(
                canonical_name="测试番茄",
                category="测试",
                default_unit=Unit.PIECE,
                aliases=[IngredientAliasSeed(alias="测试西红柿")],
            ),
        ],
    )

    unauthorized = api_client.post(
        "/api/v1/ingredients/parse",
        json={"text": "测试蛋2个"},
    )
    assert unauthorized.status_code == 401

    session_response = api_client.post("/api/v1/sessions")
    token = session_response.json()["token"]
    response = api_client.post(
        "/api/v1/ingredients/parse",
        json={"text": "测试鸡蛋2个、测试西红柿3个"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["needs_review"] is False
    assert [item["canonical_name"] for item in payload["items"]] == [
        "测试鸡蛋",
        "测试番茄",
    ]
    assert payload["items"][0]["quantity"] == "2"
    assert payload["items"][0]["unit"] == "piece"

    user = UserRepository(db_session).get_by_token_hash(hash_session_token(token))
    assert user is not None
    assert UserInventoryRepository(db_session).list_by_user(user.id) == []
