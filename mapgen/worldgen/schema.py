"""Geometry-data schema — the reproducibility contract between phases.

The whole world is hand-encoded (from published cartography, logged in
``mapgen/PROVENANCE.md``) as committed JSON under ``geometry/``; the generators
rasterize it. This module defines and **validates on load** every geometry file
the later phases consume, so a malformed hand-edit fails loudly at load time
rather than producing a subtly-wrong bitmap.

Geometry layout (real world and the ``mapgen/fixtures/`` synthetic world share it)::

    <geometry_dir>/
        coastlines/<macro>.json     # landmass polygons  (the land/sea boundary)
        relief.json                 # sea level, ridges, falloff, noise params
        rivers.json                 # named river polylines
        states/<macro>.json         # state-cell partition (land + sea zones)

Coordinates are in ``provinces.png`` canvas space (P2/P3 share the same canvas).
A polygon whose x extends past the canvas width encodes a shape that wraps the
``x=0`` seam (see ``raster.rasterize_polygon``).

This module also defines the **upstream source-registration schema**
(:class:`SourceRegistration`) the source-driven ingestion stage consumes: how
each committed ``mapgen/registration/<source>.json`` places a reference image onto
the canvas — projection kind, hand-picked control points (source px <-> canvas
px), crop, target footprint, and compositing precedence. It is validated on load
exactly like the geometry schema above; the *dimensioned* cross-checks (control
points inside the source image, footprint inside the canvas, source present in
the SHA-256 manifest) live in ``worldgen/sources.py``, mirroring how
``validate_map`` — not this module — owns the engine-invariant checks.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

Point = tuple[float, float]


class SchemaError(ValueError):
    """Raised when a geometry file violates the schema."""


# ---------------------------------------------------------------------------
# Low-level validators
# ---------------------------------------------------------------------------

def _require(mapping: dict, key: str, ctx: str):
    if not isinstance(mapping, dict):
        raise SchemaError(f"{ctx}: expected an object, got {type(mapping).__name__}")
    if key not in mapping:
        raise SchemaError(f"{ctx}: missing required field '{key}'")
    return mapping[key]


def _as_str(value, ctx: str) -> str:
    if not isinstance(value, str):
        raise SchemaError(f"{ctx}: expected a string, got {type(value).__name__}")
    return value


def _as_bool(value, ctx: str) -> bool:
    if not isinstance(value, bool):
        raise SchemaError(f"{ctx}: expected a boolean, got {type(value).__name__}")
    return value


def _as_number(value, ctx: str) -> float:
    # bool is a subclass of int — reject it explicitly so `true` isn't read as 1.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SchemaError(f"{ctx}: expected a number, got {type(value).__name__}")
    return float(value)


def _as_int(value, ctx: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise SchemaError(f"{ctx}: expected an integer, got {type(value).__name__}")
    return value


def _as_point(value, ctx: str) -> Point:
    if (not isinstance(value, (list, tuple))) or len(value) != 2:
        raise SchemaError(f"{ctx}: expected a [x, y] pair, got {value!r}")
    return (_as_number(value[0], f"{ctx}[0]"), _as_number(value[1], f"{ctx}[1]"))


def _as_polygon(value, ctx: str, min_points: int = 3) -> list[Point]:
    if not isinstance(value, (list, tuple)):
        raise SchemaError(f"{ctx}: expected a list of points, got {type(value).__name__}")
    pts = [_as_point(p, f"{ctx}[{i}]") for i, p in enumerate(value)]
    if len(pts) < min_points:
        raise SchemaError(f"{ctx}: expected at least {min_points} points, got {len(pts)}")
    return pts


def _as_bbox(value, ctx: str) -> tuple[float, float, float, float]:
    """An axis-aligned pixel box ``[x0, y0, x1, y1]`` with a non-negative origin
    and ``x0 < x1``, ``y0 < y1``. Used by the source-registration schema for
    crops (source px) and footprints (canvas px)."""
    if (not isinstance(value, (list, tuple))) or len(value) != 4:
        raise SchemaError(f"{ctx}: expected [x0, y0, x1, y1], got {value!r}")
    x0, y0, x1, y1 = (_as_number(value[i], f"{ctx}[{i}]") for i in range(4))
    if x0 < 0 or y0 < 0:
        raise SchemaError(f"{ctx}: box origin must be non-negative, got ({x0}, {y0})")
    if x1 <= x0 or y1 <= y0:
        raise SchemaError(f"{ctx}: expected x0<x1 and y0<y1, got ({x0}, {y0}, {x1}, {y1})")
    return (x0, y0, x1, y1)


# ---------------------------------------------------------------------------
# Coastlines
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Landmass:
    """One landmass polygon. ``holes`` are inland seas cut out of it."""

    name: str
    outer: list[Point]
    holes: list[list[Point]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "Landmass":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        outer = _as_polygon(_require(d, "outer", ctx), f"{ctx}.outer")
        holes_raw = d.get("holes", [])
        if not isinstance(holes_raw, list):
            raise SchemaError(f"{ctx}.holes: expected a list, got {type(holes_raw).__name__}")
        holes = [_as_polygon(h, f"{ctx}.holes[{i}]") for i, h in enumerate(holes_raw)]
        return cls(name=name, outer=outer, holes=holes)


def load_coastline_file(path: Path) -> list[Landmass]:
    ctx = path.name
    data = _load_json(path)
    landmasses_raw = _require(data, "landmasses", ctx)
    if not isinstance(landmasses_raw, list) or not landmasses_raw:
        raise SchemaError(f"{ctx}.landmasses: expected a non-empty list")
    return [Landmass.from_dict(m, f"{ctx}.landmasses[{i}]") for i, m in enumerate(landmasses_raw)]


# ---------------------------------------------------------------------------
# Relief
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Ridge:
    name: str
    polyline: list[Point]
    height: float

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "Ridge":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        polyline = _as_polygon(_require(d, "polyline", ctx), f"{ctx}.polyline", min_points=2)
        height = _as_number(_require(d, "height", ctx), f"{ctx}.height")
        return cls(name=name, polyline=polyline, height=height)


@dataclass(frozen=True)
class Relief:
    sea_level: float
    coastal_falloff: float
    noise: dict
    ridges: list[Ridge]

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "Relief":
        sea_level = _as_number(_require(d, "sea_level", ctx), f"{ctx}.sea_level")
        coastal_falloff = _as_number(_require(d, "coastal_falloff", ctx), f"{ctx}.coastal_falloff")
        noise = _require(d, "noise", ctx)
        if not isinstance(noise, dict):
            raise SchemaError(f"{ctx}.noise: expected an object, got {type(noise).__name__}")
        ridges_raw = d.get("ridges", [])
        if not isinstance(ridges_raw, list):
            raise SchemaError(f"{ctx}.ridges: expected a list, got {type(ridges_raw).__name__}")
        ridges = [Ridge.from_dict(r, f"{ctx}.ridges[{i}]") for i, r in enumerate(ridges_raw)]
        return cls(sea_level=sea_level, coastal_falloff=coastal_falloff, noise=noise, ridges=ridges)


def load_relief(path: Path) -> Relief:
    return Relief.from_dict(_load_json(path), path.name)


# ---------------------------------------------------------------------------
# Rivers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class River:
    name: str
    polyline: list[Point]

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "River":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        polyline = _as_polygon(_require(d, "polyline", ctx), f"{ctx}.polyline", min_points=2)
        return cls(name=name, polyline=polyline)


def load_rivers(path: Path) -> list[River]:
    ctx = path.name
    data = _load_json(path)
    rivers_raw = _require(data, "rivers", ctx)
    if not isinstance(rivers_raw, list):
        raise SchemaError(f"{ctx}.rivers: expected a list, got {type(rivers_raw).__name__}")
    return [River.from_dict(r, f"{ctx}.rivers[{i}]") for i, r in enumerate(rivers_raw)]


# ---------------------------------------------------------------------------
# River streams (the committed geometry generate_rivers.py rasterizes)
# ---------------------------------------------------------------------------
#
# ``River`` above is the P1 name+polyline stub. A Vic3 ``rivers.png`` needs more
# than a polyline: every stream has a *source* end and a *mouth* end, the mouth is
# either the open sea or a confluence into another stream, and the rendered width
# is an index into vanilla's blue ramp. ``RiverStream`` carries exactly that, and
# nothing the engine does not consume — the flow topology the generator must get
# right to produce a valid bitmap.

#: Vanilla's rivers.png blue width ramp (measured from game/map_data/rivers.png).
#: A stream's ``width`` names its *widest* (downstream) index; the generator ramps
#: up to it from the narrowest so a river visibly grows toward its mouth, exactly
#: as vanilla's rivers do (source 3 -> 4 -> 6 -> 8).
RIVER_WIDTH_RAMP = (3, 4, 6, 8)
#: ``sea`` = reaches open water (ocean, or a lake shore — the last pixel touches
#: water); ``confluence`` = joins another stream (marked red); ``endorheic`` =
#: dries up inland with no outlet (a marsh/desert sink, board #3742/#3703) — the
#: river simply ends, no mouth marker and no water-adjacency requirement.
RIVER_MOUTHS = ("sea", "confluence", "endorheic")
#: A stream's upstream end: ``source`` = a headwater spring (green pixel, index 0);
#: ``split`` = a distributary branching off a larger river at a divergence (yellow
#: pixel, index 2, board #3703) — the mirror of a ``confluence`` mouth. Its first
#: pixel sits beside the trunk it leaves, and it is not a spring, so it carries no
#: inland-source requirement.
RIVER_HEADS = ("source", "split")


@dataclass(frozen=True)
class RiverStream:
    """One river or tributary: an ordered polyline from its head to its mouth.

    ``points`` run **upstream-first**: ``points[0]`` is the head pixel, ``points[-1]``
    the mouth. ``head`` is ``"source"`` (a green spring) or ``"split"`` (a yellow
    distributary branching off another river). ``mouth`` is ``"sea"`` (the last
    pixel must reach open water), ``"confluence"`` (it lands red on another stream,
    joined) or ``"endorheic"`` (it dries up inland, no marker). ``width`` is the
    downstream width index, one of :data:`RIVER_WIDTH_RAMP`.
    """

    name: str
    points: list[Point]
    mouth: str
    width: int
    head: str = "source"
    #: When True the rasterizer waives the "a source must be inland" rule for this
    #: stream — set only by a manual ``river_overrides.json`` flow override, where
    #: the user has deliberately made a coastal endpoint the source (board #3703).
    coastal_source: bool = False

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None) -> "RiverStream":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        ctx = f"{ctx}({name})"
        points = _as_polygon(_require(d, "points", ctx), f"{ctx}.points", min_points=2)
        mouth = _as_str(_require(d, "mouth", ctx), f"{ctx}.mouth")
        if mouth not in RIVER_MOUTHS:
            raise SchemaError(f"{ctx}.mouth: expected one of {RIVER_MOUTHS}, got '{mouth}'")
        head = _as_str(d.get("head", "source"), f"{ctx}.head")
        if head not in RIVER_HEADS:
            raise SchemaError(f"{ctx}.head: expected one of {RIVER_HEADS}, got '{head}'")
        width = _as_int(_require(d, "width", ctx), f"{ctx}.width")
        if width not in RIVER_WIDTH_RAMP:
            raise SchemaError(f"{ctx}.width: expected one of {RIVER_WIDTH_RAMP}, got {width}")

        # Bounds-check against the canvas when it is known. Without this a
        # mistyped vertex is silently dropped by the rasterizer's clip, leaving a
        # river that teleports across the gap — which passes every downstream
        # check because none of them assert contiguity. Fail loudly at load
        # instead, matching how ControlPoint rejects impossible coordinates.
        if canvas is not None:
            cw, ch = canvas
            for i, (px, py) in enumerate(points):
                if not (0 <= px <= cw and 0 <= py <= ch):
                    raise SchemaError(
                        f"{ctx}.points[{i}]: ({px}, {py}) is outside the canvas {cw}x{ch}"
                    )
        return cls(name=name, points=points, mouth=mouth, width=width, head=head)


def load_river_streams(path: Path, canvas: tuple[int, int] | None = None) -> list[RiverStream]:
    ctx = path.name
    data = _load_json(path)
    streams_raw = _require(data, "streams", ctx)
    if not isinstance(streams_raw, list) or not streams_raw:
        raise SchemaError(f"{ctx}.streams: expected a non-empty list")
    streams = [RiverStream.from_dict(s, f"{ctx}.streams[{i}]", canvas)
               for i, s in enumerate(streams_raw)]
    names = [s.name for s in streams]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise SchemaError(f"{ctx}: duplicate stream names {sorted(dupes)}")
    return streams


# ---------------------------------------------------------------------------
# Canon river names (the anchor-keyed naming input generate_rivers.py reads, #3703)
# ---------------------------------------------------------------------------
#
# The river geometry is *traced* (a pure-blue line network on the canvas), not
# authored as polylines, so names cannot ride on the stream objects the way
# ``RiverStream`` above carries them. Instead a small hand-authored file pins each
# canon river NAME to an ``anchor`` pixel on its drawn line — the same
# canvas-anchor idiom as the hub worksheet — and the
# generator resolves each anchor to exactly one extracted stream. Naming is
# **opt-in**: the engine has no river names, so a stream needs a name only if a
# downstream item (#3677 economics, #3687 traits) references that specific river
# through ``rivers_index.json``. ``width`` / ``mouth`` are optional per-river
# overrides (``mouth`` must agree with the traced topology or it is rejected).

@dataclass(frozen=True)
class CanonRiverName:
    """One canon river: a display name pinned to an ``anchor`` pixel on its line.

    ``anchor`` is a single canvas ``[x, y]`` pixel (bounds-checked exactly like
    :class:`HubRow.anchor`). ``width`` optionally overrides the
    Strahler-derived render width (one of :data:`RIVER_WIDTH_RAMP`); ``mouth``
    optionally pins the mouth kind (one of :data:`RIVER_MOUTHS`) and must match
    the traced topology.
    """

    name: str
    anchor: tuple[int, int]
    width: int | None
    mouth: str | None
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> "CanonRiverName":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        ctx = f"{ctx}({name})"
        (anchor,) = _as_seed_list([_require(d, "anchor", ctx)], f"{ctx}.anchor", canvas)
        width = d.get("width")
        if width is not None:
            width = _as_int(width, f"{ctx}.width")
            if width not in RIVER_WIDTH_RAMP:
                raise SchemaError(f"{ctx}.width: expected one of {RIVER_WIDTH_RAMP}, got {width}")
        mouth = d.get("mouth")
        if mouth is not None:
            mouth = _as_str(mouth, f"{ctx}.mouth")
            if mouth not in RIVER_MOUTHS:
                raise SchemaError(f"{ctx}.mouth: expected one of {RIVER_MOUTHS}, got '{mouth}'")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(name=name, anchor=anchor, width=width, mouth=mouth, note=note)


def load_canon_river_names(path: Path, canvas: tuple[int, int] | None = None
                           ) -> list[CanonRiverName]:
    """Load + validate the committed canon-river names file (authored order kept).

    Bounds-checks every anchor against ``canvas`` when known, rejects a duplicate
    river name and a duplicate anchor pixel (two names on one pixel is a silent
    authoring bug, the rule the sea-zone / hub loaders use). Region-aware checks
    (an anchor resolving to exactly one stream) need the extracted network and are
    enforced by ``river_network.extract_streams``, not here.
    """
    ctx = path.name
    data = _load_json(path)
    rivers_raw = _require(data, "rivers", ctx)
    if not isinstance(rivers_raw, list) or not rivers_raw:
        raise SchemaError(f"{ctx}.rivers: expected a non-empty list")
    rivers = [CanonRiverName.from_dict(r, f"{ctx}.rivers[{i}]", canvas)
              for i, r in enumerate(rivers_raw)]
    names = [r.name for r in rivers]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise SchemaError(f"{ctx}: duplicate river names {sorted(dupes)}")
    seen: dict[tuple[int, int], str] = {}
    for r in rivers:
        if r.anchor in seen:
            raise SchemaError(
                f"{ctx}: anchor pixel {list(r.anchor)} is claimed by both "
                f"'{seen[r.anchor]}' and '{r.name}' — anchors must be unique"
            )
        seen[r.anchor] = r.name
    return rivers


# ---------------------------------------------------------------------------
# River source layers (the optional multi-layer trace declaration, #3703)
# ---------------------------------------------------------------------------
#
# By default the river generator reads a single canvas-native blue trace
# (``terraqueous_globe_reprojected - full.ora#rivers``, via
# ``mapgen/config/source_layers.json``'s ``rivers`` key, 1:1 with the canvas, no
# registration). ``river_sources.json`` optionally declares several layers to
# union — each either ``canvas`` (already canvas-space, read as-is) or
# ``registered`` (blue traced on an unwarped registered crop's own frame, warped
# onto the canvas through that crop's committed registration). The file is only
# needed when there is more than one trace, or a trace in a source frame.

@dataclass(frozen=True)
class RiverSourceLayer:
    """One river trace layer: a source ``file`` and how it lands on the canvas.

    ``mode`` is ``canvas`` (1:1, no warp) or ``registered`` (warped through
    ``registration``, the stem of a committed ``mapgen/registration/<name>.json``).
    """

    file: str
    mode: str
    registration: str | None

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "RiverSourceLayer":
        file = _as_str(_require(d, "file", ctx), f"{ctx}.file")
        if not file:
            raise SchemaError(f"{ctx}.file: must be a non-empty string")
        ctx = f"{ctx}({file})"
        mode = _as_str(_require(d, "mode", ctx), f"{ctx}.mode")
        if mode not in ("canvas", "registered"):
            raise SchemaError(f"{ctx}.mode: expected 'canvas' or 'registered', got '{mode}'")
        registration = d.get("registration")
        if mode == "registered":
            registration = _as_str(_require(d, "registration", ctx), f"{ctx}.registration")
            if not registration:
                raise SchemaError(f"{ctx}.registration: a registered layer needs a registration name")
        elif registration is not None:
            registration = _as_str(registration, f"{ctx}.registration")
        return cls(file=file, mode=mode, registration=registration)


def load_river_sources(path: Path) -> list[RiverSourceLayer]:
    """Load + validate the committed river-source-layer declaration (order kept —
    it is the union order; layers are OR-ed so order is cosmetic but preserved)."""
    ctx = path.name
    data = _load_json(path)
    layers_raw = _require(data, "layers", ctx)
    if not isinstance(layers_raw, list) or not layers_raw:
        raise SchemaError(f"{ctx}.layers: expected a non-empty list")
    return [RiverSourceLayer.from_dict(la, f"{ctx}.layers[{i}]") for i, la in enumerate(layers_raw)]


# ---------------------------------------------------------------------------
# River flow-direction overrides (the manual escape hatch, #3703)
# ---------------------------------------------------------------------------
#
# The generator orients each drawn river network into a flow DAG automatically
# (rank = distance-to-sea, then elevation, then pixel). A few networks can't be
# oriented from the drawing alone — most often a channel whose *both* ends reach
# the sea, so it has no inland headwater to flow down from. Rather than guess,
# the generator reports it, and the user pins its flow here: a compass direction
# the river drains toward. The endpoint furthest that way becomes the mouth, the
# opposite end the source (coastal or not), and the sourceless-channel check is
# waived for it. A hand-authored, regenerate-through input (the
# canvas-anchor idiom) — never inferred from the drawing.

#: The eight compass directions an override may name.
RIVER_FLOW_DIRS = ("N", "S", "E", "W", "NE", "NW", "SE", "SW")


@dataclass(frozen=True)
class RiverOverride:
    """A manual flow direction for one river, identified by an ``anchor`` pixel on
    its drawn line. ``flow`` is one of :data:`RIVER_FLOW_DIRS`; the river's mouth
    is set to the endpoint furthest that way."""

    anchor: tuple[int, int]
    flow: str
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None) -> "RiverOverride":
        (anchor,) = _as_seed_list([_require(d, "anchor", ctx)], f"{ctx}.anchor", canvas)
        flow = _as_str(_require(d, "flow", ctx), f"{ctx}.flow").upper()
        if flow not in RIVER_FLOW_DIRS:
            raise SchemaError(f"{ctx}.flow: expected one of {RIVER_FLOW_DIRS}, got '{flow}'")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(anchor=anchor, flow=flow, note=note)


def load_river_overrides(path: Path, canvas: tuple[int, int] | None = None) -> list[RiverOverride]:
    """Load + validate the committed river flow-direction overrides (authored order
    kept), rejecting a duplicate anchor pixel (the sea-zone/hub uniqueness rule)."""
    ctx = path.name
    data = _load_json(path)
    ovr_raw = _require(data, "overrides", ctx)
    if not isinstance(ovr_raw, list) or not ovr_raw:
        raise SchemaError(f"{ctx}.overrides: expected a non-empty list")
    overrides = [RiverOverride.from_dict(o, f"{ctx}.overrides[{i}]", canvas)
                 for i, o in enumerate(ovr_raw)]
    seen: set[tuple[int, int]] = set()
    for o in overrides:
        if o.anchor in seen:
            raise SchemaError(f"{ctx}: anchor {list(o.anchor)} appears in more than one override")
        seen.add(o.anchor)
    return overrides


# ---------------------------------------------------------------------------
# Inland lakes (the enclosed-water keep-list the land/sea mask generator reads)
# ---------------------------------------------------------------------------
#
# The Terraqueous globe draws rivers in ocean-blue and floods some marshes to a
# shallow-ocean tone, so the classifier leaves hundreds of enclosed (non-ocean-
# connected) "lakes" the map does not mean. ``generate_heightmap.py`` fills every
# enclosed water body to land EXCEPT the genuine ones listed here — identified by
# a stable interior *seed pixel* rather than an area threshold (a size cut cannot
# separate the 14k-px false Marshes-of-Madness blob from a ~4k-px real lake) or a
# component index (labels are not stable across regenerations).

@dataclass(frozen=True)
class InlandLake:
    """One enclosed water body to keep as water.

    ``seed`` is a guaranteed-interior water pixel (canvas px, integer) naming the
    body's connected component. ``kind`` is ``lake`` (an impassable lake
    downstream in S3b) or ``sea`` (an ocean-connected navigable sea zone modelled
    like Ulthuan's Inner Sea). The binary land/sea mask keeps every listed body
    identically as water; ``kind`` only records the distinction the later
    default.map / states pass consumes.
    """

    name: str
    seed: tuple[int, int]
    kind: str
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None) -> "InlandLake":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        ctx = f"{ctx}({name})"
        seed_raw = _require(d, "seed", ctx)
        if (not isinstance(seed_raw, (list, tuple))) or len(seed_raw) != 2:
            raise SchemaError(f"{ctx}.seed: expected an [x, y] pixel pair, got {seed_raw!r}")
        sx = _as_int(seed_raw[0], f"{ctx}.seed[0]")
        sy = _as_int(seed_raw[1], f"{ctx}.seed[1]")
        if sx < 0 or sy < 0:
            raise SchemaError(f"{ctx}.seed: pixel coords must be non-negative, got ({sx}, {sy})")
        if canvas is not None:
            cw, ch = canvas
            if not (0 <= sx < cw and 0 <= sy < ch):
                raise SchemaError(f"{ctx}.seed: ({sx}, {sy}) is outside the canvas {cw}x{ch}")
        kind = _as_str(_require(d, "kind", ctx), f"{ctx}.kind")
        if kind not in ("lake", "sea"):
            raise SchemaError(f"{ctx}.kind: expected 'lake' or 'sea', got '{kind}'")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(name=name, seed=(sx, sy), kind=kind, note=note)


def load_inland_lakes(path: Path, canvas: tuple[int, int] | None = None) -> list[InlandLake]:
    """Load + validate the committed inland-lake keep-list (sorted by name).

    Bounds-checks each seed against ``canvas`` when it is known, exactly like
    :class:`RiverStream`. Raises :class:`SchemaError` on any malformed body or a
    duplicate name.
    """
    ctx = path.name
    data = _load_json(path)
    bodies_raw = _require(data, "bodies", ctx)
    if not isinstance(bodies_raw, list) or not bodies_raw:
        raise SchemaError(f"{ctx}.bodies: expected a non-empty list")
    bodies = [InlandLake.from_dict(b, f"{ctx}.bodies[{i}]", canvas)
              for i, b in enumerate(bodies_raw)]
    names = [b.name for b in bodies]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise SchemaError(f"{ctx}: duplicate body names {sorted(dupes)}")
    bodies.sort(key=lambda b: b.name)
    return bodies


# ---------------------------------------------------------------------------
# Out-of-scope continents (the placeholder-cell seed list the label generator reads)
# ---------------------------------------------------------------------------
#
# The map is rescoped to the Old World (board item #2207). Land the user did not
# draw into ``sources/old_world_regions.png`` collapses to one impassable
# placeholder cell per major continent; this hand-authored list names those
# continents and seeds them. Like ``inland_lakes.json`` it is deliberate
# geographic input — a seed is a guaranteed-interior pixel of the out-of-scope
# component it claims — and, unlike a bitmap, is edited by hand and the generator
# regenerated through it, never inferred from a regenerated layer.
#
# ``generate_state_labels.py`` labels the connected components of
# ``land ∧ ¬in_scope``; each seed here CLAIMS the component it lands in, a
# component claimed by two or more seeds is split geodesically between them
# (Naggaroth/Lustria are one physical landmass), and small unclaimed components
# fold into the nearest placeholder. A seed on water or on in-scope land, or an
# unclaimed component above the audit floor, is a hard error — a forgotten
# continent must be a deliberate config edit, never silently an island.

@dataclass(frozen=True)
class OutOfScopeContinent:
    """One out-of-scope major landmass to collapse to a single placeholder cell.

    ``seed`` is a guaranteed-interior land pixel (canvas px, integer) of the
    out-of-scope component this entry claims — the same seed-pixel idiom as
    :class:`InlandLake`, and for the same reason (a component index is not stable
    across regenerations; an interior pixel is). ``name`` becomes the placeholder
    cell's ``STATE_OOS_<NAME_UPPER>`` key and its localized display name.
    """

    name: str
    seed: tuple[int, int]
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> "OutOfScopeContinent":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        ctx = f"{ctx}({name})"
        seed_raw = _require(d, "seed", ctx)
        if (not isinstance(seed_raw, (list, tuple))) or len(seed_raw) != 2:
            raise SchemaError(f"{ctx}.seed: expected an [x, y] pixel pair, got {seed_raw!r}")
        sx = _as_int(seed_raw[0], f"{ctx}.seed[0]")
        sy = _as_int(seed_raw[1], f"{ctx}.seed[1]")
        if sx < 0 or sy < 0:
            raise SchemaError(f"{ctx}.seed: pixel coords must be non-negative, got ({sx}, {sy})")
        if canvas is not None:
            cw, ch = canvas
            if not (0 <= sx < cw and 0 <= sy < ch):
                raise SchemaError(f"{ctx}.seed: ({sx}, {sy}) is outside the canvas {cw}x{ch}")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(name=name, seed=(sx, sy), note=note)


def load_out_of_scope_continents(path: Path, canvas: tuple[int, int] | None = None
                                 ) -> list[OutOfScopeContinent]:
    """Load + validate the committed out-of-scope continent seed list.

    Bounds-checks each seed against ``canvas`` when known and rejects a duplicate
    name, exactly like :func:`load_inland_lakes`. **Unlike** that loader this one
    preserves the file's authored order rather than sorting by name: the order is
    the placeholder cells' numbering and presentation order (config order → label
    ``n_in+1 .. n_in+M`` → the EDT tie-break's "lower placeholder index"), so it is
    a meaningful, author-controlled sequence, not an incidental one.
    """
    ctx = path.name
    data = _load_json(path)
    conts_raw = _require(data, "continents", ctx)
    if not isinstance(conts_raw, list) or not conts_raw:
        raise SchemaError(f"{ctx}.continents: expected a non-empty list")
    conts = [OutOfScopeContinent.from_dict(c, f"{ctx}.continents[{i}]", canvas)
             for i, c in enumerate(conts_raw)]
    names = [c.name for c in conts]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise SchemaError(f"{ctx}: duplicate continent names {sorted(dupes)}")
    return conts


# ---------------------------------------------------------------------------
# Land-region merge overrides (board #2930 follow-up: judgement-call merges)
# ---------------------------------------------------------------------------
#
# Some land regions the drawn magenta network keeps separate should still ship
# as one state regardless — a deliberate editorial call (2026-09-05: "unify
# regardless of lines"), not a flood-fill/merge-floor artifact like the
# tiny-island problem or the too-aggressive MERGE_FLOOR that #2930 already
# fixed. Unlike :class:`OutOfScopeContinent` or the tiny-island override (both
# painted), a merge pair is authored as two precise pixel **anchors** — in
# practice copied straight from the naming worksheet's own anchor_x/anchor_y
# columns, since those already pin an exact interior point of each region.

# ---------------------------------------------------------------------------
# Hub worksheet (the settlement list the lore-hub tooling reads, board #3665)
# ---------------------------------------------------------------------------
#
# A hand-authored, regenerate-through JSON input — one row per named hub. Each row pins a
# settlement to a canvas ``anchor`` pixel; ``generate_provinces.py`` resolves that
# anchor to a state region and seeds a distinct province there, and
# ``generate_land_regions.py`` picks that province as the state's ``hub`` and emits
# its ``HUB_NAME_*`` loc. The anchor pixel IS the row's identity (objection 3): no
# ``STATE_`` key is stored, because the Hilbert STATE number churns on any region
# change and a name collision falls back to a bare number — both unstable. ``state``
# is a human label surfaced in logs only, never parsed into a key.

#: The five hub slots every state has, matching vanilla's hub kinds.
_HUB_TYPES = ("city", "port", "farm", "mine", "wood")


@dataclass(frozen=True)
class HubRow:
    """One named hub: a settlement pinned to a canvas ``anchor`` pixel.

    ``state`` is a free-text human label (logs only). ``hub`` is one of
    :data:`_HUB_TYPES`. ``name`` is the display text. ``source`` is a canon
    citation or the literal ``invented``. ``anchor`` is a single canvas ``[x, y]``
    pixel, bounds-checked exactly like :class:`CanonRiverName.anchor`.

    ``stack_on`` (board #3666, the unified stacking contract) is empty for a
    normal, *seeded* row. A non-empty ``stack_on`` names the host hub type of a
    seeded row that sits on **exactly the same anchor pixel**: the stacked hub gets
    no province of its own, it shares the host's (vanilla stacks hubs on one
    province in small states, ``STATE_MALTA``), but it is still named. The binding
    between the two rows is anchor-pixel equality, checked by
    :func:`load_hub_worksheet`.
    """

    state: str
    hub: str
    name: str
    anchor: tuple[int, int]
    source: str
    note: str
    stack_on: str = ""

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None) -> "HubRow":
        state = _as_str(_require(d, "state", ctx), f"{ctx}.state")
        if not state:
            raise SchemaError(f"{ctx}.state: must be a non-empty string")
        ctx = f"{ctx}({state})"
        hub = _as_str(_require(d, "hub", ctx), f"{ctx}.hub")
        if hub not in _HUB_TYPES:
            raise SchemaError(f"{ctx}.hub: must be one of {list(_HUB_TYPES)}, got '{hub}'")
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        (anchor,) = _as_seed_list([_require(d, "anchor", ctx)], f"{ctx}.anchor", canvas)
        source = _as_str(_require(d, "source", ctx), f"{ctx}.source")
        if not source:
            raise SchemaError(f"{ctx}.source: must be a non-empty string (canon citation or 'invented')")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        stack_on = _as_str(d.get("stack_on", ""), f"{ctx}.stack_on")
        if stack_on and stack_on not in _HUB_TYPES:
            raise SchemaError(
                f"{ctx}.stack_on: must be one of {list(_HUB_TYPES)} (the host row's hub), "
                f"got '{stack_on}'")
        return cls(state=state, hub=hub, name=name, anchor=anchor, source=source, note=note,
                   stack_on=stack_on)


def load_hub_worksheet(path: Path, canvas: tuple[int, int] | None = None) -> list[HubRow]:
    """Load + validate the committed hub worksheet (authored order preserved).

    Bounds-checks every anchor against ``canvas`` when known, and rejects a
    **duplicate exact anchor pixel** across rows — two hubs on one pixel is
    last-writer-wins in the seed raster, a silent authoring bug (the same rule
    :func:`load_sea_zones` uses for its seed pixels). Region-aware checks (an anchor
    resolving to no region, two anchors of the same state too close together) need
    the canvas region layer and are enforced by ``generate_provinces.py``, not here.

    Stacking (board #3666): the duplicate-anchor rule is relaxed for exactly one
    shape — one seeded (non-stack) row plus any number of ``stack_on`` rows whose
    ``stack_on`` equals that seeded row's ``hub``, all on the same pixel. Every
    violation is collected and raised together (one :class:`SchemaError` listing
    them all), so an author fixes a batch in one pass:

    * two non-stack rows on one pixel;
    * a stack row whose anchor matches no seeded row (a stray stack row);
    * a stack row pointing at another stack row (a chain) — ``stack_on`` names a
      hub that exists on that pixel only as a stack row;
    * a stack row whose ``stack_on`` names a hub not on that pixel at all, or
      its own ``hub`` (``stack_on == hub``);
    * two rows of one hub type on one pixel.
    """
    ctx = path.name
    data = _load_json(path)
    hubs_raw = _require(data, "hubs", ctx)
    if not isinstance(hubs_raw, list) or not hubs_raw:
        raise SchemaError(f"{ctx}.hubs: expected a non-empty list")
    rows = [HubRow.from_dict(h, f"{ctx}.hubs[{i}]", canvas) for i, h in enumerate(hubs_raw)]
    check_hub_stacking(rows, ctx)
    return rows


def check_hub_stacking(rows: list[HubRow], ctx: str = "hub_worksheet") -> None:
    """The anchor-uniqueness + ``stack_on`` binding rules of
    :func:`load_hub_worksheet`, on already-parsed rows (so a fixture can exercise
    them without a file). Raises one :class:`SchemaError` listing every problem."""
    by_px: dict[tuple[int, int], list[HubRow]] = {}
    for r in rows:
        by_px.setdefault(r.anchor, []).append(r)
    problems: list[str] = []
    for px, group in by_px.items():
        seeded = [r for r in group if not r.stack_on]
        stacked = [r for r in group if r.stack_on]
        if len(seeded) > 1:
            problems.append(
                f"anchor pixel {list(px)} is claimed by non-stack rows "
                f"{[r.name for r in seeded]} — anchors must be unique (mark all but one "
                f"as stack_on the host)")
        hub_counts: dict[str, int] = {}
        for r in group:
            hub_counts[r.hub] = hub_counts.get(r.hub, 0) + 1
        for hub, n in sorted(hub_counts.items()):
            if n > 1:
                problems.append(f"anchor pixel {list(px)} carries {n} '{hub}' rows")
        seeded_hubs = {r.hub for r in seeded}
        stacked_hubs = {r.hub for r in stacked}
        for r in stacked:
            if r.stack_on == r.hub:
                problems.append(f"stack row '{r.name}' ({r.state}/{r.hub}): stack_on == hub")
            elif not seeded:
                problems.append(
                    f"stray stack row '{r.name}' ({r.state}/{r.hub}): anchor {list(px)} "
                    f"matches no seeded row — a stack row's anchor must be exactly its host's")
            elif r.stack_on in stacked_hubs and r.stack_on not in seeded_hubs:
                problems.append(
                    f"stack row '{r.name}' ({r.state}/{r.hub}) stacks on '{r.stack_on}', "
                    f"which is itself a stack row — no chains, point at the seeded host")
            elif r.stack_on not in seeded_hubs:
                problems.append(
                    f"stack row '{r.name}' ({r.state}/{r.hub}): stack_on '{r.stack_on}' but "
                    f"the seeded row at {list(px)} is '{seeded[0].hub}'")
    if problems:
        raise SchemaError(f"{ctx}: " + "; ".join(problems))


# ---------------------------------------------------------------------------
# Adjacency worksheet (board #5563)
# ---------------------------------------------------------------------------
#
# Hand-authored, regenerate-through input (the hub_worksheet idiom): one row per
# drawn yellow line Chris has typed. A row's identity is its two canvas endpoint
# coordinates (matched to the drawn line within a small tolerance), never the
# review list's number, which changes whenever a line is added.

_ADJ_TYPE_RE = re.compile(r"sea|canal_[a-z0-9_]+")
_STRAIT_TYPE_RE = re.compile(r"natural|artificial")
_COLOR_PIN_RE = re.compile(r"x[0-9A-Fa-f]{6}")


@dataclass(frozen=True)
class AdjacencyRow:
    """One typed crossing. ``a``/``b`` are canvas ``[x, y]`` endpoints (either
    order); ``a_color``/``b_color`` optionally pin an endpoint's province colour
    when the drawn tip sits on a border and cannot be resolved automatically.

    ``land_a_color``/``land_b_color`` (board #5744) are the equivalent escape
    hatch for a ``canal_*`` row's two flanking land provinces, for a canal that
    can't be captured by redrawing it as a "+"/"X" junction. ``strait_type``
    (``natural`` | ``artificial``, default ``natural`` — Chris's call, most
    crossings are geographic chokepoints, not man-made canals) is the
    ``common/strait_definitions`` block's ``type`` for a ``canal_*`` row; an
    artificial canal additionally needs ``common/buildings``/
    ``common/production_methods`` entries this schema does not author.

    ``total_block_requires_full_control``/``military_block_requires_full_control``
    (default ``False``, matching vanilla's usual open-strait case) and
    ``tolls_require_full_control`` (default ``None`` = the line is omitted
    entirely, since most canals don't charge tolls) are the block's control
    flags for a ``canal_*`` row — set on a case-by-case basis (e.g. a
    chokepoint strait one power can blockade or toll)."""

    a: tuple[int, int]
    b: tuple[int, int]
    type: str
    comment: str
    a_color: tuple[int, int, int] | None = None
    b_color: tuple[int, int, int] | None = None
    land_a_color: tuple[int, int, int] | None = None
    land_b_color: tuple[int, int, int] | None = None
    strait_type: str = "natural"
    total_block_requires_full_control: bool = False
    military_block_requires_full_control: bool = False
    tolls_require_full_control: bool | None = None

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> "AdjacencyRow":
        (a,) = _as_seed_list([_require(d, "a", ctx)], f"{ctx}.a", canvas)
        (b,) = _as_seed_list([_require(d, "b", ctx)], f"{ctx}.b", canvas)
        typ = _as_str(_require(d, "type", ctx), f"{ctx}.type")
        if typ != "" and not _ADJ_TYPE_RE.fullmatch(typ):  # "" = a stub not typed yet
            raise SchemaError(f"{ctx}.type: must be 'sea' or 'canal_<id>' (or blank for an untyped stub), got {typ!r}")
        comment = _as_str(d.get("comment", ""), f"{ctx}.comment")
        if any(ch in comment for ch in (";", "\n", "\r")):
            raise SchemaError(f"{ctx}.comment: must not contain ';' or a line break")
        pins = []
        for key in ("a_color", "b_color", "land_a_color", "land_b_color"):
            raw = d.get(key)
            if raw is None:
                pins.append(None)
                continue
            tok = _as_str(raw, f"{ctx}.{key}")
            if not _COLOR_PIN_RE.fullmatch(tok):
                raise SchemaError(f"{ctx}.{key}: expected 'xRRGGBB', got {tok!r}")
            pins.append(tuple(int(tok[i:i + 2], 16) for i in (1, 3, 5)))
        strait_type = _as_str(d.get("strait_type", "natural"), f"{ctx}.strait_type")
        if not _STRAIT_TYPE_RE.fullmatch(strait_type):
            raise SchemaError(f"{ctx}.strait_type: must be 'natural' or 'artificial', "
                              f"got {strait_type!r}")
        bool_flags = {}
        for key in ("total_block_requires_full_control", "military_block_requires_full_control"):
            raw = d.get(key, False)
            if not isinstance(raw, bool):
                raise SchemaError(f"{ctx}.{key}: expected true/false, got {raw!r}")
            bool_flags[key] = raw
        tolls_raw = d.get("tolls_require_full_control")
        if tolls_raw is not None and not isinstance(tolls_raw, bool):
            raise SchemaError(f"{ctx}.tolls_require_full_control: expected true/false, "
                              f"got {tolls_raw!r}")
        return cls(a=a, b=b, type=typ, comment=comment, a_color=pins[0], b_color=pins[1],
                  land_a_color=pins[2], land_b_color=pins[3], strait_type=strait_type,
                  total_block_requires_full_control=bool_flags["total_block_requires_full_control"],
                  military_block_requires_full_control=bool_flags["military_block_requires_full_control"],
                  tolls_require_full_control=tolls_raw)


def load_adjacency_worksheet(path: Path, canvas: tuple[int, int] | None = None
                             ) -> list[AdjacencyRow]:
    """Load the adjacency worksheet (authored order preserved). An absent file or an
    empty ``adjacencies`` list is legal (dormant). Refuses a duplicate endpoint pair
    (either order), an out-of-canvas endpoint and a bad type."""
    if not path.is_file():
        return []
    ctx = path.name
    data = _load_json(path)
    raw = _require(data, "adjacencies", ctx)
    if not isinstance(raw, list):
        raise SchemaError(f"{ctx}.adjacencies: expected a list")
    rows = [AdjacencyRow.from_dict(r, f"{ctx}.adjacencies[{i}]", canvas)
            for i, r in enumerate(raw)]
    seen: set[frozenset] = set()
    for r in rows:
        key = frozenset((r.a, r.b))
        if key in seen:
            raise SchemaError(f"{ctx}: endpoint pair {list(r.a)}-{list(r.b)} appears twice")
        seen.add(key)
    return rows


# ---------------------------------------------------------------------------
# Canon cities (the barrier-city catalogue the impassable-safety tooling reads,
# board #3789, parent #3788)
# ---------------------------------------------------------------------------
#
# A hand-authored, regenerate-through JSON input (sibling of ``hub_worksheet.json``
# / ``inland_lakes.json``) — one row per canon settlement that sits *inside or
# against* a barrier terrain (a mountain range, a marsh, ...) and would be silently
# sealed out of the playable map if the hand-drawn impassable-terrain layer were
# painted over it. Each row pins a city to a canvas ``anchor`` pixel; the anchor
# geometry IS the row's identity — no ``STATE_`` key is stored (the Hilbert STATE
# number churns on any region change, the same reasoning as :class:`HubRow`).
# ``render_canon_cities_preview.py`` draws these as labelled dots + a transparent
# overlay, and ``validate_map._check_canon_cities`` hard-errors on an anchor in water.
# Since #3793 every anchor is exactly a dot of Chris's ``full.ora#cities`` layer, and
# the file no longer guards sealing (the dots do, via
# ``validate_map._check_impassable_land``; the collision warning is retired). It also
# feeds ``generate_pop_history.py --refresh-weights`` (``canon_city_boost`` per row),
# so adding a row changes starting population.

#: The barrier features a canon city can sit in/against — the parent #3788's named
#: set. A closed enum so a typo'd terrain fails loudly at load, exactly as
#: :data:`_HUB_TYPES` gates ``hub``. Extending it is a deliberate one-line edit.
_CITY_TERRAINS = frozenset({"mountain", "marsh", "forest", "cliff_coast"})


@dataclass(frozen=True)
class CanonCity:
    """One catalogued at-risk settlement: a city pinned to a canvas ``anchor`` pixel.

    ``name`` is the display text. ``anchor`` is a single canvas ``[x, y]`` pixel,
    bounds-checked exactly like :class:`HubRow.anchor`. ``realm`` is a free-text
    grouping label (logs only, never parsed into a key). ``terrain`` is one of
    :data:`_CITY_TERRAINS` — the barrier the city sits in/against. ``source`` is a
    canon citation (reference map + note). ``note`` is optional.
    """

    name: str
    anchor: tuple[int, int]
    realm: str
    terrain: str
    source: str
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None) -> "CanonCity":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        ctx = f"{ctx}({name})"
        (anchor,) = _as_seed_list([_require(d, "anchor", ctx)], f"{ctx}.anchor", canvas)
        realm = _as_str(_require(d, "realm", ctx), f"{ctx}.realm")
        if not realm:
            raise SchemaError(f"{ctx}.realm: must be a non-empty string")
        terrain = _as_str(_require(d, "terrain", ctx), f"{ctx}.terrain")
        if terrain not in _CITY_TERRAINS:
            raise SchemaError(
                f"{ctx}.terrain: must be one of {sorted(_CITY_TERRAINS)}, got '{terrain}'")
        source = _as_str(_require(d, "source", ctx), f"{ctx}.source")
        if not source:
            raise SchemaError(f"{ctx}.source: must be a non-empty string (canon citation)")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(name=name, anchor=anchor, realm=realm, terrain=terrain,
                   source=source, note=note)


def load_canon_cities(path: Path, canvas: tuple[int, int] | None = None) -> list[CanonCity]:
    """Load + validate the committed canon-city catalogue (authored order preserved).

    Top-level ``{"cities": [...]}``. Bounds-checks every anchor against ``canvas``
    when known, and rejects a **duplicate exact anchor pixel** across rows (two
    cities on one pixel is a silent authoring bug, the same rule
    :func:`load_hub_worksheet` uses for its anchors). An empty or malformed file is
    refused, not silently truncated.
    """
    ctx = path.name
    data = _load_json(path)
    cities_raw = _require(data, "cities", ctx)
    if not isinstance(cities_raw, list) or not cities_raw:
        raise SchemaError(f"{ctx}.cities: expected a non-empty list")
    rows = [CanonCity.from_dict(c, f"{ctx}.cities[{i}]", canvas)
            for i, c in enumerate(cities_raw)]

    seen: dict[tuple[int, int], str] = {}
    for r in rows:
        if r.anchor in seen:
            raise SchemaError(
                f"{ctx}: anchor pixel {list(r.anchor)} is claimed by both "
                f"'{seen[r.anchor]}' and '{r.name}' — anchors must be unique"
            )
        seen[r.anchor] = r.name
    return rows


# ---------------------------------------------------------------------------
# Floating hub names (#9823): name-only labels for auto-picked hub slots
# ---------------------------------------------------------------------------
#
# ``hub_worksheet.json`` rows are *anchored*: each seeds a province, so adding one
# re-cuts provinces and is read by the pop, terrain and province consumers. A
# floating row only labels whatever province the generator already picks for a slot
# (``worldgen/statefile.py`` ``pick_hubs``), so it needs no anchor and nothing
# downstream reads it. Identity is the ``locate`` pixel (a pixel inside the state),
# never a ``STATE_`` key, which churns (Ulthuan's states are unnamed).

@dataclass(frozen=True)
class HubName:
    """One floating hub name: ``name`` for slot ``hub`` of the state holding ``locate``.

    ``state`` is a free-text label (logs only). ``locate`` is a canvas ``[x, y]``
    pixel inside the state, bounds-checked like :class:`HubRow.anchor`; by
    convention the interior of the province the generator picked for the slot, so a
    later promotion to an anchored row is a copy of the pixel. ``source`` is a canon
    citation, a ChaosRobie-table citation or the literal ``invented``. ``note``
    states weak sourcing and is optional.
    """

    state: str
    hub: str
    name: str
    locate: tuple[int, int]
    source: str
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None) -> "HubName":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        ctx = f"{ctx}({name})"
        state = _as_str(_require(d, "state", ctx), f"{ctx}.state")
        hub = _as_str(_require(d, "hub", ctx), f"{ctx}.hub")
        if hub not in _HUB_TYPES:
            raise SchemaError(f"{ctx}.hub: must be one of {list(_HUB_TYPES)}, got '{hub}'")
        (locate,) = _as_seed_list([_require(d, "locate", ctx)], f"{ctx}.locate", canvas)
        source = _as_str(_require(d, "source", ctx), f"{ctx}.source")
        if not source:
            raise SchemaError(f"{ctx}.source: must be a non-empty string "
                              f"(canon citation, CR-table citation or 'invented')")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(state=state, hub=hub, name=name, locate=locate, source=source, note=note)


def load_hub_names(path: Path, canvas: tuple[int, int] | None = None) -> list[HubName]:
    """Load + validate ``hub_names.json`` (authored order preserved).

    Top-level ``{"names": [...]}``; an empty list is legal (the file starts empty).
    Rejects a duplicate ``(locate, hub)``. Whether ``locate`` resolves to a state with
    that slot is the generator's check: it alone knows the emitted states.
    """
    ctx = path.name
    data = _load_json(path)
    names_raw = _require(data, "names", ctx)
    if not isinstance(names_raw, list):
        raise SchemaError(f"{ctx}.names: expected a list")
    rows = [HubName.from_dict(n, f"{ctx}.names[{i}]", canvas) for i, n in enumerate(names_raw)]
    seen: dict[tuple[tuple[int, int], str], str] = {}
    for r in rows:
        k = (r.locate, r.hub)
        if k in seen:
            raise SchemaError(
                f"{ctx}: ({list(r.locate)}, {r.hub}) is named by both '{seen[k]}' and '{r.name}'")
        seen[k] = r.name
    return rows


# ---------------------------------------------------------------------------
# Arable lore zones (the hand-authored lore adjustment the heatmap generator reads)
# ---------------------------------------------------------------------------
#
# Board #4921 (epic #3675): the arable-potential heatmap is driven mostly by
# physical priors (climate, terrain, hydrology), but some fertility is lore, not
# physics — a blessed breadbasket (Bretonnia), a cursed province (Sylvania), a
# dead desert that was once a floodplain (Nehekhara). This is the committed,
# hand-authored input carrying those adjustments, the ``river_overrides.json`` /
# ``inland_lakes.json`` / ``canon_cities.json`` idiom (edited deliberately,
# regenerated through, never inferred from a bitmap). Decision 1 of the workspec
# forbids a hand-painted ``sources/`` layer, and the realm-vote it might otherwise
# lean on reads a gitignored source (#4608), so ALL lore lives here so the
# committed raster reproduces from committed inputs on any device.
#
# Each zone is a smooth radial bump around an anchor pixel: ``factor > 1`` lifts
# (a ``breadbasket``), ``factor < 1`` suppresses (a ``blight``). ``kind`` and
# ``factor`` are cross-checked so an author cannot lift a "blight" by accident.
# Authored order is preserved (overlapping zones compose multiplicatively, so
# order does not change the result, but a stable order keeps diffs legible).

_LORE_KINDS = frozenset({"breadbasket", "blight"})


@dataclass(frozen=True)
class ArableLoreZone:
    """One lore fertility adjustment: a radial bump centred on ``anchor`` (canvas
    px), reaching 1.0 (no effect) at ``radius`` px. ``factor`` is the multiplier at
    the anchor: >1 for a ``breadbasket``, <1 for a ``blight``. ``name`` / ``note``
    are documentation (the note should cite the canon reason)."""

    anchor: tuple[int, int]
    radius: float
    factor: float
    kind: str
    name: str
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> "ArableLoreZone":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        ctx = f"{ctx}({name})"
        (anchor,) = _as_seed_list([_require(d, "anchor", ctx)], f"{ctx}.anchor", canvas)
        radius = _as_number(_require(d, "radius", ctx), f"{ctx}.radius")
        if radius <= 0:
            raise SchemaError(f"{ctx}.radius: must be > 0, got {radius}")
        factor = _as_number(_require(d, "factor", ctx), f"{ctx}.factor")
        if factor <= 0:
            raise SchemaError(f"{ctx}.factor: must be > 0, got {factor}")
        kind = _as_str(_require(d, "kind", ctx), f"{ctx}.kind")
        if kind not in _LORE_KINDS:
            raise SchemaError(f"{ctx}.kind: must be one of {sorted(_LORE_KINDS)}, got '{kind}'")
        if kind == "breadbasket" and factor <= 1.0:
            raise SchemaError(f"{ctx}: a 'breadbasket' must have factor > 1, got {factor}")
        if kind == "blight" and factor >= 1.0:
            raise SchemaError(f"{ctx}: a 'blight' must have factor < 1, got {factor}")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(anchor=anchor, radius=float(radius), factor=float(factor),
                   kind=kind, name=name, note=note)


def load_arable_lore(path: Path, canvas: tuple[int, int] | None = None) -> list[ArableLoreZone]:
    """Load + validate the committed arable lore-zone list (authored order kept).

    Top-level ``{"zones": [...]}``. Bounds-checks every anchor against ``canvas``
    when known and rejects a **duplicate exact anchor pixel** (the sea-zone / hub /
    canon-city uniqueness rule). An empty or malformed file is refused, not
    silently treated as no-lore — the driver decides no-lore by the file's
    *absence*, so a present-but-empty file is an authoring bug.
    """
    ctx = path.name
    data = _load_json(path)
    zones_raw = _require(data, "zones", ctx)
    if not isinstance(zones_raw, list) or not zones_raw:
        raise SchemaError(f"{ctx}.zones: expected a non-empty list")
    zones = [ArableLoreZone.from_dict(z, f"{ctx}.zones[{i}]", canvas)
             for i, z in enumerate(zones_raw)]
    seen: dict[tuple[int, int], str] = {}
    for z in zones:
        if z.anchor in seen:
            raise SchemaError(
                f"{ctx}: anchor pixel {list(z.anchor)} is claimed by both "
                f"'{seen[z.anchor]}' and '{z.name}' — anchors must be unique")
        seen[z.anchor] = z.name
    return zones


# ---------------------------------------------------------------------------
# Climate assignment table (board #11869)
# ---------------------------------------------------------------------------
#
# The climate layer is assigned first and simulated only as a last resort (Chris,
# 2026-11-22): every land cell takes, in order, the zone of a cited row of
# ``mapgen/config/climate_assignment.json`` (canon over parallel), else the Total War
# ground class through the file's class table, else the physical model of
# ``worldgen.climate``. A row is a set of states (each resolved by the land region its
# anchor lies in), a canvas polygon, or one of Ulthuan's three masks
# (``worldgen.ulthuan_climate``); its rank is its best source tag (``canon:`` over
# ``parallel:``) and inside a rank the later row in the file wins. Every source string
# starts with its tag and ends, after the last ``" | "``, with where it was read: a
# ``wiki_references/whfb_fandom/`` page path or a URL. The rasterizing core is
# ``worldgen.climate_assignment``; this loader only refuses malformed rows.

CLIMATE_ASSIGNMENT_TAGS = ("canon:", "parallel:")
CLIMATE_ULTHUAN_SELECTORS = ("rule", "nagarythe", "mountains")
_CLIMATE_ROW_KEYS = frozenset({"name", "zone", "sources", "states", "polygon", "ulthuan", "note"})
_CLIMATE_SELECTORS = ("states", "polygon", "ulthuan")
_CLIMATE_TOP_KEYS = frozenset({"_comment", "tww3", "rows", "soften"})
_CLIMATE_SOFTEN_KEYS = frozenset({"amplitude_px", "sigma_px", "min_fragment_px", "close_gaps_px",
                                  "majority_sigma_px", "min_component_px", "note"})
_CLIMATE_TWW3_KEYS = frozenset({"source", "classes", "note"})
_CITED_AT = re.compile(r"(wiki_references/whfb_fandom/\S.*\.wiki|https?://\S+)$")


def _climate_source(value, ctx: str, tags: tuple[str, ...]) -> str:
    """One citation: a known tag first, then the claim, then ``" | "`` and where it was read."""
    s = _as_str(value, ctx).strip()
    tag = next((t for t in tags if s.startswith(t)), None)
    if tag is None:
        raise SchemaError(f"{ctx}: must start with one of {list(tags)}, got {s[:40]!r}")
    if " | " not in s or not s[len(tag):].split(" | ")[0].strip():
        raise SchemaError(f"{ctx}: expected '{tag} <claim> | <where it was read>', got {s[:60]!r}")
    where = s.rsplit(" | ", 1)[1].strip()
    if not _CITED_AT.fullmatch(where):
        raise SchemaError(f"{ctx}: must end with a wiki_references/whfb_fandom/ page path or a URL after ' | ', got {where!r}")
    return s


@dataclass(frozen=True)
class ClimateStateRef:
    """A state of a ``states`` row: its key (checked by ``generate_land_regions.py``) and an anchor."""

    state: str
    anchor: tuple[int, int]


@dataclass(frozen=True)
class ClimateRow:
    """One row of the climate assignment table. Exactly one of ``states`` / ``polygon`` /
    ``ulthuan`` is set; ``zone`` is ``None`` only for the ``ulthuan: "rule"`` row, which takes
    the zone of ``ulthuan_climate.json`` so the value is stated once."""

    name: str
    zone: str | None
    sources: tuple[str, ...]
    states: tuple[ClimateStateRef, ...] = ()
    polygon: tuple[tuple[int, int], ...] = ()
    ulthuan: str = ""
    note: str = ""

    @property
    def selector(self) -> str:
        return "states" if self.states else "polygon" if self.polygon else "ulthuan"

    @property
    def tags(self) -> frozenset[str]:
        """The source kinds this row cites (``canon`` / ``parallel``)."""
        return frozenset(s.split(":", 1)[0] for s in self.sources)

    @property
    def rank(self) -> int:
        """1 for a row citing canon, 0 for a parallel-only row: canon beats parallel on every cell."""
        return 1 if "canon" in self.tags else 0

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None,
                  codes: "list[str] | tuple[str, ...]") -> "ClimateRow":
        if not isinstance(d, dict):
            raise SchemaError(f"{ctx}: expected an object, got {type(d).__name__}")
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name").strip()
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        ctx = f"{ctx}({name})"
        unknown = sorted(set(d) - _CLIMATE_ROW_KEYS)
        if unknown:
            raise SchemaError(f"{ctx}: unknown keys {unknown} (a misspelt key would be silently ignored)")
        chosen = [k for k in _CLIMATE_SELECTORS if k in d]
        if len(chosen) != 1:
            raise SchemaError(f"{ctx}: needs exactly one selector of {list(_CLIMATE_SELECTORS)}, got {chosen}")
        raw_src = _require(d, "sources", ctx)
        if not isinstance(raw_src, list) or not raw_src:
            raise SchemaError(f"{ctx}.sources: expected a non-empty list (no row without a source)")
        sources = tuple(_climate_source(s, f"{ctx}.sources[{i}]", CLIMATE_ASSIGNMENT_TAGS)
                        for i, s in enumerate(raw_src))
        states: tuple[ClimateStateRef, ...] = ()
        polygon: tuple[tuple[int, int], ...] = ()
        ulthuan = ""
        if chosen[0] == "states":
            raw = d["states"]
            if not isinstance(raw, list) or not raw:
                raise SchemaError(f"{ctx}.states: expected a non-empty list")
            refs, seen = [], set()
            for i, e in enumerate(raw):
                ectx = f"{ctx}.states[{i}]"
                if not isinstance(e, dict) or set(e) != {"state", "anchor"}:
                    raise SchemaError(f"{ectx}: expected {{\"state\": \"STATE_X\", \"anchor\": [x, y]}}")
                key = _as_str(e["state"], f"{ectx}.state")
                if not key.startswith("STATE_") or key in seen:
                    raise SchemaError(f"{ectx}: state {key!r} is not a STATE_ key or is repeated in the row")
                seen.add(key)
                (anchor,) = _as_seed_list([e["anchor"]], f"{ectx}.anchor", canvas)
                refs.append(ClimateStateRef(key, anchor))
            states = tuple(refs)
        elif chosen[0] == "polygon":
            polygon = _as_seed_list(d["polygon"], f"{ctx}.polygon", canvas)
            if len(polygon) < 3:
                raise SchemaError(f"{ctx}.polygon: needs at least 3 vertices, got {len(polygon)}")
        else:
            ulthuan = _as_str(d["ulthuan"], f"{ctx}.ulthuan")
            if ulthuan not in CLIMATE_ULTHUAN_SELECTORS:
                raise SchemaError(f"{ctx}.ulthuan: must be one of {list(CLIMATE_ULTHUAN_SELECTORS)}, got {ulthuan!r}")
        if ulthuan == "rule":
            if "zone" in d:
                raise SchemaError(f"{ctx}: the ulthuan \"rule\" row takes its zone from ulthuan_climate.json; "
                                  f"drop its 'zone'")
            zone = None
        else:
            zone = _as_str(_require(d, "zone", ctx), f"{ctx}.zone")
            if zone not in codes:
                raise SchemaError(f"{ctx}.zone: unknown zone code {zone!r}; valid: {list(codes)}")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(name=name, zone=zone, sources=sources, states=states, polygon=polygon,
                   ulthuan=ulthuan, note=note)


@dataclass(frozen=True)
class ClimateBand:
    """One latitude band of a Total War class: ``zone`` where ``abs(lat) < max_abs_lat``
    (``None`` = every latitude left)."""

    max_abs_lat: float | None
    zone: str


@dataclass(frozen=True)
class ClimateAssignment:
    rows: tuple[ClimateRow, ...]
    tww3_source: str
    tww3_classes: dict  # class name -> tuple[ClimateBand, ...]
    soften: dict | None = None  # {"amplitude_px", "sigma_px", "min_fragment_px", "note"}; None = hard polygon edges


def load_climate_assignment(path: Path, canvas: tuple[int, int] | None,
                            codes: "list[str] | tuple[str, ...]",
                            class_names: "list[str] | tuple[str, ...]") -> ClimateAssignment:
    """Load + validate the climate assignment table (authored order kept: it is the precedence
    inside a rank). ``class_names`` are the Total War classes the ``tww3`` table must give every
    one of (``generate_terrain_masks.BIOME_NAMES[1:]``); a missing or extra class is an error,
    and so is a band list whose last band is bounded or whose bounds do not increase."""
    ctx = path.name
    data = _load_json(path)
    if not isinstance(data, dict):
        raise SchemaError(f"{ctx}: expected an object")
    unknown = sorted(set(data) - _CLIMATE_TOP_KEYS)
    if unknown:
        raise SchemaError(f"{ctx}: unknown keys {unknown}")
    raw_rows = _require(data, "rows", ctx)
    if not isinstance(raw_rows, list) or not raw_rows:
        raise SchemaError(f"{ctx}.rows: expected a non-empty list")
    rows = tuple(ClimateRow.from_dict(r, f"{ctx}.rows[{i}]", canvas, codes) for i, r in enumerate(raw_rows))
    seen: set[str] = set()
    for r in rows:
        if r.name in seen:
            raise SchemaError(f"{ctx}: duplicate row name {r.name!r}")
        seen.add(r.name)
    for sel in CLIMATE_ULTHUAN_SELECTORS:
        n = sum(1 for r in rows if r.ulthuan == sel)
        if n > 1 or (sel == "rule" and n != 1):
            raise SchemaError(f"{ctx}: needs {'exactly' if sel == 'rule' else 'at most'} one ulthuan "
                              f"{sel!r} row, got {n}")
    tw = _require(data, "tww3", ctx)
    tctx = f"{ctx}.tww3"
    if not isinstance(tw, dict):
        raise SchemaError(f"{tctx}: expected an object")
    unknown = sorted(set(tw) - _CLIMATE_TWW3_KEYS)
    if unknown:
        raise SchemaError(f"{tctx}: unknown keys {unknown}")
    source = _as_str(_require(tw, "source", tctx), f"{tctx}.source").strip()
    if not source.startswith("tww3:") or not source[len("tww3:"):].strip():
        raise SchemaError(f"{tctx}.source: must start with 'tww3:' and cite the map, got {source[:40]!r}")
    classes_raw = _require(tw, "classes", tctx)
    if not isinstance(classes_raw, dict):
        raise SchemaError(f"{tctx}.classes: expected an object of class name -> bands")
    missing = [c for c in class_names if c not in classes_raw]
    extra = sorted(set(classes_raw) - set(class_names))
    if missing or extra:
        raise SchemaError(f"{tctx}.classes: missing {missing}, unknown {extra} (every class needs a zone)")
    classes: dict = {}
    for cname in class_names:
        bands_raw = classes_raw[cname]
        bctx = f"{tctx}.classes.{cname}"
        if not isinstance(bands_raw, list) or not bands_raw:
            raise SchemaError(f"{bctx}: expected a non-empty list of bands")
        bands, last = [], -1.0
        for i, b in enumerate(bands_raw):
            ictx = f"{bctx}[{i}]"
            if not isinstance(b, dict) or not set(b) <= {"max_abs_lat", "zone"} or "zone" not in b:
                raise SchemaError(f"{ictx}: expected {{\"max_abs_lat\": n, \"zone\": code}} or {{\"zone\": code}}")
            zone = _as_str(b["zone"], f"{ictx}.zone")
            if zone not in codes:
                raise SchemaError(f"{ictx}.zone: unknown zone code {zone!r}")
            final = i == len(bands_raw) - 1
            if final != ("max_abs_lat" not in b):
                raise SchemaError(f"{ictx}: only the last band, and always the last band, has no max_abs_lat")
            mx = None if final else _as_number(b["max_abs_lat"], f"{ictx}.max_abs_lat")
            if mx is not None:
                if not (last < mx <= 90.0):
                    raise SchemaError(f"{ictx}.max_abs_lat: bands must increase within (0, 90], got {mx}")
                last = mx
            bands.append(ClimateBand(mx, zone))
        classes[cname] = tuple(bands)
    soften = None
    if "soften" in data:
        sctx = f"{ctx}.soften"
        sf = data["soften"]
        if not isinstance(sf, dict):
            raise SchemaError(f"{sctx}: expected an object")
        unknown = sorted(set(sf) - _CLIMATE_SOFTEN_KEYS)
        missing = sorted({"amplitude_px", "sigma_px", "min_fragment_px", "note"} - set(sf))
        if unknown or missing:
            raise SchemaError(f"{sctx}: unknown keys {unknown}, missing {missing}")
        amp = _as_number(sf["amplitude_px"], f"{sctx}.amplitude_px")
        sig = _as_number(sf["sigma_px"], f"{sctx}.sigma_px")
        mfp = _as_int(sf["min_fragment_px"], f"{sctx}.min_fragment_px")
        if amp < 0 or sig <= 0 or mfp < 0:
            raise SchemaError(f"{sctx}: amplitude_px >= 0, sigma_px > 0 and min_fragment_px >= 0, got {amp}, {sig}, {mfp}")
        note = _as_str(sf["note"], f"{sctx}.note").strip()
        if not note:
            raise SchemaError(f"{sctx}.note: state the rationale for the settings")
        gaps = _as_number(sf.get("close_gaps_px", 0), f"{sctx}.close_gaps_px")
        if gaps < 0:
            raise SchemaError(f"{sctx}.close_gaps_px: must be >= 0, got {gaps}")
        maj = _as_number(sf.get("majority_sigma_px", 0), f"{sctx}.majority_sigma_px")
        mcp = _as_int(sf.get("min_component_px", 0), f"{sctx}.min_component_px")
        if maj < 0 or mcp < 0:
            raise SchemaError(f"{sctx}: majority_sigma_px and min_component_px must be >= 0, got {maj}, {mcp}")
        soften = {"amplitude_px": amp, "sigma_px": sig, "min_fragment_px": mfp, "close_gaps_px": gaps,
                  "majority_sigma_px": maj, "min_component_px": mcp, "note": note}
    return ClimateAssignment(rows=rows, tww3_source=source, tww3_classes=classes, soften=soften)


# ---------------------------------------------------------------------------
# Canon sea groups (the sea-zone naming config generate_sea_zones.py reads)
# ---------------------------------------------------------------------------
#
# The 154 hand-drawn sea zones (board #2593) are numbered placeholders. Board
# #2698 gives each a Warhammer-canon sea group — the Sea of Claws, the Great
# Ocean, the Black Gulf, ... — printed on the Terraqueous globe itself. Like
# ``inland_lakes.json`` / ``out_of_scope_continents.json`` this is hand-authored
# geographic input: each canon sea is named and located by a set of
# guaranteed-interior water **seed pixels** (a label id is opaque and only stable
# while the partition is), and ``sea_naming.assign`` gives every zone the canon
# sea owning the plurality of its pixels in a wrap-aware seed-Voronoi. An
# ``override`` reassigns a single mis-assigned zone to a different canon sea,
# keyed on an interior pixel of the zone — never a label id, for the same reason.
#
# The order of ``canon_seas`` is the deterministic canon-index tie-break (a
# plurality tie goes to the lower canon index), so — like
# ``load_out_of_scope_continents`` — this loader PRESERVES the authored order and
# does NOT sort. Seeds must be unique across all seas (two seas seeding one pixel
# is last-writer-wins in the seed raster — a silent authoring bug), so that is a
# hard error here. Seed-on-water is checked by the generator, not here: the
# canvas water mask is not available at schema-load time.

@dataclass(frozen=True)
class CanonSea:
    """One canon sea group: a name, a display name, and its seed pixels.

    ``name`` is the ``STATE_``-suffix token (uppercase/underscore only, so
    ``STATE_<name>`` is a legal key); the per-zone key becomes
    ``STATE_<name>_NN``. ``display_name`` is the shared localized text every zone
    in the group carries. ``seeds`` are guaranteed-interior water pixels (canvas
    px, integer) that source the Voronoi assignment — at least one.
    """

    name: str
    display_name: str
    seeds: tuple[tuple[int, int], ...]
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None) -> "CanonSea":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        if not all(c.isupper() or c == "_" or c.isdigit() for c in name) or not name[0].isalpha():
            raise SchemaError(
                f"{ctx}.name: must be uppercase letters/digits/underscore and start with a "
                f"letter (so STATE_{name} is a legal key), got '{name}'"
            )
        ctx = f"{ctx}({name})"
        display_name = _as_str(_require(d, "display_name", ctx), f"{ctx}.display_name")
        if not display_name:
            raise SchemaError(f"{ctx}.display_name: must be a non-empty string")
        seeds = _as_seed_list(_require(d, "seeds", ctx), f"{ctx}.seeds", canvas)
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(name=name, display_name=display_name, seeds=seeds, note=note)


@dataclass(frozen=True)
class SeaZoneOverride:
    """Reassign one mis-assigned zone to a different canon sea.

    ``zone_seed`` is a guaranteed-interior pixel of the zone to reassign (never a
    label id); ``canon_sea`` is the ``name`` of a declared :class:`CanonSea`.
    """

    zone_seed: tuple[int, int]
    canon_sea: str
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> "SeaZoneOverride":
        (seed,) = _as_seed_list([_require(d, "zone_seed", ctx)], f"{ctx}.zone_seed", canvas)
        canon_sea = _as_str(_require(d, "canon_sea", ctx), f"{ctx}.canon_sea")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(zone_seed=seed, canon_sea=canon_sea, note=note)


@dataclass(frozen=True)
class SeaZoneMerge:
    """Fuse several drawn zones into one named province, bypassing canon-sea
    Voronoi naming entirely (its own ``name``/``display_name``, not a group NN).

    ``seeds`` are guaranteed-interior pixels of the zones to fuse — at least two,
    since a "merge" of one zone is just an override. ``impassable`` marks the
    resulting single province unsailable (2026-08-31 exception to the
    2026-08-22 "no impassable sea province" decision: a supernatural whirlpool,
    not open ocean real-world ships would cross).
    """

    name: str
    display_name: str
    seeds: tuple[tuple[int, int], ...]
    impassable: bool
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> "SeaZoneMerge":
        name = _as_str(_require(d, "name", ctx), f"{ctx}.name")
        if not name:
            raise SchemaError(f"{ctx}.name: must be a non-empty string")
        if not all(c.isupper() or c == "_" or c.isdigit() for c in name) or not name[0].isalpha():
            raise SchemaError(
                f"{ctx}.name: must be uppercase letters/digits/underscore and start with a "
                f"letter (so STATE_{name} is a legal key), got '{name}'"
            )
        ctx = f"{ctx}({name})"
        display_name = _as_str(_require(d, "display_name", ctx), f"{ctx}.display_name")
        if not display_name:
            raise SchemaError(f"{ctx}.display_name: must be a non-empty string")
        seeds = _as_seed_list(_require(d, "seeds", ctx), f"{ctx}.seeds", canvas)
        if len(seeds) < 2:
            raise SchemaError(f"{ctx}.seeds: a merge needs at least 2 zones, got {len(seeds)}")
        impassable = bool(d.get("impassable", False))
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(name=name, display_name=display_name, seeds=seeds,
                    impassable=impassable, note=note)


@dataclass(frozen=True)
class SeaZoneDisplayName:
    """Give one individual zone its own display name, leaving its sea_group
    untouched (only the loc text and, downstream via
    ``sea_naming.rekey_by_display_name``, the zone's own key change — the group
    it was Voronoi-assigned to is still recorded for reference).

    From the per-zone naming worksheet (``mapgen/config/sea_zone_naming_worksheet.txt``,
    board #2698 follow-up): each hand-drawn zone gets a real place name (e.g. "Shard
    Coast") rather than sharing its whole canon sea's generic display name. ``seed``
    is a guaranteed-interior pixel of the zone (never a label id, for the same
    reason as :class:`SeaZoneOverride`) — it may equal an ``impassable_seeds`` entry
    for the same zone; naming and passability are independent.
    """

    seed: tuple[int, int]
    display_name: str
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> "SeaZoneDisplayName":
        (seed,) = _as_seed_list([_require(d, "seed", ctx)], f"{ctx}.seed", canvas)
        display_name = _as_str(_require(d, "display_name", ctx), f"{ctx}.display_name")
        if not display_name:
            raise SchemaError(f"{ctx}.display_name: must be a non-empty string")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        return cls(seed=seed, display_name=display_name, note=note)


@dataclass(frozen=True)
class SeaZoneConfig:
    """The whole ``mapgen/config/sea_zones.json`` — canon seas + overrides."""

    canon_seas: tuple[CanonSea, ...]
    overrides: tuple[SeaZoneOverride, ...]
    merges: tuple[SeaZoneMerge, ...] = ()
    impassable_seeds: tuple[tuple[int, int], ...] = ()
    zone_names: tuple[SeaZoneDisplayName, ...] = ()


def _as_seed_list(value, ctx: str, canvas: tuple[int, int] | None = None
                  ) -> tuple[tuple[int, int], ...]:
    """A non-empty list of integer ``[x, y]`` pixel pairs, bounds-checked against
    ``canvas`` when it is known — the same seed-pixel idiom as :class:`InlandLake`."""
    if not isinstance(value, list) or not value:
        raise SchemaError(f"{ctx}: expected a non-empty list of [x, y] pixel pairs")
    out: list[tuple[int, int]] = []
    for i, seed_raw in enumerate(value):
        if (not isinstance(seed_raw, (list, tuple))) or len(seed_raw) != 2:
            raise SchemaError(f"{ctx}[{i}]: expected an [x, y] pixel pair, got {seed_raw!r}")
        sx = _as_int(seed_raw[0], f"{ctx}[{i}][0]")
        sy = _as_int(seed_raw[1], f"{ctx}[{i}][1]")
        if sx < 0 or sy < 0:
            raise SchemaError(f"{ctx}[{i}]: pixel coords must be non-negative, got ({sx}, {sy})")
        if canvas is not None:
            cw, ch = canvas
            if not (0 <= sx < cw and 0 <= sy < ch):
                raise SchemaError(f"{ctx}[{i}]: ({sx}, {sy}) is outside the canvas {cw}x{ch}")
        out.append((sx, sy))
    return tuple(out)


def _as_seed_list_or_empty(value, ctx: str, canvas: tuple[int, int] | None = None
                           ) -> tuple[tuple[int, int], ...]:
    """Like :func:`_as_seed_list`, but ``[]``/absent is valid (no impassable seeds
    declared) rather than an error."""
    if isinstance(value, list) and not value:
        return ()
    return _as_seed_list(value, ctx, canvas)


def load_sea_zones(path: Path, canvas: tuple[int, int] | None = None) -> SeaZoneConfig:
    """Load + validate the committed canon-sea seed config (authored order kept).

    Bounds-checks every seed against ``canvas`` when known and rejects a duplicate
    canon-sea name, exactly like :func:`load_out_of_scope_continents`. Additionally
    hard-errors on a **duplicate seed pixel across all canon seas** (two seas
    seeding one pixel is last-writer-wins in the seed raster — a silent authoring
    bug), and on an override whose ``canon_sea`` does not resolve to a declared
    name. Preserves authored order — it is the deterministic canon-index tie-break.
    """
    ctx = path.name
    data = _load_json(path)
    seas_raw = _require(data, "canon_seas", ctx)
    if not isinstance(seas_raw, list) or not seas_raw:
        raise SchemaError(f"{ctx}.canon_seas: expected a non-empty list")
    seas = [CanonSea.from_dict(s, f"{ctx}.canon_seas[{i}]", canvas)
            for i, s in enumerate(seas_raw)]

    names = [s.name for s in seas]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise SchemaError(f"{ctx}: duplicate canon-sea names {sorted(dupes)}")

    seen_seeds: dict[tuple[int, int], str] = {}
    for s in seas:
        for seed in s.seeds:
            if seed in seen_seeds:
                raise SchemaError(
                    f"{ctx}: seed pixel {list(seed)} is claimed by both "
                    f"'{seen_seeds[seed]}' and '{s.name}' — seeds must be unique"
                )
            seen_seeds[seed] = s.name

    overrides_raw = data.get("overrides", [])
    if not isinstance(overrides_raw, list):
        raise SchemaError(f"{ctx}.overrides: expected a list, got {type(overrides_raw).__name__}")
    overrides = [SeaZoneOverride.from_dict(o, f"{ctx}.overrides[{i}]", canvas)
                 for i, o in enumerate(overrides_raw)]
    declared = set(names)
    for i, o in enumerate(overrides):
        if o.canon_sea not in declared:
            raise SchemaError(
                f"{ctx}.overrides[{i}].canon_sea: '{o.canon_sea}' is not a declared canon sea"
            )

    merges_raw = data.get("merges", [])
    if not isinstance(merges_raw, list):
        raise SchemaError(f"{ctx}.merges: expected a list, got {type(merges_raw).__name__}")
    merges = [SeaZoneMerge.from_dict(m, f"{ctx}.merges[{i}]", canvas)
              for i, m in enumerate(merges_raw)]
    merge_names = [m.name for m in merges]
    dupe_merge_names = {n for n in merge_names if merge_names.count(n) > 1}
    if dupe_merge_names:
        raise SchemaError(f"{ctx}: duplicate merge names {sorted(dupe_merge_names)}")
    name_collisions = declared & set(merge_names)
    if name_collisions:
        raise SchemaError(
            f"{ctx}: merge name(s) {sorted(name_collisions)} collide with a declared canon sea"
        )
    for m in merges:
        for seed in m.seeds:
            if seed in seen_seeds:
                raise SchemaError(
                    f"{ctx}: merge '{m.name}' seed {list(seed)} is already claimed by "
                    f"canon sea '{seen_seeds[seed]}' — seeds must be unique across the file"
                )
            seen_seeds[seed] = f"merge:{m.name}"

    impassable_raw = data.get("impassable_seeds", [])
    impassable_seeds = _as_seed_list_or_empty(impassable_raw, f"{ctx}.impassable_seeds", canvas)
    for seed in impassable_seeds:
        if seed in seen_seeds and not seen_seeds[seed].startswith("merge:"):
            raise SchemaError(
                f"{ctx}.impassable_seeds: {list(seed)} is also a canon-sea seed "
                f"('{seen_seeds[seed]}') — pick a different interior pixel"
            )

    names_raw = data.get("zone_names", [])
    if not isinstance(names_raw, list):
        raise SchemaError(f"{ctx}.zone_names: expected a list, got {type(names_raw).__name__}")
    zone_names = [SeaZoneDisplayName.from_dict(zn, f"{ctx}.zone_names[{i}]", canvas)
                  for i, zn in enumerate(names_raw)]
    seen_name_seeds: set[tuple[int, int]] = set()
    for zn in zone_names:
        if zn.seed in seen_name_seeds:
            raise SchemaError(
                f"{ctx}.zone_names: seed pixel {list(zn.seed)} is claimed by more than one "
                f"zone_names entry — seeds must be unique within zone_names"
            )
        seen_name_seeds.add(zn.seed)

    return SeaZoneConfig(canon_seas=tuple(seas), overrides=tuple(overrides),
                          merges=tuple(merges), impassable_seeds=impassable_seeds,
                          zone_names=tuple(zone_names))


# ---------------------------------------------------------------------------
# States (the state-cell partition — land states and single-province sea zones)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Economics:
    """Per-state economics. ``subsistence_building``, ``arable_land`` and
    ``arable_resources`` come per state from the hand-authored worksheet through
    ``worldgen.land_economics`` (#3678), falling back per column to its defaults;
    ``capped_resources`` and ``resources`` are the real-world stand-ins unless the row sets
    them (#3696).
    ``traits`` are the state's ``state_trait_*`` ids in emission order, from the
    hand-authored ``mapgen/config/state_traits.json`` (``worldgen.state_traits``,
    #10270); empty emits no ``traits`` line. Validated as present-and-parse-valid,
    not balanced."""

    subsistence_building: str
    arable_land: int
    arable_resources: list[str]
    capped_resources: dict[str, int]
    #: ``resource = { ... }`` blocks as ``(type, depleted_type or "", discovered, undiscovered)``
    resources: tuple[tuple[str, str, int, int], ...] = ()
    #: ``traits = { ... }`` ids, in order (#10270); last field so positional constructors stay valid
    traits: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "Economics":
        subsistence = _as_str(_require(d, "subsistence_building", ctx), f"{ctx}.subsistence_building")
        arable_land = _as_int(_require(d, "arable_land", ctx), f"{ctx}.arable_land")
        if arable_land < 0:
            raise SchemaError(f"{ctx}.arable_land: must be >= 0")
        ar_raw = _require(d, "arable_resources", ctx)
        if not isinstance(ar_raw, list):
            raise SchemaError(f"{ctx}.arable_resources: expected a list")
        arable_resources = [_as_str(x, f"{ctx}.arable_resources[{i}]") for i, x in enumerate(ar_raw)]
        cap_raw = _require(d, "capped_resources", ctx)
        if not isinstance(cap_raw, dict):
            raise SchemaError(f"{ctx}.capped_resources: expected an object")
        capped: dict[str, int] = {}
        for k, v in cap_raw.items():
            n = _as_int(v, f"{ctx}.capped_resources.{k}")
            if n < 0:
                raise SchemaError(f"{ctx}.capped_resources.{k}: must be >= 0")
            capped[k] = n
        traits_raw = d.get("traits", [])
        if not isinstance(traits_raw, list):
            raise SchemaError(f"{ctx}.traits: expected a list")
        traits = tuple(_as_str(x, f"{ctx}.traits[{i}]") for i, x in enumerate(traits_raw))
        return cls(subsistence, arable_land, arable_resources, capped, traits=traits)


@dataclass(frozen=True)
class StateGeometry:
    """A state cell is defined either by an explicit ``polygon`` (with optional
    inland-sea ``holes``) or by a ``seeds`` set — ocean pixels are assigned to
    the nearest sea-zone seed, land pixels to the polygon that contains them."""

    kind: str  # "polygon" | "seeds"
    polygon: list[Point] | None
    holes: list[list[Point]]
    seeds: list[Point] | None

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "StateGeometry":
        gtype = _as_str(_require(d, "type", ctx), f"{ctx}.type")
        if gtype == "polygon":
            polygon = _as_polygon(_require(d, "polygon", ctx), f"{ctx}.polygon")
            holes_raw = d.get("holes", [])
            if not isinstance(holes_raw, list):
                raise SchemaError(f"{ctx}.holes: expected a list")
            holes = [_as_polygon(h, f"{ctx}.holes[{i}]") for i, h in enumerate(holes_raw)]
            return cls(kind="polygon", polygon=polygon, holes=holes, seeds=None)
        if gtype == "seeds":
            seeds_raw = _require(d, "seeds", ctx)
            if not isinstance(seeds_raw, list) or not seeds_raw:
                raise SchemaError(f"{ctx}.seeds: expected a non-empty list of points")
            seeds = [_as_point(p, f"{ctx}.seeds[{i}]") for i, p in enumerate(seeds_raw)]
            return cls(kind="seeds", polygon=None, holes=[], seeds=seeds)
        raise SchemaError(f"{ctx}.type: expected 'polygon' or 'seeds', got '{gtype}'")


@dataclass(frozen=True)
class State:
    key: str
    kind: str  # "land" | "sea"
    macro: str
    geometry: StateGeometry
    coastal: bool
    naval_exit: str | None
    economics: Economics | None
    impassable: list[Point] | None  # polygon marking an impassable sub-region

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "State":
        key = _as_str(_require(d, "key", ctx), f"{ctx}.key")
        if not key.startswith("STATE_"):
            raise SchemaError(f"{ctx}.key: must start with 'STATE_', got '{key}'")
        ctx = f"{ctx}({key})"
        kind = _as_str(_require(d, "kind", ctx), f"{ctx}.kind")
        if kind not in ("land", "sea"):
            raise SchemaError(f"{ctx}.kind: expected 'land' or 'sea', got '{kind}'")
        macro = _as_str(_require(d, "macro", ctx), f"{ctx}.macro")
        geometry = StateGeometry.from_dict(_require(d, "geometry", ctx), f"{ctx}.geometry")
        coastal = _as_bool(_require(d, "coastal", ctx), f"{ctx}.coastal")

        naval_exit = d.get("naval_exit")
        if naval_exit is not None:
            naval_exit = _as_str(naval_exit, f"{ctx}.naval_exit")
            if not naval_exit.startswith("STATE_"):
                raise SchemaError(f"{ctx}.naval_exit: must be a STATE_ key, got '{naval_exit}'")

        econ_raw = d.get("economics")
        economics = Economics.from_dict(econ_raw, f"{ctx}.economics") if econ_raw is not None else None

        impassable_raw = d.get("impassable")
        impassable = (
            _as_polygon(impassable_raw, f"{ctx}.impassable") if impassable_raw is not None else None
        )

        # Cross-field rules mirrored by validate_map.py's engine-invariant checks.
        if kind == "land":
            if economics is None:
                raise SchemaError(f"{ctx}: land state requires an 'economics' block")
            if coastal and naval_exit is None:
                raise SchemaError(f"{ctx}: coastal land state requires 'naval_exit'")
            if not coastal and naval_exit is not None:
                raise SchemaError(f"{ctx}: landlocked land state must not set 'naval_exit'")
        else:  # sea
            if naval_exit is not None:
                raise SchemaError(f"{ctx}: sea zone must not set 'naval_exit'")
            if coastal:
                raise SchemaError(f"{ctx}: sea zone must not be marked 'coastal'")

        return cls(key, kind, macro, geometry, coastal, naval_exit, economics, impassable)


def load_state_file(path: Path) -> list[State]:
    ctx = path.name
    data = _load_json(path)
    states_raw = _require(data, "states", ctx)
    if not isinstance(states_raw, list) or not states_raw:
        raise SchemaError(f"{ctx}.states: expected a non-empty list")
    return [State.from_dict(s, f"{ctx}.states[{i}]") for i, s in enumerate(states_raw)]


# ---------------------------------------------------------------------------
# Whole-world bundle
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class World:
    """Everything loaded from a geometry directory, validated and cross-checked."""

    coastlines: dict[str, list[Landmass]]  # keyed by coastline file stem, sorted
    relief: Relief | None
    rivers: list[River]
    states: list[State]  # sorted by key

    @property
    def land_states(self) -> list[State]:
        return [s for s in self.states if s.kind == "land"]

    @property
    def sea_states(self) -> list[State]:
        return [s for s in self.states if s.kind == "sea"]


def load_world(geometry_dir: str | Path) -> World:
    """Load + validate a whole geometry directory. Raises :class:`SchemaError`.

    Iterates directories in sorted order so the resulting :class:`World` is
    deterministic regardless of filesystem enumeration order.
    """
    root = Path(geometry_dir)
    if not root.is_dir():
        raise SchemaError(f"geometry directory not found: {root}")

    coastlines: dict[str, list[Landmass]] = {}
    coast_dir = root / "coastlines"
    if coast_dir.is_dir():
        for path in sorted(coast_dir.glob("*.json")):
            coastlines[path.stem] = load_coastline_file(path)

    relief_path = root / "relief.json"
    relief = load_relief(relief_path) if relief_path.is_file() else None

    rivers_path = root / "rivers.json"
    rivers = load_rivers(rivers_path) if rivers_path.is_file() else []

    states: list[State] = []
    states_dir = root / "states"
    if states_dir.is_dir():
        for path in sorted(states_dir.glob("*.json")):
            states.extend(load_state_file(path))

    _cross_check(states)
    states.sort(key=lambda s: s.key)
    return World(coastlines=coastlines, relief=relief, rivers=rivers, states=states)


def _cross_check(states: list[State]) -> None:
    """World-level invariants that a single file cannot see."""
    seen: dict[str, str] = {}
    sea_keys = {s.key for s in states if s.kind == "sea"}
    for s in states:
        if s.key in seen:
            raise SchemaError(f"duplicate state key '{s.key}'")
        seen[s.key] = s.macro
    for s in states:
        if s.naval_exit is not None and s.naval_exit not in sea_keys:
            raise SchemaError(
                f"{s.key}: naval_exit '{s.naval_exit}' is not a declared sea zone"
            )


# ---------------------------------------------------------------------------
# Source registration (the upstream ingestion schema)
# ---------------------------------------------------------------------------
#
# Stage-A ingestion (reproject -> segment -> composite) needs to know, per source
# image, how it lands on the provinces.png canvas. That mapping is committed as
# ``mapgen/registration/<source>.json`` and validated here on load, exactly like
# the downstream geometry schema above — a malformed hand-edit fails loudly at
# load time instead of silently mis-registering a source. ``sources.py`` adds the
# dimensioned cross-checks this structural pass deliberately omits (control points
# inside the source image, footprint inside the canvas, source in the manifest).

#: The projections the ingestion stage knows how to apply.
#:  * ``natural_earth_2``      — the Terraqueous oval; NE II forward polynomial.
#:  * ``equirectangular``      — already-rectangular sources (the satellite frame).
#:  * ``control_point_warp``   — regional maps warped by a smooth (thin-plate)
#:                               control-point field.
#:  * ``piecewise_affine_warp``— control points warped by a piecewise-affine field
#:                               over their Delaunay triangulation: continuous
#:                               across every triangle edge (shared vertices, so
#:                               seams cannot tear) but locally affine, so an
#:                               abrupt inter-region scale change is absorbed by
#:                               the straddling triangles instead of smeared across
#:                               the whole map the way one global thin-plate spline
#:                               does. Coverage is the convex hull of the points;
#:                               outside it there is no data (see
#:                               ``reproject.PiecewiseAffineFit``). Right for a
#:                               scale-collage source (the TWW3 Old World mod
#:                               parchment, whose regions are drawn at different
#:                               scales).
#:  * ``frame_alias``          — a crop/rescale of another registered source; it
#:                               borrows that source's control points rather than
#:                               duplicating them (see :class:`FrameAlias`).
PROJECTION_KINDS = ("natural_earth_2", "equirectangular", "control_point_warp",
                    "piecewise_affine_warp", "frame_alias")

#: Minimum control points per projection. A control-point warp needs at least an
#: affine's worth (3); a piecewise-affine warp needs at least one triangle (3);
#: the parametric projections need 2 to fit scale/placement; an alias needs none,
#: because its placement comes entirely from its parent.
_MIN_CONTROL_POINTS = {
    "natural_earth_2": 2,
    "equirectangular": 2,
    "control_point_warp": 3,
    "piecewise_affine_warp": 3,
    "frame_alias": 0,
}


@dataclass(frozen=True)
class ControlPoint:
    """One source-pixel <-> canvas-pixel correspondence, hand-picked from a
    recognizable feature. ``note`` records which feature (a cape, a graticule
    crossing, an image corner) so the choice is auditable later."""

    source: Point
    canvas: Point
    note: str

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "ControlPoint":
        source = _as_point(_require(d, "source", ctx), f"{ctx}.source")
        canvas = _as_point(_require(d, "canvas", ctx), f"{ctx}.canvas")
        note = _as_str(d.get("note", ""), f"{ctx}.note")
        for label, (x, y) in (("source", source), ("canvas", canvas)):
            if x < 0 or y < 0:
                raise SchemaError(f"{ctx}.{label}: pixel coords must be non-negative, got ({x}, {y})")
        return cls(source=source, canvas=canvas, note=note)


@dataclass(frozen=True)
class FrameAlias:
    """This source is a crop/rescale of another registered source's frame.

    Four of the Immortal Empires references are the *same picture* at different
    crops and scales (measured — see ``mapgen/SOURCES.md``). Authoring dense
    control points four times would be four chances to author them inconsistently,
    and a later correction would have to be applied four times. Instead one record
    carries the warp and the siblings declare the fixed affine that takes their
    own pixels into its:

        parent_px = source_px * scale + offset

    ``scale`` is deliberately expressed in the direction that needs no division —
    a sibling at 0.6673x the master records ``scale = 1/0.6673``, computed once
    here rather than inverted at every call site.
    """

    of: str
    scale: Point
    offset: Point

    def to_parent_px(self, x, y):
        """Map this source's pixel coordinates into the parent's."""
        return (x * self.scale[0] + self.offset[0],
                y * self.scale[1] + self.offset[1])

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "FrameAlias":
        of = _as_str(_require(d, "of", ctx), f"{ctx}.of")
        scale = _as_point(_require(d, "scale", ctx), f"{ctx}.scale")
        offset = _as_point(_require(d, "offset", ctx), f"{ctx}.offset")
        if scale[0] <= 0 or scale[1] <= 0:
            raise SchemaError(f"{ctx}.scale: must be positive, got {scale}")
        return cls(of=of, scale=scale, offset=offset)


@dataclass(frozen=True)
class SourceRegistration:
    """How one reference image registers onto the canvas.

    ``source`` is the image's filename (cross-checked against the SHA-256 manifest
    by ``sources.py``). ``crop`` (optional, source px) is the region kept — e.g.
    the Terraqueous oval minus its polar insets. ``footprint`` (canvas px) is the
    box this source contributes to; on an overlap the higher ``precedence`` wins.
    """

    source: str
    role: str
    projection: str
    control_points: list[ControlPoint]
    crop: tuple[float, float, float, float] | None
    footprint: tuple[float, float, float, float]
    precedence: int
    layer_precedence: dict[str, int] = field(default_factory=dict)
    frame_alias: FrameAlias | None = None
    #: ``(h, w)`` of the frame the control points' source px live in — lets a
    #: consumer drape a painting of that frame at ANY resolution (it scales its
    #: own grid to this). ``None`` on older records, where painting==master frame
    #: is assumed. Written by ``fit_registration`` from the seed's ``master_shape``.
    master_shape: tuple[int, int] | None = None

    @property
    def is_alias(self) -> bool:
        return self.projection == "frame_alias"

    def precedence_for(self, layer: str) -> int:
        """Precedence for one *kind* of contribution, falling back to the record's
        overall ``precedence``.

        A source can be authoritative for one thing and useless for another. The
        Total War relief is the sharpest elevation detail we have, but it is a
        near-top-down 3-D render registered through five hand-picked points, so
        it must never be allowed to move a shoreline that the Terraqueous globe
        pins to sub-pixel accuracy. One number per source cannot express that;
        ``layer_precedence`` can.
        """
        return self.layer_precedence.get(layer, self.precedence)

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "SourceRegistration":
        source = _as_str(_require(d, "source", ctx), f"{ctx}.source")
        ctx = f"{ctx}({source})"
        role = _as_str(_require(d, "role", ctx), f"{ctx}.role")
        projection = _as_str(_require(d, "projection", ctx), f"{ctx}.projection")
        if projection not in PROJECTION_KINDS:
            raise SchemaError(
                f"{ctx}.projection: expected one of {PROJECTION_KINDS}, got '{projection}'"
            )

        cps_raw = _require(d, "control_points", ctx)
        if not isinstance(cps_raw, list):
            raise SchemaError(f"{ctx}.control_points: expected a list, got {type(cps_raw).__name__}")
        control_points = [
            ControlPoint.from_dict(c, f"{ctx}.control_points[{i}]") for i, c in enumerate(cps_raw)
        ]
        need = _MIN_CONTROL_POINTS[projection]
        if len(control_points) < need:
            raise SchemaError(
                f"{ctx}.control_points: {projection} needs at least {need}, got {len(control_points)}"
            )

        crop_raw = d.get("crop")
        crop = _as_bbox(crop_raw, f"{ctx}.crop") if crop_raw is not None else None
        footprint = _as_bbox(_require(d, "footprint", ctx), f"{ctx}.footprint")

        precedence = _as_int(_require(d, "precedence", ctx), f"{ctx}.precedence")
        if precedence < 0:
            raise SchemaError(f"{ctx}.precedence: must be >= 0, got {precedence}")

        lp_raw = d.get("layer_precedence", {})
        if not isinstance(lp_raw, dict):
            raise SchemaError(f"{ctx}.layer_precedence: expected an object, got {type(lp_raw).__name__}")
        layer_precedence: dict[str, int] = {}
        for k, v in lp_raw.items():
            if not isinstance(k, str) or not k:
                raise SchemaError(f"{ctx}.layer_precedence: layer names must be non-empty strings")
            n = _as_int(v, f"{ctx}.layer_precedence.{k}")
            if n < 0:
                raise SchemaError(f"{ctx}.layer_precedence.{k}: must be >= 0, got {n}")
            layer_precedence[k] = n

        alias_raw = d.get("frame_alias")
        if projection == "frame_alias":
            if alias_raw is None:
                raise SchemaError(f"{ctx}: projection 'frame_alias' requires a 'frame_alias' block")
            if not isinstance(alias_raw, dict):
                raise SchemaError(f"{ctx}.frame_alias: expected an object, got {type(alias_raw).__name__}")
            frame_alias = FrameAlias.from_dict(alias_raw, f"{ctx}.frame_alias")
            if frame_alias.of == source:
                raise SchemaError(f"{ctx}.frame_alias.of: a source cannot alias itself")
            # Control points on an alias would be silently ignored, which is worse
            # than refusing them: the author would think they had an effect.
            if control_points:
                raise SchemaError(
                    f"{ctx}: a frame_alias takes its placement from '{frame_alias.of}' — "
                    f"remove its {len(control_points)} control point(s) and correct the parent instead"
                )
        else:
            if alias_raw is not None:
                raise SchemaError(
                    f"{ctx}: 'frame_alias' is only meaningful with projection 'frame_alias', "
                    f"not '{projection}'"
                )
            frame_alias = None

        # A control point's source pixel must fall inside the crop it is measured
        # against (when one is given) — a point outside the kept region is a
        # mis-pick that would warp garbage into the canvas.
        if crop is not None:
            for i, cp in enumerate(control_points):
                sx, sy = cp.source
                if not (crop[0] <= sx <= crop[2] and crop[1] <= sy <= crop[3]):
                    raise SchemaError(
                        f"{ctx}.control_points[{i}].source ({sx}, {sy}) lies outside crop {crop}"
                    )

        ms_raw = d.get("master_shape")
        if ms_raw is None:
            master_shape = None
        else:
            if not isinstance(ms_raw, (list, tuple)) or len(ms_raw) != 2:
                raise SchemaError(
                    f"{ctx}.master_shape: expected [h, w], got {ms_raw!r}")
            mh = _as_int(ms_raw[0], f"{ctx}.master_shape[0]")
            mw = _as_int(ms_raw[1], f"{ctx}.master_shape[1]")
            if mh <= 0 or mw <= 0:
                raise SchemaError(f"{ctx}.master_shape: must be positive, got {ms_raw!r}")
            master_shape = (mh, mw)

        return cls(source, role, projection, control_points, crop, footprint,
                   precedence, layer_precedence, frame_alias, master_shape)


def load_registration_file(path: Path) -> SourceRegistration:
    return SourceRegistration.from_dict(_load_json(path), path.name)


# ---------------------------------------------------------------------------
# Colour -> elevation LUT (the Terraqueous legend ramp, committed)
# ---------------------------------------------------------------------------
#
# The Terraqueous globe encodes elevation as a stepped colour ramp with a printed
# legend. Sampling that legend once and committing the result is what makes the
# heightmap reproducible from (local source + committed data): the LUT is our own
# measurement of the ramp, not a copy of the artwork.

@dataclass(frozen=True)
class ElevationBand:
    """One legend swatch: its sampled colour and the elevation range it means."""

    rgb: tuple[int, int, int]
    low_m: float
    high_m: float
    label: str

    @property
    def mid_m(self) -> float:
        return (self.low_m + self.high_m) / 2.0

    @classmethod
    def from_dict(cls, d: dict, ctx: str) -> "ElevationBand":
        rgb_raw = _require(d, "rgb", ctx)
        if (not isinstance(rgb_raw, (list, tuple))) or len(rgb_raw) != 3:
            raise SchemaError(f"{ctx}.rgb: expected [r, g, b], got {rgb_raw!r}")
        rgb = tuple(_as_int(v, f"{ctx}.rgb[{i}]") for i, v in enumerate(rgb_raw))
        for i, v in enumerate(rgb):
            if not (0 <= v <= 255):
                raise SchemaError(f"{ctx}.rgb[{i}]: must be 0..255, got {v}")
        low = _as_number(_require(d, "low_m", ctx), f"{ctx}.low_m")
        high = _as_number(_require(d, "high_m", ctx), f"{ctx}.high_m")
        if high <= low:
            raise SchemaError(f"{ctx}: expected low_m < high_m, got {low} / {high}")
        return cls(rgb, low, high, _as_str(d.get("label", ""), f"{ctx}.label"))


@dataclass(frozen=True)
class ElevationLUT:
    """The sampled ramp. Bands run deepest-first; the first ``sea_band_count``
    are ocean and the rest are land, which is where the 0 m break sits.

    ``paper_rgb`` is the un-inked page colour. It matters because the Terraqueous
    oval deliberately leaves the polar Chaos Wastes blank, and blank paper is
    nearer the deepest-ocean swatch than to any land swatch — without an explicit
    paper entry the poles would classify as ocean.
    """

    source: str
    bands: list[ElevationBand]
    sea_band_count: int
    paper_rgb: tuple[int, int, int]
    paper_elevation_m: float

    @property
    def land_bands(self) -> list[ElevationBand]:
        return self.bands[self.sea_band_count:]


def load_elevation_lut(path: Path) -> ElevationLUT:
    ctx = path.name
    d = _load_json(path)
    source = _as_str(_require(d, "source", ctx), f"{ctx}.source")
    bands_raw = _require(d, "bands", ctx)
    if not isinstance(bands_raw, list) or len(bands_raw) < 2:
        raise SchemaError(f"{ctx}.bands: expected a list of at least 2 bands")
    bands = [ElevationBand.from_dict(b, f"{ctx}.bands[{i}]") for i, b in enumerate(bands_raw)]
    for i in range(1, len(bands)):
        if bands[i].low_m < bands[i - 1].low_m:
            raise SchemaError(f"{ctx}.bands[{i}]: bands must be ordered deepest-first")

    sea_n = _as_int(_require(d, "sea_band_count", ctx), f"{ctx}.sea_band_count")
    if not (0 < sea_n < len(bands)):
        raise SchemaError(f"{ctx}.sea_band_count: must be between 1 and {len(bands) - 1}, got {sea_n}")
    # The land/sea split has to land exactly on the ramp's own 0 m break.
    if bands[sea_n - 1].high_m != 0 or bands[sea_n].low_m != 0:
        raise SchemaError(
            f"{ctx}: sea_band_count={sea_n} does not fall on the 0 m break "
            f"(band {sea_n - 1} ends at {bands[sea_n - 1].high_m}, band {sea_n} starts at {bands[sea_n].low_m})"
        )

    paper_raw = _require(d, "paper_rgb", ctx)
    if (not isinstance(paper_raw, (list, tuple))) or len(paper_raw) != 3:
        raise SchemaError(f"{ctx}.paper_rgb: expected [r, g, b], got {paper_raw!r}")
    paper = tuple(_as_int(v, f"{ctx}.paper_rgb[{i}]") for i, v in enumerate(paper_raw))
    paper_m = _as_number(_require(d, "paper_elevation_m", ctx), f"{ctx}.paper_elevation_m")
    if paper_m <= 0:
        raise SchemaError(f"{ctx}.paper_elevation_m: blank page is polar land, so it must be > 0")

    return ElevationLUT(source, bands, sea_n, paper, paper_m)


def load_registrations(registration_dir: str | Path) -> list[SourceRegistration]:
    """Load + validate every ``mapgen/registration/*.json`` (sorted, deterministic).

    Raises :class:`SchemaError` on any malformed record or a duplicate source.
    """
    root = Path(registration_dir)
    if not root.is_dir():
        raise SchemaError(f"registration directory not found: {root}")
    regs: list[SourceRegistration] = []
    seen: set[str] = set()
    for path in sorted(root.glob("*.json")):
        reg = load_registration_file(path)
        if reg.source in seen:
            raise SchemaError(f"duplicate registration for source '{reg.source}'")
        seen.add(reg.source)
        regs.append(reg)
    return regs


def _load_json(path: Path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError as exc:
        raise SchemaError(f"file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise SchemaError(f"{path.name}: invalid JSON — {exc}") from exc
