"""Turn traced boundary networks into a label layer that tiles the committed mask.

The engine invariant this whole module exists to satisfy is simple and absolute:
**every land pixel belongs to exactly one state**. The reference maps cannot
supply that on their own — they are rubber-sheeted illustrations whose cells
overlap, leave gaps, and stop entirely around Cathay — so the source networks are
treated as *hints about where borders go*, and this module is what turns hints
into a partition.

The order is deliberate:

1. **Warp** each source's cell labels onto the canvas at nearest-neighbour, never
   interpolated — an interpolated label is a label that appears nowhere in the
   source.
2. **Intersect with the committed mask.** The mask is the coastline authority
   (user decision #1); a source cell that spills into the sea is clipped, and a
   source that puts sea where the mask has land contributes nothing there.
3. **Fill the remainder by nearest label**, then seed fresh cells wherever no
   source reaches at all — roughly 40% of the world's land (Ind, Khuresh,
   Nippon, the far Eastern Steppes, the polar Wastes) has no boundary source and
   always will need this.
4. **Repair connectivity**, because a rubber-sheet can tear one source cell into
   two pieces on opposite sides of a strait, and a state made of two islands is
   not a state.
5. **Reconcile density** — merge below target, split above — so the join between
   a dense source, a sparse source and the fallback is not visible as a change in
   granularity.

Every step is wrap-aware on x: the canvas is periodic in longitude, so a cell
crossing the seam is one cell.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage
from skimage import measure

from worldgen import raster, reproject, schema


class CellError(RuntimeError):
    """The label layer cannot be built as declared."""


# ---------------------------------------------------------------------------
# Wrap-aware connected components of a label image
# ---------------------------------------------------------------------------

class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = np.arange(n, dtype=np.int64)

    def find(self, a: int) -> int:
        p = self.parent
        while p[a] != a:
            p[a] = p[p[a]]
            a = p[a]
        return int(a)

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def components(labels: np.ndarray, wrap_x: bool = True) -> np.ndarray:
    """Connected components of equal-valued regions, 4-connected, wrap-aware.

    ``skimage.measure.label`` already splits an image of labels into
    same-value connected regions, which is exactly what is needed to catch a
    single source cell that the warp tore into two pieces. It has no periodic
    mode, so the seam is stitched afterwards: under 4-connectivity the only
    cross-seam adjacencies are ``(y, 0)`` next to ``(y, W-1)``, so one pass down
    that column pair and a union-find is both sufficient and exact — far cheaper
    than doubling a 30-megapixel array.

    Label 0 is treated as a value like any other, so callers that use 0 for
    "unassigned" should mask it out afterwards.
    """
    comp = measure.label(labels, connectivity=1, background=None).astype(np.int64)
    if not wrap_x:
        return comp
    left, right = labels[:, 0], labels[:, -1]
    same = np.flatnonzero(left == right)
    if same.size:
        uf = _UnionFind(int(comp.max()) + 1)
        cl, cr = comp[same, 0], comp[same, -1]
        for a, b in zip(cl.tolist(), cr.tolist()):
            uf.union(a, b)
        remap = np.array([uf.find(i) for i in range(int(comp.max()) + 1)], dtype=np.int64)
        comp = remap[comp]
    return renumber(comp)


def renumber(labels: np.ndarray) -> np.ndarray:
    """Compact label values to ``0..k`` preserving 0, deterministically by value."""
    uniq, inv = np.unique(labels, return_inverse=True)
    out = inv.reshape(labels.shape).astype(np.int32)
    if uniq[0] == 0:
        return out
    return out + 1


# ---------------------------------------------------------------------------
# Wrap-aware nearest-label fill
# ---------------------------------------------------------------------------

def _pad_x(a: np.ndarray, pad: int) -> np.ndarray:
    return np.concatenate([a[:, -pad:], a, a[:, :pad]], axis=1) if pad else a


def _unpad_x(a: np.ndarray, pad: int) -> np.ndarray:
    return a[:, pad:-pad] if pad else a


def fill_nearest(labels: np.ndarray, within: np.ndarray, wrap_x: bool = True,
                 pad: int = 512) -> np.ndarray:
    """Give every ``within`` pixel the label of the nearest already-labelled pixel.

    One Euclidean distance transform with ``return_indices`` answers "where is the
    closest labelled pixel" for the whole image at once, so the fill is a single
    gather. This is the mask-constrained watershed the plan calls for, in its
    cheapest correct form: because the seeds are the source cells themselves and
    the metric is Euclidean, the result is exactly the Voronoi partition of the
    unlabelled area among the labelled cells.

    ``pad`` wraps enough columns for the seam to behave: a pixel near x=0 must be
    able to take a label from near x=W-1. It has to exceed the widest unlabelled
    gap that straddles the seam, not merely a pixel or two.
    """
    # A pad wider than the array itself would make _unpad_x slice past the end;
    # a full-width wrap is the most that can ever be needed anyway.
    pad = min(int(pad), labels.shape[1])
    lab = _pad_x(labels, pad) if wrap_x else labels
    need = (_pad_x(within, pad) if wrap_x else within) & (lab == 0)
    if not need.any():
        return labels
    src = lab != 0
    if not src.any():
        raise CellError("fill_nearest: nothing is labelled, so there is nothing to grow from")
    idx = ndimage.distance_transform_edt(~src, return_distances=False, return_indices=True)
    out = lab.copy()
    out[need] = lab[tuple(idx)][need]
    return _unpad_x(out, pad) if wrap_x else out


def grow_majority(labels: np.ndarray, within: np.ndarray) -> tuple[np.ndarray, int]:
    """Grow labels into the unlabelled ``within`` pixels by 4-neighbour majority (#5684).

    Every ``within`` pixel still at 0 that has at least one labelled (``> 0``)
    orthogonal neighbour takes the label most of those neighbours hold, ties to the
    lowest label. Rounds are simultaneous (each round reads only the previous
    round's labels), so the result does not depend on scan order, and repeat until
    no pixel changes. A pixel with no labelled neighbour waits for a later round; a
    ``within`` pixel no labelled pixel can reach stays 0 (the caller fills it).

    Not wrap-aware: it is meant for a region's own bounding box, where every
    labelled pixel belongs to the one region. Pure numpy, no RNG.

    Returns ``(grown, rounds)``: the grown label array (same dtype as ``labels``)
    and the number of rounds that assigned at least one pixel.
    """
    lab = np.pad(labels, 1)
    w2 = lab.shape[1]
    flat = lab.ravel()
    pend = np.flatnonzero(np.pad(within, 1).ravel() & (flat == 0))
    offs = np.array([-1, 1, -w2, w2], dtype=np.int64)
    rounds = 0
    while pend.size:
        nb = flat[pend[:, None] + offs]          # (n, 4) neighbour labels, read before any write
        ok = nb > 0
        best_c = np.zeros(pend.size, dtype=np.int8)
        best_l = np.zeros(pend.size, dtype=nb.dtype)
        for i in range(4):
            c = (ok & (nb == nb[:, i:i + 1])).sum(axis=1).astype(np.int8)
            t = ok[:, i] & ((c > best_c) | ((c == best_c) & (nb[:, i] < best_l)))
            best_c[t] = c[t]
            best_l[t] = nb[t, i]
        take = best_c > 0
        if not take.any():
            break
        flat[pend[take]] = best_l[take]
        pend = pend[~take]
        rounds += 1
    return lab[1:-1, 1:-1], rounds


def claim_rings(labels: np.ndarray, within: np.ndarray, targets: dict[int, int],
                max_rounds: int, steal: np.ndarray | None = None) -> tuple[np.ndarray, int]:
    """Let the ``targets`` labels claim unlabelled ``within`` pixels first, ring by ring (#5684).

    ``targets`` maps a label to the area (px, counted over the whole array) it should
    reach. Each round, every ``within`` pixel still at 0 with an orthogonal neighbour
    holding a still-active target label takes the active label most of its
    neighbours hold, ties to the lowest label; other labels' neighbours are not
    counted. Rounds are simultaneous, as in :func:`grow_majority`. After each round
    a label at or over its target stops claiming. At most ``max_rounds`` rounds, so
    a label claims only pixels within ``max_rounds`` 4-steps of where it started.
    ``steal`` (optional boolean mask) marks labelled pixels of non-target labels that
    may be claimed the same way, as if unlabelled; the label losing one shrinks.

    Not wrap-aware; pure numpy, no RNG. Returns ``(claimed, n_px)``: the label array
    (same dtype as ``labels``) and the number of pixels claimed.
    """
    lab = np.pad(labels, 1)
    w2 = lab.shape[1]
    flat = lab.ravel()
    top = int(flat.max()) if flat.size else 0
    area = np.bincount(flat, minlength=top + 1)
    area[0] = 0
    goal = np.zeros(top + 1, dtype=np.int64)
    for lbl, t in targets.items():
        if 0 < int(lbl) <= top:
            goal[int(lbl)] = int(t)
    active = goal > area
    active[0] = False
    free = np.pad(within, 1).ravel() & (flat == 0)
    if steal is not None:
        free |= np.pad(steal, 1).ravel() & (flat > 0) & (goal[flat] == 0)
    pend = np.flatnonzero(free)
    offs = np.array([-1, 1, -w2, w2], dtype=np.int64)
    n_px = 0
    for _ in range(max_rounds):
        if not pend.size or not active.any():
            break
        nb = flat[pend[:, None] + offs]          # (n, 4) neighbour labels, read before any write
        ok = active[nb]
        best_c = np.zeros(pend.size, dtype=np.int8)
        best_l = np.zeros(pend.size, dtype=nb.dtype)
        for i in range(4):
            c = (ok & (nb == nb[:, i:i + 1])).sum(axis=1).astype(np.int8)
            t = ok[:, i] & ((c > best_c) | ((c == best_c) & (nb[:, i] < best_l)))
            best_c[t] = c[t]
            best_l[t] = nb[t, i]
        take = best_c > 0
        if not take.any():
            break
        area -= np.bincount(flat[pend[take]], minlength=top + 1)
        area[0] = 0
        flat[pend[take]] = best_l[take]
        n_px += int(take.sum())
        area += np.bincount(best_l[take], minlength=top + 1)
        active &= goal > area
        pend = pend[~take]
    return lab[1:-1, 1:-1], n_px


# ---------------------------------------------------------------------------
# Source cell layers
# ---------------------------------------------------------------------------

def warp_cells(reg: schema.SourceRegistration,
               regs_by_source: dict[str, schema.SourceRegistration],
               src_labels: np.ndarray, shape: tuple[int, int],
               block_rows: int = 256,
               canvas_shape: tuple[int, int] | None = None,
               src_valid: np.ndarray | None = None
               ) -> tuple[np.ndarray, np.ndarray]:
    """Warp a source's cell labels onto the canvas. Returns ``(labels, inside)``.

    Blocked by canvas rows so the coordinate grids stay bounded: at 8192 columns
    a full-canvas float64 coordinate pair is half a gigabyte, and the thin-plate
    evaluation needs both at once.

    ``canvas_shape`` is the coordinate system the *registration* is expressed in,
    which need not be the grid being filled — the same split
    ``reproject.source_coords_warp`` makes. It lets the boundary fixture run this
    exact function on a 256 px canvas while its committed record still states
    control points in real canvas pixels, so ``sources.verify`` can bounds-check
    them the same way it checks every other record.

    ``src_valid`` is an optional ``src_labels``-shaped boolean mask of the source
    pixels this record is allowed to contribute from — an alpha-masked region crop
    passes its ``alpha>0`` here. It is warped nearest alongside the labels and
    intersected into ``inside``, so the source's *coverage* (what ``stack_layers``
    uses to suppress lower layers) shrinks to the valid footprint. Without it a
    crop would blank IE/``tww3_colored`` inside its own transparent holes and then
    Voronoi-fill them. Default ``None`` leaves ``inside`` and the warped labels
    byte-identical for every opaque caller.
    """
    h, w = shape
    ch, cw = canvas_shape if canvas_shape is not None else shape
    sxc, syc = cw / w, ch / h
    fit = reproject.fit_placement(reg, regs_by_source)
    if not hasattr(fit, "to_source_px"):
        raise CellError(f"{reg.source}: cell warping needs a warp/alias placement")
    out = np.zeros(shape, dtype=src_labels.dtype)
    inside = np.zeros(shape, dtype=bool)
    ih, iw = src_labels.shape
    x0, y0, x1, y1 = reg.crop if reg.crop is not None else (0, 0, iw, ih)
    # Honour the declared canvas footprint as well as the source crop. A
    # thin-plate spline degrades to its affine trend outside the control-point
    # hull, and the footprint is exactly the hull's box — so without this test a
    # source keeps "contributing" cells far beyond anywhere it was ever fitted,
    # which is what put spiky extrapolated slivers in the canvas corners.
    fx0, fy0, fx1, fy1 = reg.footprint
    xs = (np.arange(w, dtype=np.float64) + 0.5) * sxc
    for r0 in range(0, h, block_rows):
        r1 = min(h, r0 + block_rows)
        gy = np.broadcast_to(((np.arange(r0, r1, dtype=np.float64) + 0.5) * syc)[:, None],
                             (r1 - r0, w))
        gx = np.broadcast_to(xs[None, :], (r1 - r0, w))
        sx, sy = fit.to_source_px(gx, gy)
        # `inside` is *coverage* — where this source has anything to say at all,
        # including its own ink lines. It is deliberately not "where this source
        # has a cell": stack_layers needs to suppress lower layers across the ink
        # too, or the layer underneath shows through every boundary line.
        covers = ((sx >= x0) & (sx <= x1) & (sy >= y0) & (sy <= y1)
                  & (gx >= fx0) & (gx <= fx1) & (gy >= fy0) & (gy <= fy1))
        if not covers.any():
            inside[r0:r1] = covers
            continue
        ix = np.rint(sx).astype(np.int64).clip(0, iw - 1)
        iy = np.rint(sy).astype(np.int64).clip(0, ih - 1)
        # Alpha footprint: a crop only covers where its source pixel is opaque, so
        # its transparent holes leave the lower layers showing through instead of
        # being suppressed and re-filled. Sampled nearest, matching the label warp.
        if src_valid is not None:
            covers = covers & src_valid[iy, ix]
        inside[r0:r1] = covers
        blk = src_labels[iy, ix]
        take = covers & (blk != 0)
        out[r0:r1][take] = blk[take]
    return out, inside


def stack_layers(layers: list[tuple[str, int, np.ndarray, np.ndarray]],
                 shape: tuple[int, int]) -> np.ndarray:
    """Merge per-source cell layers by precedence, never blending.

    Layers are painted low precedence first, so a higher-precedence source
    overwrites inside its own **coverage** and leaves the rest alone — the same
    rule ``composite.Mosaic`` applies to the heightmap. Label values are offset
    per layer so two sources' cell #7 can never collide.

    *Coverage*, not "wherever this layer has a label", is the load-bearing
    distinction and it was learned the hard way. Painting only where the top
    layer has a cell lets the layer underneath show through the top layer's **ink
    lines** — and since both sources draw the same continents with slightly
    different borders, the result is not a map with better borders but a fine
    mesh of ribbons where the two networks cross. Measured: 1112 + 1143 source
    cells came out as 40,129 slivers. Suppressing the lower layer across the
    higher one's whole footprint leaves the ink as unlabelled gaps, which
    :func:`fill_nearest` then closes into the cells either side, as intended.

    A precedence tie is rejected: the winner would depend on the order the
    records happened to be loaded in.
    """
    seen: dict[int, str] = {}
    for name, prec, _, _ in layers:
        if prec in seen:
            raise CellError(
                f"{name} and {seen[prec]} both claim boundary precedence {prec} — "
                f"the winner would depend on load order"
            )
        seen[prec] = name
    out = np.zeros(shape, dtype=np.int32)
    offset = 0
    for name, _prec, lab, covers in sorted(layers, key=lambda t: t[1]):
        out[covers] = 0
        take = covers & (lab != 0)
        out[take] = lab[take].astype(np.int32) + offset
        offset += int(lab.max()) + 1
    return out


# ---------------------------------------------------------------------------
# Density reconciliation
# ---------------------------------------------------------------------------

def _neighbour_pairs(labels: np.ndarray, wrap_x: bool = True) -> dict[int, dict[int, int]]:
    """Shared-border length between every pair of adjacent labels (4-connected)."""
    pairs: dict[int, dict[int, int]] = {}

    def add(a: np.ndarray, b: np.ndarray) -> None:
        m = (a != b) & (a != 0) & (b != 0)
        if not m.any():
            return
        key = a[m].astype(np.int64) * (int(labels.max()) + 1) + b[m].astype(np.int64)
        vals, counts = np.unique(key, return_counts=True)
        k = int(labels.max()) + 1
        for v, c in zip(vals.tolist(), counts.tolist()):
            u, w_ = divmod(v, k)
            pairs.setdefault(u, {})[w_] = pairs.setdefault(u, {}).get(w_, 0) + c
            pairs.setdefault(w_, {})[u] = pairs.setdefault(w_, {}).get(u, 0) + c

    add(labels[:, :-1], labels[:, 1:])
    add(labels[:-1, :], labels[1:, :])
    if wrap_x:
        add(labels[:, -1:], labels[:, :1])
    return pairs


def _cell_floors(lab: np.ndarray, floor_map: np.ndarray, n: int, default: int) -> np.ndarray:
    """Per-cell minimum area: the majority ``floor_map`` value over each cell.

    A cell whose pixels mostly fall on a ``floor_map`` value > 0 (a denser region
    with its own floor) takes that value; a cell mostly outside every such region
    keeps ``default``. Majority (not mere presence) so a cell straddling a region
    edge is governed by where most of it sits. Only a few distinct floor values
    exist, so this is a handful of ``bincount``s, not a per-cell loop.
    """
    areas = np.bincount(lab.ravel(), minlength=n)
    floors = np.full(n, default, dtype=np.int64)
    best = np.zeros(n, dtype=np.int64)
    for fv in np.unique(floor_map):
        if fv <= 0:
            continue
        c = np.bincount(lab[floor_map == fv].ravel(), minlength=n)
        take = (c > best) & (c * 2 > areas)
        floors[take] = int(fv)
        best[take] = c[take]
    return floors


def merge_small(labels: np.ndarray, min_area: int, wrap_x: bool = True,
                rounds: int = 12, floor_map: np.ndarray | None = None,
                protected: set[int] | None = None) -> np.ndarray:
    """Merge cells below ``min_area`` into the neighbour they share most border with.

    Ties break on the lower label id, so the result does not depend on dictionary
    ordering. Repeats until stable, because merging two small cells can still
    leave one under the threshold.

    ``floor_map`` is an optional canvas-shaped int array of *per-region* floors: a
    cell whose majority falls on a value > 0 uses that value instead of
    ``min_area``. The reconciliation is tuned to vanilla-sized cells (~17k px),
    which would merge a denser region away; a smaller floor there lets that density
    survive while the rest of the map still reconciles to vanilla granularity. The
    Old World uses this to give ink-traced macros one floor and the user's clean
    hand-drawn marker macros a much lighter one. Default ``None`` is byte-identical.

    ``protected`` (a set of label ids) is never folded *away* — a protected label
    below the floor is left in place; other slivers may still merge *into* it. This
    is #3665's "``merge_small`` never folds an anchor-bearing piece into a piece
    without one": pass the anchor pieces' labels, and a deliberately-small seeded
    hub province survives the sliver sweep instead of being swallowed. Default
    ``None`` is byte-identical.
    """
    prot = protected or set()
    lab = labels.copy()
    for _ in range(rounds):
        areas = np.bincount(lab.ravel())
        if floor_map is not None:
            floors = _cell_floors(lab, floor_map, len(areas), min_area)
            small = [i for i in range(1, len(areas)) if 0 < areas[i] < floors[i]]
        else:
            small = [i for i in range(1, len(areas)) if 0 < areas[i] < min_area]
        if prot:
            small = [i for i in small if i not in prot]
        if not small:
            break
        pairs = _neighbour_pairs(lab, wrap_x)
        remap = np.arange(len(areas), dtype=np.int32)
        for i in sorted(small, key=lambda j: (areas[j], j)):
            nb = pairs.get(i)
            if not nb:
                continue
            cand = [(j, n) for j, n in nb.items() if j != 0 and remap[j] != i]
            if not cand:
                continue
            remap[i] = min(cand, key=lambda t: (-t[1], t[0]))[0]
        # Three or more mutually-adjacent sub-floor cells can each pick the next
        # (a -> b -> c -> a): the blocking rule above only stops 2-cycles, and a
        # cycle just rotates labels every round without ever merging. Fold each
        # cycle into its lowest label so the group becomes one cell.
        for start in np.nonzero(remap != np.arange(len(areas)))[0]:
            walk, cur = [], int(start)
            while remap[cur] != cur and cur not in walk:
                walk.append(cur)
                cur = int(remap[cur])
            if cur in walk:
                cyc = walk[walk.index(cur):]
                root = min(cyc)
                for c in cyc:
                    remap[c] = root
        # Collapse chains so a -> b -> c lands on c in one pass.
        for _ in range(8):
            nxt = remap[remap]
            if np.array_equal(nxt, remap):
                break
            remap = nxt
        if np.array_equal(remap, np.arange(len(areas))):
            break
        lab = remap[lab]
    return renumber(lab)


def prune_slivers(labels: np.ndarray, wrap_x: bool = True,
                  min_fraction: float = 0.35) -> np.ndarray:
    """Split cells into connected pieces, keeping each cell's substantial ones.

    Clipping the source cells to our own coastline is violent: the reference
    map's coast is not ours, so a cell straddling the shore comes back as one
    real piece plus a scatter of slivers strung along the mismatch. Measured on
    the Immortal Empires feature image, intersecting 852 masked cells with the
    mask and splitting them produced **2028 pieces with a median area of 112 px**
    — the real cells were still there, buried in an order of magnitude more
    rubble.

    The discrimination has to be **relative to the cell's own largest piece**,
    not against an absolute area. An earlier version compared every piece to a
    fraction of the *target state size*, which at 3,129 px sat above the median
    warped source cell of 3,648 px — so it deleted roughly half of the genuine
    boundary network and refilled the space by Voronoi. That is what made whole
    regions come out as a handful of swirled blobs: the borders being drawn were
    mostly not the map's any more.

    Each surviving piece becomes its own label, because a cell torn in two by a
    strait is two states.
    """
    comp = components(labels, wrap_x)
    comp[labels == 0] = 0
    n = int(comp.max()) + 1
    sizes = np.bincount(comp.ravel(), minlength=n)
    parent = np.zeros(n, dtype=labels.dtype)
    parent[comp.ravel()] = labels.ravel()
    biggest = np.zeros(int(labels.max()) + 1, dtype=sizes.dtype)
    np.maximum.at(biggest, parent[1:], sizes[1:])
    keep = np.zeros(n, dtype=bool)
    keep[1:] = sizes[1:] >= np.maximum(1, min_fraction * biggest[parent[1:]])
    return renumber(np.where(keep[comp], comp, 0))


def merge_to_target(labels: np.ndarray, target: int, wrap_x: bool = True,
                    tolerance: float = 0.03, rounds: int = 8, log=None,
                    floor_map: np.ndarray | None = None) -> np.ndarray:
    """Merge upward until the cell count is near ``target``.

    ``floor_map`` (a canvas-shaped int array) marks denser regions — the Old World
    crop footprints — that reconcile to their own per-region floor instead of
    following the global count snap. The count merge otherwise eats the finest
    cells first, which are exactly the dense Old World ones; here a cell inside a
    region coalesces toward that region's floor across every round (proper
    coalescence), while cells outside every region follow the count ``cut``. The
    count still includes region cells, so a large protected region plateaus the
    snap above ``target`` rather than merging the region away — the intended trade.

    A fixed minimum area cannot hit a cell *count*: how many cells a threshold
    removes depends on the area distribution, which changes as soon as the first
    merge lands. So the threshold is re-derived each round from the distribution
    itself — "merge everything below the (n - target)-th smallest area" is an
    exact answer if every merge removed exactly one cell, and a good enough
    estimate given they do not, which is why it iterates.

    Overshooting is avoided by construction: the threshold never rises above the
    area of the cell that *would* be the target-th largest, so a round can only
    take the count down towards the target, never past it in one step.
    """
    lab = labels
    for r in range(rounds):
        areas = np.bincount(lab.ravel())
        live = np.flatnonzero(areas[1:]) + 1
        n = len(live)
        if n <= target * (1 + tolerance):
            break
        order = np.sort(areas[live])
        cut = int(order[min(n - 1, n - target)])
        lab = split_disconnected(
            merge_small(lab, cut, wrap_x, rounds=3, floor_map=floor_map), wrap_x)
        if log:
            log(f"    round {r + 1}: {n} -> {int(lab.max())} cells (merged below {cut:,} px)")
    return lab


def _farthest_seeds(pixels: np.ndarray, k: int,
                    fixed: np.ndarray | None = None) -> np.ndarray:
    """``k`` well-spread pixels from an ``(N, 2)`` array, deterministically.

    Farthest-point sampling from the first pixel in raster order: no RNG, no
    dependence on the committed SEED, and the same cell always yields the same
    seeds. k-means would be better spread but iterates to a floating-point
    tolerance, which is exactly the kind of near-tie a byte-exact pipeline should
    not build on.

    ``fixed`` (an ``(a, 2)`` array of pre-chosen pixel rows) pins the first ``a``
    seeds — the hub anchors (#3665). The running min-distance array is seeded from
    **all** fixed points (not just ``pixels[0]``), so the remaining ``k - a``
    farthest-point picks spread away from every anchor at once; the return is
    ``fixed`` followed by those picks. Callers guarantee ``k >= a``. ``fixed=None``
    is byte-identical to the original farthest-point path.
    """
    if fixed is None or len(fixed) == 0:
        chosen = [0]
        if k <= 1:
            return pixels[chosen]
        d = ((pixels - pixels[0]) ** 2).sum(axis=1).astype(np.float64)
        for _ in range(k - 1):
            i = int(np.argmax(d))
            chosen.append(i)
            d = np.minimum(d, ((pixels - pixels[i]) ** 2).sum(axis=1))
        return pixels[chosen]

    fixed = np.asarray(fixed).reshape(-1, 2)
    a = len(fixed)
    d = np.full(len(pixels), np.inf, dtype=np.float64)
    for f in fixed:
        d = np.minimum(d, ((pixels - f) ** 2).sum(axis=1))
    extra: list[int] = []
    for _ in range(max(0, k - a)):
        i = int(np.argmax(d))
        extra.append(i)
        d = np.minimum(d, ((pixels - pixels[i]) ** 2).sum(axis=1))
    if extra:
        return np.concatenate([fixed.astype(pixels.dtype), pixels[extra]], axis=0)
    return fixed.astype(pixels.dtype)


def split_large(labels: np.ndarray, max_area: int, target_area: int,
                wrap_x: bool = True) -> np.ndarray:
    """Subdivide cells above ``max_area`` into pieces of about ``target_area``.

    Splitting is done inside the cell's own bounding box with a direct
    nearest-seed assignment. Cells needing a split are by definition large but
    still small next to the canvas, so this stays local; doing it globally would
    mean a distance transform over 30 megapixels per cell.

    A cell that wraps the seam is handled by rolling its bounding box into the
    middle of the canvas first, so "nearest" means nearest the short way round.
    """
    lab = labels.copy()
    nxt = int(lab.max()) + 1
    areas = np.bincount(lab.ravel())
    for cid in range(1, len(areas)):
        if areas[cid] <= max_area:
            continue
        k = max(2, int(round(areas[cid] / target_area)))
        m = lab == cid
        shift = 0
        if wrap_x:
            cols = np.flatnonzero(m.any(axis=0))
            # Wrapping shows up as occupancy at both edges with a gap between.
            if cols[0] == 0 and cols[-1] == lab.shape[1] - 1 and len(cols) < lab.shape[1]:
                gap = np.flatnonzero(np.diff(cols) > 1)
                if gap.size:
                    shift = lab.shape[1] - int(cols[gap[0] + 1])
                    m = np.roll(m, shift, axis=1)
        ys, xs = np.nonzero(m)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        local = m[y0:y1, x0:x1]
        pix = np.column_stack(np.nonzero(local))
        seeds = _farthest_seeds(pix, k)
        d = ((pix[:, None, :] - seeds[None, :, :]) ** 2).sum(axis=2)
        owner = np.argmin(d, axis=1)
        new = np.zeros(local.shape, dtype=np.int32)
        ids = [cid] + [nxt + i for i in range(k - 1)]
        nxt += k - 1
        new[tuple(pix.T)] = np.array(ids, dtype=np.int32)[owner]
        patch = np.zeros_like(m, dtype=np.int32)
        patch[y0:y1, x0:x1] = new
        if shift:
            patch = np.roll(patch, -shift, axis=1)
            m = np.roll(m, -shift, axis=1)
        lab[m] = patch[m]
    return renumber(lab)


def split_disconnected(labels: np.ndarray, wrap_x: bool = True) -> np.ndarray:
    """Give every connected piece of a torn cell its own label."""
    comp = components(labels, wrap_x)
    comp[labels == 0] = 0
    return renumber(comp)


# ---------------------------------------------------------------------------
# Sea zones
# ---------------------------------------------------------------------------

def sea_zones(water: np.ndarray, count: int, wrap_x: bool = True) -> np.ndarray:
    """Partition water into about ``count`` zones, proportional to body area.

    Every water body gets at least one zone (the engine wants one province per
    sea state, and a lake that shares a zone with an ocean on the far side of a
    continent is not a sea zone anyone can sail). Seats beyond that are shared out
    by area under the largest-remainder rule, so the totals add up exactly instead
    of drifting by a few after rounding.
    """
    bodies = components(water.astype(np.int32), wrap_x)
    bodies[~water] = 0
    ids = [i for i in np.unique(bodies) if i != 0]
    if not ids:
        raise CellError("sea_zones: the mask has no water")
    areas = np.array([int((bodies == i).sum()) for i in ids], dtype=np.float64)
    seats = np.ones(len(ids), dtype=int)
    spare = max(0, count - len(ids))
    if spare:
        quota = areas / areas.sum() * spare
        base = np.floor(quota).astype(int)
        rem = spare - int(base.sum())
        order = np.argsort(-(quota - base), kind="stable")
        base[order[:rem]] += 1
        seats += base

    out = np.zeros(water.shape, dtype=np.int32)
    nxt = 1
    for i, k in zip(ids, seats.tolist()):
        m = bodies == i
        if k <= 1:
            out[m] = nxt
            nxt += 1
            continue
        pix = np.column_stack(np.nonzero(m))
        seeds = _farthest_seeds(pix, k)
        seed_img = np.zeros(water.shape, dtype=np.int32)
        seed_img[tuple(seeds.T)] = np.arange(nxt, nxt + k, dtype=np.int32)
        filled = fill_nearest(seed_img, m, wrap_x)
        out[m] = filled[m]
        nxt += k

    # The nearest-seed fill measures Euclidean distance, which does not know
    # about land: a zone in a bay can end up owning a patch of the same ocean on
    # the far side of a continent, and the engine wants one province per sea
    # state. Splitting the pieces apart is the fix; the pieces are then merged
    # back towards the seat count, which cannot re-create the problem because
    # merging only ever joins neighbours.
    out = split_disconnected(out, wrap_x)
    out = merge_to_target(out, count, wrap_x)
    return renumber(out)


# ---------------------------------------------------------------------------
# Committed IO
# ---------------------------------------------------------------------------

def coastal_labels(labels: np.ndarray, land: np.ndarray, wrap_x: bool = True) -> np.ndarray:
    """Boolean table, indexed by label, of which land cells touch water.

    4-connected, and wrap-aware on x only — the canvas is periodic in longitude
    but its top and bottom edges are the polar cut, not ocean, so a cell on the
    north edge is not coastal by virtue of the edge.

    Lives here rather than in the generator because three callers need the same
    answer: the generator writes it into the index, the boundary fixture writes
    it into its own, and S3b turns it into `port` + `naval_exit_id`, which the
    state schema requires to agree. ``validate_map`` deliberately does *not* use
    this function — it recomputes the same fact a different way, so the two can
    disagree and the check has something to catch.
    """
    sea = ~land
    nb = np.zeros_like(sea)
    if wrap_x:
        nb |= np.roll(sea, 1, axis=1)
        nb |= np.roll(sea, -1, axis=1)
    else:
        nb[:, 1:] |= sea[:, :-1]
        nb[:, :-1] |= sea[:, 1:]
    nb[:-1] |= sea[1:]
    nb[1:] |= sea[:-1]
    touching = np.unique(labels[nb & land])
    out = np.zeros(int(labels.max()) + 1, dtype=bool)
    out[touching[touching > 0]] = True
    return out


def write_labels(path, labels: np.ndarray) -> None:
    """Write the label layer as a lossless 16-bit grayscale PNG.

    Not a palette PNG: a palette holds 256 entries and this layer carries
    vanilla-order state counts (hundreds of land cells plus a hundred sea zones),
    so an indexed file could not represent it without silently colliding labels.
    16-bit grayscale is exactly lossless in the same way and round-trips through
    ``raster.read_gray16_png`` unchanged, which is the property that matters — a
    lossy re-save of a label raster invents states.
    """
    if labels.max() > 65535:
        raise CellError(f"label layer has {labels.max()} labels, over the 16-bit limit")
    raster.write_gray16_png(path, labels.astype(np.uint16))


def read_labels(path) -> np.ndarray:
    return raster.read_gray16_png(path).astype(np.int32)
