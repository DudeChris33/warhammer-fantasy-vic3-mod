#!/usr/bin/env python3
"""Generator: the climate zone layer, assigned from lore first (board #8202; method #11869).

Chris's evidence order (2026-11-22): **canon text > real-world parallel > the Total War climate map >
the physical model**. Every land pixel takes, in that order:

1. the zone of a cited row of the hand-authored ``mapgen/config/climate_assignment.json``
   (``schema.load_climate_assignment``; rasterized by ``worldgen.climate_assignment``): a set of states,
   each resolved by the land region its anchor lies in, a canvas polygon, or one of Ulthuan's masks
   (``worldgen.ulthuan_climate``: the ``ulthuan: "rule"`` row takes the zone of
   ``mapgen/config/ulthuan_climate.json``, Chris 2026-11-20, #11805). Canon beats parallel on every
   cell both claim; inside a rank the later row wins. The file's ``soften`` block (Chris 2026-11-28) then
   domain-warps the hand-placed polygon rows' edges by a seeded smooth displacement field on land no
   ``states`` or ``ulthuan`` row selects, closes unclaimed slivers between polygons and merges the pieces the
   warp leaves below a minimum size (``worldgen.climate_assignment._soften``); drawn-state borders and Ulthuan
   stay exact, and the index records the settings;
2. else the Total War ground class of its working cell (``generate_terrain_masks.compose_biome`` with
   the model blanked, ``load_inputs(model=False)``: the same composition the terrain biome grid is
   painted from, so the two layers cannot disagree on the same land) through the file's ``tww3`` class
   table, whose latitude bands test the terrain layer's wandered latitude
   (``generate_terrain_masks.wandered_latitude``);
3. else the unchanged physical model ``worldgen.climate`` (#8202: fourteen Koppen-style zones from the
   land/sea mask, the heightmap and Chris's warm/cold current drawing, settings frozen by acceptance in
   ``mapgen/config/climate_settings.json``), run at 1/4 scale and nearest-filled to the canvas.

It writes:

* ``mapgen/derived/climate_zones.png`` -- 8192x3616 indexed PNG, value = class id (index into
  ``worldgen.climate.CLASSES``), 255 = sea or lake;
* ``mapgen/derived/climate_zones_index.json`` -- class ids, names, colours, land share per class; the
  SHA-256 of every input (the JSON inputs newline-normalized, the rasters as raw bytes, and the derived
  arrays ``assignment_sha256`` = the row-id raster and ``tww3_grid_sha256`` = the class grid used, so a
  province re-cut that moves no state does not stale ``--check``); ``grid_sha256`` of the physics grid
  and ``layer_sha256`` of the decoded canvas layer (what the terrain biome grid and the farmland stamp
  of #3677 record); ``kinds`` (land share per source kind: canon, canon+parallel, parallel,
  tww3_placed, tww3_frame, physics); ``rows`` (per row: rank, selector, zone, ``selected_px``,
  ``won_px``, ``lost_to``); ``polygon_over_states``; ``fallback_regions`` (every land region with
  physics cells, by naming-worksheet name + anchor or centroid, largest first) and
  ``uncovered_drawn_regions`` (drawn regions with land no row wins: the research worklist);
* with ``--states``: ``mapgen/derived/state_climate_index.json`` -- per drawn state the dominant zone and
  the share of each zone, keyed on ``state_key`` with the worksheet name as anchor (never the number).

Inputs: ``derived/land_sea_mask.png``, ``map_data/heightmap.png``, the drawing registered as source layer
``climate_currents`` (``sources/geology/winds_and_currents.png``), ``climate_settings.json``,
``climate_assignment.json``, ``ulthuan_climate.json`` with ``in_scope_additions.json``,
``map_data/provinces.png``, ``mapgen/derived/provinces_index.json`` and ``land_regions_index.json``
(so the stage runs after ``generate_provinces.py``), and everything ``generate_terrain_masks.load_inputs``
reads except the climate layer (the TWW3 climate map and its registrations, the Old World mod
settlement table, ``hub_worksheet.json``, ``climate_overrides.json``, the arable heatmap): so it
needs ``sources/`` and refuses without it, as the terrain masks do. That a ``states`` row's key still
names the state at its anchor is checked by ``generate_land_regions.py``, which knows the keys. No
clock, randomness or network.

Usage::

    python mapgen/generate_climate_zones.py             # write layer + index
    python mapgen/generate_climate_zones.py --dry-run   # compute + report, write nothing
    python mapgen/generate_climate_zones.py --check     # regenerate, diff the committed files
    python mapgen/generate_climate_zones.py --render    # review pictures to scratchpad/ (see render())
    python mapgen/generate_climate_zones.py --states    # per-state table (after generate_land_regions.py)
    python mapgen/generate_climate_zones.py --states --check

``--check`` compares decoded layer pixels and the index JSON, not PNG file bytes (those depend on the
Pillow build). A changed row, a regenerated heightmap or mask, or a move in the composed Total War class
under land no row covers moves the picture: re-render and have Chris accept it, never loosen the check.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

Image.MAX_IMAGE_PIXELS = None

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import map_config  # noqa: E402
from worldgen import climate, raster, schema, sources, ulthuan_climate  # noqa: E402
from worldgen import climate_assignment as ca  # noqa: E402

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
DERIVED_DIR = TOOLS_DIR / "derived"
SCRATCH_DIR = REPO_ROOT / "scratchpad"  # QA renders and previews; gitignored at the repo root

MASK_PATH = DERIVED_DIR / "land_sea_mask.png"
HEIGHTMAP_PATH = REPO_ROOT / "map_data" / "heightmap.png"
SETTINGS_PATH = TOOLS_DIR / "config" / "climate_settings.json"
LAYERS_PATH = TOOLS_DIR / "config" / "source_layers.json"
SOURCE_LAYER_KEY = "climate_currents"
ASSIGNMENT_PATH = TOOLS_DIR / "config" / "climate_assignment.json"
ULTHUAN_PATH = ulthuan_climate.CONFIG_PATH
NAMING_WORKSHEET = TOOLS_DIR / "config" / "land_regions_worksheet.csv"

OUT_PNG = DERIVED_DIR / "climate_zones.png"
OUT_INDEX = DERIVED_DIR / "climate_zones_index.json"
OUT_STATES = DERIVED_DIR / "state_climate_index.json"

SEA = 255
CANVAS_W, CANVAS_H = map_config.PROVINCES_SIZE
#: Source-kind render colours, in ``climate_assignment.KINDS`` order.
KIND_COLOURS = [(0, 105, 45), (0, 170, 140), (95, 165, 235), (235, 150, 30), (250, 215, 120), (205, 35, 35)]


def log(msg: str, t0: float | None = None) -> None:
    stamp = f"  [{time.time() - t0:5.1f}s]" if t0 is not None else ""
    print(f"{msg}{stamp}", flush=True)


def _sha(path: Path, text: bool = False) -> str:
    """SHA-256 of an input. A ``text`` input is hashed with a BOM stripped and ``\\r\\n`` -> ``\\n``:
    ``core.autocrlf`` checks committed LF files out as CRLF, and the index must not move with it
    (#3677). Binary inputs are hashed as raw bytes."""
    data = path.read_bytes()
    if text:
        if data.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def layer_sha256(layer: np.ndarray) -> str:
    """SHA-256 of the decoded canvas class raster (uint8, row order): the identity of the layer a
    reader actually decodes, whatever the PNG encoder wrote (#3677)."""
    return hashlib.sha256(np.ascontiguousarray(layer, dtype=np.uint8).tobytes()).hexdigest()


def array_sha256(a: np.ndarray) -> str:
    return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()


def drawing_path() -> Path:
    layers = json.loads(LAYERS_PATH.read_text(encoding="utf-8"))
    return sources.resolve_source_path(layers[SOURCE_LAYER_KEY])


def physics_layer(land_full: np.ndarray, t0: float) -> tuple[np.ndarray, np.ndarray]:
    """``(grid, layer)``: the physical model's 904x2048 class grid and its nearest fill to the canvas."""
    drawing = drawing_path()
    if not drawing.is_file():
        raise SystemExit(f"currents drawing not found at {drawing} (source layer {SOURCE_LAYER_KEY!r}; "
                         f"sources/ is local -- see mapgen/SOURCES.md)")
    hm = raster.read_gray16_png(HEIGHTMAP_PATH)
    hw, hh = map_config.HEIGHTMAP_SIZE
    if hm.shape != (hh, hw):
        raise SystemExit(f"heightmap is {hm.shape[1]}x{hm.shape[0]}, expected {hw}x{hh}")
    red, cya = climate.read_currents(drawing)
    if red.shape != (CANVAS_H, CANVAS_W):
        raise SystemExit(f"currents drawing is {red.shape[1]}x{red.shape[0]}, expected {CANVAS_W}x{CANVAS_H}")
    settings = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    unknown = sorted(set(settings) - set(climate.DEFAULT))
    if unknown:
        raise SystemExit(f"{SETTINGS_PATH}: unknown parameters {unknown}")
    log("running the physical model at 1/4 scale (the fallback)...", t0)
    inp = climate.prepare_inputs(land_full, hm, red, cya, climate.SCALE)
    del hm
    grid = climate.run(inp, settings)["k"].astype(np.uint8)
    S = climate.SCALE
    # the fill reference is the block mean > 0.5 (the accepted render's), not the model's BOX-resized mask
    h, w = grid.shape
    fill_land = land_full.reshape(h, S, w, S).mean(axis=(1, 3)) > 0.5
    near = ndi.distance_transform_edt(~fill_land, return_distances=False, return_indices=True)
    layer = np.repeat(np.repeat(grid[near[0], near[1]], S, 0), S, 1)
    return grid, np.where(land_full, layer, SEA).astype(np.uint8)


def tww3_tier(table: "schema.ClimateAssignment", t0: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[str]]:
    """``(zone4, class4, placed4, class_names)`` on the terrain layer's working grid: the Total War
    class of each cell as ``compose_biome`` builds it with the model blanked (``UNKNOWN`` where TWW3
    does not reach), sea cells filled from the nearest land cell (the biome grid's rule), and its zone
    under the table. ``placed4`` marks cells whose class came through a pair-based placement or the Old
    World settlement table (else the coarse frame registration)."""
    import generate_terrain_masks as gtm
    log("composing the Total War classes (generate_terrain_masks.compose_biome, model blanked)...", t0)
    inp = gtm.load_inputs(model=False)
    seed = map_config.SEED
    biome, land4, _demoted, use_proxy = gtm.compose_biome(inp, seed)
    cls = np.where(use_proxy, gtm.UNKNOWN, biome).astype(np.uint8)
    placed = (inp.placed | (inp.biome_ow != gtm.UNKNOWN)) & ~use_proxy
    if land4.any():
        _d, (iy, ix) = ndi.distance_transform_edt(~land4, return_indices=True)
        cls = np.where(land4, cls, cls[iy, ix]).astype(np.uint8)
        placed = np.where(land4, placed, placed[iy, ix])
    abs_lat = np.abs(gtm.wandered_latitude(cls.shape[0], cls.shape[1], seed))
    zone4 = ca.tww3_zones(cls, abs_lat, table.tww3_classes, gtm.BIOME_NAMES, climate.IDX)
    return zone4, cls, placed, list(gtm.BIOME_NAMES)


def _naming_rows() -> list[dict]:
    if not NAMING_WORKSHEET.is_file():
        return []
    with open(NAMING_WORKSHEET, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def region_reports(region: np.ndarray, land: np.ndarray, kinds: np.ndarray, row_id: np.ndarray) -> tuple[list, list]:
    """``(fallback_regions, uncovered_drawn_regions)`` of the index. A region is named by the naming
    worksheet row whose anchor lies in it (``name`` + ``anchor``; the first named one, else the first),
    else by its centroid: never by its id, which is a flood-fill label."""
    lri = json.loads(ulthuan_climate.LAND_REGIONS_INDEX.read_text(encoding="utf-8"))
    kind_of = {int(c["region"]): c["kind"] for c in lri["cells"]}
    lab = np.where(land, region, 0).astype(np.int64)
    n = int(lab.max()) + 1
    land_px = np.bincount(lab.ravel(), minlength=n)
    phys_px = np.bincount(lab[kinds == 5], minlength=n)
    tww3_px = np.bincount(lab[(kinds == 3) | (kinds == 4)], minlength=n)
    norow_px = np.bincount(lab[land & (row_id < 0)], minlength=n)
    names: dict[int, tuple[str, list[int]]] = {}
    h, w = region.shape
    for r in _naming_rows():
        try:
            x, y = int(r["anchor_x"]), int(r["anchor_y"])
        except (KeyError, ValueError):
            continue
        if not (0 <= x < w and 0 <= y < h) or region[y, x] <= 0:
            continue
        k = int(region[y, x])
        if k not in names or (not names[k][0] and r["name"].strip()):
            names[k] = (r["name"].strip(), [x, y])
    need = {k for k in range(1, n) if (phys_px[k] or (norow_px[k] and kind_of.get(k) == "drawn")) and k not in names}
    cents = {}
    if need:
        ys, xs = np.nonzero(np.isin(lab, sorted(need)))
        ids = lab[ys, xs]
        cnt = np.bincount(ids, minlength=n)
        cx = np.bincount(ids, weights=xs, minlength=n)
        cy = np.bincount(ids, weights=ys, minlength=n)
        cents = {k: [int(round(cx[k] / cnt[k])), int(round(cy[k] / cnt[k]))] for k in need if cnt[k]}

    def ident(k: int) -> dict:
        if k in names:
            return {"name": names[k][0], "anchor": names[k][1]}
        return {"name": "", "centroid": cents.get(k)}

    fallback = []
    for k in range(n):
        if not phys_px[k]:
            continue
        e = ident(k) if k else {"name": "(land with no region)"}
        e.update({"kind": kind_of.get(k, "none"), "land_px": int(land_px[k]), "physics_px": int(phys_px[k]),
                  "tww3_px": int(tww3_px[k]), "physics_share": round(int(phys_px[k]) / int(land_px[k]), 4)})
        fallback.append(e)
    fallback.sort(key=lambda e: (-e["physics_px"], e["name"], str(e.get("anchor", e.get("centroid")))))
    uncovered = []
    for k in range(1, n):
        if kind_of.get(k) == "drawn" and norow_px[k]:
            e = ident(k)
            e.update({"land_px": int(land_px[k]), "no_row_px": int(norow_px[k]),
                      "tww3_px": int(tww3_px[k]), "physics_px": int(phys_px[k])})
            uncovered.append(e)
    uncovered.sort(key=lambda e: (-e["no_row_px"], e["name"], str(e.get("anchor", e.get("centroid")))))
    return fallback, uncovered


def compute(t0: float) -> tuple[np.ndarray, np.ndarray, dict, dict]:
    """Return ``(grid, layer, index, ctx)``: the physics class grid, the canvas class raster, the index
    and the rasters ``render`` reuses (``ctx``: ``kinds``, ``row_id``, ``physics``, ``land``)."""
    for pth, hint in ((MASK_PATH, "generate_coastline_mask.py"), (HEIGHTMAP_PATH, "generate_heightmap.py"),
                      (SETTINGS_PATH, "(hand-authored)"), (ASSIGNMENT_PATH, "(hand-authored)")):
        if not pth.is_file():
            raise SystemExit(f"{pth} not found -- run mapgen/{hint} first")
    log("loading inputs (mask, heightmap, currents drawing, settings, assignment table)...", t0)
    land_full = raster.read_mask_png(MASK_PATH)
    if land_full.shape != (CANVAS_H, CANVAS_W):
        raise SystemExit(f"land mask is {land_full.shape}, expected {(CANVAS_H, CANVAS_W)}")
    import generate_terrain_masks as gtm
    codes = [c[0] for c in climate.CLASSES]
    try:
        table = schema.load_climate_assignment(ASSIGNMENT_PATH, (CANVAS_W, CANVAS_H), codes, gtm.BIOME_NAMES[1:])
    except schema.SchemaError as exc:
        raise SystemExit(str(exc))
    grid, phys = physics_layer(land_full, t0)
    log("resolving the assignment rows (Ulthuan's masks, the land region of every anchor)...", t0)
    ul_def, ul = ulthuan_climate.load_masks(ULTHUAN_PATH)
    if ul_def.zone not in climate.IDX:
        raise SystemExit(f"{ULTHUAN_PATH.name}: zone {ul_def.zone!r} is not a climate class code")
    soften = None
    if table.soften is not None:
        soften = ca.Soften(table.soften["amplitude_px"], table.soften["sigma_px"], table.soften["min_fragment_px"],
                           map_config.SEED, table.soften["close_gaps_px"])
    try:
        assigned, row_id, stats = ca.rasterize(
            table.rows, ul.region, land_full, {"rule": ul.rule, "nagarythe": ul.nagarythe, "mountains": ul.mountains},
            climate.IDX, ul_def.zone, soften)
        over = ca.polygon_over_states(table.rows, row_id, ul.region, land_full,
                                      {"rule": ul.rule, "nagarythe": ul.nagarythe, "mountains": ul.mountains})
    except ValueError as exc:
        raise SystemExit(f"{ASSIGNMENT_PATH.name}: {exc} -- fix the row's anchor or states, then run --from climate")
    zone4, cls4, placed4, _names = tww3_tier(table, t0)
    Q = gtm.Q
    up = lambda a: np.repeat(np.repeat(a, Q, 0), Q, 1)
    tww3 = up(zone4)
    sigma = table.soften.get("majority_sigma_px", 0.0) if table.soften else 0.0
    min_comp = int(table.soften.get("min_component_px", 0)) if table.soften else 0
    speckle = None
    if sigma > 0 or min_comp > 0:
        # the lower tiers (TWW3 class, else physics) are upsampled from 4 px and 1/4-scale grids: a majority
        # filter rounds their stair-steps, then a speckle pass merges every small free component (Chris
        # 2026-11-28: "clean up the <4px splotches"); rows' cells and every states/ulthuan pixel are untouched
        log(f"smoothing the lower tiers (majority, sigma {sigma:g} px) and merging specks under {min_comp} px...", t0)
        lower = np.where(tww3 != ca.NONE, tww3, phys).astype(np.uint8)
        lower_kind = np.where(tww3 != ca.NONE, np.where(up(placed4), 3, 4), 5).astype(np.uint8)
        del tww3
        lower = ca.majority(lower, land_full, sigma)
        lower_kind = ca.majority(lower_kind, land_full, sigma)
        layer = ca.compose(assigned, lower, phys, land_full, SEA)
        kinds = ca.kind_raster(table.rows, row_id, np.where(lower_kind < 5, 0, ca.NONE).astype(np.uint8),
                               lower_kind == 3, land_full)
        del lower, lower_kind
        frozen = ca.selected_mask(table.rows, ul.region, land_full,
                                  {"rule": ul.rule, "nagarythe": ul.nagarythe, "mountains": ul.mountains})
        speckle = ca.clean_speckle(layer, [row_id, kinds], land_full, frozen, min_comp)
        del frozen
        won = np.bincount(row_id[row_id >= 0].astype(np.int64), minlength=len(stats))
        for i, s in enumerate(stats):
            s.won_px = int(won[i])
        log(f"  specks: {speckle['small_before']} components under {min_comp} px bordering another zone before, "
            f"{speckle['small_after']} after ({speckle['merged_px']:,} px merged in {speckle['passes']} passes)", t0)
    else:
        layer = ca.compose(assigned, tww3, phys, land_full, SEA)
        kinds = ca.kind_raster(table.rows, row_id, tww3, up(placed4), land_full)
        del tww3
    del assigned
    log("reporting...", t0)
    fallback, uncovered = region_reports(ul.region, land_full, kinds, row_id)
    total = int(land_full.sum())
    classes = []
    for i, (code, name, col) in enumerate(climate.CLASSES):
        n = int((layer == i).sum())
        classes.append({"id": i, "code": code, "name": name, "color": list(col),
                        "land_px": n, "land_share": round(n / total, 5) if total else 0.0})
    index = {
        "schema": 2,
        "board": 8202,
        "method": "#11869: cited assignment rows (canon over parallel), else the Total War class table, else the physical model",
        "canvas": [CANVAS_W, CANVAS_H],
        "model_grid": [int(grid.shape[1]), int(grid.shape[0])],
        "sea_value": SEA,
        "classes": classes,
        "inputs": {
            "land_sea_mask.png": _sha(MASK_PATH),
            "heightmap.png": _sha(HEIGHTMAP_PATH),
            "winds_and_currents.png": _sha(drawing_path()),
            "climate_settings.json": _sha(SETTINGS_PATH, text=True),
            "climate_assignment.json": _sha(ASSIGNMENT_PATH, text=True),
            "ulthuan_climate.json": _sha(ULTHUAN_PATH, text=True),
            "assignment_sha256": array_sha256(row_id),
            "tww3_grid_sha256": array_sha256(cls4),
        },
        "tww3": {"source": table.tww3_source,
                 "classes": {k: [{"max_abs_lat": b.max_abs_lat, "zone": b.zone} if b.max_abs_lat is not None
                                 else {"zone": b.zone} for b in v] for k, v in table.tww3_classes.items()}},
        "soften": None if soften is None else {
            "amplitude_px": soften.amplitude_px, "sigma_px": soften.sigma_px,
            "min_fragment_px": soften.min_fragment_px, "close_gaps_px": soften.close_gaps_px, "seed": int(soften.seed), "field_step_px": ca.FIELD_STEP,
            "applies_to": "polygon rows on land no states or ulthuan row selects"},
        "cleanup": None if speckle is None else {
            "majority_sigma_px": sigma, "min_component_px": min_comp,
            "applies_to": "the lower tiers (majority); every land pixel no states or ulthuan row selects (specks)",
            **speckle},
        "kinds": ca.kind_shares(kinds, land_full),
        "rows": [{"name": s.name, "rank": "canon" if s.rank else "parallel", "selector": s.selector, "zone": s.zone,
                  "selected_px": s.selected_px, "won_px": s.won_px, "lost_to": s.lost_to} for s in stats],
        "polygon_over_states": over,
        "fallback_regions": fallback,
        "uncovered_drawn_regions": uncovered,
        "grid_sha256": array_sha256(grid),
        "layer_sha256": layer_sha256(layer),
    }
    del ul
    return grid, layer, index, dict(kinds=kinds, row_id=row_id, physics=phys, land=land_full)


def write_outputs(layer: np.ndarray, index: dict, png: Path, idx_path: Path) -> None:
    palette = [tuple(c["color"]) for c in index["classes"]]
    png.parent.mkdir(parents=True, exist_ok=True)
    raster.write_indexed_png(png, layer, palette)
    idx_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8", newline="\n")


# --------------------------------------------------------------------------- review renders (scratchpad/)

def _font(size: int):
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def _palette(index: dict) -> np.ndarray:
    return np.array([c["color"] for c in index["classes"]] + [(30, 40, 90)], np.uint8)


def _flat(layer: np.ndarray, pal: np.ndarray) -> np.ndarray:
    return pal[np.where(layer == SEA, len(pal) - 1, layer)]


def _legend(im: Image.Image, items: list[tuple[tuple, str]], size: int = 26) -> Image.Image:
    d = ImageDraw.Draw(im)
    f = _font(size)
    step = int(size * 1.55)
    x, y = 30, im.height - step * len(items) - 30
    width = max(d.textlength(t, font=f) for _c, t in items) + 90
    d.rectangle([x - 12, y - 12, x + width, im.height - 18], fill=(255, 255, 255), outline=(0, 0, 0))
    for col, text in items:
        d.rectangle([x, y, x + 44, y + int(size * 1.08)], fill=tuple(col), outline=(0, 0, 0))
        d.text((x + 58, y - 2), text, fill=(0, 0, 0), font=f)
        y += step
    return im


def render(layer: np.ndarray, index: dict, ctx: dict, before: np.ndarray | None, out_dir: Path) -> None:
    """Review pictures (never read by a generator):

    * ``climate_zones_flat.png`` and ``climate_zones_preview.png`` (the drawn currents on top), half scale;
    * ``climate_before_after.png``: the committed layer on disk (before this run) over the new one, one
      palette and legend;
    * ``climate_source_kinds.png``: canon, canon+parallel, parallel, TWW3 placed, TWW3 frame-only and
      physics as flat colours, each kind's land share in the legend;
    * ``climate_realms.png`` and ``climate_realm_comparison.csv``: per state file ``00``-``19`` a
      before/after crop with state borders, and its zone shares before and after with its kind shares
      (they read the committed ``map_data/state_regions/`` for the review sheet only; skipped with a log
      line when the files are absent)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cl = index["classes"]
    pal = _palette(index)
    flat = _flat(layer, pal)
    zone_items = [(c["color"], f"{c['name']} ({c['code']}) {100 * c['land_share']:.1f}%") for c in cl]
    small = lambda a: Image.fromarray(a).resize((4096, 1808), Image.NEAREST)
    _legend(small(flat), zone_items).save(out_dir / "climate_zones_flat.png")
    red, cya = climate.read_currents(drawing_path())
    comp = flat.astype(np.float32)
    for msk, col in ((red, (255, 0, 0)), (cya, (0, 255, 255))):
        t = np.clip(ndi.maximum_filter(msk, size=7), 0, 1)[..., None]
        comp = comp * (1 - t) + np.array(col, np.float32) * t
    _legend(small(comp.astype(np.uint8)), zone_items).save(out_dir / "climate_zones_preview.png")
    del comp, red, cya
    log(f"wrote {out_dir / 'climate_zones_flat.png'} and climate_zones_preview.png")
    # source kinds
    kinds = ctx["kinds"]
    kpal = np.array(KIND_COLOURS + [(30, 40, 90)], np.uint8)
    kimg = kpal[np.where(kinds == 255, len(KIND_COLOURS), kinds)]
    kitems = [(KIND_COLOURS[i], f"{k} {100 * index['kinds'][k]:.1f}% of land") for i, k in enumerate(ca.KINDS)]
    _legend(small(kimg), kitems, 30).save(out_dir / "climate_source_kinds.png")
    del kimg
    log(f"wrote {out_dir / 'climate_source_kinds.png'}")
    if before is None or before.shape != layer.shape:
        log("no committed layer on disk: before/after and realm renders skipped")
        return
    land = ctx["land"]
    tot = int(land.sum())
    bcount = np.bincount(before[land & (before != SEA)], minlength=len(cl))[:len(cl)]
    bflat = _flat(before, pal)
    half = (4096, 1808)
    sheet = Image.new("RGB", (half[0], half[1] * 2 + 60), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    f = _font(34)
    sheet.paste(Image.fromarray(bflat).resize(half, Image.NEAREST), (0, 30))
    sheet.paste(Image.fromarray(flat).resize(half, Image.NEAREST), (0, half[1] + 60))
    d.text((12, 0), "BEFORE: the committed layer (physics model + lore patches + Ulthuan rule)", fill=(0, 0, 0), font=f)
    d.text((12, half[1] + 30), "AFTER: assigned rows > Total War class table > physics fallback (#11869)", fill=(0, 0, 0), font=f)
    items = [(c["color"], f"{c['code']} {100 * bcount[c['id']] / tot:.1f}% -> {100 * c['land_share']:.1f}%") for c in cl]
    _legend(sheet, items, 30).save(out_dir / "climate_before_after.png")
    log(f"wrote {out_dir / 'climate_before_after.png'}")
    realm_sheet(layer, before, flat, bflat, kinds, land, index, out_dir)


def realm_sheet(layer, before, flat, bflat, kinds, land, index, out_dir: Path) -> None:
    sr = REPO_ROOT / "map_data" / "state_regions"
    if not sr.is_dir() or not any(sr.glob("[01]*.txt")):
        log("map_data/state_regions absent: realm sheet skipped")
        return
    import tabulate_state_prior as tsp
    states, stem_of = tsp._load_states(REPO_ROOT, set(range(1_000_000)))
    stems = sorted({stem_of[s.key] for s in states})
    rgb = raster.read_rgb_png(REPO_ROOT / "map_data" / "provinces.png")
    lab = tsp._state_raster(rgb, states, False, {s.key: set(s.impassable) for s in states})
    del rgb
    file_of_state = np.zeros(len(states) + 1, np.int16)
    file_of_state[0] = -1
    for i, s in enumerate(states, start=1):
        file_of_state[i] = stems.index(stem_of[s.key])
    fid = file_of_state[lab]
    edge = np.zeros(lab.shape, bool)
    edge[:, 1:] |= lab[:, 1:] != lab[:, :-1]
    edge[1:, :] |= lab[1:, :] != lab[:-1, :]
    edge &= land
    codes = [c["code"] for c in index["classes"]]
    font = _font(22)
    tiles, rows_csv = [], []
    for k, stem in enumerate(stems):
        m = fid == k
        if not m.any():
            continue
        ys, xs = np.nonzero(m)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        pad = 20
        y0, y1, x0, x1 = max(0, y0 - pad), min(lab.shape[0], y1 + pad), max(0, x0 - pad), min(lab.shape[1], x1 + pad)
        if x1 - x0 > 3000:   # a file spanning the seam or the whole width: show it whole
            x0, x1 = 0, lab.shape[1]
        sub = (slice(y0, y1), slice(x0, x1))
        dim = ~m[sub] & land[sub]
        panels = []
        for img in (bflat, flat):
            a = img[sub].astype(np.float32)
            a[dim] = a[dim] * 0.35 + 255 * 0.65
            a[edge[sub] & m[sub]] = (0, 0, 0)
            panels.append(Image.fromarray(a.astype(np.uint8)))
        scale = min(1.0, 700 / panels[0].height, 900 / panels[0].width)
        size = (max(1, int(panels[0].width * scale)), max(1, int(panels[0].height * scale)))
        panels = [p.resize(size, Image.LANCZOS) for p in panels]
        tile = Image.new("RGB", (size[0] * 2 + 16, size[1] + 34), (255, 255, 255))
        mk = m & land
        n = int(mk.sum())
        b = np.bincount(before[mk], minlength=256)[:len(codes)] / n
        a_ = np.bincount(layer[mk], minlength=256)[:len(codes)] / n
        kk = np.bincount(kinds[mk], minlength=256)[:len(ca.KINDS)] / n
        top = lambda v: " ".join(f"{codes[i]} {v[i]:.0%}" for i in np.argsort(-v)[:3] if v[i] >= 0.05)
        ImageDraw.Draw(tile).text((4, 4), f"{stem}  before: {top(b)}  |  after: {top(a_)}  |  rows {kk[:3].sum():.0%}",
                                  fill=(0, 0, 0), font=font)
        tile.paste(panels[0], (0, 34))
        tile.paste(panels[1], (size[0] + 16, 34))
        tiles.append(tile)
        row = {"state_file": stem, "land_px": n}
        for i, c in enumerate(codes):
            row[f"before_{c}"] = round(float(b[i]), 4)
            row[f"after_{c}"] = round(float(a_[i]), 4)
        for i, kname in enumerate(ca.KINDS):
            row[f"kind_{kname}"] = round(float(kk[i]), 4)
        rows_csv.append(row)
    cols = 2
    colw = [max((t.width for t in tiles[c::cols]), default=0) for c in range(cols)]
    rowh = [max(t.height for t in tiles[r * cols:(r + 1) * cols]) for r in range((len(tiles) + cols - 1) // cols)]
    sheet = Image.new("RGB", (sum(colw) + 20, sum(rowh) + 10 * len(rowh)), (255, 255, 255))
    y = 0
    for r, h in enumerate(rowh):
        x = 0
        for c in range(cols):
            if r * cols + c < len(tiles):
                sheet.paste(tiles[r * cols + c], (x, y))
            x += colw[c] + 20
        y += h + 10
    sheet.save(out_dir / "climate_realms.png")
    with open(out_dir / "climate_realm_comparison.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(rows_csv[0]))
        w.writeheader()
        w.writerows(rows_csv)
    log(f"wrote {out_dir / 'climate_realms.png'} and climate_realm_comparison.csv ({len(tiles)} state files)")


def zone_shares(row: np.ndarray, codes: list[str]) -> tuple[int, str | None, dict]:
    """``(land px, dominant code or None, {code: share})`` from one state's per-class pixel counts.
    Ties go to the lowest class id; a state with no land pixel in the layer has no dominant zone."""
    tot = int(row.sum())
    if not tot:
        return 0, None, {}
    dom = codes[int(np.argmax(row))]
    return tot, dom, {codes[c]: round(int(row[c]) / tot, 4) for c in range(len(codes)) if row[c]}


def state_table(layer: np.ndarray, index: dict) -> dict:
    """Per drawn state: dominant zone and the share of each zone over its passable land pixels."""
    import tabulate_state_prior as tsp
    from worldgen import land_naming

    ws_path = NAMING_WORKSHEET
    with open(ws_path, newline="", encoding="utf-8") as fh:
        ws_rows = {int(r["region_id"]): r for r in csv.DictReader(fh)}
    drawn_ids = {i for i, r in ws_rows.items() if r["kind"] == "drawn"}
    states, _stem = tsp._load_states(REPO_ROOT, drawn_ids)
    missing = sorted(drawn_ids - {st.id for st in states})
    if missing:
        # state_merges folds some named rows into a neighbour; they have no state of their own
        log(f"note: {len(missing)} drawn worksheet rows have no emitted state (region_id): {missing}")
    impass_of = {st.key: set(st.impassable) for st in states}
    rgb = raster.read_rgb_png(REPO_ROOT / "map_data" / "provinces.png")
    if rgb.shape[:2] != layer.shape:
        raise SystemExit(f"provinces.png is {rgb.shape[1]}x{rgb.shape[0]}, "
                         f"expected {layer.shape[1]}x{layer.shape[0]}")
    lab = tsp._state_raster(rgb, states, True, impass_of)
    del rgb
    ncls = len(index["classes"])
    codes = [c["code"] for c in index["classes"]]
    ok = (lab > 0) & (layer != SEA)
    counts = np.zeros((len(states) + 1, ncls), np.int64)
    np.add.at(counts, (lab[ok], layer[ok].astype(np.int64)), 1)
    names = land_naming.load_worksheet_names(ws_path)
    out = []
    for i, st in sorted(enumerate(states, start=1), key=lambda t: t[1].key):
        tot, dom, shares = zone_shares(counts[i], codes)
        out.append({
            "state_key": st.key,
            "worksheet_name": ws_rows[st.id]["name"],
            "name": names.names.get(st.id, ""),
            "land_px": tot,
            "dominant": dom,
            "shares": shares,
        })
    return {"schema": 2, "board": 8202, "layer_sha256": index["layer_sha256"], "states": out}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="compute and report, write nothing")
    p.add_argument("--check", action="store_true", help="regenerate and diff the committed files")
    p.add_argument("--render", action="store_true", help="write the review pictures to scratchpad/")
    p.add_argument("--states", action="store_true", help="the per-state table (reads the committed layer)")
    args = p.parse_args(argv)
    t0 = time.time()

    if args.states:
        if not (OUT_PNG.is_file() and OUT_INDEX.is_file()):
            raise SystemExit("--states needs the committed layer: run generate_climate_zones.py first")
        layer, _ = raster.read_indexed_png(OUT_PNG)
        index = json.loads(OUT_INDEX.read_text(encoding="utf-8"))
        table = state_table(layer, index)
        text = json.dumps(table, indent=2) + "\n"
        if args.check:
            if not OUT_STATES.is_file():
                log(f"--check: {OUT_STATES} is not committed yet -- nothing to diff against.", t0)
                return 0
            if OUT_STATES.read_text(encoding="utf-8") == text:
                log("--check: the per-state table matches the committed one.", t0)
                return 0
            log("--check: MISMATCH -- the per-state table is stale; re-run with --states.", t0)
            return 1
        log(f"{len(table['states'])} drawn states", t0)
        if not args.dry_run:
            OUT_STATES.write_text(text, encoding="utf-8", newline="\n")
            log(f"wrote {OUT_STATES}", t0)
        return 0

    before = raster.read_indexed_png(OUT_PNG)[0] if OUT_PNG.is_file() else None
    _grid, layer, index, ctx = compute(t0)
    for c in index["classes"]:
        log(f"  {c['code']:4s} {c['name']:20s} {100 * c['land_share']:5.1f}%")
    log("  source kinds: " + ", ".join(f"{k} {100 * v:.1f}%" for k, v in index["kinds"].items()))
    log(f"  {len(index['uncovered_drawn_regions'])} drawn region(s) with land no row wins; "
        f"{len(index['fallback_regions'])} region(s) with physics cells")
    if args.render:
        render(layer, index, ctx, before, SCRATCH_DIR)
    if args.check:
        if before is None or not OUT_INDEX.is_file():
            log("--check: the layer is not committed yet -- nothing to diff against.", t0)
            return 0
        same_px = np.array_equal(before, layer)
        same_idx = json.loads(OUT_INDEX.read_text(encoding="utf-8")) == index
        if same_px and same_idx:
            log("--check: regenerated layer and index match the committed ones.", t0)
            return 0
        log(f"--check: STALE -- layer pixels {'match' if same_px else 'DIFFER'}, index "
            f"{'matches' if same_idx else 'DIFFERS'}. Re-run, render and have Chris accept the picture.", t0)
        return 1
    if not args.dry_run:
        write_outputs(layer, index, OUT_PNG, OUT_INDEX)
        log(f"wrote {OUT_PNG} and {OUT_INDEX}", t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
