from decimal import Decimal
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.untrusted import UNTRUSTED_CONTENT_NOTICE
from app.models.enums import QuantityStatus, Unit
from app.providers.deepseek_llm import DeepSeekLLMError
from app.providers.ingredient_parse_llm import DeepSeekIngredientParseFallback
from app.repositories import IngredientRepository
from app.schemas.ingredient_llm_parse import LLMParsedIngredient, LLMParsedIngredients
from app.schemas.ingredient_parse import IngredientParseItem, IngredientParseStatus
from app.schemas.ingredient_proposal import IngredientProposal
from app.schemas.seeds import IngredientSeed
from app.seed import seed_ingredients
from app.services.aliases import normalize_alias
from app.services.ingredient_parsing import (
    IngredientLexicon,
    IngredientLexiconEntry,
    IngredientParseService,
)


class FakeGenerator:
    def __init__(self, response=None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict[str, object]] = []

    def generate_structured(
        self,
        *,
        messages,
        response_model,
        temperature: float = 0.2,
    ):
        self.calls.append(
            {
                "messages": messages,
                "response_model": response_model,
                "temperature": temperature,
            }
        )
        if self.error is not None:
            raise self.error
        return self.response


class FakeFallback:
    def __init__(self, items: list[IngredientParseItem] | None) -> None:
        self.items = items
        self.calls: list[str] = []

    def parse_segment(self, segment: str, lexicon) -> list[IngredientParseItem] | None:
        self.calls.append(segment)
        return self.items


class FakeResearcher:
    def __init__(self, proposal: IngredientProposal | None) -> None:
        self.proposal = proposal
        self.calls: list[str] = []

    def research(self, name: str, lexicon) -> IngredientProposal | None:
        self.calls.append(name)
        return self.proposal


def _lexicon() -> tuple[IngredientLexicon, dict[str, IngredientLexiconEntry]]:
    entries = {
        "油": IngredientLexiconEntry(uuid4(), "食用油", Unit.MILLILITER),
        "食用油": IngredientLexiconEntry(uuid4(), "食用油", Unit.MILLILITER),
        "盐": IngredientLexiconEntry(uuid4(), "盐", Unit.GRAM),
        "醋": IngredientLexiconEntry(uuid4(), "醋", Unit.MILLILITER),
    }
    # Share the canonical entry between its alias and canonical keys.
    entries["油"] = IngredientLexiconEntry(
        entries["食用油"].ingredient_id,
        "食用油",
        Unit.MILLILITER,
    )
    lexicon = IngredientLexicon(
        entries={normalize_alias(key): (value,) for key, value in entries.items()}
    )
    return lexicon, entries


def test_llm_fallback_maps_seasonings_and_only_accepts_structured_output() -> None:
    lexicon, _ = _lexicon()
    response = LLMParsedIngredients(
        items=[
            LLMParsedIngredient(raw_text="油", standard_name="食用油"),
            LLMParsedIngredient(raw_text="盐", standard_name="盐"),
            LLMParsedIngredient(
                raw_text="醋",
                standard_name="醋",
                quantity=Decimal("1"),
                unit=Unit.MILLILITER,
            ),
        ]
    )
    generator = FakeGenerator(response)

    items = DeepSeekIngredientParseFallback(generator).parse_segment("油盐醋", lexicon)

    assert items is not None
    assert [item.canonical_name for item in items] == ["食用油", "盐", "醋"]
    assert all(item.status is IngredientParseStatus.RECOGNIZED for item in items)
    assert items[0].quantity_status is QuantityStatus.UNKNOWN
    assert items[2].quantity == Decimal("1")
    assert items[2].unit is Unit.MILLILITER
    assert items[2].quantity_status is QuantityStatus.KNOWN
    assert items[0].confidence == 0.75
    assert generator.calls[0]["response_model"] is LLMParsedIngredients
    assert generator.calls[0]["temperature"] == 0.0
    messages = generator.calls[0]["messages"]
    assert "食用油" in messages[0].content
    assert "别名" in messages[0].content
    assert UNTRUSTED_CONTENT_NOTICE in messages[1].content
    assert "油盐醋" in messages[1].content


def test_llm_fallback_does_not_create_unknown_ingredients_or_trust_new_ids() -> None:
    lexicon, _ = _lexicon()
    response = LLMParsedIngredients(
        items=[LLMParsedIngredient(raw_text="秘制酱", standard_name="秘制酱")]
    )

    items = DeepSeekIngredientParseFallback(FakeGenerator(response)).parse_segment(
        "秘制酱",
        lexicon,
    )

    assert items is not None
    assert items[0].status is IngredientParseStatus.UNRECOGNIZED
    assert items[0].ingredient_id is None
    assert items[0].canonical_name is None
    assert items[0].candidates == []


def test_llm_fallback_returns_none_when_provider_fails() -> None:
    lexicon, _ = _lexicon()
    generator = FakeGenerator(error=DeepSeekLLMError("down"))

    assert DeepSeekIngredientParseFallback(generator).parse_segment("油盐醋", lexicon) is None


def test_parse_service_uses_fallback_only_for_unrecognized_segments(
    db_session: Session,
) -> None:
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="测试盐",
                category="测试",
                default_unit=Unit.GRAM,
                aliases=[],
            )
        ],
    )
    fallback_item = IngredientParseItem(
        raw_text="未知香料",
        ingredient_id=uuid4(),
        name="五香粉",
        canonical_name="五香粉",
        quantity=None,
        unit=None,
        amount_text=None,
        quantity_status=QuantityStatus.UNKNOWN,
        status=IngredientParseStatus.RECOGNIZED,
        candidates=[],
        confidence=0.75,
    )
    fallback = FakeFallback([fallback_item])
    service = IngredientParseService(db_session, fallback=fallback)

    result = service.parse("测试盐2克、未知香料")

    assert fallback.calls == ["未知香料"]
    assert [item.name for item in result.items] == ["测试盐", "五香粉"]
    assert result.needs_review is False
    assert result.message == "部分食材由 AI 辅助理解，请确认"

    deterministic = service.parse("测试盐2克")
    assert fallback.calls == ["未知香料"]
    assert deterministic.message is None
    assert deterministic.needs_review is False


def test_parse_service_keeps_deterministic_item_when_fallback_returns_nothing(
    db_session: Session,
) -> None:
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="测试盐",
                category="测试",
                default_unit=Unit.GRAM,
                aliases=[],
            )
        ],
    )
    fallback = FakeFallback(None)
    result = IngredientParseService(db_session, fallback=fallback).parse("测试盐2克、未知香料")

    assert fallback.calls == ["未知香料"]
    assert result.needs_review is True
    assert result.message == "部分食材需要确认"
    assert result.items[1].status is IngredientParseStatus.UNRECOGNIZED


def test_parse_service_attaches_research_proposal_without_creating_ingredient(
    db_session: Session,
) -> None:
    seed_ingredients(
        db_session,
        [
            IngredientSeed(
                canonical_name="测试盐",
                category="测试",
                default_unit=Unit.GRAM,
                aliases=[],
            )
        ],
    )
    proposal = IngredientProposal(
        canonical_name="自动化测试新腊肉",
        category="腌腊肉制品",
        default_unit=Unit.GRAM,
        aliases=["腊猪肉"],
        confidence=0.95,
        verification="web_search",
    )
    researcher = FakeResearcher(proposal)

    result = IngredientParseService(db_session, researcher=researcher).parse(
        "测试盐2克、自动化测试新腊肉"
    )

    assert researcher.calls == ["自动化测试新腊肉"]
    assert result.items[1].status is IngredientParseStatus.UNRECOGNIZED
    assert result.items[1].proposed_new_ingredient == proposal
    assert result.items[1].ingredient_id is None
    assert result.needs_review is True
    assert "发现新食材候选" in (result.message or "")
    assert IngredientRepository(db_session).get_by_canonical_name("自动化测试新腊肉") is None
