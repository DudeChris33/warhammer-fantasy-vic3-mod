"""Anchor placement for stacked hubs released into their own provinces (#9786).

A ``stack_on`` hub row shares its host's province. Chris's rule (2026-10-28, made strict on
2026-11-25): a state gives its own province to min(P, S) hubs, P its passable provinces and S its
slots (5 with a passable sea coast, else 4), and no province is added to do it. This module decides
which stacked rows a state releases (:func:`plan_releases`), how many stacks it may keep
(:func:`allowed_stacks`, shared with ``validate_map.py``) and where each released hub goes
(:func:`place_state`). ``mapgen/propose_hub_anchors.py`` is the driver that reads the derived files.

Why "clean" provinces: the cut gives every drawn region an area-share seat budget; hub anchors are
fixed seeds, canon city dots fill seats after them, and farthest-point seeds fill the rest
(``land_provinces.subdivide_ex``). A released anchor placed inside a pass-1 province that holds no
anchor and no dot therefore takes one of the region's farthest-point seats, inside the right merge
member and the right island piece, and the state keeps its province count. Where no such province is
left (capacity short) the anchor goes exactly on a hub-free dot pixel, so it takes that dot's seat.

Per kind, on a 5x5 box sum (integers throughout, so every choice is exact):

* ``farm``: highest arable (``arable_heatmap.png``);
* ``mine``: highest ground (heightmap mean-downsampled to the canvas), at least 4 px from impassable
  land;
* ``wood``: most woodland art (the three ``mask_woodlands_0*.png``); with none at any candidate, the
  pole of inaccessibility of the clean provinces, flagged ``no_forest_art`` (the state has none) or
  ``forest_not_free`` (its forest lies only in provinces an anchor or dot already holds);
* ``port``: land 4-adjacent to the passable sea with the longest shared coast that still has a
  candidate, then farthest from the state's other anchors, then the most coast in the box;
* ``city``: the hub-free canon dot nearest the state's centre.

Every anchor is at least :data:`MIN_SEP` px from the state's anchors, from earlier proposals and from
its hub-free canon dots (a dot inside an anchor's province seeds nothing), at least :data:`OTHER_STATE_MARGIN` px from other states' land, off impassable and
archipelago provinces. Ties go to the lowest canvas ``y``, then ``x``. Release order inside a state
is :data:`RELEASE_ORDER` (Chris, 2026-11-25: farm, mine, wood, port; port last). Nothing here reads a
file, a clock or a random source.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

#: Same-state anchor separation; equals ``generate_provinces.MIN_ANCHOR_SEP`` (run_fixture pins it).
MIN_SEP = 16
#: A released anchor keeps this far (Euclidean px) from any other state's land, so a border-pixel
#: re-fill (#5684) cannot move it into a neighbour.
OTHER_STATE_MARGIN = 3
#: A released mine keeps this far from impassable land.
IMPASSABLE_MARGIN = 4
#: Side of the box the per-kind scores are summed over.
BOX = 5
#: Release order inside a state (Chris, 2026-11-25: farm, mine, wood, port). No city is stacked in a
#: releasing state today; one would go first.
RELEASE_ORDER = ("city", "farm", "mine", "wood", "port")
#: Stacks Chris keeps although the count does not force them, as (state key, hub kind) -> why.
#: ``validate_map.py`` does not count them against :func:`allowed_stacks`, and warns when one no
#: longer names a stacked slot row.
STACK_EXCEPTIONS = {
    # Ruin's End's port (Chris, 2026-11-27); the #12844 .ora merged Ruin's End into Ald Grungaz,
    # whose added provinces are inland, so the ruling's facts still hold.
    ("STATE_ALD_GRUNGAZ", "port"): "Chris, 2026-11-27: the free province is inland and the only "
                                   "hub-free dot is 13 px from the city, under MIN_ANCHOR_SEP",
}
#: The rule text a released row's note carries (``anchor: <rule> (#9786)``).
RULES = {
    "city": "hub-free city dot nearest the state centre",
    "farm": "highest smoothed arable",
    "mine": "highest smoothed ground, 4 px off impassable",
    "wood": "most woodland art",
    "wood_pole": "pole of inaccessibility, no forest art",
    "port": "coast of the longest-shared passable sea, farthest from the other hubs",
}


def allowed_stacks(passable: int, slot_rows: int) -> int:
    """How many of a state's slot-holding rows may share a province: ``max(0, L - P)``."""
    return max(0, int(slot_rows) - int(passable))


def plan_releases(passable: int, slots: int, seeded: int, stacked_kinds) -> tuple[list[str], list[str]]:
    """``(release, keep)`` kinds for one state. ``P >= S``: every stacked slot row is released.
    Otherwise the spare provinces (``P`` minus the seeded rows) take stacked rows in
    :data:`RELEASE_ORDER`, never more; the rest stay stacked."""
    order = sorted(stacked_kinds, key=RELEASE_ORDER.index)
    if passable >= slots:
        return order, []
    n = min(len(order), max(0, int(passable) - int(seeded)))
    return order[:n], order[n:]


def box_sum(a: np.ndarray, k: int = BOX) -> np.ndarray:
    """``k x k`` box sum of ``a`` (int64, edge-padded), same shape."""
    r = k // 2
    p = np.pad(a.astype(np.int64), r, mode="edge")
    c = np.pad(p.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    return c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]


def near(mask: np.ndarray, d: float) -> np.ndarray:
    """True where some ``mask`` pixel lies at Euclidean distance ``< d`` (``mask`` itself included)."""
    r = int(np.ceil(d))
    h, w = mask.shape
    p = np.pad(mask, r)
    out = np.zeros_like(mask)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dy * dy + dx * dx < d * d:
                out |= p[r + dy:r + dy + h, r + dx:r + dx + w]
    return out


def depth(mask: np.ndarray, cap: int = 512) -> np.ndarray:
    """4-neighbour erosion depth of ``mask`` (1 on its edge, 0 outside): the pole of inaccessibility
    is its maximum."""
    d = np.zeros(mask.shape, dtype=np.int32)
    cur = mask.copy()
    k = 0
    while cur.any() and k < cap:
        k += 1
        d[cur] = k
        p = np.pad(cur, 1)
        cur = cur & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return d


@dataclass
class StateCrop:
    """One state cut out of the canvas with a margin. ``xs`` is the canvas ``x`` of each crop column
    (contiguous modulo ``width``, so a state across the x seam is one crop), ``y0`` the canvas ``y``
    of row 0. Arrays are crop-shaped.

    * ``prov``: land province label per pixel (0 off land);
    * ``state``: this state's pixels; ``other``: other states' land pixels;
    * ``eligible``: this state's pixels in passable, non-archipelago, non-placeholder provinces;
    * ``impassable``: impassable land pixels (any state);
    * ``seas``: ``(sea_id, coast_len, mask)`` per passable sea bordering the state, best first
      (longest shared coast, then lowest id); ``mask`` is the state land 4-adjacent to that sea;
    * ``arable``, ``height``, ``wood``: integer score fields;
    * ``anchors``: canvas ``(x, y)`` of the seeded anchors of the state, ``anchor_provs`` their
      provinces; ``dots``: canvas ``(x, y, province)`` of its passable canon city dots;
    * ``taken``: canvas ``(x, y)`` of every worksheet anchor, unplaced rows included (a dot that a
      slot loser still names is not free as a pixel, only as a seat).
    """

    y0: int
    xs: np.ndarray
    width: int
    prov: np.ndarray
    state: np.ndarray
    other: np.ndarray
    eligible: np.ndarray
    impassable: np.ndarray
    seas: list
    arable: np.ndarray
    height: np.ndarray
    wood: np.ndarray
    anchors: list = field(default_factory=list)
    anchor_provs: set = field(default_factory=set)
    dots: list = field(default_factory=list)
    taken: frozenset = frozenset()


@dataclass(frozen=True)
class Placement:
    """One released hub's anchor (canvas ``x``, ``y``; ``None`` when no site exists), its province
    label, the rule key (into :data:`RULES`), ``fallback`` (``""``, ``"dot"`` on a hub-free dot pixel,
    ``"none"`` when nothing qualified) and flags (``no_forest_art``, ``forest_not_free``)."""

    kind: str
    x: int | None
    y: int | None
    province: int
    rule: str
    fallback: str = ""
    flags: tuple = ()

    @property
    def note(self) -> str:
        base = RULES[self.rule]
        if self.fallback == "dot":
            base += ", on a hub-free city dot (no free province)"
        return f"anchor: {base} (#9786)"


def _crop_xy(c: StateCrop, x: int, y: int) -> tuple[int, int] | None:
    col = np.flatnonzero(c.xs == x)
    row = y - c.y0
    if not col.size or not (0 <= row < c.prov.shape[0]):
        return None
    return int(col[0]), int(row)


def _dist2_to(c: StateCrop, pts: list) -> np.ndarray:
    """Squared distance from every crop pixel to the nearest of the canvas points ``pts``
    (x wraps at ``width``); a huge value when ``pts`` is empty."""
    h = c.prov.shape[0]
    gy = (np.arange(h) + c.y0)[:, None].astype(np.int64)
    gx = c.xs[None, :].astype(np.int64)
    out = np.full(c.prov.shape, np.iinfo(np.int64).max // 4, dtype=np.int64)
    half = c.width // 2
    for px, py in pts:
        dx = (gx - int(px) + half) % c.width - half
        out = np.minimum(out, dx * dx + (gy - int(py)) ** 2)
    return out


def _pick(c: StateCrop, mask: np.ndarray, keys: list[np.ndarray]) -> tuple[int, int]:
    """The crop ``(col, row)`` of the ``mask`` pixel with the highest ``keys`` (first key primary),
    ties to the lowest canvas ``y`` then ``x``."""
    rows, cols = np.nonzero(mask)
    gy = rows + c.y0
    gx = c.xs[cols]
    order = np.lexsort([gx, gy] + [-k[rows, cols] for k in reversed(keys)])
    i = int(order[0])
    return int(cols[i]), int(rows[i])


def _done(c: StateCrop, kind: str, col: int, row: int, rule: str, fallback: str = "",
          flags: tuple = ()) -> Placement:
    return Placement(kind, int(c.xs[col]), int(row + c.y0), int(c.prov[row, col]), rule, fallback, flags)


def _no_forest_flag(c: StateCrop) -> tuple:
    """``no_forest_art`` when the state has no woodland art at all; ``forest_not_free`` when it has
    some, but only in provinces a released anchor may not take."""
    return ("forest_not_free",) if int(c.wood[c.state].max(initial=0)) > 0 else ("no_forest_art",)


def place_one(c: StateCrop, kind: str, anchors: list, anchor_provs: set) -> Placement:
    """Place one released ``kind`` given the anchors (and their provinces) already standing."""
    dot_provs = {p for _x, _y, p in c.dots}
    clean = c.eligible & ~np.isin(c.prov, list(anchor_provs | dot_provs))
    d2_anchor = _dist2_to(c, anchors)
    # Only a hub-free dot still seeds a province of its own; one inside an anchor's province does not.
    d2_dot = _dist2_to(c, [(x, y) for x, y, p in c.dots if p not in anchor_provs])
    margin = ~near(c.other, OTHER_STATE_MARGIN)
    sep = (d2_anchor >= MIN_SEP * MIN_SEP) & margin
    cand = clean & sep & (d2_dot >= MIN_SEP * MIN_SEP)
    off_imp = ~near(c.impassable, IMPASSABLE_MARGIN) if kind == "mine" else None
    if off_imp is not None:
        cand &= off_imp
    coast_any = np.zeros_like(c.state)
    for _sid, _n, m in c.seas:
        coast_any |= m

    if kind == "farm":
        score, rule = box_sum(c.arable), "farm"
    elif kind == "mine":
        score, rule = box_sum(c.height), "mine"
    elif kind == "wood":
        score, rule = box_sum(c.wood), "wood"
    elif kind == "port":
        score, rule = None, "port"
    else:
        score, rule = None, "city"

    # city: a hub-free canon dot, nearest the state centre
    if kind == "city":
        free = [(x, y, p) for x, y, p in c.dots if p not in anchor_provs]
        rows, cols = np.nonzero(c.state)
        cy = float(rows.mean()) if rows.size else 0.0
        cx = float(cols.mean()) if cols.size else 0.0
        best = None
        for x, y, _p in free:
            xy = _crop_xy(c, x, y)
            if xy is None or not (c.eligible[xy[1], xy[0]] and sep[xy[1], xy[0]]):
                continue
            k = ((xy[0] - cx) ** 2 + (xy[1] - cy) ** 2, y, x)
            if best is None or k < best[0]:
                best = (k, xy)
        if best is not None:
            return _done(c, kind, best[1][0], best[1][1], "city")
        if cand.any():
            col, row = _pick(c, cand, [depth(clean)])
            return _done(c, kind, col, row, "city")
        return Placement(kind, None, None, 0, "city", "none")

    flags: tuple = ()
    if kind == "port":
        coast_sea = None
        for _sid, _n, m in c.seas:
            if (cand & m).any():
                coast_sea = m
                break
        if coast_sea is not None:
            cand = cand & coast_sea
            keys = [np.minimum(d2_anchor, 1 << 40), box_sum(coast_sea.astype(np.int64))]
            col, row = _pick(c, cand, keys)
            return _done(c, kind, col, row, rule)
    elif cand.any():
        if kind == "wood" and int(score[cand].max()) == 0:
            col, row = _pick(c, cand, [depth(clean)])
            return _done(c, kind, col, row, "wood_pole", flags=_no_forest_flag(c))
        col, row = _pick(c, cand, [score])
        return _done(c, kind, col, row, rule)

    # Capacity short: exactly on a hub-free dot pixel (it takes that dot's seat). Where a worksheet
    # row (a slot loser, #11763) already names that pixel, the nearest qualifying pixel of the same
    # province instead, so no two rows share an anchor; within MIN_SEP of the dot it still takes the
    # dot's seat (a hub anchor wins over a dot that close).
    best = None
    for x, y, p in c.dots:
        if p in anchor_provs:
            continue
        xy = _crop_xy(c, x, y)
        if xy is None:
            continue
        col, row = xy
        ok = c.eligible & sep & (c.prov == p)
        if kind == "port":
            ok &= coast_any
        if off_imp is not None:
            ok &= off_imp
        if (x, y) in c.taken:
            ok[row, col] = False
            for tx, ty in c.taken:
                txy = _crop_xy(c, tx, ty)
                if txy is not None:
                    ok[txy[1], txy[0]] = False
            ok &= _dist2_to(c, [(x, y)]) < MIN_SEP * MIN_SEP
            if not ok.any():
                continue
            col, row = _pick(c, ok, [-_dist2_to(c, [(x, y)])])
        elif not ok[row, col]:
            continue
        if kind == "port":
            s = int(min(d2_anchor[row, col], 1 << 40))
        else:
            s = int(score[row, col])
        k = (-s, y, x)
        if best is None or k < best[0]:
            best = (k, col, row)
    if best is not None:
        r = rule
        if kind == "wood" and int(score[best[2], best[1]]) == 0:
            r, flags = "wood_pole", _no_forest_flag(c)
        return _done(c, kind, best[1], best[2], r, "dot", flags)
    return Placement(kind, None, None, 0, rule, "none")


def _place_in_order(c: StateCrop, order: list[str]) -> list[Placement]:
    anchors = list(c.anchors)
    provs = set(c.anchor_provs)
    out: list[Placement] = []
    for kind in order:
        pl = place_one(c, kind, anchors, provs)
        out.append(pl)
        if pl.x is not None:
            anchors.append((pl.x, pl.y))
            provs.add(pl.province)
    return out


def place_state(c: StateCrop, kinds) -> list[Placement]:
    """Place each released kind of one state in :data:`RELEASE_ORDER`; every placement joins the
    anchors the next one keeps clear of and takes its province out of the clean set. When a kind
    finds no site (an earlier, less picky kind took the only coastal free province, say), the order
    is retried with that kind first; the order that places the most wins, the default on a tie.
    Results come back in :data:`RELEASE_ORDER`."""
    order = sorted(kinds, key=RELEASE_ORDER.index)
    best = _place_in_order(c, order)
    for failed in [p.kind for p in best if p.x is None]:
        alt = _place_in_order(c, [failed] + [k for k in order if k != failed])
        if sum(p.x is not None for p in alt) > sum(p.x is not None for p in best):
            best = alt
    return sorted(best, key=lambda p: RELEASE_ORDER.index(p.kind))
