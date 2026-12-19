from uuid import uuid4

from app.core.untrusted import UNTRUSTED_CONTENT_NOTICE
from app.models.enums import (
    IngredientRole,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.providers.deepseek_llm import DeepSeekLLMError
from app.providers.recipe_explanation import DeepSeekRecipeExplainer
from app.schemas.recipe_match import (
    RecipeExplanationBatch,
    RecipeExplanationItem,
    RecipeMatchItem,
    RecipeMatchItemStatus,
    RecipeMatchStatus,
    RecipeMatchSummary,
)


class FakeGenerator:
    def __init__(
        self,
        batch: RecipeExplanationBatch | None = None,
        error: Exception | None = None,
    ) -> None:
        self.batch = batch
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
        assert self.batch is not None
        return self.batch


def _summary(recipe_id) -> RecipeMatchSummary:
    return RecipeMatchSummary(
        id=recipe_id,
        name="番茄炒蛋",
        source_type=SourceType.CURATED,
        verification_status=VerificationStatus.VERIFIED,
        match_status=RecipeMatchStatus.READY,
        matched_ingredients=[
            RecipeMatchItem(
                ingredient_id=uuid4(),
                canonical_name="鸡蛋",
                role=IngredientRole.REQUIRED,
                status=RecipeMatchItemStatus.ENOUGH,
                required_quantity="12.5",
                unit=Unit.GRAM,
                inventory_quantity="99",
                inventory_unit=Unit.GRAM,
            )
        ],
        explanation="所有必需食材、调味料和可选食材都已满足。",
    )


def test_explainer_passes_only_deterministic_facts_and_returns_text() -> None:
    first_id = uuid4()
    second_id = uuid4()
    batch = RecipeExplanationBatch(
        explanations=[
            RecipeExplanationItem(recipe_id=first_id, explanation="AI 解释一"),
            RecipeExplanationItem(recipe_id=second_id, explanation="AI 解释二"),
        ]
    )
    generator = FakeGenerator(batch)
    summaries = [_summary(first_id), _summary(second_id)]

    result = DeepSeekRecipeExplainer(generator).explain(summaries)

    assert result.degraded is False
    assert result.explanations == {first_id: "AI 解释一", second_id: "AI 解释二"}
    assert generator.calls[0]["response_model"] is RecipeExplanationBatch
    assert generator.calls[0]["temperature"] == 0.0
    messages = generator.calls[0]["messages"]
    assert "match_status" in messages[0].content
    assert "JSON Schema" in messages[0].content
    user_content = messages[1].content
    assert UNTRUSTED_CONTENT_NOTICE in user_content
    assert "所有必需食材、调味料和可选食材都已满足。" in user_content
    assert "required_quantity" not in user_content
    assert "inventory_quantity" not in user_content


def test_explainer_degrades_when_llm_fails() -> None:
    generator = FakeGenerator(error=DeepSeekLLMError("down"))

    result = DeepSeekRecipeExplainer(generator).explain([_summary(uuid4())])

    assert result.degraded is True
    assert result.explanations == {}


def test_explainer_marks_missing_unknown_and_duplicate_ids_as_degraded() -> None:
    first_id = uuid4()
    second_id = uuid4()
    batch = RecipeExplanationBatch(
        explanations=[
            RecipeExplanationItem(recipe_id=first_id, explanation="AI 解释一"),
            RecipeExplanationItem(recipe_id=first_id, explanation="重复解释"),
            RecipeExplanationItem(recipe_id=uuid4(), explanation="未知菜谱"),
        ]
    )
    result = DeepSeekRecipeExplainer(FakeGenerator(batch)).explain(
        [_summary(first_id), _summary(second_id)]
    )

    assert result.degraded is True
    assert result.explanations == {first_id: "AI 解释一"}


def test_explainer_does_not_call_llm_without_summaries() -> None:
    generator = FakeGenerator(batch=RecipeExplanationBatch(explanations=[]))

    result = DeepSeekRecipeExplainer(generator).explain([])

    assert result.degraded is False
    assert result.explanations == {}
    assert generator.calls == []
