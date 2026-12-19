from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.models.enums import (
    ExtractionStatus,
    SourceType,
    VerificationStatus,
)
from app.models.recipe import Recipe, RecipeIngredient
from app.repositories import (
    IngredientRepository,
    RecipeIngredientRepository,
    RecipeRepository,
)
from app.schemas.recipe_discovery import RecipeCandidate, RecipeSourceMetadata
from app.schemas.recipe_proposal import ProposedIngredient, RecipeProposal
from app.services.ingredient_parsing import IngredientLexicon, IngredientLexiconEntry


class RecipeCandidateValidationError(ValueError):
    """Raised when external candidate metadata or structure is invalid."""


class RecipeCandidateValidator:
    """Map external proposals to existing ingredients and save only mapped drafts."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._recipes = RecipeRepository(session)
        self._recipe_ingredients = RecipeIngredientRepository(session)
        self._ingredients = IngredientRepository(session)

    def process(
        self,
        proposal: RecipeProposal,
        *,
        source_type: SourceType,
        source_reference: str | None,
        source_url: str | None,
        source_title: str | None,
        retrieved_at: datetime | None,
        extraction_status: ExtractionStatus,
    ) -> RecipeCandidate:
        """Validate, map, persist when fully mapped, and return the public candidate."""

        if source_type is SourceType.CURATED:
            raise RecipeCandidateValidationError("外部候选不能使用 curated 来源")
        if source_type is SourceType.WEB_RETRIEVED:
            if not source_url or not source_title or retrieved_at is None:
                raise RecipeCandidateValidationError("网页候选必须提供真实来源 URL、标题和检索时间")
            _validate_https_url(source_url)
            source_title = source_title[:300]
            extraction_status = (
                ExtractionStatus.PARTIAL
                if extraction_status is ExtractionStatus.NOT_APPLICABLE
                else extraction_status
            )
        else:
            if not source_reference:
                raise RecipeCandidateValidationError("LLM 候选必须提供来源引用")
            source_url = None
            source_title = None
            extraction_status = ExtractionStatus.NOT_APPLICABLE
        retrieved_at = retrieved_at or datetime.now(UTC)

        lexicon = IngredientLexicon.from_ingredients(self._ingredients.list_with_aliases())
        mapped: list[tuple[ProposedIngredient, IngredientLexiconEntry]] = []
        pending: list[str] = []
        for proposed in proposal.ingredients:
            entries = lexicon.lookup(proposed.name)
            if len(entries) == 1:
                mapped.append((proposed, entries[0]))
            else:
                pending.append(proposed.name)

        source_metadata = RecipeSourceMetadata(
            reference=source_reference,
            url=source_url,
            title=source_title,
            retrieved_at=retrieved_at,
            extraction_status=extraction_status,
        )
        pending_unique = list(dict.fromkeys(pending))
        if pending_unique:
            return RecipeCandidate(
                name=proposal.name,
                source_type=source_type,
                verification_status=VerificationStatus.DRAFT,
                source=source_metadata.model_copy(
                    update={
                        "extraction_status": (
                            ExtractionStatus.PARTIAL
                            if source_type is SourceType.WEB_RETRIEVED
                            else ExtractionStatus.NOT_APPLICABLE
                        )
                    }
                ),
                warning=f"未匹配标准食材：{'、'.join(pending_unique)}；候选未保存",
                pending_ingredients=pending_unique,
            )

        existing = self._find_existing(proposal, source_type, source_url)
        if existing is not None:
            return _candidate_from_recipe(
                existing,
                warning=_source_warning(source_type),
            )

        recipe = Recipe(
            name=proposal.name,
            description=proposal.description,
            cuisine=proposal.cuisine,
            difficulty=proposal.difficulty,
            cooking_time_minutes=proposal.cooking_time_minutes,
            servings=proposal.servings,
            source_type=source_type,
            source_reference=source_reference,
            source_url=source_url,
            source_title=source_title,
            retrieved_at=retrieved_at,
            extraction_status=extraction_status,
            verification_status=VerificationStatus.DRAFT,
            reviewed_by=None,
            reviewed_at=None,
        )
        self._recipes.add(recipe)
        for proposed, entry in mapped:
            self._recipe_ingredients.add(
                RecipeIngredient(
                    recipe_id=recipe.id,
                    ingredient_id=entry.ingredient_id,
                    role=proposed.role,
                    quantity=proposed.quantity,
                    unit=proposed.unit,
                    amount_text=proposed.amount_text,
                )
            )
        self._session.flush()
        return _candidate_from_recipe(recipe, warning=_source_warning(source_type))

    def _find_existing(
        self,
        proposal: RecipeProposal,
        source_type: SourceType,
        source_url: str | None,
    ) -> Recipe | None:
        if source_type is SourceType.WEB_RETRIEVED and source_url:
            return self._recipes.get_by_source_url(source_url)
        return self._recipes.get_by_name_and_source(proposal.name, source_type)


def _validate_https_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise RecipeCandidateValidationError("网页候选来源 URL 必须为 https URL")


def _source_warning(source_type: SourceType) -> str:
    if source_type is SourceType.LLM_GENERATED:
        return "AI 生成/待确认"
    return "网页检索/待确认"


def _candidate_from_recipe(recipe: Recipe, *, warning: str | None) -> RecipeCandidate:
    return RecipeCandidate(
        id=recipe.id,
        name=recipe.name,
        source_type=recipe.source_type,
        verification_status=recipe.verification_status,
        source=RecipeSourceMetadata(
            reference=recipe.source_reference,
            url=recipe.source_url,
            title=recipe.source_title,
            retrieved_at=recipe.retrieved_at,
            extraction_status=recipe.extraction_status or ExtractionStatus.NOT_APPLICABLE,
        ),
        warning=warning,
        pending_ingredients=[],
    )
