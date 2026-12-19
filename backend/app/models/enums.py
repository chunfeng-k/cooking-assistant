from enum import Enum, StrEnum


class Unit(StrEnum):
    """Canonical unit tokens supported by V1."""

    GRAM = "g"
    KILOGRAM = "kg"
    MILLILITER = "ml"
    LITER = "l"
    PIECE = "piece"


class QuantityStatus(StrEnum):
    """Whether an inventory quantity is known."""

    KNOWN = "known"
    UNKNOWN = "unknown"


class IngredientRole(StrEnum):
    """The role an ingredient plays in a recipe."""

    REQUIRED = "required"
    OPTIONAL = "optional"
    SEASONING = "seasoning"


class SourceType(StrEnum):
    """Where a recipe came from."""

    CURATED = "curated"
    LLM_GENERATED = "llm_generated"
    WEB_RETRIEVED = "web_retrieved"


class VerificationStatus(StrEnum):
    """How trustworthy a recipe currently is."""

    DRAFT = "draft"
    REVIEWED = "reviewed"
    VERIFIED = "verified"


class ExtractionStatus(StrEnum):
    """Result of extracting a recipe from a web source."""

    NOT_APPLICABLE = "not_applicable"
    EXTRACTED = "extracted"
    PARTIAL = "partial"
    FAILED = "failed"


class ShoppingListStatus(StrEnum):
    """Lifecycle state of a saved shopping list."""

    ACTIVE = "active"
    COMPLETED = "completed"


class ShoppingListItemStatus(StrEnum):
    """Whether a shopping-list item has a known missing quantity."""

    TO_BUY = "to_buy"
    NEEDS_CONFIRMATION = "needs_confirmation"


class ShoppingListReason(StrEnum):
    """Why a shopping-list item requires confirmation."""

    INVENTORY_QUANTITY_UNKNOWN = "inventory_quantity_unknown"
    UNIT_INCOMPATIBLE = "unit_incompatible"
    RECIPE_QUANTITY_UNKNOWN = "recipe_quantity_unknown"
    RECIPE_UNVERIFIED = "recipe_unverified"
    SERVINGS_UNKNOWN = "servings_unknown"


class OptionalSuggestionStatus(StrEnum):
    """Why an optional recipe ingredient appears as a suggestion."""

    OPTIONAL_MISSING = "optional_missing"
    OPTIONAL_NEEDS_CONFIRMATION = "optional_needs_confirmation"


def enum_values(enum_type: type[Enum]) -> list[str]:
    """Return the stored values for a SQLAlchemy Enum column."""

    return [str(member.value) for member in enum_type]
