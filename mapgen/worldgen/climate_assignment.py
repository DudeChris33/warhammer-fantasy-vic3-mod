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


@dataclass(frozen=True)
class Soften:
    """The polygon-edge softening (:func:`_soften`): ``amplitude_px`` is the standard deviation of the seeded
    displacement (0 = off), ``sigma_px`` the Gaussian smoothness of the displacement field, ``min_fragment_px``
    the smallest piece of one assignment the warp may leave inside another; ``seed`` seeds the two fields
    (``numpy.random.default_rng([seed, 11869, 1 | 2])``: deterministic, no clock or OS state)."""
    amplitude_px: float
    sigma_px: float
    min_fragment_px: int
    seed: int
    close_gaps_px: float = 0.0     # unclaimed gaps between polygons narrower than this are closed (0 = off)


#: The displacement field is built on a grid this many canvas px per cell and sampled bilinearly.
FIELD_STEP = 8


def displacement(shape: tuple[int, int], soften: Soften) -> tuple[np.ndarray, np.ndarray]:
    """``(dy, dx)`` on the coarse grid (canvas / :data:`FIELD_STEP`), each a seeded Gaussian-smoothed normal
    field rescaled to standard deviation ``amplitude_px`` (canvas px)."""
    h, w = shape
    gh, gw = h // FIELD_STEP + 2, w // FIELD_STEP + 2
    out = []
    for k in (1, 2):
        rng = np.random.default_rng([int(soften.seed), 11869, k])
        f = ndi.gaussian_filter(rng.standard_normal((gh, gw)), soften.sigma_px / FIELD_STEP, mode="nearest")
        out.append(f / f.std() * soften.amplitude_px)
    return out[0], out[1]


def _soften(rows, sel: "_Selector", regions_of, zone, row_id, land, zone_ids, rule_zone, soften: Soften) -> None:
    """Domain-warp the polygon rows' edges in place (#11869, Chris 2026-11-28: soften the hand-placed edges).

    Only **free** land moves: land no ``states`` or ``ulthuan`` row selects. Every cell such a row selects keeps
    its unwarped result, so drawn-state borders stay exactly on the borders and no ``states`` / ``ulthuan`` row
    gains or loses a pixel. On free land the polygon rows (painted in precedence order, over sea too, so a warp
    never samples a hole at a coast) are looked up at ``(y + dy, x + dx)``; a cell whose warped lookup hits no
    polygon falls to the Total War tier or physics, as unwarped. Then every connected piece (4-connected) of one
    assignment on free land smaller than ``min_fragment_px`` that touches free land of another assignment is
    given to the assignment it borders most, so the warp leaves no speckle; a small island wholly of one
    assignment is left alone."""
    h, w = land.shape
    frozen = np.zeros((h, w), bool)
    for i, row in enumerate(rows):
        if row.selector != "polygon":
            for sy, sx, m in sel.boxes_of(row, regions_of[i]):
                frozen[sy, sx] |= m
    poly_idx = [i for i in sorted(range(len(rows)), key=lambda i: (rows[i].rank, i)) if rows[i].selector == "polygon"]
    full = np.full((h, w), NO_ROW, np.int16)
    x0, y0, x1, y1 = w, h, 0, 0
    for i in poly_idx:
        sy, sx, m = _polygon_mask(rows[i].polygon, (h, w))
        full[sy, sx][m] = i
        y0, y1, x0, x1 = min(y0, sy.start), max(y1, sy.stop), min(x0, sx.start), max(x1, sx.stop)
    pad = int(np.ceil(4 * soften.amplitude_px)) + 2
    y0, y1, x0, x1 = max(0, y0 - pad), min(h, y1 + pad), max(0, x0 - pad), min(w, x1 + pad)
    box = (slice(y0, y1), slice(x0, x1))
    if soften.close_gaps_px > 0:
        _close_gaps(full[box], soften.close_gaps_px / 2.0)
    free = land[box] & ~frozen[box]
    ys, xs = np.nonzero(free)
    if not ys.size:
        return
    fdy, fdx = displacement((h, w), soften)
    coords = [(ys + y0) / FIELD_STEP, (xs + x0) / FIELD_STEP]
    sy_ = np.clip(np.rint(ys + y0 + ndi.map_coordinates(fdy, coords, order=1, mode="nearest")), 0, h - 1).astype(np.intp)
    sx_ = np.clip(np.rint(xs + x0 + ndi.map_coordinates(fdx, coords, order=1, mode="nearest")), 0, w - 1).astype(np.intp)
    lab = np.full(free.shape, -2, np.int32)              # -2 = not free (frozen, sea, outside)
    lab[ys, xs] = full[sy_, sx_]
    _merge_fragments(lab, int(soften.min_fragment_px))
    zl = np.full(len(rows) + 1, NONE, np.uint8)            # index -1 (no polygon) -> NONE
    for i, row in enumerate(rows):
        zl[i] = zone_ids[rule_zone if row.zone is None else row.zone]
    rid = row_id[box]
    zn = zone[box]
    rid[free] = lab[free]
    zn[free] = zl[lab[free]]


def _close_gaps(full: np.ndarray, r: float) -> None:
    """In place: unclaimed cells (``NO_ROW``) of the polygon raster that a disc of radius ``r`` cannot fit into
    (the unclaimed area minus its opening, i.e. slivers narrower than ``2 r`` between or inside polygons) take the
    nearest polygon's id, so two hand-placed polygons that nearly meet leave no thin strip of a lower tier."""
    none = full == NO_ROW
    if not none.any() or none.all():
        return
    core = ndi.distance_transform_edt(none) > r
    opened = ndi.distance_transform_edt(~core) <= r if core.any() else np.zeros(none.shape, bool)
    gap = none & ~opened
    if gap.any():
        _d, (iy, ix) = ndi.distance_transform_edt(none, return_indices=True)
        full[gap] = full[iy[gap], ix[gap]]


def _merge_fragments(lab: np.ndarray, min_px: int) -> None:
    """In place: every 4-connected piece of one label (>= -1) smaller than ``min_px`` that borders another label
    (>= -1) takes the label it borders most (ties: the lowest label); repeated until none is left, at most 8
    passes. ``-2`` cells (not free) are never changed and never counted."""
    if min_px <= 1:
        return
    for _ in range(8):
        changed = False
        for v in np.unique(lab[lab >= -1]):
            comp, n = ndi.label(lab == v)
            if not n:
                continue
            sizes = np.bincount(comp.ravel())
            small = np.nonzero(sizes[1:] < min_px)[0] + 1
            if not small.size:
                continue
            objs = ndi.find_objects(comp)
            for c in small:
                sy, sx = objs[c - 1]
                sy = slice(max(0, sy.start - 1), min(lab.shape[0], sy.stop + 1))
                sx = slice(max(0, sx.start - 1), min(lab.shape[1], sx.stop + 1))
                piece = comp[sy, sx] == c
                ring = ndi.binary_dilation(piece) & ~piece
                nb = lab[sy, sx][ring]
                nb = nb[(nb >= -1) & (nb != v)]
                if not nb.size:
                    continue
                vals, cnt = np.unique(nb, return_counts=True)
                lab[sy, sx][piece] = vals[int(np.argmax(cnt))]
                changed = True
        if not changed:
            return


def rasterize(rows, region: np.ndarray, land: np.ndarray, ulthuan: dict, zone_ids: dict,
              rule_zone: str, soften: Soften | None = None) -> tuple[np.ndarray, np.ndarray, list[RowStats]]:
    """``(zone uint8, row_id int16, stats)`` on the canvas for the table's ``rows``.

    ``region`` is the int32 land-region label per pixel (0 = none), ``land`` the canvas land mask,
    ``ulthuan`` maps ``"rule"`` / ``"nagarythe"`` / ``"mountains"`` to canvas bool masks, ``zone_ids``
    maps a zone code to its class id and ``rule_zone`` is the zone of the ``ulthuan: "rule"`` row.
    ``soften`` (None = off) domain-warps the polygon rows' edges on land no other row selects (:func:`_soften`);
    ``selected_px`` stays the unwarped selection, ``won_px`` is counted after the warp."""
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
    if soften is not None and soften.amplitude_px > 0 and any(r.selector == "polygon" for r in rows):
        _soften(rows, sel, regions_of, zone, row_id, land, zone_ids, rule_zone, soften)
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


def selected_mask(rows, region: np.ndarray, land: np.ndarray, ulthuan: dict) -> np.ndarray:
    """The land that a ``states`` or ``ulthuan`` row selects: the pixels neither the softening nor the speckle
    cleanup may change (drawn-state borders and Ulthuan stay exactly as the rows draw them)."""
    sel = _Selector(region, land, ulthuan)
    out = np.zeros(land.shape, bool)
    for row in rows:
        if row.selector == "polygon":
            continue
        regs = [r for r in (sel.region_at(*ref.anchor) for ref in row.states) if r > 0]
        for sy, sx, m in sel.boxes_of(row, regs):
            out[sy, sx] |= m
    return out


def majority(cls: np.ndarray, land: np.ndarray, sigma: float, none: int = NONE) -> np.ndarray:
    """A Gaussian-weighted majority (mode) filter of the class raster over land: each land pixel takes the class
    with the largest land-weighted share within ``sigma`` px (ties: the lowest class id). It rounds the 4 px
    stair-steps of a raster upsampled from the terrain layer's working grid without moving its edges on average.
    ``none`` pixels vote for nothing; a land pixel whose neighbourhood is all ``none`` stays ``none``."""
    out = np.full(cls.shape, none, np.uint8)
    if sigma <= 0:
        return np.where(land, cls, none).astype(np.uint8)
    best = np.zeros(cls.shape, np.float32)
    for c in np.unique(cls[land]):
        if int(c) == none:
            continue
        s = ndi.gaussian_filter(((cls == c) & land).astype(np.float32), sigma, mode="nearest")
        better = s > best
        out[better] = c
        best[better] = s[better]
    return np.where(land, out, none).astype(np.uint8)


def clean_speckle(layer: np.ndarray, extra: list[np.ndarray], land: np.ndarray, frozen: np.ndarray,
                  min_px: int, max_passes: int = 30) -> dict:
    """In place: every 4-connected same-zone component of ``layer`` on land smaller than ``min_px`` that holds no
    ``frozen`` pixel and borders land of another zone takes the zone it shares the most border with (ties: the
    lowest zone id), preferring a zone of a component that is not itself small; repeated to stability. A component
    whose land neighbours are all of its own zone or none (a whole island) stays. ``extra`` rasters (row id, source
    kind) follow: a merged pixel takes the values of a border pixel of its new zone (the highest flat index, a
    fixed rule). Returns ``{"small_before", "small_after", "merged_px", "passes"}`` (counts of small components
    that border another zone, frozen ones excluded)."""
    h, w = layer.shape
    stats = {"small_before": None, "small_after": 0, "merged_px": 0, "passes": 0}
    flat_idx = np.arange(h * w, dtype=np.int32).reshape(h, w)
    for p in range(max_passes + 1):
        comp = np.zeros((h, w), np.int32)
        base = 0
        zones = np.unique(layer[land])
        for z in zones:
            lab, n = ndi.label(land & (layer == z))
            sel_ = lab > 0
            comp[sel_] = lab[sel_] + base
            base += n
            del lab, sel_
        n = base
        size = np.bincount(comp.ravel(), minlength=n + 1)
        has_frozen = np.bincount(comp[frozen], minlength=n + 1) > 0
        small = (size < min_px) & ~has_frozen
        small[0] = False
        # border pairs (small comp, neighbour zone, neighbour pixel) over the 4 neighbours
        nz = 256
        pairs_c, pairs_z, pairs_q = [], [], []
        for (dy, dx) in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            ys = slice(max(0, -dy), h - max(0, dy))
            yt = slice(max(0, dy), h - max(0, -dy))
            xs = slice(max(0, -dx), w - max(0, dx))
            xt = slice(max(0, dx), w - max(0, -dx))
            a, b = comp[ys, xs], comp[yt, xt]
            m = (a > 0) & (b > 0) & (a != b) & small[a]
            pairs_c.append(a[m])
            pairs_z.append(layer[yt, xt][m].astype(np.int64))
            pairs_q.append(flat_idx[yt, xt][m])
        pc = np.concatenate(pairs_c).astype(np.int64)
        pz = np.concatenate(pairs_z)
        pq = np.concatenate(pairs_q).astype(np.int64)
        del pairs_c, pairs_z, pairs_q
        bordered = np.zeros(n + 1, bool)
        bordered[pc] = True
        n_small = int((small & bordered).sum())
        if stats["small_before"] is None:
            stats["small_before"] = n_small
        stats["small_after"] = n_small
        if n_small == 0 or p == max_passes:
            break
        stats["passes"] = p + 1
        qc = comp.ravel()[pq].astype(np.int64)                 # the neighbouring component
        # a small component bordered only by small ones merges only into a larger one ((size, id) order), so two
        # small neighbours cannot swap zones forever
        nb_key = size[qc].astype(np.int64) * (n + 1) + qc
        max_nb = np.zeros(n + 1, np.int64)
        np.maximum.at(max_nb, pc, nb_key)
        has_big = np.zeros(n + 1, bool)
        has_big[pc[~small[qc]]] = True
        own_key = size.astype(np.int64) * (n + 1) + np.arange(n + 1)
        allowed = has_big | (own_key < max_nb)
        key = pc * nz + pz
        uk, inv = np.unique(key, return_inverse=True)
        counts = np.bincount(inv)
        big_nb = np.zeros(len(uk), bool)
        np.logical_or.at(big_nb, inv, ~small[qc])
        repq = np.zeros(len(uk), np.int64)
        np.maximum.at(repq, inv, pq)
        kc, kz = uk // nz, uk % nz
        # choose per component: prefer zones bordering a non-small component, then the most border, then lowest zone
        score = counts.astype(np.float64) + np.where(big_nb, 1e9, 0.0)
        order = np.lexsort((kz, -score, kc))
        first = np.ones(len(order), bool)
        first[1:] = kc[order][1:] != kc[order][:-1]
        pick = order[first]
        pick = pick[allowed[kc[pick]]]
        target = np.full(n + 1, -1, np.int64)
        target[kc[pick]] = kz[pick]
        src = np.full(n + 1, -1, np.int64)
        src[kc[pick]] = repq[pick]
        # bordered only by small components (a small multi-zone island): join the largest neighbour, not the
        # longest border, so a cluster collapses into one zone instead of trading zones pass after pass
        lone = (~has_big) & allowed
        at_max = lone[pc] & (nb_key == max_nb[pc])
        target[pc[at_max]] = pz[at_max]
        src[pc[at_max]] = pq[at_max]
        move = land & (target[comp] >= 0)
        stats["merged_px"] += int(move.sum())
        q = src[comp[move]]
        layer[move] = target[comp[move]].astype(layer.dtype)
        for e in extra:
            e[move] = e.ravel()[q]
    return stats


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
