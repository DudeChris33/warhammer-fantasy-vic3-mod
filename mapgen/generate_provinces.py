#!/usr/bin/env python3
"""Generate the first-pass province bitmap from the hand-drawn state-region source.

Board #2773. The land mirror of ``generate_sea_zones.py``, decoupled from the
land cut / ``state_labels.png`` pipeline: reads the committed land/sea mask and
sea-zone layer plus the hand-drawn state-region source, and writes the whole-world
province image the game reads:

    mapgen/derived/land_sea_mask.png                          (the water authority)
    mapgen/derived/sea_zones.png                              (committed sea provinces)
    terraqueous_globe_reprojected - full.ora#borders          (drawn magenta lines)
        -> worldgen.land_provinces.regions / .subdivide  (magenta -> regions -> provinces)
        -> map_data/provinces.png            8192x3616 RGB, one colour per province
        -> mapgen/derived/provinces_index.json per-province key / id / area / coastal

The magenta network is treated as **state_region** boundary hints (~677 cells);
each drawn region is subdivided into the **provinces beneath it** to reach a
target count, with the rule that no province crosses a magenta line. The already
finished sea zones become the sea provinces; each far continent that carries no
interior magenta stays a single placeholder province. Land provinces take labels
``1..N``, sea provinces ``N+1..N+M``; a seeded ``ColorAllocator`` gives each a
unique RGB colour.

Optionally also reads the ``province_merges`` layer of
``oldworld-first/terraqueous_globe_reprojected - full.ora`` (the tiny-island
fix): the user draws a pure-red line connecting each cluster of tiny islands that
should ship as one province — a disconnected islet has no land neighbour to
qualify for the region stage's share-a-border merge, so left alone every one of
them becomes its own micro state-region. An empty layer changes nothing.

Optionally also reads the ``state_merges`` layer of the same ``.ora``: a
(63,191,0) line from a too-small state to the neighbour it joins, applied after
the province cut so only state membership changes.

Deterministic: a pure function of the committed mask + sea layer + the manifested
drawn source + ``map_config.SEED``, so a re-run reproduces byte-identical output —
the determinism core.md requires of a multiplayer-synchronized mod. Regenerate
through this script after an intentional source/mask change; never hand-edit
``provinces.png`` / ``provinces_index.json``.

Usage::

    python mapgen/generate_provinces.py
    python mapgen/generate_provinces.py --target 6936 --merge-floor 1500
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
import time
from pathlib import Path
from typing import NamedTuple

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import map_config  # noqa: E402
from worldgen import cells, lakes, land_provinces, province_ids, raster, schema, scope_additions, sources  # noqa: E402

TOOLS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent
DERIVED_DIR = TOOLS_DIR / "derived"
MASK_PATH = DERIVED_DIR / "land_sea_mask.png"
#: Optional inland-lake companion layer (board #3742), written by
#: generate_coastline_mask.py --from-fill. Present -> a third province class (lake)
#: is threaded through; absent -> byte-identical two-class (land/ocean) behaviour.
LAKE_MASK_PATH = DERIVED_DIR / "lake_mask.png"
SEA_LABELS_PATH = DERIVED_DIR / "sea_zones.png"
SEA_ZONES_INDEX_PATH = DERIVED_DIR / "sea_zones_index.json"
PROVINCES_PATH = REPO_ROOT / "map_data" / "provinces.png"
INDEX_PATH = DERIVED_DIR / "provinces_index.json"
LAND_REGIONS_INDEX_PATH = DERIVED_DIR / "land_regions_index.json"

STATE_REGIONS_SOURCE = sources.source_ref("state_borders")
#: Optional — the user draws filled circles on a blank canvas of this name to
#: mark clusters of tiny islands that should ship as one province each (the
#: tiny-island problem: a disconnected islet has no land neighbour to qualify
#: for cells.merge_small's share-a-border merge, so left alone every one of
#: them becomes its own micro state-region). Not required: if the file doesn't
#: exist yet, generation proceeds with no overrides, exactly as before this
#: existed.
PROVINCE_MERGES_SOURCE = sources.source_ref("province_merges")
#: In-scope land the border-density rule cannot find (islands with no interior
#: border, caps cut off a mainland): see worldgen.scope_additions.
IN_SCOPE_ADDITIONS_CONFIG = TOOLS_DIR / "config" / "in_scope_additions.json"
#: Optional — the hand-authored lore-hub settlement list (board #3665). Each row
#: pins a settlement to a canvas anchor pixel; a distinct province is seeded there
#: and picked as that state's hub downstream. Absent entirely, generation proceeds
#: with no seeded provinces (byte-identical to a no-worksheet run).
HUB_WORKSHEET_CONFIG = TOOLS_DIR / "config" / "hub_worksheet.json"
#: The single anchor -> seeded-province authority (board #3665): written here after
#: the cut so generate_land_regions.py (hub pick) and validate_map.py never
#: re-resolve an anchor independently and disagree. Only written when the worksheet
#: exists.
HUB_ANCHORS_INDEX_PATH = DERIVED_DIR / "hub_anchors_index.json"
#: Impassable-terrain layer (board #3704): the flat (255,127,0) paint of
#: full.ora#impassable. Empty/absent -> dormant, byte-identical to a no-paint run.
IMPASSABLE_SOURCE = sources.source_ref("impassable")
#: The hand-painted `cities` layer (one dot per city, Chris 2026-09-24) and the
#: dot -> province authority written from it (#3704), the hub_anchors_index.json idiom:
#: the validator reads it to prove every city sits in a passable, reachable province.
CITIES_SOURCE = sources.source_ref("cities")
#: Chris's `state_merges` layer: a (63,191,0) line from a too-small state to the
#: neighbour it joins. Applied after the province cut (see main).
STATE_MERGES_SOURCE = sources.source_ref("state_merges")
#: Chris's `manual_provinces` layer (2026-11-11): provinces drawn by hand and kept
#: exactly as drawn, one per connected piece of one exact colour. Carved into the cut
#: after it runs (see main). Absent or empty -> byte-identical to a run without it.
MANUAL_PROVINCES_SOURCE = sources.source_ref("manual_provinces")
CANON_CITY_PROVINCES_INDEX_PATH = DERIVED_DIR / "canon_city_provinces_index.json"
#: Two hub anchors of the SAME state closer than this (Euclidean px) are a hard
#: error at generate time — defence-in-depth so a seeded piece can't collapse below
#: min_area (the anchor pieces are also `protected` in merge_small, the real
#: guarantee). Anchors in different states may be arbitrarily close. Waived when
#: the straight line between the pair crosses water (see `_segment_crosses_water`):
#: two hubs on opposite shores of a fjord/strait within one merge-fused state can
#: never seed overlapping provinces regardless of raw pixel distance (Chris,
#: 2026-09-27 — the Zorn Uzkul / Great Slave Port coastline).
MIN_ANCHOR_SEP = 16
CANVAS_W, CANVAS_H = map_config.PROVINCES_SIZE
WRAP_X = map_config.WRAP_X

#: Dilate the drawn magenta line this many px to bridge anti-aliased gaps.
LINE_DILATE = 2
#: Swallow region-stage offcuts below this many px (thin coastline-hugging slivers
#: the magenta-doubling-as-coast leaves) before the province cut. Lowered from
#: 1200 to 300, then to 150 (board #2930 follow-up, 2026-09-05): 1200 was also
#: swallowing genuinely-drawn small states before they ever became separate
#: regions — confirmed by comparing against the user's hand-painted
#: old_world_state_regions.png (several regions the user flagged as
#: incorrectly merged had their border already present in the drawn magenta
#: source; the region-merge step was erasing it, not a missing line). 300
#: recovered 21 more drawn regions (260->281); 150 recovers 5 more again
#: (268->273 after the merge overrides), with no new coastal-sliver noise
#: found on inspection either time (confirmed: none of the still-flagged
#: "should be split" regions are coastal, so that's not a live risk here).
#: Below this, a real hand-drawn split still won't appear on its own — several
#: regions Chris flagged as "should be N states" are unchanged in area at
#: every floor tried, confirmed by inspecting the raw drawn source directly:
#: there is no interior magenta line there at all yet (a cyan line nearby is
#: just the coast/river reference layer, not a border), so those need an
#: actual new line drawn, not a threshold change.
MERGE_FLOOR = 150
#: Target number of land-province seats shared across the drawn regions (user
#: directive 2026-08-23: the ~677 raw magenta cells are state-region hints, too
#: coarse for provinces — subdivide to ≥5,000 land provinces). Set above 5,000 so
#: the realised count clears the floor after the min-area sweep absorbs the finest
#: Voronoi offcuts; at the measured 3.85M-px drawn zone this lands ~6,070 land
#: provinces (~635 px each, close to vanilla's ~725 px/province globally).
#: The target is shared out by area, so it is really a density: when land comes
#: into scope it has to rise with the drawn area, or every existing state loses
#: provinces to pay for the new ones. Raised 6000 -> 6936 on 2026-10-12 when
#: Ulthuan and the High Elf colonies came in (343 -> 421 drawn regions,
#: 1,439,192 -> 1,657,506 px): 421 + (6000 - 343) * 1657506 / 1439192, which
#: keeps the seats-per-px the Old World had. Left at 6000, 206 Old World states
#: lost 372 provinces between them.
#: Raised 6936 -> 8258 on 2026-10-24 when 81 non-continent islands left the
#: placeholders (Chris: every island that is not a continent is in scope; the two
#: largest, 126k and 111k px, stay out until he draws interior state borders):
#: 384 -> 465 drawn regions, 1,738,194 -> 2,067,357 px, by the same rule at the
#: current drawn area: 465 + (6936 - 384) * 2067357 / 1738194.
#: Raised 8258 -> 12033 on 2026-11-03 when Chris drew Lustria's states (521 -> 574
#: subdivided regions, 1,933,906 -> 2,864,193 drawn px): 574 + (8258 - 521) *
#: 2864193 / 1933906.
#: Raised 12033 -> 12039 on 2026-11-09 (#10449) when the Isles of Doom (822 px, three
#: regions) came into scope: the same rule written as a delta, 12033 + 3 + (12033 - 574)
#: * 822 / 2864193 = 12039.3. (The run's own log reads 583 drawn regions at 12033; its
#: area line is the pre-cut drawn zone, so the delta form is used.)
#: Raised 12039 -> 12150 on 2026-11-12 when Albion (26,878 land px, four regions that
#: make three states once the state_merges line joins the islet) came into scope: the
#: same delta rule on the last recorded drawn zone (586 regions, 2,865,015 px):
#: 12039 + 4 + (12039 - 586) * 26878 / 2865015 = 12150.4. Chris's later Lustria redraws
#: have since changed the region count, so read the next run's own log before trusting
#: the density to the last province.
#: Raised 12150 -> 12623 (#11871) when Nippon came into scope: Chris's 16 states on the
#: 110,626 px placeholder, plus 11 islet regions (4,705 px) that his state_merges lines
#: join to Nippon's islands. Delta rule on the 2026-11-20 run: R = 586, A = 2,987,816 px,
#: where A is the summed area of the regions subdivided at the province stage (not the
#: log's "drawn zone" line): 12150 + 27 + (12150 - 586) * 115331 / 2987816 = 12623.4.
#: Raised 12623 -> 16745 (#13402) after Chris's Dec 9 and Dec 11 full.ora re-exports drew
#: 19 new states (Chris, 2026-12-12: "Raise the budget and rebuild"). Left at 12623 the
#: Old World lost about 20% of its provinces. Same rule, with R and A read from
#: land_regions_index.json (kind "drawn": count, summed area) before and after:
#: 564 + (12623 - 545) * 6172461 / 4607225 = 16745.3.
PROVINCE_TARGET = 16745
#: A province piece below this many px is swallowed into a same-region neighbour
#: (never across a magenta boundary — the merge stays inside one region).
MIN_PROVINCE_AREA = 120


def log(msg: str, t0: float | None = None) -> None:
    prefix = f"[{time.time() - t0:6.1f}s] " if t0 is not None else ""
    print(prefix + msg, flush=True)


def _segment_crosses_water(land: np.ndarray, x1: int, y1: int, x2: int, y2: int) -> bool:
    """True if any point sampled along the straight line from ``(x1, y1)`` to
    ``(x2, y2)`` (inclusive of both ends) falls on water in ``land``. Sampled at
    roughly 1px steps, which is enough to catch a real strait/fjord crossing
    between two anchors — a land bridge (an isthmus or a spit tip the two points
    both sit on) samples all-land and correctly reports no crossing."""
    n = max(2, int(round(max(abs(x2 - x1), abs(y2 - y1)))) + 1)
    xs = np.round(np.linspace(x1, x2, n)).astype(int)
    ys = np.round(np.linspace(y1, y2, n)).astype(int)
    return not bool(land[ys, xs].all())


def region_names_from_worksheet(reg: np.ndarray, path: Path) -> dict[int, set[str]]:
    """``{region_label: {state names}}`` from the committed naming worksheet, each named
    row's anchor resolved through the *post-merge* ``reg``. A merge-fused region carries
    every constituent name; absent file or blank names -> ``{}``."""
    import csv
    out: dict[int, set[str]] = {}
    if not path.is_file():
        return out
    rad = land_provinces._MERGE_ANCHOR_SEARCH_RADIUS
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if not row.get("name") or row.get("kind") != "drawn":
                continue
            rid, _ = land_provinces.resolve_anchor(reg, int(row["anchor_x"]), int(row["anchor_y"]), rad)
            if rid > 0:
                out.setdefault(rid, set()).add(row["name"])
    return out


def merge_groups(lab_reg: np.ndarray, lines: list, n_reg: int
                 ) -> tuple[list[tuple[int, int]], np.ndarray, list[list[int]], list]:
    """Resolve ``state_merges`` line ends (``land_provinces.state_merge_lines``) against
    the region raster ``lab_reg`` and union them: ``(pairs, remap, groups, missed)``.
    ``remap``/``groups`` are ``land_provinces.state_merge_groups(n_reg, pairs)``;
    ``missed`` lists the lines with an end farther than ``STATE_MERGE_END_RADIUS`` from
    any region (the caller stops on it). Run on the pre-cut ``reg`` for the hub slot
    contest and on the finished cut, which stays the authority (#11763)."""
    rad = land_provinces.STATE_MERGE_END_RADIUS
    pairs, missed = [], []
    for a, b in lines:
        ra = land_provinces.resolve_anchor(lab_reg, a[0], a[1], rad)[0]
        rb = land_provinces.resolve_anchor(lab_reg, b[0], b[1], rad)[0]
        if ra <= 0 or rb <= 0:
            missed.append((a, b))
        elif ra != rb:
            pairs.append((ra, rb))
    remap, groups = land_provinces.state_merge_groups(n_reg, pairs)
    return pairs, remap, groups, missed


def check_merge_groups_agree(pre: list, post: list) -> None:
    """Raise ``ValueError`` when the merge groups resolved before the cut (which the
    hub slot contest used) differ from those resolved on the finished cut (#11763)."""
    a = sorted(tuple(sorted(int(i) for i in g)) for g in pre)
    b = sorted(tuple(sorted(int(i) for i in g)) for g in post)
    if a != b:
        diff = sorted(set(a) ^ set(b))
        raise ValueError(
            f"a merge line end resolves to a different region after the cut; move the end "
            f"off the border (groups differing before/after the cut: {diff[:6]})")


#: Why a worksheet row is not placed (#11763): ``slot_held`` — another row of the
#: same kind won the final state's slot; ``host_lost`` — a stacked winner whose
#: host lost and whose promoted replacement host failed ``min_sep``; ``min_sep`` —
#: a stacked winner promoted to a seed would sit within ``MIN_ANCHOR_SEP`` of
#: another seed of its region.
UNPLACED_REASONS = ("slot_held", "host_lost", "min_sep")


class UnplacedHub(NamedTuple):
    """One worksheet row that is not placed (#11763): the row, its pre-merge region,
    the final (post-``state_merges``) region whose slot it competed for, the reason
    (one of :data:`UNPLACED_REASONS`) and the row that decided it (``None`` never
    occurs today, but a reader must tolerate it)."""

    row: object
    region: int
    final: int
    reason: str
    held_by: object | None


def hub_slot_rank(row, order: int, member_area: int, on_city_dot: bool,
                  native: bool) -> tuple:
    """The slot-contest key (#11763), lowest wins. A total order (authored order
    last), so the contest is deterministic: seeded before stacked; for a city, an
    anchor on a canon city dot (#10764); a cited source before ``invented``; the
    larger member region; native (the row's ``state`` label names the region);
    authored order."""
    return (bool(row.stack_on),
            not (row.hub == "city" and on_city_dot),
            row.source == "invented",
            -int(member_area),
            not native,
            order)


def _near_city_dot(dots: np.ndarray | None, x: int, y: int, sep: int) -> bool:
    if dots is None or not len(dots):
        return False
    return bool((((dots[:, 0] - x) ** 2 + (dots[:, 1] - y) ** 2) < sep ** 2).any())


def plan_hub_seeds(rows: list, reg: np.ndarray, keep_whole: set[int],
                   min_sep: int = MIN_ANCHOR_SEP,
                   land: np.ndarray | None = None,
                   region_names: dict[int, set[str]] | None = None,
                   unplaced: list | None = None,
                   final_of: np.ndarray | None = None,
                   member_area: np.ndarray | None = None,
                   city_dots: list | None = None,
                   promoted: dict | None = None,
                   ) -> tuple[dict[int, list[tuple[int, int]]], list]:
    """Resolve hub-worksheet rows (#3665) into the cut's ``region_seeds`` + the
    ``(row, region, (rx, ry))`` list the persisted index is built from.

    Stack rows (``stack_on``, board #3666) are resolved and returned like any
    other row — they are named and indexed — but seed nothing and are skipped by
    the :data:`MIN_ANCHOR_SEP` check: their anchor is exactly their host's pixel,
    so they would always collide with it. With no stack rows this is exactly the
    pre-#3666 behaviour. Raises ``ValueError`` (the caller prefixes the file name).

    ``land`` (optional) enables the water-crossing waiver on the min-sep check
    (board #5399 follow-up, 2026-09-27): two same-region anchors under ``min_sep``
    whose connecting straight line crosses water — opposite shores of a fjord or
    strait inside one merge-fused state — are exempt, since their seeded provinces
    can never actually compete for the same land. ``land is None`` (the
    ``run_fixture.py`` unit-test call sites) keeps the pre-existing strict
    Euclidean-only check.

    **Slot contest (#11763, equal join).** A state holds one hub of each kind. Rows
    compete per ``(final_of[region], hub)``: ``final_of`` maps each region to its
    ``state_merges`` group (identity when ``None``), so every member of a merge, and
    every former state fused into a region at the border level, offers its rows on
    equal footing (Chris, 2026-11-20). Seeded and stacked rows compete alike, ranked
    by :func:`hub_slot_rank` (``member_area`` indexed by region, zeros when ``None``;
    ``city_dots`` the canon city dot pixels; ``region_names`` the naming-worksheet
    names per region). A row never moves to a slot of another kind. Each loser is
    appended to ``unplaced`` as an :class:`UnplacedHub` (reason ``slot_held``) and
    seeds nothing.

    **Promotion.** A stacked winner whose host lost becomes a seeded row at its pixel
    (``stack_on`` cleared; ``promoted[(anchor, hub)]`` records the old ``stack_on``).
    Several such winners on one pixel: the port hosts, else the first in authored
    order, and the others re-host on it (their ``stack_on`` becomes its hub). A
    promoted seed within ``min_sep`` of another seed of its region (water waiver
    kept) is not placed: it is ``unplaced`` with reason ``min_sep`` and the rows that
    would have re-hosted on it with ``host_lost``. Authored seeded winners closer
    than ``min_sep`` still raise, per pre-merge region, as before.

    With an identity ``final_of`` and no two rows of one kind in a region, the
    result equals the pre-#11763 call.
    """
    rad = land_provinces._MERGE_ANCHOR_SEARCH_RADIUS
    resolved: list = []
    for r in rows:
        rid, (rx, ry) = land_provinces.resolve_anchor(reg, r.anchor[0], r.anchor[1], rad)
        if rid <= 0:
            raise ValueError(
                f"hub '{r.name}' ({r.state}/{r.hub}) anchor {list(r.anchor)} missed land "
                f"— no region within {rad}px")
        if rid in keep_whole:
            raise ValueError(
                f"hub '{r.name}' anchor {list(r.anchor)} resolves into island-override "
                f"archipelago region {rid} — it can never host a distinct hub province; "
                f"move the anchor")
        resolved.append((r, rid, (rx, ry)))

    def final(rid: int) -> int:
        return int(final_of[rid]) if final_of is not None else int(rid)

    dots = np.asarray(city_dots, dtype=np.int64).reshape(-1, 2) if city_dots else None
    names = region_names or {}
    slots: dict[tuple[int, str], list[int]] = {}
    for i, (r, rid, _p) in enumerate(resolved):
        slots.setdefault((final(rid), r.hub), []).append(i)

    def rank(i: int) -> tuple:
        r, rid, (rx, ry) = resolved[i]
        area = int(member_area[rid]) if member_area is not None else 0
        return hub_slot_rank(r, i, area, _near_city_dot(dots, rx, ry, min_sep),
                             r.state in names.get(rid, ()))

    win: dict[tuple[int, str], int] = {k: min(c, key=rank) for k, c in slots.items()}
    winners = set(win.values())
    lost: list[UnplacedHub] = []
    for i, (r, rid, _p) in enumerate(resolved):
        if i not in winners:
            lost.append(UnplacedHub(r, rid, final(rid), "slot_held",
                                    resolved[win[(final(rid), r.hub)]][0]))

    # The seeded host of each stack row: same pixel, hub == stack_on (schema-checked).
    seeded_at = {(r.anchor, r.hub): i for i, (r, _rid, _p) in enumerate(resolved) if not r.stack_on}
    placed: dict[int, object] = {}   # resolved index -> the row as placed
    orphans: dict[tuple[int, int], list[int]] = {}
    for i in sorted(winners):
        r = resolved[i][0]
        if r.stack_on and seeded_at.get((r.anchor, r.stack_on)) not in winners:
            orphans.setdefault(r.anchor, []).append(i)
        else:
            placed[i] = r

    def seeds_by_region() -> dict[int, list[tuple[int, int]]]:
        out: dict[int, list[tuple[int, int]]] = {}
        for i in sorted(placed):
            if not placed[i].stack_on:
                out.setdefault(resolved[i][1], []).append(resolved[i][2])
        return out

    # Same-region anchors must clear min_sep (anchors in different regions may be
    # arbitrarily close) — unless they're on opposite shores of water, see above.
    for rid, pts in seeds_by_region().items():
        for a in range(len(pts)):
            for b in range(a + 1, len(pts)):
                (x1, y1), (x2, y2) = pts[a], pts[b]
                d2 = (x1 - x2) ** 2 + (y1 - y2) ** 2
                if d2 < min_sep ** 2:
                    if land is not None and _segment_crosses_water(land, x1, y1, x2, y2):
                        continue
                    raise ValueError(
                        f"two hub anchors of region {rid} are {d2 ** 0.5:.1f}px apart "
                        f"(< {min_sep}) at {list(pts[a])} / {list(pts[b])} — they may "
                        f"collapse into one province; separate them (or stack_on)")

    # Promotion: orphaned stacked winners, one pixel at a time in authored order.
    for px in sorted(orphans, key=lambda p: orphans[p][0]):
        group = orphans[px]
        host_i = min(group, key=lambda i: (resolved[i][0].hub != "port", i))
        host = resolved[host_i][0]
        rid, (hx, hy) = resolved[host_i][1], resolved[host_i][2]
        clash = None
        for j in sorted(placed):
            if placed[j].stack_on or resolved[j][1] != rid:
                continue
            (x2, y2) = resolved[j][2]
            if (hx - x2) ** 2 + (hy - y2) ** 2 < min_sep ** 2 and not (
                    land is not None and _segment_crosses_water(land, hx, hy, x2, y2)):
                clash = placed[j]
                break
        if clash is not None:
            lost.append(UnplacedHub(host, rid, final(rid), "min_sep", clash))
            for i in group:
                if i != host_i:
                    r = resolved[i][0]
                    lost.append(UnplacedHub(r, resolved[i][1], final(resolved[i][1]),
                                            "host_lost", host))
            continue
        placed[host_i] = dataclasses.replace(host, stack_on="")
        if promoted is not None:
            promoted[(host.anchor, host.hub)] = host.stack_on
        for i in group:
            if i != host_i:
                placed[i] = dataclasses.replace(resolved[i][0], stack_on=host.hub)

    hub_rows = [(placed[i], resolved[i][1], resolved[i][2]) for i in sorted(placed)]
    if unplaced is not None:
        order = {id(r): i for i, (r, _rid, _p) in enumerate(resolved)}
        unplaced.extend(sorted(lost, key=lambda u: (u.final, u.row.hub, order[id(u.row)])))
    return seeds_by_region(), hub_rows


def hub_index_entries(hub_rows: list, land_lab: np.ndarray, reg_of: np.ndarray,
                      palette: np.ndarray, promoted: dict | None = None) -> list[dict]:
    """``hub_anchors_index.json`` rows, one per placed worksheet row.

    ``region`` is the **post-cut** owner of the anchor's province,
    ``reg_of[province_label]`` (board #3666): the city-blob pass (#5679) can move a
    province into a neighbouring region after the anchor was resolved, and the hub
    pick (``generate_land_regions.py``) must key on the region that actually owns
    the province. ``stack_on`` is written only for stack rows; ``promoted`` (the
    worksheet ``stack_on`` of a stacked row promoted to a seed, #11763) only for
    promoted rows, keyed ``(anchor, hub)`` in ``promoted``.
    """
    out: list[dict] = []
    for r, _rid, (rx, ry) in hub_rows:
        plab = int(land_lab[ry, rx])
        pcol = tuple(int(v) for v in palette[plab])
        entry = {
            "state": r.state,
            "hub": r.hub,
            "name": r.name,
            "source": r.source,
            "anchor": [int(r.anchor[0]), int(r.anchor[1])],
            "resolved": [int(rx), int(ry)],
            "region": int(reg_of[plab]),
            "province_label": plab,
            "province_color": list(pcol),
            "province_hex": raster.color_to_hex(pcol),
        }
        if r.stack_on:
            entry["stack_on"] = r.stack_on
        if promoted and (r.anchor, r.hub) in promoted:
            entry["promoted"] = promoted[(r.anchor, r.hub)]
        out.append(entry)
    return out


def unplaced_index_entries(unplaced: list) -> list[dict]:
    """``hub_anchors_index.json`` ``unplaced`` rows (#11763), one per worksheet row the
    slot contest did not place, in :func:`plan_hub_seeds` order (final region, hub,
    authored order). ``region`` is the final (post-merge) region whose slot the row
    competed for, ``member_region`` the pre-merge region its anchor resolved to;
    ``held_by`` names the row that decided it."""
    out: list[dict] = []
    for u in unplaced:
        r = u.row
        entry = {
            "state": r.state,
            "hub": r.hub,
            "name": r.name,
            "source": r.source,
            "anchor": [int(r.anchor[0]), int(r.anchor[1])],
        }
        if r.stack_on:
            entry["stack_on"] = r.stack_on
        entry["region"] = int(u.final)
        entry["member_region"] = int(u.region)
        entry["reason"] = u.reason
        h = u.held_by
        entry["held_by"] = None if h is None else {
            "state": h.state, "hub": h.hub, "name": h.name,
            "anchor": [int(h.anchor[0]), int(h.anchor[1])]}
        out.append(entry)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", type=int, default=PROVINCE_TARGET,
                    help=f"target land provinces in the drawn Old World (default {PROVINCE_TARGET})")
    ap.add_argument("--merge-floor", type=int, default=MERGE_FLOOR,
                    help=f"swallow region-stage offcuts below this many px (default {MERGE_FLOOR})")
    ap.add_argument("--min-area", type=int, default=MIN_PROVINCE_AREA,
                    help=f"swallow province pieces below this many px (default {MIN_PROVINCE_AREA})")
    ap.add_argument("--reassign", action="store_true",
                    help="ignore the committed provinces.png and re-allocate every colour/id "
                         "fresh in label order (board #3705 escape hatch — WILL reshuffle "
                         "colours on purpose; use only after a wholesale source overhaul)")
    ap.add_argument("--strict-placeholder-paint", action="store_true",
                    help="(board #3704) impassable paint on an out-of-scope placeholder region "
                         "is disregarded by default (logged; the source keeps it for when that "
                         "land is in scope); with this flag it is a hard error instead")
    args = ap.parse_args(argv)
    t0 = time.time()

    if not MASK_PATH.is_file():
        raise SystemExit(f"{MASK_PATH} not found — run mapgen/generate_coastline_mask.py first")
    if not SEA_LABELS_PATH.is_file():
        raise SystemExit(f"{SEA_LABELS_PATH} not found — run mapgen/generate_sea_zones.py first")
    sources.verify_or_refuse()

    land = raster.read_mask_png(MASK_PATH)
    if land.shape != (CANVAS_H, CANVAS_W):
        raise SystemExit(f"{MASK_PATH}: expected {CANVAS_W}x{CANVAS_H}, got "
                         f"{land.shape[1]}x{land.shape[0]}")
    log(f"land mask {land.shape} land {100 * land.mean():.2f}%", t0)

    # Optional inland-lake companion layer (board #3742). Present -> lake pixels
    # become their own province class, held out of the sea band; absent -> the
    # cut is byte-identical to the two-class (land/ocean) behaviour.
    lake_mask = None
    if LAKE_MASK_PATH.is_file():
        lake_mask = raster.read_mask_png(LAKE_MASK_PATH)
        if lake_mask.shape != (CANVAS_H, CANVAS_W):
            raise SystemExit(f"{LAKE_MASK_PATH}: expected {CANVAS_W}x{CANVAS_H}, got "
                             f"{lake_mask.shape[1]}x{lake_mask.shape[0]}")
        if int((lake_mask & land).sum()):
            raise SystemExit(f"{LAKE_MASK_PATH.name}: {int((lake_mask & land).sum()):,} lake "
                             f"pixel(s) fall on land — the lake companion must be water only")
        log(f"lake mask {int(lake_mask.sum()):,} px", t0)

    drawn = sources.load_source_image(STATE_REGIONS_SOURCE)  # manifest-guarded RGB
    if drawn.shape[:2] != (CANVAS_H, CANVAS_W):
        raise SystemExit(f"{STATE_REGIONS_SOURCE}: expected {CANVAS_W}x{CANVAS_H}, got "
                         f"{drawn.shape[1]}x{drawn.shape[0]}")
    # The borders layer is read by its name, so any paint on it is a border, whatever
    # its colour: a stroke drawn in another colour (seen 2026-10-12, purple 127,0,255
    # on the Lost Isles of Elithis) would otherwise be dropped without a word by the
    # magenta test. A layer reference only; a flat image may carry other paint.
    if sources.split_ref(STATE_REGIONS_SOURCE)[1] is not None:
        painted = drawn.any(axis=-1)
        off = painted & ~land_provinces.magenta_lines(drawn)
        if off.any():
            cols, counts = np.unique(drawn[off], axis=0, return_counts=True)
            seen = ", ".join(f"{tuple(int(v) for v in c)} x{int(n):,}" for c, n in zip(cols[:4], counts[:4]))
            drawn = drawn.copy()
            drawn[off] = (255, 0, 255)
            log(f"WARNING: {int(off.sum()):,} px on {STATE_REGIONS_SOURCE} are not magenta "
                f"({seen}) - read as state borders anyway", t0)

    merges_rgba = sources.read_source_rgba(PROVINCE_MERGES_SOURCE, allow_empty=True)
    if merges_rgba is None or not merges_rgba[..., 3].any():
        merges_rgb = np.zeros((CANVAS_H, CANVAS_W, 3), dtype=np.uint8)
    else:
        if merges_rgba.shape[:2] != (CANVAS_H, CANVAS_W):
            raise SystemExit(f"{PROVINCE_MERGES_SOURCE}: expected {CANVAS_W}x{CANVAS_H}, got "
                             f"{merges_rgba.shape[1]}x{merges_rgba.shape[0]}")
        merges_rgb = merges_rgba[..., :3]
    province_merges = land_provinces.province_merge_zones(merges_rgb, land, WRAP_X)
    log(f"province merges: {int(province_merges.max())} hand-drawn merge-line network(s)", t0)

    log("flood-filling the magenta network into state regions ...", t0)
    reg = land_provinces.regions(land, drawn, LINE_DILATE, args.merge_floor, WRAP_X, log=log,
                                 province_merges=province_merges)

    mag = land_provinces.magenta_lines(drawn)
    dmask = land_provinces.drawn_mask(land, mag, WRAP_X, log=log)
    # Guarded: absent, the drawn zone is border density alone.
    if IN_SCOPE_ADDITIONS_CONFIG.is_file():
        try:
            additions = scope_additions.load(IN_SCOPE_ADDITIONS_CONFIG, (CANVAS_W, CANVAS_H))
            added = scope_additions.region_realms(np.where(land, reg, 0), additions)
        except scope_additions.ScopeAdditionError as e:
            raise SystemExit(f"{IN_SCOPE_ADDITIONS_CONFIG.name}: {e}")
        dmask = dmask | (np.isin(reg, sorted(added)) & land)
        log(f"in-scope additions: {len(additions.additions)} addition(s) bring "
            f"{len(added)} region(s) into the drawn zone", t0)

    # Which region labels are province-merge archipelagos (kept whole even when
    # disconnected). A disconnected drawn region NOT in this set is cut per
    # connected piece by subdivide (the #3664 fix).
    keep_whole = land_provinces.override_fused_labels(reg, land, province_merges)
    n_reg = int(reg.max())

    # State merges, resolved on the pre-cut regions (#11763) so the hub slot contest
    # below sees each merged state as one; re-resolved on the finished cut further
    # down, which stays the authority (a mismatch stops the run).
    prune_rgba = sources.read_source_rgba(STATE_MERGES_SOURCE, allow_empty=True)
    if prune_rgba is not None and prune_rgba.shape[:2] != (CANVAS_H, CANVAS_W):
        raise SystemExit(f"{STATE_MERGES_SOURCE}: expected {CANVAS_W}x{CANVAS_H}")
    merge_lines = land_provinces.state_merge_lines(prune_rgba) if prune_rgba is not None else []
    del prune_rgba
    _pairs_pre, remap_pre, groups_pre, missed_pre = merge_groups(reg, merge_lines, n_reg)
    if missed_pre:
        raise SystemExit(f"{STATE_MERGES_SOURCE}: {len(missed_pre)} prune line(s) have an end more "
                         f"than {land_provinces.STATE_MERGE_END_RADIUS} px from land: {missed_pre[:6]}")

    # Impassable paint (#3704). Empty/absent layer -> None -> every path dormant.
    impassable = None
    canon_cities = []
    imp_rgba = sources.read_source_rgba(IMPASSABLE_SOURCE, allow_empty=True)
    if imp_rgba is not None:
        if imp_rgba.shape[:2] != (CANVAS_H, CANVAS_W):
            raise SystemExit(f"{IMPASSABLE_SOURCE}: expected {CANVAS_W}x{CANVAS_H}, got "
                             f"{imp_rgba.shape[1]}x{imp_rgba.shape[0]}")
        impassable = land_provinces.impassable_mask(imp_rgba, land)
        impassable = land_provinces.clean_paint(impassable, land, WRAP_X)
        if impassable.any():
            log(f"impassable paint: {int(impassable.sum()):,} px", t0)
        else:
            impassable = None
    del imp_rgba
    # The cities layer is read unconditionally (#5679): dots feed keep_passable
    # (under paint, as before); blobs are kept whole inside one province.
    # No automatic pockets: the paint is taken as drawn (Chris, 2026-09-24).
    # A canon city under paint is a validator error, fixed by opening the paint.
    city_blobs = []
    city_dots = []
    cities_rgba = sources.read_source_rgba(CITIES_SOURCE, allow_empty=True)
    if cities_rgba is not None:
        if cities_rgba.shape[:2] != (CANVAS_H, CANVAS_W):
            raise SystemExit(f"{CITIES_SOURCE}: expected {CANVAS_W}x{CANVAS_H}")
        city_dots = land_provinces.city_dots(cities_rgba, land)
        if impassable is not None:
            canon_cities = city_dots
        city_blobs = land_provinces.city_blobs(cities_rgba, land)
        del cities_rgba
        log(f"city blobs: {len(city_blobs)}", t0)

    # Hub worksheet (#3665): resolve each settlement anchor to a state region and
    # seed a distinct province there. Rows compete for each merged state's five slots
    # (#11763); the losers are listed, never seeded. Guarded — absent, region_seeds
    # stays empty and the cut is byte-identical to a no-worksheet run.
    hub_rows: list = []  # (HubRow, region_label, (rx, ry)) for the persisted index
    unplaced: list = []  # UnplacedHub, for the persisted index
    promoted: dict = {}  # (anchor, hub) -> the stack_on a promoted row had
    region_seeds: dict[int, list[tuple[int, int]]] = {}
    if HUB_WORKSHEET_CONFIG.is_file():
        rows = schema.load_hub_worksheet(HUB_WORKSHEET_CONFIG, canvas=(CANVAS_W, CANVAS_H))
        try:
            names = region_names_from_worksheet(
                reg, TOOLS_DIR / "config" / "land_regions_worksheet.csv")
            region_seeds, hub_rows = plan_hub_seeds(
                rows, reg, keep_whole, land=land, region_names=names, unplaced=unplaced,
                final_of=remap_pre,
                member_area=np.bincount(np.where(land, reg, 0).ravel(), minlength=n_reg + 1),
                city_dots=city_dots, promoted=promoted)
        except ValueError as e:
            raise SystemExit(f"{HUB_WORKSHEET_CONFIG.name}: {e}")
        for u in unplaced:
            held = (f"; held by '{u.held_by.name}' ({u.held_by.state}) at {list(u.held_by.anchor)}"
                    if u.held_by is not None else "")
            log(f"hub '{u.row.name}' ({u.row.state}/{u.row.hub}"
                f"{' on ' + u.row.stack_on if u.row.stack_on else ''}) at {list(u.row.anchor)} "
                f"unplaced: {u.reason}, region {u.region} -> state {u.final}{held}", t0)
        for r, _rid, _p in hub_rows:
            if (r.anchor, r.hub) in promoted:
                log(f"hub '{r.name}' ({r.state}/{r.hub}) promoted to a seed at {list(r.anchor)}: "
                    f"its host '{promoted[(r.anchor, r.hub)]}' lost its slot", t0)
        by_px = {(r.anchor, r.hub): r for r in rows}
        for r, _rid, _p in hub_rows:
            if r.stack_on and by_px[(r.anchor, r.hub)].stack_on != r.stack_on:
                log(f"hub '{r.name}' ({r.state}/{r.hub}) re-hosted at {list(r.anchor)}: stack_on "
                    f"{by_px[(r.anchor, r.hub)].stack_on} -> {r.stack_on} (#9786 worklist)", t0)
        n_reason = {k: sum(1 for u in unplaced if u.reason == k) for k in UNPLACED_REASONS}
        log(f"hub worksheet: {len(rows)} rows -> {len(hub_rows)} placed ({len(promoted)} promoted), "
            f"{len(unplaced)} unplaced (slot held {n_reason['slot_held']} / host lost "
            f"{n_reason['host_lost']} / min_sep {n_reason['min_sep']}); "
            f"{len(region_seeds)} seeded region(s)", t0)
        if len(hub_rows) + len(unplaced) != len(rows):
            raise SystemExit(f"internal error: {len(rows)} worksheet rows but {len(hub_rows)} placed "
                             f"+ {len(unplaced)} unplaced")

    log("subdividing the drawn regions into provinces ...", t0)
    try:
        land_lab, is_placeholder, reg_of, is_archipelago, is_impassable =             land_provinces.subdivide_ex(
                reg, land, dmask, args.target, WRAP_X, args.min_area, log=log,
                keep_whole=keep_whole, region_seeds=region_seeds or None,
                island_zones=province_merges, impassable=impassable,
                strict_placeholder_paint=args.strict_placeholder_paint,
                keep_passable=canon_cities or None,
                city_blobs=city_blobs or None, city_line=mag,
                city_seeds=city_dots or None, city_seed_sep=MIN_ANCHOR_SEP,
                city_seed_cap=True,
                snap_extend_px=land_provinces.SNAP_EXTEND_PX,
                snap_trim_px=land_provinces.SNAP_TRIM_PX,
                line_band=land_provinces.barrier_mask(drawn, land, LINE_DILATE))
    except cells.CellError as e:
        raise SystemExit(f"impassable/cut error: {e}")
    n_land = int(land_lab.max())

    # Hand-drawn provinces (Chris, 2026-11-11): carved in after the cut, before the state
    # merges, so they take part in everything downstream like any other province.
    manual_rgba = sources.read_source_rgba(MANUAL_PROVINCES_SOURCE, allow_empty=True)
    if manual_rgba is not None and manual_rgba[..., 3].any():
        if manual_rgba.shape[:2] != (CANVAS_H, CANVAS_W):
            raise SystemExit(f"{MANUAL_PROVINCES_SOURCE}: expected {CANVAS_W}x{CANVAS_H}, got "
                             f"{manual_rgba.shape[1]}x{manual_rgba.shape[0]}")
        manual_masks = land_provinces.manual_province_components(manual_rgba, land, WRAP_X)
        try:
            land_lab, reg_of, is_placeholder, is_archipelago, is_impassable =                 land_provinces.apply_manual_provinces(
                    land_lab, reg_of, is_placeholder, is_archipelago, is_impassable, reg,
                    manual_masks, WRAP_X, args.min_area, log=lambda m: log(m, t0))
        except cells.CellError as e:
            raise SystemExit(f"{MANUAL_PROVINCES_SOURCE}: {e}")
        n_land = int(land_lab.max())
    del manual_rgba

    # Small-state prune. Applied to the finished cut, not to `reg` before it: the
    # provinces are then exactly what they would be without the sheet, and only
    # which state each belongs to changes. Merging before the cut would also turn a
    # mainland state joined to an island-override archipelago into one keep-whole
    # label, which the cut ships as a single province.
    if not merge_lines:
        log(f"state merges: {STATE_MERGES_SOURCE} not present locally or empty - no merges", t0)
    else:
        post_reg = np.where(land_lab > 0, reg_of[land_lab], 0)   # city blobs can move a province
        pairs, remap, groups, missed = merge_groups(post_reg, merge_lines, n_reg)
        if missed:
            raise SystemExit(f"{STATE_MERGES_SOURCE}: {len(missed)} prune line(s) have an end more "
                             f"than {land_provinces.STATE_MERGE_END_RADIUS} px from land: {missed[:6]}")
        try:
            check_merge_groups_agree(groups_pre, groups)
        except ValueError as e:
            raise SystemExit(f"{STATE_MERGES_SOURCE}: {e}")
        if groups:
            reg_ph = np.zeros(n_reg + 1, dtype=bool)
            reg_ph[reg_of[1:]] = is_placeholder[1:n_land + 1]
            mixed = [g for g in groups if len({bool(reg_ph[i]) for i in g}) > 1]
            if mixed:
                # Chris's call (2026-10-16): a merge across the scope line is
                # deliberate, so the whole merged state goes out of scope.
                mixed_regs = np.zeros(n_reg + 1, dtype=bool)
                for g in mixed:
                    mixed_regs[list(g)] = True
                is_placeholder[1:n_land + 1] |= mixed_regs[reg_of[1:n_land + 1]]
                log(f"state merges: {len(mixed)} merge(s) join in-scope land to out-of-scope land; "
                    f"both sides made out-of-scope (old region ids {mixed[:4]})", t0)
            # Every member's hub rows already competed for the merged state's slots
            # before the cut (plan_hub_seeds, #11763): nothing is dropped here.
            reg = remap[reg]
            reg_of = remap[reg_of]
        log(f"state merges: {len(pairs)} line(s) merge {sum(len(g) for g in groups)} state(s) "
            f"into {len(groups)}; {n_reg} -> {int(reg.max())} regions", t0)

    sea_lab = cells.read_labels(SEA_LABELS_PATH)
    if sea_lab.shape != (CANVAS_H, CANVAS_W):
        raise SystemExit(f"{SEA_LABELS_PATH}: expected {CANVAS_W}x{CANVAS_H}, got "
                         f"{sea_lab.shape[1]}x{sea_lab.shape[0]}")
    n_sea = int(sea_lab.max())
    log(f"{n_land} land provinces + {n_sea} sea provinces", t0)

    if not SEA_ZONES_INDEX_PATH.is_file():
        raise SystemExit(f"{SEA_ZONES_INDEX_PATH} not found — run mapgen/generate_sea_zones.py first")
    sea_zones_index = json.loads(SEA_ZONES_INDEX_PATH.read_text(encoding="utf-8"))
    sea_impassable = {int(c["label"]): bool(c.get("impassable", False))
                      for c in sea_zones_index["cells"]}
    if set(sea_impassable) != set(range(1, n_sea + 1)):
        raise SystemExit(
            f"{SEA_ZONES_INDEX_PATH.name} cells don't match {SEA_LABELS_PATH.name}'s "
            f"{n_sea} labels 1..{n_sea} — regenerate sea zones first"
        )

    # Lake province labels (board #3742), 1..K, one per connected lake body.
    if lake_mask is not None:
        lake_lab = lakes.label(lake_mask, WRAP_X)
        n_lake = int(lake_lab.max())
        log(f"{n_lake} lake provinces", t0)
    else:
        lake_lab = np.zeros_like(land_lab)
        n_lake = 0

    # Cross-consistency: the committed sea layer must tile exactly this mask's
    # navigable water (all water, minus any lakes), and the land cut exactly its
    # land. A stale sea/mask mismatch is a hard failure — regenerate sea_zones.png
    # — not a silently wrong bitmap.
    navigable = (~land & ~lake_mask) if lake_mask is not None else ~land
    if not np.array_equal(sea_lab > 0, navigable):
        raise SystemExit(
            f"{SEA_LABELS_PATH.name} does not tile this mask's navigable water: "
            f"{int((sea_lab > 0).sum()):,} sea px vs {int(navigable.sum()):,} navigable px "
            f"— regenerate mapgen/generate_sea_zones.py against the committed mask "
            f"(and lake companion)")
    if not np.array_equal(land_lab > 0, land):
        raise SystemExit("internal error: land provinces do not tile the land mask")
    if lake_mask is not None and not np.array_equal(lake_lab > 0, lake_mask):
        raise SystemExit("internal error: lake provinces do not tile the lake mask")

    # Combine into one label layer: land 1..N, sea N+1..N+M, lake N+M+1..N+M+K.
    labels = lakes.assemble(land_lab, sea_lab, lake_lab, n_land, n_sea)

    # Stable colour + id per province (board #3705). A province's identity IS its
    # provinces.png hex colour, so a regen that touches only a few provinces must
    # NOT reshuffle the colour/id of every province after it in raster order. The
    # committed provinces.png + index ARE the persisted authority: each new label is
    # overlap-matched (same-kind, land+sea+lake) to the committed province it most
    # overlaps — a geometry-unchanged province overlaps its committed twin 100% and
    # keeps its colour+id; genuinely-new geometry gets a fresh colour (reserving ALL
    # committed colours) + a fresh id from a monotonic high-water; a removed province
    # is gap-tolerantly retired. --reassign (or no committed bitmap: the first
    # generation and every fixture) re-allocates fresh in label order, id == label,
    # byte-identical to the pre-#3705 generator. Read the committed bitmap FULLY
    # before writing the new one — PROVINCES_PATH is both input and output.
    total = n_land + n_sea + n_lake
    kind_of_label = [""] * (total + 1)
    for lab in range(1, n_land + 1):
        kind_of_label[lab] = "land"
    for lab in range(n_land + 1, n_land + n_sea + 1):
        kind_of_label[lab] = "sea"
    for lab in range(n_land + n_sea + 1, total + 1):
        kind_of_label[lab] = "lake"

    committed_rgb = None
    committed_cells = None
    committed_high_water = None
    if not args.reassign and PROVINCES_PATH.is_file() and INDEX_PATH.is_file():
        committed_rgb = raster.read_rgb_png(PROVINCES_PATH)
        if committed_rgb.shape[:2] != (CANVAS_H, CANVAS_W):
            raise SystemExit(
                f"{PROVINCES_PATH.name}: committed bitmap is {committed_rgb.shape[1]}x"
                f"{committed_rgb.shape[0]}, expected {CANVAS_W}x{CANVAS_H} — regenerate the "
                f"mask/sea layer first, or pass --reassign to re-allocate colours fresh")
        committed_index = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        committed_cells = committed_index["cells"]
        committed_high_water = committed_index.get("id_high_water")
        log(f"honouring committed {PROVINCES_PATH.name} ({len(committed_cells)} provinces) "
            f"for stable colours/ids", t0)
    else:
        log("no committed bitmap honoured — allocating colours/ids fresh in label order "
            f"({'--reassign' if args.reassign else 'no committed provinces.png/index'})", t0)

    palette, ids, id_high_water = province_ids.assign(
        labels, kind_of_label, committed_rgb, committed_cells, map_config.SEED,
        reassign=args.reassign, committed_high_water=committed_high_water)
    rgb = palette[labels]

    # Persist the anchor -> seeded-province index (#3665): the single authority the
    # hub pick (generate_land_regions.py) and validate_map.py read, so neither
    # re-resolves an anchor from the bitmap and disagrees with the cut. Written only
    # when the worksheet exists; everything above reads none of it, so provinces.png
    # / provinces_index.json stay byte-identical to a no-worksheet run.
    if hub_rows:
        hub_index = {"canvas": [CANVAS_W, CANVAS_H], "source": HUB_WORKSHEET_CONFIG.name,
                     "hubs": hub_index_entries(hub_rows, land_lab, reg_of, palette, promoted),
                     "unplaced": unplaced_index_entries(unplaced)}
        HUB_ANCHORS_INDEX_PATH.write_text(json.dumps(hub_index, indent=1) + "\n", encoding="utf-8")
        log(f"wrote {HUB_ANCHORS_INDEX_PATH.relative_to(REPO_ROOT)}  ({len(hub_rows)} hub(s), "
            f"{len(unplaced)} unplaced)", t0)

    # Canon-city anchor -> province (#3704). Only written when paint exists; the
    # validator proves each city's province is passable and reachable.
    if impassable is not None and canon_cities:
        city_index = {"canvas": [CANVAS_W, CANVAS_H], "source": CITIES_SOURCE,
                      "cities": []}
        for ax, ay in canon_cities:
            plab = int(land_lab[ay, ax])
            pcol = tuple(int(v) for v in palette[plab]) if plab > 0 else None
            city_index["cities"].append({
                "name": f"city ({ax}, {ay})",
                "anchor": [int(ax), int(ay)],
                "province_label": plab,
                "province_hex": raster.color_to_hex(pcol) if pcol else None,
                "impassable": bool(plab > 0 and is_impassable[plab]),
            })
        CANON_CITY_PROVINCES_INDEX_PATH.write_text(
            json.dumps(city_index, indent=1) + "\n", encoding="utf-8")
        log(f"wrote {CANON_CITY_PROVINCES_INDEX_PATH.relative_to(REPO_ROOT)}  "
            f"({len(canon_cities)} city dot(s))", t0)

    PROVINCES_PATH.parent.mkdir(parents=True, exist_ok=True)
    raster.write_rgb_png(PROVINCES_PATH, rgb)
    log(f"wrote {PROVINCES_PATH.relative_to(REPO_ROOT)}  "
        f"({total} provinces, {CANVAS_W}x{CANVAS_H} RGB)", t0)

    # Per-province index. Coastal is computed per kind: a land province is coastal
    # if it touches NAVIGABLE water, a sea province if it touches land. With lakes
    # present, a lake is held out of "water" on both sides of this test — it is
    # land-locked and stateless (no naval_exit_id, no port), so a land province
    # bordering only a lake must not read as coastal (board #3742 follow-up: this
    # used to fold lake-adjacency into land_coastal, which silently produced a
    # region flagged coastal with no bordering sea state for generate_land_regions
    # to resolve a naval exit against). Byte-identical when no lake mask.
    areas = np.bincount(labels.ravel(), minlength=total + 1)
    navigable_water = (~land & ~lake_mask) if lake_mask is not None else ~land
    land_side = (land | lake_mask) if lake_mask is not None else land
    land_coastal = cells.coastal_labels(land_lab, land_side, WRAP_X)
    sea_coastal = cells.coastal_labels(sea_lab, navigable_water, WRAP_X)
    # A lake touches land by definition; computed for schema symmetry (informational).
    lake_coastal = (cells.coastal_labels(lake_lab, lake_mask, WRAP_X)
                    if lake_mask is not None else np.zeros(1, dtype=bool))

    # Provinces share ONE continuous id space, exactly as vanilla's definition.csv
    # does — a province id is a unique gap-tolerant handle, and the bitmap colour is
    # the real key. Both `color` and `id` per cell come from province_ids.assign
    # (board #3705): a geometry-unchanged province keeps its committed colour+id, so
    # neither is a raster-order ordinal any more (the old `id == label` per-kind
    # bands are retired — the `sea_id_start = n_land + 1` band was the direct cause
    # of every sea id shifting whenever the land count changed). The single monotonic
    # `id_high_water` (persisted in the header below) is the next unused id.
    entries = []
    n_placeholder = 0
    n_archipelago = 0
    n_impassable = 0
    for lab in range(1, n_land + 1):
        color = tuple(int(v) for v in palette[lab])
        # Out-of-scope far continents are kept whole but emitted PASSABLE: Vic3
        # stacks every hub on one province (vanilla STATE_DELAWARE/STATE_BUKOVINA),
        # so a landmass boots as a legal one-province state. The out-of-scope
        # signal is preserved separately as `placeholder` for downstream state
        # emission; `impassable` now honestly means impassable and is uniformly
        # False on land.
        placeholder = bool(is_placeholder[lab]) if lab < len(is_placeholder) else False
        n_placeholder += placeholder
        # Genuinely non-contiguous (several islands under one label, from a
        # deliberate island-override merge) — legal per vanilla precedent (e.g.
        # Micronesia's province colour spans 23 disconnected blobs), so
        # validate_map.py reads this flag to tell it apart from a torn province.
        archipelago = bool(is_archipelago[lab]) if lab < len(is_archipelago) else False
        n_archipelago += archipelago
        impass = bool(is_impassable[lab]) if lab < len(is_impassable) else False
        n_impassable += impass
        entries.append({
            "label": lab,
            "kind": "land",
            "color": color,
            "hex": raster.color_to_hex(color),
            "id": int(ids[lab]),  # stable committed id, or fresh from the high-water
            "area": int(areas[lab]),
            "coastal": bool(land_coastal[lab]) if lab < len(land_coastal) else False,
            "impassable": impass,  # cut from the impassable-terrain paint (#3704)
            "placeholder": placeholder,  # out-of-scope land kept whole, undetailed
            "archipelago": archipelago,  # several islands merged under one label
        })
    for s in range(1, n_sea + 1):
        lab = n_land + s
        color = tuple(int(v) for v in palette[lab])
        entries.append({
            "label": lab,
            "kind": "sea",
            "color": color,
            "hex": raster.color_to_hex(color),
            "id": int(ids[lab]),  # stable committed id, or fresh from the high-water
            "area": int(areas[lab]),
            "coastal": bool(sea_coastal[s]) if s < len(sea_coastal) else False,
            "impassable": sea_impassable[s],  # from sea_zones_index.json (config-driven)
            "placeholder": False,  # schema symmetry with land entries
            "archipelago": False,  # schema symmetry with land entries
        })
    # Lake provinces (board #3742), labels N+M+1..N+M+K, ids continuing the one
    # shared id space after the sea band. Stateless inland water: declared only in
    # default.map's `lakes` block, never in a state region (validate_map's
    # _check_lakes_stateless / _check_bitmap_state_crosscheck encode that). Marked
    # impassable (inland, non-navigable; harmless as no state ever lists them).
    # The world ocean is the navigable water — exactly the sea provinces, which
    # tile it (asserted above) — so its area is the sum of the sea province areas
    # and equals lakes.classify's own ocean_area. Persist each lake's fraction of
    # it (board #3742 Phase B) so the sealed-strait guard is legible in the index
    # itself and re-checkable offline by validate_map._warn_lakes_oversized rather
    # than living only in generate_coastline_mask.py stdout.
    ocean_area = int(areas[n_land + 1:n_land + n_sea + 1].sum())
    for k in range(1, n_lake + 1):
        lab = n_land + n_sea + k
        color = tuple(int(v) for v in palette[lab])
        entries.append({
            "label": lab,
            "kind": "lake",
            "color": color,
            "hex": raster.color_to_hex(color),
            "id": int(ids[lab]),  # stable committed id, or fresh from the high-water
            "area": int(areas[lab]),
            "ocean_area_fraction": round(int(areas[lab]) / ocean_area, 6) if ocean_area else 0.0,
            "coastal": bool(lake_coastal[k]) if k < len(lake_coastal) else False,
            "impassable": True,  # inland non-navigable water (stateless; informational)
            "placeholder": False,  # schema symmetry with land/sea entries
            "archipelago": False,  # schema symmetry with land/sea entries
        })

    index = {
        "canvas": [CANVAS_W, CANVAS_H],
        "source": STATE_REGIONS_SOURCE,
        "sea_source": SEA_LABELS_PATH.name,
        "lake_source": LAKE_MASK_PATH.name if lake_mask is not None else None,
        "land_provinces": n_land,
        "sea_provinces": n_sea,
        "lake_provinces": n_lake,
        "impassable_land_provinces": n_impassable,  # from the impassable layer (#3704)
        "impassable_sea_provinces": sum(sea_impassable.values()),  # from sea_zones.json config
        "placeholder_land_provinces": n_placeholder,  # out-of-scope land kept whole
        "archipelago_land_provinces": n_archipelago,  # islands merged by an override circle
        # Board #3705: the per-kind id bands (land_id_start/sea_id_start/lake_id_start)
        # are retired — id is a stable, gap-tolerant handle carried across regens by
        # province_ids.assign, not a raster-order ordinal. id_high_water is the next
        # unused id (seeds fresh-id allocation on the next regen so a retired id is
        # never resurrected).
        "id_high_water": int(id_high_water),
        "cells": entries,
    }
    INDEX_PATH.write_text(json.dumps(index, indent=1) + "\n", encoding="utf-8")
    log(f"wrote {INDEX_PATH.relative_to(REPO_ROOT)}", t0)

    # Persist the land province -> state-region grouping that subdivide already
    # computed in reg_of and used to throw away. #2930 emits land state_regions/*.txt
    # from this — the land mirror of sea_zones_index.json. Region-keyed, carrying
    # province LABELS only; provinces_index.json stays the colour authority. This
    # block writes a SEPARATE file and reads nothing above, so provinces.png and
    # provinces_index.json are byte-identical whether or not it runs.
    reg_count = int(reg.max())
    reg_areas = np.bincount(reg.ravel(), minlength=reg_count + 1)
    groups: dict[int, list[int]] = {}
    for lab in range(1, n_land + 1):
        groups.setdefault(int(reg_of[lab]), []).append(lab)
    # Totality, asserted on the REAL data at generation time (validate_map.py
    # --province-bitmap does not read this file, so a broken grouping must fail
    # loudly here): every land province lands in exactly one region, and every
    # region 1..R is populated.
    grouped = sorted(p for members in groups.values() for p in members)
    if grouped != list(range(1, n_land + 1)):
        raise SystemExit(
            f"land region grouping is not total: {len(grouped)} grouped provinces "
            f"vs {n_land} land provinces")
    if set(groups) != set(range(1, reg_count + 1)):
        raise SystemExit(
            f"land region grouping skips or invents a region id: got {sorted(groups)}, "
            f"expected 1..{reg_count}")
    region_cells = []
    n_drawn_regions = 0
    for r in range(1, reg_count + 1):
        members = sorted(groups[r])
        # A region is wholly drawn or wholly placeholder (a magenta barrier cannot
        # cross water, so a region nests in one landmass); all == any here.
        placeholder = all(bool(is_placeholder[lab]) for lab in members)
        n_drawn_regions += not placeholder
        region_cells.append({
            "region": r,
            "kind": "placeholder" if placeholder else "drawn",
            "area": int(reg_areas[r]),
            "provinces": members,
        })
    land_regions = {
        "canvas": [CANVAS_W, CANVAS_H],
        "source": STATE_REGIONS_SOURCE,
        "land_provinces": n_land,
        "regions": reg_count,
        "drawn_regions": n_drawn_regions,
        "placeholder_regions": reg_count - n_drawn_regions,
        "cells": region_cells,
    }
    LAND_REGIONS_INDEX_PATH.write_text(json.dumps(land_regions, indent=1) + "\n", encoding="utf-8")
    log(f"wrote {LAND_REGIONS_INDEX_PATH.relative_to(REPO_ROOT)} "
        f"({reg_count} regions: {n_drawn_regions} drawn, "
        f"{reg_count - n_drawn_regions} placeholder)", t0)

    land_areas = areas[1:n_land + 1]
    log(f"done: {n_land} land provinces ({n_placeholder} out-of-scope passable placeholders, "
        f"{n_archipelago} island-override archipelagos) "
        f"(area min {int(land_areas.min()):,} / median {int(np.median(land_areas)):,} / "
        f"max {int(land_areas.max()):,} px), {n_sea} sea provinces, {n_lake} lake provinces", t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
