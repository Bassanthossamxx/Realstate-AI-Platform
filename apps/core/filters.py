from __future__ import annotations

from typing import Iterable


def parse_bool_param(value: str | None) -> bool | None:
    if value is None:
        return None

    value = value.strip().lower()
    if value in {"true", "1", "yes", "y", "t"}:
        return True
    if value in {"false", "0", "no", "n", "f"}:
        return False
    return None


def parse_csv_ints(value: str | None) -> list[int]:
    if not value:
        return []

    items: Iterable[str] = (part.strip() for part in value.split(","))
    ints: list[int] = []
    for item in items:
        if not item:
            continue
        try:
            ints.append(int(item))
        except ValueError:
            continue
    return ints
