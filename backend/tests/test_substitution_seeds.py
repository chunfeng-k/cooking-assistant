import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.models.enums import Unit
from app.repositories import IngredientRepository, IngredientSubstitutionRepository
from app.schemas.seeds import IngredientSeed, IngredientSubstitutionSeed
from app.seed import (
    load_substitution_seeds,
    seed_ingredients,
    seed_substitutions,
    validate_ingredient_substitutions,
)

INGREDIENT = "自动化测试主料甲"
SUBSTITUTE = "自动化测试替代料乙"
OTHER_INGREDIENT = "自动化测试主料丙"


def _ingredient_seeds() -> list[IngredientSeed]:
    return [
        IngredientSeed(
            canonical_name=INGREDIENT,
            category="自动化测试",
            default_unit=Unit.GRAM,
        ),
        IngredientSeed(
            canonical_name=SUBSTITUTE,
            category="自动化测试",
            default_unit=Unit.GRAM,
        ),
        IngredientSeed(
            canonical_name=OTHER_INGREDIENT,
            category="自动化测试",
            default_unit=Unit.GRAM,
        ),
    ]


def _reviewed_seed() -> IngredientSubstitutionSeed:
    return IngredientSubstitutionSeed(
        ingredient=INGREDIENT,
        substitute_ingredient=SUBSTITUTE,
        note="自动化测试替代说明",
        source_reference="自动化测试审核依据",
        is_reviewed=True,
        reviewed_by="自动化测试审核人",
        reviewed_at=datetime(2026, 12, 20, tzinfo=UTC),
    )


def test_substitution_seed_validates_pair_and_review_metadata() -> None:
    with pytest.raises(ValidationError):
        IngredientSubstitutionSeed(ingredient=INGREDIENT, substitute_ingredient=INGREDIENT)
    with pytest.raises(ValidationError):
        IngredientSubstitutionSeed(
            ingredient=INGREDIENT,
            substitute_ingredient=SUBSTITUTE,
            is_reviewed=True,
        )
    with pytest.raises(ValidationError):
        IngredientSubstitutionSeed(
            ingredient=INGREDIENT,
            substitute_ingredient=SUBSTITUTE,
            is_reviewed=False,
            reviewed_by="自动化测试审核人",
        )
    with pytest.raises(ValidationError):
        IngredientSubstitutionSeed(
            ingredient=INGREDIENT,
            substitute_ingredient=SUBSTITUTE,
            is_reviewed=True,
            reviewed_by="自动化测试审核人",
            reviewed_at=datetime(2026, 12, 20, tzinfo=UTC),
        )


def test_validate_substitution_seeds_checks_references_and_duplicates() -> None:
    ingredients = _ingredient_seeds()
    seed = _reviewed_seed()
    validate_ingredient_substitutions([seed], ingredients)

    with pytest.raises(ValueError, match="unknown ingredients"):
        validate_ingredient_substitutions(
            [
                IngredientSubstitutionSeed(
                    ingredient=INGREDIENT,
                    substitute_ingredient="不存在的测试食材",
                )
            ],
            ingredients,
        )
    with pytest.raises(ValueError, match="Duplicate substitution"):
        validate_ingredient_substitutions([seed, seed], ingredients)


def test_load_substitution_seeds_parses_reviewed_entry(tmp_path: Path) -> None:
    path = tmp_path / "ingredient_substitutions.json"
    seed = _reviewed_seed()
    path.write_text(
        json.dumps([seed.model_dump(mode="json")], ensure_ascii=False),
        encoding="utf-8",
    )

    loaded = load_substitution_seeds(path)

    assert loaded == [seed]


def test_seed_substitutions_upserts_updates_and_reconciles(db_session: Session) -> None:
    seed_ingredients(db_session, _ingredient_seeds())
    ingredient_repository = IngredientRepository(db_session)
    substitution_repository = IngredientSubstitutionRepository(db_session)
    ingredient = ingredient_repository.get_by_canonical_name(INGREDIENT)
    substitute = ingredient_repository.get_by_canonical_name(SUBSTITUTE)
    assert ingredient is not None
    assert substitute is not None

    seed = _reviewed_seed()
    first = seed_substitutions(db_session, [seed])
    row = substitution_repository.get_by_pair(ingredient.id, substitute.id)
    assert row is not None
    assert row.is_reviewed is True
    assert row.reviewed_by == "自动化测试审核人"
    assert row.reviewed_at == seed.reviewed_at
    assert row.source_reference == "自动化测试审核依据"
    assert row.note == "自动化测试替代说明"
    assert first.substitutions_created == 1
    assert row in substitution_repository.list_reviewed()

    updated_seed = IngredientSubstitutionSeed(
        ingredient=INGREDIENT,
        substitute_ingredient=SUBSTITUTE,
        note="更新后的测试说明",
        is_reviewed=False,
    )
    second = seed_substitutions(db_session, [updated_seed])
    updated = substitution_repository.get_by_pair(ingredient.id, substitute.id)
    assert updated is not None
    assert updated.note == "更新后的测试说明"
    assert updated.is_reviewed is False
    assert updated.reviewed_by is None
    assert updated.reviewed_at is None
    assert second.substitutions_created == 0
    assert second.substitutions_updated == 1
    assert row not in substitution_repository.list_reviewed()

    third = seed_substitutions(db_session, [])
    assert substitution_repository.get_by_pair(ingredient.id, substitute.id) is None
    assert third.substitutions_deleted >= 1


def test_seed_substitutions_rejects_missing_ingredient(db_session: Session) -> None:
    seed_ingredients(db_session, _ingredient_seeds())
    seed = IngredientSubstitutionSeed(
        ingredient=INGREDIENT,
        substitute_ingredient="不存在的测试替代食材",
    )

    with pytest.raises(ValueError, match="does not exist"):
        seed_substitutions(db_session, [seed])
