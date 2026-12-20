from decimal import Decimal
from typing import Annotated, Self

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator

from app.models.enums import IngredientRole, Unit, VerificationStatus

NameText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
RecipeNameText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
CategoryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
AliasText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
LocaleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=16)]
DescriptionText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)
]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
SourceText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
ReviewerText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
UrlText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]


class IngredientAliasSeed(BaseModel):
    """A reviewed alias imported from the seed catalog."""

    alias: AliasText
    locale: LocaleText = "zh-CN"


class IngredientSeed(BaseModel):
    """A seed ingredient and its aliases."""

    canonical_name: NameText
    category: CategoryText | None = None
    default_unit: Unit | None = None
    aliases: list[IngredientAliasSeed] = Field(default_factory=list)


class IngredientSubstitutionSeed(BaseModel):
    """A human-reviewed ingredient substitution rule from the seed catalog."""

    ingredient: NameText
    substitute_ingredient: NameText
    note: NoteText | None = None
    source_reference: SourceText | None = None
    is_reviewed: bool = False
    reviewed_by: ReviewerText | None = None
    reviewed_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_substitution(self) -> Self:
        if self.ingredient == self.substitute_ingredient:
            raise ValueError("substitution pair must contain two different ingredients")
        if self.is_reviewed:
            if not self.reviewed_by or self.reviewed_at is None:
                raise ValueError("reviewed substitutions require reviewer metadata")
            if not self.source_reference:
                raise ValueError("reviewed substitutions require a source reference")
        elif self.reviewed_by is not None or self.reviewed_at is not None:
            raise ValueError("unreviewed substitutions must not contain reviewer metadata")
        return self


class RecipeIngredientSeed(BaseModel):
    """A single recipe ingredient requirement from the seed catalog."""

    ingredient: NameText
    role: IngredientRole
    quantity: Decimal | None = Field(default=None, gt=0)
    unit: Unit | None = None
    amount_text: ShortText | None = None
    notes: NoteText | None = None

    @model_validator(mode="after")
    def validate_amount(self) -> Self:
        """Require either a numeric amount or an explicit qualitative amount."""

        has_quantity = self.quantity is not None
        has_unit = self.unit is not None
        if has_quantity != has_unit:
            raise ValueError("quantity and unit must be provided together")
        if has_quantity and self.amount_text is not None:
            raise ValueError("use either quantity/unit or amount_text, not both")
        if not has_quantity and self.amount_text is None:
            raise ValueError("each ingredient needs quantity/unit or amount_text")
        return self


class RecipeSeed(BaseModel):
    """A recipe candidate or reviewed recipe imported from the seed catalog."""

    name: RecipeNameText
    description: DescriptionText | None = None
    cuisine: CategoryText | None = None
    difficulty: CategoryText | None = None
    cooking_time_minutes: int | None = Field(default=None, gt=0)
    servings: int = Field(gt=0)
    source_reference: SourceText
    source_url: UrlText | None = None
    verification_status: VerificationStatus = VerificationStatus.DRAFT
    reviewed_by: ReviewerText | None = None
    reviewed_at: AwareDatetime | None = None
    ingredients: list[RecipeIngredientSeed] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_recipe(self) -> Self:
        """Enforce basic recipe invariants and reviewer traceability."""

        ingredient_names = [item.ingredient for item in self.ingredients]
        if len(ingredient_names) != len(set(ingredient_names)):
            raise ValueError("recipe contains duplicate ingredient entries")
        if not any(item.role is IngredientRole.REQUIRED for item in self.ingredients):
            raise ValueError("recipe must contain at least one required ingredient")
        if self.verification_status in (
            VerificationStatus.REVIEWED,
            VerificationStatus.VERIFIED,
        ):
            if not self.reviewed_by or self.reviewed_at is None:
                raise ValueError("reviewed or verified recipes require reviewer metadata")
        elif self.reviewed_by is not None or self.reviewed_at is not None:
            raise ValueError("draft recipes must not contain reviewer metadata")
        return self
