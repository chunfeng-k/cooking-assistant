from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.models.enums import Unit

NameText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
CategoryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
AliasText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
LocaleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=16)]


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
