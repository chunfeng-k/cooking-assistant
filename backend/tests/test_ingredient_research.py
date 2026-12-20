from datetime import UTC, datetime
from uuid import uuid4

from app.core.untrusted import UNTRUSTED_CONTENT_NOTICE
from app.models.enums import Unit
from app.providers.deepseek_llm import DeepSeekLLMError
from app.providers.deepseek_search import DeepSeekSearchError, DeepSeekSearchResult
from app.providers.ingredient_research import DeepSeekIngredientResearcher
from app.schemas.ingredient_proposal import IngredientResearchDraft
from app.services.aliases import normalize_alias
from app.services.ingredient_parsing import IngredientLexicon, IngredientLexiconEntry


class FakeGenerator:
    def __init__(self, draft: IngredientResearchDraft | None = None, error=None) -> None:
        self.draft = draft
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
        return self.draft


class FakeSearchClient:
    def __init__(self, results=None, error=None) -> None:
        self.results = results or []
        self.error = error
        self.calls: list[dict[str, object]] = []

    def search(self, query, count, *, need_content=False, original_question=None):
        self.calls.append(
            {
                "query": query,
                "count": count,
                "need_content": need_content,
            }
        )
        if self.error is not None:
            raise self.error
        return self.results[:count]


def _lexicon() -> IngredientLexicon:
    pork = IngredientLexiconEntry(uuid4(), "猪肉", Unit.GRAM)
    oil = IngredientLexiconEntry(uuid4(), "食用油", Unit.MILLILITER)
    return IngredientLexicon(
        entries={
            normalize_alias("猪肉"): (pork,),
            normalize_alias("食用油"): (oil,),
        }
    )


def test_researcher_returns_search_backed_new_ingredient_proposal() -> None:
    draft = IngredientResearchDraft(
        is_food_ingredient=True,
        canonical_name="腊肉",
        category="腌腊肉制品",
        default_unit=Unit.GRAM,
        aliases=["腊猪肉", "猪肉", "腊肉", "腊猪肉"],
        reason="检索资料显示腊肉是常见腌腊肉制品。",
        confidence=0.95,
    )
    search = FakeSearchClient(
        [
            DeepSeekSearchResult(
                title="腊肉百科",
                url="https://example.com/larou",
                content="腊肉是腌制猪肉制品。",
            ),
            DeepSeekSearchResult(
                title="非 https",
                url="http://example.com/larou",
                content="ignored",
            ),
        ]
    )
    now = datetime(2026, 12, 20, tzinfo=UTC)
    generator = FakeGenerator(draft)
    researcher = DeepSeekIngredientResearcher(
        generator=generator,
        search_client=search,
        now=lambda: now,
    )

    proposal = researcher.research("腊肉", _lexicon())

    assert proposal is not None
    assert proposal.canonical_name == "腊肉"
    assert proposal.category == "腌腊肉制品"
    assert proposal.default_unit is Unit.GRAM
    assert proposal.aliases == ["腊猪肉"]
    assert proposal.verification == "web_search"
    assert [source.url for source in proposal.sources] == ["https://example.com/larou"]
    assert proposal.sources[0].retrieved_at == now
    assert proposal.confidence == 0.95
    assert search.calls[0]["query"] == "腊肉 食材 类别 别名 常用单位"
    assert search.calls[0]["count"] == 3
    assert search.calls[0]["need_content"] is True
    assert generator.calls[0]["response_model"] is IngredientResearchDraft
    assert generator.calls[0]["temperature"] == 0.0
    messages = generator.calls[0]["messages"]
    assert "已有标准食材" in messages[0].content
    assert "猪肉" in messages[0].content
    assert UNTRUSTED_CONTENT_NOTICE in messages[1].content
    assert "腊肉百科" in messages[1].content


def test_researcher_rejects_non_food_and_existing_standard_names() -> None:
    not_food = IngredientResearchDraft(
        is_food_ingredient=False,
        canonical_name="腊肉",
        confidence=0.2,
    )
    existing = IngredientResearchDraft(
        is_food_ingredient=True,
        canonical_name="猪肉",
        default_unit=Unit.GRAM,
        confidence=0.9,
    )
    for draft in (not_food, existing):
        researcher = DeepSeekIngredientResearcher(
            generator=FakeGenerator(draft),
            search_client=FakeSearchClient([]),
        )
        assert researcher.research("腊肉", _lexicon()) is None


def test_researcher_marks_llm_only_when_search_is_unavailable() -> None:
    draft = IngredientResearchDraft(
        is_food_ingredient=True,
        canonical_name="笋干",
        category="干货",
        default_unit=Unit.GRAM,
        aliases=["干笋"],
        confidence=0.9,
    )
    researcher = DeepSeekIngredientResearcher(
        generator=FakeGenerator(draft),
        search_client=FakeSearchClient(error=DeepSeekSearchError("down")),
    )

    proposal = researcher.research("笋干", _lexicon())

    assert proposal is not None
    assert proposal.verification == "llm_only"
    assert proposal.sources == []
    assert proposal.confidence == 0.5
    assert (
        "没有检索到外部资料"
        in researcher._messages(
            "笋干",
            [],
            _lexicon(),
        )[1].content
    )


def test_researcher_returns_none_when_llm_fails() -> None:
    researcher = DeepSeekIngredientResearcher(
        generator=FakeGenerator(error=DeepSeekLLMError("down")),
        search_client=FakeSearchClient([]),
    )

    assert researcher.research("腊鱼", _lexicon()) is None
