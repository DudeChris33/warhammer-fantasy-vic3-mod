"""The Immortal Empires border network as a face partition fitted to our land (#9018).

Pure functions: no paths, no sources, no RNG, no clock. ``mapgen/fit_ie_borders.py`` is the
CLI that feeds them real files; ``run_fixture.py`` (``_selfcheck_ie_network``) exercises them
on synthetic rasters.

The traced network is never handled as loose lines. Every region of it becomes a labelled
**face**, and every border is a **pair of adjacent faces**, stored once (a < b). Borders
cannot cross in a label partition, each one knows the two regions on its sides by
construction, and the ChaosRobie stages (``cells``, ``cr_partition``) apply unchanged.

**IE frame** (master px, 2880 x 3703, #9016's frame):

* :func:`faces`: land eroded by ``erode_px`` (``border_value=0``, so a line ending that close
  to a coast or the frame closes), lines dilated by ``dilate_px``, the core labelled
  4-connected and filled back over IE land by :func:`scope.watershed_fill` (geodesic, first
  off the lines so no face grows across one, never across water). A land piece with no core
  (a small island) is a face of its own. The parameters are #9016's zone-snap rule, so faces
  and zones come from one truth.
* :func:`merge_untraced`: the erosion also cuts land necks narrower than about twice
  ``erode_px`` where nobody drew a line. Two faces whose contact has a traced line within
  ``dilate_px + 1`` along less than :data:`UNTRACED_FRAC` of it are one face (listed).
* :func:`merge_trace_slivers`: a face under :data:`TRACE_SLIVER_PX` with a land neighbour
  joins the one it shares most border with (listed). Islands never merge.
* :func:`order_by_anchor`: ids follow the anchor order (y, then x); the anchor is the max
  distance-to-edge pixel, ties lowest y then x (``cr_partition.provenance``'s rule); the key
  is ``ie_<x>_<y>``. Same inputs, same ids.

**Canvas** (8192 x 3616):

* :func:`zone_source`: zone z's faces, plus **shields** (unmapped land within ``shield_px``
  of them, under its own ids, and the IE frame edge, under :data:`FRAME`), padded.
* :func:`invert_by_lattice`: #9016's forward thin-plate, sampled on a lattice every
  ``step`` IE px, inverted piecewise-affinely over the lattice's own triangles, so the faces
  sit on the same map as #9016's lines (a separately fitted inverse would not). A lattice
  triangle that flips orientation over own faces skips the zone.
* :func:`combine` (painter's order: shields, then own faces by the seam priority, an own face
  always beating a shield), the clip to our land and the fragment prune
  (:func:`prune_fragments`), :func:`fill_land` (geodesic fill from own faces and shields over
  our land within :data:`FILL_REACH_PX` of the warped IE land, near islets to the nearest
  face; shields then dropped), the floor (:func:`floor_merge`) and :func:`snap`
  (``cr_partition.snap_to_features`` per zone and land component, seams never snapped).
  :func:`fit_ie`, :func:`fit_canvas` and :func:`border_table` chain the stages.
* :func:`paint_guide`: the ``.ora`` guide layer, exact colours on our land only.

Validation (:func:`pair_set`, :func:`adjacency_diff`, :func:`coast_pairs`,
:func:`multi_piece`) lists every changed neighbour with the stage where it last diverged from
the IE adjacency.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy import ndimage as nd

from worldgen import cells, cr_partition, scope

# ----------------------------------------------------------------------------- parameters
UNTRACED_FRAC = 0.5        # a contact traced along less than this share is an erosion cut
TRACE_SLIVER_PX = 300      # IE faces under this merge into their longest-border neighbour
OVERSIZE_X = 5.0           # a face over this many times its zone's median IE area is flagged
MIN_CONTACT_PX = 3         # a pair is adjacent with at least this many 4-neighbour contacts
SHIELD_PX = 32             # unmapped land / frame within this many IE px of a zone shields it
FRAME = 60000              # the warped IE frame edge (a shield id; never a face id)
LATTICE_STEP = 8           # IE px between lattice nodes of the inverse
CROP_MARGIN = 64           # canvas px around a zone's forward-mapped support
ROUNDTRIP_SAMPLE = 20000   # own-face px sampled for the lattice round trip
ROUNDTRIP_P99_MAX = 1.0    # IE px; a worse inverse fails the run
ISLAND_PX = 60             # an islet the IE map lacks joins the nearest face within this
ISLAND_MAX = 20000         # canvas px; a larger unreached piece is listed, never assigned
ISLAND_LIST_PX = 400       # unreached land listed only within this of a mapped face
FILL_REACH_PX = 80         # canvas px: the coast fill reaches this far past the warped IE land
PRUNE_FRACTION = 0.35      # cells.prune_slivers keeps pieces >= this share of the biggest
FLOOR_CANVAS_PX = 500      # a face left with less canvas land merges (merged_below_floor)
SNAP_PX = 16               # Naggaroth's accepted snap settings (cr_border_landmasses.json)
SNAP_FOLLOW = 0.5
HIGH_GROUND_M = 2000
UNCLOSED_MIN_PIECE = 30    # dangling-line pieces at least this long are counted separately

MAGENTA = (255, 0, 255)    # mapgen/ie_borders/combine.py MAGENTA / PAINT_THICK
RED = (255, 0, 0)          # mapgen/ie_borders/combine.py RED / PAINT_THIN
PAINT_THICK, PAINT_THIN = 2, 1


def params() -> dict:
    """Every module constant, for the run report."""
    return {k: v for k, v in sorted(globals().items()) if k.isupper() and isinstance(v, (int, float, tuple))}


def _disk(r: int) -> np.ndarray:
    y, x = np.ogrid[-r:r + 1, -r:r + 1]
    return x * x + y * y <= r * r


# ----------------------------------------------------------------------------- contacts

def contacts(labels: np.ndarray, wrap_x: bool = False) -> dict[tuple[int, int], tuple[int, np.ndarray]]:
    """Per unordered pair of adjacent nonzero labels (a < b): ``(edges, px)``.

    ``edges`` counts 4-neighbour contacts (``cells._neighbour_pairs``' measure); ``px`` holds
    the flat indices of the contact pixels on both sides, sorted and unique. Vectorised.
    """
    H, W = labels.shape
    keys, pa, pb = [], [], []
    K = int(labels.max()) + 1

    def add(a, b, dx, dy, wrap=False):
        m = (a != b) & (a > 0) & (b > 0)
        if not m.any():
            return
        ys, xs = np.nonzero(m)
        av, bv = a[m].astype(np.int64), b[m].astype(np.int64)
        keys.append(np.minimum(av, bv) * K + np.maximum(av, bv))
        if wrap:
            ia = ys.astype(np.int64) * W + (W - 1)
            ib = ys.astype(np.int64) * W
        else:
            ia = ys.astype(np.int64) * W + xs
            ib = (ys + dy).astype(np.int64) * W + xs + dx
        pa.append(ia)
        pb.append(ib)

    add(labels[:, :-1], labels[:, 1:], 1, 0)
    add(labels[:-1], labels[1:], 0, 1)
    if wrap_x:
        add(labels[:, -1:], labels[:, :1], 0, 0, wrap=True)
    if not keys:
        return {}
    k = np.concatenate(keys)
    a, b = np.concatenate(pa), np.concatenate(pb)
    o = np.argsort(k, kind="stable")
    k, a, b = k[o], a[o], b[o]
    uk, start, cnt = np.unique(k, return_index=True, return_counts=True)
    out = {}
    for key, s, c in zip(uk.tolist(), start.tolist(), cnt.tolist()):
        lo, hi = divmod(key, K)
        out[(int(lo), int(hi))] = (int(c), np.unique(np.concatenate([a[s:s + c], b[s:s + c]])))
    return out


def pair_set(labels: np.ndarray, wrap_x: bool = False, keep=None, min_contact: int = MIN_CONTACT_PX
             ) -> dict[tuple[int, int], int]:
    """``{(a, b): contacts}`` for pairs with at least ``min_contact``; ``keep`` (a set of ids)
    restricts both sides."""
    out = {}
    for (a, b), (n, _) in contacts(labels, wrap_x).items():
        if n >= min_contact and (keep is None or (a in keep and b in keep)):
            out[(a, b)] = n
    return out


def _coast_touch(px: np.ndarray, coast: np.ndarray) -> bool:
    return bool(coast.ravel()[px].any())


def coast_band(land: np.ndarray) -> np.ndarray:
    """Land px 4-adjacent to water, dilated by one, so the contact px of a border that runs into
    the coast hit it. Frame rows are never coast (``cr_partition._coast_px``)."""
    return nd.binary_dilation(cr_partition._coast_px(land)) & land


# ----------------------------------------------------------------------------- anchors / ids

def anchors(labels: np.ndarray) -> dict[int, tuple[int, int]]:
    """Per label: the max distance-to-edge px, ties lowest y then x (the ``provenance`` rule)."""
    out = {}
    for i, sl in enumerate(nd.find_objects(labels), start=1):
        if sl is None:
            continue
        m = labels[sl] == i
        d = nd.distance_transform_edt(np.pad(m, 1))[1:-1, 1:-1]
        top = np.argwhere(d == d.max())
        ay, ax = top[np.lexsort((top[:, 1], top[:, 0]))[0]]
        out[i] = (int(ax + sl[1].start), int(ay + sl[0].start))
    return out


def order_by_anchor(labels: np.ndarray) -> tuple[np.ndarray, dict[int, tuple[int, int]]]:
    """Renumber so id order is anchor order (y, then x). Returns ``(labels, {id: (x, y)})``."""
    anc = anchors(labels)
    order = sorted(anc, key=lambda i: (anc[i][1], anc[i][0]))
    remap = np.zeros(int(labels.max()) + 1, dtype=np.int32)
    for new, old in enumerate(order, start=1):
        remap[old] = new
    return remap[labels], {new: anc[old] for new, old in enumerate(order, start=1)}


def key_of(xy: tuple[int, int]) -> str:
    return f"ie_{xy[0]}_{xy[1]}"


def restore_ids(new: np.ndarray, old: np.ndarray) -> np.ndarray:
    """Map each label of a renumbered raster back to the old id it overlaps most (ties to the
    lower id). Several new labels may map to one old id (a torn face keeps its id)."""
    n = int(new.max()) + 1
    m = (new > 0) & (old > 0)
    if not m.any():
        return np.zeros_like(new)
    k = new[m].astype(np.int64) * (int(old.max()) + 1) + old[m].astype(np.int64)
    uk, cnt = np.unique(k, return_counts=True)
    lo, ol = np.divmod(uk, int(old.max()) + 1)
    best = np.zeros(n, dtype=np.int64)
    bc = np.zeros(n, dtype=np.int64)
    for a, b, c in zip(lo.tolist(), ol.tolist(), cnt.tolist()):
        if c > bc[a]:           # uk is sorted, so the lower old id wins a tie
            bc[a], best[a] = c, b
    out = best[new]
    out[new == 0] = 0
    return out.astype(np.int32)


# ----------------------------------------------------------------------------- IE frame

def faces(lines: np.ndarray, land: np.ndarray, erode_px: int, dilate_px: int) -> np.ndarray:
    """Faces of a traced network over IE land (module doc). int32, 0 off land.

    The fill back runs twice: first over land off the dilated lines, so a face never grows
    across a traced line (not even inside the eroded coast band, where the cores stop short),
    then over all land, which gives out the line px and any piece the first pass missed."""
    band = nd.binary_dilation(lines, _disk(dilate_px))
    core = nd.binary_erosion(land, _disk(erode_px), border_value=0) & ~band
    lab, n = nd.label(core)
    out = np.zeros(land.shape, np.int32)
    if n:
        out = scope.watershed_fill(lab, land & ~band, wrap_x=False)
        out = scope.watershed_fill(out, land, wrap_x=False)
    rest = land & (out == 0)
    if rest.any():
        extra, k = nd.label(rest)
        out = np.where(rest, extra + out.max(), out)
    return cells.renumber(out)


def _traced_share(px: np.ndarray, near_line: np.ndarray) -> float:
    return float(near_line.ravel()[px].mean()) if len(px) else 0.0


def merge_untraced(labels: np.ndarray, lines: np.ndarray, dilate_px: int,
                   frac: float = UNTRACED_FRAC) -> tuple[np.ndarray, list[dict]]:
    """Merge face pairs the erosion cut at an untraced neck (module doc).

    Returns ``(labels, merges)``; each merge is ``{"at": [x, y], "contact_px", "traced_share"}``
    with ``at`` a contact pixel (the lowest flat index), so a caller can name the final face."""
    near = nd.distance_transform_edt(~lines) <= dilate_px + 1
    parent = np.arange(int(labels.max()) + 1)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    W = labels.shape[1]
    merges = []
    for (a, b), (n, px) in sorted(contacts(labels).items()):
        share = _traced_share(px, near)
        if share < frac:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)
            y, x = divmod(int(px[0]), W)
            merges.append({"at": [x, y], "contact_px": int(n), "traced_share": round(share, 2)})
    root = np.array([find(i) for i in range(len(parent))])
    return cells.renumber(root[labels]), merges


def merge_trace_slivers(regions: np.ndarray, floor_px: int = TRACE_SLIVER_PX
                        ) -> tuple[np.ndarray, list[dict]]:
    """Faces under ``floor_px`` with a land neighbour join the longest-border one; listed as
    ``{"at": anchor, "area_px"}``. Islands (no neighbour) never merge."""
    area = np.bincount(regions.ravel())
    small = [i for i in range(1, len(area)) if 0 < area[i] < floor_px]
    if not small:
        return regions, []
    anc = anchors(regions)
    merged = restore_ids(cells.merge_small(regions, floor_px, wrap_x=False), regions)
    gone = set(np.unique(regions).tolist()) - set(np.unique(merged).tolist())
    return merged, [{"at": list(anc[i]), "area_px": int(area[i])} for i in sorted(gone)]


def face_zone(regions: np.ndarray, zones: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per face id: the majority zone (ties to the lower zone) and its share."""
    n = int(regions.max()) + 1
    m = regions > 0
    cnt = np.zeros((n, int(zones.max()) + 1), np.int64)
    np.add.at(cnt, (regions[m], zones[m].astype(np.int64)), 1)
    maj = cnt.argmax(1)
    share = cnt.max(1) / np.maximum(cnt.sum(1), 1)
    return maj, share


def face_table_ie(regions: np.ndarray, zones: np.ndarray, anc: dict, provinces: np.ndarray | None = None,
                  mapped=(1, 2, 3, 4)) -> dict[int, dict]:
    """Per face: key, anchor, area, majority zone and share, province and class, flags."""
    maj, share = face_zone(regions, zones)
    area = np.bincount(regions.ravel(), minlength=len(maj))
    prov = None
    if provinces is not None:
        pm, _ = face_zone(regions, provinces)
        prov = pm
        per_prov = np.bincount(pm[1:], minlength=int(provinces.max()) + 1)
    med = {}
    for z in sorted(set(maj[1:].tolist())):
        a = area[1:][maj[1:] == z]
        med[z] = float(np.median(a)) if len(a) else 0.0
    out = {}
    for i in range(1, len(maj)):
        if area[i] == 0:
            continue
        z = int(maj[i])
        flags = []
        if share[i] < 1.0:
            flags.append("split_by_seam")
        if z in mapped and med.get(z) and area[i] > OVERSIZE_X * med[z]:
            flags.append("oversize")
        row = {"key": key_of(anc[i]), "anchor_ie": list(anc[i]), "ie_area_px": int(area[i]), "zone": z,
               "zone_share": round(float(share[i]), 3), "flags": flags}
        if prov is None:
            row["province"], row["class"] = None, "unclassed"
        else:
            p = int(prov[i])
            row["province"], row["class"] = p, ("province" if per_prov[p] == 1 else "region")
        out[i] = row
    return out


def pairs_ie(regions: np.ndarray, land: np.ndarray, provinces: np.ndarray | None = None) -> dict:
    """One row per adjacent face pair (contact >= :data:`MIN_CONTACT_PX`), stored once (a < b):
    ``contact_px``, ``province_class`` (thick iff a and b lie in different provinces; None
    without provinces), ``coast_contact`` and the contact px (flat indices)."""
    band = coast_band(land)
    pm = face_zone(regions, provinces)[0] if provinces is not None else None
    out = {}
    for (a, b), (n, px) in contacts(regions).items():
        if n < MIN_CONTACT_PX:
            continue
        cls = None if pm is None else ("thick" if pm[a] != pm[b] else "thin")
        out[(a, b)] = {"contact_px": n, "province_class": cls, "coast_contact": _coast_touch(px, band),
                       "px": px}
    return out


def unclosed_lines(labels: np.ndarray, lines: np.ndarray, land: np.ndarray, dilate_px: int,
                   min_piece: int = UNCLOSED_MIN_PIECE) -> dict:
    """Line px on land, off the coast, whose ``2 (dilate_px + 1) + 1`` window holds one face
    only: a traced line with the same face on both sides (it does not close). Pieces are
    8-connected."""
    w = 2 * (dilate_px + 1) + 1
    lab = np.where(land, labels, 0)
    mx = nd.maximum_filter(lab, size=w)
    mn = nd.minimum_filter(np.where(land, labels, np.iinfo(np.int32).max), size=w)
    off_coast = ~nd.binary_dilation(~land, iterations=dilate_px + 2)
    same = lines & land & off_coast & (mx == mn) & (mx > 0)
    pl, n = nd.label(same, structure=np.ones((3, 3)))
    sz = np.bincount(pl.ravel())[1:]
    return {"px": int(same.sum()), "pieces": int(n), f"pieces_ge_{min_piece}": int((sz >= min_piece).sum()),
            "mask": same}


def zone_source(regions: np.ndarray, fzone: np.ndarray, z: int, mapped=(1, 2, 3, 4),
                shield_px: int = SHIELD_PX) -> np.ndarray:
    """IE int32 raster padded by ``shield_px``: zone z's faces under their ids, unmapped land
    within ``shield_px`` of them under its own ids, padding within ``shield_px`` under
    :data:`FRAME`. Other mapped zones and water are 0."""
    s = shield_px
    rp = np.pad(regions, s)
    own = (rp > 0) & (fzone[rp] == z)
    out = np.where(own, rp, 0).astype(np.int32)
    if not own.any():
        return out
    near = nd.distance_transform_edt(~own) <= s
    unm = (rp > 0) & ~np.isin(fzone[rp], mapped)
    out[near & unm] = rp[near & unm]
    pad = np.ones(rp.shape, bool)
    pad[s:-s, s:-s] = False
    out[near & pad] = FRAME
    return out


# ----------------------------------------------------------------------------- canvas: inverse

@dataclass
class Inverse:
    """The lattice inverse of one zone's forward map over its canvas crop (module doc).

    ``tri_id`` gives, per crop pixel, the lattice triangle whose canvas image holds the pixel
    centre (-1 = none); ``affine[t]`` maps crop-local canvas coordinates to padded IE px."""

    box: tuple[int, int, int, int]  # canvas crop x0, y0, x1, y1 (x may run past the seam)
    tri_id: np.ndarray
    affine: np.ndarray             # (T, 2, 3)
    nodes: int
    flips_own: int
    flips_other: int
    roundtrip: dict = field(default_factory=dict)

    def to_source(self, qx, qy) -> tuple[np.ndarray, np.ndarray]:
        """Crop-local canvas coordinates (pixel i spans [i, i+1)) to padded IE px; NaN outside."""
        qx, qy = np.asarray(qx, np.float64), np.asarray(qy, np.float64)
        h, w = self.tri_id.shape
        ix, iy = np.floor(qx).astype(np.int64), np.floor(qy).astype(np.int64)
        ok = (ix >= 0) & (ix < w) & (iy >= 0) & (iy < h)
        t = np.full(qx.shape, -1, np.int64)
        t[ok] = self.tri_id[iy[ok], ix[ok]]
        sx = np.full(qx.shape, np.nan)
        sy = np.full(qx.shape, np.nan)
        k = t >= 0
        M = self.affine[t[k]]
        sx[k] = M[:, 0, 0] * qx[k] + M[:, 0, 1] * qy[k] + M[:, 0, 2]
        sy[k] = M[:, 1, 0] * qx[k] + M[:, 1, 1] * qy[k] + M[:, 1, 2]
        return sx, sy


def invert_by_lattice(to_canvas, support: np.ndarray, own: np.ndarray, pad: int, step: int = LATTICE_STEP,
                      margin: int = CROP_MARGIN, canvas_shape=(3616, 8192), sample: int = ROUNDTRIP_SAMPLE
                      ) -> Inverse:
    """Lattice nodes every ``step`` px within ``2 step`` of ``support`` (padded IE frame) are
    forward-mapped by ``to_canvas`` (IE px -> canvas px). Each complete lattice cell gives two
    triangles; their canvas images are rasterised over the zone's crop, each pixel taking the
    affine inverse of the triangle that holds its centre. The lattice's own triangulation is
    used, not a Delaunay of the mapped nodes: where a warp shears, a Delaunay of the images
    joins nodes that are not lattice neighbours (2,480 of 38,330 triangles on zone 1 at
    build). Reports lattice triangles whose image flips (over ``own`` px / elsewhere; flipped
    ones are not rasterised) and the forward-then-inverse round trip over ``own`` px."""
    Hp, Wp = support.shape
    CH, CW = canvas_shape
    near = nd.binary_dilation(support, iterations=2 * step) if support.any() else support
    gi, gj = np.mgrid[0:(Hp + step - 1) // step, 0:(Wp + step - 1) // step]
    keep = near[np.minimum(gi * step, Hp - 1), np.minimum(gj * step, Wp - 1)]
    lat = np.c_[gi[keep], gj[keep]]
    src = np.c_[lat[:, 1] * step, lat[:, 0] * step].astype(np.float64)       # padded x, y
    can = np.asarray(to_canvas(src - pad), dtype=np.float64).reshape(-1, 2) + 0.5   # pixel centres
    x0 = int(np.floor(can[:, 0].min())) - margin
    x1 = int(np.ceil(can[:, 0].max())) + margin
    y0 = max(0, int(np.floor(can[:, 1].min())) - margin)
    y1 = min(CH, int(np.ceil(can[:, 1].max())) + margin)
    if x1 - x0 > CW:
        x0, x1 = 0, CW
    loc = can - [x0, y0]
    node = -np.ones(gi.shape, np.int64)
    node[lat[:, 0], lat[:, 1]] = np.arange(len(lat))
    a, b, c, d = node[:-1, :-1], node[:-1, 1:], node[1:, :-1], node[1:, 1:]
    full = (a >= 0) & (b >= 0) & (c >= 0) & (d >= 0)
    ownp = own if own.shape == support.shape else np.pad(own, pad)
    cell_own = np.zeros(full.shape, bool)
    oi, oj = np.nonzero(ownp)
    cell_own[np.minimum(oi // step, full.shape[0] - 1), np.minimum(oj // step, full.shape[1] - 1)] = True
    tris, owns = [], []
    for A, B, C in ((a, b, c), (b, d, c)):
        tris.append(np.c_[A[full], B[full], C[full]])
        owns.append(cell_own[full])
    tris, owns = np.concatenate(tris), np.concatenate(owns)
    s0 = _orient(src[tris[:, 0]], src[tris[:, 1]], src[tris[:, 2]])
    s1 = _orient(loc[tris[:, 0]], loc[tris[:, 1]], loc[tris[:, 2]])
    flip = (s0 * s1) <= 0
    h, w = y1 - y0, x1 - x0
    affine = _affines(loc, src, tris)
    tri_id = _rasterise(loc, tris, ~flip, (h, w))
    inv = Inverse((x0, y0, x1, y1), tri_id, affine, int(len(lat)), int((flip & owns).sum()),
                  int((flip & ~owns).sum()))
    if len(oi):
        k = np.linspace(0, len(oi) - 1, min(sample, len(oi))).round().astype(np.int64)
        p = np.c_[oj[k], oi[k]].astype(np.float64)
        q = np.asarray(to_canvas(p - pad), dtype=np.float64).reshape(-1, 2) + 0.5 - [x0, y0]
        sx, sy = inv.to_source(q[:, 0], q[:, 1])
        e = np.hypot(sx - p[:, 0], sy - p[:, 1])
        fin = np.isfinite(e)
        e = e[fin]
        inv.roundtrip = ({"n": int(len(e)), "p50": round(float(np.median(e)), 3),
                          "p99": round(float(np.percentile(e, 99)), 3), "max": round(float(e.max()), 3),
                          "outside": int((~fin).sum())} if len(e) else {"n": 0, "outside": int(len(k))})
    return inv


def _affines(dst: np.ndarray, src: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """Per triangle, the affine (2, 3) taking its ``dst`` corners to its ``src`` corners."""
    D = np.concatenate([dst[tris], np.ones(tris.shape + (1,))], axis=2)      # (T, 3, 3)
    S = src[tris]                                                           # (T, 3, 2)
    det = np.linalg.det(D)
    ok = np.abs(det) > 1e-12
    out = np.zeros((len(tris), 2, 3))
    out[ok] = np.transpose(np.linalg.solve(D[ok], S[ok]), (0, 2, 1))
    return out


def _rasterise(pts: np.ndarray, tris: np.ndarray, use: np.ndarray, shape, chunk: int = 4096) -> np.ndarray:
    """Per pixel of ``shape``, the index of the (``use``) triangle holding its centre; -1 if none.
    A pixel centre on a shared edge goes to the later triangle (deterministic)."""
    h, w = shape
    out = np.full(shape, -1, np.int32)
    idx = np.nonzero(use)[0]
    P = pts[tris]                                                           # (T, 3, 2)
    for s in range(0, len(idx), chunk):
        t = idx[s:s + chunk]
        p = P[t]
        bx0 = np.clip(np.floor(p[:, :, 0].min(1) - 0.5).astype(np.int64), 0, w)
        bx1 = np.clip(np.ceil(p[:, :, 0].max(1) - 0.5).astype(np.int64) + 1, 0, w)
        by0 = np.clip(np.floor(p[:, :, 1].min(1) - 0.5).astype(np.int64), 0, h)
        by1 = np.clip(np.ceil(p[:, :, 1].max(1) - 0.5).astype(np.int64) + 1, 0, h)
        bw, bh = np.maximum(bx1 - bx0, 0), np.maximum(by1 - by0, 0)
        n = bw * bh
        if not n.sum():
            continue
        tt = np.repeat(np.arange(len(t)), n)
        off = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
        bwt = np.maximum(bw[tt], 1)
        px = bx0[tt] + off % bwt
        py = by0[tt] + off // bwt
        qx, qy = px + 0.5, py + 0.5
        A, B, C = p[tt, 0], p[tt, 1], p[tt, 2]
        d = (B[:, 1] - C[:, 1]) * (A[:, 0] - C[:, 0]) + (C[:, 0] - B[:, 0]) * (A[:, 1] - C[:, 1])
        d = np.where(d == 0, np.inf, d)
        l1 = ((B[:, 1] - C[:, 1]) * (qx - C[:, 0]) + (C[:, 0] - B[:, 0]) * (qy - C[:, 1])) / d
        l2 = ((C[:, 1] - A[:, 1]) * (qx - C[:, 0]) + (A[:, 0] - C[:, 0]) * (qy - C[:, 1])) / d
        l3 = 1 - l1 - l2
        eps = -1e-9
        inside = (l1 >= eps) & (l2 >= eps) & (l3 >= eps) & np.isfinite(d)
        out[py[inside], px[inside]] = t[tt[inside]]
    return out


def _orient(p, q, r) -> np.ndarray:
    return np.sign((q[:, 0] - p[:, 0]) * (r[:, 1] - p[:, 1]) - (q[:, 1] - p[:, 1]) * (r[:, 0] - p[:, 0]))


def warp_zone(inv: Inverse, src: np.ndarray) -> np.ndarray:
    """Nearest-sample the padded zone source through the inverse over the crop (int32)."""
    h, w = inv.tri_id.shape
    gy, gx = np.mgrid[0:h, 0:w]
    sx, sy = inv.to_source(gx + 0.5, gy + 0.5)
    ok = np.isfinite(sx)
    ix = np.rint(sx[ok]).astype(np.int64)
    iy = np.rint(sy[ok]).astype(np.int64)
    inb = (ix >= 0) & (ix < src.shape[1]) & (iy >= 0) & (iy < src.shape[0])
    vals = np.zeros(ix.shape, np.int32)
    vals[inb] = src[iy[inb], ix[inb]]
    out = np.zeros((h, w), np.int32)
    out[ok] = vals
    return out


def combine(warped: dict[int, tuple[np.ndarray, tuple[int, int]]], is_own, priority, shape
            ) -> tuple[np.ndarray, dict]:
    """Painter's order: every zone's shields, then own faces from the last priority to the
    first, so an own face always beats a shield and the first zone wins a seam. Returns
    ``(canvas, overlap_px_by_zone_pair)``. ``warped[z] = (crop, (x0, y0))``."""
    H, W = shape
    out = np.zeros(shape, np.int32)
    owner = np.zeros(shape, np.int8)
    order = [z for z in priority if z in warped] + sorted(z for z in warped if z not in priority)
    for z in order:
        crop, (x0, y0) = warped[z]
        cols = np.arange(x0, x0 + crop.shape[1]) % W
        sub = out[y0:y0 + crop.shape[0]][:, cols]
        sh = (crop > 0) & ~is_own(crop) & (sub == 0)
        sub[sh] = crop[sh]
        out[y0:y0 + crop.shape[0], :][:, cols] = sub
    overlap = {}
    for z in order[::-1]:
        crop, (x0, y0) = warped[z]
        cols = np.arange(x0, x0 + crop.shape[1]) % W
        sub = out[y0:y0 + crop.shape[0]][:, cols]
        ow = owner[y0:y0 + crop.shape[0]][:, cols]
        mine = (crop > 0) & is_own(crop)
        for z2 in np.unique(ow[mine & (ow > 0)]).tolist():
            k = f"{min(z, z2)}/{max(z, z2)}"
            overlap[k] = overlap.get(k, 0) + int((mine & (ow == z2)).sum())
        sub[mine] = crop[mine]
        ow[mine] = z
        out[y0:y0 + crop.shape[0], :][:, cols] = sub
        owner[y0:y0 + crop.shape[0], :][:, cols] = ow
    return out, dict(sorted(overlap.items()))


def fill_land(markers: np.ndarray, land: np.ndarray, is_own, reach_from: np.ndarray | None = None,
              reach_px: int = FILL_REACH_PX, island_px: int = ISLAND_PX, island_max: int = ISLAND_MAX,
              list_px: int = ISLAND_LIST_PX, wrap_x: bool = True) -> tuple[np.ndarray, dict]:
    """Fill our land geodesically from own faces and shields (never across water).

    The fill covers our land within ``reach_px`` of ``reach_from`` (the warped IE land,
    shields and frame included, before the clip): the strip where the IE coast falls short of
    ours. Land farther out is land the IE map does not draw (its frame or its land mask ends
    there); it stays out of the guide, and each such piece touching a face is listed as
    ``beyond_reach``. ``reach_px`` 0 fills without a limit. A whole land component no marker
    reaches is an island the IE map lacks: it joins the nearest own face within ``island_px``
    if no larger than ``island_max``, else it is listed as ``island_outside`` (when within
    ``list_px`` of an own face). Shield ids are kept (see :func:`drop_shields`). Returns
    ``(labels, report)``; the report's ``reach`` is the bool mask the fill covered."""
    mk = np.where(land, markers, 0)
    reach = land.copy()
    if reach_px > 0 and reach_from is not None:
        reach = land & (_edt_wrap(~reach_from, wrap_x) <= reach_px)
    mk[~reach] = 0
    out = scope.watershed_fill(mk, reach, wrap_x=wrap_x) if mk.any() else np.zeros(land.shape, np.int32)
    rep = {"islets_assigned": [], "island_outside": [], "beyond_reach": [], "reach": reach}
    own = (out > 0) & is_own(out)
    if not own.any():
        return out, rep
    comp = cells.components(land.astype(np.int8), wrap_x)
    comp[~land] = 0
    got = np.unique(comp[out > 0])
    got = got[got > 0]
    left = land & (out == 0) & np.isin(comp, got)
    if left.any():
        touch = nd.binary_dilation(own) & left
        lab, _ = nd.label(left)
        objs = nd.find_objects(lab)
        for i in np.unique(lab[touch]).tolist():
            if i == 0:
                continue
            sl = objs[i - 1]
            m = lab[sl] == i
            ys, xs = np.nonzero(m)
            rep["beyond_reach"].append({"at": [int(xs[0] + sl[1].start), int(ys[0] + sl[0].start)],
                                        "area_px": int(m.sum())})
    isl = land & ~np.isin(comp, got)
    if isl.any():
        dist, (iy, ix) = nd.distance_transform_edt(~own, return_indices=True)
        objs = nd.find_objects(comp)
        for c in np.unique(comp[isl]).tolist():
            sl = objs[c - 1]
            m = comp[sl] == c
            d = dist[sl][m]
            j = int(np.argmin(d))
            if d[j] > list_px:
                continue
            ys, xs = np.nonzero(m)
            at = [int(xs[j] + sl[1].start), int(ys[j] + sl[0].start)]
            area = int(m.sum())
            if d[j] <= island_px and area <= island_max:
                to = int(out[iy[at[1], at[0]], ix[at[1], at[0]]])
                o = out[sl]
                o[m] = to
                rep["islets_assigned"].append({"at": at, "area_px": area, "to": to, "dist_px": round(float(d[j]), 1)})
            else:
                rep["island_outside"].append({"at": at, "area_px": area, "dist_px": round(float(d[j]), 1)})
    return out, rep


def _edt_wrap(m: np.ndarray, wrap_x: bool, pad: int = 512) -> np.ndarray:
    if not wrap_x:
        return nd.distance_transform_edt(m)
    pad = min(pad, m.shape[1])
    return cells._unpad_x(nd.distance_transform_edt(cells._pad_x(m, pad)), pad)


def drop_shields(labels: np.ndarray, is_own) -> np.ndarray:
    out = labels.copy()
    out[(out > 0) & ~is_own(out)] = 0
    return out


def unassigned_in_components(labels: np.ndarray, within: np.ndarray, is_own, wrap_x: bool = True) -> int:
    """Px of ``within`` (the filled land) with no id, in a piece of it that holds an own face
    (0 = the fill is whole)."""
    comp = cells.components(within.astype(np.int8), wrap_x)
    comp[~within] = 0
    have = np.unique(comp[(labels > 0) & is_own(labels)])
    inside = np.isin(comp, have[have > 0])
    return int((inside & (labels == 0)).sum())


def prune_fragments(labels: np.ndarray, wrap_x: bool = True, frac: float = PRUNE_FRACTION) -> np.ndarray:
    """``cells.prune_slivers`` then ``restore_ids``: a face keeps the pieces of at least ``frac``
    of its biggest one (run on the clipped warp, before the fill refills what it dropped)."""
    return restore_ids(cells.prune_slivers(labels, wrap_x, frac), labels)


def floor_merge(labels: np.ndarray, floor_px: int = FLOOR_CANVAS_PX, wrap_x: bool = True
                ) -> tuple[np.ndarray, list[int]]:
    """A face under ``floor_px`` with a neighbour joins the longest-border one (``cells.merge_small``
    and ``restore_ids``); returns the merged ids. Islands never merge."""
    area = np.bincount(labels.ravel())
    if not any(0 < area[i] < floor_px for i in range(1, len(area))):
        return labels, []
    m = restore_ids(cells.merge_small(labels, floor_px, wrap_x), labels)
    gone = sorted(set(np.unique(labels).tolist()) - set(np.unique(m).tolist()) - {0})
    return m, gone


def multi_piece(labels: np.ndarray, land: np.ndarray, wrap_x: bool = True) -> list[int]:
    """Faces with more than one 4-connected piece on one land component (a real tear; an
    islet given to a face by the island rule is a separate land component and not counted)."""
    comp = cells.components(land.astype(np.int8), wrap_x)
    comp[~land] = 0
    pieces = cells.components(labels, wrap_x)
    pieces[labels == 0] = 0
    m = pieces > 0
    pid, first = np.unique(pieces[m], return_index=True)
    lab, cmp_ = labels[m][first].astype(np.int64), comp[m][first].astype(np.int64)
    k = lab * (int(comp.max()) + 1) + cmp_
    uk, cnt = np.unique(k, return_counts=True)
    return sorted({int(v // (int(comp.max()) + 1)) for v, c in zip(uk.tolist(), cnt.tolist()) if c > 1})


# ----------------------------------------------------------------------------- snap

def snap(labels: np.ndarray, zone_ids: set[int], features: np.ndarray, river: np.ndarray,
         snap_px: int = SNAP_PX, follow: float = SNAP_FOLLOW) -> tuple[np.ndarray, dict]:
    """``cr_partition.snap_to_features`` per land component of one zone's faces (other zones
    masked out, so a seam pair is never snapped). ``river`` marks the river part of
    ``features`` so a snapped pair is typed ``river`` or ``mountain``. Crop-local arrays."""
    out = labels.copy()
    scope_m = (labels > 0) & np.isin(labels, list(zone_ids))
    comp, n = nd.label(scope_m)
    rep = {"snapped": [], "not_followed": 0, "not_splitting": 0, "overlap_skipped": 0, "kind": {}}
    rdist = nd.distance_transform_edt(~river) if river.any() else None
    for i, sl in enumerate(nd.find_objects(comp), start=1):
        if sl is None:
            continue
        sc = comp[sl] == i
        sub = np.where(sc, labels[sl], 0)
        if len(np.unique(sub)) < 3 or not features[sl][sc].any():
            continue
        new, r = cr_partition.snap_to_features(sub, sc, features[sl] & sc, snap_px, follow)
        o = out[sl]
        o[sc] = new[sc]
        out[sl] = o
        rep["not_followed"] += len(r["not_followed"])
        rep["not_splitting"] += len(r["not_splitting"])
        rep["overlap_skipped"] += len(r["overlap_skipped"])
        for a, b, f in r["snapped"]:
            rep["snapped"].append([int(a), int(b), f])
    if rep["snapped"]:
        con = contacts(out)
        W = labels.shape[1]
        for a, b, _ in rep["snapped"]:
            px = con.get((a, b), (0, np.zeros(0, np.int64)))[1]
            if not len(px):
                rep["kind"][f"{a}/{b}"] = "mountain"
                continue
            on_river = rdist is not None and float((rdist.ravel()[px] <= snap_px).mean()) >= 0.5
            rep["kind"][f"{a}/{b}"] = "river" if on_river else "mountain"
    return out, rep


# ----------------------------------------------------------------------------- validation

STAGES = ("combine", "clip", "prune", "fill", "floor", "snap")
CAUSE = {"clip": "offshore", "fill": "coast_fill", "prune": "fragment", "floor": "merged_below_floor",
         "snap": "snap"}


def adjacency_diff(ie_pairs: set, stages: dict[str, set], zone_of) -> dict[tuple[int, int], str]:
    """Every pair gained or lost against the IE set, with the first stage that changed it:
    ``new:<cause>`` / ``lost:<cause>``; ``combine`` is ``seam`` across zones, else ``warp``."""
    names = [st for st in STAGES if st in stages]
    out = {}
    for p in sorted(set(ie_pairs).union(*[stages[s] for s in names])):
        want = p in ie_pairs
        start = None
        for st in names:
            div = (p in stages[st]) != want
            if div and start is None:
                start = st
            elif not div:
                start = None
        if start is None:
            continue
        if start == "combine":
            cause = "seam" if zone_of(p[0]) != zone_of(p[1]) else "warp"
        else:
            cause = CAUSE[start]
        out[p] = ("lost:" if want else "new:") + cause
    return out


def coast_pairs(labels: np.ndarray, land: np.ndarray, keep: set, wrap_x: bool = False) -> set:
    band = coast_band(land)
    return {p for p, (n, px) in contacts(labels, wrap_x).items()
            if n >= MIN_CONTACT_PX and p[0] in keep and p[1] in keep and _coast_touch(px, band)}


# ----------------------------------------------------------------------------- guide layer

def guide_lines(labels: np.ndarray, land: np.ndarray, is_own=None, wrap_x: bool = True
                ) -> dict[tuple[int, int], np.ndarray]:
    """1 px contact lines between two nonzero land labels, at least one of them an own face
    (``is_own``; None = any): ``{(a, b): flat px}`` with the line on the right/lower pixel.
    A caller keeps a shield's id where it wants the zone edge drawn; land left at 0 (past the
    reach, past the frame) gets no line, since its edge is no border."""
    H, W = labels.shape
    lab = np.where(land, labels, -1)
    K = int(labels.max()) + 1
    out: dict = {}
    parts = [(lab[:, :-1], lab[:, 1:], 1, 0, False), (lab[:-1], lab[1:], 0, 1, False)]
    if wrap_x:
        parts.append((lab[:, -1:], lab[:, :1], 0, 0, True))
    for a, b, dx, dy, wrap in parts:
        m = (a != b) & (a > 0) & (b > 0)
        if is_own is not None:
            m &= is_own(np.maximum(a, 0)) | is_own(np.maximum(b, 0))
        ys, xs = np.nonzero(m)
        lo, hi = np.minimum(a[m], b[m]), np.maximum(a[m], b[m])
        key = lo.astype(np.int64) * K + hi
        px = ys.astype(np.int64) * W + (0 if wrap else xs + dx) + (0 if wrap else dy * W)
        o = np.argsort(key, kind="stable")
        key, px = key[o], px[o]
        uk, st = np.unique(key, return_index=True)
        ends = list(st[1:]) + [len(key)]
        for k, s0, e in zip(uk.tolist(), st.tolist(), ends):
            pr = (int(k // K), int(k % K))
            out[pr] = np.concatenate([out[pr], px[s0:e]]) if pr in out else px[s0:e]
    return out


def paint_guide(labels: np.ndarray, land: np.ndarray, pair_class: dict | None = None, is_own=None,
                wrap_x: bool = True) -> np.ndarray:
    """RGBA guide layer: thin borders dilated by disk(1) in red, then thick ones by disk(2) in
    magenta (the tracer's ``PAINT_THIN``/``PAINT_THICK``); an unclassed border is drawn thin
    in magenta. Exact RGB at alpha 255 on our land only, transparent elsewhere."""
    pair_class = pair_class or {}
    H, W = labels.shape
    thin = np.zeros(H * W, bool)
    thick = np.zeros(H * W, bool)
    uncl = np.zeros(H * W, bool)
    for p, px in guide_lines(labels, land, is_own, wrap_x).items():
        c = pair_class.get(p)
        (thick if c == "thick" else thin if c == "thin" else uncl)[px] = True
    out = np.zeros((H, W, 4), np.uint8)
    for m, r, col in ((thin, PAINT_THIN, RED), (uncl, PAINT_THIN, MAGENTA), (thick, PAINT_THICK, MAGENTA)):
        if m.any():
            d = _dilate_wrap(m.reshape(H, W), r, wrap_x) & land
            out[d] = col + (255,)
    return out


def _dilate_wrap(m: np.ndarray, r: int, wrap_x: bool) -> np.ndarray:
    pad = r + 1 if wrap_x else 0
    mm = cells._pad_x(m, pad) if pad else m
    d = nd.binary_dilation(mm, _disk(r))
    return cells._unpad_x(d, pad) if pad else d


# ----------------------------------------------------------------------------- pipeline

def _noop(msg: str) -> None:
    pass


def fit_ie(thick: np.ndarray, land: np.ndarray, zones: np.ndarray, erode_px: int, dilate_px: int,
           thin: np.ndarray | None = None, mapped=(1, 2, 3, 4), log=_noop) -> dict:
    """The IE-frame stages: faces of ``thick | thin``, the untraced and sliver merges, anchor
    ids, the face table and the pair rows. With ``thin`` the provinces are the faces of
    ``thick`` alone and every pair gets its class; without it (a one-colour network) there are
    no provinces and every face is ``unclassed``."""
    lines = thick | thin if thin is not None else thick
    raw = faces(lines, land, erode_px, dilate_px)
    closure_raw = unclosed_lines(raw, lines, land, dilate_px)
    log(f"IE faces: {int(raw.max())} raw (erode {erode_px}, dilate {dilate_px}); unclosed line px "
        f"{closure_raw['px']:,} in {closure_raw['pieces']} pieces")
    reg, untraced = merge_untraced(raw, lines, dilate_px)
    reg, slivers = merge_trace_slivers(reg)
    reg, anc = order_by_anchor(reg)
    closure = unclosed_lines(reg, lines, land, dilate_px)
    prov = None
    if thin is not None:
        prov, _ = merge_untraced(faces(thick, land, erode_px, dilate_px), thick, dilate_px)
    log(f"  {len(untraced)} untraced merges, {len(slivers)} trace slivers -> {int(reg.max())} faces")
    table = face_table_ie(reg, zones, anc, prov, mapped)
    for lst, flag in ((untraced, "untraced"), (slivers, "trace_sliver")):
        for m in lst:
            m["face"] = int(reg[m["at"][1], m["at"][0]])
            table[m["face"]]["flags"].append(flag)
    for row in table.values():
        row["flags"] = sorted(set(row["flags"]))
    fz, _ = face_zone(reg, zones)
    return {"reg": reg, "anc": anc, "table": table, "untraced": untraced, "slivers": slivers,
            "closure_raw": closure_raw, "closure": closure, "fz": fz, "provinces": prov,
            "pairs": pairs_ie(reg, land, prov)}


def _paste(canvas: np.ndarray, crop: np.ndarray, x0: int, y0: int) -> None:
    cols = np.arange(x0, x0 + crop.shape[1]) % canvas.shape[1]
    canvas[y0:y0 + crop.shape[0], :][:, cols] = crop


def fit_canvas(reg: np.ndarray, fz: np.ndarray, to_canvas: dict, priority, land: np.ndarray,
               features: np.ndarray, river: np.ndarray, mapped=(1, 2, 3, 4), shield_px: int = SHIELD_PX,
               step: int = LATTICE_STEP, wrap_x: bool = True, log=_noop, floor_px: int = FLOOR_CANVAS_PX) -> dict:
    """The canvas stages (module doc): per zone the shielded source, the lattice inverse and the
    warp; then combine, clip, prune, fill, the shield drop, the floor and the snap, recording
    the own-pair set after each stage. ``to_canvas[z]`` maps (N, 2) IE px to canvas px;
    ``features``/``river`` are full-canvas bool masks (``river`` types a snapped pair)."""
    H, W = land.shape
    warped, invs, zrep, skipped = {}, {}, {}, {}
    for z in mapped:
        own_ids = [int(i) for i in np.nonzero(fz == z)[0] if i > 0]
        if z not in to_canvas or not own_ids:
            skipped[z] = "no warp" if z not in to_canvas else "no faces"
            continue
        src = zone_source(reg, fz, z, mapped, shield_px)
        own = (src > 0) & (src != FRAME) & (fz[np.minimum(src, len(fz) - 1)] == z)
        inv = invert_by_lattice(to_canvas[z], src > 0, own, shield_px, step=step, canvas_shape=(H, W))
        zrep[z] = {"faces": len(own_ids), "lattice_nodes": inv.nodes, "box": list(inv.box),
                   "flips_over_own_faces": inv.flips_own, "flips_elsewhere": inv.flips_other,
                   "roundtrip_ie_px": inv.roundtrip}
        if inv.flips_own:
            skipped[z] = f"{inv.flips_own} lattice triangles flip over its faces"
        elif inv.roundtrip.get("p99", 1e9) > ROUNDTRIP_P99_MAX:
            skipped[z] = f"round trip p99 {inv.roundtrip.get('p99')} IE px > {ROUNDTRIP_P99_MAX}"
        if z in skipped:
            log(f"  zone {z}: SKIPPED ({skipped[z]})")
            continue
        warped[z] = (warp_zone(inv, src), (inv.box[0], inv.box[1]))
        invs[z] = inv
        log(f"  zone {z}: {len(own_ids)} faces, {inv.nodes:,} lattice nodes, crop {inv.box}, "
            f"flips own/other {inv.flips_own}/{inv.flips_other}, round trip {inv.roundtrip}")
    live = [z for z in mapped if z in warped]
    own_lut = np.zeros(FRAME + 1, bool)
    for i in range(1, len(fz)):
        own_lut[i] = int(fz[i]) in live
    is_own = lambda a: own_lut[np.clip(a, 0, FRAME)]  # noqa: E731
    keep = {i for i in range(1, len(fz)) if own_lut[i]}

    stages = {}
    combined, overlap = combine(warped, is_own, priority, (H, W))
    stages["combine"] = set(pair_set(combined, wrap_x, keep))
    clip = np.where(land, combined, 0)
    stages["clip"] = set(pair_set(clip, wrap_x, keep))
    pruned = prune_fragments(clip, wrap_x)
    stages["prune"] = set(pair_set(pruned, wrap_x, keep))
    log(f"combine/clip/prune: own pairs {len(stages['combine'])}/{len(stages['clip'])}/{len(stages['prune'])}")
    filled, fill_rep = fill_land(pruned, land, is_own, reach_from=combined > 0, wrap_x=wrap_x)
    reach = fill_rep.pop("reach")
    stages["fill"] = set(pair_set(filled, wrap_x, keep))
    fill_pairs_all = pair_set(filled, wrap_x)
    unassigned = unassigned_in_components(filled, reach, is_own, wrap_x)
    shield_land = land & (filled > 0) & ~is_own(filled)
    log(f"fill: {len(fill_rep['islets_assigned'])} islets assigned, {len(fill_rep['island_outside'])} listed "
        f"outside, {len(fill_rep['beyond_reach'])} pieces beyond reach "
        f"({sum(b['area_px'] for b in fill_rep['beyond_reach']):,} px); unassigned land in guided components "
        f"{unassigned}")
    floored, below = floor_merge(drop_shields(filled, is_own), floor_px, wrap_x)
    stages["floor"] = set(pair_set(floored, wrap_x, keep))
    log(f"floor: {len(below)} faces under {floor_px} px merged")

    final = floored.copy()
    snap_rep = {}
    for z in live:
        box = invs[z].box
        lab = cr_partition.crop_box(final, box, wrap=True).copy()
        land_c = cr_partition.crop_box(land, box, wrap=True)
        feat = cr_partition.crop_box(features, box, wrap=True) & land_c
        riv = cr_partition.crop_box(river, box, wrap=True) & land_c
        ids = {i for i in keep if int(fz[i]) == z}
        new, rep = snap(lab, ids, feat, riv)
        moved = new != lab
        rep["feature_px"] = int(feat.sum())
        rep["moved_px"] = int(moved.sum())
        per_face = {}
        for i in sorted(ids):
            m = (lab == i) | (new == i)
            a = int(m.sum())
            mv = int((moved & m).sum()) if a else 0
            if mv:
                per_face[i] = round(mv / a, 4)
        rep["moved_share_by_face"] = per_face
        rep["pair_moved"] = {}
        for a, b, _ in rep["snapped"]:
            ab = moved & np.isin(lab, (a, b)) & np.isin(new, (a, b))
            area = int(np.isin(lab, (a, b)).sum())
            rep["pair_moved"][(a, b)] = round(int(ab.sum()) / max(area, 1), 4)
        _paste(final, new, box[0], box[1])
        snap_rep[z] = rep
        log(f"  snap zone {z}: {len(rep['snapped'])} pairs snapped, {rep['feature_px']:,} feature px, "
            f"{rep['moved_px']:,} px moved")
    stages["snap"] = set(pair_set(final, wrap_x, keep))
    # the guide keeps each shield's id (an unmapped IE face) so a zone edge is drawn; the frame
    # shield and land past the reach stay 0 and get no line
    guide = final.copy()
    sh = shield_land & (final == 0) & (filled != FRAME)
    guide[sh] = filled[sh]
    return dict(final=final, guide=guide, filled=filled, shield_land=shield_land, stages=stages,
                overlap=overlap, fill_rep=fill_rep, unassigned=unassigned, below=below, snap_rep=snap_rep,
                zrep=zrep, skipped=skipped, live=live, keep=keep, is_own=is_own, invs=invs,
                fill_pairs_all=fill_pairs_all, multi_piece=multi_piece(final, land, wrap_x))


def border_table(ie: dict, C: dict, land: np.ndarray, hulls: dict, wrap_x: bool = True):
    """One row per face pair (a < b) with at least one mapped face: the IE pairs, the canvas
    pairs and the zone edges. ``hulls[z]`` tells whether (N, 2) IE px lie inside zone z's pair
    coverage. Returns ``(rows, adjacency_changes, coast_order)``."""
    reg, table, fz, ie_pairs = ie["reg"], ie["table"], ie["fz"], ie["pairs"]
    keep, final = C["keep"], C["final"]
    zone_of = lambda i: int(fz[i])  # noqa: E731
    ie_set = {p for p in ie_pairs if p[0] in keep and p[1] in keep}
    diff = adjacency_diff(ie_set, C["stages"], zone_of)
    can_con = contacts(final, wrap_x)
    band = coast_band(land)
    final_set = C["stages"]["snap"]
    kind, moved = {}, {}
    for rep in C["snap_rep"].values():
        for k, v in rep["kind"].items():
            a, b = (int(t) for t in k.split("/"))
            kind[(a, b)] = v
        moved.update(rep["pair_moved"])
    ie_coast = {p for p in ie_set if ie_pairs[p]["coast_contact"]}
    can_coast = coast_pairs(final, land, keep, wrap_x)
    Wie = reg.shape[1]

    def extrapolated(p) -> bool:
        px = ie_pairs[p]["px"] if p in ie_pairs else None
        if px is None or not len(px):
            return False
        xy = np.c_[px % Wie, px // Wie].astype(np.float64)
        return any(zone_of(i) in hulls and (~hulls[zone_of(i)](xy)).mean() >= 0.5 for i in p)

    untraced_faces = {i for i, r in table.items() if "untraced" in r["flags"]}
    zone_edge = {p for p in ie_pairs if (p[0] in keep) != (p[1] in keep) and
                 not (p[0] in keep and zone_of(p[1]) in mapped_skipped(C)) and
                 not (p[1] in keep and zone_of(p[0]) in mapped_skipped(C))}
    rows = []
    for p in sorted(ie_set | final_set | zone_edge):
        a, b = p
        ze = p in zone_edge
        if ze:
            adj = "kept" if p in C["fill_pairs_all"] else "lost:zone_edge"
        else:
            adj = diff.get(p, "kept")
        if p in can_con and not ze:
            cc = _coast_touch(can_con[p][1], band)
        else:
            cc = ie_pairs[p]["coast_contact"] if p in ie_pairs else None
        flags = []
        if extrapolated(p):
            flags.append("extrapolated")
        if not ze and zone_of(a) != zone_of(b):
            flags.append("seam")
        if ze:
            flags.append("zone_edge")
        if a in untraced_faces or b in untraced_faces:
            flags.append("untraced")
        rows.append({"a": a, "b": b, "a_key": table[a]["key"], "b_key": table[b]["key"],
                     "zone_a": zone_of(a), "zone_b": zone_of(b),
                     "province_class": ie_pairs[p]["province_class"] if p in ie_pairs else None,
                     "coast_contact": cc, "kind": kind.get(p) or ("coastal" if cc else "none"),
                     "snap_share_moved": moved.get(p, 0.0), "adjacency": adj, "flags": flags,
                     "contact_px_ie": ie_pairs[p]["contact_px"] if p in ie_pairs else 0,
                     "contact_px_canvas": can_con[p][0] if (p in can_con and not ze) else 0})
    coast = {"ie_only": sorted(ie_coast - can_coast), "canvas_only": sorted(can_coast - ie_coast),
             "ie": len(ie_coast), "canvas": len(can_coast)}
    return rows, diff, coast


def mapped_skipped(C: dict) -> set:
    return set(C["skipped"])
