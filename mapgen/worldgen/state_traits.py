"""Per-state traits from the hand-authored ``mapgen/config/state_traits.json`` (board #10270).

One place for what ``generate_land_regions.py`` (emits ``traits = { ... }``) and
``validate_map.py`` (re-checks the emitted files) both need.

The file
--------
Hand-authored: edited deliberately, regenerated through (``generate_land_regions.py``), never
inferred from generator output. Shape::

    {"_comment": "...",
     "states": [{"state": "STATE_X", "anchor": [x, y], "traits": ["state_trait_..."],
                 "source": "...", "note": "..."}]}

* **Identity**: ``state`` is the canon ``STATE_<NAME>`` key and ``anchor`` the state's naming
  anchor from ``mapgen/config/land_regions_worksheet.csv``, verified by exact equality
  (:func:`check_state_traits`), the same identity ``land_economics_worksheet.csv`` and
  ``climate_overrides.json`` use. Never the transient STATE number, never a province colour.
  A stale row is fixed by hand; there is no auto-rekey.
* **Traits**: a non-empty list of ``state_trait_*`` ids, each defined in this mod's
  ``common/state_traits/*.txt`` (the folder is ``replace_paths``-blanked, so vanilla's ids do
  not load). Emitted in row order, one row per state, a trait at most once per row.
* **source** (required) cites why the state carries the traits; ``note`` is free text.
* Rows name drawn land states only: a sea state, an out-of-scope placeholder or an unknown key
  is an error. An absent file means no state carries a trait.

Deterministic: pure file inputs, authored order.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import NamedTuple

from . import land_economics, schema

_KEY_RE = re.compile(r"^STATE_[A-Z0-9_]+$")
_EDIT_HINT = "edit state_traits.json by hand"


class TraitRow(NamedTuple):
    state_key: str
    anchor: tuple[int, int]
    traits: tuple[str, ...]
    source: str
    note: str
    index: int  # position in ``states``, for messages


def load_state_traits(path: Path) -> dict[str, TraitRow]:
    """``state key -> TraitRow`` in file order. Raises ``schema.SchemaError`` (file name plus
    row index) on any structural problem; see the module docstring for the contract."""
    name = path.name
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise schema.SchemaError(f"{name}: not valid JSON ({exc})") from None
    if not isinstance(data, dict) or not isinstance(data.get("states"), list):
        raise schema.SchemaError(f"{name}: expected an object with a 'states' list")
    rows: dict[str, TraitRow] = {}
    for i, raw in enumerate(data["states"]):
        where = f"{name} states[{i}]"
        if not isinstance(raw, dict):
            raise schema.SchemaError(f"{where}: expected an object")
        key = raw.get("state")
        if not isinstance(key, str) or not _KEY_RE.match(key):
            raise schema.SchemaError(f"{where}: state {key!r} must match STATE_<UPPERCASE_NAME>")
        where = f"{where} {key}"
        anchor = raw.get("anchor")
        if (not isinstance(anchor, list) or len(anchor) != 2
                or not all(isinstance(v, int) and not isinstance(v, bool) for v in anchor)):
            raise schema.SchemaError(f"{where}: anchor must be a pair of integers [x, y], got {anchor!r}")
        traits = raw.get("traits")
        if not isinstance(traits, list) or not traits:
            raise schema.SchemaError(f"{where}: traits must be a non-empty list of trait ids")
        if not all(isinstance(t, str) and t for t in traits):
            raise schema.SchemaError(f"{where}: every trait must be a non-empty string, got {traits!r}")
        dupes = sorted({t for t in traits if traits.count(t) > 1})
        if dupes:
            raise schema.SchemaError(f"{where}: traits lists {dupes} more than once")
        source = raw.get("source")
        if not isinstance(source, str) or not source.strip():
            raise schema.SchemaError(f"{where}: source is required (why the state carries these traits)")
        note = raw.get("note", "")
        if not isinstance(note, str):
            raise schema.SchemaError(f"{where}: note must be a string")
        if key in rows:
            raise schema.SchemaError(f"{where}: duplicate row (first at states[{rows[key].index}])")
        rows[key] = TraitRow(key, (anchor[0], anchor[1]), tuple(traits), source, note, i)
    return rows


def load_trait_ids(state_traits_dir: Path) -> frozenset[str]:
    """Every top-level ``state_trait_<name> = {`` id defined under ``state_traits_dir``."""
    ids: set[str] = set()
    for path in sorted(state_traits_dir.glob("*.txt")):
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        ids.update(k for k in land_economics._top_level_blocks(text) if k.startswith("state_trait_"))
    return frozenset(ids)


def check_state_traits(
    rows: dict[str, TraitRow],
    identity: dict[str, "land_economics.StateIdentity"],
    sea_keys: frozenset[str] | set[str],
    trait_ids: frozenset[str] | set[str],
) -> list[str]:
    """Errors for every row whose key is a sea state, an out-of-scope placeholder or unknown, whose
    anchor is not the state's naming anchor, or that names a trait not in ``trait_ids``."""
    errors: list[str] = []
    for key, row in rows.items():
        where = f"state_traits.json states[{row.index}] {key}"
        if key in sea_keys:
            errors.append(f"{where}: is a sea state; traits are for drawn land states - {_EDIT_HINT}")
        elif key not in identity:
            errors.append(f"{where}: not a state of the current map - {_EDIT_HINT}")
        elif identity[key].placeholder:
            errors.append(f"{where}: is an out-of-scope placeholder state - {_EDIT_HINT}")
        elif identity[key].anchor != row.anchor:
            have = identity[key].anchor
            errors.append(f"{where}: anchor [{row.anchor[0]}, {row.anchor[1]}] is not the state's naming anchor "
                          f"{'(none)' if have is None else f'[{have[0]}, {have[1]}]'} - {_EDIT_HINT}")
        unknown = [t for t in row.traits if t not in trait_ids]
        if unknown:
            errors.append(f"{where}: trait(s) {unknown} are not defined under common/state_traits/ - {_EDIT_HINT}")
    return errors
