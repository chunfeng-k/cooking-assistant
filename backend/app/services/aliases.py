import unicodedata


def normalize_alias(raw_alias: str) -> str:
    """Normalize a user-facing alias for stable uniqueness checks."""

    normalized = unicodedata.normalize("NFKC", raw_alias).strip().casefold()
    if not normalized:
        raise ValueError("Alias must not be empty")
    return normalized
