"""Settings from a YAML file: the range of days to write and any field of `GeneratorConfig`.

Keys are the field names of `GeneratorConfig`, flat, plus `from` and `to` for the range. A key
that is missing keeps its default. A key that is not a field is an error, so a typo is never
silently ignored, and so is a value of the wrong type:

    from: 2026-01-25
    to: 2026-03-07
    duplicate_rate: 0.05
    bot_sessions_per_day: 100
"""

from dataclasses import dataclass, fields
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from clickstream_gen.config import GeneratorConfig

RANGE_KEYS = ("from", "to")


@dataclass(frozen=True)
class Settings:
    config: GeneratorConfig
    first: date | None = None
    last: date | None = None


def _coerce(name: str, value: Any, default: Any) -> Any:
    """`value` as the type of the field's default, or a ValueError that names the field."""
    if isinstance(default, float) and isinstance(value, int) and not isinstance(value, bool):
        return float(value)
    if isinstance(default, tuple) and isinstance(value, list):
        value = tuple(value)
        if all(isinstance(v, str) for v in value):
            return value
        raise ValueError(f"{name} must be a list of strings, got {value!r}")
    # bool is an int and datetime is a date in Python, but neither is valid here.
    if type(value) is not type(default):
        kind = type(default).__name__
        raise ValueError(f"{name} must be {'a date' if kind == 'date' else kind}, got {value!r}")
    return value


def _day(name: str, value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raise ValueError(f"{name} must be a date like 2026-01-25, got {value!r}")


def parse_settings(data: dict[str, Any] | None) -> Settings:
    data = data or {}
    defaults = {f.name: getattr(GeneratorConfig, f.name) for f in fields(GeneratorConfig)}
    unknown = sorted(set(data) - set(defaults) - set(RANGE_KEYS))
    if unknown:
        raise ValueError(f"unknown settings: {', '.join(unknown)} (see config.py for the fields)")
    values = {k: _coerce(k, v, defaults[k]) for k, v in data.items() if k not in RANGE_KEYS}
    return Settings(
        GeneratorConfig(**values), _day("from", data.get("from")), _day("to", data.get("to"))
    )


def load_settings(path: Path) -> Settings:
    data = yaml.safe_load(path.read_text())
    if data is not None and not isinstance(data, dict):
        raise ValueError(f"{path} must hold key: value pairs")
    try:
        return parse_settings(data)
    except ValueError as e:
        raise ValueError(f"{path}: {e}") from None
