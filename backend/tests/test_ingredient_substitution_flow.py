from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.ingredients import get_confirmed_ingredient_substitution_seed_store
from app.api.recipes import get_ingredient_substitution_suggester
from app.core.untrusted import UNTRUSTED_CONTENT_NOTICE
from app.main import app
from app.models.enums import (
    ExtractionStatus,
    IngredientRole,
    QuantityStatus,
    SourceType,
    Unit,
    VerificationStatus,
)
from app.models.ingredient import Ingredient
from app.models.recipe import Recipe, RecipeIngredient
from app.models.user import User
from app.providers.deepseek_llm import DeepSeekLLMError
from app.providers.ingredient_substitution_llm import (
    DeepSeekIngredientSubstitutionSuggester,
    InventoryCandidateContext,
    MissingIngredientContext,
)
from app.repositories import (
    IngredientRepository,
    IngredientSubstitutionRepository,
    RecipeIngredientRepository,
    RecipeRepository,
)
from app.schemas.ingredient_substitution import (
    AdoptSubstitutionRequest,
    LLMSubstitutionCandidate,
    LLMSubstitutionSuggestionBatch,
)
from app.schemas.inventory import InventoryItemInput
from app.seed import SUBSTITUTION_SEEDS_FILENAME, load_substitution_seeds
from app.services.ingredient_seed_store import ConfirmedIngredientSubstitutionSeedStore
from app.services.ingredient_substitution_adoption import (
    IngredientSubstitutionAdoptionService,
    IngredientSubstitutionUnavailableError,
)
from app.services.ingredient_substitution_suggestions import (
    IngredientSubstitutionSuggestionService,
)
from app.services.inventory import InventoryService
from app.services.recipe_matching import RecipeMatchingService
from app.services.sessions import SessionService


class FakeSuggester:
    def __init__(self, batch: LLMSubstitutionSuggestionBatch | None = None, error=None) -> None:
        self.batch = batch
        self.error = error
        self.calls: list[dict[str, object]] = []

    def suggest(
        self,
        *,
        recipe_name: str,
        recipe_ingredient_names,
        missing,
        candidates,
    ) -> LLMSubstitutionSuggestionBatch:
        self.calls.append(
            {
                "recipe_name": recipe_name,
                "recipe_ingredient_names": list(recipe_ingredient_names),
                "missing": list(missing),
                "candidates": list(candidates),
            }
        )
        if self.error is not None:
            raise self.error
        assert self.batch is not None
        return self.batch


class FakeGenerator:
    def __init__(self, batch: LLMSubstitutionSuggestionBatch) -> None:
        self.batch = batch
        self.calls: list[dict[str, object]] = []

    def generate_structured(self, *, messages, response_model, temperature: float = 0.2):
        self.calls.append(
            {"messages": messages, "response_model": response_model, "temperature": temperature}
        )
        return self.batch


def _ingredient(session: Session, label: str) -> Ingredient:
    return IngredientRepository(session).add(
        Ingredient(
            canonical_name=f"测试{label}-{uuid4().hex[:8]}",
            category="测试",
            default_unit=Unit.GRAM,
        )
    )


def _recipe(
    session: Session,
    name: str,
    required: Ingredient,
) -> Recipe:
    recipe = RecipeRepository(session).add(
        Recipe(
            name=name,
            source_type=SourceType.CURATED,
            verification_status=VerificationStatus.VERIFIED,
            extraction_status=ExtractionStatus.NOT_APPLICABLE,
            cooking_time_minutes=15,
            servings=2,
        )
    )
    RecipeIngredientRepository(session).add(
        RecipeIngredient(
            recipe_id=recipe.id,
            ingredient_id=required.id,
            role=IngredientRole.REQUIRED,
            quantity=Decimal("100"),
            unit=Unit.GRAM,
        )
    )
    session.flush()
    return recipe


def _user(session: Session) -> User:
    return SessionService(session).create_anonymous_session().user


def _save_inventory(
    session: Session,
    user: User,
    ingredient: Ingredient,
    quantity: str = "500",
) -> None:
    InventoryService(session).save_items(
        user,
        [
            InventoryItemInput(
                ingredient_id=ingredient.id,
                quantity=Decimal(quantity),
                unit=Unit.GRAM,
                quantity_status=QuantityStatus.KNOWN,
            )
        ],
    )


def _auth(api_client: TestClient) -> dict[str, str]:
    response = api_client.post("/api/v1/sessions")
    assert response.status_code == 201
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _batch(missing_id: UUID, candidate_ids: list[UUID]) -> LLMSubstitutionSuggestionBatch:
    return LLMSubstitutionSuggestionBatch(
        suggestions=[
            LLMSubstitutionCandidate(
                missing_ingredient_id=missing_id,
                substitute_ingredient_id=candidate_id,
                reason="测试中认为可以替代",
                confidence=0.8,
            )
            for candidate_id in candidate_ids
        ]
    )


def test_provider_uses_schema_and_wraps_context_as_data() -> None:
    missing_id = uuid4()
    candidate_id = uuid4()
    batch = _batch(missing_id, [candidate_id])
    generator = FakeGenerator(batch)
    suggester = DeepSeekIngredientSubstitutionSuggester(generator)

    result = suggester.suggest(
        recipe_name="测试菜",
        recipe_ingredient_names=["测试主料", "测试辅料"],
        missing=[
            MissingIngredientContext(
                ingredient_id=missing_id,
                name="测试主料",
                required_quantity="100",
                unit=Unit.GRAM,
                amount_text=None,
            )
        ],
        candidates=[
            InventoryCandidateContext(
                ingredient_id=candidate_id,
                name="测试替代料",
                category="测试",
                default_unit=Unit.GRAM,
                inventory_quantity="500",
                inventory_unit=Unit.GRAM,
            )
        ],
    )

    assert result == batch
    assert generator.calls[0]["response_model"] is LLMSubstitutionSuggestionBatch
    assert generator.calls[0]["temperature"] == 0.0
    messages = generator.calls[0]["messages"]
    assert UNTRUSTED_CONTENT_NOTICE in messages[1].content
    assert str(missing_id) in messages[1].content
    assert str(candidate_id) in messages[1].content


def test_suggestions_filter_invalid_ids_and_never_save_rules(db_session: Session) -> None:
    missing = _ingredient(db_session, "缺失主料")
    substitute = _ingredient(db_session, "可用替代")
    not_in_inventory = _ingredient(db_session, "没有库存的候选")
    recipe = _recipe(db_session, f"测试建议菜-{uuid4().hex[:8]}", missing)
    user = _user(db_session)
    _save_inventory(db_session, user, substitute)
    batch = _batch(missing.id, [substitute.id, not_in_inventory.id])
    suggester = FakeSuggester(batch)

    before = IngredientSubstitutionRepository(db_session).list_all()
    result = IngredientSubstitutionSuggestionService(
        db_session,
        suggester=suggester,
    ).suggest(user, recipe.id)

    assert result is not None
    assert result.degraded is False
    assert len(result.suggestions) == 1
    suggestion = result.suggestions[0]
    assert suggestion.missing_ingredient_id == missing.id
    assert suggestion.missing_ingredient_name == missing.canonical_name
    assert suggestion.substitute_ingredient_id == substitute.id
    assert suggestion.substitute_ingredient_name == substitute.canonical_name
    assert suggestion.inventory_quantity == "500"
    assert suggestion.reason == "测试中认为可以替代"
    assert IngredientSubstitutionRepository(db_session).list_all() == before
    candidates = suggester.calls[0]["candidates"]
    assert [candidate.ingredient_id for candidate in candidates] == [substitute.id]


def test_suggestions_degrade_when_model_fails(db_session: Session) -> None:
    missing = _ingredient(db_session, "缺失主料")
    substitute = _ingredient(db_session, "可用替代")
    recipe = _recipe(db_session, f"测试失败菜-{uuid4().hex[:8]}", missing)
    user = _user(db_session)
    _save_inventory(db_session, user, substitute)

    result = IngredientSubstitutionSuggestionService(
        db_session,
        suggester=FakeSuggester(error=DeepSeekLLMError("down")),
    ).suggest(user, recipe.id)

    assert result is not None
    assert result.degraded is True
    assert result.suggestions == []
    assert result.message is not None


def test_adoption_persists_reviewed_seed_and_affects_matching(
    db_session: Session,
    tmp_path: Path,
) -> None:
    missing = _ingredient(db_session, "缺失主料")
    substitute = _ingredient(db_session, "可用替代")
    recipe = _recipe(db_session, f"测试采纳菜-{uuid4().hex[:8]}", missing)
    user = _user(db_session)
    _save_inventory(db_session, user, substitute)
    path = tmp_path / SUBSTITUTION_SEEDS_FILENAME
    store = ConfirmedIngredientSubstitutionSeedStore(path)
    before_match = RecipeMatchingService(db_session).match(user, recipe.id)
    assert before_match is not None
    assert before_match.match_status.value == "missing_required"

    result = IngredientSubstitutionAdoptionService(
        db_session,
        seed_store=store,
        now=lambda: datetime(2026, 12, 20, 12, tzinfo=UTC),
    ).adopt(
        user,
        AdoptSubstitutionRequest(
            ingredient_id=missing.id,
            substitute_ingredient_id=substitute.id,
            note="测试采纳理由",
        ),
    )

    assert result.ingredient_name == missing.canonical_name
    assert result.substitute_ingredient_name == substitute.canonical_name
    assert result.reviewed_by == "匿名会话用户"
    assert result.source_reference == "用户采纳 AI 替代建议"
    seeds = load_substitution_seeds(path)
    assert len(seeds) == 1
    assert seeds[0].ingredient == missing.canonical_name
    assert seeds[0].substitute_ingredient == substitute.canonical_name
    assert seeds[0].is_reviewed is True
    assert seeds[0].reviewed_at == datetime(2026, 12, 20, 12, tzinfo=UTC)
    assert seeds[0].source_reference == "用户采纳 AI 替代建议"
    row = IngredientSubstitutionRepository(db_session).get_by_pair(
        missing.id,
        substitute.id,
    )
    assert row is not None
    assert row.is_reviewed is True
    assert row.note == "测试采纳理由"
    after_match = RecipeMatchingService(db_session).match(user, recipe.id)
    assert after_match is not None
    assert after_match.match_status.value == "adaptable"
    assert [item.ingredient_id for item in after_match.substitutable_ingredients] == [missing.id]
    assert [
        substitute.ingredient_id
        for substitute in after_match.substitutable_ingredients[0].substitutes
    ] == [substitute.id]


def test_adoption_requires_available_substitute(
    db_session: Session,
    tmp_path: Path,
) -> None:
    missing = _ingredient(db_session, "缺失主料")
    substitute = _ingredient(db_session, "无库存替代")
    recipe = _recipe(db_session, f"测试缺货菜-{uuid4().hex[:8]}", missing)
    del recipe
    user = _user(db_session)

    try:
        IngredientSubstitutionAdoptionService(
            db_session,
            seed_store=ConfirmedIngredientSubstitutionSeedStore(
                tmp_path / SUBSTITUTION_SEEDS_FILENAME
            ),
        ).adopt(
            user,
            AdoptSubstitutionRequest(
                ingredient_id=missing.id,
                substitute_ingredient_id=substitute.id,
            ),
        )
    except IngredientSubstitutionUnavailableError:
        pass
    else:
        raise AssertionError("expected unavailable substitute error")


def test_suggestion_and_adoption_api_flow(
    api_client: TestClient,
    db_session: Session,
    tmp_path: Path,
) -> None:
    missing = _ingredient(db_session, "缺失主料")
    substitute = _ingredient(db_session, "可用替代")
    recipe = _recipe(db_session, f"测试接口菜-{uuid4().hex[:8]}", missing)
    path = tmp_path / SUBSTITUTION_SEEDS_FILENAME
    headers = _auth(api_client)
    assert (
        api_client.post(f"/api/v1/recipes/{recipe.id}/substitution-suggestions").status_code == 401
    )
    unavailable = _ingredient(db_session, "接口无库存替代")
    invalid_adoption = api_client.post(
        "/api/v1/ingredients/substitutions",
        headers=headers,
        json={
            "ingredient_id": str(missing.id),
            "substitute_ingredient_id": str(unavailable.id),
        },
    )
    assert invalid_adoption.status_code == 422
    missing_adoption = api_client.post(
        "/api/v1/ingredients/substitutions",
        headers=headers,
        json={
            "ingredient_id": str(uuid4()),
            "substitute_ingredient_id": str(substitute.id),
        },
    )
    assert missing_adoption.status_code == 404
    assert (
        api_client.post(
            f"/api/v1/recipes/{uuid4()}/substitution-suggestions",
            headers=headers,
        ).status_code
        == 404
    )
    save = api_client.post(
        "/api/v1/inventory/items",
        json={
            "items": [
                {
                    "ingredient_id": str(substitute.id),
                    "quantity": "300",
                    "unit": "g",
                    "quantity_status": "known",
                    "expiry_date": None,
                }
            ]
        },
        headers=headers,
    )
    assert save.status_code == 200
    suggester = FakeSuggester(_batch(missing.id, [substitute.id]))
    app.dependency_overrides[get_ingredient_substitution_suggester] = lambda: suggester
    temp_store = ConfirmedIngredientSubstitutionSeedStore(path)
    app.dependency_overrides[get_confirmed_ingredient_substitution_seed_store] = lambda: temp_store
    suggestion_response = api_client.post(
        f"/api/v1/recipes/{recipe.id}/substitution-suggestions",
        headers=headers,
    )
    assert suggestion_response.status_code == 200
    assert suggestion_response.json()["suggestions"][0]["substitute_ingredient_id"] == str(
        substitute.id
    )
    adoption = api_client.post(
        "/api/v1/ingredients/substitutions",
        headers=headers,
        json={
            "ingredient_id": str(missing.id),
            "substitute_ingredient_id": str(substitute.id),
            "note": "测试接口采纳理由",
        },
    )
    assert adoption.status_code == 201
    match = api_client.get(f"/api/v1/recipes/{recipe.id}/match", headers=headers)
    assert match.status_code == 200
    assert match.json()["match_status"] == "adaptable"
    assert match.json()["substitutable_ingredients"][0]["substitutes"][0]["ingredient_id"] == str(
        substitute.id
    )
    assert load_substitution_seeds(path)[0].reviewed_by == "匿名会话用户"
    assert api_client.get(f"/api/v1/recipes/{uuid4()}/match", headers=headers).status_code == 404
