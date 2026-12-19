from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.models.ingredient import Ingredient, IngredientAlias
from app.models.recipe import Recipe
from app.repositories import (
    IngredientAliasRepository,
    IngredientRepository,
    RecipeRepository,
)
from app.schemas.recipe_proposal import ProposedIngredient, RecipeProposal
from app.services.aliases import normalize_alias
from app.services.recipe_candidate_validation import (
    RecipeCandidateValidationError,
    RecipeCandidateValidator,
)


def _ingredient_with_alias(session: Session, alias_text: str) -> Ingredient:
    ingredient = IngredientRepository(session).add(
        Ingredient(
            canonical_name=f"标准-{alias_text}-{uuid4().hex}",
            default_unit=Unit.GRAM,
        )
    )
    IngredientAliasRepository(session).add(
        IngredientAlias(
            ingredient_id=ingredient.id,
            alias=alias_text,
            normalized_alias=normalize_alias(alias_text),
            locale="zh-CN",
        )
    )
    return ingredient


def _proposal(ingredient_name: str, *, quantity: str = "100") -> RecipeProposal:
    return RecipeProposal(
        name=f"候选菜谱-{uuid4().hex}",
        description="测试候选",
        servings=2,
        ingredients=[
            ProposedIngredient(
                name=ingredient_name,
                role=IngredientRole.REQUIRED,
                quantity=Decimal(quantity),
                unit=Unit.GRAM,
            )
        ],
    )


def test_proposal_schema_rejects_quantity_without_unit_and_empty_ingredients() -> None:
    with pytest.raises(ValidationError):
        ProposedIngredient(name="鸡蛋", quantity=Decimal("1"), unit=None)
    with pytest.raises(ValidationError):
        RecipeProposal(name="没有配料", ingredients=[])


def test_validator_maps_aliases_and_saves_external_draft(db_session: Session) -> None:
    alias_text = f"测试鸡肉-{uuid4().hex}"
    ingredient = _ingredient_with_alias(db_session, alias_text)
    proposal = _proposal(alias_text)

    candidate = RecipeCandidateValidator(db_session).process(
        proposal,
        source_type=SourceType.LLM_GENERATED,
        source_reference="deepseek:test:recipe-discovery-v1",
        source_url="https://should-not-be-used.example/recipe",
        source_title=None,
        retrieved_at=datetime(2026, 12, 19, tzinfo=UTC),
        extraction_status=ExtractionStatus.NOT_APPLICABLE,
    )

    assert candidate.id is not None
    assert candidate.source_type is SourceType.LLM_GENERATED
    assert candidate.verification_status is VerificationStatus.DRAFT
    assert candidate.source.url is None
    assert candidate.source.reference == "deepseek:test:recipe-discovery-v1"
    assert candidate.warning == "AI 生成/待确认"
    assert candidate.pending_ingredients == []

    saved = RecipeRepository(db_session).get_with_ingredients(candidate.id)
    assert saved is not None
    assert saved.source_type is SourceType.LLM_GENERATED
    assert saved.verification_status is VerificationStatus.DRAFT
    assert saved.reviewed_by is None
    assert saved.reviewed_at is None
    assert saved.source_url is None
    assert saved.source_title is None
    assert saved.ingredients[0].ingredient_id == ingredient.id
    assert saved.ingredients[0].quantity == Decimal("100")


def test_unknown_ingredients_are_flagged_and_not_created_or_saved(db_session: Session) -> None:
    unknown_name = f"未知食材-{uuid4().hex}"
    proposal = _proposal(unknown_name)
    ingredient_count = db_session.scalar(select(func.count()).select_from(Ingredient))

    candidate = RecipeCandidateValidator(db_session).process(
        proposal,
        source_type=SourceType.LLM_GENERATED,
        source_reference="deepseek:test:recipe-discovery-v1",
        source_url=None,
        source_title=None,
        retrieved_at=datetime(2026, 12, 19, tzinfo=UTC),
        extraction_status=ExtractionStatus.NOT_APPLICABLE,
    )

    assert candidate.id is None
    assert candidate.verification_status is VerificationStatus.DRAFT
    assert candidate.pending_ingredients == [unknown_name]
    assert unknown_name in (candidate.warning or "")
    assert db_session.scalar(select(func.count()).select_from(Ingredient)) == ingredient_count
    assert (
        RecipeRepository(db_session).get_by_name_and_source(
            proposal.name,
            SourceType.LLM_GENERATED,
        )
        is None
    )


def test_validator_deduplicates_llm_candidates_by_name_and_source(db_session: Session) -> None:
    alias_text = f"测试土豆-{uuid4().hex}"
    _ingredient_with_alias(db_session, alias_text)
    proposal = _proposal(alias_text)
    validator = RecipeCandidateValidator(db_session)
    common = {
        "source_type": SourceType.LLM_GENERATED,
        "source_reference": "deepseek:test:recipe-discovery-v1",
        "source_url": None,
        "source_title": None,
        "retrieved_at": datetime(2026, 12, 19, tzinfo=UTC),
        "extraction_status": ExtractionStatus.NOT_APPLICABLE,
    }

    first = validator.process(proposal, **common)
    second = validator.process(proposal, **common)

    assert first.id is not None
    assert first.id == second.id
    assert (
        db_session.scalar(
            select(func.count())
            .select_from(Recipe)
            .where(
                Recipe.name == proposal.name,
                Recipe.source_type == SourceType.LLM_GENERATED,
            )
        )
        == 1
    )


def test_web_candidate_requires_https_source_metadata(db_session: Session) -> None:
    alias_text = f"测试番茄-{uuid4().hex}"
    _ingredient_with_alias(db_session, alias_text)
    proposal = _proposal(alias_text)
    validator = RecipeCandidateValidator(db_session)

    with pytest.raises(RecipeCandidateValidationError):
        validator.process(
            proposal,
            source_type=SourceType.WEB_RETRIEVED,
            source_reference="deepseek-search-api",
            source_url="http://example.com/recipe",
            source_title="测试网页",
            retrieved_at=datetime(2026, 12, 19, tzinfo=UTC),
            extraction_status=ExtractionStatus.EXTRACTED,
        )


def test_web_candidate_saves_real_source_metadata(db_session: Session) -> None:
    alias_text = f"测试牛肉-{uuid4().hex}"
    _ingredient_with_alias(db_session, alias_text)
    proposal = _proposal(alias_text)
    long_title = "网页标题" * 100

    candidate = RecipeCandidateValidator(db_session).process(
        proposal,
        source_type=SourceType.WEB_RETRIEVED,
        source_reference="deepseek-search-api",
        source_url="https://example.com/recipe/1",
        source_title=long_title,
        retrieved_at=datetime(2026, 12, 19, tzinfo=UTC),
        extraction_status=ExtractionStatus.EXTRACTED,
    )

    assert candidate.id is not None
    assert candidate.source.url == "https://example.com/recipe/1"
    assert candidate.source.title == long_title[:300]
    assert candidate.source.extraction_status is ExtractionStatus.EXTRACTED
    assert candidate.warning == "网页检索/待确认"
    saved = RecipeRepository(db_session).get_with_ingredients(candidate.id)
    assert saved is not None
    assert saved.source_type is SourceType.WEB_RETRIEVED
    assert saved.source_url == "https://example.com/recipe/1"
    assert saved.source_title == long_title[:300]
    assert saved.retrieved_at == datetime(2026, 12, 19, tzinfo=UTC)
    assert saved.verification_status is VerificationStatus.DRAFT
