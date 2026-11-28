"""The climate layer from lore first: the pure core of the assignment table (board #11869).

Chris's evidence order (2026-11-22): canon text > real-world parallel > the Total War climate map >
the physical model. ``generate_climate_zones.py`` reads the inputs and calls this module, which turns
them into the canvas layer:

* :func:`rasterize` paints the rows of ``mapgen/config/climate_assignment.json``
  (``schema.load_climate_assignment``) on the land cells they select: a ``states`` row selects the land
  regions its anchors lie in, a ``polygon`` row the land inside its canvas polygon, an ``ulthuan`` row one
  of ``worldgen.ulthuan_climate``'s masks. **Precedence**: a row's rank is its best tag (canon over
  parallel); canon beats parallel on every cell both claim; inside a rank the later row in the file
  wins. Nothing else decides, and an overlap is not an error. Errors (a ``ValueError`` naming the row):
  an anchor off land, one region listed by two ``states`` rows of the same rank, a row that selects no
  land.
* :func:`tww3_zones` maps the Total War ground class of each working cell to a zone through the
  table's latitude bands.
* :func:`compose`: the row's zone, else the class's zone, else the physical model's.
* :func:`kind_raster` / :func:`kind_shares`: which tier gave each land cell its zone.

Arrays in, arrays out: no file reads, no clock, no randomness. Hard edges, no feather (#11869 design:
every reader smooths for itself, and a feather would leave assigned cells that are not the row's zone).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

NONE = 255          # zone raster: no row / no class
NO_ROW = -1         # row-id raster: no row

#: Source kinds of a land cell, in the order of the index and the source-kind render.
KINDS = ("canon", "canon+parallel", "parallel", "tww3_placed", "tww3_frame", "physics")


@dataclass
class RowStats:
    name: str
    rank: int
    selector: str
    zone: str
    selected_px: int
    won_px: int
    lost_to: str | None


def _row_kind(row) -> int:
    tags = row.tags
    if tags == frozenset({"canon"}):
        return 0
    if "canon" in tags:
        return 1
    return 2


def _polygon_mask(polygon, shape) -> tuple[slice, slice, np.ndarray]:
    """The polygon's canvas cells inside its bounding box (PIL fills the pixel centres it covers)."""
    h, w = shape
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    x0, x1 = max(0, min(xs)), min(w, max(xs) + 1)
    y0, y1 = max(0, min(ys)), min(h, max(ys) + 1)
    img = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(img).polygon([(x - x0, y - y0) for x, y in polygon], fill=1, outline=1)
    return slice(y0, y1), slice(x0, x1), np.asarray(img, bool)


class _Selector:
    """Per-row land selections as (row slice, column slice, bool mask) boxes of the canvas."""

    def __init__(self, region: np.ndarray, land: np.ndarray, ulthuan: dict):
        self.region, self.land, self.ulthuan = region, land, ulthuan
        n = int(region.max()) + 1 if region.size else 1
        self.boxes = ndi.find_objects(np.where(land, region, 0), max_label=n - 1) if n > 1 else []

    def region_at(self, x: int, y: int) -> int:
        h, w = self.region.shape
        if not (0 <= x < w and 0 <= y < h) or not self.land[y, x] or self.region[y, x] <= 0:
            return 0
        return int(self.region[y, x])

    def boxes_of(self, row, regions: list[int]):
        if row.selector == "states":
            for r in regions:
                b = self.boxes[r - 1] if r - 1 < len(self.boxes) else None
                if b is None:
                    continue
                yield b[0], b[1], (self.region[b] == r) & self.land[b]
        elif row.selector == "polygon":
            sy, sx, m = _polygon_mask(row.polygon, self.region.shape)
            yield sy, sx, m & self.land[sy, sx]
        else:
            m = self.ulthuan[row.ulthuan] & self.land
            ys, xs = np.nonzero(m)
            if ys.size:
                sy, sx = slice(int(ys.min()), int(ys.max()) + 1), slice(int(xs.min()), int(xs.max()) + 1)
                yield sy, sx, m[sy, sx]


def rasterize(rows, region: np.ndarray, land: np.ndarray, ulthuan: dict, zone_ids: dict,
              rule_zone: str) -> tuple[np.ndarray, np.ndarray, list[RowStats]]:
    """``(zone uint8, row_id int16, stats)`` on the canvas for the table's ``rows``.

    ``region`` is the int32 land-region label per pixel (0 = none), ``land`` the canvas land mask,
    ``ulthuan`` maps ``"rule"`` / ``"nagarythe"`` / ``"mountains"`` to canvas bool masks, ``zone_ids``
    maps a zone code to its class id and ``rule_zone`` is the zone of the ``ulthuan: "rule"`` row."""
    sel = _Selector(region, land, ulthuan)
    regions_of: list[list[int]] = []
    claimed: dict[tuple[int, int], str] = {}
    for row in rows:
        regs: list[int] = []
        for ref in row.states:
            r = sel.region_at(*ref.anchor)
            if r <= 0:
                raise ValueError(f"climate row {row.name!r}: {ref.state} anchor {list(ref.anchor)} is not on a land region")
            prev = claimed.get((row.rank, r))
            if prev is not None and prev != row.name:
                raise ValueError(f"climate rows {prev!r} and {row.name!r} (same rank) both list the region at "
                                 f"{ref.state} {list(ref.anchor)}")
            claimed[(row.rank, r)] = row.name
            if r not in regs:
                regs.append(r)
        regions_of.append(regs)
    zone = np.full(region.shape, NONE, np.uint8)
    row_id = np.full(region.shape, NO_ROW, np.int16)
    order = sorted(range(len(rows)), key=lambda i: (rows[i].rank, i))
    selected = [0] * len(rows)
    for i in order:
        row = rows[i]
        zid = zone_ids[rule_zone if row.zone is None else row.zone]
        n = 0
        for sy, sx, m in sel.boxes_of(row, regions_of[i]):
            zone[sy, sx][m] = zid
            row_id[sy, sx][m] = i
            n += int(m.sum())
        if n == 0:
            raise ValueError(f"climate row {row.name!r} selects no land")
        selected[i] = n
    won = np.bincount(row_id[row_id >= 0].astype(np.int64), minlength=len(rows))
    stats = []
    for i, row in enumerate(rows):
        lost_to = None
        if won[i] < selected[i]:
            hit = np.zeros(len(rows), np.int64)
            for sy, sx, m in sel.boxes_of(row, regions_of[i]):
                ids = row_id[sy, sx][m]
                ids = ids[(ids >= 0) & (ids != i)]
                hit += np.bincount(ids.astype(np.int64), minlength=len(rows))
            lost_to = rows[int(np.argmax(hit))].name if hit.any() else None
        stats.append(RowStats(row.name, row.rank, row.selector, rule_zone if row.zone is None else row.zone,
                              selected[i], int(won[i]), lost_to))
    return zone, row_id, stats


def polygon_over_states(rows, row_id: np.ndarray, region: np.ndarray, land: np.ndarray, ulthuan: dict) -> dict:
    """Land px each ``polygon`` row won inside a region some ``states`` row selects (a polygon taking
    a drawn state's cells, which is allowed and reported)."""
    sel = _Selector(region, land, ulthuan)
    state_regions = set()
    for row in rows:
        for ref in row.states:
            r = sel.region_at(*ref.anchor)
            if r > 0:
                state_regions.add(r)
    out = {}
    if not state_regions:
        return out
    lut = np.zeros(int(region.max()) + 1, bool)
    lut[sorted(state_regions)] = True
    for i, row in enumerate(rows):
        if row.selector != "polygon":
            continue
        sy, sx, m = _polygon_mask(row.polygon, region.shape)
        won = m & (row_id[sy, sx] == i)
        n = int((won & lut[np.maximum(region[sy, sx], 0)]).sum())
        if n:
            out[row.name] = n
    return out


def band_zone(abs_lat: np.ndarray, bands, zone_ids: dict) -> np.ndarray:
    """The zone id of each latitude under one class's bands (first band with ``abs_lat < max``)."""
    out = np.full(abs_lat.shape, zone_ids[bands[-1].zone], np.uint8)
    done = np.zeros(abs_lat.shape, bool)
    for b in bands[:-1]:
        hit = ~done & (abs_lat < b.max_abs_lat)
        out[hit] = zone_ids[b.zone]
        done |= hit
    return out


def tww3_zones(class_grid: np.ndarray, abs_lat: np.ndarray, classes: dict, class_names: list[str],
               zone_ids: dict) -> np.ndarray:
    """Zone id per working cell of the Total War class grid (``class_names[i]`` names id ``i``; id 0 is
    ``unknown`` and maps to :data:`NONE`), the class's latitude bands tested on ``abs_lat``."""
    out = np.full(class_grid.shape, NONE, np.uint8)
    for cid, name in enumerate(class_names):
        if cid == 0:
            continue
        m = class_grid == cid
        if m.any():
            out[m] = band_zone(abs_lat[m], classes[name], zone_ids)
    return out


def compose(assigned: np.ndarray, tww3: np.ndarray, physics: np.ndarray, land: np.ndarray,
            sea: int = 255) -> np.ndarray:
    """Row, else class, else physics on land; ``sea`` elsewhere."""
    out = np.where(assigned != NONE, assigned, np.where(tww3 != NONE, tww3, physics))
    return np.where(land, out, sea).astype(np.uint8)


def kind_raster(rows, row_id: np.ndarray, tww3: np.ndarray, placed: np.ndarray, land: np.ndarray) -> np.ndarray:
    """Index into :data:`KINDS` per land cell (255 off land). ``placed`` is the canvas mask of cells
    whose Total War class came through a pair-based placement (else the coarse frame registration)."""
    lut = np.array([_row_kind(r) for r in rows] + [255], np.uint8)   # index -1 -> 255
    out = np.where(row_id >= 0, lut[row_id.astype(np.int64)], 255).astype(np.uint8)
    rest = (row_id < 0) & land
    out[rest & (tww3 != NONE) & placed] = 3
    out[rest & (tww3 != NONE) & ~placed] = 4
    out[rest & (tww3 == NONE)] = 5
    out[~land] = 255
    return out


def kind_shares(kinds: np.ndarray, land: np.ndarray) -> dict:
    """Land share of each kind (rounded to 5 places; the unrounded shares sum to 1)."""
    n = int(land.sum())
    cnt = np.bincount(kinds[land].astype(np.int64), minlength=256)
    return {k: (round(int(cnt[i]) / n, 5) if n else 0.0) for i, k in enumerate(KINDS)}
