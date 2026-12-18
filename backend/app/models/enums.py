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


def enum_values(enum_type: type[Enum]) -> list[str]:
    """Return the stored values for a SQLAlchemy Enum column."""

    return [str(member.value) for member in enum_type]
