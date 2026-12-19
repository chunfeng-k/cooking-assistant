from __future__ import annotations

import json
from collections.abc import Sequence
from uuid import UUID

from app.core.untrusted import wrap_untrusted_content
from app.providers.deepseek_llm import DeepSeekLLMClient, DeepSeekLLMError
from app.schemas.llm import LLMMessage
from app.schemas.recipe_match import (
    RecipeExplanationBatch,
    RecipeMatchItem,
    RecipeMatchSummary,
)
from app.services.recipe_matching import RecipeExplanationResult


class DeepSeekRecipeExplainer:
    """Generate explanation text without allowing the LLM to alter match facts."""

    def __init__(self, generator: DeepSeekLLMClient) -> None:
        self._generator = generator

    def explain(self, summaries: Sequence[RecipeMatchSummary]) -> RecipeExplanationResult:
        """Return a best-effort id-to-explanation map and mark partial/failed output."""

        if not summaries:
            return RecipeExplanationResult(explanations={}, degraded=False)
        try:
            batch = self._generator.generate_structured(
                messages=self._messages(summaries),
                response_model=RecipeExplanationBatch,
                temperature=0.0,
            )
        except DeepSeekLLMError:
            return RecipeExplanationResult(explanations={}, degraded=True)

        expected_ids = {summary.id for summary in summaries}
        explanations: dict[UUID, str] = {}
        degraded = False
        for item in batch.explanations:
            if item.recipe_id not in expected_ids or item.recipe_id in explanations:
                degraded = True
                continue
            explanations[item.recipe_id] = item.explanation
        if set(explanations) != expected_ids:
            degraded = True
        return RecipeExplanationResult(explanations=explanations, degraded=degraded)

    def _messages(self, summaries: Sequence[RecipeMatchSummary]) -> list[LLMMessage]:
        schema = json.dumps(RecipeExplanationBatch.model_json_schema(), ensure_ascii=False)
        system = (
            "你是烹饪助手。只根据提供的确定性菜谱匹配结果，为每个菜谱写一条简洁中文解释。"
            "不得修改或重新判断 match_status、食材状态、数量、缺失项、替代关系、"
            "来源类型或审核状态；不得编造输入中不存在的食材、数量、链接或替代关系；"
            "不得写出输入中没有的精确用量。"
            "优先忠实改写 deterministic_explanation，并参考各状态列表。"
            "每个输入 id 必须且只能对应一条 explanation，解释不超过 500 字。"
            f"只返回 JSON，必须严格符合以下 JSON Schema：\n{schema}"
        )
        payload = [_summary_payload(summary) for summary in summaries]
        untrusted_data = wrap_untrusted_content(
            json.dumps(payload, ensure_ascii=False),
            source="deterministic match summaries",
        )
        user = f"确定性匹配结果（JSON）：\n{untrusted_data}\n请返回 JSON。"
        return [
            LLMMessage(role="system", content=system),
            LLMMessage(role="user", content=user),
        ]


def _summary_payload(summary: RecipeMatchSummary) -> dict[str, object]:
    return {
        "id": str(summary.id),
        "recipe_name": summary.name,
        "match_status": summary.match_status.value,
        "source_type": summary.source_type.value,
        "verification_status": summary.verification_status.value,
        "matched_ingredients": [_item_payload(item) for item in summary.matched_ingredients],
        "missing_required_ingredients": [
            _item_payload(item) for item in summary.missing_required_ingredients
        ],
        "missing_seasonings": [_item_payload(item) for item in summary.missing_seasonings],
        "missing_optional_ingredients": [
            _item_payload(item) for item in summary.missing_optional_ingredients
        ],
        "needs_confirmation_ingredients": [
            _item_payload(item) for item in summary.needs_confirmation_ingredients
        ],
        "substitutable_ingredients": [
            {
                **_item_payload(item),
                "substitutes": [
                    {
                        "ingredient_id": str(substitute.ingredient_id),
                        "name": substitute.canonical_name,
                    }
                    for substitute in item.substitutes
                ],
            }
            for item in summary.substitutable_ingredients
        ],
        "deterministic_explanation": summary.explanation,
    }


def _item_payload(item: RecipeMatchItem) -> dict[str, str]:
    return {
        "ingredient_id": str(item.ingredient_id),
        "name": item.canonical_name,
        "role": item.role.value,
        "status": item.status.value,
    }
