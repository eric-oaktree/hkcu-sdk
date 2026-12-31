"""Integration test: every hardcoded building name in source code exists in the DB."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

BOT_DIR = Path(__file__).parent.parent.parent / "bot"


def _extract_building_names_from_source() -> dict[str, list[tuple[int, str]]]:
    """
    Walk all .py files under bot/ and collect string literals used in
    `"Name" in buildings` or `"Name" not in buildings` expressions.

    Returns {file_path: [(line_number, name), ...]}
    """
    found: dict[str, list[tuple[int, str]]] = {}

    for path in BOT_DIR.rglob("*.py"):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            # Match: <Constant> [not] In <Name 'buildings'>
            if not isinstance(node, ast.Compare):
                continue
            for op, comparator in zip(node.ops, node.comparators):
                if not isinstance(op, (ast.In, ast.NotIn)):
                    continue
                if not (
                    isinstance(comparator, ast.Name) and comparator.id == "buildings"
                ):
                    continue
                left = node.left
                if isinstance(left, ast.Constant) and isinstance(left.value, str):
                    rel = str(path.relative_to(BOT_DIR.parent.parent))
                    found.setdefault(rel, []).append((left.lineno, left.value))

    return found


async def test_all_hardcoded_building_names_exist_in_db(db_pool):
    """Every building name hardcoded in source must exist in the building_types table."""
    async with db_pool.acquire() as conn:
        rows = await conn.fetch("SELECT name FROM building_types")
    valid_names = {r["name"] for r in rows}

    source_refs = _extract_building_names_from_source()

    missing: list[str] = []
    for file_path, refs in sorted(source_refs.items()):
        for line_no, name in refs:
            if name not in valid_names:
                missing.append(f"  {file_path}:{line_no}  '{name}'")

    assert not missing, (
        "Hardcoded building names not found in building_types table:\n"
        + "\n".join(missing)
        + f"\n\nValid names: {sorted(valid_names)}"
    )
