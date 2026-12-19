from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from app.models.enums import ExtractionStatus, SourceType
from app.providers.deepseek_llm import DeepSeekLLMClient, DeepSeekLLMError
from app.schemas.llm import LLMMessage
from app.schemas.recipe_discovery import RecipeCandidate
from app.schemas.recipe_proposal import RecipeProposal
from app.services.recipe_candidate_validation import (
    RecipeCandidateValidationError,
    RecipeCandidateValidator,
)
from app.services.recipe_discovery import RecipeSourceUnavailableError


class LLMRecipeProvider:
    """Generate one structured recipe candidate with the configured LLM."""

    source_type = SourceType.LLM_GENERATED

    def __init__(
        self,
        *,
        generator: DeepSeekLLMClient,
        validator: RecipeCandidateValidator,
        source_reference: str,
        standard_ingredient_names: Sequence[str],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._generator = generator
        self._validator = validator
        self._source_reference = source_reference
        self._standard_ingredient_names = tuple(standard_ingredient_names)
        self._now = now

    def discover(self, query: str, limit: int) -> list[RecipeCandidate]:
        """Generate up to one candidate; no external URL is invented for it."""

        if limit < 1:
            return []
        try:
            proposal = self._generator.generate_structured(
                messages=self._messages(query),
                response_model=RecipeProposal,
                temperature=0.2,
            )
            candidate = self._validator.process(
                proposal,
                source_type=self.source_type,
                source_reference=self._source_reference,
                source_url=None,
                source_title=None,
                retrieved_at=self._now(),
                extraction_status=ExtractionStatus.NOT_APPLICABLE,
            )
        except (DeepSeekLLMError, RecipeCandidateValidationError) as exc:
            raise RecipeSourceUnavailableError("AI 生成菜谱暂不可用") from exc
        return [candidate]

    def _messages(self, query: str) -> list[LLMMessage]:
        schema = json.dumps(RecipeProposal.model_json_schema(), ensure_ascii=False)
        standard_names = "、".join(self._standard_ingredient_names)
        system = (
            "你是烹饪助手。根据用户请求生成一个菜谱候选，只返回 JSON，且必须严格符合以下 "
            f"JSON Schema：\n{schema}\n"
            "只能使用用户消息中列出的标准食材名称；无法确定用量时 quantity 可以为 null。"
            "不要编造来源 URL，不要输出 Markdown。"
        )
        user = f"用户请求：{query}\n可用标准食材：{standard_names}\n请只返回一个 JSON 对象。"
        return [
            LLMMessage(role="system", content=system),
            LLMMessage(role="user", content=user),
        ]
