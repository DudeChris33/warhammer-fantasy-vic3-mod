#!/usr/bin/env python3
"""Gate: Ulthuan's rule land stays temperate in every climate consumer (#11805).

Ruling (Chris, 2026-11-20): Ulthuan is temperate across the whole island with no winter, except its
mountains and the wasteland of Nagarythe. ``mapgen/config/ulthuan_climate.json`` and
``worldgen/ulthuan_climate.py`` define Ulthuan, Nagarythe, the mountains and rule land (Ulthuan minus the
two). On rule land this fails, naming the state and the pixel or cell count, when:

* (a) ``mapgen/derived/climate_zones.png`` gives a zone other than the config's ``zone`` (guards the rule
  whoever rewrites the climate stage, #11869);
* (b) a ``mapgen/derived/biome_grid.png`` cell mostly of rule land is not in
  ``climate_economics.TEMPERATE_FAMILY``;
* (c) the farmland model (``climate_economics.classify`` on the grid and the layer, per pixel) gives a
  class other than ``temperate_forest_hill`` or ``temperate_river_plain`` in a biome-grid cell mostly of rule
  land (the cell rule of (b): one class per cell, so a rule pixel in a cell mostly of Nagarythe is exception
  land at the grid's resolution), or a ``mapgen/config/land_economics_worksheet.csv`` row sets another
  ``arable_class`` on a state holding rule land;
* (d) the season fit (``generate_season_masks.build``, run in memory: needs the vanilla install, never reads
  the three season files on disk, whose currency is ``generate_season_masks.py --check``'s job) leaves snow or
  frost coverage above zero on a strict G2 cell, except within ``CARVE_BLUR`` cells of a cold (D/E) cell;
* (e) ``gfx/map/terrain/mask_snow.png`` (the latitude snow-line material of ``generate_terrain_masks.py``)
  is above zero on a rule-land pixel;
* a Nagarythe row's state key is not the state its anchor lies in (``map_data/state_regions/``).

Exception land is never tested. Exit 0 when every check passes, 1 otherwise. Deterministic, read-only.

Usage::

    python mapgen/validate_ulthuan_climate.py              # all checks (the season fit takes about a minute)
    python mapgen/validate_ulthuan_climate.py --selftest   # synthetic arrays, needs no files
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import canvas_frame, map_config  # noqa: E402
from worldgen import climate_economics as ce  # noqa: E402
from worldgen import raster, scope_additions, state_ownership, ulthuan_climate  # noqa: E402

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
DERIVED_DIR = TOOLS_DIR / "derived"
STATE_REGIONS_DIR = REPO_ROOT / "map_data" / "state_regions"
WORKSHEET = TOOLS_DIR / "config" / "land_economics_worksheet.csv"
CW, CH = map_config.PROVINCES_SIZE
Q = 4                                     # biome grid cell, canvas px


def log(msg: str) -> None:
    print(msg, flush=True)


def report(name: str, counts: dict[str, int], unit: str, detail: dict[str, str] | None = None) -> bool:
    if not counts:
        log(f"{name}: ok")
        return True
    log(f"{name}: FAIL on {sum(counts.values()):,} {unit} in {len(counts)} state(s)")
    for k, v in counts.items():
        log(f"    {k:34s} {v:7,d} {unit}" + (f"  ({detail[k]})" if detail and k in detail else ""))
    return False


def state_labels(packed: np.ndarray, definition: ulthuan_climate.Definition) -> tuple[np.ndarray, list[str]]:
    """Canvas label of the Ulthuan realm's states (index into the key list, -1 elsewhere)."""
    cfg = scope_additions.load(ulthuan_climate.SCOPE_ADDITIONS_PATH, (CW, CH))
    realm = next(a.realm for a in cfg.additions if a.name == definition.addition)
    stem = cfg.realms[realm].file_stem
    files = sorted(STATE_REGIONS_DIR.glob(f"[0-9][0-9]_{stem}.txt"))
    if len(files) != 1:
        raise SystemExit(f"need exactly one state file *_{stem}.txt, found {len(files)}")
    states = state_ownership.parse_state_text(files[0].read_text(encoding="utf-8-sig"))
    colour_state = {int(t[1:], 16): i for i, st in enumerate(states) for t in st.provinces}
    return ulthuan_climate.regions_of(packed, colour_state, missing=-1), [st.key for st in states]


def run(game: Path) -> int:
    t0 = time.time()
    definition, m = ulthuan_climate.load_masks()
    packed = ulthuan_climate.pack_rgb(raster.read_rgb_png(ulthuan_climate.PROVINCES_PNG))
    labels, keys = state_labels(packed, definition)
    log(f"Ulthuan {int(m.land.sum()):,} px: Nagarythe {int(m.nagarythe.sum()):,}, mountains "
        f"{int(m.mountains.sum()):,}, rule land {int(m.rule.sum()):,} [{time.time() - t0:.0f}s]")
    ok = True

    # Nagarythe keys
    bad_keys = {}
    for row in definition.nagarythe:
        ax, ay = row.anchor
        got = keys[labels[ay, ax]] if labels[ay, ax] >= 0 else "(no state)"
        if got != row.state:
            bad_keys[row.state] = f"anchor {list(row.anchor)} lies in {got}"
    if bad_keys:
        ok = False
        log(f"nagarythe keys: FAIL ({len(bad_keys)} row(s); a state was renamed or re-cut: fix the row's key or anchor)")
        for k, v in bad_keys.items():
            log(f"    {k}: {v}")
    else:
        log(f"nagarythe keys: ok ({len(definition.nagarythe)} rows)")

    # crop to the rule land's box, aligned to the biome grid
    ys, xs = np.nonzero(m.rule)
    y0, y1 = (int(ys.min()) // Q) * Q, -(-(int(ys.max()) + 1) // Q) * Q
    x0, x1 = (int(xs.min()) // Q) * Q, -(-(int(xs.max()) + 1) // Q) * Q
    rule = m.rule[y0:y1, x0:x1]
    lab = labels[y0:y1, x0:x1]

    # (a)
    layer, _ = raster.read_indexed_png(DERIVED_DIR / "climate_zones.png")
    zi = json.loads((DERIVED_DIR / "climate_zones_index.json").read_text(encoding="utf-8"))
    code = {c["id"]: c["code"] for c in zi["classes"]}
    zid = next((i for i, c in code.items() if c == definition.zone), None)
    if zid is None:
        raise SystemExit(f"climate_zones_index.json has no zone {definition.zone!r}")
    lay = layer[y0:y1, x0:x1]
    del layer
    bad_a = ulthuan_climate.check_zone(lay, rule, zid)
    detail = {}
    for k in ulthuan_climate.per_state(bad_a, lab, keys):
        i = keys.index(k) if k in keys else -1
        z, n = np.unique(lay[bad_a & (lab == i)], return_counts=True)
        detail[k] = ", ".join(f"{code.get(int(a), 'sea')} {int(b)}" for a, b in sorted(zip(z, n), key=lambda t: -t[1]))
    ok &= report(f"(a) climate zone {definition.zone}", ulthuan_climate.per_state(bad_a, lab, keys), "px", detail)

    # (b)
    bg, _ = raster.read_indexed_png(DERIVED_DIR / "biome_grid.png")
    bi = json.loads((DERIVED_DIR / "biome_grid_index.json").read_text(encoding="utf-8"))
    bname = {c["id"]: c["name"] for c in bi["classes"]}
    fam = [i for i, n in bname.items() if n in ce.TEMPERATE_FAMILY]
    bgc = bg[y0 // Q:y1 // Q, x0 // Q:x1 // Q]
    bad_b = ulthuan_climate.check_biome(bgc, rule, fam, Q)
    detail = {}
    up = np.kron(bgc, np.ones((Q, Q), bgc.dtype))
    for k in ulthuan_climate.per_state(bad_b, lab, keys):
        i = keys.index(k) if k in keys else -1
        z, n = np.unique(up[bad_b & (lab == i)], return_counts=True)
        detail[k] = ", ".join(f"{bname.get(int(a), '?')} {int(b)}" for a, b in sorted(zip(z, n), key=lambda t: -t[1]))
    ok &= report("(b) biome grid in the temperate family", ulthuan_climate.per_state(bad_b, lab, keys), "px", detail)

    # (c)
    lat = np.asarray(canvas_frame.canvas_to_lonlat(0.0, np.arange(CH) + 0.5)[1], np.float64)
    blist = [bname.get(i, "unknown") for i in range(max(bname) + 1)]
    bad_c = ulthuan_climate.check_class(bgc, lay, rule, np.abs(lat[y0:y1]), blist, code, Q)
    loose = int((rule & ~np.kron(ulthuan_climate.block_majority(rule, Q), np.ones((Q, Q), bool))).sum())
    ok &= report(f"(c) farmland class temperate (cells mostly rule land; {loose:,} rule px in other cells not tested)",
                 ulthuan_climate.per_state(bad_c, lab, keys), "px")
    swaps = {}
    with open(WORKSHEET, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            cls = (row.get("arable_class") or "").strip()
            if not cls or cls in ulthuan_climate.TEMPERATE_CLASSES:
                continue
            ax, ay = int(row["anchor_x"]), int(row["anchor_y"])
            r = int(m.region[ay, ax]) if 0 <= ax < CW and 0 <= ay < CH else 0
            if r > 0 and (m.rule & (m.region == r)).any():
                swaps[row["state_key"]] = cls
    if swaps:
        ok = False
        log(f"(c) worksheet arable_class on rule land: FAIL ({len(swaps)} row(s))")
        for k, v in swaps.items():
            log(f"    {k}: arable_class {v}")
    else:
        log("(c) worksheet arable_class on rule land: ok")
    del bg, lay, up

    # (e)
    from PIL import Image
    snow_path = REPO_ROOT / "gfx" / "map" / "terrain" / "mask_snow.png"
    with Image.open(snow_path) as im:
        snow_mask = np.asarray(im)[y0:y1, x0:x1]
    ok &= report("(e) no snow material on rule land", ulthuan_climate.per_state(
        ulthuan_climate.check_snow_material(snow_mask, rule), lab, keys), "px")

    # (d)
    import generate_season_masks as gs
    log("(d) fitting the season masks in memory (the vanilla install is the template)...")
    tpl = gs.load_template(game)
    inp = gs.load_inputs(game, gs.TERRAIN_DIR, tpl, tpl.carve_weights)
    res = gs.build(inp, tpl)
    snow, frost = gs.coverage(inp, res.cn, res.cs, res.carve, tpl, gs.S)
    bad_d = ulthuan_climate.check_season(gs.strict_cells(inp), inp.cold2, snow, frost, gs.CARVE_BLUR)
    lab2 = labels[2::4, 2::4]                      # the state at each G2 cell's centre pixel
    n_strict = int(gs.strict_cells(inp).sum())
    detail = {}
    for k in ulthuan_climate.per_state(bad_d, lab2, keys):
        i = keys.index(k) if k in keys else -1
        sel = bad_d & (lab2 == i)
        detail[k] = f"snow max {snow[sel].max():.2f}, frost max {frost[sel].max():.2f}"
    ok &= report(f"(d) no snow or frost on {n_strict:,} strict cells", ulthuan_climate.per_state(bad_d, lab2, keys),
                 "G2 cells", detail)
    log(f"{'PASS' if ok else 'FAIL'} [{time.time() - t0:.0f}s]")
    return 0 if ok else 1


def selftest() -> int:
    """Synthetic arrays: each forbidden zone, biome, class and snow on a rule cell fails; exception cells never do."""
    uc = ulthuan_climate
    h, w = 16, 16
    rule = np.zeros((h, w), bool)
    rule[:, :8] = True                                    # left half rule land, right half exception land
    codes = {0: "Cfb", 1: "Aw", 2: "ET", 3: "Cs", 4: "Df", 5: "BSh"}
    labels = np.zeros((h, w), np.int32)
    labels[:, 4:] = 1
    keys = ["STATE_A", "STATE_B"]
    # (a)
    layer = np.zeros((h, w), np.uint8)
    assert not uc.check_zone(layer, rule, 0).any()
    for zid in (1, 2, 3, 4, 5):
        lay = layer.copy()
        lay[2, 2] = zid
        lay[2, 12] = zid                                  # exception land: never counted
        assert uc.per_state(uc.check_zone(lay, rule, 0), labels, keys) == {"STATE_A": 1}, codes[zid]
    # (b): names index the grid; island and temperate are in the family
    names = ["unknown", "temperate", "island", "savannah", "jungle", "wasteland", "mountain"]
    fam = [names.index(n) for n in ce.TEMPERATE_FAMILY if n in names]
    grid = np.full((h // Q, w // Q), names.index("island"), np.uint8)
    assert not uc.check_biome(grid, rule, fam, Q).any()
    for bad in ("savannah", "jungle", "wasteland", "mountain"):
        g = grid.copy()
        g[0, 0] = names.index(bad)
        g[0, 3] = names.index(bad)                        # exception land
        assert uc.check_biome(g, rule, fam, Q).sum() == Q * Q, bad
    half = np.zeros((h, w), bool)
    half[:2, :Q] = True                                   # a cell only half rule land is not tested by (b)
    assert not uc.check_biome(np.full_like(grid, names.index("savannah")), half, fam, Q).any()
    # (c): Cfb on island is temperate; Aw / Cs / ET on island, or savannah under Cfb, are not
    lat = np.full(h, 30.0)
    assert not uc.check_class(grid, layer, rule, lat, names, codes, Q).any()
    for zid in (1, 2, 3, 5):
        lay = layer.copy()
        lay[5, 5] = zid
        lay[5, 13] = zid
        assert uc.per_state(uc.check_class(grid, lay, rule, lat, names, codes, Q), labels, keys) == {"STATE_B": 1}, codes[zid]
    g = grid.copy()
    g[1, 0] = names.index("savannah")
    assert uc.check_class(g, layer, rule, lat, names, codes, Q).sum() == Q * Q
    g = np.full_like(grid, names.index("wasteland"))         # a wasteland cell only half rule land: not tested
    assert not uc.check_class(g, layer, half, lat, names, codes, Q).any()
    # (e)
    sm = np.zeros((h, w), np.uint8)
    assert not uc.check_snow_material(sm, rule).any()
    sm[3, 3] = 1
    sm[3, 12] = 255                                        # exception land
    assert uc.per_state(uc.check_snow_material(sm, rule), labels, keys) == {"STATE_A": 1}
    # (d): any snow or frost on a strict cell fails; near a cold cell, or off strict land, it does not
    strict = rule.copy()
    cold = np.zeros((h, w), bool)
    zero = np.zeros((h, w))
    assert not uc.check_season(strict, cold, zero, zero, 2.0).any()
    for field in ("snow", "frost"):
        s = zero.copy()
        s[8, 2] = 0.01
        s[8, 12] = 1.0                                     # exception land
        bad = uc.check_season(strict, cold, s if field == "snow" else zero, s if field == "frost" else zero, 2.0)
        assert uc.per_state(bad, labels, keys) == {"STATE_A": 1}, field
    c = cold.copy()
    c[8, 4] = True                                         # a cold cell two cells off: within the blur
    s = zero.copy()
    s[8, 2] = 1.0
    assert not uc.check_season(strict, c, s, zero, 2.0).any()
    s[8, 0] = 1.0                                          # four cells off: tested
    assert uc.check_season(strict, c, s, zero, 2.0).sum() == 1
    log("selftest ok")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true", help="synthetic arrays, needs no files")
    ap.add_argument("--game", type=Path, default=None, help="Victoria 3 install's game folder (season template)")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    from measure_vanilla_frame import VANILLA_ROOT
    return run(args.game or VANILLA_ROOT)


if __name__ == "__main__":
    raise SystemExit(main())
