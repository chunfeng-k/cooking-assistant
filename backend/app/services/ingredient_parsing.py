from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.enums import QuantityStatus, Unit
from app.models.ingredient import Ingredient
from app.repositories import IngredientRepository
from app.schemas.ingredient_parse import (
    IngredientCandidate,
    IngredientParseItem,
    IngredientParseResult,
    IngredientParseStatus,
)
from app.schemas.ingredient_proposal import IngredientProposal
from app.services.aliases import normalize_alias
from app.services.units import normalize_quantity, normalize_unit

_SEGMENT_SPLIT = re.compile(r"[，,、;；\n。]+")

_NUMBER_TOKEN = (
    r"(?:\d+(?:\.\d+)?|半|[零〇一二两三四五六七八九十百千]+"
    r"(?:点[零〇一二三四五六七八九]+)?)"
)

_KNOWN_UNIT_TOKENS = frozenset(
    {
        "g",
        "kg",
        "ml",
        "l",
        "piece",
        "克",
        "千克",
        "公斤",
        "斤",
        "两",
        "毫升",
        "升",
        "个",
        "只",
        "枚",
        "勺",
        "大勺",
        "小勺",
        "汤匙",
        "茶匙",
        "碗",
        "把",
        "杯",
        "根",
        "颗",
        "片",
        "块",
        "瓣",
        "段",
        "条",
        "袋",
        "盒",
        "罐",
        "瓶",
        "粒",
        "朵",
        "棵",
        "束",
        "串",
        "张",
        "包",
        "份",
        "撮",
        "滴",
    }
)
_UNIT_ALTERNATION = "|".join(
    sorted(
        (re.escape(token) for token in _KNOWN_UNIT_TOKENS),
        key=lambda token: (-len(token), token),
    )
)
_UNIT_GROUP = rf"(?P<unit>(?:{_UNIT_ALTERNATION})?)"

_RANGE_NAME_FIRST = re.compile(
    rf"^(?P<name>.+?)\s*(?P<start>{_NUMBER_TOKEN})\s*[-~～至到]\s*"
    rf"(?P<end>{_NUMBER_TOKEN})\s*{_UNIT_GROUP}$",
    re.IGNORECASE,
)
_RANGE_NUMBER_FIRST = re.compile(
    rf"^(?P<start>{_NUMBER_TOKEN})\s*[-~～至到]\s*(?P<end>{_NUMBER_TOKEN})\s*"
    rf"{_UNIT_GROUP}\s*(?P<name>.+)$",
    re.IGNORECASE,
)
_NUMBER_NAME_FIRST = re.compile(
    rf"^(?P<name>.+?)\s*(?P<number>{_NUMBER_TOKEN})\s*{_UNIT_GROUP}$",
    re.IGNORECASE,
)
_NUMBER_NUMBER_FIRST = re.compile(
    rf"^(?P<number>{_NUMBER_TOKEN})\s*{_UNIT_GROUP}\s*(?P<name>.+)$",
    re.IGNORECASE,
)

_QUALITATIVE_AMOUNTS = ("适量", "少许", "少量", "一点", "一些", "若干")
_QUALITATIVE_PATTERN = "|".join(
    sorted((re.escape(amount) for amount in _QUALITATIVE_AMOUNTS), key=len, reverse=True)
)
_QUALITATIVE_TAIL = re.compile(rf"^(?P<name>.+?)\s*(?P<amount>{_QUALITATIVE_PATTERN})$")
_QUALITATIVE_LEAD = re.compile(rf"^(?P<amount>{_QUALITATIVE_PATTERN})\s*(?P<name>.+)$")

_CHINESE_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CHINESE_UNITS = {"十": 10, "百": 100, "千": 1000}


@dataclass(frozen=True, slots=True)
class IngredientLexiconEntry:
    """One ingredient in the parse lexicon."""

    ingredient_id: UUID
    canonical_name: str
    default_unit: Unit | None


@dataclass(frozen=True, slots=True)
class IngredientLexicon:
    """Normalized canonical names and aliases mapped to ingredient entries."""

    entries: Mapping[str, tuple[IngredientLexiconEntry, ...]]

    @classmethod
    def from_ingredients(cls, ingredients: Sequence[Ingredient]) -> IngredientLexicon:
        """Build a deterministic lookup table from loaded ingredient rows."""

        buckets: dict[str, dict[UUID, IngredientLexiconEntry]] = {}

        def add(key: str, entry: IngredientLexiconEntry) -> None:
            buckets.setdefault(key, {})[entry.ingredient_id] = entry

        for ingredient in ingredients:
            entry = IngredientLexiconEntry(
                ingredient_id=ingredient.id,
                canonical_name=ingredient.canonical_name,
                default_unit=ingredient.default_unit,
            )
            add(normalize_alias(ingredient.canonical_name), entry)
            for alias in ingredient.aliases:
                add(normalize_alias(alias.alias), entry)

        entries = {
            key: tuple(sorted(bucket.values(), key=lambda entry: entry.canonical_name))
            for key, bucket in buckets.items()
        }
        return cls(entries=entries)

    def lookup(self, name: str) -> tuple[IngredientLexiconEntry, ...]:
        """Return all ingredient entries matching a normalized name or alias."""

        try:
            key = normalize_alias(name)
        except ValueError:
            return ()
        return self.entries.get(key, ())


@dataclass(frozen=True, slots=True)
class _NumericMatch:
    name: str
    number_text: str
    unit_text: str
    range_end_text: str | None = None


class IngredientParseProvider(Protocol):
    """Interface for ingredient-text parse providers."""

    def parse(self, text: str) -> IngredientParseResult:
        """Parse free text into candidate ingredient items."""


class IngredientLLMParseFallback(Protocol):
    """Optional second-pass parser for segments the deterministic parser rejects."""

    def parse_segment(
        self,
        segment: str,
        lexicon: IngredientLexicon,
    ) -> list[IngredientParseItem] | None:
        """Return mapped candidate items, or None when the fallback is unavailable."""


class IngredientResearchProvider(Protocol):
    """Optional research step for ingredients that still cannot be mapped."""

    def research(
        self,
        name: str,
        lexicon: IngredientLexicon,
    ) -> IngredientProposal | None:
        """Return a user-confirmable new-ingredient suggestion when one is found."""


class DeterministicIngredientParser:
    """Rule-based parser using the stored ingredient dictionary and aliases."""

    def __init__(self, lexicon: IngredientLexicon) -> None:
        self._lexicon = lexicon

    def parse(self, text: str) -> IngredientParseResult:
        """Parse free text into candidate ingredient items."""

        segments = self._split_segments(text)
        items: list[IngredientParseItem] = []
        for segment in segments:
            items.extend(self._parse_segment(segment))
        needs_review = any(item.status is not IngredientParseStatus.RECOGNIZED for item in items)
        return IngredientParseResult(
            items=items,
            needs_review=needs_review,
            message="部分食材需要确认" if needs_review else None,
        )

    def _split_segments(self, text: str) -> list[str]:
        parts = [part.strip().strip("。.!！?？") for part in _SEGMENT_SPLIT.split(text)]
        segments = [part for part in parts if part]
        return segments or [text.strip()]

    def _parse_segment(self, segment: str) -> list[IngredientParseItem]:
        item = self._parse_single_segment(segment)
        if item.status is not IngredientParseStatus.UNRECOGNIZED:
            return [item]
        compound = self._compound_parts(segment)
        if compound is None:
            return [item]
        parts = [self._parse_single_segment(part) for part in compound]
        if any(part.status is IngredientParseStatus.UNRECOGNIZED for part in parts):
            return [item]
        return parts

    def _parse_single_segment(self, segment: str) -> IngredientParseItem:
        candidates = self._lexicon.lookup(segment)
        if candidates:
            return self._build_name_only_item(segment, candidates)

        numeric_match = self._match_numeric(segment)
        if numeric_match is not None:
            item = self._build_numeric_item(segment, numeric_match)
            if item is not None:
                return item

        qualitative_match = _QUALITATIVE_TAIL.match(segment) or _QUALITATIVE_LEAD.match(segment)
        if qualitative_match is not None:
            return self._build_qualitative_item(
                segment,
                qualitative_match.group("name").strip(),
                qualitative_match.group("amount"),
            )

        return self._build_name_only_item(segment, self._lexicon.lookup(segment))

    def _compound_parts(self, segment: str) -> list[str] | None:
        """Split a no-separator seasoning run into known lexicon keys."""

        try:
            normalized = normalize_alias(segment)
        except ValueError:
            return None
        compact = "".join(normalized.split())
        if len(compact) < 2 or len(compact) > 64:
            return None
        keys = sorted(self._lexicon.entries, key=len, reverse=True)
        best: list[list[str] | None] = [None] * (len(compact) + 1)
        best[0] = []
        for start in range(len(compact)):
            prefix = best[start]
            if prefix is None:
                continue
            for key in keys:
                if not compact.startswith(key, start):
                    continue
                end = start + len(key)
                candidate = [*prefix, key]
                current_best = best[end]
                if current_best is None or len(candidate) < len(current_best):
                    best[end] = candidate
        parts = best[-1]
        if parts is None or len(parts) < 2:
            return None
        return parts

    def _match_numeric(self, segment: str) -> _NumericMatch | None:
        patterns = (
            (_RANGE_NAME_FIRST, True, True),
            (_RANGE_NUMBER_FIRST, False, True),
            (_NUMBER_NAME_FIRST, True, False),
            (_NUMBER_NUMBER_FIRST, False, False),
        )
        for pattern, _name_first, is_range in patterns:
            match = pattern.match(segment)
            if match is None:
                continue
            name = match.group("name").strip()
            unit_text = match.group("unit").strip()
            if not name:
                continue
            if unit_text and unit_text.lower() not in _KNOWN_UNIT_TOKENS:
                continue
            if not unit_text and not self._lexicon.lookup(name):
                continue
            if is_range:
                return _NumericMatch(
                    name=name,
                    number_text=match.group("start"),
                    unit_text=unit_text,
                    range_end_text=match.group("end"),
                )
            return _NumericMatch(
                name=name,
                number_text=match.group("number"),
                unit_text=unit_text,
            )
        return None

    def _build_numeric_item(
        self,
        raw_text: str,
        numeric: _NumericMatch,
    ) -> IngredientParseItem | None:
        candidates = self._lexicon.lookup(numeric.name)
        if numeric.unit_text and numeric.unit_text.lower() not in _KNOWN_UNIT_TOKENS:
            return None
        if not numeric.unit_text and not candidates:
            return None

        if numeric.range_end_text is not None:
            amount_text = f"{numeric.number_text}-{numeric.range_end_text}{numeric.unit_text}"
            unit = self._normalized_unit_for_candidates(numeric.unit_text, candidates)
            return self._build_item(
                raw_text=raw_text,
                name=numeric.name,
                candidates=candidates,
                quantity=None,
                unit=unit,
                amount_text=amount_text,
                quantity_status=QuantityStatus.UNKNOWN,
                status=self._status_for(candidates, ambiguous_amount=True),
            )

        number = _parse_number(numeric.number_text)
        if number is None:
            return None

        default_unit = self._shared_default_unit(candidates)
        normalized = normalize_quantity(
            number,
            numeric.unit_text,
            ingredient_default_unit=default_unit,
        )
        if normalized is not None:
            return self._build_item(
                raw_text=raw_text,
                name=numeric.name,
                candidates=candidates,
                quantity=normalized.quantity,
                unit=normalized.unit,
                amount_text=None,
                quantity_status=QuantityStatus.KNOWN,
                status=self._status_for(candidates, ambiguous_amount=False),
            )

        return self._build_item(
            raw_text=raw_text,
            name=numeric.name,
            candidates=candidates,
            quantity=None,
            unit=None,
            amount_text=f"{numeric.number_text}{numeric.unit_text}",
            quantity_status=QuantityStatus.UNKNOWN,
            status=self._status_for(candidates, ambiguous_amount=True),
        )

    def _build_qualitative_item(
        self,
        raw_text: str,
        name: str,
        amount_text: str,
    ) -> IngredientParseItem:
        candidates = self._lexicon.lookup(name)
        return self._build_item(
            raw_text=raw_text,
            name=name,
            candidates=candidates,
            quantity=None,
            unit=None,
            amount_text=amount_text,
            quantity_status=QuantityStatus.UNKNOWN,
            status=self._status_for(candidates, ambiguous_amount=False),
        )

    def _build_name_only_item(
        self,
        raw_text: str,
        candidates: tuple[IngredientLexiconEntry, ...],
    ) -> IngredientParseItem:
        return self._build_item(
            raw_text=raw_text,
            name=raw_text,
            candidates=candidates,
            quantity=None,
            unit=None,
            amount_text=None,
            quantity_status=QuantityStatus.UNKNOWN,
            status=self._status_for(candidates, ambiguous_amount=False),
        )

    def _build_item(
        self,
        *,
        raw_text: str,
        name: str,
        candidates: tuple[IngredientLexiconEntry, ...],
        quantity: Decimal | None,
        unit: Unit | None,
        amount_text: str | None,
        quantity_status: QuantityStatus,
        status: IngredientParseStatus,
    ) -> IngredientParseItem:
        unique = candidates[0] if len(candidates) == 1 else None
        return IngredientParseItem(
            raw_text=raw_text,
            ingredient_id=unique.ingredient_id if unique else None,
            name=name,
            canonical_name=unique.canonical_name if unique else None,
            quantity=quantity,
            unit=unit,
            amount_text=amount_text,
            quantity_status=quantity_status,
            status=status,
            candidates=[
                IngredientCandidate(
                    ingredient_id=entry.ingredient_id,
                    canonical_name=entry.canonical_name,
                )
                for entry in candidates
            ],
            confidence=self._confidence(status, quantity_status),
        )

    def _normalized_unit_for_candidates(
        self,
        unit_text: str,
        candidates: tuple[IngredientLexiconEntry, ...],
    ) -> Unit | None:
        if not unit_text:
            return None
        normalized = normalize_unit(
            unit_text,
            ingredient_default_unit=self._shared_default_unit(candidates),
        )
        return normalized.unit if normalized is not None else None

    def _shared_default_unit(
        self,
        candidates: tuple[IngredientLexiconEntry, ...],
    ) -> Unit | None:
        defaults = {entry.default_unit for entry in candidates}
        if len(defaults) == 1:
            return next(iter(defaults))
        return None

    def _status_for(
        self,
        candidates: tuple[IngredientLexiconEntry, ...],
        *,
        ambiguous_amount: bool,
    ) -> IngredientParseStatus:
        if not candidates:
            return IngredientParseStatus.UNRECOGNIZED
        if len(candidates) > 1 or ambiguous_amount:
            return IngredientParseStatus.NEEDS_REVIEW
        return IngredientParseStatus.RECOGNIZED

    def _confidence(
        self,
        status: IngredientParseStatus,
        quantity_status: QuantityStatus,
    ) -> float:
        if status is IngredientParseStatus.RECOGNIZED:
            return 0.98 if quantity_status is QuantityStatus.KNOWN else 0.9
        if status is IngredientParseStatus.NEEDS_REVIEW:
            return 0.5
        return 0.1


class IngredientParseService:
    """Parse with deterministic rules, optional LLM fallback, and new-ingredient research."""

    def __init__(
        self,
        session: Session,
        fallback: IngredientLLMParseFallback | None = None,
        researcher: IngredientResearchProvider | None = None,
    ) -> None:
        self._ingredients = IngredientRepository(session)
        self._fallback = fallback
        self._researcher = researcher

    def parse(self, text: str) -> IngredientParseResult:
        """Parse text without writing inventory or parse history."""

        lexicon = IngredientLexicon.from_ingredients(self._ingredients.list_with_aliases())
        result = DeterministicIngredientParser(lexicon).parse(text)
        items: list[IngredientParseItem] = list(result.items)
        fallback_used = False
        if self._fallback is not None and any(
            item.status is IngredientParseStatus.UNRECOGNIZED for item in result.items
        ):
            items = []
            for item in result.items:
                if item.status is not IngredientParseStatus.UNRECOGNIZED:
                    items.append(item)
                    continue
                fallback_items = self._fallback.parse_segment(item.raw_text, lexicon)
                if fallback_items:
                    items.extend(fallback_items)
                    fallback_used = True
                else:
                    items.append(item)

        items, research_used = self._apply_research(items, lexicon)
        if not fallback_used and not research_used:
            return result

        needs_review = any(item.status is not IngredientParseStatus.RECOGNIZED for item in items)
        if fallback_used and research_used:
            message = "部分食材由 AI 辅助理解；发现新食材候选，请确认"
        elif fallback_used:
            message = "部分食材由 AI 辅助理解，部分仍需确认"
            if not needs_review:
                message = "部分食材由 AI 辅助理解，请确认"
        elif research_used:
            message = "发现新食材候选，请确认后才会加入种子库"
            if needs_review:
                message += "；部分食材仍需确认"
        else:
            message = "部分食材需要确认"
        return IngredientParseResult(
            items=items,
            needs_review=needs_review,
            message=message,
        )

    def _apply_research(
        self,
        items: list[IngredientParseItem],
        lexicon: IngredientLexicon,
    ) -> tuple[list[IngredientParseItem], bool]:
        if self._researcher is None:
            return items, False
        cache: dict[str, IngredientProposal | None] = {}
        result: list[IngredientParseItem] = []
        used = False
        for item in items:
            if item.status is not IngredientParseStatus.UNRECOGNIZED:
                result.append(item)
                continue
            key = (item.name or item.raw_text).strip()
            if key not in cache:
                cache[key] = self._researcher.research(key, lexicon)
            proposal = cache[key]
            if proposal is None:
                result.append(item)
                continue
            result.append(item.model_copy(update={"proposed_new_ingredient": proposal}))
            used = True
        return result, used


def _parse_number(token: str) -> Decimal | None:
    if token == "半":
        return Decimal("0.5")
    if "点" in token:
        integer_text, fractional_text = token.split("点", 1)
        integer_value = _parse_chinese_integer(integer_text)
        if integer_value is None:
            return None
        fractional_digits = [
            str(_CHINESE_DIGITS[character])
            for character in fractional_text
            if character in _CHINESE_DIGITS
        ]
        if len(fractional_digits) != len(fractional_text):
            return None
        return Decimal(f"{integer_value}.{''.join(fractional_digits)}")
    if token and token[0].isdigit():
        try:
            return Decimal(token)
        except InvalidOperation:
            return None
    integer_value = _parse_chinese_integer(token)
    return Decimal(integer_value) if integer_value is not None else None


def _parse_chinese_integer(text: str) -> int | None:
    if not text or any(
        character not in _CHINESE_DIGITS and character not in _CHINESE_UNITS for character in text
    ):
        return None
    total = 0
    current_digit = 0
    saw_number = False
    for character in text:
        if character in _CHINESE_DIGITS:
            current_digit = _CHINESE_DIGITS[character]
            saw_number = True
            continue
        unit = _CHINESE_UNITS[character]
        if current_digit == 0:
            current_digit = 1
        total += current_digit * unit
        current_digit = 0
        saw_number = True
    if not saw_number:
        return None
    return total + current_digit
