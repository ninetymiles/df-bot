"""Neutral parsers for environment-variable flags."""

_ENABLED_VALUES = frozenset({"true", "1"})


def parse_enabled(raw: str | None) -> bool:
    """Interpret a boolean-ish opt-in value (case-insensitive true/1)."""
    return raw is not None and raw.strip().lower() in _ENABLED_VALUES
