#!/usr/bin/env python3
"""Write starting pops into ``common/history/pops/NN_*.txt`` and per-country
wealth/literacy into ``common/history/population/NN_*.txt``.

Reads the hand-authored ``mapgen/config/pop_history/*.json`` (see its README), the
emitted ``common/history/states`` (which (state, owner) pairs the game creates),
``common/country_definitions``, ``common/cultures``, ``common/religions`` and
``common/pop_types``, and for the ``barracks_staff`` carve (#8465) the emitted
``common/history/military_formations``, ``common/combat_unit_types``, ``common/production_methods`` and
NPops ``WORKING_ADULT_RATIO_BASE`` (the mod's defines, else the vanilla install's, read-only); so it runs
again after ``generate_military_history.py``. Writes one file per land ``map_data/state_regions/NN_*.txt``
in each of the two history folders. Rules (exact integer splits, skipped owners
and cultures, dropped small pops, stable ordering) are in
``worldgen/pop_history.py``. Output is UTF-8 with a BOM and LF endings, like the
sibling generated files. A generated file set: never hand-edit it.

Usage::

    python mapgen/generate_pop_history.py                   # write both history folders
    python mapgen/generate_pop_history.py --check           # exit 1 if stale or invalid
    python mapgen/generate_pop_history.py --refresh-weights # rebuild config/pop_history/state_weights.json
    python mapgen/generate_pop_history.py --report-md PATH  # also write the review-sheet tables
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from worldgen import pop_history as ph  # noqa: E402
from worldgen import state_history as sh  # noqa: E402

MOD_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = MOD_ROOT / "mapgen" / "config" / "pop_history"
BOM = b"\xef\xbb\xbf"


def load_world(root: Path) -> ph.World:
    ownership = json.loads((root / "mapgen" / "derived" / "state_ownership.json").read_text(encoding="utf-8"))
    history = {p.name: sh.parse_history_text(p.read_text(encoding="utf-8-sig"))
               for p in sorted((root / "common" / "history" / "states").glob("*.txt"))}
    return ph.World(
        states_by_file=sh.load_states_by_file(root / "map_data" / "state_regions"),
        ownership=ownership,
        history=history,
        countries=ph.load_countries(root / "common" / "country_definitions"),
        cultures=ph.load_cultures(root / "common" / "cultures"),
        religions=ph.load_ids(root / "common" / "religions"),
        pop_types=ph.load_ids(root / "common" / "pop_types"),
        slavery=ph.load_slavery(root / "mapgen" / "config" / "country_history"),
        homelands={k: v for p in sorted((root / "common" / "history" / "states").glob("*.txt"))
                   for k, v in sh.parse_homelands(p.read_text(encoding="utf-8-sig")).items()},
        battalions=ph.load_battalions(root / "common" / "history" / "military_formations"),
        manpower=ph.load_manpower(root / "common" / "combat_unit_types"),
        pm_ratios=ph.load_profession_ratios(root / "common" / "production_methods"),
        adult_ratio=_working_adult_ratio(root),
        pop_type_adult_ratio=ph.load_pop_type_adult_ratios(root / "common" / "pop_types"),
    )


def _working_adult_ratio(root: Path):
    """NPops ``WORKING_ADULT_RATIO_BASE``: the mod's ``common/defines`` if it sets it, else vanilla's
    ``00_defines.txt`` (read-only); ``None`` when neither is on disk (the barracks carve then refuses)."""
    mod = ph.load_define(sorted((root / "common" / "defines").glob("*.txt")), "WORKING_ADULT_RATIO_BASE")
    if mod is not None:
        return mod
    from measure_vanilla_frame import VANILLA_ROOT  # deferred: only for this one define
    return ph.load_define([VANILLA_ROOT / "common" / "defines" / "00_defines.txt"], "WORKING_ADULT_RATIO_BASE")


def build(root: Path, config_dir: Path) -> tuple[ph.Config, ph.World, ph.Plan, dict[str, str], dict[str, str]]:
    cfg = ph.load_config(config_dir)
    world = load_world(root)
    p = ph.plan(cfg, world)
    pops, population = ph.render_all(p)
    return cfg, world, p, pops, population


def _read(path: Path) -> str | None:
    return sh.normalize_text(path.read_text(encoding="utf-8")) if path.exists() else None


def run(root: Path, config_dir: Path, check: bool, report_md: Path | None = None) -> int:
    cfg, world, p, pops, population = build(root, config_dir)
    errors = ph.invariants(p, cfg) + ph.check_texts(pops, population, world)
    print(ph.summary(p, cfg))
    if report_md is not None:
        report_md.write_text(markdown_report(cfg, world, p), encoding="utf-8")
    out = {root / "common" / "history" / "pops": pops, root / "common" / "history" / "population": population}
    if check:
        for folder, texts in out.items():
            for name, text in sorted(texts.items()):
                if _read(folder / name) != text:
                    errors.append(f"{folder.relative_to(root)}/{name} is stale -- run generate_pop_history.py")
    else:
        if errors:
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1
        for folder, texts in out.items():
            folder.mkdir(parents=True, exist_ok=True)
            for name, text in sorted(texts.items()):
                (folder / name).write_bytes(BOM + text.encode("utf-8"))
        print(f"wrote {sum(len(t) for t in out.values())} files")
    for e in errors:
        print(f"ERROR: {e}", file=sys.stderr)
    return 1 if errors else 0


def markdown_report(cfg: ph.Config, world: ph.World, p: ph.Plan) -> str:
    """The review sheet: calibration table, top states per region file, overrides,
    wealth/literacy, skips and drops."""
    L: list[str] = [f"## Scale factor\n\ngame total = canon-scale figure x {cfg.scale}; minimum pop size {cfg.min_pop}.\n"]
    tot: dict[str, int] = {}
    uno = [u for u in p.units if u.tag == sh.UNO_TAG]
    for u in p.units:
        if u.tag != sh.UNO_TAG:
            tot[u.tag] = tot.get(u.tag, 0) + u.allot
    L += ["## Calibration (tags that own states)\n", "| Tag | Canon-scale | Game total | Confidence | Source |", "|---|---|---|---|---|"]
    for tag in sorted(tot):
        c = cfg.calib[tag]
        L.append(f"| {tag} | {c['canon']:,} | {tot[tag]:,} | {c['confidence']} | {c['source']} |")
    if uno and cfg.unclaimed:
        uc = cfg.unclaimed
        L += [f"\n## Unclaimed land (c:{sh.UNO_TAG}, outside calibration)\n",
              f"{len(uno)} states x {uc['culture']} {uc['size']:,} = {sum(u.allot for u in uno):,} people "
              f"(`calibration.json` `unclaimed_pop`; {uc['source']}). Not counted in the tag totals above.\n"]
    L.append("\n## Ten most populous states per region\n")
    for fname, us in p.files.items():
        top = sorted((u for u in us if u.tag != sh.UNO_TAG), key=lambda u: (-u.allot, u.key, u.tag))[:10]
        L.append(f"**{fname[:-4]}**\n")
        if not top:
            L.append("_no owned states_\n")
            continue
        L += ["| State | Owner | Population |", "|---|---|---|"]
        L += [f"| {u.key} | {u.tag} | {u.allot:,} |" for u in top]
        L.append("")
    L += ["## Distribution overrides\n", "| State | Tag | Override | Source | Why |", "|---|---|---|---|---|"]
    for o in cfg.dist_overrides:
        v = f"x{o['multiplier']}" if "multiplier" in o else f"share {o['share']}"
        L.append(f"| {o['key']} | {o.get('tag', '')} | {v} | {o['source']} | {o['why']} |")
    L += ["\n## Culture / religion overrides\n", "| State | Mode | Culture | Religion | Pop type | Share % | Source |", "|---|---|---|---|---|---|---|"]
    for tag, e in sorted(cfg.tag_mixes.items()):
        for m in e:
            L.append(f"| (all {tag}) | tag mix | {m['culture']} | {m.get('religion', '')} | {m.get('pop_type', '')} | {m['share']} | {m.get('source', '')} |")
    for o in cfg.state_mixes:
        for m in o["mix"]:
            L.append(f"| {o['key']} | {o['mode']} | {m['culture']} | {m.get('religion', '')} | {m.get('pop_type', '')} | {m['share']} | {m['source']} |")
    for (tag, cu), rules in sorted(cfg.religion_splits.items()):
        for r in rules:
            # share is percent of the culture's people in the tag, not of the state
            L.append(f"| (all {tag}) | religion split | {cu} | {r['religion']} | | {r['share']} | {r['source']} |")
    for (key, cu), rules in sorted(cfg.state_religion_splits.items()):
        for r in rules:
            L.append(f"| {key} | religion split | {cu} | {r['religion']} | | {r['share']} | {r['source']} |")
    L += ["\n## Barracks carve (#8465)\n", "| State | Owner | Battalions | Officers | Soldiers |", "|---|---|---|---|---|"]
    L += [f"| {k} | {t} | {b} | {o:,} | {s:,} |" for k, t, b, o, s in p.barracks] or ["| _none_ | | | | |"]
    L += ["\n## Wealth / literacy\n", "| Tag | Wealth | Literacy | Why |", "|---|---|---|---|"]
    for tag in sorted(set(tot) | ({sh.UNO_TAG} if uno else set())):
        e = cfg.population[tag]
        L.append(f"| {tag} | {e['wealth']} | {e['literacy']} | {e['why']} |")
    L.append("\n## Skipped and dropped\n")
    L.append("**Skipped owners (no country definition):** " + (", ".join(f"{k}/{t}" for k, t in p.skipped_owners) or "none"))
    sk = [(u, s, r) for u in p.units for s, r in u.skipped]
    L.append("\n**Skipped pops:**\n")
    L += [f"- {u.key}/{u.tag}: {s.culture} {s.size:,} ({r})" for u, s, r in sk] or ["- none"]
    dr = [(u, d) for u in p.units for d in u.dropped]
    L.append(f"\n**Dropped (< {cfg.min_pop}):**\n")
    L += [f"- {u.key}/{u.tag}: {d.culture} {d.size}" for u, d in dr] or ["- none"]
    L += ["", "**Warnings:**", ""] + ([f"- {w}" for w in p.warnings] or ["- none"])
    return "\n".join(L) + "\n"


def refresh_weights(root: Path, config_dir: Path) -> int:
    by_file = sh.load_states_by_file(root / "map_data" / "state_regions")
    doc = ph.refresh_weights(root / "map_data" / "provinces.png",
                             root / "mapgen" / "derived" / "arable_heatmap.png", by_file,
                             root / "mapgen" / "config" / "hub_worksheet.json",
                             root / "mapgen" / "config" / "canon_cities.json")
    (config_dir / "state_weights.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(doc['states'])} state weights")
    return 0


def update_fixture(fixture: Path) -> int:
    _, _, _, pops, population = build(fixture / "game", fixture / "config")
    for label, texts in (("pops", pops), ("population", population)):
        (fixture / "expected" / label).mkdir(parents=True, exist_ok=True)
        for name, text in texts.items():
            (fixture / "expected" / label / name).write_bytes(BOM + text.encode("utf-8"))
    print("fixture expected/ rewritten")
    return 0


def run_fixture_check(fixture: Path) -> None:
    """Regression-check the generator on ``mapgen/fixtures/pop_history/`` (see its
    README): golden output, determinism, exact sums and the hard errors."""
    import copy
    import shutil
    import tempfile

    cfg, world, p, pops, population = build(fixture / "game", fixture / "config")
    exp = fixture / "expected"
    for label, texts in (("pops", pops), ("population", population)):
        for name, text in texts.items():
            golden = sh.normalize_text((exp / label / name).read_text(encoding="utf-8"))
            assert golden == text, f"pop_history fixture: {label}/{name} differs from expected/ (run --update-fixture)"
    assert not ph.invariants(p, cfg) and not ph.check_texts(pops, population, world)
    again = build(fixture / "game", fixture / "config")
    assert again[3] == pops and again[4] == population, "pop_history output must be deterministic"
    by = {(u.key, u.tag): u for u in p.units}
    # split state: one region_state per owner
    assert {t for k, t in by if k == "STATE_GAMMA"} == {"MID", "REI"}
    # split-state rule (#12075): GAMMA's homelands are [middenlander, reiklander]; each owner's
    # slice drops the other's primary culture
    def cultures(u: ph.Unit) -> set[str]:
        return {x.culture for x in u.pops}

    assert cultures(by[("STATE_GAMMA", "MID")]) == {"middenlander"}, by[("STATE_GAMMA", "MID")].pops
    assert cultures(by[("STATE_GAMMA", "REI")]) == {"reiklander"}, by[("STATE_GAMMA", "REI")].pops

    def replanned(homes: list[str], swap_rei_for_uno: bool = False, row: dict | None = None) -> dict:
        w = copy.deepcopy(world)
        w.homelands["STATE_GAMMA"] = homes
        if swap_rei_for_uno:
            w.history = {f: [(k, [(sh.UNO_TAG if (k, t) == ("STATE_GAMMA", "REI") else t, pv) for t, pv in cs])
                             for k, cs in ents] for f, ents in w.history.items()}
        c = ph.load_config(fixture / "config")
        if row is not None:
            c.state_mixes = c.state_mixes + [row]
        return {(u.key, u.tag): u for u in ph.plan(c, w).units}

    # every homeland a co-owner's primary: each slice falls back to its owner's primary cultures
    fb = replanned(["reiklander"])
    assert cultures(fb[("STATE_GAMMA", "MID")]) == {"middenlander"}, fb[("STATE_GAMMA", "MID")].pops
    assert cultures(fb[("STATE_GAMMA", "REI")]) == {"reiklander"}, fb[("STATE_GAMMA", "REI")].pops
    assert sum(x.size for x in fb[("STATE_GAMMA", "MID")].pops) == fb[("STATE_GAMMA", "MID")].allot
    # an add row's base obeys the rule: MID's halfling minority on top of middenlanders, no reiklander
    added = replanned(["middenlander", "reiklander"], row={
        "key": "STATE_GAMMA", "tag": "MID", "anchor": [40, 10], "mode": "add",
        "mix": [{"culture": "halfling", "share": 10, "source": "fixture", "why": "add row on a split slice"}]})
    assert cultures(added[("STATE_GAMMA", "MID")]) == {"middenlander", "halfling"}, added[("STATE_GAMMA", "MID")].pops
    # a UNO co-owner strips nothing: MID keeps the goblin natives UNO's primary culture would name
    uno_split = replanned(["middenlander", "goblin"], swap_rei_for_uno=True)
    assert ("STATE_GAMMA", "REI") not in uno_split and ("STATE_GAMMA", sh.UNO_TAG) in uno_split
    assert cultures(uno_split[("STATE_GAMMA", "MID")]) == {"middenlander", "goblin"}, \
        uno_split[("STATE_GAMMA", "MID")].pops
    # skipped owner (no definition), skipped culture, religion override, exact-sum rounding
    assert p.skipped_owners == [("STATE_EPSILON", "XXX")], p.skipped_owners
    assert any(s.culture == "high_elf" for u in p.units for s, _ in u.skipped)
    assert any(x.religion == "cult_of_sigmar" for u in p.units for x in u.pops)
    odd = by[("STATE_ALPHA", "REI")]
    assert odd.allot % 3 and sum(x.size for x in odd.pops) + sum(x.size for x, _ in odd.skipped) \
        + sum(x.size for x in odd.dropped) == odd.allot, "rounding must keep the exact sum"
    assert ph.largest_remainder(10, [Fraction(1), Fraction(1), Fraction(1)]) == [4, 3, 3]
    assert any(u.dropped for u in p.units), "the fixture must drop a sub-minimum pop"
    # unclaimed land: one fixed goblin pop (default faith implied), outside the calibrated totals,
    # plus a POPULATION entry; a created pair left without pops is caught by check_texts
    uno = by[("STATE_BETA", sh.UNO_TAG)]
    assert [(x.culture, x.size, x.religion, x.pop_type) for x in uno.pops] == \
        [(cfg.unclaimed["culture"], cfg.unclaimed["size"], None, None)], uno.pops
    assert sh.UNO_TAG not in cfg.totals and "region_state:UNO" in pops["01_isle.txt"]
    assert any(t == sh.UNO_TAG for es in p.population.values() for t, _ in es)
    stripped = {f: ph.render_pops([u for u in us if u.tag != sh.UNO_TAG]) for f, us in p.files.items()}
    assert any("region_state:UNO is created" in e for e in ph.check_texts(stripped, population, world))

    def planned(mutate) -> ph.Plan:
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(fixture / "config", tmp / "config")
            mutate(tmp / "config")
            return ph.plan(ph.load_config(tmp / "config"), world)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def refuses(mutate, needle: str) -> None:
        try:
            planned(mutate)
        except ph.PopHistoryError as exc:
            assert needle in str(exc), f"expected {needle!r} in {exc}"
        else:
            raise AssertionError(f"expected a PopHistoryError containing {needle!r}")

    def edit(name, fn):
        def go(d: Path) -> None:
            doc = json.loads((d / name).read_text(encoding="utf-8"))
            fn(doc)
            (d / name).write_text(json.dumps(doc), encoding="utf-8")
        return go

    refuses(edit("state_overrides.json", lambda d: d["states"][0]["mix"][0].__setitem__("share", 7)), "not 100%")
    refuses(edit("state_overrides.json", lambda d: d["states"][0].__setitem__("key", "STATE_NOWHERE")), "not a state")
    refuses(edit("state_overrides.json", lambda d: d["states"][0].__setitem__("anchor", [1, 1])), "anchor")
    refuses(edit("calibration.json", lambda d: d["tags"].pop("MID")), "no calibration.json entry")
    refuses(edit("population.json", lambda d: d["tags"].pop("MID")), "no population.json entry")
    refuses(edit("calibration.json", lambda d: d.pop("unclaimed_pop")), "no 'unclaimed_pop'")
    refuses(edit("calibration.json", lambda d: d["unclaimed_pop"].__setitem__("culture", "nowhere")),
            "unclaimed_pop: culture")
    refuses(edit("calibration.json", lambda d: d["unclaimed_pop"].__setitem__("size", 5)), "min_pop_size")
    refuses(edit("population.json", lambda d: d["tags"].pop("UNO")), "no population.json entry")

    # religion splits (#8492): REI and MID move 25% of their default-faith middenlanders to Sigmar
    def pops_of(u: ph.Unit) -> list[tuple]:
        return [(x.culture, x.religion, x.pop_type, x.size) for x in u.pops]

    # homeland path: REI's 33,335 reiklanders in GAMMA split 25,001 / 8,334 (the split-state rule
    # leaves REI no middenlanders there); the replace row's 22,201 in ALPHA split 16,651 / 5,550
    assert pops_of(by[("STATE_GAMMA", "REI")]) == [
        ("reiklander", None, None, 25001), ("reiklander", "cult_of_ulric", None, 8334)], \
        pops_of(by[("STATE_GAMMA", "REI")])
    assert pops_of(by[("STATE_ALPHA", "REI")]) == [
        ("halfling", None, None, 22201), ("reiklander", None, None, 16651),
        ("reiklander", "cult_of_ulric", None, 5550)], pops_of(by[("STATE_ALPHA", "REI")])
    # add-row path, explicit default-faith entry and merge: ZETA/MID base middenlander 968 -> 726/242, the
    # explicit cult_of_ulric (default) entry 75 -> 56/19, both Sigmar parts merge with the explicit 450
    assert pops_of(by[("STATE_ZETA", "MID")]) == [
        ("middenlander", None, None, 782), ("middenlander", "cult_of_sigmar", None, 711)], \
        pops_of(by[("STATE_ZETA", "MID")])
    assert p.split_moved == {("REI", "reiklander", "cult_of_ulric"): 8334 + 5550,
                             ("MID", "middenlander", "cult_of_sigmar"): 3376 + 242 + 19}, p.split_moved
    # the one split warning: ZETA's sub-minimum reiklander add entry, which MID has no rule for
    assert [w for w in p.warnings if "religion_splits" in w] == [
        "religion_splits: c:MID has 8 reiklander people but no rule (all default faith)"], p.warnings
    # without the rules: every other pop identical, each unit's total of a ruled culture equal
    ruled = {cu for _, cu in cfg.religion_splits}
    plain = planned(edit("state_overrides.json", lambda d: d.pop("religion_splits")))
    assert not plain.split_moved
    plain_by = {(u.key, u.tag): u for u in plain.units}
    assert set(plain_by) == set(by)
    for k, u in by.items():
        v = plain_by[k]
        assert [x for x in pops_of(u) if x[0] not in ruled] == [x for x in pops_of(v) if x[0] not in ruled], k
        for cu in ruled:
            assert sum(x.size for x in u.pops if x.culture == cu) == \
                sum(x.size for x in v.pops if x.culture == cu), (k, cu)
        assert (u.allot, u.skipped, u.dropped) == (v.allot, v.skipped, v.dropped), k
    # share 100 is allowed: the whole culture moves, no empty default pop is emitted
    whole = planned(edit("state_overrides.json", lambda d: d["religion_splits"][1].__setitem__("share", 100)))
    whole_zeta = next(u for u in whole.units if (u.key, u.tag) == ("STATE_ZETA", "MID"))
    assert pops_of(whole_zeta) == [("middenlander", "cult_of_sigmar", None, 1493)], pops_of(whole_zeta)
    # warnings: MID has no halfling (rule unused); REI holds halflings with no rule of its own
    warned = planned(edit("state_overrides.json", lambda d: d["religion_splits"].append(
        {"tags": ["MID"], "culture": "halfling", "religion": "cult_of_sigmar", "share": 10,
         "source": "fixture", "why": "no halflings in MID"}))).warnings
    assert "religion_splits: c:MID has no halfling people to split; rule unused" in warned, warned
    assert any(w.startswith("religion_splits: c:REI has ") and "halfling people but no rule" in w
               for w in warned), warned

    def split_row(**kw):
        return lambda d: d["religion_splits"][0].update(kw)

    refuses(edit("state_overrides.json", split_row(share=0)), "above 0")
    refuses(edit("state_overrides.json", lambda d: d["religion_splits"].append(
        {**d["religion_splits"][0], "religion": "old_faith", "share": 80})), "over 100")
    refuses(edit("state_overrides.json", split_row(religion="cult_of_sigmar")), "culture default")
    refuses(edit("state_overrides.json", lambda d: d["religion_splits"].append(dict(d["religion_splits"][0]))),
            "twice")
    refuses(edit("state_overrides.json", split_row(religion="nowhere")), "not defined")
    refuses(edit("state_overrides.json", split_row(culture="high_elf")), "not defined")
    refuses(edit("state_overrides.json", split_row(tags=["ZZZ"])), "country definition")

    # per-state religion splits (#12080): a row keyed by states, not tags
    def state_row(key="STATE_ALPHA", anchor=(10, 10), **kw):
        return {"states": [{"key": key, "anchor": list(anchor)}], "culture": "halfling",
                "religion": "cult_of_sigmar", "share": 10, "source": "fixture", "why": "state rule", **kw}

    def with_row(row):
        return edit("state_overrides.json", lambda d: d["religion_splits"].append(row))

    # ALPHA's 22,201 halflings (REI has no tag rule on them) split by largest remainder 19,981 / 2,220;
    # every other unit and the tag rules' counts are untouched
    st = planned(with_row(state_row()))
    st_by = {(u.key, u.tag): u for u in st.units}
    assert pops_of(st_by[("STATE_ALPHA", "REI")]) == [
        ("halfling", None, None, 19981), ("reiklander", None, None, 16651),
        ("reiklander", "cult_of_ulric", None, 5550), ("halfling", "cult_of_sigmar", None, 2220)], \
        pops_of(st_by[("STATE_ALPHA", "REI")])
    assert st.split_moved == {**p.split_moved, ("STATE_ALPHA", "halfling", "cult_of_sigmar"): 2220}, st.split_moved
    for k, u in by.items():
        if k != ("STATE_ALPHA", "REI"):
            assert pops_of(u) == pops_of(st_by[k]), k
    assert st_by[("STATE_ALPHA", "REI")].allot == by[("STATE_ALPHA", "REI")].allot
    assert not ph.invariants(st, ph.load_config(fixture / "config"))
    assert [w for w in st.warnings if "religion_splits" in w] == [
        "religion_splits: c:MID has 8 reiklander people but no rule (all default faith)"], st.warnings
    # a rule on a state with no such people warns (BETA holds only UNO's unclaimed goblins)
    idle = planned(with_row(state_row(key="STATE_BETA", anchor=(20, 10)))).warnings
    assert "religion_splits: STATE_BETA has no halfling people to split; rule unused" in idle, idle
    # a moved anchor refuses, as does an unknown state
    refuses(with_row(state_row(anchor=(11, 10))), "no longer matches")
    refuses(with_row(state_row(key="STATE_NOWHERE")), "not a state")
    # a state rule and a tag rule on the same people refuse (REI's reiklanders have a tag rule)
    refuses(with_row(state_row(culture="reiklander", religion="old_faith")), "both a state rule and a tag rule")
    # exactly one of tags / states; the shared errors
    refuses(with_row(state_row(tags=["REI"])), "exactly one of 'tags' or 'states'")
    refuses(edit("state_overrides.json", lambda d: d["religion_splits"][0].pop("tags")), "exactly one of")
    refuses(with_row(state_row(states=[])), "non-empty list")
    refuses(with_row(state_row(share=0)), "above 0")
    refuses(with_row(state_row(religion="nowhere")), "not defined")
    refuses(with_row(state_row(culture="high_elf")), "not defined")
    refuses(with_row(state_row(religion="old_faith")), "culture default")
    refuses(edit("state_overrides.json", lambda d: d["religion_splits"].extend([state_row(), state_row()])), "twice")
    refuses(edit("state_overrides.json", lambda d: d["religion_splits"].extend(
        [state_row(), state_row(religion="cult_of_ulric", share=95)])), "over 100")
    # barracks carve (#8465): REI's halflings in STATE_ALPHA typed peasants staff 2 battalions of a
    # 1,000-manpower type under a 75/25 method at ratio 1/4: 2,000 officers and 6,000 soldiers out of the
    # 22,201 peasants; no total and no culture share moves
    staff_row = {"tags": ["REI"], "pm": "pm_test_training", "officers": "halfling", "soldiers": ["halfling"],
                 "from": {"culture": "halfling", "pop_type": "peasants"}, "source": "fixture", "why": "barracks"}

    def staffed(row=staff_row, battalions={("STATE_ALPHA", "REI"): {"combat_unit_type_test": 2}}, typed=True,
                adult=Fraction(1, 4), pt_adult=None):
        w = copy.deepcopy(world)
        w.pop_types = w.pop_types | {"officers", "peasants"}
        w.battalions, w.adult_ratio = battalions, adult
        w.pop_type_adult_ratio = dict(pt_adult or {})
        w.manpower = {"combat_unit_type_test": 1000}
        w.pm_ratios = {"pm_test_training": {"soldiers": 75, "officers": 25}}
        c = ph.load_config(fixture / "config")
        if typed:
            c.state_mixes = copy.deepcopy(c.state_mixes)
            c.state_mixes[0]["mix"][1]["pop_type"] = "peasants"
        c.barracks_staff = [row]
        return c, ph.plan(c, w)

    def shares(pl: ph.Plan) -> dict:
        out: dict = {}
        for u in pl.units:
            for x in u.pops:
                out[(u.key, u.tag, x.culture)] = out.get((u.key, u.tag, x.culture), 0) + x.size
        return out

    c0, before = staffed(battalions=None)
    assert any("barracks carve skipped" in w for w in before.warnings) and not before.barracks
    c1, after = staffed()
    alpha = next(u for u in after.units if (u.key, u.tag) == ("STATE_ALPHA", "REI"))
    assert pops_of(alpha) == [
        ("reiklander", None, None, 16651), ("halfling", None, "peasants", 14201), ("halfling", None, "soldiers", 6000),
        ("reiklander", "cult_of_ulric", None, 5550), ("halfling", None, "officers", 2000)], pops_of(alpha)
    assert after.barracks == [("STATE_ALPHA", "REI", 2, 2000, 6000)], after.barracks
    assert shares(before) == shares(after) and not ph.invariants(after, c1)
    # a pop type's own working_adult_ratio overrides the define (officers at 1/2: half the people per post)
    _, half = staffed(pt_adult={"officers": Fraction(1, 2)})
    assert half.barracks == [("STATE_ALPHA", "REI", 2, 1000, 6000)], half.barracks
    # a from row without pop_type carves the culture's untyped row (#8465: typed peasants with no
    # subsistence job are an engine assertion, so the surplus stays untyped)
    untyped_row = {**staff_row, "from": {"culture": "halfling"}}
    c2, loose = staffed(row=untyped_row, typed=False)
    lalpha = next(u for u in loose.units if (u.key, u.tag) == ("STATE_ALPHA", "REI"))
    assert ("halfling", None, None, 14201) in pops_of(lalpha), pops_of(lalpha)
    assert loose.barracks == [("STATE_ALPHA", "REI", 2, 2000, 6000)], loose.barracks
    assert shares(loose) == shares(before) and not ph.invariants(loose, c2)

    def staff_refuses(needle: str, **kw) -> None:
        try:
            staffed(**kw)
        except ph.PopHistoryError as exc:
            assert needle in str(exc), f"expected {needle!r} in {exc}"
        else:
            raise AssertionError(f"expected a PopHistoryError containing {needle!r}")

    staff_refuses("holds 0", typed=False)                                  # no typed from row
    staff_refuses("need 80,000", battalions={("STATE_ALPHA", "REI"): {"combat_unit_type_test": 20}})
    staff_refuses("no max_manpower", battalions={("STATE_ALPHA", "REI"): {"combat_unit_type_nowhere": 1}})
    staff_refuses("profession_ratio", row={**staff_row, "pm": "pm_nowhere"})
    staff_refuses("WORKING_ADULT_RATIO_BASE", adult=None)
    staff_refuses("country definition", row={**staff_row, "tags": ["ZZZ"]})
    refuses(edit("state_overrides.json", lambda d: d.__setitem__("barracks_staff", [{**staff_row, "officers": "goblin"}])),
            "from row's culture")
    refuses(edit("state_overrides.json", lambda d: d.__setitem__("barracks_staff", [staff_row, staff_row])),
            "two barracks_staff rows")

    # a stale emitted file is caught by check_texts
    bad = dict(pops)
    first = next(f for f, t in pops.items() if "POPS" in t)
    bad[first] = pops[first].replace("culture = reiklander", "culture = nowhere", 1)
    assert any("does not resolve" in e for e in ph.check_texts(bad, population, world))
    bad[first] = pops[first].replace("region_state:REI", "region_state:MID", 1)
    assert ph.check_texts(bad, population, world)
    unbalanced = {**pops, first: pops[first].rstrip("\n}\n") + "\n"}
    assert any("balance" in e for e in ph.check_texts(unbalanced, population, world))


from fractions import Fraction  # noqa: E402  (used by run_fixture_check)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if a generated file is stale or invalid")
    ap.add_argument("--refresh-weights", action="store_true", help="rebuild state_weights.json (numpy/Pillow)")
    ap.add_argument("--update-fixture", action="store_true", help="rewrite mapgen/fixtures/pop_history/expected/")
    ap.add_argument("--report-md", type=Path, help="write the review-sheet markdown to this path")
    args = ap.parse_args(argv)
    try:
        if args.update_fixture:
            return update_fixture(MOD_ROOT / "mapgen" / "fixtures" / "pop_history")
        if args.refresh_weights:
            return refresh_weights(MOD_ROOT, CONFIG_DIR)
        return run(MOD_ROOT, CONFIG_DIR, args.check, args.report_md)
    except ph.PopHistoryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
