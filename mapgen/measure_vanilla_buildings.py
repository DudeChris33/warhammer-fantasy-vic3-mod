#!/usr/bin/env python3
"""Measure vanilla's starting building levels per type (#12166) and its production-method mix (#14384).

Reads the vanilla install's ``common/history/buildings`` (read-only) and writes two generated files in
``mapgen/config/building_history/``: ``vanilla_buildings.json``, which ``generate_building_history.py`` reads as the two
caps of the parity rule (README there) and ``validate_building_history.py`` re-checks; and ``vanilla_pm_mix.json``, the
start methods per production method group that the generator's mix pass copies (README there). Never hand-edit either:
re-run this script after a game patch (``--check`` fails until then).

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

The method mix (#14384) counts every ``create_building`` block (monuments left out) of a tag whose techs and laws
resolve from vanilla's ``common/history/countries``, read by a tolerant runner: an effect it cannot read is skipped,
an ``if`` whose limit is not ``is_country_type`` is read through, and ``add_era_researched = era_N`` grants every tech of
era N (a guess: ``docs/effects.log`` says only ``add_era_researched = era``). Per group of the building, in order, the
**stratum** is the list of the group's methods the owner may use (``building_history.pm_gate``, which sees the methods
already picked for the block); the pick is the method the block names, else the engine's default-first pick. A named
method the owner may not use is counted in ``named_locked`` and left out of the shares; a stratum with fewer than two
methods is no choice and is left out.

Usage::

    python mapgen/measure_vanilla_buildings.py            # write both JSON files
    python mapgen/measure_vanilla_buildings.py --check    # exit 1 if either differs from a fresh measurement
    python mapgen/measure_vanilla_buildings.py --selftest # both rules on synthetic input (no install needed)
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
MIX_OUT = OUT.with_name("vanilla_pm_mix.json")
MONUMENT_FILE = "08_monuments.txt"
RULE = ("holding = (state, region_state tag); a create_building block's level = the sum of every add_ownership entry's "
        "levels (country, building, company), else its level; two blocks of one type in one holding count once, at "
        "the larger level (effects.log create_building); if-blocks read through; monuments (08_monuments.txt) left out")
MIX_RULE = ("per create_building block (monuments left out) of a tag whose techs and laws resolve (tolerant runner; "
            "add_era_researched = every tech of that era, a guess): per group in order, stratum = the group's methods "
            "pm_gate permits the owner, pick = the named method, else the default-first permitted one; a named method "
            "not permitted counts in named_locked, out of the shares; strata of fewer than two methods left out; "
            "picks = [blocks, levels]")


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


def _region_blocks(items, state: str, tag: str, out: dict, rows: list | None = None) -> None:
    for k, _, v in items:
        if k == "create_building" and isinstance(v, list):
            bid = (bh._get(v, "building") or "").strip('"')
            key = (state, tag, bid)
            out[key] = max(out.get(key, 0), _ownership_levels(v))
            if rows is not None:
                apm = bh._get(v, "activate_production_methods")
                rows.append((state, tag, bid, _ownership_levels(v),
                             [x.strip('"') for x in bh._bare(apm)] if isinstance(apm, list) else []))
        elif k == "if" and isinstance(v, list):
            _region_blocks([i for i in v if i[0] != "limit"], state, tag, out, rows)


def _state_blocks(items, out: dict, rows: list | None = None) -> None:
    for k, _, v in items:
        if not isinstance(v, list):
            continue
        if k and k.startswith("s:"):
            for rk, _, rv in v:
                if rk and rk.startswith("region_state:") and isinstance(rv, list):
                    _region_blocks(rv, k[2:], rk[len("region_state:"):], out, rows)
                elif rk == "if" and isinstance(rv, list):
                    _state_blocks([("s:" + k[2:], "=", [i for i in rv if i[0] != "limit"])], out, rows)
        elif k == "if":
            _state_blocks([i for i in v if i[0] != "limit"], out, rows)


def holdings(texts: list[str]) -> dict[tuple[str, str, str], int]:
    """``{(state, tag, building): level}`` over the given history texts, by the counting rule (monuments included)."""
    out: dict[tuple[str, str, str], int] = {}
    for text in texts:
        root = next((v for k, _, v in bh.parse(text) if k == "BUILDINGS" and isinstance(v, list)), [])
        _state_blocks(root, out)
    return out


def block_rows(texts: list[str]) -> list[tuple[str, str, str, int, list[str]]]:
    """Every ``create_building`` block as ``(state, tag, building, levels, named methods)``, in file order."""
    rows: list = []
    for text in texts:
        root = next((v for k, _, v in bh.parse(text) if k == "BUILDINGS" and isinstance(v, list)), [])
        _state_blocks(root, {}, rows)
    return rows


def _run_tolerant(items, ctype, techs: set, laws: dict, defs, law_groups, eras, stack: tuple = ()) -> None:
    """``building_history._run_effects`` without its refusals: vanilla's setup uses effects it cannot read, which gate
    nothing a start building needs; ``add_era_researched = era_N`` grants every tech of era N (a guess)."""
    last_if = None
    for k, _, v in items:
        prev, last_if = last_if, None
        if k == "add_technology_researched" and isinstance(v, str):
            techs.add(v)
        elif k == "add_era_researched" and isinstance(v, str) and v.startswith("era_") and v[4:].isdigit():
            techs.update(t for t, e in eras.items() if e == int(v[4:]))
        elif k == "activate_law" and isinstance(v, str) and v.startswith("law_type:"):
            law = v[len("law_type:"):]
            laws[law_groups.get(law, law)] = law
        elif k == "if" and isinstance(v, list):
            lim = bh._get(v, "limit")
            last_if = (ctype == lim[0][2] if isinstance(lim, list) and len(lim) == 1 and lim[0][0] == "is_country_type"
                       and isinstance(lim[0][2], str) else True)
            if last_if:
                _run_tolerant([i for i in v if i[0] != "limit"], ctype, techs, laws, defs, law_groups, eras, stack)
        elif k == "else" and isinstance(v, list):
            if prev is False:
                _run_tolerant(v, ctype, techs, laws, defs, law_groups, eras, stack)
        elif isinstance(v, str) and v == "yes" and k in defs and k not in stack:
            _run_tolerant(defs[k], ctype, techs, laws, defs, law_groups, eras, stack + (k,))


def vanilla_tags(common: Path) -> dict[str, bh.TagState]:
    """``{tag: TagState}`` for every ``c:TAG`` block of vanilla's ``common/history/countries``, by the tolerant runner."""
    eras = bh.load_tech_eras(common / "technology" / "technologies")
    law_groups = bh.load_law_groups(common / "laws")
    defs = bh.load_effect_defs(common / "scripted_effects")
    ctypes = bh.load_country_types(common / "country_definitions")
    out: dict[str, bh.TagState] = {}
    for p in sorted((common / "history" / "countries").glob("*.txt")):
        for k, _, v in bh.parse(p.read_text(encoding="utf-8-sig")):
            if k != "COUNTRIES" or not isinstance(v, list):
                continue
            for ck, _, cv in v:
                if ck and ck.startswith("c:") and isinstance(cv, list):
                    techs: set[str] = set()
                    laws: dict[str, str] = {}
                    _run_tolerant(cv, ctypes.get(ck[2:]), techs, laws, defs, law_groups, eras)
                    out[ck[2:]] = bh.TagState(frozenset(techs), frozenset(laws.values()), True)
    return out


def strata(rows, buildings: dict, groups: dict, pms: dict, tags: dict, monuments: set[str]) -> dict[str, dict]:
    """``{group: {"named_locked": n, "strata": [{"permitted": [...], "picks": {pm: [blocks, levels]}}]}}`` by the
    method-mix rule (module docstring); groups and strata sorted, groups with nothing to record left out."""
    acc: dict[str, dict] = {}
    for _state, tag, bid, levels, named in rows:
        b, ts = buildings.get(bid), tags.get(tag)
        if b is None or ts is None or bid in monuments:
            continue
        chosen: list[str] = []
        for g in b.groups:
            cands = [m for m in groups.get(g, []) if m in pms]
            permitted = [m for m in cands if bh.pm_gate(pms[m], ts, set(chosen)) is None]
            row = acc.setdefault(g, {"named_locked": 0, "strata": {}})
            pick = next((m for m in named if m in cands), None)
            if pick is not None and pick not in permitted:
                row["named_locked"] += 1
                chosen.append(pick)
                continue
            if pick is None:
                ordered = [m for m in cands if pms[m].is_default] + [m for m in cands if not pms[m].is_default]
                pick = next((m for m in ordered if m in permitted), None)
                if pick is None:
                    continue
            chosen.append(pick)
            if len(permitted) >= 2:
                cell = row["strata"].setdefault(tuple(permitted), {}).setdefault(pick, [0, 0])
                cell[0] += 1
                cell[1] += levels
    out: dict[str, dict] = {}
    for g in sorted(acc):
        st = acc[g]["strata"]
        if st or acc[g]["named_locked"]:
            out[g] = {"named_locked": acc[g]["named_locked"],
                      "strata": [{"permitted": list(p), "picks": dict(sorted(st[p].items()))} for p in sorted(st)]}
    return out


def measure_mix(vanilla: Path) -> dict:
    c = vanilla / "common"
    mon = c / "buildings" / MONUMENT_FILE
    monuments = {k for k, _, v in bh.parse(mon.read_text(encoding="utf-8-sig")) if isinstance(v, list)} if mon.exists() else set()
    rows = block_rows([p.read_text(encoding="utf-8-sig") for p in sorted((c / "history" / "buildings").glob("*.txt"))])
    groups = strata(rows, bh.load_buildings(c / "buildings"), bh.load_groups(c / "production_method_groups"),
                    bh.load_pms(c / "production_methods"), vanilla_tags(c), monuments)
    return {"_comment": "GENERATED by mapgen/measure_vanilla_buildings.py from the vanilla install's "
                        "common/history/buildings and common/history/countries - never hand-edit; re-run it after a game "
                        "patch. Read by generate_building_history.py's method mix (#14384): per group, the start methods "
                        "vanilla picks among those the owner may use ('permitted'), as [blocks, levels].",
            "game_version": game_version(vanilla), "rule": MIX_RULE, "groups": groups}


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


def _selftest_mix() -> None:
    """The method-mix rule on synthetic definitions: a two-method stratum, a named method the owner may not use, a
    later group gated on an earlier pick, a block naming nothing (the engine's default), an unknown tag and a monument."""
    def pm(i, techs=(), pms_in=(), default=False):
        return bh.Pm(i, tuple(techs), (), (), tuple(pms_in), (), default, 0)
    pms = {m.id: m for m in (pm("pm_a", default=True), pm("pm_b"), pm("pm_c", techs=("t_c",)),
                             pm("pm_x", default=True), pm("pm_y", pms_in=("pm_b",)))}
    groups = {"g1": ["pm_a", "pm_b", "pm_c"], "g2": ["pm_x", "pm_y"]}
    b = bh.Building("building_b", (), ("g1", "g2"), False, "", True, "", "01_industry.txt")
    tags = {"AAA": bh.TagState(frozenset(), frozenset(), True), "BBB": bh.TagState(frozenset({"t_c"}), frozenset(), True)}
    rows = [("S1", "AAA", "building_b", 3, ["pm_b", "pm_y"]), ("S2", "AAA", "building_b", 1, []),
            ("S3", "AAA", "building_b", 2, ["pm_c", "pm_x"]), ("S4", "BBB", "building_b", 5, ["pm_c"]),
            ("S5", "ZZZ", "building_b", 9, ["pm_b"]), ("S6", "AAA", "building_wonder", 1, [])]
    got = strata(rows, {"building_b": b}, groups, pms, tags, {"building_wonder"})
    assert got == {"g1": {"named_locked": 1, "strata": [
                       {"permitted": ["pm_a", "pm_b"], "picks": {"pm_a": [1, 1], "pm_b": [1, 3]}},
                       {"permitted": ["pm_a", "pm_b", "pm_c"], "picks": {"pm_c": [1, 5]}}]},
                   "g2": {"named_locked": 0, "strata": [{"permitted": ["pm_x", "pm_y"], "picks": {"pm_y": [1, 3]}}]}}, got
    eras = {"t_1": 1, "t_2": 2}
    techs: set[str] = set()
    laws: dict[str, str] = {}
    _run_tolerant(bh.parse("add_era_researched = era_1 mystery = yes if = { limit = { always = yes } "
                           "activate_law = law_type:law_x }"), None, techs, laws, {}, {"law_x": "lg"}, eras)
    assert techs == {"t_1"} and laws == {"lg": "law_x"}, (techs, laws)


def selftest() -> None:
    _selftest_mix()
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
    mode.add_argument("--check", action="store_true", help="exit 1 if either committed JSON differs from a fresh measurement")
    mode.add_argument("--selftest", action="store_true", help="check the counting and method-mix rules on synthetic input")
    ap.add_argument("--vanilla", type=Path, default=VANILLA_ROOT, help="the Victoria 3 install's game folder")
    args = ap.parse_args(argv)
    if args.selftest:
        selftest()
        print("measure_vanilla_buildings: selftest ok")
        return 0
    outs = {OUT: render(measure(args.vanilla)), MIX_OUT: render(measure_mix(args.vanilla))}
    if args.check:
        stale = [p for p, text in outs.items()
                 if (p.read_text(encoding="utf-8").replace("\r\n", "\n") if p.exists() else None) != text]
        for p in stale:
            print(f"ERROR: {p.relative_to(MOD_ROOT).as_posix()} is stale or missing -- run "
                  "mapgen/measure_vanilla_buildings.py", file=sys.stderr)
        if stale:
            return 1
        print("measure_vanilla_buildings: current")
        return 0
    for p, text in outs.items():
        p.write_bytes(text.encode("utf-8"))
    doc, mix = json.loads(outs[OUT]), json.loads(outs[MIX_OUT])
    print(f"measure_vanilla_buildings: wrote {OUT.relative_to(MOD_ROOT).as_posix()} ({len(doc['types'])} types, "
          f"{doc['total_levels']:,} levels, {doc['game_version']}) and {MIX_OUT.relative_to(MOD_ROOT).as_posix()} "
          f"({len(mix['groups'])} groups, {sum(len(g['strata']) for g in mix['groups'].values())} strata, "
          f"{sum(g['named_locked'] for g in mix['groups'].values())} named methods locked)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
