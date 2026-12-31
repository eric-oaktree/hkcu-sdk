"""Unit counts of armies and garrisons.

They are stored in a ``units`` JSONB column, keyed by unit in the pack's units.yaml.
Rows are handed out with them flattened (``row["spear_levies"]``), with 0 for units
the row has none of. Updates take unit keys as keywords the same way.
"""

from __future__ import annotations

import json

from bot.game import game


def flatten(record) -> dict:
    row = dict(record)
    units = row.pop("units", None) or {}
    if isinstance(units, str):  # asyncpg returns JSONB as text
        units = json.loads(units)
    return dict.fromkeys(game().units, 0) | units | row


def _pack(fields: dict, columns: set[str]) -> dict:
    """Column values to write, with all unit counts gathered under ``units``."""
    units = {k: v for k, v in fields.items() if k not in columns}
    unknown = sorted(set(units) - set(game().units))
    if unknown:
        raise ValueError(f"not a column or unit: {', '.join(unknown)}")
    packed = {k: v for k, v in fields.items() if k in columns}
    return packed | ({"units": json.dumps(units)} if units else {})


def update_sql(table: str, key: str, fields: dict, columns: set[str]):
    """(sql, values) for an UPDATE of the row whose ``key`` is $1."""
    packed = _pack(fields, columns)
    sets = ", ".join(
        f"units = units || ${i}::jsonb" if c == "units" else f"{c} = ${i}"
        for i, c in enumerate(packed, start=2)
    )
    return f"UPDATE {table} SET {sets} WHERE {key} = $1", list(packed.values())


def insert_sql(table: str, fields: dict, columns: set[str]):
    """(sql, values) for an INSERT, without any ON CONFLICT clause."""
    packed = _pack(fields, columns)
    marks = ", ".join(
        f"${i}::jsonb" if c == "units" else f"${i}"
        for i, c in enumerate(packed, start=1)
    )
    return (
        f"INSERT INTO {table} ({', '.join(packed)}) VALUES ({marks})",
        list(packed.values()),
    )
