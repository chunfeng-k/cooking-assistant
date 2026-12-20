from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from app.schemas.seeds import IngredientSeed
from app.seed import (
    CONFIRMED_INGREDIENTS_FILENAME,
    DEFAULT_SEEDS_DIR,
    load_confirmed_ingredient_seeds,
    validate_ingredient_seeds,
)

_SEED_WRITE_LOCK = threading.Lock()


class IngredientSeedStoreError(Exception):
    """Raised when an explicitly confirmed ingredient cannot be written to disk."""


class ConfirmedIngredientSeedStore:
    """Append user-confirmed ingredients to the runtime seed catalog."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or DEFAULT_SEEDS_DIR / CONFIRMED_INGREDIENTS_FILENAME

    def append(self, seed: IngredientSeed) -> None:
        """Persist a seed entry atomically after validating the whole confirmed catalog."""

        with _SEED_WRITE_LOCK:
            try:
                existing = load_confirmed_ingredient_seeds(self._path)
                if any(item.canonical_name == seed.canonical_name for item in existing):
                    return
                merged = [*existing, seed]
                validate_ingredient_seeds(merged)
                serialized = [item.model_dump(mode="json", exclude_none=True) for item in merged]
                self._path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self._path.with_name(f"{self._path.name}.tmp")
                temporary.write_text(
                    json.dumps(serialized, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                os.replace(temporary, self._path)
            except (OSError, ValueError, TypeError) as exc:
                raise IngredientSeedStoreError("无法更新确认种子库") from exc
