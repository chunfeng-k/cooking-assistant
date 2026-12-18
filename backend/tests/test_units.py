from decimal import Decimal

import pytest

from app.models.enums import Unit
from app.services.units import (
    IncompatibleUnitError,
    NormalizedQuantity,
    NormalizedUnit,
    UnitDimension,
    base_unit_for,
    convert_quantity,
    normalize_quantity,
    normalize_unit,
    to_base_quantity,
    unit_dimension,
)


def test_mass_and_volume_units_convert_with_decimal() -> None:
    assert convert_quantity(Decimal("2"), Unit.KILOGRAM, Unit.GRAM) == Decimal("2000")
    assert convert_quantity(Decimal("1500"), Unit.GRAM, Unit.KILOGRAM) == Decimal("1.5")
    assert convert_quantity(Decimal("2"), Unit.LITER, Unit.MILLILITER) == Decimal("2000")
    assert convert_quantity(Decimal("750"), Unit.MILLILITER, Unit.LITER) == Decimal("0.75")
    assert unit_dimension(Unit.KILOGRAM) is UnitDimension.MASS
    assert base_unit_for(Unit.LITER) is Unit.MILLILITER
    assert to_base_quantity(Decimal("1.5"), Unit.KILOGRAM) == Decimal("1500")


def test_cross_dimension_conversion_is_rejected() -> None:
    with pytest.raises(IncompatibleUnitError):
        convert_quantity(Decimal("1"), Unit.GRAM, Unit.MILLILITER)

    with pytest.raises(IncompatibleUnitError):
        convert_quantity(Decimal("1"), Unit.PIECE, Unit.GRAM)


def test_chinese_units_normalize_to_canonical_values() -> None:
    assert normalize_quantity(Decimal("2"), "斤") == NormalizedQuantity(
        quantity=Decimal("1000"),
        unit=Unit.GRAM,
    )
    assert normalize_quantity(Decimal("3"), "两") == NormalizedQuantity(
        quantity=Decimal("150"),
        unit=Unit.GRAM,
    )
    assert normalize_quantity(Decimal("500"), "克") == NormalizedQuantity(
        quantity=Decimal("500"),
        unit=Unit.GRAM,
    )
    assert normalize_quantity(Decimal("1.5"), "公斤") == NormalizedQuantity(
        quantity=Decimal("1.5"),
        unit=Unit.KILOGRAM,
    )
    assert normalize_quantity(Decimal("1"), "千克") == NormalizedQuantity(
        quantity=Decimal("1"),
        unit=Unit.KILOGRAM,
    )
    assert normalize_quantity(Decimal("250"), "毫升") == NormalizedQuantity(
        quantity=Decimal("250"),
        unit=Unit.MILLILITER,
    )
    assert normalize_quantity(Decimal("2"), "升") == NormalizedQuantity(
        quantity=Decimal("2"),
        unit=Unit.LITER,
    )
    assert normalize_unit("KG") == NormalizedUnit(unit=Unit.KILOGRAM, factor=Decimal("1"))


def test_count_aliases_require_piece_default_unit() -> None:
    assert normalize_quantity(
        Decimal("2"),
        "个",
        ingredient_default_unit=Unit.PIECE,
    ) == NormalizedQuantity(quantity=Decimal("2"), unit=Unit.PIECE)
    assert normalize_unit("只", ingredient_default_unit=Unit.PIECE) is not None
    assert normalize_unit("枚", ingredient_default_unit=Unit.GRAM) is None
    assert normalize_quantity(Decimal("2"), "个") is None


def test_ambiguous_units_are_not_guessed() -> None:
    for raw_unit in ("勺", "汤匙", "茶匙", "碗", "把", "适量", "少许"):
        assert normalize_unit(raw_unit) is None
        assert normalize_quantity(Decimal("1"), raw_unit) is None


def test_empty_or_unknown_units_return_none() -> None:
    assert normalize_unit("") is None
    assert normalize_unit("unknown") is None
    assert normalize_quantity(Decimal("1"), "bucket") is None
