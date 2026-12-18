from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from app.models.enums import Unit


class UnitDimension(StrEnum):
    """Physical dimensions supported by V1 unit conversion."""

    MASS = "mass"
    VOLUME = "volume"
    COUNT = "count"
    UNKNOWN = "unknown"


class IncompatibleUnitError(ValueError):
    """Raised when two units belong to different dimensions."""


_UNIT_DIMENSIONS: dict[Unit, UnitDimension] = {
    Unit.GRAM: UnitDimension.MASS,
    Unit.KILOGRAM: UnitDimension.MASS,
    Unit.MILLILITER: UnitDimension.VOLUME,
    Unit.LITER: UnitDimension.VOLUME,
    Unit.PIECE: UnitDimension.COUNT,
}

_TO_BASE_FACTORS: dict[Unit, Decimal] = {
    Unit.GRAM: Decimal("1"),
    Unit.KILOGRAM: Decimal("1000"),
    Unit.MILLILITER: Decimal("1"),
    Unit.LITER: Decimal("1000"),
    Unit.PIECE: Decimal("1"),
}

_BASE_UNITS: dict[UnitDimension, Unit] = {
    UnitDimension.MASS: Unit.GRAM,
    UnitDimension.VOLUME: Unit.MILLILITER,
    UnitDimension.COUNT: Unit.PIECE,
}

# Units that have an unambiguous conversion to a canonical unit.
_CHINESE_UNIT_FACTORS: dict[str, tuple[Unit, Decimal]] = {
    "克": (Unit.GRAM, Decimal("1")),
    "千克": (Unit.KILOGRAM, Decimal("1")),
    "公斤": (Unit.KILOGRAM, Decimal("1")),
    "斤": (Unit.GRAM, Decimal("500")),
    "两": (Unit.GRAM, Decimal("50")),
    "毫升": (Unit.MILLILITER, Decimal("1")),
    "升": (Unit.LITER, Decimal("1")),
}

# Count words are only safe when the standard ingredient is explicitly counted in pieces.
_COUNT_ALIASES = frozenset({"个", "只", "枚"})


@dataclass(frozen=True, slots=True)
class NormalizedUnit:
    """A raw unit mapped to a canonical unit plus a quantity multiplier."""

    unit: Unit
    factor: Decimal


@dataclass(frozen=True, slots=True)
class NormalizedQuantity:
    """A quantity mapped to canonical units."""

    quantity: Decimal
    unit: Unit


def unit_dimension(unit: Unit) -> UnitDimension:
    """Return the physical dimension of a canonical unit."""

    return _UNIT_DIMENSIONS[unit]


def base_unit_for(unit: Unit) -> Unit:
    """Return the base unit (g, ml, or piece) for a canonical unit."""

    return _BASE_UNITS[unit_dimension(unit)]


def to_base_quantity(quantity: Decimal, unit: Unit) -> Decimal:
    """Convert a quantity to its dimension's base unit."""

    return quantity * _TO_BASE_FACTORS[unit]


def convert_quantity(quantity: Decimal, from_unit: Unit, to_unit: Unit) -> Decimal:
    """Convert between units of the same dimension without floating-point math."""

    from_dimension = unit_dimension(from_unit)
    to_dimension = unit_dimension(to_unit)
    if from_dimension is not to_dimension:
        raise IncompatibleUnitError(
            f"Cannot convert {from_unit.value} ({from_dimension.value}) "
            f"to {to_unit.value} ({to_dimension.value})"
        )
    return quantity * _TO_BASE_FACTORS[from_unit] / _TO_BASE_FACTORS[to_unit]


def normalize_unit(
    raw_unit: str,
    *,
    ingredient_default_unit: Unit | None = None,
) -> NormalizedUnit | None:
    """Map a raw unit token to a canonical unit.

    Ambiguous units return ``None`` so callers can flag them for user review.
    """

    token = raw_unit.strip().lower()
    if not token:
        return None

    canonical = {unit.value: unit for unit in Unit}
    if token in canonical:
        return NormalizedUnit(canonical[token], Decimal("1"))

    if token in _CHINESE_UNIT_FACTORS:
        unit, factor = _CHINESE_UNIT_FACTORS[token]
        return NormalizedUnit(unit, factor)

    if token in _COUNT_ALIASES and ingredient_default_unit is Unit.PIECE:
        return NormalizedUnit(Unit.PIECE, Decimal("1"))

    return None


def normalize_quantity(
    quantity: Decimal,
    raw_unit: str,
    *,
    ingredient_default_unit: Unit | None = None,
) -> NormalizedQuantity | None:
    """Map a raw quantity/unit pair to canonical units when conversion is unambiguous."""

    normalized_unit = normalize_unit(
        raw_unit,
        ingredient_default_unit=ingredient_default_unit,
    )
    if normalized_unit is None:
        return None
    return NormalizedQuantity(
        quantity=quantity * normalized_unit.factor,
        unit=normalized_unit.unit,
    )
