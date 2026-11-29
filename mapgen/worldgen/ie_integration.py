"""The fitted IE border network beside the borders Chris drew (#12159).

Pure functions: no paths, no sources, no RNG, no clock. ``mapgen/integrate_ie_borders.py`` is
the CLI that feeds them real files; ``run_fixture.py`` (``_selfcheck_ie_integration``)
exercises them on synthetic rasters.

* :func:`drawn_zone`: Chris's drawn land, by the generator's own rule (a region is drawn when
  most of its px lie on the drawn mask).
* :func:`agreement`: how close one line set lies to another inside a region, each number
  beside the same number for the line set shifted by ``shift_px`` (a bare share misleads:
  dense lines agree with anything).
* :func:`split_guide`: the IE faces on undrawn land, cut into connected pieces; a piece that
  touches drawn land and is too thin or too small to stand (the strip between a network line
  and Chris's border, where the two disagree) joins the undrawn neighbour piece it shares
  most border with, or is dropped when it has none. Pieces off the seam never change.
* :func:`roundtrip`: every drawn region of the generator's region stage keeps its shape after
  the undrawn-land layer is added to the borders.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage as nd

from worldgen import cells
from worldgen import ie_network as ien
from worldgen import ie_projection as iep

TOL_PX = 16             # a line within this many px of the other set agrees with it
SHIFT_PX = 100          # the baseline: the same numbers for the line set moved this far
COAST_PX = 4            # Chris's border px nearer the sea than this are coast trace, not border
SEAM_THIN_PX = 24       # a seam piece whose inscribed radius is under this is shared out
SEAM_ALONG_SHARE = 0.5  # a thin seam piece runs along drawn land: drawn contacts >= this x undrawn ones
SEAM_SLIVER_PX = 4      # the opening radius that finds a seam piece's slivers along drawn land
ROUNDTRIP_TOL_PX = 60   # px a drawn region may lose or gain in the round trip
OVER_DRAWN_RGB = (255, 128, 0)   # the over-drawn-land layer's colour (the guide stays magenta)


def params() -> dict:
    """Every module constant, for the run report."""
    return {k: v for k, v in sorted(globals().items()) if k.isupper() and isinstance(v, (int, float, tuple))}


def drawn_zone(reg: np.ndarray, dmask: np.ndarray, land: np.ndarray) -> np.ndarray:
    """Land in a drawn region: one whose drawn px outnumber its other px, on the full canvas.

    The authority is the province stage's own test, ``land_provinces.py:1161-1167``
    (``is_drawn[1:] = drawn_area[1:] * 2 > areas[1:]``); ``reg`` and ``dmask`` are
    ``propose_cr_borders.existing_regions``' outputs (the generator's region stage and its
    drawn mask, ``in_scope_additions`` included)."""
    r = np.where(land, reg, 0)
    n = int(r.max()) + 1
    areas = np.bincount(r.ravel(), minlength=n)
    drawn_area = np.bincount(r[dmask & land].ravel(), minlength=n)
    is_drawn = drawn_area * 2 > areas
    is_drawn[0] = False
    return is_drawn[r] & land


def _xy(mask: np.ndarray) -> np.ndarray:
    ys, xs = np.nonzero(mask)
    return np.c_[xs, ys].astype(np.int64)


def agreement(a_mask: np.ndarray, b_mask: np.ndarray, region: np.ndarray, tol_px: int = TOL_PX,
              shift_px: int = SHIFT_PX) -> dict:
    """Line set ``a`` against line set ``b``, over the ``a`` px inside ``region``.

    ``iep.known_answer_stats`` (median and p90 distance from each ``a`` px to the nearest ``b``
    px, beside the same for ``a`` shifted by +-``shift_px`` in x and in y), plus ``within``, the
    share of ``a`` px within ``tol_px`` of ``b``, and ``baseline_within``, the median of that
    share over the four shifted copies. A shifted px that leaves the raster or ``region`` is
    not counted. Without ``b`` px the stats carry their own ``count: 0`` flags."""
    out = iep.known_answer_stats(b_mask, region, _xy(a_mask), shift_px)
    if not out.get("count"):
        return out
    edt = nd.distance_transform_edt(~b_mask)
    H, W = region.shape
    xy = _xy(a_mask)

    def share(dx, dy):
        p = xy + [dx, dy]
        ok = (p[:, 0] >= 0) & (p[:, 0] < W) & (p[:, 1] >= 0) & (p[:, 1] < H)
        p = p[ok]
        p = p[region[p[:, 1], p[:, 0]]]
        return float((edt[p[:, 1], p[:, 0]] <= tol_px).mean()) if len(p) else None

    base = [s for s in (share(shift_px, 0), share(-shift_px, 0), share(0, shift_px), share(0, -shift_px))
            if s is not None]
    out["within"] = round(share(0, 0), 3)
    out["baseline_within"] = round(float(np.median(base)), 3) if base else None
    out["tol_px"] = int(tol_px)
    return out


def _touching(m: np.ndarray, wrap_x: bool) -> np.ndarray:
    """Px 4-adjacent to ``m`` (``m`` itself included), wrap-aware."""
    cross = nd.generate_binary_structure(2, 1)
    if not wrap_x:
        return nd.binary_dilation(m, cross)
    return cells._unpad_x(nd.binary_dilation(cells._pad_x(m, 1), cross), 1)


def _radius(sub: np.ndarray) -> float:
    """Inscribed radius of a mask: its max distance to the nearest px outside it."""
    p = np.pad(sub, 1)
    return float(nd.distance_transform_edt(p).max())


def _edges(m: np.ndarray, o: np.ndarray) -> int:
    """4-neighbour edges between a px of ``m`` and a px of ``o`` (no wrap: a box)."""
    return int((m[:, :-1] & o[:, 1:]).sum() + (m[:, 1:] & o[:, :-1]).sum()
               + (m[:-1] & o[1:]).sum() + (m[1:] & o[:-1]).sum())


def _pieces(labels: np.ndarray, wrap_x: bool) -> np.ndarray:
    comp = cells.components(labels, wrap_x)
    comp[labels == 0] = 0
    return cells.renumber(comp)


def _box(m: np.ndarray, pad: int):
    ys, xs = np.nonzero(m)
    H, W = m.shape
    return (slice(max(int(ys.min()) - pad, 0), min(int(ys.max()) + pad + 1, H)),
            slice(max(int(xs.min()) - pad, 0), min(int(xs.max()) + pad + 1, W)))


def split_guide(faces: np.ndarray, land: np.ndarray, drawn: np.ndarray, thin_px: float = SEAM_THIN_PX,
                floor_px: int = ien.FLOOR_CANVAS_PX, wrap_x: bool = True, sliver_px: int = SEAM_SLIVER_PX,
                along_share: float = SEAM_ALONG_SHARE):
    """The faces on undrawn land as pieces, seam pieces shared out: ``(before, after, seam)``.

    ``before``: the connected pieces (4-connected, wrap-aware) of ``faces`` on
    ``land & ~drawn``, numbered 1..n by ``cells.renumber``; undrawn land the network does not
    reach (face 0) makes pieces of its own (face 0 in ``seam``), so an unguided pocket closed by
    zone-edge lines against his border follows the same rules. A piece **on the seam** touches
    the drawn zone. A seam piece whose area is under ``floor_px``, or whose inscribed radius (the
    max EDT inside it) is under ``thin_px`` and which runs along drawn land (its 4-neighbour
    contacts with drawn land at least ``along_share`` times those with other undrawn pieces; a
    band-shaped face that only touches drawn land at its end is a face, not a strip), is shared
    out among the undrawn pieces it touches (4-neighbour), each px to the nearest of them
    (``nd.distance_transform_edt``'s index, so a tie is the transform's own, fixed), so the
    border between two of its neighbours carries on across it to the drawn land instead of
    running along its edge. With no undrawn neighbour it is dropped (0). Candidates in label
    order, each re-tested on the current labels. When no piece qualifies, the **sliver** pass:
    the part of a seam piece that an opening by ``disk(sliver_px)`` removes, in connected bits
    that touch drawn land and another undrawn piece, goes px by px to the nearest other piece
    (a network line running a few px alongside his border before it crosses, or the tip of a
    wedge where it meets his border at a sharp angle: the generator would cut either off and
    give it to his state). A px moves at most once by the sliver pass. Both passes repeat
    until neither changes anything. A piece off the seam never changes.

    ``after`` uses ``before``'s labels. ``seam`` lists every split, drop and sliver in order:
    ``{"piece", "face", "area_px", "radius_px", "action", "into"}``, ``into`` a list of
    ``{"piece", "face", "px"}`` (empty for a drop; ``radius_px`` None for a sliver). The search
    box around a candidate is its bounding box padded by ``2 * thin_px + 2`` px, on a canvas
    rolled by half its width for a piece that straddles the wrap (one spanning the whole width
    is refused)."""
    none = int(faces.max()) + 1
    lab = np.where(land & ~drawn, np.where(faces > 0, faces, none), 0).astype(np.int64)
    before = _pieces(lab, wrap_x)
    after = before.copy()
    n = int(before.max())
    face_of = np.zeros(n + 1, np.int64)
    face_of[before.ravel()] = lab.ravel()
    face_of[face_of == none] = 0
    seam: list[dict] = []
    near_drawn = _touching(drawn, wrap_x)
    cross = nd.generate_binary_structure(2, 1)
    pad = int(2 * thin_px) + 2
    moved = np.zeros(after.shape, bool)     # sliver px move once, so the passes end
    W = after.shape[1]

    def view(i):
        """Piece ``i``'s mask, after, near_drawn and moved, rolled by half the width when the
        piece straddles the wrap (so its box does not), and the roll."""
        mine = after == i
        sh = 0
        if wrap_x and mine[:, 0].any() and mine[:, -1].any():
            sh = W // 2
            mine = np.roll(mine, sh, 1)
            if mine[:, 0].any() and mine[:, -1].any():
                raise ValueError(f"seam piece {i} spans the whole canvas width")
            return (mine, np.roll(after, sh, 1), np.roll(near_drawn, sh, 1), np.roll(moved, sh, 1),
                    np.roll(drawn, sh, 1), sh)
        return mine, after, near_drawn, moved, drawn, 0

    while True:
        on_seam = np.unique(after[near_drawn & (after > 0)])
        changed = False
        for i in on_seam.tolist():
            mine, A, _, _, D, sh = view(i)
            if not mine.any():
                continue
            sl = _box(mine, pad)
            sub, m = A[sl], mine[sl]
            r, area = _radius(m), int(m.sum())
            if area >= floor_px:
                if r >= thin_px:
                    continue
                if _edges(m, D[sl]) < along_share * _edges(m, (sub > 0) & ~m):
                    continue
            row = {"piece": int(i), "face": int(face_of[i]), "area_px": area, "radius_px": round(r, 1)}
            touch = nd.binary_dilation(m, cross) & ~m & (sub > 0)
            nbrs = sorted(set(sub[touch].tolist()))
            if nbrs:
                seeds = np.where(np.isin(sub, nbrs), sub, 0)
                _, (iy, ix) = nd.distance_transform_edt(seeds == 0, return_indices=True)
                give = seeds[iy, ix]
                new = sub.copy()
                new[m] = give[m]
                A[sl] = new
                got = np.bincount(give[m], minlength=n + 1)
                seam.append({**row, "action": "split",
                             "into": [{"piece": int(j), "face": int(face_of[j]), "px": int(got[j])}
                                      for j in nbrs if got[j]]})
            else:
                A[mine] = 0
                seam.append({**row, "action": "drop", "into": []})
            if sh:
                after = np.roll(A, -sh, 1)
            changed = True
        if changed:
            continue
        # slivers: the part of a seam piece narrower than 2 * sliver_px + 1 (an opening by
        # disk(sliver_px)) that touches drawn land and another undrawn piece goes to the nearest
        # other piece: a network line running alongside his border, a few px off, before crossing.
        on_seam = np.unique(after[near_drawn & (after > 0)])
        for i in on_seam.tolist():
            mine, A, ND, MV, _, sh = view(i)
            sl = _box(mine, pad)
            sub, m, nd_ = A[sl], mine[sl], ND[sl]
            thin = m & ~nd.binary_opening(m, ien._disk(sliver_px)) & ~MV[sl]
            comp, k = nd.label(thin, cross)
            if not k:
                continue
            other = (sub > 0) & ~m
            touch_other = nd.binary_dilation(other, cross)
            hit_d = np.zeros(k + 1, bool)
            hit_d[comp[thin & nd_]] = True
            hit_o = np.zeros(k + 1, bool)
            hit_o[comp[thin & touch_other]] = True
            go = np.flatnonzero(hit_d & hit_o)
            go = go[go > 0]
            if not len(go):
                continue
            seeds = np.where(other, sub, 0)
            _, (iy, ix) = nd.distance_transform_edt(seeds == 0, return_indices=True)
            give = seeds[iy, ix]
            new = sub.copy()
            for c in go.tolist():
                cm = comp == c
                got = np.bincount(give[cm], minlength=n + 1)
                new[cm] = give[cm]
                MV[sl] |= cm
                seam.append({"piece": int(i), "face": int(face_of[i]), "area_px": int(cm.sum()),
                             "radius_px": None, "action": "sliver",
                             "into": [{"piece": int(j), "face": int(face_of[j]), "px": int(got[j])}
                                      for j in np.flatnonzero(got).tolist()]})
                changed = True
            A[sl] = new
            if sh:
                after, moved = np.roll(A, -sh, 1), np.roll(MV, -sh, 1)
        if not changed:
            break
    return before.astype(np.int32), after.astype(np.int32), seam


def _line_px(labels: np.ndarray, region: np.ndarray, wrap_x: bool, skip=frozenset()) -> np.ndarray:
    H, W = labels.shape
    out = np.zeros(H * W, bool)
    for (a, b), px in ien.guide_lines(labels, region, wrap_x=wrap_x).items():
        if a not in skip and b not in skip:
            out[px] = True
    return out.reshape(H, W)


def seam_lines(before: np.ndarray, after: np.ndarray, region: np.ndarray, wrap_x: bool = True,
               unguided=frozenset()):
    """``(gone, stay, added)``, 1 px contact-line masks on ``region`` (``ien.guide_lines``'
    placement): ``gone`` lines of ``before`` that ``after`` no longer has, ``stay`` every line of
    ``after``, ``added`` lines of ``after`` that ``before`` did not have (a split strip's new
    border between two of its neighbours), never against an ``unguided`` piece (face 0: the
    guide's own edge there is not a border)."""
    b = _line_px(before, region, wrap_x)
    a = _line_px(after, region, wrap_x)
    return b & ~a, a, a & ~b & _line_px(after, region, wrap_x, skip=set(unguided))


def roundtrip(reg0: np.ndarray, reg1: np.ndarray, drawn: np.ndarray, tol_px: int = ROUNDTRIP_TOL_PX) -> dict:
    """Every drawn region of ``reg0`` against ``reg1`` (both on land, 0 off it).

    For each region holding ``drawn`` px: ``label``, its majority nonzero label in ``reg1``;
    ``lost``, its px not carrying that label; ``gained``, px carrying that label outside it.
    ``ok`` is False when two drawn regions share a label or any ``lost``/``gained`` exceeds
    ``tol_px``. ``worst`` always lists the five largest ``max(lost, gained)``."""
    r0 = reg0.astype(np.int64)
    r1 = reg1.astype(np.int64)
    ids = np.unique(r0[drawn & (r0 > 0)])
    K = int(r1.max()) + 1
    m = (r0 > 0) | (r1 > 0)
    key, cnt = np.unique(r0[m] * K + r1[m], return_counts=True)
    k0, k1 = key // K, key % K
    tot0 = np.bincount(r0[m], minlength=int(r0.max()) + 1)
    tot1 = np.bincount(r1[m], minlength=K)
    rows, seen, shared = [], {}, []
    for r in ids.tolist():
        sel = (k0 == r) & (k1 > 0)
        if not sel.any():
            rows.append({"region": r, "label": 0, "lost": int(tot0[r]), "gained": 0})
            continue
        j = np.flatnonzero(sel)
        best = j[np.lexsort((k1[j], -cnt[j]))[0]]
        lab, hit = int(k1[best]), int(cnt[best])
        rows.append({"region": r, "label": lab, "lost": int(tot0[r] - hit), "gained": int(tot1[lab] - hit)})
        if lab in seen:
            shared.append([seen[lab], r, lab])
        else:
            seen[lab] = r
    over = [x for x in rows if x["lost"] > tol_px or x["gained"] > tol_px or x["label"] == 0]
    worst = sorted(rows, key=lambda x: (-max(x["lost"], x["gained"]), x["region"]))[:5]
    for x in {id(v): v for v in over + worst}.values():
        ys, xs = np.nonzero(((r0 == x["region"]) != (r1 == x["label"])) & m)
        x["at"] = [int(np.median(xs)), int(np.median(ys))] if len(xs) else None
    return {"ok": not over and not shared, "drawn_regions": len(rows), "tol_px": int(tol_px),
            "over_tolerance": over, "shared_labels": shared, "worst": worst}
