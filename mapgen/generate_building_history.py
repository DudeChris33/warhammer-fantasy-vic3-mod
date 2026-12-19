#!/usr/bin/env python3
"""Write starting buildings into ``common/history/buildings/NN_*.txt``.

Reads the hand-authored ``mapgen/config/building_history/*.json`` (see its README) with the generated
``vanilla_buildings.json`` there (the vanilla parity caps, #12166) and ``vanilla_pm_mix.json`` (vanilla's start
production methods per group, which the method mix copies, #14384), both from ``measure_vanilla_buildings.py``, the
state resources in ``map_data/state_regions``, the emitted ``common/history/{states,pops,
countries}``, and the building / production-method / law / technology definitions in
``common/``; writes one file per land ``map_data/state_regions/NN_*.txt`` (the existing stub
names). The **tech gate** (nothing is emitted that the owner has not researched, failing
closed) and every other rule are documented in ``worldgen/building_history.py``;
``validate_building_history.py`` re-checks the emitted files with separate code and is run by
``--check``. Output is UTF-8 with a BOM and LF endings, like the sibling generated files. A
generated file set: never hand-edit it. Run it after ``generate_country_history.py``, and
again after any change to country history.

Usage::

    python mapgen/generate_building_history.py                   # write the files
    python mapgen/generate_building_history.py --check           # exit 1 if stale, invalid or a gate violation
    python mapgen/generate_building_history.py --report-md PATH  # also write the review-sheet tables
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import validate_building_history as vbh  # noqa: E402
from worldgen import building_history as bh  # noqa: E402
from worldgen import state_history as sh  # noqa: E402

MOD_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = MOD_ROOT / "mapgen" / "config" / "building_history"
BOM = b"\xef\xbb\xbf"


def build(root: Path, config_dir: Path):
    cfg = bh.load_config(config_dir)
    world = bh.load_world(root)
    p = bh.plan(cfg, world)
    return cfg, world, p, bh.render_all(p)


def _read(path: Path) -> str | None:
    return sh.normalize_text(path.read_text(encoding="utf-8")) if path.exists() else None


def run(root: Path, config_dir: Path, check: bool, report_md: Path | None = None) -> int:
    cfg, world, p, texts = build(root, config_dir)
    errors = bh.invariants(p, cfg, world) + bh.check_texts(texts, world)
    errors += vbh.verify_texts(texts, root, config_dir)   # the independent gate, on what would be written
    errors += [f"c:{t}: owns a building but its country history does not resolve (techs and laws unknown)"
               for t in sorted({u.tag for u in p.units}) if not (world.tags.get(t) and world.tags[t].resolved)]
    print(bh.summary(p, world))
    for w in p.warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if report_md is not None:
        report_md.write_text(bh.markdown_report(cfg, world, p), encoding="utf-8")
    out = root / "common" / "history" / "buildings"
    if check:
        for name, text in sorted(texts.items()):
            if _read(out / name) != text:
                errors.append(f"common/history/buildings/{name} is stale -- run generate_building_history.py")
        errors += vbh.verify(root, config_dir)       # the files on disk, not just the regenerated ones
    else:
        if errors:
            for e in errors:
                print(f"ERROR: {e}", file=sys.stderr)
            return 1
        out.mkdir(parents=True, exist_ok=True)
        for name, text in sorted(texts.items()):
            (out / name).write_bytes(BOM + text.encode("utf-8"))
        print(f"wrote {len(texts)} files")
    for e in sorted(set(errors)):
        print(f"ERROR: {e}", file=sys.stderr)
    return 1 if errors else 0


def update_fixture(fixture: Path) -> int:
    _, _, _, texts = build(fixture / "game", fixture / "config")
    (fixture / "expected").mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        (fixture / "expected" / name).write_bytes(BOM + text.encode("utf-8"))
    print("fixture expected/ rewritten")
    return 0


def run_fixture_check(fixture: Path) -> None:
    """Regression-check the generator and the verifier on ``mapgen/fixtures/building_history/``
    (see its README): golden output, determinism, the tech gate and its hard errors."""
    game, cfgdir = fixture / "game", fixture / "config"
    cfg, world, p, texts = build(game, cfgdir)
    for name, text in texts.items():
        golden = sh.normalize_text((fixture / "expected" / name).read_text(encoding="utf-8"))
        assert golden == text, f"building_history fixture: {name} differs from expected/ (run --update-fixture)"
    assert not bh.invariants(p, cfg, world) and not bh.check_texts(texts, world)
    assert not vbh.verify_texts(texts, game, cfgdir), vbh.verify_texts(texts, game, cfgdir)
    assert build(game, cfgdir)[3] == texts, "building_history output must be deterministic"
    allp = [(u.tag, u.key, x) for u in p.units for x in u.placed]
    by = {(u.key, u.tag): u for u in p.units}
    ids = {(t, x.building) for t, _, x in allp}
    # tech-free tags and tier gates; AAA's ruling-IG, institution and election lines gate nothing (#6638 phase B)
    assert world.tags["AAA"].resolved, "the country-history package lines must not make a tag unresolved"
    assert ("AAA", "building_government_administration") in ids, "AAA (tier-5 setup) must get its admin building"
    assert ("BBB", "building_government_administration") not in ids, "BBB lacks tech_bureaucracy"
    assert not any(b == "building_railway" for _, b in ids), "no fixture tag has railways"
    # a tech-locked method is never chosen (the default method of the farm group needs a tech BBB lacks)
    for t, _, x in allp:
        for m in x.pms:
            need = set(world.pms[m].techs) - set(world.tags[t].techs)
            assert not need, f"{t}: {m} chosen without {need}"
    assert any("pm_basic_farming" in x.pms for t, _, x in allp if t == "BBB")
    assert any("pm_advanced_farming" in x.pms for t, _, x in allp if t == "AAA"), "a tag with the tech takes the default method"
    # unlocking_laws is any-of (#13404): BBB holds only the second of two army-model laws and gets the method
    assert bh.pm_gate(world.pms["pm_training_caste"], world.tags["BBB"], set()) is None
    assert "unresolved" in bh.pm_gate(world.pms["pm_training_caste"], world.tags["CCC"], set())
    # an unresolvable tech set gets tech-free buildings only
    assert not world.tags["CCC"].resolved and not world.tags["CCC"].techs
    ccc = {x.building for t, _, x in allp if t == "CCC"}
    assert ccc and all(not world.buildings[b].techs for b in ccc), f"CCC got tech-gated buildings: {ccc}"
    assert "building_wheat_farm" not in ccc
    # a decentralized owner has no economy (#10181): no buildings, and no profiles.json entry is needed
    assert world.tags["DDD"].techs is not None and "DDD" not in cfg.tags
    assert not any(t == "DDD" for t, _, _ in allp) and not any(k == "STATE_ETA" for k, _ in by), "decentralized DDD must get no buildings"
    assert not any("DDD" in t for t in texts.values()), "decentralized DDD must not appear in the emitted text"
    # split state: one block per owner
    assert {t for k, t in by if k == "STATE_GAMMA"} == {"AAA", "BBB"}
    # industry (#6637): in the owner's most populous state when it has the tech; a tag without it reports the drop
    mill = [(u.key, u.tag, x.levels) for u in p.units for x in u.placed if x.building == "building_fix_mill"]
    assert mill == [("STATE_DELTA", "AAA", 1)], mill
    # start companies (#12148): add_company and its company: block keep AAA resolved, and the override's mapped
    # building is owned by the company, every level, in vanilla's shape (no financial district)
    assert world.tags["AAA"].companies == {"company_fixture_mill"}, world.tags["AAA"].companies
    assert [x.company for u in p.units for x in u.placed if x.building == "building_fix_mill"] == ["company_fixture_mill"]
    assert ("\t\t\t\tbuilding = \"building_fix_mill\"\n\t\t\t\tadd_ownership = {\n\t\t\t\t\tcompany = {\n"
            "\t\t\t\t\t\ttype = company_fixture_mill\n\t\t\t\t\t\tcountry = \"c:AAA\"\n\t\t\t\t\t\tlevels = 1\n") \
        in "".join(texts.values()), "company ownership in vanilla's add_ownership shape"
    assert by[("STATE_DELTA", "AAA")].owner_levels.get("building_financial_district") is None, \
        "a company-owned building adds no owner-building levels"
    assert any(b == "building_fix_mill" and "tech gate" in why for u in p.units if u.tag == "BBB" for b, why in u.dropped),         "BBB lacks manufacturies: the industry is dropped and the drop is reported"
    # small-state minimum (#6637): just above the floor one farm level fits the 40 % job cap, below it the unit stays empty
    eps, zeta = by[("STATE_EPSILON", "AAA")], by[("STATE_ZETA", "AAA")]
    assert [(x.building, x.levels, x.why) for x in eps.placed] == [("building_wheat_farm", 1, "small-state minimum")], eps.placed
    assert not zeta.placed and any(b == "small-state minimum" for b, _ in zeta.dropped), (zeta.placed, zeta.dropped)

    # idle top-up (#11821): estimate = 0.25 x pops - jobs - subsistence jobs per level (read from the subsistence
    # building's methods: 1000 + the serfdom group's net 0) x unworked arable. MU starts at 20,900 idle of 25,000 and is
    # topped up with the archetype's order (iron before timber) to exactly the 50 % target: 8 levels of 1,000 jobs
    # plus a 50-job manor house each. NU is the same state accepted by name. XI runs out of resources and is warned.
    mu, nu, xi = by[("STATE_MU", "FFF")], by[("STATE_NU", "FFF")], by[("STATE_XI", "FFF")]
    assert bh.subsistence_jobs_per_level(world, "STATE_MU", "FFF") == 1000
    assert (mu.workforce, mu.idle_before, mu.idle_after) == (25000, 20900, 12500), (mu.workforce, mu.idle_before, mu.idle_after)
    assert mu.topup == [("building_iron_mine", 8)] and [(x.building, x.levels, x.why) for x in mu.placed
                                                        if x.building == "building_iron_mine"] == [("building_iron_mine", 8, bh.TOPUP_WHY)], mu.topup
    assert nu.accepted and not nu.topup and nu.idle_after == nu.idle_before == 20900, (nu.accepted, nu.topup)
    assert xi.topup == [("building_iron_mine", 3), ("building_logging_camp", 2)], xi.topup
    assert xi.idle_after == 20900 - 3 * 1050 - 2 * 550 and "resources" in xi.topup_short, (xi.idle_after, xi.topup_short)
    assert any("STATE_XI" in w and "resources" in w for w in p.warnings), p.warnings
    assert not any("STATE_NU" in w or "STATE_MU" in w for w in p.warnings), p.warnings
    assert "idle" in bh.summary(p, world) and "STATE_MU" in bh.markdown_report(cfg, world, p)
    # a run of mines in the order is one tier filled one level at a time round-robin (OMICRON: iron 10 and coal 10 for the
    # 8 levels it needs give 4 + 4, not 8 iron); every other building is a tier of its own
    assert bh._topup_tiers(cfg.archetypes["miner"]["topup"], world) == [["building_iron_mine", "building_coal_mine"],
                                                                        ["building_logging_camp"]]
    assert bh._topup_tiers(cfg.topup_default, world) == [["building_logging_camp"], ["building_iron_mine"]]
    om = by[("STATE_OMICRON", "FFF")]
    assert om.topup == [("building_iron_mine", 4), ("building_coal_mine", 4)] and om.idle_after == 12500, (om.topup, om.idle_after)
    assert [(x.building, x.levels) for x in om.placed if x.why == bh.TOPUP_WHY] == om.topup, om.placed

    # method mix (#14384), against the fixture's vanilla_pm_mix.json. pmg_log is 50/50 over 11 logging camps: 6 saw
    # mills (the half quota's tie goes to the later method), taken largest first; FFF's miner archetype is exempt, so
    # XI keeps simple logging and its slot passes to the next camp in the order
    rows = {r.group: r for r in p.mix}
    log = rows["pmg_log"]
    assert (log.entries, log.expected, log.placed, log.exempt) == (
        11, {"pm_logging_simple": 5, "pm_saw_mill": 6}, {"pm_logging_simple": 5, "pm_saw_mill": 6}, 1), log
    camps = sorted(((x.levels, u.key, u.tag, x.pms) for u in p.units for x in u.placed
                    if x.building == "building_logging_camp"), key=lambda t: (-t[0], t[1], t[2]))
    assert [(k, t) for _, k, t, ms in camps if ms == ["pm_saw_mill"]] == [
        ("STATE_DELTA", "AAA"), ("STATE_IOTA", "EEE"), ("STATE_KAPPA", "EEE"), ("STATE_THETA", "EEE"),
        ("STATE_ALPHA", "BBB"), ("STATE_BETA", "CCC")], camps
    assert [ms for _, k, t, ms in camps if (k, t) == ("STATE_XI", "FFF")] == [["pm_logging_simple"]], "exempt"
    # a method that cuts jobs is refused (vanilla's 100 % tool farming over 800-job tools): every farm keeps its pick
    farm = rows["pmg_farm"]
    assert farm.refused == {"cuts jobs": 14} and "pm_tool_farming" not in farm.placed, farm
    assert not any("pm_tool_farming" in x.pms for u in p.units for x in u.placed)
    # the supply guard: the tool mines input tools nobody makes, so all four picks step back
    mine = rows["pmg_mine"]
    assert p.guard == {"tools": 4} and mine.stepped_back == {"pm_mining_tools": 4} and mine.placed == {"pm_mining": 4}
    assert not any("pm_mining_tools" in x.pms for u in p.units for x in u.placed)
    # a law group is never mixed: AAA may use the law-gated admin method vanilla always picks, and keeps simple
    assert "pmg_admin" not in rows and [x.pms for u in p.units for x in u.placed
                                        if x.building == "building_government_administration"] == [["pm_admin_simple"]]
    assert not p.mix_unmatched and p.mix_changed == 6
    assert "method mix (#14384): 29 choice slots" in bh.summary(p, world)
    md = bh.markdown_report(cfg, world, p)
    assert "## Production-method mix (#14384)" in md and "| tools | 0 | 0 | 0 | 0 | 4 |" in md, md[-1500:]

    # port coverage (#10453): a piece the profile port missed gets a level-1 port in its best host; a piece with no port
    # site is reported; a tag without the port's tech is reported, not an error; a split state's other owner holds the hub
    ports = {(u.key, u.tag): [(x.levels, x.why) for x in u.placed if x.building == "building_port"] for u in p.units}
    assert ports[("STATE_THETA", "EEE")] == [(1, "profile port")], ports[("STATE_THETA", "EEE")]
    assert ports[("STATE_IOTA", "EEE")] == [(1, "port coverage (#10453)")], "EEE's second piece must get a coverage port"
    assert not ports[("STATE_KAPPA", "EEE")], "KAPPA has no port hub"
    assert not ports[("STATE_LAMBDA", "EEE")], "EEE does not hold LAMBDA's hub province (BBB does)"
    assert not any(v for (k, t), v in ports.items() if t == "BBB"), "BBB lacks navigation: no port anywhere"
    cov = {(pc.tag, pc.states): pc.outcome for pc in p.coverage}
    assert cov == {("EEE", ("STATE_THETA",)): "covered", ("EEE", ("STATE_IOTA",)): "placed",
                   ("EEE", ("STATE_KAPPA",)): "landlocked", ("EEE", ("STATE_LAMBDA",)): "landlocked",
                   ("BBB", ("STATE_ALPHA", "STATE_GAMMA")): "tech-dropped", ("BBB", ("STATE_LAMBDA",)): "tech-dropped",
                   ("AAA", ("STATE_DELTA", "STATE_GAMMA")): "tech-dropped", ("AAA", ("STATE_EPSILON",)): "landlocked",
                   ("AAA", ("STATE_ZETA",)): "landlocked",
                   ("FFF", ("STATE_MU",)): "landlocked", ("FFF", ("STATE_NU",)): "landlocked",
                   ("FFF", ("STATE_XI",)): "landlocked", ("FFF", ("STATE_OMICRON",)): "landlocked",
                   ("CCC", ("STATE_BETA",)): "landlocked"}, cov    # CCC: one piece, but off the largest landmass

    def refuses(mutate, needle: str, *needles: str) -> None:
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(cfgdir, tmp / "config")
            mutate(tmp / "config")
            bh.plan(bh.load_config(tmp / "config"), world)
        except bh.BuildingHistoryError as exc:
            for n in (needle,) + needles:
                assert n in str(exc), f"expected {n!r} in {exc}"
        else:
            raise AssertionError(f"expected a BuildingHistoryError containing {needle!r}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def edit(name, fn):
        def go(d: Path) -> None:
            doc = json.loads((d / name).read_text(encoding="utf-8"))
            fn(doc)
            (d / name).write_text(json.dumps(doc), encoding="utf-8")
        return go

    ov = lambda d: d["states"].append({"key": "STATE_ALPHA", "anchor": [10, 10], "owner": "BBB",   # noqa: E731
                                       "buildings": {"building_railway": 1}, "source": "inferred", "why": "test"})
    refuses(edit("state_overrides.json", ov), "railways", "BBB", "STATE_ALPHA", "building_railway")
    ov2 = lambda d: d["states"].append({"key": "STATE_BETA", "anchor": [20, 20], "owner": "CCC",   # noqa: E731
                                        "buildings": {"building_wheat_farm": 1}, "source": "inferred", "why": "test"})
    refuses(edit("state_overrides.json", ov2), "enclosure", "CCC", "STATE_BETA")
    refuses(edit("state_overrides.json", lambda d: d["states"][0].__setitem__("key", "STATE_NOWHERE")), "not a state")
    refuses(edit("state_overrides.json", lambda d: d["states"][0].__setitem__("anchor", [1, 1])), "anchor")
    refuses(edit("state_overrides.json", lambda d: d["states"][0]["buildings"].__setitem__("building_nope", 1)), "unknown building")
    refuses(edit("profiles.json", lambda d: d["archetypes"]["basic"].__setitem__("industry", {"building_nope": 1})), "unknown building")
    refuses(edit("profiles.json", lambda d: d["archetypes"]["basic"].__setitem__("industry", {"building_wheat_farm": 1})),
            "is not in common/buildings/01_industry.txt")
    refuses(edit("profiles.json", lambda d: d["archetypes"]["basic"].__setitem__("industry", {"building_fix_mill": -1})), "industry must be")
    refuses(edit("profiles.json", lambda d: d["tags"].pop("BBB")), "no profiles.json entry")
    refuses(edit("profiles.json", lambda d: d["archetypes"]["basic"].__setitem__("workforce_share", 0.9)), "job_share_cap")
    # start companies (#12148) fail closed
    refuses(edit("state_overrides.json", lambda d: d["states"][0]["companies"].__setitem__("building_wheat_farm",
                                                                                         "company_fixture_mill")),
            "building_wheat_farm", "not in the row's buildings")
    refuses(edit("state_overrides.json", lambda d: d["states"][0]["companies"].__setitem__("building_fix_mill",
                                                                                         "company_fixture_nope")),
            "company_fixture_nope", "not defined in common/company_types")
    refuses(edit("state_overrides.json", lambda d: d["states"][0]["companies"].__setitem__("building_fix_mill",
                                                                                         "company_fixture_unadded")),
            "company_fixture_unadded", "c:AAA", "common/history/countries")
    refuses(edit("state_overrides.json", lambda d: d["states"][0].__setitem__("companies", {})), "companies must be")
    # idle top-up config (#11821)
    for bad in (0, 1.5, "0.5", None):
        refuses(edit("profiles.json", lambda d, b=bad: d.__setitem__("idle_target", b)), "idle_target")
    refuses(edit("profiles.json", lambda d: d.pop("topup_default")), "topup_default", "non-empty list")
    refuses(edit("profiles.json", lambda d: d.__setitem__("topup_default", ["building_iron_mine", "building_iron_mine"])), "distinct")
    refuses(edit("profiles.json", lambda d: d["topup_default"].append("building_wheat_farm")), "building_wheat_farm",
            "not a capped (non-arable) resource building")
    refuses(edit("profiles.json", lambda d: d["topup_default"].append("building_fix_mill")), "not a capped")
    refuses(edit("profiles.json", lambda d: d["archetypes"]["miner"]["topup"].append("building_nope")), "unknown building")
    refuses(edit("profiles.json", lambda d: d["archetypes"]["miner"].pop("justify")), "miner", "justify")
    refuses(edit("state_overrides.json", lambda d: d["accepted_idle"][0].__setitem__("anchor", [1, 1])), "accepted_idle", "anchor")
    refuses(edit("state_overrides.json", lambda d: d["accepted_idle"][0].__setitem__("tag", "AAA")), "accepted_idle", "not owned by AAA")
    refuses(edit("state_overrides.json", lambda d: d["accepted_idle"].append(dict(d["accepted_idle"][0]))), "listed twice")
    refuses(edit("state_overrides.json", lambda d: d["accepted_idle"][0].pop("source")), "accepted_idle", "source")
    # a top-up of a building the profile already placed adds to that entry (one create_building per building)
    tmp = Path(tempfile.mkdtemp())
    try:
        shutil.copytree(cfgdir, tmp / "config")
        edit("profiles.json", lambda d: d["archetypes"]["miner"].__setitem__("logging_share", 0.5))(tmp / "config")
        p2 = bh.plan(bh.load_config(tmp / "config"), world)
        xi2 = next(u for u in p2.units if (u.key, u.tag) == ("STATE_XI", "FFF"))
        assert xi2.topup == [("building_iron_mine", 3), ("building_logging_camp", 1)], xi2.topup
        logs = [(x.levels, x.why) for x in xi2.placed if x.building == "building_logging_camp"]
        assert logs == [(2, "profile logging")], logs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # vanilla parity (#12166). The fixture table's caps never bind the golden; each case tightens a copy.
    def parity(cfg_dir: Path, **types) -> None:
        pf = cfg_dir / "vanilla_buildings.json"
        doc = json.loads(pf.read_text(encoding="utf-8"))
        for b, (total, largest) in types.items():
            if total is None:
                doc["types"].pop(b)
            else:
                doc["types"][b] = {"total": total, "largest": largest, "largest_at": "", "holdings": 1}
        pf.write_text(json.dumps(doc), encoding="utf-8")

    def planned(*edits) -> tuple:
        tmp = Path(tempfile.mkdtemp())
        try:
            shutil.copytree(cfgdir, tmp / "config")
            for e in edits:
                e(tmp / "config")
            c = bh.load_config(tmp / "config")
            pl = bh.plan(c, world)
            return pl, {(u.key, u.tag): u for u in pl.units}, vbh.verify_texts(bh.render_all(pl), game, tmp / "config"), \
                bh.markdown_report(c, world, pl)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # world cap: uncapped, the top-up wants iron MU 8, OMICRON 4, XI 3 (15) and coal OMICRON 4. Iron capped at 10: the
    # room covers one level each (3), so each gets 1 first; coal fits whole; OMICRON (3 iron left, fewest) closes its
    # idle and is funded whole; MU's 7 no longer fit the 4 left, so the 4 are shared 7:2 over MU and XI (3 + 1, the
    # remainder to XI's larger fraction). MU then takes logging from the pool, which the world is not short of.
    p3, by3, v3, md3 = planned(lambda d: parity(d, building_iron_mine=(10, 10), building_coal_mine=(10, 10)))
    mu3, om3, xi3 = by3[("STATE_MU", "FFF")], by3[("STATE_OMICRON", "FFF")], by3[("STATE_XI", "FFF")]
    assert [(r.building, r.total, r.fixed, r.struct, r.wanted, r.placed, r.holdings_cut) for r in p3.parity
            if r.building in ("building_coal_mine", "building_iron_mine")] == [
        ("building_coal_mine", 10, 0, 0, 4, 4, 0), ("building_iron_mine", 10, 0, 0, 15, 10, 2)], p3.parity
    assert om3.topup == [("building_iron_mine", 4), ("building_coal_mine", 4)] and om3.idle_after == 12500 and not om3.cap_cut
    assert mu3.topup == [("building_iron_mine", 4), ("building_logging_camp", 4)], mu3.topup
    assert mu3.cap_cut == {("building_iron_mine", "world"): 4} and mu3.idle_after == 14500, (mu3.cap_cut, mu3.idle_after)
    assert xi3.topup == [("building_iron_mine", 2), ("building_logging_camp", 2)], xi3.topup
    assert xi3.cap_cut == {("building_iron_mine", "world"): 1}, xi3.cap_cut
    assert "parity caps" in xi3.topup_short and "building_iron_mine 1 (world cap)" in xi3.topup_short, xi3.topup_short
    assert sum(x.levels for u in p3.units for x in u.placed if x.building == "building_iron_mine") == 10
    assert not v3, v3
    assert "iron_mine 15->10/10" in bh.summary(p3, world), bh.summary(p3, world)
    assert "## Vanilla parity per type (#12166)" in md3 and "| STATE_MU | FFF | building_iron_mine | 4 | 0 | 4 |" in md3
    # holding cap: wheat held to 2 per holding; the four 3-level profile farms are trimmed by one and reported
    p4, by4, v4, md4 = planned(lambda d: parity(d, building_wheat_farm=(1000, 2)))
    assert max(x.levels for u in p4.units for x in u.placed if x.building == "building_wheat_farm") == 2
    assert sorted(k for k, u in by4.items() if u.cap_cut) == [("STATE_DELTA", "AAA"), ("STATE_IOTA", "EEE"), ("STATE_KAPPA", "EEE"),
                                                             ("STATE_THETA", "EEE")], [k for k, u in by4.items() if u.cap_cut]
    assert by4[("STATE_DELTA", "AAA")].cap_cut == {("building_wheat_farm", "holding"): 1} and not v4, v4
    assert "| STATE_DELTA | AAA | building_wheat_farm | 2 | 1 | 0 |" in md4
    # holding cap on a top-up merging into a profile entry: XI's profile logging (1 level) already fills a cap of 1
    p5, by5, v5, _ = planned(lambda d: parity(d, building_logging_camp=(1000, 1)),
                             edit("profiles.json", lambda d: d["archetypes"]["miner"].__setitem__("logging_share", 0.5)))
    xi5 = by5[("STATE_XI", "FFF")]
    assert xi5.topup == [("building_iron_mine", 3)], xi5.topup
    assert [(x.levels, x.why) for x in xi5.placed if x.building == "building_logging_camp"] == [(1, "profile logging")]
    assert "building_logging_camp" in xi5.topup_short and "(holding cap)" in xi5.topup_short, xi5.topup_short
    # world cap with the structural tier first and no floor: wheat capped at 6. EPSILON's small-state minimum is funded
    # first; 13 holdings want 30 of the 5 left (more holdings than levels, so no floor); MU and OMICRON close their idle
    # and are funded whole (2 + 2); the last level goes, by largest remainder, to the most populous 3-level holding (DELTA)
    p6, by6, v6, _ = planned(lambda d: parity(d, building_wheat_farm=(6, 6)))
    assert sorted((u.key, x.levels, x.why) for u in p6.units for x in u.placed if x.building == "building_wheat_farm") == [
        ("STATE_DELTA", 1, "profile farms"), ("STATE_EPSILON", 1, "small-state minimum"), ("STATE_MU", 2, "profile farms"),
        ("STATE_OMICRON", 2, "profile farms")]
    assert [(r.total, r.fixed, r.struct, r.wanted, r.placed, r.holdings_cut) for r in p6.parity
            if r.building == "building_wheat_farm"] == [(6, 0, 1, 30, 6, 11)] and not v6, v6
    # a type the table lacks is capped at 0
    p7, _, v7, _ = planned(lambda d: parity(d, building_iron_mine=(None, None)))
    assert not any(x.building == "building_iron_mine" for u in p7.units for x in u.placed) and not v7, v7
    assert any("building_iron_mine" in u.topup_short and "(holding cap)" in u.topup_short for u in p7.units), "the cap is the reason"
    # the exception path: an override over the holding cap needs Chris's recorded acceptance on a canon row
    accept = {"building_fix_mill": {"levels": 1, "accepted": "2026-11-28", "words": "fixture: accepted"}}
    canon = lambda d: d["states"][0].update(source="canon: fixture", cap_exceptions=json.loads(json.dumps(accept)))  # noqa: E731
    no_mills = lambda d: parity(d, building_fix_mill=(1000, 0))  # noqa: E731
    refuses(lambda d: no_mills(d), "STATE_DELTA", "building_fix_mill 1 levels exceed vanilla's largest holding", "cap_exceptions")
    refuses(edit("state_overrides.json", lambda d: d["states"][0].__setitem__("cap_exceptions", json.loads(json.dumps(accept)))),
            "cites canon")
    refuses(edit("state_overrides.json", lambda d: (canon(d), d["states"][0]["cap_exceptions"]["building_fix_mill"].__setitem__("levels", 2))),
            "must record the row's levels")
    refuses(edit("state_overrides.json", lambda d: (canon(d), d["states"][0]["cap_exceptions"]["building_fix_mill"].__setitem__("accepted", "soon"))),
            "YYYY-MM-DD")
    refuses(edit("state_overrides.json", lambda d: (canon(d), d["states"][0]["cap_exceptions"]["building_fix_mill"].pop("words"))),
            "words")
    p8, by8, v8, _ = planned(no_mills, edit("state_overrides.json", canon))
    assert [(u.key, x.levels) for u in p8.units for x in u.placed if x.building == "building_fix_mill"] == [("STATE_DELTA", 1)]
    assert not v8, v8
    tmp = Path(tempfile.mkdtemp())
    try:                                         # the verifier reads the exception from the config: without it, an error
        shutil.copytree(cfgdir, tmp / "config")
        no_mills(tmp / "config")
        errs = vbh.verify_texts(bh.render_all(p8), game, tmp / "config")
        assert any("STATE_DELTA" in e and "no accepted cap_exceptions" in e for e in errs), errs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    p9, _, _, _ = planned(edit("state_overrides.json", canon))
    assert any("cap_exceptions building_fix_mill is no longer needed" in w for w in p9.warnings), p9.warnings
    # the world cap has no exception: the overrides alone may not exceed it (GAMMA's two owners make 3 levels of 2)
    gamma = {"key": "STATE_GAMMA", "anchor": [25, 25], "buildings": {"building_fix_mill": 1}, "source": "inferred", "why": "test"}
    refuses(lambda d: (parity(d, building_fix_mill=(2, 2)),
                       edit("state_overrides.json", lambda o: o["states"].append(json.loads(json.dumps(gamma))))(d)),
            "the overrides place 3 levels of building_fix_mill", "world total")
    # no history barracks (#14322): the engine would man each level with a battalion outside the military formations
    refuses(edit("profiles.json", lambda d: d["archetypes"]["basic"].__setitem__("barracks_levels", 2)),
            "archetype basic", "barracks come from the military formations")
    refuses(edit("state_overrides.json", lambda d: d["states"][0]["buildings"].__setitem__("building_barrack", 1)),
            "STATE_DELTA", "barracks come from the military formations")
    # the table: required, well-formed, and the retired mine budget refused
    refuses(lambda d: (d / "vanilla_buildings.json").unlink(), "vanilla_buildings.json is missing")
    refuses(lambda d: parity(d, building_port=(1, 2)), "total >= largest")
    refuses(edit("profiles.json", lambda d: d.__setitem__("topup_mine_budget", {"levels": {"building_iron_mine": 1}})),
            "retired by #12166")
    # the method mix's inputs (#14384) fail closed
    refuses(lambda d: (d / "vanilla_pm_mix.json").unlink(), "vanilla_pm_mix.json is missing")
    refuses(edit("vanilla_pm_mix.json", lambda d: d["groups"]["pmg_log"]["strata"][0].__setitem__("permitted", ["pm_saw_mill"])),
            "pmg_log", "malformed")
    refuses(edit("profiles.json", lambda d: d.__setitem__("best_permitted_groups", ["pmg_nope"])),
            "best_permitted_groups", "pmg_nope")
    refuses(edit("profiles.json", lambda d: d.__setitem__("best_permitted_groups", "pmg_log")), "best_permitted_groups")
    refuses(edit("profiles.json", lambda d: d["pm_mix_exempt"]["pmg_log"].__setitem__("archetypes", ["nope"])),
            "pm_mix_exempt pmg_log", "unknown archetype")
    refuses(edit("profiles.json", lambda d: d["pm_mix_exempt"]["pmg_log"].pop("source")), "pm_mix_exempt pmg_log", "source")
    refuses(edit("profiles.json", lambda d: d["pm_mix_exempt"].__setitem__(
        "pmg_nope", {"archetypes": [], "source": "inferred", "why": "test"})), "pm_mix_exempt", "pmg_nope")
    refuses(edit("profiles.json", lambda d: d.__setitem__("best_permitted_groups", ["pmg_log"])),
            "pm_mix_exempt pmg_log", "best_permitted_groups")
    # best_permitted_groups (#14188's key): the group takes its last permitted method and stays out of the mix
    pb, _, vb, _ = planned(edit("profiles.json", lambda d: (d.pop("pm_mix_exempt"),
                                                            d.__setitem__("best_permitted_groups", ["pmg_log"]))))
    assert all(x.pms == ["pm_saw_mill"] for u in pb.units for x in u.placed if x.building == "building_logging_camp")
    assert [(r.stratum, r.entries, r.expected) for r in pb.mix if r.group == "pmg_log"] == [
        ((), 11, {"pm_saw_mill": 11})] and not vb, (pb.mix, vb)
    assert bh.share_budget({("A", "X"): 4, ("B", "X"): 3}, 2) == {("A", "X"): 1, ("B", "X"): 1}
    assert bh.share_budget({("A", "X"): 4}, 9) == {("A", "X"): 4}, "nobody gets more than its need"
    assert bh.share_budget({("A", "X"): 1, ("B", "X"): 1}, 1, {("B", "X"): 5}) == {("A", "X"): 0, ("B", "X"): 1}, "ties by pops"
    # the verifier catches hand-broken output files
    first = next(f for f, t in texts.items() if "region_state:BBB" in t)
    base = texts[first]

    def broken(new: dict[str, str], needle: str) -> None:
        errs = vbh.verify_texts({**texts, **new}, game, cfgdir)
        assert any(needle in e for e in errs), f"verifier missed {needle!r}: {errs}"

    broken({first: base.replace('building = "building_wheat_farm"', 'building = "building_railway"', 1)}, "needs tech railways")
    broken({first: base.replace('"pm_basic_farming"', '"pm_advanced_farming"', 1)}, "needs tech intensive_agriculture")
    broken({first: base.replace("region_state:BBB", "region_state:UNO", 1)}, "c:UNO")
    broken({first: base.replace("region_state:BBB", "region_state:CCC", 1)}, "history/states does not create")
    broken({first: base.replace("region_state:BBB", "region_state:DDD", 1)}, "decentralized c:DDD")
    broken({first: base.rstrip("\n}\n") + "\n"}, "balance")
    drop = base.replace('activate_production_methods = { "pm_basic_farming" }', "activate_production_methods = { }", 1)
    broken({first: drop}, "no method for group")
    owner_file = next(f for f, t in texts.items() if "type = company_fixture_mill" in t)
    broken({owner_file: texts[owner_file].replace("type = company_fixture_mill", "type = company_fixture_unadded", 1)},
           "ownership company 'company_fixture_unadded' is not added by c:AAA")
    # the method mix's two promises (#14384): a law group off its default-first method (AAA may use pm_admin_serf, so
    # only this check fires), and a building under its default-first jobs (BBB's 800-job tool farming)
    admin_file = next(f for f, t in texts.items() if '"pm_admin_simple"' in t)
    broken({admin_file: texts[admin_file].replace('"pm_admin_simple"', '"pm_admin_serf"', 1)},
           "group pmg_admin is not mixed (#14384) but carries pm_admin_serf")
    broken({first: base.replace('"pm_basic_farming"', '"pm_tool_farming"', 1)}, "fewer than its default-first set's")
    # the parity caps (#12166): two blocks of one type in one holding, and levels over a (tightened) table
    at = base.index("\t\t\tcreate_building = {")
    blk = base[at:base.index("\n\t\t\t}\n", at) + 6]
    broken({first: base.replace(blk, blk + blk, 1)}, "create_building blocks of")
    tmp = Path(tempfile.mkdtemp())
    try:
        shutil.copytree(cfgdir, tmp / "config")
        parity(tmp / "config", building_wheat_farm=(1, 1))
        errs = vbh.verify_texts(texts, game, tmp / "config")
        assert any("building_wheat_farm" in e and "world total 1" in e for e in errs), errs
        assert any("building_wheat_farm" in e and "largest holding 1" in e for e in errs), errs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # a later change to country history invalidates a previously valid building
    tmp = Path(tempfile.mkdtemp())
    try:
        shutil.copytree(game, tmp / "game")
        f = tmp / "game" / "common" / "history" / "countries" / "00_start_setup.txt"
        f.write_text(f.read_text(encoding="utf-8").replace("effect_fixture_tier_5 = yes", "effect_fixture_tier_6 = yes"), encoding="utf-8")
        errs = vbh.verify_texts(texts, tmp / "game", cfgdir)
        assert any("tech_bureaucracy" in e and "AAA" in e for e in errs), errs
        f.write_text(f.read_text(encoding="utf-8").replace("c:AAA ?= {", "c:AAA ?= {\n\t\tmystery_effect = yes", 1), encoding="utf-8")
        errs = vbh.verify_texts(texts, tmp / "game", cfgdir)
        assert any("unresolved" in e for e in errs), errs
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if a generated file is stale, invalid or breaks the tech gate")
    ap.add_argument("--update-fixture", action="store_true", help="rewrite mapgen/fixtures/building_history/expected/")
    ap.add_argument("--report-md", type=Path, help="write the review-sheet markdown to this path")
    args = ap.parse_args(argv)
    try:
        if args.update_fixture:
            return update_fixture(MOD_ROOT / "mapgen" / "fixtures" / "building_history")
        return run(MOD_ROOT, CONFIG_DIR, args.check, args.report_md)
    except bh.BuildingHistoryError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
