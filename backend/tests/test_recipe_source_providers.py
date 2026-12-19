from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from app.core.untrusted import UNTRUSTED_CONTENT_NOTICE
from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.providers.deepseek_llm import DeepSeekLLMError
from app.providers.deepseek_search import DeepSeekSearchError, DeepSeekSearchResult
from app.providers.recipe_llm import LLMRecipeProvider
from app.providers.recipe_web import WebRecipeProvider
from app.schemas.recipe_discovery import RecipeCandidate, RecipeSourceMetadata
from app.schemas.recipe_proposal import ProposedIngredient, RecipeProposal
from app.services.recipe_discovery import RecipeSourceUnavailableError


class FakeGenerator:
    def __init__(
        self,
        proposal: RecipeProposal | None = None,
        error: Exception | None = None,
    ) -> None:
        self.proposal = proposal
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
        assert self.proposal is not None
        return self.proposal


class FakeValidator:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def process(self, proposal: RecipeProposal, **kwargs) -> RecipeCandidate:
        self.calls.append({"proposal": proposal, **kwargs})
        return RecipeCandidate(
            id=uuid4(),
            name=proposal.name,
            source_type=kwargs["source_type"],
            verification_status=VerificationStatus.DRAFT,
            source=RecipeSourceMetadata(
                reference=kwargs["source_reference"],
                url=kwargs["source_url"],
                title=kwargs["source_title"],
                retrieved_at=kwargs["retrieved_at"],
                extraction_status=kwargs["extraction_status"],
            ),
            warning="待确认",
            pending_ingredients=[],
        )


class FakeSearchClient:
    def __init__(
        self,
        results: list[DeepSeekSearchResult] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.results = results or []
        self.error = error
        self.calls: list[dict[str, object]] = []

    def search(
        self,
        query: str,
        count: int,
        *,
        need_content: bool = False,
        original_question: str | None = None,
    ) -> list[DeepSeekSearchResult]:
        self.calls.append(
            {
                "query": query,
                "count": count,
                "need_content": need_content,
                "original_question": original_question,
            }
        )
        if self.error is not None:
            raise self.error
        return self.results[:count]


def _proposal() -> RecipeProposal:
    return RecipeProposal(
        name="测试来源菜谱",
        servings=2,
        ingredients=[
            ProposedIngredient(
                name="鸡蛋",
                role=IngredientRole.REQUIRED,
                quantity=Decimal("2"),
                unit=Unit.PIECE,
            )
        ],
    )


def test_llm_provider_builds_prompt_and_passes_no_source_url() -> None:
    generator = FakeGenerator(_proposal())
    validator = FakeValidator()
    retrieved_at = datetime(2026, 12, 19, tzinfo=UTC)
    provider = LLMRecipeProvider(
        generator=generator,
        validator=validator,
        source_reference="deepseek:test:recipe-discovery-v1",
        standard_ingredient_names=["鸡蛋", "西红柿"],
        now=lambda: retrieved_at,
    )

    candidates = provider.discover("番茄炒蛋", 5)

    assert len(candidates) == 1
    assert candidates[0].source_type is SourceType.LLM_GENERATED
    assert generator.calls[0]["response_model"] is RecipeProposal
    messages = generator.calls[0]["messages"]
    assert messages[0].role == "system"
    assert "JSON Schema" in messages[0].content
    assert messages[1].role == "user"
    assert "番茄炒蛋" in messages[1].content
    assert "鸡蛋、西红柿" in messages[1].content
    validator_call = validator.calls[0]
    assert validator_call["source_type"] is SourceType.LLM_GENERATED
    assert validator_call["source_reference"] == "deepseek:test:recipe-discovery-v1"
    assert validator_call["source_url"] is None
    assert validator_call["source_title"] is None
    assert validator_call["retrieved_at"] == retrieved_at
    assert validator_call["extraction_status"] is ExtractionStatus.NOT_APPLICABLE


def test_llm_provider_degrades_on_generation_error() -> None:
    provider = LLMRecipeProvider(
        generator=FakeGenerator(error=DeepSeekLLMError("down")),
        validator=FakeValidator(),
        source_reference="deepseek:test:recipe-discovery-v1",
        standard_ingredient_names=["鸡蛋"],
    )

    with pytest.raises(RecipeSourceUnavailableError, match="AI 生成菜谱暂不可用"):
        provider.discover("番茄炒蛋", 5)


def test_web_provider_uses_search_url_and_wraps_untrusted_content() -> None:
    proposal = _proposal()
    search = FakeSearchClient(
        [
            DeepSeekSearchResult(
                title="番茄炒蛋做法",
                url="https://example.com/recipe/1",
                snippet="摘要",
                content="食材：鸡蛋2个，西红柿2个。",
            )
        ]
    )
    generator = FakeGenerator(proposal)
    validator = FakeValidator()
    retrieved_at = datetime(2026, 12, 19, tzinfo=UTC)
    provider = WebRecipeProvider(
        search_client=search,
        generator=generator,
        validator=validator,
        standard_ingredient_names=["鸡蛋", "西红柿"],
        max_results=2,
        max_content_chars=100,
        now=lambda: retrieved_at,
    )

    candidates = provider.discover("番茄炒蛋", 5)

    assert len(candidates) == 1
    assert candidates[0].source_type is SourceType.WEB_RETRIEVED
    assert search.calls == [
        {
            "query": "番茄炒蛋 菜谱 做法",
            "count": 2,
            "need_content": True,
            "original_question": None,
        }
    ]
    assert generator.calls[0]["response_model"] is RecipeProposal
    messages = generator.calls[0]["messages"]
    assert UNTRUSTED_CONTENT_NOTICE in messages[1].content
    assert "食材：鸡蛋2个" in messages[1].content
    validator_call = validator.calls[0]
    assert validator_call["source_type"] is SourceType.WEB_RETRIEVED
    assert validator_call["source_url"] == "https://example.com/recipe/1"
    assert validator_call["source_title"] == "番茄炒蛋做法"
    assert validator_call["source_reference"] == "deepseek-search-api"
    assert validator_call["retrieved_at"] == retrieved_at
    assert validator_call["extraction_status"] is ExtractionStatus.EXTRACTED


def test_web_provider_degrades_on_search_or_extraction_failure() -> None:
    search_failed = WebRecipeProvider(
        search_client=FakeSearchClient(error=DeepSeekSearchError("down")),
        generator=FakeGenerator(_proposal()),
        validator=FakeValidator(),
        standard_ingredient_names=["鸡蛋"],
    )
    extraction_failed = WebRecipeProvider(
        search_client=FakeSearchClient(
            [
                DeepSeekSearchResult(
                    title="番茄炒蛋做法",
                    url="https://example.com/recipe/1",
                    content="食材和步骤",
                )
            ]
        ),
        generator=FakeGenerator(error=DeepSeekLLMError("down")),
        validator=FakeValidator(),
        standard_ingredient_names=["鸡蛋"],
    )

    with pytest.raises(RecipeSourceUnavailableError, match="联网菜谱检索暂不可用"):
        search_failed.discover("番茄炒蛋", 5)
    with pytest.raises(RecipeSourceUnavailableError, match="联网菜谱提取暂不可用"):
        extraction_failed.discover("番茄炒蛋", 5)


def test_web_provider_ignores_unusable_search_results() -> None:
    search = FakeSearchClient(
        [
            DeepSeekSearchResult(
                title="非 https",
                url="http://example.com/recipe",
                content="内容",
            ),
            DeepSeekSearchResult(
                title="没有内容",
                url="https://example.com/empty",
                content="",
                summary="",
                snippet="",
            ),
        ]
    )
    generator = FakeGenerator(_proposal())
    provider = WebRecipeProvider(
        search_client=search,
        generator=generator,
        validator=FakeValidator(),
        standard_ingredient_names=["鸡蛋"],
    )

    assert provider.discover("番茄炒蛋", 5) == []
    assert generator.calls == []
