from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

import pytest

from app.models.enums import QuantityStatus, Unit
from app.schemas.ingredient_parse import IngredientParseStatus
from app.seed import DEFAULT_SEEDS_DIR, load_ingredient_seeds
from app.services.aliases import normalize_alias
from app.services.ingredient_parsing import (
    DeterministicIngredientParser,
    IngredientLexicon,
    IngredientLexiconEntry,
)


@dataclass(frozen=True, slots=True)
class ExpectedItem:
    raw_text: str
    name: str
    canonical_name: str | None
    status: IngredientParseStatus
    quantity: Decimal | None
    unit: Unit | None
    quantity_status: QuantityStatus
    amount_text: str | None


def _seed_lexicon() -> IngredientLexicon:
    buckets: dict[str, dict[UUID, IngredientLexiconEntry]] = {}
    for seed in load_ingredient_seeds(DEFAULT_SEEDS_DIR / "ingredients.json"):
        ingredient_id = uuid5(
            NAMESPACE_URL,
            f"cooking-assistant-test-seed:{seed.canonical_name}",
        )
        entry = IngredientLexiconEntry(
            ingredient_id=ingredient_id,
            canonical_name=seed.canonical_name,
            default_unit=seed.default_unit,
        )
        for name in (seed.canonical_name, *(alias.alias for alias in seed.aliases)):
            buckets.setdefault(normalize_alias(name), {})[ingredient_id] = entry
    return IngredientLexicon(
        entries={
            key: tuple(sorted(bucket.values(), key=lambda entry: entry.canonical_name))
            for key, bucket in buckets.items()
        }
    )


def _expected(
    raw_text: str,
    name: str,
    canonical_name: str | None,
    status: IngredientParseStatus,
    *,
    quantity: Decimal | None = None,
    unit: Unit | None = None,
    quantity_status: QuantityStatus = QuantityStatus.UNKNOWN,
    amount_text: str | None = None,
) -> ExpectedItem:
    return ExpectedItem(
        raw_text=raw_text,
        name=name,
        canonical_name=canonical_name,
        status=status,
        quantity=quantity,
        unit=unit,
        quantity_status=quantity_status,
        amount_text=amount_text,
    )


_CASES: list[tuple[str, list[ExpectedItem]]] = [
    (
        "鸡蛋2个",
        [
            _expected(
                "鸡蛋2个",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("2"),
                unit=Unit.PIECE,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "两个鸡蛋",
        [
            _expected(
                "两个鸡蛋",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("2"),
                unit=Unit.PIECE,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "2个鸡蛋",
        [
            _expected(
                "2个鸡蛋",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("2"),
                unit=Unit.PIECE,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "番茄3个",
        [
            _expected(
                "番茄3个",
                "番茄",
                "西红柿",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("3"),
                unit=Unit.PIECE,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "西红柿3个",
        [
            _expected(
                "西红柿3个",
                "西红柿",
                "西红柿",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("3"),
                unit=Unit.PIECE,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "五花肉",
        [
            _expected(
                "五花肉",
                "五花肉",
                "五花肉",
                IngredientParseStatus.RECOGNIZED,
            )
        ],
    ),
    (
        "五花肉300克",
        [
            _expected(
                "五花肉300克",
                "五花肉",
                "五花肉",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("300"),
                unit=Unit.GRAM,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "猪肉半斤",
        [
            _expected(
                "猪肉半斤",
                "猪肉",
                "猪肉",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("250"),
                unit=Unit.GRAM,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "猪肉1斤",
        [
            _expected(
                "猪肉1斤",
                "猪肉",
                "猪肉",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("500"),
                unit=Unit.GRAM,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "食用油15ml",
        [
            _expected(
                "食用油15ml",
                "食用油",
                "食用油",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("15"),
                unit=Unit.MILLILITER,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "鸡蛋2只",
        [
            _expected(
                "鸡蛋2只",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.RECOGNIZED,
                quantity=Decimal("2"),
                unit=Unit.PIECE,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "盐适量",
        [
            _expected(
                "盐适量",
                "盐",
                "盐",
                IngredientParseStatus.RECOGNIZED,
                amount_text="适量",
            )
        ],
    ),
    (
        "食用油少许",
        [
            _expected(
                "食用油少许",
                "食用油",
                "食用油",
                IngredientParseStatus.RECOGNIZED,
                amount_text="少许",
            )
        ],
    ),
    (
        "鸡蛋2-3个",
        [
            _expected(
                "鸡蛋2-3个",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.NEEDS_REVIEW,
                unit=Unit.PIECE,
                amount_text="2-3个",
            )
        ],
    ),
    (
        "2-3个鸡蛋",
        [
            _expected(
                "2-3个鸡蛋",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.NEEDS_REVIEW,
                unit=Unit.PIECE,
                amount_text="2-3个",
            )
        ],
    ),
    (
        "鸡蛋2勺",
        [
            _expected(
                "鸡蛋2勺",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.NEEDS_REVIEW,
                amount_text="2勺",
            )
        ],
    ),
    (
        "鸡蛋2把",
        [
            _expected(
                "鸡蛋2把",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.NEEDS_REVIEW,
                amount_text="2把",
            )
        ],
    ),
    (
        "鸡蛋2",
        [
            _expected(
                "鸡蛋2",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.NEEDS_REVIEW,
                amount_text="2",
            )
        ],
    ),
    (
        "十三香",
        [
            _expected(
                "十三香",
                "十三香",
                None,
                IngredientParseStatus.UNRECOGNIZED,
            )
        ],
    ),
    (
        "火龙果2个",
        [
            _expected(
                "火龙果2个",
                "火龙果",
                None,
                IngredientParseStatus.UNRECOGNIZED,
                amount_text="2个",
            )
        ],
    ),
    (
        "不存在的食材300克",
        [
            _expected(
                "不存在的食材300克",
                "不存在的食材",
                None,
                IngredientParseStatus.UNRECOGNIZED,
                quantity=Decimal("300"),
                unit=Unit.GRAM,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    ),
    (
        "鸡蛋、十三香、盐适量",
        [
            _expected(
                "鸡蛋",
                "鸡蛋",
                "鸡蛋",
                IngredientParseStatus.RECOGNIZED,
            ),
            _expected(
                "十三香",
                "十三香",
                None,
                IngredientParseStatus.UNRECOGNIZED,
            ),
            _expected(
                "盐适量",
                "盐",
                "盐",
                IngredientParseStatus.RECOGNIZED,
                amount_text="适量",
            ),
        ],
    ),
]


@pytest.mark.parametrize(("text", "expected_items"), _CASES)
def test_preset_ingredient_inputs(
    text: str,
    expected_items: list[ExpectedItem],
) -> None:
    result = DeterministicIngredientParser(_seed_lexicon()).parse(text)

    assert len(result.items) == len(expected_items)
    assert result.needs_review is any(
        item.status is not IngredientParseStatus.RECOGNIZED for item in expected_items
    )
    for item, expected in zip(result.items, expected_items, strict=True):
        assert item.raw_text == expected.raw_text
        assert item.name == expected.name
        assert item.canonical_name == expected.canonical_name
        assert item.status is expected.status
        assert item.quantity == expected.quantity
        assert item.unit is expected.unit
        assert item.quantity_status is expected.quantity_status
        assert item.amount_text == expected.amount_text


def test_seed_alias_maps_to_same_standard_ingredient() -> None:
    parser = DeterministicIngredientParser(_seed_lexicon())

    canonical_item = parser.parse("西红柿3个").items[0]
    alias_item = parser.parse("番茄3个").items[0]

    assert alias_item.canonical_name == "西红柿"
    assert alias_item.ingredient_id == canonical_item.ingredient_id


def test_ambiguous_alias_preserves_all_candidates() -> None:
    # The shared seed catalog is intentionally free of ambiguous names; this
    # synthetic dictionary exercises the parser's no-guess behavior.
    first = IngredientLexiconEntry(
        ingredient_id=uuid5(NAMESPACE_URL, "ambiguity:one"),
        canonical_name="测试食材甲",
        default_unit=Unit.PIECE,
    )
    second = IngredientLexiconEntry(
        ingredient_id=uuid5(NAMESPACE_URL, "ambiguity:two"),
        canonical_name="测试食材乙",
        default_unit=Unit.PIECE,
    )
    ambiguous_lexicon = IngredientLexicon(
        entries={
            normalize_alias("测试歧义食材"): tuple(
                sorted((first, second), key=lambda entry: entry.canonical_name)
            )
        }
    )

    result = DeterministicIngredientParser(ambiguous_lexicon).parse("测试歧义食材2个")

    item = result.items[0]
    assert item.status is IngredientParseStatus.NEEDS_REVIEW
    assert item.ingredient_id is None
    assert [candidate.canonical_name for candidate in item.candidates] == sorted(
        ["测试食材甲", "测试食材乙"]
    )
    assert result.needs_review is True


def test_parse_rejects_unknown_units_without_guessing() -> None:
    parser = DeterministicIngredientParser(_seed_lexicon())

    item = parser.parse("鸡蛋2xyz").items[0]

    assert item.status is IngredientParseStatus.UNRECOGNIZED
    assert item.quantity is None
    assert item.quantity_status is QuantityStatus.UNKNOWN
    assert item.raw_text == "鸡蛋2xyz"
