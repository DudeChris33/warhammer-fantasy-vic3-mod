"""Ulthuan's magical climate: the one definition every climate consumer reads (#11805).

Ruling (Chris, 2026-11-20): Ulthuan is temperate across the whole island with no winter, except its
mountains (the Annulii) and the wasteland of Nagarythe, and it is excluded from the geography-based
climate projections. The hand-authored ``mapgen/config/ulthuan_climate.json`` carries the ruling, the
rule's zone and the Nagarythe states; this module turns it into canvas masks from committed upstream
data only, so it can run before ``generate_land_regions.py``:

* **Ulthuan** (``land``): the land regions that ``scope_additions.region_realms`` gives the realm of the
  addition named ``addition`` (placeholder regions skipped, as ``generate_land_regions.py`` calls it),
  clipped to that addition's box. Region membership comes from ``map_data/provinces.png`` +
  ``mapgen/derived/provinces_index.json`` + ``land_regions_index.json`` (:func:`colour_regions`, also
  the state membership of ``generate_terrain_masks.py``'s biome grid).
* **Mountains**: Ulthuan's impassable land provinces (``provinces_index.json`` ``impassable``).
* **Nagarythe**: the land regions holding the config's anchors. An anchor off land or outside Ulthuan
  is a ``SystemExit``.
* **Rule land** (``rule``): Ulthuan minus Nagarythe minus the mountains. Exception land is unconstrained.

Readers: ``generate_climate_zones.py`` (rule land takes ``zone``), ``generate_season_masks.py`` (no snow
or frost on rule land), ``generate_vegetation.py`` (all of Ulthuan is exempt from the tree latitude
rules) and ``validate_ulthuan_climate.py`` (the gate, through the ``check_*`` helpers and :func:`per_state`
below). ``generate_terrain_masks.py`` reuses :func:`colour_regions` / :func:`regions_of` for its own state
membership. Pure numpy, no RNG.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import raster, scope_additions

TOOLS_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = TOOLS_DIR.parent
CONFIG_PATH = TOOLS_DIR / "config" / "ulthuan_climate.json"
SCOPE_ADDITIONS_PATH = TOOLS_DIR / "config" / "in_scope_additions.json"
PROVINCES_PNG = REPO_ROOT / "map_data" / "provinces.png"
PROVINCES_INDEX = TOOLS_DIR / "derived" / "provinces_index.json"
LAND_REGIONS_INDEX = TOOLS_DIR / "derived" / "land_regions_index.json"


@dataclass(frozen=True)
class NagarytheRow:
    state: str
    anchor: tuple[int, int]
    source: str


@dataclass(frozen=True)
class Definition:
    addition: str
    zone: str
    nagarythe: tuple[NagarytheRow, ...]


@dataclass
class Masks:
    """Canvas-shaped bool masks; ``region`` is the int32 land-region label raster (0 = none)."""
    land: np.ndarray
    nagarythe: np.ndarray
    mountains: np.ndarray
    rule: np.ndarray
    region: np.ndarray

    @property
    def exception(self) -> np.ndarray:
        return self.land & ~self.rule


def load(path: Path = CONFIG_PATH) -> Definition:
    """Parse the config; a malformed row is a ``SystemExit`` naming the file."""
    name = Path(path).name
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    unknown = sorted(set(data) - {"_comment", "addition", "zone", "nagarythe"})
    if unknown:
        raise SystemExit(f"{name}: unknown key(s) {unknown}")
    for key in ("_comment", "addition", "zone", "nagarythe"):
        if key not in data:
            raise SystemExit(f"{name}: missing {key!r}")
    rows = []
    seen = set()
    for i, raw in enumerate(data["nagarythe"]):
        try:
            state, anchor, source = str(raw["state"]), raw["anchor"], str(raw["source"]).strip()
        except KeyError as exc:
            raise SystemExit(f"{name}: nagarythe[{i}] is missing {exc}")
        if not state.startswith("STATE_") or state in seen:
            raise SystemExit(f"{name}: nagarythe[{i}]: state {state!r} is not a STATE_ key or is repeated")
        if not source:
            raise SystemExit(f"{name}: nagarythe[{i}] ({state}): a row needs its canon source")
        if len(anchor) != 2:
            raise SystemExit(f"{name}: nagarythe[{i}] ({state}): anchor must be [x, y]")
        seen.add(state)
        rows.append(NagarytheRow(state, (int(anchor[0]), int(anchor[1])), source))
    return Definition(str(data["addition"]), str(data["zone"]), tuple(rows))


def pack_rgb(rgb: np.ndarray) -> np.ndarray:
    """``(H, W, 3)`` uint8 -> ``(H, W)`` uint32 ``0xRRGGBB``."""
    a = rgb.astype(np.uint32)
    return (a[..., 0] << 16) | (a[..., 1] << 8) | a[..., 2]


def colour_regions(provinces_index: dict, land_regions_index: dict) -> dict[int, int]:
    """Packed land-province colour -> land region id, from the two committed indices.

    A land province the land-regions index does not cover is a ``SystemExit`` (the indices are from
    different runs)."""
    region_of_label = {int(p): int(cell["region"]) for cell in land_regions_index["cells"] for p in cell["provinces"]}
    out: dict[int, int] = {}
    for c in provinces_index["cells"]:
        if c["kind"] != "land":
            continue
        if int(c["label"]) not in region_of_label:
            raise SystemExit(f"land_regions_index.json does not cover land province label {c['label']}")
        r, g, b = (int(v) for v in c["color"])
        out[(r << 16) | (g << 8) | b] = region_of_label[int(c["label"])]
    return out


def regions_of(packed: np.ndarray, colour_region: dict[int, int], missing: int = -1) -> np.ndarray:
    """Region id per pixel of a packed colour array; ``missing`` where the colour is no land province."""
    uniq, inv = np.unique(packed, return_inverse=True)
    lut = np.array([colour_region.get(int(u), missing) for u in uniq], np.int32)
    return lut[inv].reshape(packed.shape)


def impassable_colours(provinces_index: dict) -> np.ndarray:
    return np.array(sorted(int(c["hex"][1:], 16) for c in provinces_index["cells"]
                           if c["kind"] == "land" and c.get("impassable")), np.uint32)


def masks(packed: np.ndarray, provinces_index: dict, land_regions_index: dict,
          scope_cfg: scope_additions.ScopeAdditions, definition: Definition) -> Masks:
    """The four canvas masks from the packed province bitmap, the two indices and the configs."""
    region = regions_of(packed, colour_regions(provinces_index, land_regions_index), missing=0)
    skip = {int(c["region"]) for c in land_regions_index["cells"] if c["kind"] != "drawn"}
    try:
        realm_of = scope_additions.region_realms(region, scope_cfg, skip=skip)
    except scope_additions.ScopeAdditionError as e:
        raise SystemExit(f"{SCOPE_ADDITIONS_PATH.name}: {e}")
    boxes = [a for a in scope_cfg.additions if a.name == definition.addition]
    if len(boxes) != 1 or boxes[0].box is None:
        raise SystemExit(f"{CONFIG_PATH.name}: addition {definition.addition!r} must name exactly one box "
                         f"addition of {SCOPE_ADDITIONS_PATH.name}")
    realm = boxes[0].realm
    x0, y0, x1, y1 = boxes[0].box
    ids = np.array(sorted(r for r, rl in realm_of.items() if rl == realm), np.int32)
    land = np.zeros(region.shape, bool)
    land[y0:y1, x0:x1] = np.isin(region[y0:y1, x0:x1], ids)
    nag = np.zeros(region.shape, bool)
    for row in definition.nagarythe:
        ax, ay = row.anchor
        if not (0 <= ax < region.shape[1] and 0 <= ay < region.shape[0]) or region[ay, ax] <= 0:
            raise SystemExit(f"{CONFIG_PATH.name}: {row.state} anchor {list(row.anchor)} is not on land")
        if not land[ay, ax]:
            raise SystemExit(f"{CONFIG_PATH.name}: {row.state} anchor {list(row.anchor)} lies outside Ulthuan")
        nag |= land & (region == region[ay, ax])
    mountains = land & np.isin(packed, impassable_colours(provinces_index))
    rule = land & ~nag & ~mountains
    return Masks(land, nag, mountains, rule, region)


def load_masks(path: Path = CONFIG_PATH) -> tuple[Definition, Masks]:
    """Read the committed inputs and build the masks (the readers' one entry point)."""
    for p, hint in ((PROVINCES_PNG, "generate_provinces.py"), (PROVINCES_INDEX, "generate_provinces.py"),
                    (LAND_REGIONS_INDEX, "generate_provinces.py"), (path, "(hand-authored)")):
        if not Path(p).is_file():
            raise SystemExit(f"{p} not found -- run mapgen/{hint} first")
    definition = load(path)
    rgb = raster.read_rgb_png(PROVINCES_PNG)
    packed = pack_rgb(rgb)
    del rgb
    cfg = scope_additions.load(SCOPE_ADDITIONS_PATH, (packed.shape[1], packed.shape[0]))
    m = masks(packed, json.loads(PROVINCES_INDEX.read_text(encoding="utf-8")),
              json.loads(LAND_REGIONS_INDEX.read_text(encoding="utf-8")), cfg, definition)
    return definition, m


# --------------------------------------------------------------------------- checks (validate_ulthuan_climate.py)
# Each takes arrays of one frame and returns the bool mask of violating pixels or cells; :func:`per_state`
# turns a mask into per-state counts. Exception land is never tested.

#: Farmland classes rule land may carry (``climate_economics.CLASS_IDS`` names).
TEMPERATE_CLASSES = ("temperate_forest_hill", "temperate_river_plain")


def check_zone(layer: np.ndarray, rule: np.ndarray, zone_id: int) -> np.ndarray:
    """(a) Rule-land pixels whose climate zone is not the rule's."""
    return rule & (layer != zone_id)


def block_majority(mask: np.ndarray, q: int) -> np.ndarray:
    """Cells of a ``q`` x ``q`` grid more than half of whose pixels are set (shape divisible by ``q``)."""
    h, w = mask.shape
    return mask.reshape(h // q, q, w // q, q).sum(axis=(1, 3)) * 2 > q * q


def check_biome(biome_grid: np.ndarray, rule: np.ndarray, family_ids: list[int], q: int = 4) -> np.ndarray:
    """(b) Rule-land pixels in a biome-grid cell that is mostly rule land and not in the temperate family.
    ``rule`` is canvas-shaped, ``biome_grid`` is its ``q``-reduced grid."""
    bad_cell = block_majority(rule, q) & ~np.isin(biome_grid, family_ids)
    return rule & np.kron(bad_cell, np.ones((q, q), bool))


def check_class(biome_grid: np.ndarray, layer: np.ndarray, rule: np.ndarray, abs_lat_rows: np.ndarray,
                biome_names: list[str], wind_codes: dict[int, str], q: int = 4) -> np.ndarray:
    """(c) Rule-land pixels the farmland model (``climate_economics.classify``, per pixel as
    ``class_pixels`` samples it) does not give a temperate class, in biome-grid cells that are mostly rule
    land: the cell rule of :func:`check_biome`. The biome grid holds one class per cell, so a rule pixel in a
    cell that is mostly exception land (a Nagarythe wasteland cell on the border) is exception land at the
    grid's resolution."""
    from . import climate_economics as ce
    h, w = rule.shape
    bio = biome_grid[(np.arange(h) // q)[:, None], (np.arange(w) // q)[None, :]]
    cls, _ = ce.classify(bio, layer, np.asarray(abs_lat_rows, np.float64)[:, None], biome_names, wind_codes)
    ok = np.isin(cls, [ce.CLASS_IDS.index(c) for c in TEMPERATE_CLASSES])
    return rule & np.kron(block_majority(rule, q), np.ones((q, q), bool)) & ~ok


def check_snow_material(snow_mask: np.ndarray, rule: np.ndarray) -> np.ndarray:
    """(e) Rule-land pixels that carry any of the terrain's ``snow`` material (``mask_snow.png`` > 0)."""
    return rule & (snow_mask > 0)


def check_season(strict2: np.ndarray, cold2: np.ndarray, snow: np.ndarray, frost: np.ndarray,
                 buffer: float) -> np.ndarray:
    """(d) Strict cells with any snow or frost coverage, except those within ``buffer`` cells of a cold
    cell (the carve's blur reaches that far)."""
    from scipy import ndimage
    near_cold = ndimage.distance_transform_edt(~cold2) <= buffer if cold2.any() else np.zeros(cold2.shape, bool)
    return strict2 & ~near_cold & ((snow > 0.0) | (frost > 0.0))


def per_state(bad: np.ndarray, labels: np.ndarray, keys: list[str]) -> dict[str, int]:
    """Counts of ``bad`` by state; ``labels`` indexes ``keys`` (-1 = no state, counted as ``(no state)``)."""
    out: dict[str, int] = {}
    if not bad.any():
        return out
    ids, n = np.unique(labels[bad], return_counts=True)
    for i, c in zip(ids.tolist(), n.tolist()):
        out[keys[i] if i >= 0 else "(no state)"] = int(c)
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def mask_sha256(mask: np.ndarray) -> str:
    """SHA-256 of a bool mask's packed bits (row order): its identity, whatever file it came from."""
    return hashlib.sha256(np.packbits(np.ascontiguousarray(mask, dtype=bool)).tobytes()).hexdigest()


def config_sha256(path: Path = CONFIG_PATH) -> str:
    """The config's hash with a BOM stripped and ``\\r\\n`` folded (a CRLF checkout does not move it)."""
    data = Path(path).read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
