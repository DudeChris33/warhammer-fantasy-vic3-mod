#!/usr/bin/env python3
"""Write starting armies and fleets into ``common/history/military_formations/NN_*.txt`` (#12074).

Reads the hand-authored ``mapgen/config/military_history/formations.json`` (see its README), the emitted
``common/history/{states,pops,countries,buildings}`` (the last for the barracks levels already placed, #12114), the
army-model laws' barracks cap in ``common/laws``, the state ports in ``map_data/state_regions``, the land strategic
regions in ``common/strategic_regions``, the unit types in ``common/combat_unit_types`` and, for the formation names
of the config's ``names`` block (#12143), the loc keys in ``localization/{english,replace/english}``; writes one file per land
``map_data/state_regions/NN_*.txt`` (the same names), header-only where no tag is placed. Sizes, homes, unit types
(the tech gate, failing closed), fleets and every hard error are documented in ``worldgen/military_history.py``.
``--check`` regenerates in memory, re-reads the result through ``check_texts`` and compares it with the files on
disk. Output is UTF-8 with a BOM and LF endings, like the sibling generated files; it is gitignored, so a clean
clone runs this before ``deploy.ps1``. A generated file set: never hand-edit it. Run it after
``generate_pop_history.py``, ``generate_country_history.py`` and ``generate_building_history.py``, and again after
any change to ownership, pops, country history, building history or the army-model laws.

Usage::

    python mapgen/generate_military_history.py                   # write the files
    python mapgen/generate_military_history.py --check           # exit 1 if stale or invalid
    python mapgen/generate_military_history.py --report-md PATH  # also write the lore-review sheet
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from worldgen import military_history as mh  # noqa: E402
from worldgen import state_history as sh  # noqa: E402

MOD_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = MOD_ROOT / "mapgen" / "config" / "military_history"
OUT_REL = Path("common") / "history" / "military_formations"
BOM = b"\xef\xbb\xbf"


def build(root: Path, config_dir: Path):
    cfg = mh.load_config(config_dir)
    world = mh.load_world(root)
    p = mh.plan(cfg, world)
    return cfg, world, p, mh.render_all(p)


def _read(path: Path) -> str | None:
    return sh.normalize_text(path.read_text(encoding="utf-8")) if path.exists() else None


def run(root: Path, config_dir: Path, check: bool, report_md: Path | None = None) -> int:
    cfg, world, p, texts = build(root, config_dir)
    errors = mh.invariants(p, cfg, world) + mh.check_texts(texts, cfg, world)
    print(mh.summary(p))
    for w in p.warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if report_md is not None:
        report_md.parent.mkdir(parents=True, exist_ok=True)
        report_md.write_text(mh.markdown_report(cfg, world, p), encoding="utf-8")
    out = root / OUT_REL
    if check:
        for name, text in sorted(texts.items()):
            if _read(out / name) != text:
                errors.append(f"{OUT_REL.as_posix()}/{name} is stale -- run generate_military_history.py")
        if out.exists():
            for f in sorted(out.glob("*.txt")):
                if f.name not in texts:
                    errors.append(f"{OUT_REL.as_posix()}/{f.name} is not a generated file -- run generate_military_history.py")
    else:
        if errors:
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1
        out.mkdir(parents=True, exist_ok=True)
        for f in sorted(out.glob("*.txt")):
            if f.name not in texts:
                f.unlink()
        for name, text in sorted(texts.items()):
            (out / name).write_bytes(BOM + text.encode("utf-8"))
        print(f"wrote {len(texts)} files")
    for e in sorted(set(errors)):
        print(f"ERROR: {e}", file=sys.stderr)
    return 1 if errors else 0


def update_fixture(fixture: Path) -> int:
    _, _, _, texts = build(fixture / "game", fixture / "config")
    exp = fixture / "expected"
    exp.mkdir(parents=True, exist_ok=True)
    for f in exp.glob("*.txt"):
        f.unlink()
    for name, text in texts.items():
        (exp / name).write_bytes(BOM + text.encode("utf-8"))
    print("fixture expected/ rewritten")
    return 0


def run_fixture_check(fixture: Path) -> None:
    """Regression-check the generator on ``mapgen/fixtures/military_history/`` (see its README): golden output,
    determinism, the tech gate, the region merge, the port rule, formation names and detachments (#12143) and the
    hard errors."""
    game, cfgdir = fixture / "game", fixture / "config"
    cfg, world, p, texts = build(game, cfgdir)
    names = sorted(f.name for f in (fixture / "expected").glob("*.txt"))
    assert names == sorted(texts), f"military_history fixture: files {sorted(texts)} != expected/ {names}"
    for name, text in texts.items():
        golden = sh.normalize_text((fixture / "expected" / name).read_text(encoding="utf-8"))
        assert golden == text, f"military_history fixture: {name} differs from expected/ (run --update-fixture)"
    assert not mh.invariants(p, cfg, world), mh.invariants(p, cfg, world)
    # the fixture keeps history barracks (README) to exercise the barracks room, so check_texts reports exactly them as
    # engine-made armies (#14322) and nothing else
    def beyond_barracks(errs):
        return [e for e in errs if "(#14322)" not in e]
    errs0 = mh.check_texts(texts, cfg, world)
    assert sorted(e.split(":")[0] for e in errs0 if "(#14322)" in e) == ["STATE_ALPHA/c", "STATE_DELTA/c"], errs0
    assert any(e.startswith("STATE_DELTA/c:AAA: 16 history barracks levels for an armed tag") for e in errs0), errs0
    assert not beyond_barracks(errs0), errs0
    assert build(game, cfgdir)[3] == texts, "military_history output must be deterministic"
    t = p.tags
    # who is armed: UNO and the decentralized DDD field nothing; every other owner does
    assert set(t) == {"AAA", "BBB", "CCC"}, sorted(t)
    assert set(p.excluded) == {"DDD", "UNO"}, p.excluded
    assert not any("c:DDD" in x or "c:UNO" in x for x in texts.values())
    # totals exact; sizes by pops x weight (AAA is a weight-2 faction)
    assert sum(tp.battalions for tp in t.values()) == cfg.target_battalions
    assert sum(tp.ships for tp in t.values()) == cfg.target_ships
    # barracks cap (#12114): by pops x weight the shares are 12 / 3 / 5, but BBB (national militia, cap 5) has 5
    # history barracks in ALPHA (room 0) and 2 pops-capped battalions of room in GAMMA, so its third goes to the tag
    # with room; CCC's laws are unresolved, so it takes the smallest law cap (5, warned)
    assert (t["AAA"].battalions, t["BBB"].battalions, t["CCC"].battalions) == (13, 2, 5), \
        {k: v.battalions for k, v in t.items()}
    assert world.barracks_cap == {"AAA": 25, "BBB": 5, "CCC": 5} and world.room("STATE_ALPHA", "BBB") == 0
    assert world.barracks_built == {("STATE_ALPHA", "BBB"): 5, ("STATE_DELTA", "AAA"): 16}, world.barracks_built
    assert any("c:CCC: barracks cap laws unresolved" in w for w in p.warnings), p.warnings
    homes = {}
    for tp in t.values():
        for a in tp.armies:
            for s, _, k in a.units:
                homes[(s, tp.tag)] = homes.get((s, tp.tag), 0) + k
    assert homes == {("STATE_DELTA", "AAA"): 9, ("STATE_BETA", "AAA"): 4, ("STATE_GAMMA", "BBB"): 2,
                     ("STATE_GAMMA", "CCC"): 5}, homes
    assert all(k <= world.room(s, tg) for (s, tg), k in homes.items())
    # tech gate: AAA has every tech (last type of each group), BBB only standing_army (irregulars + hussars, artillery
    # share to infantry), CCC is unresolved (no techs: irregular infantry only)
    assert t["AAA"].types == {"infantry": "combat_unit_type_line_infantry", "cavalry": "combat_unit_type_cuirassiers",
                              "artillery": "combat_unit_type_cannon_artillery"}, t["AAA"].types
    assert t["BBB"].types == {"infantry": "combat_unit_type_irregular_infantry", "cavalry": "combat_unit_type_hussars"}, t["BBB"].types
    assert not world.tags["CCC"].resolved and t["CCC"].types == {"infantry": "combat_unit_type_irregular_infantry"}
    # region merge: AAA's lone battalion in region_east would be a token garrison, so it joins the capital's region
    # (DELTA's 16 history barracks leave room 9, BETA 4: exactly the 13)
    assert {a.region for a in t["AAA"].armies} == {"region_west"} and t["AAA"].merged == ["region_east"]
    # chunking: AAA's 13 battalions less its 1-battalion detachment exceed max_formation_battalions 8 -> two
    # near-equal armies, then the detachment as its own army
    assert [sum(k for _, _, k in a.units) for a in t["AAA"].armies] == [6, 6, 1]
    # names (#12143): region_west's two chunks take the row's keys in order; the BETA detachment is reserved from
    # BETA's cap (pops 4), so BETA still holds 4 in all and DELTA 9: the barracks rule and the total are unchanged
    assert [(a.name, a.detachment) for a in t["AAA"].armies] == [
        ("fx_formation_aaa_first", False), ("fx_formation_aaa_second", False), ("fx_formation_aaa_guard", True)]
    assert t["AAA"].armies[2].units == [("STATE_BETA", "combat_unit_type_cuirassiers", 1)]
    assert [f.name for f in t["CCC"].fleets] == ["fx_formation_ccc_fleet"] and [f.name for f in t["AAA"].fleets] == [None]
    assert "\t\t\thq_region = sr:region_west\n\t\t\tname = fx_formation_aaa_first\n" in texts["01_west.txt"]
    # army names (#12092): BBB has no names row; its one army, home GAMMA, takes its army_names key, and the report
    # lists it under "Army names" only (the names-block table keeps AAA's and CCC's)
    assert [(a.home(), a.name) for a in t["BBB"].armies] == [("STATE_GAMMA", "wh_army_bbb_gamma")]
    assert texts["01_west.txt"].count("name = wh_army_bbb_gamma") == 1
    report = mh.markdown_report(cfg, world, p)
    assert "| BBB | STATE_GAMMA | east | 2 | wh_army_bbb_gamma |" in report and "`wh_army_bbb_gamma`" not in report
    # commanders (#12136): a general in AAA's first army and an admiral in CCC's fleet, each created after the
    # formation block and moved into it; the formation saves its own name key as its scope
    assert (t["AAA"].armies[0].name, t["AAA"].armies[0].commanders) == ("fx_formation_aaa_first", ["fx_general_template"])
    assert [f.commanders for f in t["CCC"].fleets] == [["fx_admiral_template"]]
    assert not any(a.commanders for tg in ("BBB",) for a in t[tg].armies) and not t["AAA"].armies[1].commanders
    assert "\t\t\tname = fx_formation_aaa_first\n\t\t\tsave_scope_as = fx_formation_aaa_first\n" in texts["01_west.txt"]
    assert ("\t\tcreate_character = {\n\t\t\ttemplate = fx_admiral_template\n\t\t\tsave_scope_as = wh_commander_fx_admiral_template\n\t\t}\n"
            "\t\tscope:wh_commander_fx_admiral_template = {\n\t\t\ttransfer_to_formation = scope:fx_formation_ccc_fleet\n\t\t}\n") in texts["02_east.txt"]
    assert texts["01_west.txt"].count("save_scope_as") == 2 and texts["02_east.txt"].count("save_scope_as") == 2
    assert "save_scope_as" not in texts["03_empty.txt"]
    assert mh.parse_commanders(texts["02_east.txt"]) == [
        ("CCC", [("fx_admiral_template", "wh_commander_fx_admiral_template")],
         [("wh_commander_fx_admiral_template", "scope:fx_formation_ccc_fleet")])]
    assert world.templates["fx_admiral_template"] == "admiral" and world.templates["fx_general_template"] == "general"
    assert world.history_templates == frozenset({"fx_dup_template"}), world.history_templates
    assert any("names: ZZY is not a defined country" in w for w in p.warnings), p.warnings
    # a named tag's unnamed formations warn (AAA names no fleet, CCC no army); an unnamed tag (BBB) never does
    assert sorted(w for w in p.warnings if w.startswith("names ")) == [
        "names AAA: fleet 1 of 1 has no name", "names CCC: army 1 of 1 in region_east has no name"], p.warnings
    # split state GAMMA: units only for the owner that holds the slice, and pops keyed by (state, tag)
    for tp in t.values():
        for a in tp.armies:
            for s, _, _ in a.units:
                assert s in world.states_of[tp.tag]
    # port rule: CCC owns GAMMA's port hub province, BBB holds a slice of GAMMA but not its hub; CCC's fleet sits
    # in GAMMA's region; no drydocks -> no capital ships for CCC; AAA (drydocks) gets them
    assert mh.port_states("BBB", world) == ["STATE_ALPHA"] and mh.port_states("CCC", world) == ["STATE_GAMMA"]
    assert [f.region for f in t["CCC"].fleets] == ["region_east"]
    assert all(s != "ship_type_ship_of_the_line" for f in t["CCC"].fleets for s, _ in f.ships)
    assert any(s == "ship_type_ship_of_the_line" for f in t["AAA"].fleets for s, _ in f.ships)
    # file placement: capital's file, else the most populous state's; the empty file is header-only
    assert p.files == {"01_west.txt": ["AAA", "BBB"], "02_east.txt": ["CCC"], "03_empty.txt": []}, p.files
    assert texts["03_empty.txt"] == mh.HEADER
    # config rows for an unknown tag or one that fields no army warn and are ignored
    assert any("ZZZ is not a defined country" in w for w in p.warnings), p.warnings
    assert any("navies: DDD fields no army" in w for w in p.warnings), p.warnings

    def refuses(mutate, needle: str, *, game_mutate=None) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(cfgdir, tmp / "config")
            shutil.copytree(game, tmp / "game")
            if mutate:
                mutate(tmp / "config")
            if game_mutate:
                game_mutate(tmp / "game")
            mh.plan(mh.load_config(tmp / "config"), mh.load_world(tmp / "game"))
        except mh.MilitaryHistoryError as exc:
            assert needle in str(exc), f"expected {needle!r} in {exc}"
        else:
            raise AssertionError(f"expected a MilitaryHistoryError containing {needle!r}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def edit(fn):
        def go(d: Path) -> None:
            doc = json.loads((d / "formations.json").read_text(encoding="utf-8"))
            fn(doc)
            (d / "formations.json").write_text(json.dumps(doc), encoding="utf-8")
        return go

    refuses(edit(lambda d: d["factions"].pop("plain")), "has no row in formations.json factions")
    refuses(edit(lambda d: d["factions"]["plain"]["mix"].__setitem__("cavalry", 50)), "mix must sum to 100")
    refuses(edit(lambda d: d["factions"]["plain"].pop("source")), "missing 'source'")
    refuses(edit(lambda d: d["navies"].__setitem__("DDX", {"weight": 1})), "missing 'source'")
    # army names: a key that is no army's home (the layout moved), a malformed loc key, a key with no loc entry, a key
    # the names block also uses
    refuses(edit(lambda d: d["tags"]["BBB"]["army_names"].__setitem__("STATE_ALPHA", "fx_formation_spare")),
            "name no army's home state")
    refuses(edit(lambda d: d["tags"]["BBB"]["army_names"].__setitem__("STATE_GAMMA", "Bad Key")), "army_names must map")
    refuses(edit(lambda d: d["tags"]["BBB"]["army_names"].__setitem__("STATE_GAMMA", "wh_army_missing")),
            "no localization entry for wh_army_missing")
    # one army, two names: a key on an army the names block already names; a detachment is never a home; an army
    # with no key stays unnamed
    for armies, needle in (([mh.Army("region_west", [("STATE_DELTA", "x", 4)], "fx_formation_aaa_first")], "already names"),
                           ([mh.Army("region_west", [("STATE_DELTA", "x", 1)], "fx_formation_aaa_guard", True)],
                            "name no army's home state")):
        try:
            mh._name_armies(dataclasses.replace(t["AAA"], armies=armies), {"STATE_DELTA": "fx_formation_spare"})
        except mh.MilitaryHistoryError as exc:
            assert needle in str(exc), exc
        else:
            raise AssertionError(f"expected a MilitaryHistoryError containing {needle!r}")
    pair = [mh.Army("region_west", [("STATE_DELTA", "x", 4), ("STATE_BETA", "x", 1)]),
            mh.Army("region_west", [("STATE_DELTA", "x", 1), ("STATE_BETA", "x", 3)])]
    mh._name_armies(dataclasses.replace(t["AAA"], armies=pair), {"STATE_DELTA": "fx_formation_spare"})
    assert [a.name for a in pair] == ["fx_formation_spare", None], [a.name for a in pair]
    # a key whose state is the home of two armies names neither silently: it stops the run
    twin = [mh.Army("region_west", [("STATE_DELTA", "x", 4)]), mh.Army("region_west", [("STATE_DELTA", "x", 3)])]
    try:
        mh._name_armies(dataclasses.replace(t["AAA"], armies=twin), {"STATE_DELTA": "fx_formation_spare"})
    except mh.MilitaryHistoryError as exc:
        assert "home state of more than one army" in str(exc), exc
    else:
        raise AssertionError("expected a MilitaryHistoryError for a shared home state")
    # a listed navy whose owner holds no port hub province (GAMMA's hub moves to BBB's slice: CCC is left portless)
    refuses(None, "owns no port hub province",
            game_mutate=lambda g: _replace(g / "map_data" / "state_regions" / "02_east.txt", "port = x000004", "port = x000005"))
    # the recruitment cap: too few pops for the allocation
    refuses(edit(lambda d: d["limits"].__setitem__("pops_per_battalion", 400000)), "exceed its recruitment cap")
    # the barracks cap: a world capacity below the target, a cap source the module does not model, no law cap
    refuses(edit(lambda d: d["totals"].__setitem__("target_battalions", 40)), "world recruitment capacity")
    refuses(None, "does not model", game_mutate=lambda g: _write(
        g / "common" / "static_modifiers" / "00_x.txt", "x = {\n\tstate_building_barrack_max_level_add = 5\n}\n"))
    refuses(None, "the barracks cap is unknown",
            game_mutate=lambda g: (g / "common" / "laws" / "00_army_model.txt").unlink())
    # a small region the main region's barracks cannot absorb keeps its own formation (DELTA room 8, BETA 4 less
    # the reserved detachment: west holds 11 of the 12 left after the detachment); that makes 4 armies against
    # AAA's cap of 3 (#14187), so the detachment joins the first region_west army (6 -> 7)
    tmp = Path(tempfile.mkdtemp())
    try:
        shutil.copytree(game, tmp / "game")
        _replace(tmp / "game" / "common" / "history" / "buildings" / "01_west.txt", "levels = 16", "levels = 17")
        a2 = mh.plan(cfg, mh.load_world(tmp / "game")).tags["AAA"]
        got = (a2.battalions, a2.merged, [(a.region, sum(k for _, _, k in a.units)) for a in a2.armies])
        assert got == (13, [], [("region_west", 7), ("region_west", 5), ("region_east", 1)]), got
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # the army cap (#14187): AAA holds states in two regions, so at most 3 armies; a second detachment (at DELTA)
    # makes 4, and the last in names order joins the first region_west army with room (6 -> 7 of 8): its state and
    # type are kept, so the total, DELTA's barracks room (9, now full) and the HQ region hold; the guard stays
    assert mh.army_cap("AAA", world) == 3 and len(t["AAA"].armies) == 3
    tmp = Path(tempfile.mkdtemp())
    try:
        shutil.copytree(cfgdir, tmp / "config")
        edit(lambda d: d["names"]["AAA"]["detachments"].append(
            {"name": "fx_formation_spare", "state": "STATE_DELTA", "group": "cavalry", "battalions": 1,
             "source": "fixture", "why": "a fourth army: over the cap"}))(tmp / "config")
        cfg3 = mh.load_config(tmp / "config")
        p3 = mh.plan(cfg3, world)
        a3 = p3.tags["AAA"]
        got = (a3.battalions, [(a.name, a.detachment, sum(k for _, _, k in a.units)) for a in a3.armies])
        assert got == (13, [("fx_formation_aaa_first", False, 7), ("fx_formation_aaa_second", False, 5),
                            ("fx_formation_aaa_guard", True, 1)]), got
        assert ("STATE_DELTA", "combat_unit_type_cuirassiers") in {u[:2] for u in a3.armies[0].units}, a3.armies[0].units
        assert any("detachment fx_formation_spare folded into fx_formation_aaa_first" in w for w in p3.warnings), p3.warnings
        assert not mh.invariants(p3, cfg3, world), mh.invariants(p3, cfg3, world)
        assert not beyond_barracks(mh.check_texts(mh.render_all(p3), cfg3, world)), mh.check_texts(mh.render_all(p3), cfg3, world)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # region armies alone over the cap stop the run (A3): at 2 battalions a formation, AAA's 12 region battalions
    # make 6 armies against its cap of 3
    refuses(edit(lambda d: d["limits"].__setitem__("max_formation_battalions", 2)), "its region armies alone are")
    refuses(edit(lambda d: d["limits"].__setitem__("max_armies", "two")), "max_armies must be")
    # the cap is re-read from the emitted text too
    over = texts["01_west.txt"].replace("\t\tcreate_military_formation = {\n\t\t\ttype = army",
                                        "\t\tcreate_military_formation = {\n\t\t\ttype = army\n\t\t\thq_region = sr:region_west\n"
                                        "\t\t\tcombat_unit = { type = unit_type:combat_unit_type_line_infantry "
                                        "state_region = s:STATE_DELTA count = 0 }\n\t\t}\n"
                                        "\t\tcreate_military_formation = {\n\t\t\ttype = army", 1)
    assert any("armies exceed its cap of 3" in e for e in mh.check_texts({**texts, "01_west.txt": over}, cfg, world))
    # a config error in the ship roles
    refuses(edit(lambda d: d["ship_types"]["ship_type_frigate"].__setitem__("techs", ["drydocks"])), "screen type")
    # names (#12143): the config's hard errors
    def det(**kw):
        def go(d):
            d["names"]["AAA"]["detachments"][0].update(kw)
        return go

    def add_bbb_det(**kw):
        def go(d):
            d["names"]["BBB"] = {"detachments": [{"name": "fx_formation_spare", "state": "STATE_GAMMA", "group": "cavalry",
                                                  "battalions": 1, "source": "fixture", "why": "test", **kw}],
                                 "source": "fixture", "why": "test"}
        return go

    refuses(edit(det(state="STATE_ALPHA")), "not a state it owns")
    refuses(edit(add_bbb_det(state="STATE_ALPHA")), "its room there is 0")          # ALPHA: 5 history barracks, cap 5
    refuses(edit(add_bbb_det(group="artillery")), "no artillery unit type")       # BBB lacks the artillery tech
    refuses(edit(add_bbb_det(battalions=2)), "leaving none for its state army")   # BBB fields 2 in all
    refuses(edit(det(name="fx_formation_missing")), "no localization entry for fx_formation_missing")
    refuses(edit(det(name="fx_formation_aaa_first")), "is used twice")
    refuses(edit(det(name="Bad-Key")), "must match")
    refuses(edit(det(group="marines")), "is not one of")
    refuses(edit(det(battalions=0)), "must be an integer >= 1")
    refuses(edit(lambda d: d["names"]["AAA"].pop("source")), "missing 'source'")
    refuses(edit(lambda d: d["names"]["AAA"].__setitem__("colour", "red")), "unknown field")
    # commanders (#12136): the config's and the plan's hard errors
    def cmds(tag, **kw):
        def go(d):
            d["names"][tag]["commanders"].update(kw)
        return go

    refuses(edit(lambda d: d["names"]["AAA"].__setitem__("commanders", {"fx_formation_ccc_fleet": ["fx_admiral_template"]})),
            "not one of this row's own formation names")
    refuses(edit(cmds("AAA", fx_formation_aaa_second=[])), "must be a non-empty list")
    refuses(edit(cmds("AAA", fx_formation_aaa_second=["Bad-Id"])), "must match")
    refuses(edit(cmds("AAA", fx_formation_aaa_second=["fx_general_template"])), "is used twice")
    refuses(edit(cmds("AAA", fx_formation_aaa_second=["fx_missing_template"])), "is not in common/character_templates")
    refuses(edit(cmds("AAA", fx_formation_aaa_second=["fx_dup_template"])), "also created in common/history/characters")
    refuses(edit(cmds("AAA", fx_formation_aaa_second=["fx_admiral_spare_template"])), "so its role must be 'general'")
    refuses(edit(cmds("AAA", fx_formation_aaa_second=["fx_politician_template"])), "so its role must be 'general'")
    refuses(edit(cmds("CCC", fx_formation_ccc_fleet=["fx_general_spare_template"])), "so its role must be 'admiral'")
    refuses(edit(lambda d: (d["names"]["AAA"]["armies"]["region_west"].append("fx_formation_spare"),
                            d["names"]["AAA"]["commanders"].__setitem__("fx_formation_spare", ["fx_politician_template"]))),
            "does not emit a formation of that name")
    # names that find no formation warn: a spare region_west key, a region with no army, a fleet name with no fleet
    tmp = Path(tempfile.mkdtemp())
    try:
        shutil.copytree(cfgdir, tmp / "config")
        edit(lambda d: d["names"]["AAA"]["armies"].update(
            {"region_west": ["fx_formation_aaa_first", "fx_formation_aaa_second", "fx_formation_spare"],
             "region_north": ["fx_formation_zzy"]}) or d["names"].pop("ZZY"))(tmp / "config")
        w2 = mh.plan(mh.load_config(tmp / "config"), world).warnings
        assert any("unused: fx_formation_spare" in w for w in w2), w2
        assert any("region_north has names but no army" in w for w in w2), w2
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # the text re-check catches hand-broken output
    first = texts["01_west.txt"]

    def broken(new: str, needle: str) -> None:
        errs = mh.check_texts({**texts, "01_west.txt": new}, cfg, world)
        assert any(needle in e for e in errs), f"check_texts missed {needle!r}: {errs}"

    broken(first.replace("combat_unit_type_irregular_infantry", "combat_unit_type_line_infantry", 1), "needs tech line_infantry")
    broken(first.replace("s:STATE_GAMMA", "s:STATE_DELTA", 1), "is not a state it owns")
    broken(first.replace("count = 3\n", "count = 13\n", 1), "barracks room")
    broken(first.replace("hq_region = sr:region_west", "hq_region = sr:region_nowhere", 1), "not a land strategic region")
    broken(first.replace("count = 1\n", "count = 2\n", 1), "target_battalions")
    broken(first.rstrip("\n}\n") + "\n", "balance")
    broken(first.replace("name = fx_formation_aaa_first", "name = fx_formation_unknown", 1), "has no localization entry")
    broken(first.replace("name = fx_formation_aaa_second", "name = fx_formation_aaa_first", 1), "is used twice")
    # commanders (#12136): hand-broken scopes, templates and transfers
    east = texts["02_east.txt"]

    def broken_east(new: str, needle: str) -> None:
        errs = mh.check_texts({**texts, "02_east.txt": new}, cfg, world)
        assert any(needle in e for e in errs), f"check_texts missed {needle!r}: {errs}"

    move = "\t\tscope:wh_commander_fx_admiral_template = {\n\t\t\ttransfer_to_formation = scope:fx_formation_ccc_fleet\n\t\t}\n"
    broken_east(east.replace("\t\t\tsave_scope_as = fx_formation_ccc_fleet\n", "", 1), "no formation of c:CCC that saved that scope")
    broken_east(east.replace("save_scope_as = fx_formation_ccc_fleet", "save_scope_as = fx_wrong", 1), "must be the formation's own name key")
    broken_east(east.replace("template = fx_admiral_template", "template = fx_general_template", 1), "so its role must be 'admiral'")
    broken_east(east.replace("template = fx_admiral_template", "template = fx_dup_template", 1), "also created in common/history/characters")
    broken_east(east.replace("template = fx_admiral_template", "template = fx_missing_template", 1), "is not in common/character_templates")
    broken_east(east.replace("wh_commander_fx_admiral_template = {", "wh_commander_fx_other = {", 1), "transfers a character this block does not create")
    broken_east(east.replace("save_scope_as = wh_commander_fx_admiral_template", "save_scope_as = wh_commander_other", 1), "must be wh_commander_fx_admiral_template")
    broken_east(east.replace(move, "", 1), "never moved into a formation")
    broken_east(east.replace(move, "", 1).replace("\t\tcreate_character = {\n\t\t\ttemplate = fx_admiral_template\n\t\t\tsave_scope_as = wh_commander_fx_admiral_template\n\t\t}\n", "", 1),
                "is in the config but not emitted")
    import copy
    cfg2 = copy.deepcopy(cfg)
    cfg2.names["CCC"].pop("commanders")
    errs2 = mh.check_texts(texts, cfg2, world)
    assert any("is emitted but not in the config" in e for e in errs2), errs2


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, (path, old)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if a generated file is stale or breaks a rule")
    ap.add_argument("--update-fixture", action="store_true", help="rewrite mapgen/fixtures/military_history/expected/")
    ap.add_argument("--report-md", type=Path, help="write the lore-review sheet (markdown) to this path")
    args = ap.parse_args(argv)
    try:
        if args.update_fixture:
            return update_fixture(MOD_ROOT / "mapgen" / "fixtures" / "military_history")
        return run(MOD_ROOT, CONFIG_DIR, args.check, args.report_md)
    except mh.MilitaryHistoryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
