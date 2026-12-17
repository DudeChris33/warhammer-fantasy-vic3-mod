#!/usr/bin/env python3
"""Emit the land engine files from the committed land-region grouping.

Board #2930/#2931 (bootable-map milestone #2700). The land mirror of
``generate_sea_regions.py``: reads ``mapgen/derived/land_regions_index.json``
(board #2928 — 369 regions: 267 drawn + 102 out-of-scope placeholders) plus the
colour authority ``mapgen/derived/provinces_index.json`` and the sea canon
``mapgen/derived/sea_zones_index.json``, and writes:

* ``map_data/state_regions/NN_<stem>.txt`` — one ``STATE_LAND_NNN`` block per
  region, routed into whichever of the 20 existing stub files its assigned
  realm's ``file_stem`` names (``worldgen.land_naming``, board #2931 — real
  per-realm split superseding #2930's single-``00_norsca.txt`` placeholder).
  Realm assignment is a per-region pixel-plurality vote against
  the ``strategic_regions`` layer of ``full.ora`` (``source_layers.json``), classified
  by exact RGB via ``mapgen/config/strategic_region_colors.json``; a region with
  zero votes (outside the painting's coverage) is an out-of-scope placeholder,
  filed under its nearest continent in ``mapgen/config/out_of_scope_continents.json``
  (the state file only; it keeps its numeric ``STATE_LAND_NNN`` name).
  ``NNN`` is **not** the raw ``land_regions_index.json`` region label (flood-fill
  discovery order, geographically scattered) — see
  ``worldgen.land_state_numbering.assign_state_numbers`` (board #4188), which
  keys each region's identity on its stable province-id set and matches it
  against the committed ``mapgen/derived/land_state_ids.json`` so an unchanged
  region keeps its number across regens (falling back to a fresh Hilbert-order
  numbering, Chris 2026-09-05, only for a genuinely new region or the very
  first generation). ``render_land_regions_preview.py`` imports the same
  function fed identical raw centroids, so its on-image numbers and CSV ids
  always match what actually ships here.
* ``common/strategic_regions/<continent>_strategic_regions.txt`` — one
  ``region_<realm>`` block per in-scope realm, grouped by continent (mirroring
  vanilla's own ``europe_strategic_regions.txt``-style split; user decision
  2026-09-05) — currently ``old_world_strategic_regions.txt`` and
  ``southlands_strategic_regions.txt``. Every out-of-scope placeholder state
  lands in one catch-all ``region_out_of_scope_placeholders`` block in
  ``out_of_scope_strategic_regions.txt`` (states-only, no capital/map_color —
  the minimal shape vanilla's own water regions already prove loads fine).
* ``localization/replace/english/map/states_l_english.yml`` — the canon name
  from ``mapgen/config/land_regions_worksheet.csv`` per state; ``AUTOGEN_MARKER``
  survives for a state with none, which is every out-of-scope placeholder
  (Chris, 2026-10-29: they keep ``Land NNN``) and any drawn state with a real
  content gap to fix in the worksheet, not to invent here. Live keys only (#12156): the
  real name of a state the cut no longer emits moves to the unshipped, generated
  ``mapgen/derived/retired_state_names.json`` (``Land NNN`` placeholders are dropped, a
  key emitted again leaves it). Deliberately in ``localization/replace/`` and named after
  vanilla's own file (not ``wh_land_states_l_english.yml`` under
  ``localization/english/``) — an Old-World name can coincide with a
  real-world vanilla state name (found via ``STATE_AQUITAINE``), and the
  mod's own name should override vanilla's outright rather than dodge the
  collision with a numeric fallback key (user decision 2026-09-06).
* ``localization/replace/english/map/wh_hub_names_l_english.yml`` — one
  ``HUB_NAME_<state key>_<slot>`` per emitted hub slot of every land state
  (#9823): the ``hub_worksheet.json`` name for a listed hub, else the provisional
  ``"<state name> (<slot>)"`` marked ``AUTOGEN_MARKER``, so no raw key renders.

Hubs: a slot a ``hub_worksheet.json`` row names takes that row's seeded province
(``hub_anchors_index.json``, #3665); every other slot is auto-picked by
``worldgen.statefile.pick_hubs`` (or ``stack_hubs`` for a state with too few
passable provinces). An auto-picked city prefers a province holding one of
Chris's canon city dots (``mapgen/derived/canon_city_provinces_index.json``,
written by ``generate_provinces.py``; #10764): it moves onto the best dot
province that no worksheet slot holds and that is not the port, and an
auto-picked farm/mine/wood that held it takes the old city province. Ports and
worksheet slots never move. The index is optional (absent: logged, no
preference); a dot naming a colour that is not a land province is a hard error
(stale index). The run logs the moved, swapped and port-held counts per file.

Every land state's ``subsistence_building`` / ``arable_land`` / ``arable_resources`` default comes
from the hybrid climate model (board #3677, ``worldgen.climate_economics``): the committed terrain
biome grid (``mapgen/derived/biome_grid.png``, written by ``generate_terrain_masks.py
--biome-grid``) decides the class of each pixel and the wind layer (``climate_zones.png``)
refines it inside temperate land; vanilla's world arable total is apportioned over all land
states, placeholders included. A drawn state's row in
``mapgen/config/land_economics_worksheet.csv`` (hand-authored; keyed on the canon state key with
a verified naming anchor) then acts on its own state only: ``arable_class`` replaces the mix,
``arable_factor`` multiplies, and a ``subsistence_building`` / ``arable_resources`` /
``arable_land`` cell overrides that column (rules in ``land_economics.check_economics``, errors
collected and reported once, board #3678). No state is emitted below
``climate_economics.ARABLE_FLOOR``. Capped resources and resource blocks come from the
real-world stand-ins (``worldgen.real_world_economics``) unless the state's row sets its
``capped_resources`` / ``resources`` cells (#3696); the run logs a budget line for those rows
(their totals against the stand-ins they replaced). The run writes
``mapgen/derived/land_economics_stamp.json`` (what the farmland was computed from), which
``validate_map.py`` re-checks. ``--rekey-economics`` repairs stale key cells and re-anchors a row
whose old anchor still lies inside its state. A worksheet edit, a new biome grid or a new wind
layer forces this script and then ``generate_building_history.py`` (it reads the emitted fields).
A drawn state listed in the hand-authored ``mapgen/config/state_traits.json`` (key plus naming
anchor, ids defined in ``common/state_traits/``; ``worldgen.state_traits``, #10270) gets a
``traits = { ... }`` line after ``provinces`` / ``impassable``; every other state emits none.

Run ``mapgen/render_land_regions_preview.py`` afterwards for the numbered
review render + CSV worksheet — the persisted naming input this script reads
(``mapgen/config/land_regions_worksheet.csv``, hand-edited like
``mapgen/config/inland_lakes.json``, never re-derived from scratch). It drapes
the real TWW3 parchment art under the numbered regions (reusing
``project_regions_unified.py``'s triangle-warp registration) rather than guessing a name
algorithmically: an earlier cut of this pipeline guessed the nearest
real-world vanilla Vic3 state by longitude/latitude (rejected — coincidental
Earth-geography proximity means nothing on a fictional world), and OCR of the
parchment itself was tried and failed in practice (Tesseract garbled almost
everything on this stylised, curved-baseline font). The user chose to drop
automated guessing and read real names off the render instead (2026-09-05).

Deterministic: a pure function of the committed indices +
``map_data/provinces.png`` + the two board-#2931 inputs above +
``map_config.SEED`` (only used for each strategic region's cosmetic
``map_color``). Regenerate through this script after an intentional upstream
change; never hand-edit its outputs.

Usage::

    python mapgen/generate_land_regions.py
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import canvas_frame, map_config  # noqa: E402
from worldgen import (climate_economics, land_economics, land_naming, land_state_numbering,  # noqa: E402
                      raster, real_world_economics, schema, scope_additions, sources, state_traits)
from worldgen.statefile import (  # noqa: E402
    ProvinceInfo,
    pick_hubs,
    render_land_state,
    render_state_file,
    stack_hubs,
)

TOOLS_DIR = Path(__file__).resolve().parent
MOD_ROOT = TOOLS_DIR.parent
DERIVED_DIR = TOOLS_DIR / "derived"

LAND_REGIONS_INDEX_PATH = DERIVED_DIR / "land_regions_index.json"
PROVINCES_INDEX_PATH = DERIVED_DIR / "provinces_index.json"
SEA_ZONES_INDEX_PATH = DERIVED_DIR / "sea_zones_index.json"
#: Optional — the anchor -> seeded-province index written by generate_provinces.py
#: (#3665). Present only when a hub worksheet exists; read here to pick each listed
#: settlement's province as its state's hub and emit the HUB_NAME loc.
HUB_ANCHORS_INDEX_PATH = DERIVED_DIR / "hub_anchors_index.json"
#: Hand-authored floating hub names (#9823): name-only labels for auto-picked slots,
#: keyed by a pixel inside the state (``schema.load_hub_names``). Optional.
HUB_NAMES_PATH = TOOLS_DIR / "config" / "hub_names.json"
#: Optional — Chris's canon city dots resolved to provinces, written by
#: generate_provinces.py. An auto-picked city prefers a dot province (#10764).
CANON_CITY_PROVINCES_INDEX_PATH = DERIVED_DIR / "canon_city_provinces_index.json"
#: Committed STATE-number identity authority (board #4188, mirrors #3705's
#: provinces_index.json): state_number -> stable province-id set + a monotonic
#: state_number_high_water. Written here, read read-only by
#: render_land_regions_preview.py. Absent on the very first generation —
#: land_state_numbering.assign_state_numbers falls back to a fresh bootstrap.
LAND_STATE_IDS_PATH = DERIVED_DIR / "land_state_ids.json"
PROVINCES_PNG_PATH = MOD_ROOT / "map_data" / "provinces.png"
SEAS_TXT_PATH = MOD_ROOT / "map_data" / "state_regions" / "99_seas.txt"

WORKSHEET_PATH = TOOLS_DIR / "config" / "land_regions_worksheet.csv"
VANILLA_STATE_LOC_KEYS_PATH = TOOLS_DIR / "config" / "vanilla_state_loc_keys.txt"
STRATEGIC_COLORS_PATH = TOOLS_DIR / "config" / "strategic_region_colors.json"
STRATEGIC_NAMES_PATH = TOOLS_DIR / "config" / "strategic_region_names.json"
STRATEGIC_SOURCE = sources.source_ref("strategic_regions")
OUT_OF_SCOPE_CONTINENTS_PATH = TOOLS_DIR / "config" / "out_of_scope_continents.json"
#: In-scope land outside the painted realms, with the realm each piece takes
#: (worldgen.scope_additions); the same file generate_provinces.py reads.
IN_SCOPE_ADDITIONS_PATH = TOOLS_DIR / "config" / "in_scope_additions.json"

STATE_REGIONS_DIR = MOD_ROOT / "map_data" / "state_regions"
STRATEGIC_REGIONS_DIR = MOD_ROOT / "common" / "strategic_regions"
#: Lives under localization/replace/english/ (not localization/english/) and
#: is named after vanilla's own file, matching that file's filename exactly —
#: user decision 2026-09-06: an Old-World region name can coincide with a
#: real-world vanilla state name (found via STATE_AQUITAINE), and the mod's
#: own name should simply override vanilla's in that case, not dodge it with
#: a numeric fallback. A replace-folder file overrides matching keys and adds
#: new ones without the duplicate-key error two same-named vanilla-namespace
#: files would raise.
LOC_PATH = MOD_ROOT / "localization" / "replace" / "english" / "map" / "states_l_english.yml"
#: Retired real state names (#12156): written here, never shipped (mapgen/ is not deployed).
RETIRED_NAMES_PATH = DERIVED_DIR / "retired_state_names.json"
# replace/ so STATE_AQUITAINE (also a vanilla state) overrides vanilla's HUB_NAME_STATE_AQUITAINE_* instead of erroring as a duplicate key
HUB_LOC_PATH = MOD_ROOT / "localization" / "replace" / "english" / "map" / "wh_hub_names_l_english.yml"
#: Generated display names for the land strategic regions (board #9548); new, not a
#: vanilla override: no vanilla ``region_*`` key collides with a mod region.
STRATEGIC_LOC_PATH = MOD_ROOT / "localization" / "english" / "map" / "wh_land_strategic_regions_l_english.yml"
BUILDINGS_DIR = MOD_ROOT / "common" / "buildings"
BUILDING_GROUPS_DIR = MOD_ROOT / "common" / "building_groups"
#: Hand-authored per-state economics (#3678), keyed on the canon state key + naming anchor;
#: read here, rules in worldgen.land_economics. Empty cell = per-column default.
ECONOMICS_WORKSHEET_PATH = TOOLS_DIR / "config" / "land_economics_worksheet.csv"
#: Real-world-equivalent defaults (Chris, 2026-10-12): per-zone vanilla totals + the canvas zone
#: raster, built offline by ``build_real_world_equivalents.py``; worldgen.real_world_economics.
REAL_WORLD_CONFIG_PATH = TOOLS_DIR / "config" / "real_world_equivalents.json"
REAL_WORLD_ZONES_PATH = TOOLS_DIR / "config" / "real_world_zones.png"
#: The hybrid climate farmland reads (#3677; worldgen.climate_economics): the terrain biome grid
#: and the wind layer, each with its index, and the file naming each raster's writer.
BIOME_GRID_PATH = DERIVED_DIR / "biome_grid.png"
BIOME_GRID_INDEX_PATH = DERIVED_DIR / "biome_grid_index.json"
CLIMATE_LAYER_PATH = DERIVED_DIR / "climate_zones.png"
CLIMATE_INDEX_PATH = DERIVED_DIR / "climate_zones_index.json"
CLIMATE_INPUT_WRITERS = (
    (BIOME_GRID_PATH, "generate_terrain_masks.py --biome-grid"),
    (BIOME_GRID_INDEX_PATH, "generate_terrain_masks.py --biome-grid"),
    (CLIMATE_LAYER_PATH, "generate_climate_zones.py"),
    (CLIMATE_INDEX_PATH, "generate_climate_zones.py"),
)
#: The terrain generator's whole-state biome overrides: their state keys are checked here.
CLIMATE_OVERRIDES_PATH = TOOLS_DIR / "config" / "climate_overrides.json"
#: The climate assignment table (#11869): its `states` rows are resolved upstream by anchor; the keys are
#: checked here, where they are known (:func:`climate_assignment_key_drift`).
CLIMATE_ASSIGNMENT_PATH = TOOLS_DIR / "config" / "climate_assignment.json"
#: What the emitted farmland was computed from (hashes of the worksheet, the two decoded rasters
#: and the model); validate_map fails when any of them moved since (#3677).
ECONOMICS_STAMP_PATH = DERIVED_DIR / "land_economics_stamp.json"
#: Hand-authored per-state traits (#10270; worldgen.state_traits), keyed on the canon state key +
#: naming anchor; optional (absent = no state carries a trait). Ids must be defined in this mod's
#: common/state_traits/ (replace_paths-blanked, so vanilla's do not load).
STATE_TRAITS_PATH = TOOLS_DIR / "config" / "state_traits.json"
STATE_TRAITS_DIR = MOD_ROOT / "common" / "state_traits"

BOM = b"\xef\xbb\xbf"
INDENT = "\t"

CANVAS_W, CANVAS_H = map_config.PROVINCES_SIZE
WRAP_X = map_config.WRAP_X

#: realm's ``file_stem`` (from strategic_region_colors.json) -> the existing
#: NN_<stem>.txt stub file it lands in (board #2931 — the real per-realm split
#: #2930 deferred). Every stub file already exists; this only routes into it.
STATE_FILE_STEMS = {
    "norsca": "00_norsca.txt", "kislev": "01_kislev.txt", "empire": "02_empire.txt",
    "brettonia": "03_brettonia.txt", "karaz_ankor": "04_karaz_ankor.txt",
    "southern_realms": "05_southern_realms.txt", "badlands": "06_badlands.txt",
    "nehekhara": "07_nehekhara.txt", "araby": "08_araby.txt", "southlands": "09_southlands.txt",
    "dark_lands": "10_dark_lands.txt", "ogre_kingdoms": "11_ogre_kingdoms.txt",
    "eastern_steppes": "12_eastern_steppes.txt", "cathay": "13_cathay.txt", "ind": "14_ind.txt",
    "khuresh": "15_khuresh.txt", "nippon": "16_nippon.txt", "ulthuan": "17_ulthuan.txt",
    "naggaroth": "18_naggaroth.txt", "lustria": "19_lustria.txt",
}

#: out-of-scope continent (mapgen/config/out_of_scope_continents.json's own
#: ``name``) -> the ``STATE_FILE_STEMS`` key its placeholder states land in.
#: Bookkeeping only (which already-empty stub file houses the state), not a
#: canon geographic claim — several continents share a file where no distinct
#: stub exists for them yet (this item does not author new stub files).
OUT_OF_SCOPE_FILE_STEM = {
    "naggaroth": "naggaroth", "lustria": "lustria", "ulthuan": "ulthuan",
    "southlands": "southlands", "nippon": "nippon",
    "eastern_lands": "cathay",           # "one placeholder for the whole eastern remainder"
    "western_ocean_mass": "naggaroth",   # nearest known landmass; canon identity TBD (config's own note)
    "far_south_east": "khuresh",         # nearest known landmass; canon identity TBD (config's own note)
}


def log(msg: str, t0: float | None = None) -> None:
    prefix = f"[{time.time() - t0:6.1f}s] " if t0 is not None else ""
    print(prefix + msg, flush=True)


def _write_bytes(path: Path, text: str, bom: bool = False) -> None:
    data = text.encode("utf-8")
    if bom:
        data = BOM + data
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _load_city_dots(path: Path, land_colors: set) -> frozenset | None:
    """The province colours holding a canon city dot (#10764), from
    ``canon_city_provinces_index.json``; ``None`` when the file is absent. Rows
    with no province or on impassable land are skipped; a colour that is not a
    land province means a stale index and is a hard error."""
    if not path.is_file():
        return None
    dots: set = set()
    for c in json.loads(path.read_text(encoding="utf-8"))["cities"]:
        if not c.get("province_hex") or c.get("impassable"):
            continue
        col = raster.hex_to_color(c["province_hex"])
        if col not in land_colors:
            raise SystemExit(
                f"{path.name}: '{c.get('name')}' names {c['province_hex']}, which is not a land "
                f"province - the index is stale; re-run generate_provinces.py")
        dots.add(col)
    return frozenset(dots)


def _pretty_name(key: str) -> str:
    return " ".join(part.capitalize() for part in key[len("STATE_"):].split("_"))


# ---------------------------------------------------------------------------
# Province bitmap -> label array (the colour authority, read once)
# ---------------------------------------------------------------------------

def _build_label_array(rgb: np.ndarray, cells: list[dict]) -> np.ndarray:
    """Reconstruct the per-pixel province-label layer from the bitmap + index,
    exactly as ``validate_map.validate_provinces`` cross-checks it."""
    code = ((rgb[..., 0].astype(np.int64) << 16)
            | (rgb[..., 1].astype(np.int64) << 8) | rgb[..., 2].astype(np.int64))
    color_to_label: dict[int, int] = {}
    for c in cells:
        r, g, b = c["color"]
        k = (int(r) << 16) | (int(g) << 8) | int(b)
        color_to_label[k] = int(c["label"])
    uniq, inv = np.unique(code, return_inverse=True)
    lut = np.array([color_to_label.get(int(k), 0) for k in uniq.tolist()], dtype=np.int64)
    labels = lut[inv].reshape(code.shape)
    if int((labels == 0).sum()):
        raise SystemExit(
            f"{int((labels == 0).sum()):,} pixel(s) in {PROVINCES_PNG_PATH.name} match no "
            f"province colour in the index"
        )
    return labels


# ---------------------------------------------------------------------------
# Wrap-aware circular centroids (province-level and region-level, one pass)
# ---------------------------------------------------------------------------

def _land_pixel_theta(labels: np.ndarray, land_mask: np.ndarray, width: int):
    ys, xs = np.nonzero(land_mask)
    lab = labels[ys, xs]
    theta = (xs.astype(np.float64) + 0.5) * (2.0 * np.pi / width)
    return lab, np.cos(theta), np.sin(theta), ys.astype(np.float64) + 0.5


def _circular_centroids(lab: np.ndarray, cos_t: np.ndarray, sin_t: np.ndarray, y: np.ndarray,
                        group_of: np.ndarray, n_groups: int, width: int):
    """Wrap-aware (circular-mean x, linear-mean y) centroid per group id
    ``1..n_groups`` (mirrors ``measure_vanilla_frame.state_centroids``'
    circular-mean estimator, generalised from province colours to any
    per-pixel group array)."""
    grp = group_of[lab]
    sum_cos = np.bincount(grp, weights=cos_t, minlength=n_groups + 1)
    sum_sin = np.bincount(grp, weights=sin_t, minlength=n_groups + 1)
    sum_y = np.bincount(grp, weights=y, minlength=n_groups + 1)
    counts = np.bincount(grp, minlength=n_groups + 1)
    ang = np.arctan2(sum_sin, sum_cos)
    cx = (ang % (2.0 * np.pi)) * width / (2.0 * np.pi)
    cy = np.zeros_like(sum_y)
    nz = counts > 0
    cy[nz] = sum_y[nz] / counts[nz]
    return cx, cy, counts


# ---------------------------------------------------------------------------
# naval_exit resolution: region <-> bordering sea-state adjacency
# ---------------------------------------------------------------------------

def _sea_state_of_zone(sea_cells: list[dict], n_sea: int) -> np.ndarray:
    """zone label ``1..n_sea`` -> the sea **state** id it will be emitted
    under in ``99_seas.txt`` (cells sharing a ``key`` are one merged state and
    use the group's ``min(id)`` — mirrors ``generate_sea_regions._render_99_seas``)."""
    groups: dict[str, list[dict]] = {}
    for c in sea_cells:
        groups.setdefault(c["key"], []).append(c)
    out = np.zeros(n_sea + 1, dtype=np.int64)
    for members in groups.values():
        min_id = min(int(m["id"]) for m in members)
        for m in members:
            out[int(m["label"])] = min_id
    return out


def _impassable_sea_states(sea_cells: list[dict]) -> set[int]:
    """Sea **state** ids that are impassable: a group (cells sharing a ``key``)
    is impassable if any member is, and is keyed by the group's ``min(id)`` —
    mirrors ``generate_sea_regions._render_99_seas`` (#9784)."""
    groups: dict[str, list[dict]] = {}
    for c in sea_cells:
        groups.setdefault(c["key"], []).append(c)
    return {min(int(m["id"]) for m in members)
            for members in groups.values()
            if any(m.get("impassable", False) for m in members)}


def _neighbour_shifts(arr: np.ndarray) -> list[np.ndarray]:
    """The four 4-neighbour views of ``arr`` (x wraps, y does not — matching
    ``validate_map.ProvinceBitmap.coastal_colors``); 0 where a neighbour is off-canvas."""
    up = np.zeros_like(arr)
    up[:-1, :] = arr[1:, :]
    down = np.zeros_like(arr)
    down[1:, :] = arr[:-1, :]
    return [np.roll(arr, 1, axis=1), np.roll(arr, -1, axis=1), up, down]


def _passable_coastal_labels(labels: np.ndarray, n_land: int, sea_state_of_zone: np.ndarray,
                             impassable: set[int]) -> np.ndarray:
    """bool array over land labels ``0..n_land``: the province has a pixel
    4-adjacent to a sea pixel whose sea state is passable (#9784). A port on a
    province that touches only impassable sea has no lane."""
    n_sea = len(sea_state_of_zone) - 1
    sea_mask = (labels > n_land) & (labels <= n_land + n_sea)
    sea_full = np.zeros(labels.shape, dtype=np.int64)
    sea_full[sea_mask] = sea_state_of_zone[labels[sea_mask] - n_land]
    if impassable:
        sea_full[np.isin(sea_full, list(impassable))] = 0
    land_mask = (labels >= 1) & (labels <= n_land)
    touch = np.zeros(labels.shape, dtype=bool)
    for shifted in _neighbour_shifts(sea_full):
        touch |= shifted > 0
    out = np.zeros(n_land + 1, dtype=bool)
    out[np.unique(labels[land_mask & touch])] = True
    return out


def _naval_exit_choices(labels: np.ndarray, n_land: int, region_of: np.ndarray,
                        sea_state_of_zone: np.ndarray,
                        impassable: set[int] | None = None) -> dict[int, int]:
    """region id -> the **passable** sea-state id bordering the most of its
    coastline (ties -> lowest sea id), by 4-neighbour adjacency between every
    land pixel and every sea pixel (x wraps, y does not — matching
    ``validate_map.ProvinceBitmap.coastal_colors``). Impassable seas are never
    candidates (#9784: the engine draws no lane to one); a region bordering only
    impassable sea gets no entry."""
    land_mask = (labels >= 1) & (labels <= n_land)
    n_sea = len(sea_state_of_zone) - 1  # sea_state_of_zone is sized n_sea + 1 (index 0 unused)
    sea_mask = (labels > n_land) & (labels <= n_land + n_sea)  # excludes lake labels above it

    region_full = np.zeros(labels.shape, dtype=np.int64)
    region_full[land_mask] = region_of[labels[land_mask]]

    sea_full = np.zeros(labels.shape, dtype=np.int64)
    sea_full[sea_mask] = sea_state_of_zone[labels[sea_mask] - n_land]
    if impassable:
        sea_full[np.isin(sea_full, list(impassable))] = 0

    pair_counts: dict[int, int] = {}

    def _accumulate(shifted_sea: np.ndarray) -> None:
        mask = (region_full > 0) & (shifted_sea > 0)
        if not mask.any():
            return
        keys = region_full[mask] * 1_000_000 + shifted_sea[mask]
        uniq, counts = np.unique(keys, return_counts=True)
        for k, c in zip(uniq.tolist(), counts.tolist()):
            pair_counts[k] = pair_counts.get(k, 0) + c

    for shifted in _neighbour_shifts(sea_full):
        _accumulate(shifted)

    best: dict[int, tuple[int, int]] = {}  # region -> (count, sea_id)
    for key, count in pair_counts.items():
        region, sea_id = divmod(key, 1_000_000)
        cur = best.get(region)
        if cur is None or count > cur[0] or (count == cur[0] and sea_id < cur[1]):
            best[region] = (count, sea_id)
    return {region: sea_id for region, (count, sea_id) in best.items()}


# ---------------------------------------------------------------------------
# Strategic region + loc rendering
# ---------------------------------------------------------------------------

def _render_strategic_region_block(name: str, state_keys: list[str],
                                   capital_color: raster.Color | None = None,
                                   map_color: raster.Color | None = None) -> str:
    """One ``region_<name>`` block. ``states``-only when no capital/colour is
    given — vanilla's own ``water_strategic_regions.txt`` blocks are minimal
    like this and load fine (see ``generate_sea_regions._render_water_strategic_regions``),
    so the out-of-scope catch-all region uses that shape too."""
    lines = [f"region_{name} = {{"]
    if capital_color is not None:
        lines.append(f"{INDENT}capital_province = {raster.color_to_hex(capital_color)}")
    if map_color is not None:
        r, g, b = map_color
        lines.append(f"{INDENT}map_color = {{ {r} {g} {b} }}")
    lines.append(f"{INDENT}states = {{ {' '.join(state_keys)} }}")
    lines.append("}")
    return "\n".join(lines)


_LOC_LINE = re.compile(r'^ ([A-Za-z0-9_]+):0 ".*$')
_LOC_NAME = re.compile(r'^ [A-Za-z0-9_]+:0 "((?:[^"\\]|\\.)*)"(.*)$')

#: The archive's header (#12156); the file is generated, unshipped and never hand-edited.
RETIRED_NAMES_COMMENT = (
    "Generated by generate_land_regions.py (#12156): the real names of land states the current "
    "region cut no longer emits, so no name is lost when a state is merged, renamed or redrawn. "
    "Not shipped and not read by the game; Land NNN placeholders are not kept (derivable from the "
    "key). A key emitted again leaves the archive. Never hand-edit; regenerate.")


def _read_existing_loc(path: Path) -> dict[str, str]:
    """``key -> raw line`` for every entry in the shipped loc file. Its only use is
    :func:`retired_state_names`: a name the regen no longer emits moves to the archive."""
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        m = _LOC_LINE.match(line)
        if m:
            out[m.group(1)] = line
    return out


def _render_loc(keys: list[str], canon_names: dict[str, str]) -> str:
    """The shipped state-name loc: one line per emitted (live) state key, nothing else
    (#12156: retired names go to :data:`RETIRED_NAMES_PATH`, not the shipped file)."""
    lines = ["l_english:"]
    for key in keys:
        name = canon_names.get(key)
        if name:
            escaped = name.replace('"', '\\"')
            lines.append(f' {key}:0 "{escaped}"')
        else:
            lines.append(f' {key}:0 "{_pretty_name(key)}" {map_config.AUTOGEN_MARKER}')
    return "\n".join(lines) + "\n"


def retired_state_names(existing_lines: dict[str, str], archive: dict[str, str],
                        emitted: set[str]) -> dict[str, str]:
    """The retired-name archive after this run (#12156): the old ``archive``, plus every key
    the shipped file held (``existing_lines``, from :func:`_read_existing_loc`) that is not
    emitted now and whose line is not ``AUTOGEN_MARKER``, minus every key emitted again. A
    key dropped again takes the shipped file's (newest) name. Values are display names,
    unescaped; the result is sorted by key."""
    out = dict(archive)
    for key, line in existing_lines.items():
        if key in emitted:
            continue
        m = _LOC_NAME.match(line)
        if not m or map_config.AUTOGEN_MARKER in m.group(2):
            continue
        out[key] = m.group(1).replace('\\"', '"')
    return {k: out[k] for k in sorted(out) if k not in emitted}


def _read_retired_names(path: Path) -> dict[str, str]:
    """The archive's ``names`` (absent file: empty)."""
    if not path.is_file():
        return {}
    return dict(json.loads(path.read_text(encoding="utf-8-sig")).get("names", {}))


def _render_retired_names(names: dict[str, str]) -> str:
    return json.dumps({"_comment": RETIRED_NAMES_COMMENT, "names": dict(sorted(names.items()))},
                      indent=1, ensure_ascii=False, sort_keys=True) + "\n"


#: Fixed order the provisional hub names are appended in (#9823).
HUB_SLOT_ORDER = ("city", "port", "farm", "mine", "wood")


def _provisional_hub_entries(key: str, display: str, hubs: dict,
                             listed: set[str],
                             drawn: bool = False) -> list[tuple[str, str, bool]]:
    """One provisional ``(loc key, "<display> (<slot>)", True)`` per emitted hub
    slot with no listed (worksheet) name (#9823), in :data:`HUB_SLOT_ORDER`, so no
    hub slot ever renders its raw ``HUB_NAME_…`` key in game. ``display`` is the
    state's shipped display name, the same text ``_render_loc`` writes. In a
    ``drawn`` (non-placeholder) state the city slot is the bare state name, with no
    "(city)" (Chris, 2026-11-22); the other slots keep their suffix so the five
    hubs of one state stay distinguishable. Placeholder states keep every suffix."""
    return [(f"HUB_NAME_{key}_{slot}",
             display if (drawn and slot == "city") else f"{display} ({slot})", True)
            for slot in HUB_SLOT_ORDER if slot in hubs and slot not in listed]


def resolve_floating_hub_names(rows, labels: np.ndarray, n_land: int,
                               region_of: np.ndarray) -> dict[int, dict[str, "schema.HubName"]]:
    """``region id -> {slot: HubName}`` for the floating hub names (#9823): each
    row's ``locate`` pixel is read through the province raster to the state region
    holding it. A pixel outside every land province, or two rows for one
    (region, slot), is an error (``SystemExit``); whether the state has the slot and
    whether an anchored row already names it is checked where the slots are known."""
    out: dict[int, dict[str, "schema.HubName"]] = {}
    for r in rows:
        x, y = r.locate
        label = int(labels[y, x])
        if not (1 <= label <= n_land):
            raise SystemExit(f"{HUB_NAMES_PATH.name}: '{r.name}' ({r.state}): locate "
                             f"{list(r.locate)} is not on a land province")
        rid = int(region_of[label])
        slot = out.setdefault(rid, {})
        if r.hub in slot:
            raise SystemExit(
                f"{HUB_NAMES_PATH.name}: '{slot[r.hub].name}' and '{r.name}' both name the "
                f"'{r.hub}' slot of the state holding {list(r.locate)} — one row per (state, slot)")
        slot[r.hub] = r
    return out


def _render_hub_loc(entries: list[tuple[str, str, bool]]) -> str:
    """The ``HUB_NAME_<STATE_KEY>_<hub>`` loc file (board #3665), vanilla's shape in
    ``game/localization/english/hub_names_l_english.yml``. Every emitted hub slot
    has a key (#9823): a listed hub carries its worksheet name; an unlisted slot
    carries the provisional ``"<state name> (<slot>)"`` with the ``AUTOGEN_MARKER``
    so ``validate_map`` can count it. ``entries`` are ``(key, name, provisional)``."""
    lines = ["l_english:"]
    for loc_key, name, provisional in entries:
        escaped = name.replace('"', '\\"')
        tail = f" {map_config.AUTOGEN_MARKER}" if provisional else ""
        lines.append(f' {loc_key}:0 "{escaped}"{tail}')
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Hybrid-climate inputs (#3677)
# ---------------------------------------------------------------------------

def _read_climate_inputs():
    """``(biome grid, biome names by id, q, wind layer, wind codes by id, wind sea value)``: the two
    committed rasters farmland reads, decoded, with their indices' vocabularies. A missing file is
    a ``SystemExit`` naming its writer; so is a raster its own index does not describe."""
    for path, writer in CLIMATE_INPUT_WRITERS:
        if not path.is_file():
            raise SystemExit(f"{path} not found - run mapgen/{writer} first")
    grid, _pal = raster.read_indexed_png(BIOME_GRID_PATH)
    grid_index = json.loads(BIOME_GRID_INDEX_PATH.read_text(encoding="utf-8"))
    if grid_index.get("grid_sha256") != climate_economics.array_sha256(grid):
        raise SystemExit(f"{BIOME_GRID_PATH.name} is not the raster {BIOME_GRID_INDEX_PATH.name} describes - "
                         f"run mapgen/generate_terrain_masks.py --biome-grid")
    names = [""] * (max(int(c["id"]) for c in grid_index["classes"]) + 1)
    for c in grid_index["classes"]:
        names[int(c["id"])] = c["name"]
    wind, _pal = raster.read_indexed_png(CLIMATE_LAYER_PATH)
    wind_index = json.loads(CLIMATE_INDEX_PATH.read_text(encoding="utf-8"))
    if wind_index.get("layer_sha256") != climate_economics.array_sha256(wind):
        raise SystemExit(f"{CLIMATE_LAYER_PATH.name} is not the raster {CLIMATE_INDEX_PATH.name} describes "
                         f"(or the index predates layer_sha256) - run mapgen/generate_climate_zones.py")
    codes = {int(c["id"]): c["code"] for c in wind_index["classes"]}
    return grid, names, int(grid_index["q"]), wind, codes, int(wind_index["sea_value"])


def climate_assignment_key_drift(table: dict, state_at) -> list[str]:
    """Every ``states`` entry of the climate assignment table (#11869) whose key is not the key of
    the state its anchor lies in, as ``"<row>: STATE_X anchor [x, y] lies in <key or no land state>"``
    lines (all of them, so one run lists every drift). ``state_at(x, y)`` gives the key at a pixel."""
    out = []
    for row in table.get("rows", []):
        for ref in row.get("states", []):
            ax, ay = (int(v) for v in ref["anchor"])
            here = state_at(ax, ay)
            if here != ref["state"]:
                out.append(f"{row.get('name')}: {ref['state']} anchor [{ax}, {ay}] lies in {here or 'no land state'}")
    return out


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--reassign", action="store_true",
                        help="Ignore the committed land_state_ids.json and renumber every STATE "
                             "fresh in Hilbert order (board #4188's escape hatch — pair with a "
                             "province-bitmap --reassign so every identity resets together).")
    parser.add_argument("--rekey-economics", action="store_true",
                        help="Authoring action (#3678): rewrite the state_key cell of every "
                             "land_economics_worksheet.csv row whose key is stale but whose anchor "
                             "equals exactly one drawn state's naming anchor, print old -> new, and "
                             "exit without emitting. Never touches anchors or any other cell.")
    args = parser.parse_args(argv)
    t0 = time.time()
    # Every mode reads full.ora#strategic_regions: refuse an unconfirmed source
    # before anything else (board #12098).
    sources.verify_or_refuse()

    for path in (LAND_REGIONS_INDEX_PATH, PROVINCES_INDEX_PATH, SEA_ZONES_INDEX_PATH, PROVINCES_PNG_PATH):
        if not path.is_file():
            raise SystemExit(f"{path} not found — run the map generator pipeline first")

    land_regions = json.loads(LAND_REGIONS_INDEX_PATH.read_text(encoding="utf-8"))
    prov_index = json.loads(PROVINCES_INDEX_PATH.read_text(encoding="utf-8"))
    sea_index = json.loads(SEA_ZONES_INDEX_PATH.read_text(encoding="utf-8"))

    n_land = int(prov_index["land_provinces"])
    n_sea = int(prov_index["sea_provinces"])
    n_regions = int(land_regions["regions"])
    if len(land_regions["cells"]) != n_regions:
        raise SystemExit(
            f"{LAND_REGIONS_INDEX_PATH.name}: declares {n_regions} regions but lists "
            f"{len(land_regions['cells'])}"
        )
    log(f"{n_regions} land regions ({land_regions['drawn_regions']} drawn, "
        f"{land_regions['placeholder_regions']} placeholder), {n_land} land provinces, "
        f"{n_sea} sea zones", t0)

    catalog = land_economics.load_building_catalog(BUILDINGS_DIR, BUILDING_GROUPS_DIR)
    default_econ = land_economics.default_economics()
    default_errs, _ = land_economics.check_economics("<defaults>", default_econ, True, catalog)
    if default_errs:
        raise SystemExit("default economics are invalid:\n  " + "\n  ".join(default_errs))
    log(f"verified the default economics' building ids exist under {BUILDINGS_DIR.name}/ "
        f"({len(catalog.groups)} buildings in the catalog)", t0)

    # --- province info + region membership --------------------------------
    province_info: dict[int, dict] = {}
    label_to_stable_id: dict[int, int] = {}
    stable_id_area: dict[int, int] = {}
    for c in prov_index["cells"]:
        if c["kind"] != "land":
            continue
        label = int(c["label"])
        stable_id = int(c["id"])
        area = int(c["area"])
        province_info[label] = {
            "color": tuple(int(v) for v in c["color"]),
            "area": area,
            "coastal": bool(c["coastal"]),
            "impassable": bool(c.get("impassable", False)),  # #3704, never OR'd with placeholder
        }
        label_to_stable_id[label] = stable_id
        stable_id_area[stable_id] = area

    region_of = np.zeros(n_land + 1, dtype=np.int64)
    for cell in land_regions["cells"]:
        for p in cell["provinces"]:
            region_of[p] = int(cell["region"])
    if not (region_of[1:] > 0).all():
        raise SystemExit("land_regions_index.json does not cover every land province")

    # Each region's identity for stable STATE-number matching (board #4188):
    # the set of its provinces' STABLE ids (worldgen.province_ids.assign's
    # `id`), not the transient cut-order `label` — labels are only guaranteed
    # stable within a single run.
    region_province_ids: dict[int, set[int]] = {}
    for cell in land_regions["cells"]:
        region_province_ids[int(cell["region"])] = {
            label_to_stable_id[p] for p in cell["provinces"]
        }

    # --- province bitmap -> label array, then province + region centroids -
    rgb = raster.read_rgb_png(PROVINCES_PNG_PATH)
    if rgb.shape[:2] != (CANVAS_H, CANVAS_W):
        raise SystemExit(f"{PROVINCES_PNG_PATH}: expected {CANVAS_W}x{CANVAS_H}, got "
                         f"{rgb.shape[1]}x{rgb.shape[0]}")
    labels = _build_label_array(rgb, prov_index["cells"])
    land_mask = (labels >= 1) & (labels <= n_land)
    log("province bitmap indexed", t0)

    # --- passable coast (#9784): ports and naval exits consider passable seas only.
    # Overrides province_info["coastal"] here only; provinces_index.json keeps its own flag.
    sea_state_of_zone = _sea_state_of_zone(sea_index["cells"], n_sea)
    impassable_seas = _impassable_sea_states(sea_index["cells"])
    passable_coast = _passable_coastal_labels(labels, n_land, sea_state_of_zone, impassable_seas)
    n_demoted = 0
    for label, info in province_info.items():
        info["any_coast"] = info["coastal"]  # touches any sea, passable or not
        info["coastal"] = bool(passable_coast[label])
        n_demoted += int(info["any_coast"] and not info["coastal"])
    log(f"{len(impassable_seas)} impassable sea state(s); {n_demoted} coastal province(s) touch "
        f"only impassable sea and are no longer port candidates", t0)

    lab, cos_t, sin_t, y = _land_pixel_theta(labels, land_mask, CANVAS_W)
    identity = np.arange(n_land + 1, dtype=np.int64)
    prov_cx, prov_cy, prov_counts = _circular_centroids(lab, cos_t, sin_t, y, identity, n_land, CANVAS_W)
    region_cx, region_cy, region_counts = _circular_centroids(
        lab, cos_t, sin_t, y, region_of, n_regions, CANVAS_W)
    if not (prov_counts[1:] > 0).all():
        raise SystemExit("a land province has no pixels in provinces.png")
    if not (region_counts[1:] > 0).all():
        raise SystemExit("a land region has no pixels in provinces.png")
    log("province + region centroids computed", t0)

    # --- stable STATE numbering across regens (board #4188) ----------------
    # land_regions_index.json's "region" field is flood-fill discovery order,
    # not geographic order, so a raw Hilbert-order-every-run renumbering
    # (Chris, 2026-09-05) made neighbouring regions numerically close — but
    # renumbered EVERY region on EVERY run, rewriting almost every
    # state_regions/*.txt file (and silently reattaching worksheet-carried
    # canon names to the wrong region) even when only one region actually
    # changed. assign_state_numbers keys each region's identity on its stable
    # province-id set and matches it against the committed
    # land_state_ids.json: an unchanged region keeps its number, a genuinely
    # new region gets a fresh one, a removed region's number is retired for
    # good. Shared with render_land_regions_preview.py (fed identical raw,
    # unsnapped centroids) so the two never drift apart.
    committed_state_ids = None
    if LAND_STATE_IDS_PATH.is_file() and not args.reassign:
        committed_state_ids = json.loads(LAND_STATE_IDS_PATH.read_text(encoding="utf-8"))
    state_number, new_state_ids_index = land_state_numbering.assign_state_numbers(
        region_cx, region_cy, n_regions, region_province_ids, stable_id_area,
        committed_state_ids, reassign=args.reassign, log=lambda m: log(f"WARNING: {m}", t0))
    log("region ids stably matched into STATE numbers", t0)

    # --- realm assignment from the strategic-regions painting (board #2931) -
    for path in (WORKSHEET_PATH, STRATEGIC_COLORS_PATH, OUT_OF_SCOPE_CONTINENTS_PATH):
        if not path.is_file():
            raise SystemExit(f"{path} not found")

    legend = land_naming.load_strategic_region_colors(STRATEGIC_COLORS_PATH)
    # an .ora layer: alpha snapped to 0/255, RGB zeroed under alpha 0 (no legend colour is black)
    strategic_rgba = sources.read_source_rgba(STRATEGIC_SOURCE)
    if strategic_rgba is None:
        raise SystemExit(f"{STRATEGIC_SOURCE}: source file not found under sources/")
    strategic_rgb = strategic_rgba[..., :3]
    crop_h, crop_w = strategic_rgb.shape[:2]
    if crop_h > CANVAS_H or crop_w > CANVAS_W:
        raise SystemExit(f"{STRATEGIC_SOURCE}: {crop_w}x{crop_h} does not fit inside the "
                         f"{CANVAS_W}x{CANVAS_H} canvas")
    labels_crop = labels[:crop_h, :crop_w]
    land_crop_mask = (labels_crop >= 1) & (labels_crop <= n_land)
    region_of_pixel_crop = np.zeros((crop_h, crop_w), dtype=np.int64)
    region_of_pixel_crop[land_crop_mask] = region_of[labels_crop[land_crop_mask]]
    assignments = land_naming.assign_realms(region_of_pixel_crop, n_regions, strategic_rgb, legend)
    log(f"realm votes computed for {n_regions} regions against {STRATEGIC_SOURCE}", t0)

    weak_margin = land_naming.weak_confidence_regions(assignments)
    if weak_margin:
        log(f"WARNING: {len(weak_margin)} region(s) have a thin realm-vote margin "
            f"(<{land_naming.CONFIDENCE_MARGIN_FLOOR:.0%}) — flag for loremaster review: "
            f"STATE number(s) {sorted(int(state_number[r]) for r in weak_margin)}", t0)

    # A drawn region with zero votes (e.g. a sliver small enough that its
    # province pixels land entirely on the magenta border ink) falls back to
    # its nearest already-classified drawn neighbour's realm, wrap-aware — the
    # plan's own edge case: "must not raise on this ... falls back to
    # nearest-neighbour among already-classified regions." A drawn region is
    # never left unclassified; only genuinely out-of-scope regions are.
    drawn_region_ids = {int(c["region"]) for c in land_regions["cells"] if c["kind"] == "drawn"}

    # In-scope additions name their realm outright: the painting does not cover
    # them, and where it does (Ulthuan sits inside its crop, unpainted) a stray
    # vote or the nearest-neighbour fallback below would file them under an
    # Old World realm.
    addition_realms: dict[str, scope_additions.Realm] = {}
    if IN_SCOPE_ADDITIONS_PATH.is_file():
        try:
            additions = scope_additions.load(IN_SCOPE_ADDITIONS_PATH, (CANVAS_W, CANVAS_H))
            region_of_pixel = np.zeros(labels.shape, dtype=np.int64)
            land_px = (labels >= 1) & (labels <= n_land)
            region_of_pixel[land_px] = region_of[labels[land_px]]
            added = scope_additions.region_realms(
                region_of_pixel, additions,
                skip={int(c["region"]) for c in land_regions["cells"] if c["kind"] != "drawn"})
        except scope_additions.ScopeAdditionError as e:
            raise SystemExit(f"{IN_SCOPE_ADDITIONS_PATH.name}: {e}")
        # an addition may reuse a painted realm only if it names the same stub and continent
        painted = {f.realm: (f.file_stem, f.continent) for f in legend.fills}
        clash = sorted(r for r, d in additions.realms.items()
                       if r in painted and painted[r] != (d.file_stem, d.continent))
        if clash:
            raise SystemExit(f"{IN_SCOPE_ADDITIONS_PATH.name}: realm(s) {clash} are already painted "
                             f"realms in {STRATEGIC_COLORS_PATH.name}")
        # An addition's region that a state_merges line joined to out-of-scope land is a
        # placeholder by design (Chris, 2026-10-16: the whole merged state goes out of
        # scope), so the merge wins over the addition (Chris, 2026-10-25).
        not_drawn = sorted(r for r in added if r not in drawn_region_ids)
        if not_drawn:
            for r in not_drawn:
                del added[r]
            log(f"in-scope additions: {len(not_drawn)} region(s) stay out of scope because a state "
                f"merge joins them to out-of-scope land: STATE number(s) "
                f"{sorted(int(state_number[r]) for r in not_drawn)}", t0)
        for r, realm_name in added.items():
            realm_def = additions.realms[realm_name]
            if realm_def.file_stem not in STATE_FILE_STEMS:
                raise SystemExit(f"{IN_SCOPE_ADDITIONS_PATH.name}: realm {realm_name!r} names file stem "
                                 f"{realm_def.file_stem!r}, which has no map_data/state_regions file")
            addition_realms[realm_name] = realm_def
            assignments[r] = land_naming.RealmAssignment(
                realm=realm_def.realm, file_stem=realm_def.file_stem, continent=realm_def.continent,
                votes=0, top_fraction=0.0, margin=0.0)
        log(f"in-scope additions: {len(added)} region(s) take a declared realm "
            f"({sorted(addition_realms)})", t0)

    zero_vote_drawn = sorted(r for r in drawn_region_ids if assignments[r].realm is None)
    if zero_vote_drawn:
        classified_drawn = [r for r in drawn_region_ids if assignments[r].realm is not None]
        if not classified_drawn:
            raise SystemExit("every drawn region got zero realm-colour votes — "
                             "the strategic-regions painting covers nothing")
        half = CANVAS_W / 2.0
        for r in zero_vote_drawn:
            cx, cy = float(region_cx[r]), float(region_cy[r])

            def _d2(other: int) -> float:
                dx = abs(cx - float(region_cx[other]))
                if dx > half:
                    dx = CANVAS_W - dx
                dy = cy - float(region_cy[other])
                return dx * dx + dy * dy

            nearest = min(classified_drawn, key=_d2)
            fallback = assignments[nearest]
            assignments[r] = land_naming.RealmAssignment(
                realm=fallback.realm, file_stem=fallback.file_stem, continent=fallback.continent,
                votes=0, top_fraction=0.0, margin=0.0)
        log(f"WARNING: {len(zero_vote_drawn)} drawn region(s) got zero realm-colour votes "
            f"(sliver landed on border ink) — fell back to nearest classified neighbour's realm: "
            f"STATE number(s) {sorted(int(state_number[r]) for r in zero_vote_drawn)}", t0)

    worksheet = land_naming.load_worksheet_names(WORKSHEET_PATH)
    if worksheet.weak:
        log(f"{len(worksheet.weak)} worksheet name(s) flagged (weak) for loremaster review: "
            f"STATE number(s) {sorted(worksheet.weak)}", t0)
    dupe_names = {n for n in worksheet.names.values()
                  if list(worksheet.names.values()).count(n) > 1}
    if dupe_names:
        log(f"WARNING: {len(dupe_names)} worksheet name(s) used more than once: {sorted(dupe_names)}", t0)

    # --- key-collision guard against the sea file ---------------------------
    sea_keys: set[str] = set()
    if SEAS_TXT_PATH.is_file():
        sea_keys = set(re.findall(r"(STATE_\w+)\s*=\s*\{", SEAS_TXT_PATH.read_text(encoding="utf-8-sig")))

    # Named-region STATE keys derive from the worksheet name itself (user
    # decision 2026-09-05), not the numeric STATE_LAND_NNN placeholder — an
    # unnamed region (out-of-scope placeholder, or a real naming gap) keeps
    # the numeric key, since there is no name to derive one from.
    derived_keys = land_naming.derive_state_keys(worksheet)

    # A land name can legitimately coincide with an already-emitted sea zone's
    # name (e.g. a coastal region named after the bay it borders) — the plan's
    # own edge case says to surface this, not silently invent a workaround.
    # Falling back to the numeric key for just the colliding region (rather
    # than hard-erroring the whole build over one shared name) is the
    # least-surprising resolution: the sea side keeps its name, this land
    # region keeps a stable numeric id, and the clash is still logged loudly.
    # (A collision with a *vanilla* state key is NOT handled this way — see
    # below: this mod's loc now lives in localization/replace/english/ and is
    # meant to override vanilla's matching key outright, user decision
    # 2026-09-06, found via STATE_AQUITAINE.)
    colliding = {sn: key for sn, key in derived_keys.items() if key in sea_keys}
    if colliding:
        for sn in colliding:
            del derived_keys[sn]
        log(f"WARNING: {len(colliding)} land name(s) collide with an existing sea-zone key — "
            f"kept numeric STATE_LAND_NNN for these instead: "
            f"{sorted((sn, colliding[sn]) for sn in colliding)}", t0)

    # Informational only: a derived key that happens to match a vanilla state
    # key is a deliberate override now (the loc file lives in
    # localization/replace/english/), not something to dodge — just log which
    # ones so it's visible, never blocking.
    vanilla_keys = {
        line.strip() for line in VANILLA_STATE_LOC_KEYS_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    }
    vanilla_overrides = sorted(key for key in derived_keys.values() if key in vanilla_keys)
    if vanilla_overrides:
        log(f"{len(vanilla_overrides)} land name(s) override a vanilla state loc key by design "
            f"(localization/replace/english/): {vanilla_overrides}", t0)

    continents = schema.load_out_of_scope_continents(OUT_OF_SCOPE_CONTINENTS_PATH,
                                                       canvas=(CANVAS_W, CANVAS_H))
    # Classified by land_regions_index.json's own authoritative `kind`, not by
    # vote count: a huge placeholder can graze the painting's crop rectangle
    # and pick up a few stray in-scope votes without being any less
    # out-of-scope (found 2026-09-05 — STATE_LAND_172, a 1.25M px placeholder,
    # got a nonzero realm vote this way and would otherwise have shipped as a
    # bogus "in-scope realm" region with no name).
    placeholder_region_ids = [int(c["region"]) for c in land_regions["cells"] if c["kind"] == "placeholder"]
    oos_continent_of = land_naming.assign_out_of_scope_continent(
        region_cx, region_cy, placeholder_region_ids, continents, CANVAS_W)
    log(f"{len(placeholder_region_ids)} out-of-scope placeholder region(s) classified to a continent", t0)

    # --- naval_exit: region -> bordering sea-state id ----------------------
    naval_exit_choice = _naval_exit_choices(labels, n_land, region_of, sea_state_of_zone,
                                            impassable_seas)
    log(f"naval_exit adjacency resolved for {len(naval_exit_choice)} coastal region(s)", t0)

    # --- per-state economics worksheet (#3678) -------------------------------
    # Rows are keyed on the canon state key and verified against the state's
    # naming-worksheet anchor (worldgen.land_economics); a drawn state without a
    # row, or with empty cells, takes the default per column; placeholders always do.
    if not ECONOMICS_WORKSHEET_PATH.is_file():
        raise SystemExit(f"{ECONOMICS_WORKSHEET_PATH} not found")
    try:
        econ_sheet = land_economics.load_economics_worksheet(ECONOMICS_WORKSHEET_PATH)
    except schema.SchemaError as exc:
        raise SystemExit(str(exc))
    naming_anchors = land_economics.load_naming_anchors(WORKSHEET_PATH)
    econ_identity: dict[str, land_economics.StateIdentity] = {}
    key_of_region: dict[int, str] = {}
    for cell in land_regions["cells"]:
        rid = int(cell["region"])
        sn = int(state_number[rid])
        key_of_region[rid] = derived_keys.get(sn, f"STATE_LAND_{sn:03d}")
        econ_identity[key_of_region[rid]] = land_economics.StateIdentity(
            anchor=naming_anchors[sn][0] if sn in naming_anchors else None,
            placeholder=rid not in drawn_region_ids)
    sheet_errors, rekeys = land_economics.check_worksheet_identity(
        econ_sheet.rows, econ_identity, sea_keys)

    def state_at(x: int, y: int) -> str | None:
        """The key of the land state at a canvas pixel (``None`` off the canvas or on water)."""
        if not (0 <= x < CANVAS_W and 0 <= y < CANVAS_H):
            return None
        lab_here = int(labels[y, x])
        return key_of_region.get(int(region_of[lab_here])) if 1 <= lab_here <= n_land else None

    if args.rekey_economics:
        # a re-anchor needs the row's key to be current, a rekey its anchor: never both on one row
        reanchors = land_economics.reanchor_candidates(econ_sheet.rows, econ_identity, state_at)
        if rekeys or reanchors:
            text = ECONOMICS_WORKSHEET_PATH.read_bytes().decode("utf-8")
            text = land_economics.reanchor_worksheet_text(text, reanchors)
            ECONOMICS_WORKSHEET_PATH.write_bytes(
                land_economics.rekey_worksheet_text(text, rekeys).encode("utf-8"))
        for row, new_key in rekeys:
            log(f"rekeyed row {row.line}: {row.state_key} -> {new_key}", t0)
        for row, (ax, ay) in reanchors:
            log(f"re-anchored row {row.line} {row.state_key}: ({row.anchor[0]},{row.anchor[1]}) -> ({ax},{ay}) "
                f"(the old anchor still lies inside the state)", t0)
        fixed = ({f"row {r.line} {r.state_key}:" for r, _ in rekeys}
                 | {f"row {r.line} {r.state_key}:" for r, _ in reanchors})
        for e in sheet_errors:
            if not any(e.startswith(f) for f in fixed):
                log(f"NOT auto-fixable, edit by hand: {e}", t0)
        log(f"{len(rekeys)} row(s) rekeyed and {len(reanchors)} re-anchored in "
            f"{ECONOMICS_WORKSHEET_PATH.name}; nothing emitted", t0)
        return 0

    # --- per-state traits (#10270; worldgen.state_traits) ------------------------
    # Same identity as the economics worksheet (after --rekey-economics, which a stale trait row
    # must not block); every error is reported before anything is written.
    trait_rows: dict[str, state_traits.TraitRow] = {}
    if STATE_TRAITS_PATH.is_file():
        try:
            trait_rows = state_traits.load_state_traits(STATE_TRAITS_PATH)
        except schema.SchemaError as exc:
            raise SystemExit(str(exc))
        trait_errors = state_traits.check_state_traits(
            trait_rows, econ_identity, sea_keys, state_traits.load_trait_ids(STATE_TRAITS_DIR))
        if trait_errors:
            raise SystemExit(f"{STATE_TRAITS_PATH.name}: {len(trait_errors)} error(s):\n"
                             + "\n".join(f"  - {e}" for e in trait_errors))
    n_traits_emitted = 0

    rw_model = real_world_economics.load(REAL_WORLD_CONFIG_PATH, REAL_WORLD_ZONES_PATH)
    rw_by_region: dict[int, dict] = {}
    if rw_model is not None:
        rw_by_region, rw_stats = real_world_economics.region_economics(
            rw_model, labels, n_land, region_of, n_regions)
        log(f"real-world equivalents: {rw_stats['regions']} region(s) take their zone's share of capped "
            f"resources and resource blocks; zones with no mod land: {rw_stats['zones_without_land'] or 'none'}", t0)

    # --- farmland from the hybrid climate (#3677; worldgen.climate_economics) ----------
    # The biome grid decides each pixel's class, the wind layer refines it inside temperate
    # land; vanilla's world total is apportioned over every land state; a drawn state's
    # worksheet row then swaps its class and/or scales it, touching that state only.
    biome_grid, biome_names, biome_q, wind_layer, wind_codes, wind_sea = _read_climate_inputs()
    region_px = np.zeros(labels.shape, dtype=np.int32)
    region_px[land_mask] = region_of[labels[land_mask]]
    impassable_label = np.zeros(n_land + 1, dtype=bool)
    for label, info in province_info.items():
        impassable_label[label] = info["impassable"]
    passable_px = land_mask & ~impassable_label[np.where(land_mask, labels, 0)]
    lat_of_row = np.asarray(canvas_frame.canvas_to_lonlat(0.0, np.arange(CANVAS_H) + 0.5)[1], dtype=np.float64)
    if CLIMATE_OVERRIDES_PATH.is_file():
        # generate_terrain_masks.py resolves a whole-state biome override by its anchor's region;
        # that the region still carries the row's state key is checked here, where keys are known
        for orow in json.loads(CLIMATE_OVERRIDES_PATH.read_text(encoding="utf-8")).get("states", []):
            ax, ay = (int(v) for v in orow["anchor"])
            if state_at(ax, ay) != orow["state"]:
                raise SystemExit(
                    f"{CLIMATE_OVERRIDES_PATH.name}: anchor [{ax}, {ay}] of {orow['state']} lies in "
                    f"{state_at(ax, ay) or 'no land state'} - fix the row's state key or anchor, then run "
                    f"generate_terrain_masks.py --biome-grid")
    if CLIMATE_ASSIGNMENT_PATH.is_file():
        # generate_climate_zones.py resolves a `states` row by the region its anchor lies in (#11869);
        # that the region still carries the row's key is checked here, every mismatch listed at once
        drift = climate_assignment_key_drift(
            json.loads(CLIMATE_ASSIGNMENT_PATH.read_text(encoding="utf-8")), state_at)
        if drift:
            raise SystemExit(f"{CLIMATE_ASSIGNMENT_PATH.name}: {len(drift)} state key(s) no longer name the state at "
                             f"their anchor - fix each row's key or anchor, then run generate_climate_zones.py "
                             f"(map-regen: --from climate):\n" + "\n".join(f"  - {d}" for d in drift))
    farm_swap: dict[int, str] = {}
    farm_factor: dict = {}
    for rid in sorted(drawn_region_ids):
        erow = econ_sheet.rows.get(key_of_region[rid])
        if erow is None:
            continue
        if erow.arable_class is not None:
            farm_swap[rid] = erow.arable_class
        if erow.arable_factor is not None:
            farm_factor[rid] = erow.arable_factor
    all_px, pass_px = climate_economics.class_pixels(
        region_px, passable_px, biome_grid, biome_names, wind_layer, wind_codes, lat_of_row,
        n_regions, wind_sea=wind_sea, q=biome_q)
    farm_arable, farm_cls, farm_stats = climate_economics.allocate(
        all_px, pass_px, state_number, farm_swap, farm_factor)
    economics_stamp = {
        "schema": 1,
        "worksheet_sha256": climate_economics.text_sha256(ECONOMICS_WORKSHEET_PATH.read_bytes()),
        "climate_layer_sha256": climate_economics.array_sha256(wind_layer),
        "biome_grid_sha256": climate_economics.array_sha256(biome_grid),
        "model_sha256": climate_economics.model_sha256(),
    }
    del region_px, passable_px, biome_grid, wind_layer
    log(f"farmland: hybrid climate over {int(all_px.sum()):,} land px, {n_regions} states; climate-only total "
        f"{farm_stats['climate_only_total']:,}", t0)
    econ_errors: list[str] = list(sheet_errors)
    econ_warnings: list[str] = []
    n_econ_sheet = n_econ_default = n_econ_placeholder = 0
    subsistence_counts: dict[str, int] = {}
    arable_emitted = 0
    # #3696: rows that set resource cells (emitted vs the stand-in they replace), and stand-in
    # fishing/whaling caps on states with no port (counted, not listed: the stand-ins do it world-wide)
    budget_rows: list[tuple[schema.Economics, schema.Economics]] = []
    n_standin_sea_caps = 0

    # --- per-region emission -------------------------------------------------
    blocks_by_file: dict[str, list[str]] = {stem: [] for stem in STATE_FILE_STEMS}
    keys_by_realm: dict[str, list[str]] = {}
    continent_of_realm: dict[str, str] = {f.realm: f.continent for f in legend.fills}
    continent_of_realm.update({r.realm: r.continent for r in addition_realms.values()})
    oos_keys: list[str] = []
    first_hub_by_realm: dict[str, raster.Color] = {}
    canon_names: dict[str, str] = {}
    loc_keys: list[str] = []
    n_stacked = 0
    sealed_coast_keys: list[str] = []
    n_sealed_coast = 0  # coastal states left port-less because their coast is impassable (#3704)
    n_sealed_stacked = 0  # pick_hubs -> stack_hubs downgrades caused by impassable provinces (#3704)

    # Anchor-driven hubs (#3665): the persisted anchor -> seeded-province index is
    # the single authority — no re-resolving an anchor from the bitmap. Map each
    # state region to {hub: (color, name)}; a duplicate (region, hub) is an error.
    hub_by_region: dict[int, dict[str, tuple[raster.Color, str]]] = {}
    if HUB_ANCHORS_INDEX_PATH.is_file():
        hub_index = json.loads(HUB_ANCHORS_INDEX_PATH.read_text(encoding="utf-8"))
        for h in hub_index["hubs"]:
            rid = int(h["region"])
            slot = hub_by_region.setdefault(rid, {})
            if h["hub"] in slot:
                raise SystemExit(
                    f"{HUB_ANCHORS_INDEX_PATH.name}: region {rid} has two '{h['hub']}' hubs "
                    f"('{slot[h['hub']][1]}' and '{h['name']}') — one worksheet row per (state, hub)")
            slot[h["hub"]] = (tuple(int(v) for v in h["province_color"]), h["name"])
    # Canon city dots (#10764): an auto-picked city prefers a dot province.
    city_dots = _load_city_dots(CANON_CITY_PROVINCES_INDEX_PATH,
                                {info["color"] for info in province_info.values()})
    if city_dots is None:
        log(f"{CANON_CITY_PROVINCES_INDEX_PATH.name} not found: canon city dots not applied to the "
            f"city hubs (#10764)", t0)
    # Per state file: [moved, swapped, port_only] (#10764).
    city_dot_stats: dict[str, list[int]] = {}
    floating_by_region: dict[int, dict[str, "schema.HubName"]] = {}
    if HUB_NAMES_PATH.is_file():
        try:
            floating_rows = schema.load_hub_names(HUB_NAMES_PATH, (CANVAS_W, CANVAS_H))
        except schema.SchemaError as e:
            raise SystemExit(f"{HUB_NAMES_PATH.name}: {e}")
        floating_by_region = resolve_floating_hub_names(floating_rows, labels, n_land, region_of)
    floating_used: set[int] = set()
    hub_loc_entries: list[tuple[str, str, bool]] = []  # (key, name, provisional)
    hub_slots_total = 0
    hub_provisional_by_stem: dict[str, int] = {}  # #9823: unlisted slots per state file
    hub_unnamed_regions: list[str] = []  # listed hubs whose region has no canon name

    for cell in sorted(land_regions["cells"], key=lambda c: int(state_number[int(c["region"])])):
        region_id = int(cell["region"])
        state_num = int(state_number[region_id])
        members = cell["provinces"]
        key = derived_keys.get(state_num, f"STATE_LAND_{state_num:03d}")
        if key in sea_keys:
            raise SystemExit(f"key collision: {key} is also defined in {SEAS_TXT_PATH.name}")
        if not (map_config.LAND_ID_START <= state_num < map_config.SEA_ID_START):
            raise SystemExit(f"{key}: id {state_num} outside land band "
                             f"[{map_config.LAND_ID_START}, {map_config.SEA_ID_START})")

        # `kind` (drawn vs placeholder), not vote count, decides in-scope vs
        # out-of-scope — a placeholder can graze the painting's crop and pick
        # up stray votes without being any less out-of-scope (see the note by
        # `placeholder_region_ids` above).
        is_drawn = region_id in drawn_region_ids
        assignment = assignments[region_id]
        if is_drawn:
            assert assignment.realm is not None, f"{key}: drawn region left unclassified"
            file_stem = assignment.file_stem
            realm = assignment.realm
        else:
            oos_slug = oos_continent_of[region_id]
            file_stem = OUT_OF_SCOPE_FILE_STEM[oos_slug]
            realm = None

        name = worksheet.names.get(state_num)
        if name:
            canon_names[key] = name

        infos = [
            ProvinceInfo(
                color=province_info[p]["color"],
                centroid=(float(prov_cx[p]), float(prov_cy[p])),
                area=province_info[p]["area"],
                coastal=province_info[p]["coastal"],
                impassable=province_info[p]["impassable"],
            )
            for p in members
        ]
        # A port needs a PASSABLE coastal province on a PASSABLE sea ("coastal" is
        # already the passable-sea test, above): a state whose only coast is
        # impassable paint or faces only impassable sea has no usable port, so it
        # is emitted non-coastal (no port / naval_exit) rather than failing the
        # hub pick (#3704, #9784).
        coastal = any(info.coastal and not info.impassable for info in infos)
        if not coastal and any(province_info[p]["any_coast"] for p in members):
            n_sealed_coast += 1
            sealed_coast_keys.append(key)
        needed = 5 if coastal else 4
        passable_infos = [info for info in infos if not info.impassable]
        if infos and not passable_infos:
            raise SystemExit(f"{key}: every province is impassable — a state needs passable land")

        row = econ_sheet.rows.get(key) if is_drawn else None
        # Farmland, subsistence and crops from the climate model (#3677); capped resources and
        # resource blocks from the real-world stand-ins as before (until #3684).
        rw = rw_by_region.get(region_id)
        farm_class = farm_cls[region_id]
        state_default = schema.Economics(
            subsistence_building=climate_economics.subsistence(farm_class, coastal),
            arable_land=farm_arable[region_id],
            arable_resources=list(climate_economics.CLASS_CROPS[farm_class]),
            capped_resources=dict(default_econ.capped_resources if rw is None else rw["capped_resources"]),
            resources=default_econ.resources if rw is None else rw["resources"],
            traits=trait_rows[key].traits if is_drawn and key in trait_rows else ())
        n_traits_emitted += len(state_default.traits)
        econ = land_economics.resolve_economics(row, state_default)
        subsistence_counts[econ.subsistence_building] = subsistence_counts.get(econ.subsistence_building, 0) + 1
        arable_emitted += econ.arable_land
        errs, warns = land_economics.check_economics(key, econ, coastal, catalog)
        econ_errors.extend(errs)
        econ_warnings.extend(warns)
        unusable = land_economics.unusable_sea_caps(econ, coastal)
        if row is not None and row.capped_resources is not None:
            budget_rows.append((econ, state_default))
            if unusable:
                econ_errors.append(f"{key}: worksheet row {row.line} caps {unusable} but the state has no port")
        elif unusable:
            n_standin_sea_caps += 1
        if not is_drawn:
            n_econ_placeholder += 1
        elif row is not None and row.has_values():
            n_econ_sheet += 1
        else:
            n_econ_default += 1

        state = schema.State(
            key=key,
            kind="land",
            macro=file_stem,
            geometry=schema.StateGeometry(kind="seeds", polygon=None, holes=[], seeds=[(0.0, 0.0)]),
            coastal=coastal,
            naval_exit=None,
            economics=econ,
            impassable=None,
        )

        # Listed settlements (#3665) preassign their seeded province to a hub slot;
        # unlisted slots fall through to the geometric auto-pick.
        anchor_hubs = hub_by_region.get(region_id, {})
        preassigned = {hub: col for hub, (col, _nm) in anchor_hubs.items()} or None
        if len(passable_infos) >= needed:
            hubs = pick_hubs(state, infos, CANVAS_W, WRAP_X, preassigned=preassigned,
                             city_dots=city_dots)
        else:
            hubs = stack_hubs(passable_infos, coastal, preassigned=preassigned,
                              city_dots=city_dots, width=CANVAS_W, wrap_x=WRAP_X)
            n_stacked += 1
            if len(infos) >= needed:
                n_sealed_stacked += 1  # impassable paint, not size, forced the stacking
        if city_dots and "city" not in anchor_hubs:
            dots_here = {i.color for i in passable_infos if i.color in city_dots}
            if dots_here:
                if hubs["city"] not in dots_here:
                    # Every dot sits under the port or a worksheet slot: reported, never moved.
                    city_dot_stats.setdefault(file_stem, [0, 0, 0])[2] += 1
                else:
                    stat = city_dot_stats.setdefault(file_stem, [0, 0, 0])
                    baseline = (pick_hubs(state, infos, CANVAS_W, WRAP_X, preassigned=preassigned)
                                if len(passable_infos) >= needed
                                else stack_hubs(passable_infos, coastal, preassigned=preassigned))
                    if baseline["city"] != hubs["city"]:
                        stat[0] += 1
                        stat[1] += any(baseline[s] != hubs[s] for s in ("farm", "mine", "wood"))
        # HUB_NAME loc for every listed hub, keyed on the state's EMITTED key (never
        # a stored key — the emitted key is what actually ships).
        for hub, (_col, hubname) in anchor_hubs.items():
            hub_loc_entries.append((f"HUB_NAME_{key}_{hub}", hubname, False))
        if anchor_hubs and is_drawn and not name:
            hub_unnamed_regions.append(key)  # a churny STATE_LAND_NNN key
        # Floating names (#9823) label auto-picked slots without seeding a province.
        floating = floating_by_region.get(region_id, {})
        if floating:
            floating_used.add(region_id)
            for slot, row in floating.items():
                if slot not in hubs:
                    raise SystemExit(
                        f"{HUB_NAMES_PATH.name}: '{row.name}' ({row.state}) names the '{slot}' "
                        f"slot, which {key} does not have (slots: {sorted(hubs)})")
                if slot in anchor_hubs:
                    raise SystemExit(
                        f"{HUB_NAMES_PATH.name}: '{row.name}' ({row.state}) names {key}'s '{slot}' "
                        f"slot, which hub_worksheet.json already names ('{anchor_hubs[slot][1]}')")
            for slot in HUB_SLOT_ORDER:
                if slot in floating:
                    hub_loc_entries.append((f"HUB_NAME_{key}_{slot}", floating[slot].name, False))
        # Every other emitted slot (auto-picked or stacked; drawn and placeholder
        # states alike) gets a provisional "<state name> (<slot>)" (#9823).
        provisional = _provisional_hub_entries(
            key, canon_names.get(key) or _pretty_name(key), hubs,
            set(anchor_hubs) | set(floating), drawn=is_drawn)
        hub_loc_entries.extend(provisional)
        hub_slots_total += len(hubs)
        if provisional:
            hub_provisional_by_stem[file_stem] = (
                hub_provisional_by_stem.get(file_stem, 0) + len(provisional))

        naval_exit_id = None
        if coastal:
            naval_exit_id = naval_exit_choice.get(region_id)
            if naval_exit_id is None:
                raise SystemExit(
                    f"{key}: coastal region has coastal provinces but no bordering sea "
                    f"state was found by the adjacency pass"
                )

        province_colors = [info.color for info in infos]
        blocks_by_file[file_stem].append(
            render_land_state(state, state_num, province_colors, hubs,
                              [info.color for info in infos if info.impassable], naval_exit_id))
        loc_keys.append(key)

        if realm is not None:
            keys_by_realm.setdefault(realm, []).append(key)
            if realm not in first_hub_by_realm:
                first_hub_by_realm[realm] = hubs["city"]
        else:
            oos_keys.append(key)

    stray = sorted(set(floating_by_region) - floating_used)
    if stray:
        raise SystemExit(f"{HUB_NAMES_PATH.name}: {len(stray)} floating name(s) sit in a region that "
                         f"was not emitted as a land state (region ids {stray[:8]})")
    if floating_used:
        log(f"floating hub names (#9823): {sum(len(floating_by_region[r]) for r in floating_used)} "
            f"slot(s) named in {len(floating_used)} state(s)", t0)
    n_blocks = sum(len(v) for v in blocks_by_file.values())
    log(f"{n_blocks} land states emitted ({n_stacked} hub-stacked placeholder/small regions"
        f"{f', {n_sealed_stacked} of them downgraded by impassable provinces' if n_sealed_stacked else ''})", t0)
    if city_dots is not None:
        tot = [sum(v[i] for v in city_dot_stats.values()) for i in range(3)]
        log(f"city dots (#10764): {tot[0]} city hub(s) moved onto a dot ({tot[1]} swapped with a "
            f"farm/mine/wood), {tot[2]} state(s) keep the city off a dot held by the port or a "
            f"worksheet slot" + "".join(f"; {stem} {m}/{sw}/{po}" for stem, (m, sw, po)
                                       in sorted(city_dot_stats.items()) if m or po)
            + " (per file: moved/swapped/port-held)", t0)
    if n_sealed_coast:
        log(f"{n_sealed_coast} coastal state(s) emitted without a port: every coastal province "
            f"is impassable or borders only impassable sea ({', '.join(sealed_coast_keys)}) - paint a passable coastal "
            f"pocket for a port", t0)

    for w in econ_warnings:
        log(f"WARNING: {w}", t0)
    if budget_rows:
        # #3696: a log line, not a gate. Per building id, the rows' emitted total against the
        # stand-in total they replaced; a move of more than 10 % or 5 levels is flagged.
        after = land_economics.resource_totals([e for e, _ in budget_rows])
        before = land_economics.resource_totals([d for _, d in budget_rows])
        parts, moved = [], []
        for bid in sorted(set(after) | set(before)):
            a, b = after.get(bid, 0), before.get(bid, 0)
            parts.append(f"{bid[len('building_'):]} {a} (stand-in {b})")
            if abs(a - b) > max(5, b // 10):
                moved.append(f"{bid} {a - b:+d}")
        log(f"resource budget (#3696): {len(budget_rows)} row(s) set capped resources; " + ", ".join(parts), t0)
        if moved:
            log(f"WARNING: resource budget moved past 10 % or 5 levels: {', '.join(moved)}", t0)
    if n_standin_sea_caps:
        log(f"{n_standin_sea_caps} state(s) without a port keep stand-in fishing/whaling caps they cannot use "
            f"(real_world_economics; a worksheet row clears them)", t0)
    log(f"farmland (#3677): climate-only world total {farm_stats['climate_only_total']:,}; lore delta "
        f"{farm_stats['lore_delta']:+,} from {farm_stats['swaps']} class row(s) and {farm_stats['factors']} "
        f"factor row(s); the floor of {climate_economics.ARABLE_FLOOR} lifted {farm_stats['floor_lifted_states']} "
        f"state(s) by {farm_stats['floor_added']:+,}; model total {farm_stats['final_total']:,}; emitted "
        f"total {arable_emitted:,} (after any absolute arable_land cell)", t0)
    log(f"economics: {n_econ_sheet} drawn state(s) carry worksheet values, {n_econ_default} drawn state(s) "
        f"and {n_econ_placeholder} placeholder(s) are on the climate model alone; subsistence: "
        + ", ".join(f"{k[len('building_subsistence_'):]} {v}" for k, v in sorted(subsistence_counts.items())), t0)
    log(f"state traits: {len(trait_rows)} row(s), {n_traits_emitted} trait(s) emitted", t0)
    if econ_errors:
        raise SystemExit(f"{len(econ_errors)} land economics error(s) in "
                         f"{ECONOMICS_WORKSHEET_PATH.name}:\n  " + "\n  ".join(econ_errors))

    # --- write the state files (one per existing NN_<stem>.txt stub) --------
    for stem, filename in STATE_FILE_STEMS.items():
        blocks = blocks_by_file[stem]
        if not blocks:
            continue
        path = STATE_REGIONS_DIR / filename
        _write_bytes(path, render_state_file(blocks), bom=True)
        log(f"wrote {path.relative_to(MOD_ROOT)}  ({len(blocks)} states)", t0)

    # --- write the loc -------------------------------------------------------
    # Live keys only (#12156); a real name the cut no longer emits moves to the unshipped archive.
    retired = retired_state_names(_read_existing_loc(LOC_PATH), _read_retired_names(RETIRED_NAMES_PATH),
                                  set(loc_keys))
    _write_bytes(LOC_PATH, _render_loc(loc_keys, canon_names), bom=True)
    log(f"wrote {LOC_PATH.relative_to(MOD_ROOT)}  ({len(loc_keys)} entries)", t0)
    _write_bytes(RETIRED_NAMES_PATH, _render_retired_names(retired))
    log(f"wrote {RETIRED_NAMES_PATH.relative_to(MOD_ROOT)}  ({len(retired)} retired name(s))", t0)

    # --- write the hub-name loc (#3665) -------------------------------------
    if hub_loc_entries:
        _write_bytes(HUB_LOC_PATH, _render_hub_loc(hub_loc_entries), bom=True)
        log(f"wrote {HUB_LOC_PATH.relative_to(MOD_ROOT)}  ({len(hub_loc_entries)} hub name(s))", t0)
        if hub_provisional_by_stem:
            n_prov = sum(hub_provisional_by_stem.values())
            per = ", ".join(f"{s} {n}" for s, n in sorted(hub_provisional_by_stem.items()))
            log(f"  hub names: {n_prov} of {hub_slots_total} slots provisional "
                f"({map_config.AUTOGEN_MARKER}): {per} — name them in hub_worksheet.json or hub_names.json", t0)
        if hub_unnamed_regions:
            log(f"  WARNING: {len(hub_unnamed_regions)} listed hub(s) sit in an unnamed region "
                f"(churny STATE_LAND_NNN loc key): {sorted(set(hub_unnamed_regions))[:8]}", t0)

    # --- write the strategic regions, grouped by continent (board #2931) ----
    color_alloc = raster.ColorAllocator(map_config.SEED)
    continent_blocks: dict[str, list[str]] = {}
    for realm in sorted(keys_by_realm):
        continent = continent_of_realm[realm]
        block = _render_strategic_region_block(
            realm, keys_by_realm[realm],
            capital_color=first_hub_by_realm[realm], map_color=color_alloc.allocate())
        continent_blocks.setdefault(continent, []).append(block)

    for continent, blocks in sorted(continent_blocks.items()):
        path = STRATEGIC_REGIONS_DIR / f"{continent}_strategic_regions.txt"
        _write_bytes(path, "\n\n".join(blocks) + "\n", bom=True)
        log(f"wrote {path.relative_to(MOD_ROOT)}  ({len(blocks)} region(s))", t0)

    if oos_keys:
        oos_block = _render_strategic_region_block("out_of_scope_placeholders", oos_keys)
        path = STRATEGIC_REGIONS_DIR / "out_of_scope_strategic_regions.txt"
        _write_bytes(path, oos_block + "\n", bom=True)
        log(f"wrote {path.relative_to(MOD_ROOT)}  (1 region, {len(oos_keys)} states)", t0)

    region_names = json.loads(STRATEGIC_NAMES_PATH.read_text(encoding="utf-8"))
    loc_regions = sorted(keys_by_realm) + (["out_of_scope_placeholders"] if oos_keys else [])
    nameless = [r for r in loc_regions
                if not (region_names["realms"].get(r) or region_names.get(r))]
    if nameless:
        raise SystemExit(f"{STRATEGIC_NAMES_PATH.name}: no display name for realm(s) {nameless}")
    _write_bytes(STRATEGIC_LOC_PATH, "l_english:\n" + "".join(
        f' region_{r}:0 "{region_names["realms"].get(r) or region_names[r]}"\n'
        for r in loc_regions), bom=True)
    log(f"wrote {STRATEGIC_LOC_PATH.relative_to(MOD_ROOT)}  ({len(loc_regions)} region names)", t0)

    # --- assertions -----------------------------------------------------------
    ids = [int(re.search(r"\bid\s*=\s*(\d+)", b).group(1))
           for blocks in blocks_by_file.values() for b in blocks]
    if len(set(ids)) != len(ids):
        raise SystemExit("invariant: land state ids are not unique")
    keys_emitted = set(loc_keys)
    if len(keys_emitted) != len(loc_keys):
        raise SystemExit("invariant: land state keys are not unique")
    if keys_emitted & sea_keys:
        raise SystemExit(f"invariant: key collision with 99_seas.txt: {keys_emitted & sea_keys}")
    all_region_keys = {k for keys in keys_by_realm.values() for k in keys} | set(oos_keys)
    if all_region_keys != keys_emitted:
        raise SystemExit("invariant: every emitted land state must belong to exactly one strategic region")

    # --- write the STATE-number identity index (board #4188) ---------------
    new_state_ids_index = {"canvas": [CANVAS_W, CANVAS_H], **new_state_ids_index}
    DERIVED_DIR.mkdir(parents=True, exist_ok=True)
    LAND_STATE_IDS_PATH.write_text(json.dumps(new_state_ids_index, indent=1) + "\n", encoding="utf-8")
    log(f"wrote {LAND_STATE_IDS_PATH.relative_to(MOD_ROOT)}  "
        f"(high-water {new_state_ids_index['state_number_high_water']})", t0)

    # --- write the farmland stamp (#3677): what the state files were computed from ---
    ECONOMICS_STAMP_PATH.write_text(json.dumps(economics_stamp, indent=1) + "\n", encoding="utf-8", newline="\n")
    log(f"wrote {ECONOMICS_STAMP_PATH.relative_to(MOD_ROOT)}", t0)

    log(f"done: {n_blocks} land states, {len(naval_exit_choice)} coastal naval exits, "
        f"{len(keys_by_realm)} realm region(s) + out-of-scope catch-all, {len(loc_keys)} loc entries", t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
