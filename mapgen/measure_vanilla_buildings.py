#!/usr/bin/env python3
"""Measure vanilla's starting building levels per type: world total and largest holding (#12166).

Reads the vanilla install's ``common/history/buildings`` (read-only) and writes the generated
``mapgen/config/building_history/vanilla_buildings.json``, which ``generate_building_history.py`` reads as the two
caps of the parity rule (README there) and ``validate_building_history.py`` re-checks. Never hand-edit the JSON: re-run
this script after a game patch (``--check`` fails until then).

The counting rule (the same one the generator and the verifier apply to our own files):

* a **holding** is one ``s:STATE = { region_state:TAG = { ... } }`` pair, what ``create_building`` scopes;
* a ``create_building`` block's level is the sum of every ``add_ownership`` entry's ``levels`` (``country``,
  ``building`` and ``company`` owners alike; an owner's ``region`` is where the owner building sits, the levels belong
  to the block's own state), or its ``level`` when it has no ownership (``docs/effects.log`` create_building: the two
  are mutually exclusive);
* two blocks of one type in one holding count once, at the larger level (``docs/effects.log``: a create_building on a
  state that already has the building takes "the maximum between the scripted level and the level of the existing
  building"; 4 vanilla holdings on 1.15.2, not verified in game);
* ``if = { limit = ... }`` blocks are read through, at state or holding level (vanilla gates DLC monuments that way);
* monuments (``common/buildings/08_monuments.txt``) are left out: they are one-off wonders, and the mod defines none.

Usage::

    python mapgen/measure_vanilla_buildings.py            # write the JSON
    python mapgen/measure_vanilla_buildings.py --check    # exit 1 if the JSON differs from a fresh measurement
    python mapgen/measure_vanilla_buildings.py --selftest # the counting rule on a synthetic text (no install needed)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from measure_vanilla_frame import VANILLA_ROOT  # noqa: E402
from worldgen import building_history as bh  # noqa: E402

MOD_ROOT = Path(__file__).resolve().parent.parent
OUT = MOD_ROOT / "mapgen" / "config" / "building_history" / "vanilla_buildings.json"
MONUMENT_FILE = "08_monuments.txt"
RULE = ("holding = (state, region_state tag); a create_building block's level = the sum of every add_ownership entry's "
        "levels (country, building, company), else its level; two blocks of one type in one holding count once, at "
        "the larger level (effects.log create_building); if-blocks read through; monuments (08_monuments.txt) left out")


def _ownership_levels(block) -> int:
    total = 0
    for k, _, v in block:
        if k == "add_ownership" and isinstance(v, list):
            for _, _, owner in v:
                if isinstance(owner, list):
                    lv = bh._get(owner, "levels")
                    total += int(lv) if isinstance(lv, str) else 0
    lvl = bh._get(block, "level")
    if isinstance(lvl, str) and lvl.lstrip("-").isdigit():
        total += int(lvl)
    return total


def _region_blocks(items, state: str, tag: str, out: dict) -> None:
    for k, _, v in items:
        if k == "create_building" and isinstance(v, list):
            bid = (bh._get(v, "building") or "").strip('"')
            key = (state, tag, bid)
            out[key] = max(out.get(key, 0), _ownership_levels(v))
        elif k == "if" and isinstance(v, list):
            _region_blocks([i for i in v if i[0] != "limit"], state, tag, out)


def _state_blocks(items, out: dict) -> None:
    for k, _, v in items:
        if not isinstance(v, list):
            continue
        if k and k.startswith("s:"):
            for rk, _, rv in v:
                if rk and rk.startswith("region_state:") and isinstance(rv, list):
                    _region_blocks(rv, k[2:], rk[len("region_state:"):], out)
                elif rk == "if" and isinstance(rv, list):
                    _state_blocks([("s:" + k[2:], "=", [i for i in rv if i[0] != "limit"])], out)
        elif k == "if":
            _state_blocks([i for i in v if i[0] != "limit"], out)


def holdings(texts: list[str]) -> dict[tuple[str, str, str], int]:
    """``{(state, tag, building): level}`` over the given history texts, by the counting rule (monuments included)."""
    out: dict[tuple[str, str, str], int] = {}
    for text in texts:
        root = next((v for k, _, v in bh.parse(text) if k == "BUILDINGS" and isinstance(v, list)), [])
        _state_blocks(root, out)
    return out


def tabulate(hold: dict[tuple[str, str, str], int], monuments: set[str]) -> dict[str, dict]:
    """``{building: {total, largest, largest_at, holdings}}``, monuments left out; ``largest_at`` ties to the smallest key."""
    types: dict[str, dict] = {}
    for (state, tag, bid), lv in sorted(hold.items()):
        if bid in monuments or lv <= 0:
            continue
        row = types.setdefault(bid, {"total": 0, "largest": 0, "largest_at": "", "holdings": 0})
        row["total"] += lv
        row["holdings"] += 1
        if lv > row["largest"]:
            row["largest"], row["largest_at"] = lv, f"{state}/{tag}"
    return dict(sorted(types.items()))


def game_version(vanilla: Path) -> str:
    p = vanilla.parent / "launcher" / "launcher-settings.json"
    try:
        return str(json.loads(p.read_text(encoding="utf-8-sig")).get("version", "unknown"))
    except (OSError, ValueError):
        return "unknown"


def measure(vanilla: Path) -> dict:
    hist = vanilla / "common" / "history" / "buildings"
    if not hist.is_dir():
        raise SystemExit(f"measure_vanilla_buildings: no vanilla install at {vanilla} (needs common/history/buildings)")
    mon = vanilla / "common" / "buildings" / MONUMENT_FILE
    monuments = {k for k, _, v in bh.parse(mon.read_text(encoding="utf-8-sig")) if isinstance(v, list)} if mon.exists() else set()
    hold = holdings([p.read_text(encoding="utf-8-sig") for p in sorted(hist.glob("*.txt"))])
    types = tabulate(hold, monuments)
    return {"_comment": "GENERATED by mapgen/measure_vanilla_buildings.py from the vanilla install's "
                        "common/history/buildings - never hand-edit; re-run it after a game patch. Read by "
                        "generate_building_history.py and validate_building_history.py as the parity caps (#12166): "
                        "'total' is the world cap of a type, 'largest' the cap of one (state, owner) holding.",
            "game_version": game_version(vanilla), "rule": RULE,
            "total_levels": sum(r["total"] for r in types.values()), "types": types}


def render(doc: dict) -> str:
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"


SELFTEST_TEXT = """BUILDINGS = {
	s:STATE_A = {
		region_state:AAA = {
			create_building = {
				building = "building_farm"
				add_ownership = {
					building = { type = "building_manor_house" country = "c:AAA" levels = 3 region = "STATE_A" }
					building = { type = "building_farm" country = "c:AAA" levels = 2 region = "STATE_A" }
					company = { type = company_x country = "c:AAA" levels = 1 }
				}
			}
			create_building = { building = "building_mill" add_ownership = { country = { country = "c:AAA" levels = 4 } } }
			create_building = { building = "building_mill" add_ownership = { country = { country = "c:AAA" levels = 2 } } }
			if = { limit = { has_dlc_feature = x } create_building = { building = "building_wonder" level = 1 } }
		}
		region_state:BBB = {
			create_building = { building = "building_farm" add_ownership = { building = { type = "building_manor_house" country = "c:CCC" levels = 9 region = "STATE_Z" } } }
		}
	}
	if = {
		limit = { always = yes }
		s:STATE_B = { region_state:AAA = { create_building = { building = "building_mill" level = 7 } } }
	}
}
"""


def selftest() -> None:
    hold = holdings([SELFTEST_TEXT])
    assert hold == {("STATE_A", "AAA", "building_farm"): 6, ("STATE_A", "AAA", "building_mill"): 4,
                    ("STATE_A", "AAA", "building_wonder"): 1, ("STATE_A", "BBB", "building_farm"): 9,
                    ("STATE_B", "AAA", "building_mill"): 7}, hold
    types = tabulate(hold, {"building_wonder"})
    assert types == {"building_farm": {"total": 15, "largest": 9, "largest_at": "STATE_A/BBB", "holdings": 2},
                     "building_mill": {"total": 11, "largest": 7, "largest_at": "STATE_B/AAA", "holdings": 2}}, types


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="exit 1 if the committed JSON differs from a fresh measurement")
    mode.add_argument("--selftest", action="store_true", help="check the counting rule on a synthetic text")
    ap.add_argument("--vanilla", type=Path, default=VANILLA_ROOT, help="the Victoria 3 install's game folder")
    args = ap.parse_args(argv)
    if args.selftest:
        selftest()
        print("measure_vanilla_buildings: selftest ok")
        return 0
    text = render(measure(args.vanilla))
    if args.check:
        have = OUT.read_text(encoding="utf-8").replace("\r\n", "\n") if OUT.exists() else None
        if have != text:
            print(f"ERROR: {OUT.relative_to(MOD_ROOT).as_posix()} is stale or missing -- run "
                  "mapgen/measure_vanilla_buildings.py", file=sys.stderr)
            return 1
        print("measure_vanilla_buildings: current")
        return 0
    OUT.write_bytes(text.encode("utf-8"))
    doc = json.loads(text)
    print(f"measure_vanilla_buildings: wrote {OUT.relative_to(MOD_ROOT).as_posix()} ({len(doc['types'])} types, "
          f"{doc['total_levels']:,} levels, {doc['game_version']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
