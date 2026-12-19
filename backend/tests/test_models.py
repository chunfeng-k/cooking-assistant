from sqlalchemy.orm import configure_mappers

from app.models import Base
from app.models.enums import QuantityStatus, SourceType


def test_models_register_core_tables_and_mappers() -> None:
    configure_mappers()

    assert {
        "ingredients",
        "ingredient_aliases",
        "ingredient_substitutions",
        "recipe_ingredients",
        "recipes",
        "shopping_list_items",
        "shopping_lists",
        "user_inventory",
        "users",
    } <= set(Base.metadata.tables)


def test_inventory_has_uniqueness_and_quantity_state_constraints() -> None:
    constraint_names = {
        constraint.name for constraint in Base.metadata.tables["user_inventory"].constraints
    }

    assert "uq_user_inventory_user_ingredient" in constraint_names
    assert "ck_user_inventory_quantity_state" in constraint_names
    assert "ck_user_inventory_quantity_nonnegative" in constraint_names


def test_domain_enum_values_match_api_tokens() -> None:
    assert SourceType.CURATED.value == "curated"
    assert SourceType.LLM_GENERATED.value == "llm_generated"
    assert SourceType.WEB_RETRIEVED.value == "web_retrieved"
    assert QuantityStatus.KNOWN.value == "known"
    assert QuantityStatus.UNKNOWN.value == "unknown"
