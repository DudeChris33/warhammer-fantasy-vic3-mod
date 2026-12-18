"""Starting armies and fleets as game script: ``common/history/military_formations/NN_*.txt`` (#12074).

Turns the hand-authored ``mapgen/config/military_history/formations.json`` (see its README) and the committed start
(``common/history/{states,pops,countries}``, ``map_data/state_regions``, ``common/strategic_regions``,
``common/combat_unit_types``) into vanilla's history shape::

    MILITARY_FORMATIONS = {
    	c:TAG ?= {
    		create_military_formation = {
    			type = army
    			hq_region = sr:region_x
    			name = <loc key>                  # only where the config names it
    			combat_unit = { type = unit_type:<id> state_region = s:STATE_X count = N }
    		}
    		create_military_formation = {
    			type = fleet
    			hq_region = sr:region_x
    			name = <loc key>
    			ship = { type = ship_type:<id> count = N }
    		}
    	}
    }

(vanilla ``00_military_formations_europe.txt``, ``name = 1_Armee`` after ``hq_region`` at :6;
``create_military_formation`` in ``docs/effects.log``). No ``supply_hub`` (vanilla sets it on no fleet),
``service_type`` or ``mobilization_options``. Ships take their names from ``common/ship_name_definitions`` (a national
list where one exists for the tag, else the fallbacks).

NAMES (#12143)
--------------
The config's optional ``names`` block, per tag: ``armies`` (``{land region: [loc key, ...]}``, given to that region's
formations in chunk order), ``fleets`` (loc keys in fleet order) and ``detachments`` (``{name, state, group,
battalions}``: a named formation of one group at one owned state, such as a knightly order at its seat). Detachments
are carved out of the tag's own share before the rest is placed: their battalions are reserved from the seat's cap
(pops and barracks room), so the tag's total and the barracks rule are unchanged; each is its own army, emitted after
the region armies. Detachments count toward the army cap (``army_cap``, #14187: 1 + the land strategic regions the tag
holds states in); the excess, the last in config order first, folds into the first army of its seat's region with room
(warned), and region armies alone over the cap are a hard error. Hard errors: a bad or duplicate key, a key with no entry in ``localization/{english,replace/english}``,
a seat the tag does not own, a group the tag has no unit type for, a seat whose room is smaller than its detachments,
detachments that leave the tag nothing else. Warnings: a name row for a region with no army, unused names, an
unnamed chunk or fleet of a named tag, a row for a tag that fields nothing. ``check_texts`` re-reads every emitted
``name`` and fails on a key with no loc entry or a key used twice.

COMMANDERS (#12136)
-------------------
A ``names`` row may carry ``commanders``: ``{<one of the row's own formation name keys>: [<character template id>, ...]}``.
Vanilla creates a starting general or admiral inside the formations history and moves him into the formation
(``00_military_formations_europe.txt``: ``save_scope_as`` inside ``create_military_formation``, then ``create_character``
with a ``template`` and its own ``save_scope_as``, then ``scope:<character> = { transfer_to_formation = scope:<formation> }``;
the effects are in ``docs/effects.log``), and this module emits exactly that after the formation, the formation's scope
being its name key and the character's ``wh_commander_<template id in lower case>``. The template is a normal
``common/character_templates`` entry and is created only here. Hard errors: a formation key that is none of the row's
own names, a template id used twice or malformed, a template not under ``common/character_templates``, one that
``common/history/characters`` also creates (he would exist twice), a fleet whose commander's role is not ``admiral``
(an army: ``general``), a named formation the plan does not emit. ``check_texts`` re-reads the emitted blocks and fails
on a ``save_scope_as`` or a character that is not the config's.

ARMY NAMES (#12092)
-------------------
A ``tags`` row may carry ``army_names``: ``{"STATE_<NAME>": <loc key>}``, naming the army whose home state that is
(``Army.home``: the state holding most of its battalions, a tie to the state emitted first). It is applied after the
plan, to region armies only: a ``names`` detachment is never a home. Hard errors: a key that is no army's home (the
layout moved under the names), a key that is the home of more than one army, a key on an army the ``names`` block
already names (one army, two names), a malformed or repeated loc key, a loc key with no entry in
``localization/{english,replace/english}`` (``Config.name_keys`` lists it beside the ``names`` keys). An army with no
key stays unnamed and the engine names it; the "unnamed formation of a named tag" warning is given after both passes.

WHO IS ARMED
------------
Every tag that ``common/history/states`` creates a state for, except ``c:UNO`` and ``decentralized`` tags (no
vanilla decentralized tag has a formation) and tags the config sets to ``"none"``. Dormant tags own no state and are
never seen.

SIZE
----
``target_battalions`` (vanilla's world total) is shared over the armed tags: ``min_battalions`` each first, the rest
by largest remainder over ``pops x weight`` (the tag's ``weight``, else its faction's), ties by tag. The faction is
the tag's starting-technology preset (``effect_starting_technology_<faction>_tech`` in its country history), unless
the config's ``tags`` row names one; a faction with no ``factions`` row is a hard error.

BARRACKS CAP (#12114)
---------------------
The engine adds one barracks level per starting battalion on top of any ``building_barrack`` level that
``common/history/buildings`` places, and cuts a state back to its barracks max level at load
(``building_manager.cpp:1579``). That max is the owner's army-model law: the sum of
``state_building_barrack_max_level_add`` over the tag's laws in ``common/laws`` (militia 5, levies 25, warrior caste
50, professional 100). So a (state, tag) holds at most ``min(pops // pops_per_battalion, law cap - history barracks
levels)`` battalions, and a tag at most the sum over its states. Building history emits no barracks since #14322 (the
engine mans every history barracks level with a battalion in an army of its own, beside the formations), so the
history term is 0 and ``check_texts`` fails any level it meets for an armed tag; the term stays, harmless at 0. A tag
whose laws are unresolved or set no cap takes the smallest cap any law sets (fail closed, warned). Any other file under ``common/`` that sets the modifier is a hard
error, since the cap would then be one this module does not model. The world share is apportioned under the tag
capacities, so a capped tag's overflow goes to tags with room and the total stays ``target_battalions``; a world
capacity below the target is a hard error (a ruling for Chris, not a silent cut).

WHERE
-----
A tag's battalions go to its states by pops (largest remainder under the per-state cap above), grouped by strategic
region. A region left below ``min_region_battalions`` hands its battalions to the main region (the capital's, when
the tag owns the capital, else the one with most battalions), whose states then share them again by pops, as far as
the main region's states have room; a small region that does not fit keeps its own formation. So every combat
unit's state is inside its formation's ``hq_region``. Each region's total splits into ``ceil(n / max_formation_battalions)``
near-equal formations; states fill them in order of pops.

WHAT
----
Each formation's battalions split over infantry / cavalry / artillery by the mix (largest remainder). The unit type
of a group is the last type of that group in ``common/combat_unit_types`` file order whose every unlocking
technology the tag has researched: the engine's own default rule (the file's header comment) under the tech gate,
failing closed (an unresolved tag has no techs). A group with no such type gives its share to infantry;
``combat_unit_type_irregular_infantry`` needs no tech. Inside a formation the groups are spread evenly over its
states.

FLEETS
------
Only the tags in ``navies``. ``target_ships`` is shared over them by weight (largest remainder). HQ = the land
region holding most of the tag's port states whose port hub province the tag owns (ties: the capital's region, then
name); a listed armed tag with no such port is a hard error. Each fleet splits by ``fleet_mix`` into capital, troop
and screen ships (``ship_types``; a tag without the capital ship's techs gets screens instead) and is chunked at
``max_fleet_ships``.

FILES
-----
A tag's block goes in the file named after the state-region file of its capital (when owned), else of its most
populous state. Every land state-region file gets an output file, header-only where it holds no tag.

Pure and deterministic: no clock, no randomness, nothing read beyond the paths handed in; ties break by tag, then by
state key or region name.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import building_history as bh
from . import state_history as sh

HEADER = ("# GENERATED by mapgen/generate_military_history.py from mapgen/config/military_history/formations.json,"
          " common/history/{states,pops,countries}, map_data/state_regions, common/strategic_regions and"
          " common/combat_unit_types - never hand-edit; edit the JSON input and regenerate (any change to ownership,"
          " pops or country history requires a re-run).\n")
UNO = sh.UNO_TAG
GROUPS = ("infantry", "cavalry", "artillery")
ROLES = ("capital", "troop", "screen")
WATER_REGIONS = "water_strategic_regions.txt"
_PRESET = re.compile(r"effect_starting_technology_(\w+)_tech")
BARRACK = "building_barrack"
BARRACK_MOD = "state_building_barrack_max_level_add"
_BARRACK_MOD_RE = re.compile(rf"^[^#\n]*\b{BARRACK_MOD}\b", re.M)
# folders that may name the modifier without setting it on a state (its type definition), or that this module reads
_BARRACK_MOD_OK = ("laws", "modifier_type_definitions")
NAME_KEY = re.compile(r"[a-z0-9_]+")
TEMPLATE_ID = re.compile(r"[A-Za-z0-9_]+")
_TEMPLATE_USE = re.compile(r"^[^#\n]*\btemplate\s*=\s*(\w+)", re.M)
_LOC_LINE = re.compile(r'^[ \t]+([A-Za-z0-9_.\-]+):\d*[ \t]*"(.*)"', re.M)
LOC_DIRS = (Path("localization") / "english", Path("localization") / "replace" / "english")


class MilitaryHistoryError(Exception):
    """A hard error: bad config, an unarmable tag, a navy without a port, a recruitment cap breach."""


# ---------------------------------------------------------------------------
# World
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class UnitType:
    id: str
    group: str            # "infantry", "cavalry", ... (combat_unit_group_ stripped)
    techs: tuple[str, ...]
    order: int            # file order across common/combat_unit_types


@dataclass
class World:
    files: dict[str, list[str]]                          # state-region file -> state keys (file order)
    res: dict[str, bh.StateRes]
    states_of: dict[str, list[str]]                      # tag -> owned state keys (sorted), UNO/decentralized excluded
    owned: dict[tuple[str, str], frozenset[str]]         # (state, tag) -> province colours the tag owns
    pops: dict[tuple[str, str], int]
    tags: dict[str, bh.TagState]                         # resolved techs per tag (country history)
    presets: dict[str, str]                              # tag -> faction key of its starting-tech preset
    capitals: dict[str, str]
    region_of: dict[str, str]                            # state -> land strategic region
    regions: dict[str, list[str]]                        # land strategic region -> states
    unit_types: list[UnitType]
    excluded: dict[str, str]                             # tag owning a state -> why it gets no formation
    known_tags: set[str]
    names: dict[str, str] = field(default_factory=dict)  # tag -> display name (country-history file name)
    barracks_cap: dict[str, int] = field(default_factory=dict)   # tag -> barracks max level per state (army law)
    barracks_built: dict[tuple[str, str], int] = field(default_factory=dict)  # (state, tag) -> history barracks levels
    cap_fallback: dict[str, str] = field(default_factory=dict)   # tag -> why it took the smallest law cap
    loc_keys: dict[str, str] = field(default_factory=dict)       # loc key -> English text (localization/, #12143)
    templates: dict[str, str | None] = field(default_factory=dict)   # character template id -> role (#12136)
    history_templates: frozenset = frozenset()                   # templates common/history/characters creates (#12136)

    def room(self, state: str, tag: str) -> int:
        """Barracks levels left for starting battalions in (state, tag)."""
        return max(0, self.barracks_cap.get(tag, 0) - self.barracks_built.get((state, tag), 0))


def load_strategic_regions(d: Path) -> dict[str, list[str]]:
    """``{region: [state, ...]}`` of the land strategic regions (``water_strategic_regions.txt`` skipped)."""
    out: dict[str, list[str]] = {}
    for p in sorted(Path(d).glob("*.txt")):
        if p.name == WATER_REGIONS:
            continue
        for k, _, v in bh.parse(p.read_text(encoding="utf-8-sig")):
            if k and isinstance(v, list):
                if k in out:
                    raise MilitaryHistoryError(f"strategic region {k} is defined twice")
                out[k] = bh._list_field(v, "states")
    return out


def load_unit_types(d: Path) -> list[UnitType]:
    out: list[UnitType] = []
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in bh.parse(p.read_text(encoding="utf-8-sig")):
            if not (k and isinstance(v, list)):
                continue
            g = bh._get(v, "group")
            if not isinstance(g, str):
                raise MilitaryHistoryError(f"combat unit type {k} has no group")
            out.append(UnitType(k, g.removeprefix("combat_unit_group_"), tuple(bh._list_field(v, "unlocking_technologies")),
                                len(out)))
    return out


def load_presets(setup_text: str) -> dict[str, str]:
    """``{tag: faction}``: the ``effect_starting_technology_<faction>_tech = yes`` line of each country block."""
    out: dict[str, str] = {}
    root = [e for k, _, v in bh.parse(setup_text) if k == "COUNTRIES" and isinstance(v, list) for e in v]
    for k, _, v in root:
        if k and k.startswith("c:") and isinstance(v, list):
            for ek, _, ev in v:
                m = _PRESET.fullmatch(ek or "")
                if m and ev == "yes":
                    out[k[2:]] = m.group(1)
                    break
    return out


def load_barracks_law_caps(d: Path) -> dict[str, int]:
    """``{law: barracks max level per state}`` for every law whose ``modifier`` sets ``BARRACK_MOD``."""
    out: dict[str, int] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in bh.parse(p.read_text(encoding="utf-8-sig")):
            mod = bh._get(v, "modifier") if k and isinstance(v, list) else None
            if isinstance(mod, list):
                n = [int(x) for mk, _, x in mod if mk == BARRACK_MOD and isinstance(x, str)]
                if n:
                    out[k] = sum(n)
    return out


def check_barracks_mod_sources(common: Path) -> None:
    """Hard error when a file outside ``_BARRACK_MOD_OK`` sets the barracks cap modifier (an unmodelled source)."""
    for p in sorted(Path(common).rglob("*.txt")):
        rel = p.relative_to(common).parts
        if rel[0] in _BARRACK_MOD_OK:
            continue
        if _BARRACK_MOD_RE.search(p.read_text(encoding="utf-8-sig", errors="replace")):
            raise MilitaryHistoryError(f"common/{'/'.join(rel)} sets {BARRACK_MOD}: a barracks cap source "
                                       f"worldgen/military_history.py does not model (#12114)")


def load_history_barracks(d: Path) -> dict[tuple[str, str], int]:
    """``{(state, tag): levels}`` of ``building_barrack`` in the emitted ``common/history/buildings``."""
    out: dict[tuple[str, str], int] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for state, tag, bl in bh.parse_emitted(p.read_text(encoding="utf-8-sig")):
            for b in bl:
                if str(b["building"]).strip('"') == BARRACK:
                    out[(state, tag)] = out.get((state, tag), 0) + (b["levels"] or 0)
    return out


def load_loc_keys(root: Path) -> dict[str, str]:
    """``{key: text}`` of every ``.yml`` under ``localization/english`` and ``localization/replace/english``."""
    out: dict[str, str] = {}
    for rel in LOC_DIRS:
        for p in sorted((Path(root) / rel).rglob("*.yml")):
            for m in _LOC_LINE.finditer(p.read_text(encoding="utf-8-sig", errors="replace")):
                out.setdefault(m.group(1), m.group(2))
    return out


def load_templates(d: Path) -> dict[str, str | None]:
    """``{template id: role}`` of every top-level template under ``common/character_templates`` (#12136); the role is
    ``role =`` (``admiral``, ``general``, ...) or ``general``/``admiral`` for vanilla's ``is_general``/``is_admiral``,
    else ``None``."""
    out: dict[str, str | None] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for key, _, val in bh.parse(p.read_text(encoding="utf-8-sig")):
            if key and isinstance(val, list):
                role = bh._get(val, "role")
                if role is None:
                    role = "general" if bh._get(val, "is_general") == "yes" else \
                        "admiral" if bh._get(val, "is_admiral") == "yes" else None
                out[key] = None if role is None else str(role)
    return out


def load_history_templates(d: Path) -> frozenset:
    """Every ``template =`` of ``common/history/characters`` (#12136): the characters the start creates by hand."""
    out: set[str] = set()
    for p in sorted(Path(d).glob("*.txt")):
        out |= set(_TEMPLATE_USE.findall(p.read_text(encoding="utf-8-sig")))
    return frozenset(out)


def load_world(root: Path) -> World:
    """The start as the game will load it. Reuses the building-history parsers (state resources and port hubs, pops,
    the tech resolver, country types and capitals); reads no province bitmap."""
    c = root / "common"
    files: dict[str, list[str]] = {}
    res: dict[str, bh.StateRes] = {}
    for p in sorted((root / "map_data" / "state_regions").glob("*.txt")):
        if p.name.startswith("99_"):
            continue
        r = bh.parse_state_resources(p.read_text(encoding="utf-8-sig"))
        files[p.name] = list(r)
        res.update(r)
    ctypes = bh.load_country_types(c / "country_definitions")
    states_of: dict[str, set[str]] = {}
    owned: dict[tuple[str, str], frozenset[str]] = {}
    excluded: dict[str, str] = {}
    for p in sorted((c / "history" / "states").glob("*.txt")):
        for key, creates in sh.parse_history_text(p.read_text(encoding="utf-8-sig")):
            for t, provs in creates:
                if not t:
                    continue
                owned[(key, t)] = owned.get((key, t), frozenset()) | frozenset(provs)
                if t == UNO:
                    excluded[t] = "c:UNO: the unclaimed lands are no polity"
                elif ctypes.get(t) == "decentralized":
                    excluded[t] = "decentralized: no vanilla decentralized tag has a formation"
                else:
                    states_of.setdefault(t, set()).add(key)
    pops: dict[tuple[str, str], int] = {}
    for p in sorted((c / "history" / "pops").glob("*.txt")):
        for k, n in bh.parse_pops(p.read_text(encoding="utf-8-sig")).items():
            pops[k] = pops.get(k, 0) + n
    setup_files = sorted((c / "history" / "countries").glob("*.txt"))
    setup = "\n".join(f.read_text(encoding="utf-8-sig") for f in setup_files)
    tags = bh.resolve_tags(setup, bh.load_effect_defs(c / "scripted_effects"), bh.load_law_groups(c / "laws"), ctypes)
    names = {}
    for f in setup_files:
        tag, sep, name = f.stem.partition(" - ")
        if sep:
            names[tag.upper()] = name
    regions = load_strategic_regions(c / "strategic_regions")
    region_of: dict[str, str] = {}
    for r, ss in sorted(regions.items()):
        for s in ss:
            if s in region_of:
                raise MilitaryHistoryError(f"{s} is in two strategic regions ({region_of[s]}, {r})")
            region_of[s] = r
    check_barracks_mod_sources(c)
    law_caps = load_barracks_law_caps(c / "laws")
    if not law_caps:
        raise MilitaryHistoryError(f"no law in common/laws sets {BARRACK_MOD}: the barracks cap is unknown")
    floor = min(law_caps.values())
    barracks_cap: dict[str, int] = {}
    cap_fallback: dict[str, str] = {}
    for t in states_of:
        ts = tags.get(t)
        mine = [law_caps[l] for l in sorted(ts.laws) if l in law_caps] if ts is not None and ts.resolved else []
        if mine:
            barracks_cap[t] = sum(mine)
        else:
            barracks_cap[t] = floor
            cap_fallback[t] = ("laws unresolved" if ts is None or not ts.resolved else "no law sets the barracks cap") + \
                f": smallest law cap {floor} assumed"
    return World(files, res, {t: sorted(v) for t, v in sorted(states_of.items())}, owned, pops, tags,
                 load_presets(setup), bh.load_capitals(c / "country_definitions"), region_of, regions,
                 load_unit_types(c / "combat_unit_types"), excluded, set(ctypes), names, barracks_cap,
                 load_history_barracks(c / "history" / "buildings"), cap_fallback, load_loc_keys(root),
                 load_templates(c / "character_templates"), load_history_templates(c / "history" / "characters"))


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

@dataclass
class Config:
    target_battalions: int
    target_ships: int
    min_battalions: int
    max_formation: int
    min_region: int
    max_fleet: int
    pops_per_battalion: int
    factions: dict[str, dict]
    tags: dict[str, dict]
    navies: dict[str, dict]
    fleet_mix: dict[str, int]
    ship_types: dict[str, dict]
    names: dict[str, dict] = field(default_factory=dict)   # tag -> {armies, fleets, detachments, commanders, source, why}

    def name_keys(self) -> list[tuple[str, str]]:
        """``[(tag, loc key)]`` of every name the config holds, in row order."""
        out = []
        for t, row in self.names.items():
            out += [(t, k) for ks in row.get("armies", {}).values() for k in ks]
            out += [(t, k) for k in row.get("fleets", [])]
            out += [(t, d["name"]) for d in row.get("detachments", [])]
        for t, row in self.tags.items():
            out += [(t, k) for k in row.get("army_names", {}).values()]
        return out


def _need(d: dict, keys, where: str) -> None:
    for k in keys:
        if k not in d or d[k] in ("", None):
            raise MilitaryHistoryError(f"{where}: missing {k!r}")


def _pos_int(v, where: str, zero: bool = False) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or v < (0 if zero else 1):
        raise MilitaryHistoryError(f"{where}: must be an integer >= {0 if zero else 1}, got {v!r}")
    return v


def _weight(v, where: str) -> Fraction:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        raise MilitaryHistoryError(f"{where}: weight must be a positive number, got {v!r}")
    return Fraction(str(v))


def _check_mix(mix, where: str) -> None:
    if not isinstance(mix, dict) or set(mix) != set(GROUPS):
        raise MilitaryHistoryError(f"{where}: mix must name exactly {', '.join(GROUPS)}")
    for g, n in mix.items():
        _pos_int(n, f"{where}: mix {g}", zero=True)
    if sum(mix.values()) != 100:
        raise MilitaryHistoryError(f"{where}: mix must sum to 100, got {sum(mix.values())}")


def load_config(d: Path) -> Config:
    doc = json.loads((Path(d) / "formations.json").read_text(encoding="utf-8"))
    tot, lim = doc["totals"], doc["limits"]
    _need(tot, ("target_battalions", "target_ships", "source", "why"), "totals")
    _need(lim, ("min_battalions", "max_formation_battalions", "min_region_battalions", "max_fleet_ships",
                "pops_per_battalion", "max_armies", "source", "why"), "limits")
    if lim["max_armies"] != "one_plus_regions":
        raise MilitaryHistoryError(f"limits: max_armies must be \"one_plus_regions\" (the one rule, #14187), "
                                   f"got {lim['max_armies']!r}")
    for n, f in doc["factions"].items():
        _need(f, ("weight", "mix", "source", "why"), f"factions {n}")
        _weight(f["weight"], f"factions {n}")
        _check_mix(f["mix"], f"factions {n}")
    for t, e in doc.get("tags", {}).items():
        _need(e, ("source", "why"), f"tags {t}")
        known = {"faction", "weight", "mix", "none", "army_names", "source", "why"}
        if set(e) - known:
            raise MilitaryHistoryError(f"tags {t}: unknown field(s) {sorted(set(e) - known)}")
        if "faction" in e and e["faction"] not in doc["factions"]:
            raise MilitaryHistoryError(f"tags {t}: unknown faction {e['faction']!r}")
        if "weight" in e:
            _weight(e["weight"], f"tags {t}")
        if "mix" in e:
            _check_mix(e["mix"], f"tags {t}")
        if "army_names" in e:
            an = e["army_names"]
            if not (isinstance(an, dict) and an and all(isinstance(k, str) and k.startswith("STATE_") and isinstance(v, str)
                                                         and NAME_KEY.fullmatch(v) for k, v in an.items())):
                raise MilitaryHistoryError(f"tags {t}: army_names must map STATE_* keys to loc keys ([a-z0-9_]+)")
            if len(set(an.values())) != len(an):
                raise MilitaryHistoryError(f"tags {t}: army_names repeats a name")
        if "none" in e and not (isinstance(e["none"], str) and e["none"]):
            raise MilitaryHistoryError(f"tags {t}: 'none' must be the reason the tag fields no army")
    for t, e in doc["navies"].items():
        _need(e, ("weight", "source", "why"), f"navies {t}")
        _weight(e["weight"], f"navies {t}")
    fm = doc["fleet_mix"]
    _need(fm, ("capital", "troop", "source", "why"), "fleet_mix")
    if _pos_int(fm["capital"], "fleet_mix capital", True) + _pos_int(fm["troop"], "fleet_mix troop", True) > 100:
        raise MilitaryHistoryError("fleet_mix: capital + troop must not exceed 100")
    st = doc["ship_types"]
    for s, e in st.items():
        _need(e, ("role", "source", "why"), f"ship_types {s}")
        if e["role"] not in ROLES or not isinstance(e.get("techs"), list):
            raise MilitaryHistoryError(f"ship_types {s}: role must be one of {ROLES} and techs a list")
    for role in ROLES:
        if sum(1 for e in st.values() if e["role"] == role) != 1:
            raise MilitaryHistoryError(f"ship_types: exactly one type per role needed ({role})")
    if [e for e in st.values() if e["role"] == "screen"][0]["techs"]:
        raise MilitaryHistoryError("ship_types: the screen type must need no technology (it is every fleet's fallback)")
    names = _load_names(doc.get("names", {}))
    return Config(_pos_int(tot["target_battalions"], "target_battalions"), _pos_int(tot["target_ships"], "target_ships", True),
                  _pos_int(lim["min_battalions"], "min_battalions"), _pos_int(lim["max_formation_battalions"], "max_formation_battalions"),
                  _pos_int(lim["min_region_battalions"], "min_region_battalions"), _pos_int(lim["max_fleet_ships"], "max_fleet_ships"),
                  _pos_int(lim["pops_per_battalion"], "pops_per_battalion"), doc["factions"], doc.get("tags", {}),
                  doc["navies"], {"capital": fm["capital"], "troop": fm["troop"]}, st, names)


def _load_names(names) -> dict[str, dict]:
    """The ``names`` block (#12143), validated: every key well-formed and used once, every row cited."""
    if not isinstance(names, dict):
        raise MilitaryHistoryError("names: must be an object keyed by tag")
    seen: set[str] = set()
    seen_templates: set[str] = set()

    def key(k, where: str) -> None:
        if not isinstance(k, str) or not NAME_KEY.fullmatch(k):
            raise MilitaryHistoryError(f"{where}: name key {k!r} must match ^[a-z0-9_]+$")
        if k in seen:
            raise MilitaryHistoryError(f"{where}: name key {k!r} is used twice")
        seen.add(k)

    for t, row in names.items():
        where = f"names {t}"
        if not isinstance(row, dict):
            raise MilitaryHistoryError(f"{where}: must be an object")
        _need(row, ("source", "why"), where)
        extra = set(row) - {"armies", "fleets", "detachments", "commanders", "source", "why"}
        if extra:
            raise MilitaryHistoryError(f"{where}: unknown field(s) {sorted(extra)}")
        armies = row.get("armies", {})
        if not isinstance(armies, dict):
            raise MilitaryHistoryError(f"{where}: armies must map a land region to a list of name keys")
        for r, ks in armies.items():
            if not isinstance(ks, list) or not ks:
                raise MilitaryHistoryError(f"{where}: armies {r} must be a non-empty list of name keys")
            for k in ks:
                key(k, f"{where} armies {r}")
        fleets = row.get("fleets", [])
        if not isinstance(fleets, list):
            raise MilitaryHistoryError(f"{where}: fleets must be a list of name keys")
        for k in fleets:
            key(k, f"{where} fleets")
        dets = row.get("detachments", [])
        if not isinstance(dets, list):
            raise MilitaryHistoryError(f"{where}: detachments must be a list")
        for i, d in enumerate(dets):
            dw = f"{where} detachments[{i}]"
            if not isinstance(d, dict):
                raise MilitaryHistoryError(f"{dw}: must be an object")
            _need(d, ("name", "state", "group", "battalions", "source", "why"), dw)
            extra = set(d) - {"name", "state", "group", "battalions", "source", "why"}
            if extra:
                raise MilitaryHistoryError(f"{dw}: unknown field(s) {sorted(extra)}")
            key(d["name"], dw)
            if d["group"] not in GROUPS:
                raise MilitaryHistoryError(f"{dw}: group {d['group']!r} is not one of {', '.join(GROUPS)}")
            _pos_int(d["battalions"], f"{dw}: battalions")
        cmds = row.get("commanders", {})
        if not isinstance(cmds, dict):
            raise MilitaryHistoryError(f"{where}: commanders must map a formation name key to a list of template ids")
        own = {k for ks in armies.values() for k in ks} | set(fleets) | {d["name"] for d in dets}
        for fk, tids in cmds.items():
            cw = f"{where} commanders {fk}"
            if fk not in own:
                raise MilitaryHistoryError(f"{cw}: not one of this row's own formation names")
            if not isinstance(tids, list) or not tids:
                raise MilitaryHistoryError(f"{cw}: must be a non-empty list of character template ids")
            for tid in tids:
                if not isinstance(tid, str) or not TEMPLATE_ID.fullmatch(tid):
                    raise MilitaryHistoryError(f"{cw}: template id {tid!r} must match ^[A-Za-z0-9_]+$")
                if tid in seen_templates:
                    raise MilitaryHistoryError(f"{cw}: template {tid} is used twice")
                seen_templates.add(tid)
    return names


# ---------------------------------------------------------------------------
# Apportionment
# ---------------------------------------------------------------------------

def apportion(total: int, weights: list[tuple[str, Fraction]], caps: dict[str, int] | None = None) -> dict[str, int]:
    """Largest remainder of ``total`` over ``weights`` (exact fractions; ties by key), with optional per-key caps
    (a capped key is fixed at its cap and the rest re-shared). Raises when the caps cannot hold the total."""
    out = {k: 0 for k, _ in weights}
    free = [(k, w) for k, w in weights]
    left = total
    while left > 0:
        if caps is not None:
            free = [(k, w) for k, w in free if out[k] < caps[k]]
        if not free:
            raise MilitaryHistoryError(f"cannot place {left} more: every slot is at its cap")
        wsum = sum(w for _, w in free)
        if wsum <= 0:
            free = [(k, Fraction(1)) for k, _ in free]
            wsum = Fraction(len(free))
        quota = {k: left * w / wsum for k, w in free}
        add = {k: math.floor(q) for k, q in quota.items()}
        rest = left - sum(add.values())
        for k, _ in sorted(free, key=lambda kw: (-(quota[kw[0]] - add[kw[0]]), kw[0]))[:rest]:
            add[k] += 1
        placed = 0
        for k, _ in free:
            n = add[k] if caps is None else min(add[k], caps[k] - out[k])
            out[k] += n
            placed += n
        left -= placed
        if caps is None:
            break
    return out


def split(total: int, size: int) -> list[int]:
    """``total`` in ``ceil(total / size)`` near-equal parts, larger first."""
    k = max(1, math.ceil(total / size))
    return [total // k + (1 if i < total % k else 0) for i in range(k)]


def spread(counts: list[tuple[str, int]], n: int) -> list[str]:
    """``n`` items labelled by ``counts`` (label, count; sum = n), interleaved evenly in label order."""
    pos = []
    for gi, (lab, c) in enumerate(counts):
        pos += [(Fraction(2 * i + 1, 2 * c), gi, lab) for i in range(c)]
    return [lab for _, _, lab in sorted(pos)][:n]


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------

@dataclass
class Army:
    region: str
    units: list[tuple[str, str, int]]      # (state, unit type id, count) in emit order
    name: str | None = None                # loc key: the ``names`` block (#12143) or the tag's army_names (#12092)
    detachment: bool = False               # a named seat detachment, not a region army
    commanders: list = field(default_factory=list)   # character template ids created into this formation (#12136)

    def home(self) -> str:
        """The state holding most of this army's battalions; a tie goes to the state emitted first."""
        totals: dict[str, int] = {}
        for s, _, k in self.units:
            totals[s] = totals.get(s, 0) + k
        return max(totals, key=lambda s: totals[s])


@dataclass
class Fleet:
    region: str
    ships: list[tuple[str, int]]           # (ship type id, count)
    name: str | None = None                # loc key (#12143)
    commanders: list = field(default_factory=list)   # character template ids created into this formation (#12136)


@dataclass
class TagPlan:
    tag: str
    faction: str
    weight: Fraction
    pop: int
    battalions: int
    by_group: dict[str, int]
    types: dict[str, str]                  # group -> unit type id used
    armies: list[Army]
    fleets: list[Fleet] = field(default_factory=list)
    ships: int = 0
    merged: list[str] = field(default_factory=list)     # regions merged into the main one


@dataclass
class Plan:
    tags: dict[str, TagPlan]
    files: dict[str, list[str]]            # output file -> tags (sorted)
    excluded: dict[str, str]
    warnings: list[str]


def unit_type_for(group: str, world: World, ts: bh.TagState | None) -> str | None:
    """The last ``group`` type in file order whose every unlocking tech the tag has (``None``: none)."""
    have = ts.techs if ts is not None else frozenset()
    best = None
    for u in world.unit_types:
        if u.group == group and all(t in have for t in u.techs):
            best = u.id
    return best


def _faction(tag: str, cfg: Config, world: World) -> str:
    f = cfg.tags.get(tag, {}).get("faction") or world.presets.get(tag)
    if f is None:
        raise MilitaryHistoryError(f"c:{tag}: no starting-technology preset in its country history and no faction in "
                                   f"formations.json tags")
    if f not in cfg.factions:
        raise MilitaryHistoryError(f"c:{tag}: faction {f!r} has no row in formations.json factions")
    return f


def _main_region(tag: str, by_region: dict[str, int], world: World) -> str:
    cap = world.capitals.get(tag)
    if cap in world.states_of[tag] and world.region_of.get(cap) in by_region:
        return world.region_of[cap]
    return sorted(by_region, key=lambda r: (-by_region[r], r))[0]


def state_caps(tag: str, states: list[str], cfg: Config, world: World,
               reserved: dict[str, int] | None = None) -> dict[str, int]:
    """Battalions each (state, tag) can hold: the pops cap and the barracks room, whichever is lower, less what
    ``reserved`` (the tag's named detachments, #12143) already holds there."""
    r = reserved or {}
    return {s: max(0, min(world.pops.get((s, tag), 0) // cfg.pops_per_battalion, world.room(s, tag)) - r.get(s, 0))
            for s in states}


def _homes(tag: str, n: int, states: list[str], cfg: Config, world: World,
           reserved: dict[str, int] | None = None) -> dict[str, int]:
    caps = state_caps(tag, states, cfg, world, reserved)
    if sum(caps.values()) < n:
        raise MilitaryHistoryError(f"c:{tag}: {n} battalions exceed its recruitment cap of {sum(caps.values())} "
                                   f"(1 per {cfg.pops_per_battalion:,} pops and at most its barracks room, army-law "
                                   f"cap {world.barracks_cap.get(tag, 0)} less history barracks, in {', '.join(states)})")
    w = [(s, Fraction(world.pops.get((s, tag), 0))) for s in states]
    return apportion(n, w, caps)


def army_cap(tag: str, world: World) -> int:
    """The most army formations a tag may start with (#14187): 1 plus the land strategic regions it holds states in."""
    return 1 + len({world.region_of[s] for s in world.states_of.get(tag, []) if s in world.region_of})


def _fold_detachments(tag: str, armies: list[Army], dets: list[Army], cap: int, cfg: Config,
                      warnings: list[str]) -> list[Army]:
    """Keep the tag at ``cap`` armies (#14187, Chris: "Count them, fold the excess"). Region armies alone over the cap
    stop the run. Otherwise detachments past the cap, the last in config order first, join the first army of their
    seat's region with room below ``max_formation_battalions``: the battalion keeps its state and unit type, so the
    total, the barracks room and the HQ-region rule hold. A detachment with no such army stays; if the tag is still
    over the cap, the run stops. ``armies`` (the region armies) is changed in place; the detachments kept are returned."""
    if len(armies) > cap:
        raise MilitaryHistoryError(f"c:{tag}: its region armies alone are {len(armies)}, over its cap of {cap} (1 + the "
                                   f"strategic regions it holds states in, #14187): Chris rules, never a silent merge")
    kept = list(dets)
    for d in reversed(dets):
        if len(armies) + len(kept) <= cap:
            break
        (s, t, k), = d.units
        host = next((a for a in armies if a.region == d.region
                     and sum(n for _, _, n in a.units) + k <= cfg.max_formation), None)
        if host is None:
            continue
        i = next((j for j, u in enumerate(host.units) if u[:2] == (s, t)), None)
        if i is None:
            host.units.append((s, t, k))
        else:
            host.units[i] = (s, t, host.units[i][2] + k)
        kept.remove(d)
        warnings.append(f"names {tag}: detachment {d.name} folded into {host.name or 'the ' + d.region + ' army'} "
                        f"(over the cap of {cap} armies, #14187)")
    if len(armies) + len(kept) > cap:
        raise MilitaryHistoryError(f"c:{tag}: {len(armies) + len(kept)} armies, over its cap of {cap} (#14187), and no "
                                   f"army of a detachment's seat region has room to take it: reorder or move its "
                                   f"detachments in formations.json names")
    return kept


def _plan_army(tag: str, n: int, mix: dict[str, int], cfg: Config, world: World,
               warnings: list[str] | None = None) -> TagPlan:
    states = world.states_of[tag]
    for s in states:
        if s not in world.region_of:
            raise MilitaryHistoryError(f"c:{tag}: {s} is in no land strategic region")
    warnings = warnings if warnings is not None else []
    row = cfg.names.get(tag)
    ts = world.tags.get(tag)
    types = {g: unit_type_for(g, world, ts) for g in GROUPS}
    if types["infantry"] is None:
        raise MilitaryHistoryError(f"c:{tag}: no infantry type it can field (a tech-free infantry type is required)")
    # named detachments (#12143): reserved from their seats' caps before the rest is placed
    reserved: dict[str, int] = {}
    det_armies: list[Army] = []
    det_groups = {g: 0 for g in GROUPS}
    for d in (row or {}).get("detachments", []):
        s, g, k = d["state"], d["group"], d["battalions"]
        if s not in states:
            raise MilitaryHistoryError(f"c:{tag}: detachment {d['name']} sits at {s}, which is not a state it owns")
        if types[g] is None:
            raise MilitaryHistoryError(f"c:{tag}: detachment {d['name']}: no {g} unit type it has the techs for")
        reserved[s] = reserved.get(s, 0) + k
        det_armies.append(Army(world.region_of[s], [(s, types[g], k)], d["name"], True))
        det_groups[g] += k
    seat_room = state_caps(tag, sorted(reserved), cfg, world)
    for s, k in sorted(reserved.items()):
        if k > seat_room[s]:
            raise MilitaryHistoryError(
                f"c:{tag}: its detachments at {s} need {k} battalions but its room there is {seat_room[s]} (1 per "
                f"{cfg.pops_per_battalion:,} pops and the barracks room, #12114): move the seat, never loosen the check")
    if reserved and sum(reserved.values()) >= n:
        raise MilitaryHistoryError(f"c:{tag}: its detachments take {sum(reserved.values())} of its {n} battalions, "
                                   f"leaving none for its state army")
    n_rest = n - sum(reserved.values())
    homes = _homes(tag, n_rest, states, cfg, world, reserved)
    by_region: dict[str, int] = {}
    for s, k in homes.items():
        if k:
            by_region[world.region_of[s]] = by_region.get(world.region_of[s], 0) + k
    main = _main_region(tag, by_region, world)
    main_states = [s for s in states if world.region_of[s] == main]
    main_room = sum(state_caps(tag, main_states, cfg, world, reserved).values()) - by_region.get(main, 0)
    small = []
    for r in sorted((r for r, k in by_region.items() if r != main and k < cfg.min_region), key=lambda r: (by_region[r], r)):
        if by_region[r] <= main_room:      # fold only what the main region's barracks can hold (#12114)
            small.append(r)
            main_room -= by_region[r]
    small.sort()
    if small:
        moved = sum(by_region[r] for r in small)
        keep = {s: k for s, k in homes.items() if world.region_of[s] not in small and world.region_of[s] != main}
        homes = {**keep, **_homes(tag, by_region.get(main, 0) + moved, main_states, cfg, world, reserved)}
        by_region = {r: k for r, k in by_region.items() if r not in small}
        by_region[main] = sum(k for s, k in homes.items() if world.region_of[s] == main)
    armies: list[Army] = []
    by_group = {g: 0 for g in GROUPS}
    region_names = (row or {}).get("armies", {})
    for region in [main] + sorted(r for r in by_region if r != main):
        slots = sorted(((s, k) for s, k in homes.items() if k and world.region_of[s] == region),
                       key=lambda sk: (-world.pops.get((sk[0], tag), 0), sk[0]))
        flat = [s for s, k in slots for _ in range(k)]
        i = 0
        keys = region_names.get(region, [])
        chunks = split(len(flat), cfg.max_formation)
        if row is not None and len(keys) > len(chunks):
            warnings.append(f"names {tag}: {region} has {len(chunks)} army formation(s) for {len(keys)} names; "
                            f"unused: {', '.join(keys[len(chunks):])}")
        for ci, size in enumerate(chunks):
            name = keys[ci] if ci < len(keys) else None
            part = flat[i:i + size]
            i += size
            g = apportion(size, [(gr, Fraction(mix[gr])) for gr in GROUPS])
            for gr in GROUPS[1:]:
                if types[gr] is None:
                    g["infantry"] += g[gr]
                    g[gr] = 0
            labels = spread([(types[gr], g[gr]) for gr in GROUPS if g[gr]], size)
            cells: dict[tuple[str, str], int] = {}
            for s, t in zip(part, labels):
                cells[(s, t)] = cells.get((s, t), 0) + 1
            order = {t: n_ for n_, t in enumerate(types[gr] for gr in GROUPS if types[gr])}
            seen_states = list(dict.fromkeys(part))
            units = sorted(((s, t, k) for (s, t), k in cells.items()),
                           key=lambda x: (seen_states.index(x[0]), order[x[1]]))
            armies.append(Army(region, units, name))
            for gr in GROUPS:
                by_group[gr] += g[gr]
    for region in sorted(set(region_names) - set(by_region)):
        warnings.append(f"names {tag}: {region} has names but no army of the tag "
                        f"(unused: {', '.join(region_names[region])})")
    armies += _fold_detachments(tag, armies, det_armies, army_cap(tag, world), cfg, warnings)
    for gr in GROUPS:
        by_group[gr] += det_groups[gr]
    used = {gr: types[gr] for gr in GROUPS if by_group[gr]}
    return TagPlan(tag, "", Fraction(0), sum(world.pops.get((s, tag), 0) for s in states), n, by_group, used,
                   armies, merged=small)


def port_states(tag: str, world: World) -> list[str]:
    """States where the tag owns the port hub province."""
    return [s for s in world.states_of.get(tag, []) if world.res[s].port and world.res[s].port_prov
            and world.res[s].port_prov in world.owned.get((s, tag), frozenset())]


def _fleet_region(tag: str, world: World) -> str:
    ports = port_states(tag, world)
    if not ports:
        raise MilitaryHistoryError(f"c:{tag} is listed in navies but owns no port hub province")
    count: dict[str, int] = {}
    for s in ports:
        count[world.region_of[s]] = count.get(world.region_of[s], 0) + 1
    cap = world.region_of.get(world.capitals.get(tag, ""))
    return sorted(count, key=lambda r: (-count[r], r != cap, r))[0]


def _plan_fleets(tag: str, n: int, cfg: Config, world: World, warnings: list[str] | None = None) -> list[Fleet]:
    warnings = warnings if warnings is not None else []
    row = cfg.names.get(tag)
    keys = (row or {}).get("fleets", [])
    region = _fleet_region(tag, world)
    ts = world.tags.get(tag)
    have = ts.techs if ts is not None else frozenset()
    by_role = {e["role"]: s for s, e in cfg.ship_types.items()}
    capital_ok = all(t in have for t in cfg.ship_types[by_role["capital"]]["techs"])
    troop_ok = all(t in have for t in cfg.ship_types[by_role["troop"]]["techs"])
    out = []
    chunks = split(n, cfg.max_fleet)
    if len(keys) > len(chunks):
        warnings.append(f"names {tag}: {len(chunks)} fleet(s) for {len(keys)} fleet names; unused: "
                        f"{', '.join(keys[len(chunks):])}")
    for fi, size in enumerate(chunks):
        name = keys[fi] if fi < len(keys) else None
        if row is not None and name is None:
            warnings.append(f"names {tag}: fleet {fi + 1} of {len(chunks)} has no name")
        mix = apportion(size, [("capital", Fraction(cfg.fleet_mix["capital"])), ("troop", Fraction(cfg.fleet_mix["troop"])),
                               ("screen", Fraction(100 - cfg.fleet_mix["capital"] - cfg.fleet_mix["troop"]))])
        if not capital_ok:
            mix["screen"] += mix.pop("capital")
        if not troop_ok:
            mix["screen"] += mix.pop("troop")
        out.append(Fleet(region, [(by_role[r], mix[r]) for r in ROLES if mix.get(r)], name))
    return out


def _attach_commanders(tag: str, tp: TagPlan, cmds: dict[str, list[str]], world: World) -> None:
    """Hand each ``commanders`` template to the formation of that name (#12136), refusing what the engine would
    not take as one: an unplanned formation, an unknown or doubly created template, the wrong role."""
    forms = {f.name: f for f in [*tp.armies, *tp.fleets] if f.name}
    for fk, tids in cmds.items():
        f = forms.get(fk)
        if f is None:
            raise MilitaryHistoryError(f"c:{tag}: commanders name {fk}, but the plan does not emit a formation of that "
                                       f"name (a key beyond its region's formations, or a region with no army)")
        need = "admiral" if isinstance(f, Fleet) else "general"
        for tid in tids:
            if tid not in world.templates:
                raise MilitaryHistoryError(f"c:{tag}: commander template {tid} (for {fk}) is not in common/character_templates")
            if tid in world.history_templates:
                raise MilitaryHistoryError(f"c:{tag}: commander template {tid} is also created in common/history/characters "
                                           f"(he would exist twice): create him in one place")
            if world.templates[tid] != need:
                raise MilitaryHistoryError(f"c:{tag}: {tid} would command {fk}, {'a fleet' if need == 'admiral' else 'an army'}, "
                                           f"so its role must be {need!r}, not {world.templates[tid]!r}")
        f.commanders = list(tids)


def _name_armies(tp: TagPlan, names: dict[str, str]) -> None:
    """Name each army whose home state (``Army.home``) is a key of the tag's ``army_names`` (#12092). A key that is
    no army's home, or the home of more than one, is a hard error: the layout moved under the names, and the names must
    be re-keyed by hand. Detachments (#12143) are not region armies and are never homes; a key on an army the ``names``
    block already named is a hard error too (one army, two names)."""
    homes: dict[str, list[Army]] = {}
    for a in tp.armies:
        if not a.detachment:
            homes.setdefault(a.home(), []).append(a)
    stale = sorted(s for s in names if s not in homes)
    if stale:
        raise MilitaryHistoryError(f"c:{tp.tag}: army_names {stale} name no army's home state; its armies' home states "
                                   f"are now {sorted(homes)} -- re-key formations.json")
    shared = sorted(s for s in names if len(homes[s]) > 1)
    if shared:
        raise MilitaryHistoryError(f"c:{tp.tag}: army_names {shared} each name the home state of more than one army; "
                                   f"a key names one army -- re-key formations.json")
    twice = sorted(f"{s} ({homes[s][0].name})" for s in names if homes[s][0].name)
    if twice:
        raise MilitaryHistoryError(f"c:{tp.tag}: army_names {twice} name an army the names block already names; "
                                   f"one army takes one name -- drop one of the two")
    for s, key in names.items():
        homes[s][0].name = key


def _warn_unnamed_armies(tp: TagPlan, warnings: list[str]) -> None:
    """A tag with a ``names`` row warns for each region army still unnamed after both naming passes (#12143)."""
    by_region: dict[str, list[Army]] = {}
    for a in tp.armies:
        if not a.detachment:
            by_region.setdefault(a.region, []).append(a)
    for region, armies in by_region.items():
        for ci, a in enumerate(armies):
            if a.name is None:
                warnings.append(f"names {tp.tag}: army {ci + 1} of {len(armies)} in {region} has no name")


def plan(cfg: Config, world: World) -> Plan:
    warnings: list[str] = []
    excluded = dict(world.excluded)
    armed: list[str] = []
    for t in world.states_of:
        why = cfg.tags.get(t, {}).get("none")
        if why:
            excluded[t] = f"config: {why}"
        else:
            armed.append(t)
    for t in sorted(cfg.tags):
        if t not in world.known_tags:
            warnings.append(f"formations.json tags: {t} is not a defined country")
        elif t not in world.states_of:
            warnings.append(f"formations.json tags: {t} owns no state at start (row unused)")
    missing = [f"{k} (names {t})" for t, k in cfg.name_keys() if k not in world.loc_keys]
    if missing:
        raise MilitaryHistoryError(f"formations.json names: no localization entry for {', '.join(missing)} "
                                   f"(localization/english or localization/replace/english)")
    for t in sorted(cfg.names):
        if t not in world.known_tags:
            warnings.append(f"formations.json names: {t} is not a defined country (row unused)")
        elif t not in armed:
            warnings.append(f"formations.json names: {t} fields nothing at start "
                            f"({excluded.get(t, 'owns no state')}); row unused")
    if not armed:
        raise MilitaryHistoryError("no tag to arm")
    if cfg.min_battalions * len(armed) > cfg.target_battalions:
        raise MilitaryHistoryError(f"{len(armed)} tags x min_battalions {cfg.min_battalions} exceed target_battalions")
    info: dict[str, tuple[str, Fraction, dict[str, int], int]] = {}
    for t in armed:
        f = _faction(t, cfg, world)
        row = cfg.tags.get(t, {})
        w = _weight(row.get("weight", cfg.factions[f]["weight"]), f"c:{t}")
        mix = row.get("mix", cfg.factions[f]["mix"])
        pop = sum(world.pops.get((s, t), 0) for s in world.states_of[t])
        if pop <= 0:
            raise MilitaryHistoryError(f"c:{t}: owns states but has no pops in common/history/pops")
        info[t] = (f, w, mix, pop)
    capacity = {t: sum(state_caps(t, world.states_of[t], cfg, world).values()) for t in armed}
    for t in sorted(armed):
        if capacity[t] < cfg.min_battalions:
            raise MilitaryHistoryError(f"c:{t}: min_battalions {cfg.min_battalions} exceed its recruitment cap of "
                                       f"{capacity[t]} (pops and barracks room, #12114)")
        if t in world.cap_fallback:
            warnings.append(f"c:{t}: barracks cap {world.cap_fallback[t]}")
    if sum(capacity.values()) < cfg.target_battalions:
        raise MilitaryHistoryError(f"world recruitment capacity {sum(capacity.values()):,} is below target_battalions "
                                   f"{cfg.target_battalions:,} (barracks caps of the army laws, #12114): Chris rules on "
                                   f"the total or the laws")
    rest = cfg.target_battalions - cfg.min_battalions * len(armed)
    share = apportion(rest, [(t, info[t][1] * info[t][3]) for t in sorted(armed)],
                      {t: capacity[t] - cfg.min_battalions for t in armed})
    tags: dict[str, TagPlan] = {}
    for t in sorted(armed):
        f, w, mix, _ = info[t]
        tp = _plan_army(t, cfg.min_battalions + share[t], mix, cfg, world, warnings)
        tp.faction, tp.weight = f, w
        _name_armies(tp, cfg.tags.get(t, {}).get("army_names", {}))
        if t in cfg.names:
            _warn_unnamed_armies(tp, warnings)
        tags[t] = tp
    navy = []
    for t in sorted(cfg.navies):
        if t not in world.known_tags:
            warnings.append(f"formations.json navies: {t} is not a defined country (row unused)")
        elif t not in tags:
            warnings.append(f"formations.json navies: {t} fields no army at start ({excluded.get(t, 'owns no state')}); row unused")
        else:
            navy.append(t)
    if navy:
        ships = apportion(cfg.target_ships, [(t, _weight(cfg.navies[t]["weight"], f"navies {t}")) for t in navy])
        for t in navy:
            if ships[t] == 0:
                warnings.append(f"c:{t}: its navy weight rounds to 0 ships")
                continue
            tags[t].fleets = _plan_fleets(t, ships[t], cfg, world, warnings)
            tags[t].ships = ships[t]
    for t in sorted(cfg.names):
        if t in tags and cfg.names[t].get("fleets") and not tags[t].fleets:
            warnings.append(f"names {t}: fleet names but no fleet (unused: {', '.join(cfg.names[t]['fleets'])})")
    for t in sorted(cfg.names):
        if t in tags and cfg.names[t].get("commanders"):
            _attach_commanders(t, tags[t], cfg.names[t]["commanders"], world)
    files: dict[str, list[str]] = {f: [] for f in world.files}
    file_of = {s: f for f, ss in world.files.items() for s in ss}
    for t in sorted(tags):
        cap = world.capitals.get(t)
        home = cap if cap in world.states_of[t] else sorted(world.states_of[t], key=lambda s: (-world.pops.get((s, t), 0), s))[0]
        files[file_of[home]].append(t)
    return Plan(tags, files, excluded, warnings)


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def commander_scope(template: str) -> str:
    """The saved scope of a commander created for a formation (#12136)."""
    return f"wh_commander_{template.lower()}"


def _commander_lines(f) -> list[str]:
    """``create_character`` and ``transfer_to_formation`` for each commander of a formation (vanilla
    ``00_military_formations_europe.txt``: the character is created after the formation block, then moved into it)."""
    L: list[str] = []
    for tid in f.commanders:
        sc = commander_scope(tid)
        L += ["\t\tcreate_character = {", f"\t\t\ttemplate = {tid}", f"\t\t\tsave_scope_as = {sc}", "\t\t}",
              f"\t\tscope:{sc} = {{", f"\t\t\ttransfer_to_formation = scope:{f.name}", "\t\t}"]
    return L


def render_tag(tp: TagPlan) -> list[str]:
    L = [f"\tc:{tp.tag} ?= {{"]
    for a in tp.armies:
        L += ["\t\tcreate_military_formation = {", "\t\t\ttype = army", f"\t\t\thq_region = sr:{a.region}"]
        if a.name:
            L.append(f"\t\t\tname = {a.name}")
        if a.commanders:
            L.append(f"\t\t\tsave_scope_as = {a.name}")
        for s, u, k in a.units:
            L += ["\t\t\tcombat_unit = {", f"\t\t\t\ttype = unit_type:{u}", f"\t\t\t\tstate_region = s:{s}",
                  f"\t\t\t\tcount = {k}", "\t\t\t}"]
        L.append("\t\t}")
        L += _commander_lines(a)
    for fl in tp.fleets:
        L += ["\t\tcreate_military_formation = {", "\t\t\ttype = fleet", f"\t\t\thq_region = sr:{fl.region}"]
        if fl.name:
            L.append(f"\t\t\tname = {fl.name}")
        if fl.commanders:
            L.append(f"\t\t\tsave_scope_as = {fl.name}")
        for s, k in fl.ships:
            L += ["\t\t\tship = {", f"\t\t\t\ttype = ship_type:{s}", f"\t\t\t\tcount = {k}", "\t\t\t}"]
        L.append("\t\t}")
        L += _commander_lines(fl)
    L.append("\t}")
    return L


def render_all(p: Plan) -> dict[str, str]:
    out = {}
    for f, tags in p.files.items():
        if not tags:
            out[f] = HEADER
            continue
        L = [HEADER.rstrip("\n"), "MILITARY_FORMATIONS = {"]
        for t in tags:
            L += render_tag(p.tags[t])
        L.append("}")
        out[f] = "\n".join(L) + "\n"
    return out


# ---------------------------------------------------------------------------
# Checks on the emitted text (parsed back, independent of the plan objects)
# ---------------------------------------------------------------------------

def parse_emitted(text: str) -> list[tuple[str, str, str, list[tuple[str, str, int, str]], str | None, str | None]]:
    """``[(tag, type, hq_region, [(kind, id, count, state)], name, scope)]`` where kind is ``unit`` or ``ship``, name the
    formation's ``name`` loc key (``None`` when unnamed) and scope its ``save_scope_as`` (``None`` when absent). A
    commander's ``create_character`` and ``scope:`` blocks are skipped here and read by ``parse_commanders``."""
    out = []
    root = next((v for k, _, v in bh.parse(text) if k == "MILITARY_FORMATIONS" and isinstance(v, list)), None)
    if root is None:
        return out
    for tk, _, tv in root:
        if not (tk and tk.startswith("c:") and isinstance(tv, list)):
            raise MilitaryHistoryError(f"unexpected entry {tk!r} in MILITARY_FORMATIONS")
        for fk, _, fv in tv:
            if fk == "create_character" or (fk and fk.startswith("scope:")):
                continue
            if fk != "create_military_formation" or not isinstance(fv, list):
                raise MilitaryHistoryError(f"c:{tk[2:]}: unexpected entry {fk!r}")
            items = []
            for ik, _, iv in fv:
                if ik == "combat_unit" and isinstance(iv, list):
                    items.append(("unit", str(bh._get(iv, "type")), int(bh._get(iv, "count") or 1), str(bh._get(iv, "state_region"))))
                elif ik == "ship" and isinstance(iv, list):
                    items.append(("ship", str(bh._get(iv, "type")), int(bh._get(iv, "count") or 1), ""))
            nm, sc = bh._get(fv, "name"), bh._get(fv, "save_scope_as")
            out.append((tk[2:], str(bh._get(fv, "type")), str(bh._get(fv, "hq_region")), items,
                        None if nm is None else str(nm), None if sc is None else str(sc)))
    return out


def parse_commanders(text: str) -> list[tuple[str, list[tuple[str, str]], list[tuple[str, str]]]]:
    """``[(tag, [(template, save_scope_as)], [(character scope, transfer_to_formation target)])]`` per tag block that
    creates a character (#12136)."""
    out = []
    root = next((v for k, _, v in bh.parse(text) if k == "MILITARY_FORMATIONS" and isinstance(v, list)), None)
    for tk, _, tv in root or []:
        made, moved = [], []
        for fk, _, fv in tv:
            if fk == "create_character" and isinstance(fv, list):
                made.append((str(bh._get(fv, "template")), str(bh._get(fv, "save_scope_as"))))
            elif fk and fk.startswith("scope:") and isinstance(fv, list):
                moved.append((fk[len("scope:"):], str(bh._get(fv, "transfer_to_formation"))))
        if made or moved:
            out.append((tk[2:], made, moved))
    return out


def check_texts(texts: dict[str, str], cfg: Config, world: World) -> list[str]:
    """Every rule the engine or the plan promises, re-read from the emitted text."""
    errs: list[str] = []
    for name, text in texts.items():
        if text.count("{") != text.count("}"):
            errs.append(f"{name}: braces do not balance")
    units = {u.id: u for u in world.unit_types}
    seen_tags: list[str] = []
    bat = ships = 0
    armies: dict[str, int] = {}
    per_state: dict[tuple[str, str], int] = {}
    used_names: set[str] = set()
    form_scopes: dict[str, tuple[str, str, str]] = {}          # saved formation scope -> (tag, name key, kind)
    for name, text in sorted(texts.items()):
        try:
            forms = parse_emitted(text)
        except MilitaryHistoryError as exc:
            errs.append(f"{name}: {exc}")
            continue
        for tag in dict.fromkeys(f[0] for f in forms):
            seen_tags.append(tag)
        for tag, kind, hq, items, fname, fscope in forms:
            where = f"{name}: c:{tag}"
            if fscope is not None:
                if fscope != fname:
                    errs.append(f"{where}: save_scope_as {fscope} must be the formation's own name key ({fname})")
                elif fscope in form_scopes:
                    errs.append(f"{where}: formation scope {fscope} is saved twice")
                form_scopes[fscope] = (tag, str(fname), kind)
            if fname is not None:
                if fname not in world.loc_keys:
                    errs.append(f"{where}: formation name {fname} has no localization entry")
                if fname in used_names:
                    errs.append(f"{where}: formation name {fname} is used twice")
                used_names.add(fname)
            have = world.tags[tag].techs if tag in world.tags else frozenset()
            if tag in world.excluded or tag not in world.states_of:
                errs.append(f"{where}: has a formation but owns no state or is excluded ({world.excluded.get(tag, 'landless')})")
                continue
            if not hq.startswith("sr:") or hq[3:] not in world.regions:
                errs.append(f"{where}: hq_region {hq} is not a land strategic region")
                continue
            region = hq[3:]
            owned_here = [s for s in world.states_of[tag] if world.region_of.get(s) == region]
            if not owned_here:
                errs.append(f"{where}: hq_region {hq} holds no state it owns")
            if kind == "army":
                armies[tag] = armies.get(tag, 0) + 1
                n = 0
                for k, tid, cnt, st in items:
                    if k != "unit" or not tid.startswith("unit_type:") or tid[10:] not in units:
                        errs.append(f"{where}: unknown combat unit type {tid}")
                        continue
                    miss = [t for t in units[tid[10:]].techs if t not in have]
                    if miss:
                        errs.append(f"{where}: {tid} needs tech {miss[0]}")
                    s = st[2:] if st.startswith("s:") else st
                    if s not in world.states_of[tag]:
                        errs.append(f"{where}: {st} is not a state it owns")
                    elif world.region_of.get(s) != region:
                        errs.append(f"{where}: {st} is outside its formation's hq_region {hq}")
                    per_state[(s, tag)] = per_state.get((s, tag), 0) + cnt
                    n += cnt
                if not n:
                    errs.append(f"{where}: an army with no battalions")
                if n > cfg.max_formation:
                    errs.append(f"{where}: an army of {n} battalions exceeds max_formation_battalions {cfg.max_formation}")
                bat += n
            elif kind == "fleet":
                if not any(s in port_states(tag, world) for s in owned_here):
                    errs.append(f"{where}: fleet hq_region {hq} holds no port it owns")
                n = 0
                for k, tid, cnt, _ in items:
                    sid = tid[len("ship_type:"):] if tid.startswith("ship_type:") else None
                    if k != "ship" or sid not in cfg.ship_types:
                        errs.append(f"{where}: unknown ship type {tid}")
                        continue
                    miss = [t for t in cfg.ship_types[sid]["techs"] if t not in have]
                    if miss:
                        errs.append(f"{where}: {tid} needs tech {miss[0]}")
                    n += cnt
                if n > cfg.max_fleet:
                    errs.append(f"{where}: a fleet of {n} ships exceeds max_fleet_ships {cfg.max_fleet}")
                ships += n
            else:
                errs.append(f"{where}: formation type {kind!r}")
    for (s, tag), n in sorted(per_state.items()):
        if n > world.room(s, tag):
            errs.append(f"{s}/c:{tag}: {n} battalions exceed its barracks room {world.room(s, tag)} (army-law cap "
                        f"{world.barracks_cap.get(tag, 0)} less {world.barracks_built.get((s, tag), 0)} history barracks "
                        f"levels; the engine cuts the excess at load, building_manager.cpp:1579, #12114)")
    for (s, tag), lv in sorted(world.barracks_built.items()):
        if lv > 0 and tag in armies:
            errs.append(f"{s}/c:{tag}: {lv} history barracks levels for an armed tag: the engine mans each with a "
                        f"battalion in an engine-made army outside the formations (#14322); building history emits none")
    for tag, n in sorted(armies.items()):
        if n > army_cap(tag, world):
            errs.append(f"c:{tag}: {n} armies exceed its cap of {army_cap(tag, world)} (1 + the strategic regions it "
                        f"holds states in, #14187)")
    errs += _check_commanders(texts, cfg, world, form_scopes, set(seen_tags))
    dup = sorted({t for t in seen_tags if seen_tags.count(t) > 1})
    if dup:
        errs.append(f"tags with blocks in more than one place: {', '.join(dup)}")
    if bat != cfg.target_battalions:
        errs.append(f"emitted {bat} battalions, target_battalions is {cfg.target_battalions}")
    if ships != cfg.target_ships and any(t in world.states_of for t in cfg.navies):
        errs.append(f"emitted {ships} ships, target_ships is {cfg.target_ships}")
    return errs


def _check_commanders(texts: dict[str, str], cfg: Config, world: World,
                      form_scopes: dict[str, tuple[str, str, str]], tags: set[str]) -> list[str]:
    """The emitted commanders are exactly the config's (#12136): each character is created from a known template that
    ``common/history/characters`` does not also create, under its own scope, with the role its formation needs, and
    moved into the formation that saved the scope it names."""
    errs: list[str] = []
    got: set[tuple[str, str, str]] = set()
    char_scopes: set[str] = set()
    for name, text in sorted(texts.items()):
        try:
            blocks = parse_commanders(text)
        except MilitaryHistoryError as exc:
            errs.append(f"{name}: {exc}")
            continue
        for tag, made, moved in blocks:
            where = f"{name}: c:{tag}"
            scopes = {}
            for tid, sc in made:
                if sc != commander_scope(tid):
                    errs.append(f"{where}: character scope {sc} must be {commander_scope(tid)}")
                if sc in char_scopes:
                    errs.append(f"{where}: character scope {sc} is saved twice")
                char_scopes.add(sc)
                scopes[sc] = tid
                if tid not in world.templates:
                    errs.append(f"{where}: commander template {tid} is not in common/character_templates")
                if tid in world.history_templates:
                    errs.append(f"{where}: commander template {tid} is also created in common/history/characters")
            for sc, target in moved:
                tid = scopes.get(sc)
                if tid is None:
                    errs.append(f"{where}: scope:{sc} transfers a character this block does not create")
                    continue
                ft = form_scopes.get(target[len("scope:"):]) if target.startswith("scope:") else None
                if ft is None or ft[0] != tag:
                    errs.append(f"{where}: {tid} is moved into {target}, which is no formation of c:{tag} that saved that scope")
                    continue
                need = "admiral" if ft[2] == "fleet" else "general"
                if world.templates.get(tid) != need:
                    errs.append(f"{where}: {tid} commands {ft[1]}, a {ft[2]}, so its role must be {need!r}")
                got.add((tag, ft[1], tid))
            for sc in scopes:
                if sc not in {m[0] for m in moved}:
                    errs.append(f"{where}: character scope {sc} is created but never moved into a formation")
    want = {(t, fk, tid) for t, row in cfg.names.items() if t in tags
            for fk, tids in row.get("commanders", {}).items() for tid in tids}
    for t, fk, tid in sorted(want - got):
        errs.append(f"c:{t}: commander {tid} of {fk} is in the config but not emitted")
    for t, fk, tid in sorted(got - want):
        errs.append(f"c:{t}: commander {tid} of {fk} is emitted but not in the config")
    for sc, (tag, fk, _) in sorted(form_scopes.items()):
        if not any(g[0] == tag and g[1] == fk for g in got):
            errs.append(f"c:{tag}: formation {fk} saves a scope but no commander is moved into it")
    return errs


def invariants(p: Plan, cfg: Config, world: World) -> list[str]:
    errs: list[str] = []
    for t in world.states_of:
        if t not in p.excluded and not (t in p.tags and p.tags[t].armies):
            errs.append(f"c:{t}: owns a state but has no army formation")
    for t, tp in p.tags.items():
        if sum(k for a in tp.armies for _, _, k in a.units) != tp.battalions:
            errs.append(f"c:{t}: units do not add up to its {tp.battalions} battalions")
        if len(tp.armies) > army_cap(t, world):
            errs.append(f"c:{t}: {len(tp.armies)} armies exceed its cap of {army_cap(t, world)} (#14187)")
    if sum(tp.battalions for tp in p.tags.values()) != cfg.target_battalions:
        errs.append("battalions do not add up to target_battalions")
    return errs


# ---------------------------------------------------------------------------
# Review sheet
# ---------------------------------------------------------------------------

def _short(uid: str) -> str:
    return uid.removeprefix("combat_unit_type_").removeprefix("ship_type_")


def _named(tp: TagPlan) -> str:
    forms = [*tp.armies, *tp.fleets]
    k = sum(1 for f in forms if f.name)
    return f"{k} of {len(forms)}" if k else "-"


def markdown_report(cfg: Config, world: World, p: Plan) -> str:
    tps = sorted(p.tags.values(), key=lambda tp: (-tp.battalions, tp.tag))
    nb = sum(tp.battalions for tp in tps)
    na = sum(len(tp.armies) for tp in tps)
    ns = sum(tp.ships for tp in tps)
    nf = sum(len(tp.fleets) for tp in tps)
    L = ["# Starting armies and fleets (#12074)\n",
         f"Generated by `mapgen/generate_military_history.py --report-md` from `mapgen/config/military_history/formations.json`.\n",
         f"**Totals:** {nb:,} battalions in {na} armies for {len(tps)} tags (target {cfg.target_battalions:,}); "
         f"{ns} ships in {nf} fleets for {sum(1 for tp in tps if tp.ships)} tags (target {cfg.target_ships}). "
         f"{len(p.excluded)} tags that own land field nothing.\n",
         "## Per tag (the lore-review sheet)\n",
         "Battalions = `target_battalions` shared by population x weight (at least "
         f"{cfg.min_battalions} each), within the tag's capacity (*Capacity*: per state the lower of the pops cap and the "
         "barracks room, its army law's *Cap/state* less the history barracks; overflow goes to tags with room). "
         "*Mix* is infantry/cavalry/artillery as emitted (a group with no type the tag has "
         "the tech for goes to infantry). *Merged*: regions below the minimum, folded into the main region. *Named*: "
         "formations with a `name` of all the tag's formations (#12143; detail under Named formations).\n",
         "| Tag | Name | Faction | Pops | Weight | Battalions | Capacity | Cap/state | Inf/Cav/Art | Unit types | Armies | Regions | Merged | Ships (cap/troop/screen) | Fleet HQ | Named |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for tp in tps:
        regions = ", ".join(dict.fromkeys(a.region.removeprefix("region_") for a in tp.armies))
        types = ", ".join(_short(tp.types[g]) for g in GROUPS if g in tp.types)
        if tp.fleets:
            roles = {r: 0 for r in ROLES}
            for fl in tp.fleets:
                for s, k in fl.ships:
                    roles[cfg.ship_types[s]["role"]] += k
            sh_ = f"{tp.ships} ({roles['capital']}/{roles['troop']}/{roles['screen']}) in {len(tp.fleets)}"
            hq = tp.fleets[0].region.removeprefix("region_")
        else:
            sh_, hq = "-", "-"
        g = tp.by_group
        cap = sum(state_caps(tp.tag, world.states_of[tp.tag], cfg, world).values())
        L.append(f"| {tp.tag} | {world.names.get(tp.tag, '')} | {tp.faction} | {tp.pop:,} | {float(tp.weight):g} | {tp.battalions} | "
                 f"{cap} | {world.barracks_cap.get(tp.tag, 0)} | "
                 f"{g['infantry']}/{g['cavalry']}/{g['artillery']} | {types} | {len(tp.armies)} | {regions} | "
                 f"{', '.join(r.removeprefix('region_') for r in tp.merged) or '-'} | {sh_} | {hq} | {_named(tp)} |")
    L += ["", "## Named formations (#12143)\n",
          "From the config's `names` block. *Detachment*: a named formation carved out of the tag's own share at its "
          "seat. Names show as the loc text.\n",
          "| Tag | Kind | Key | Name | HQ region | Contents |", "|---|---|---|---|---|---|"]
    named = 0
    by_home = {(t, k) for t, row in cfg.tags.items() for k in row.get("army_names", {}).values()}
    for tp in sorted(p.tags.values(), key=lambda tp: tp.tag):
        for a in tp.armies:
            if a.name and (tp.tag, a.name) not in by_home:
                named += 1
                what = "; ".join(f"{k} {_short(u)} at {s}" for s, u, k in a.units) if a.detachment else \
                    f"{sum(k for _, _, k in a.units)} battalions in {len({s for s, _, _ in a.units})} states"
                L.append(f"| {tp.tag} | {'detachment' if a.detachment else 'army'} | `{a.name}` | "
                         f"{world.loc_keys.get(a.name, '?')} | {a.region.removeprefix('region_')} | {what} |")
        for fl in tp.fleets:
            if fl.name:
                named += 1
                L.append(f"| {tp.tag} | fleet | `{fl.name}` | {world.loc_keys.get(fl.name, '?')} | "
                         f"{fl.region.removeprefix('region_')} | "
                         f"{', '.join(f'{k} {_short(s)}' for s, k in fl.ships)} |")
    if not named:
        L.append("| - | - | - | none | - | - |")
    L += ["", "## Commanders (#12136)\n",
          "From the config's `names` rows: a character created from a template and moved into the formation.\n",
          "| Tag | Formation | Template | Role |", "|---|---|---|---|"]
    cmd_rows = [f"| {tp.tag} | `{f.name}` | `{tid}` | {world.templates.get(tid)} |"
                for tp in sorted(p.tags.values(), key=lambda tp: tp.tag) for f in [*tp.armies, *tp.fleets] for tid in f.commanders]
    L += cmd_rows or ["| - | - | none | - |"]
    L += ["", "## Tags that field nothing\n", "| Tag | Why |", "|---|---|"]
    L += [f"| {t} | {why} |" for t, why in sorted(p.excluded.items())] or ["| - | none |"]
    L += ["", "Dormant tags (defined, owning no state at start) are not listed: they have nothing to garrison.", "",
          "## Factions\n", "| Faction | Weight | Mix inf/cav/art | Tags | Battalions | Source | Why |", "|---|---|---|---|---|---|---|"]
    for f, row in sorted(cfg.factions.items()):
        mine = [tp for tp in tps if tp.faction == f]
        m = row["mix"]
        L.append(f"| {f} | {row['weight']} | {m['infantry']}/{m['cavalry']}/{m['artillery']} | {len(mine)} | "
                 f"{sum(tp.battalions for tp in mine)} | {row['source']} | {row['why']} |")
    L += ["", "## Tag overrides\n", "| Tag | Override | Source | Why |", "|---|---|---|---|"]
    for t, row in sorted(cfg.tags.items()):
        ov = ", ".join(f"{k} {row[k]}" for k in ("faction", "weight", "mix", "none") if k in row)
        L.append(f"| {t} | {ov} | {row['source']} | {row['why']} |")
    L += ["", "## Army names (#12092)\n", "| Tag | Home state | Region | Battalions | Loc key |", "|---|---|---|---|---|"]
    L += [f"| {tp.tag} | {a.home()} | {a.region.removeprefix('region_')} | {sum(k for _, _, k in a.units)} | {a.name} |"
          for tp in sorted(p.tags.values(), key=lambda tp: tp.tag) for a in tp.armies
          if (tp.tag, a.name) in by_home] or ["| - | none | - | - | - |"]
    L += ["", "## Navies\n","| Tag | Name | Weight | Ships | Fleets | HQ | Source | Why |", "|---|---|---|---|---|---|---|---|"]
    for t, row in sorted(cfg.navies.items(), key=lambda kv: (-(p.tags[kv[0]].ships if kv[0] in p.tags else 0), kv[0])):
        tp = p.tags.get(t)
        L.append(f"| {t} | {world.names.get(t, '')} | {row['weight']} | {tp.ships if tp else 0} | {len(tp.fleets) if tp else 0} | "
                 f"{tp.fleets[0].region.removeprefix('region_') if tp and tp.fleets else '-'} | {row['source']} | {row['why']} |")
    L += ["", "**Warnings:**", ""] + ([f"- {w}" for w in p.warnings] or ["- none"])
    return "\n".join(L) + "\n"


def summary(p: Plan) -> str:
    tps = p.tags.values()
    return (f"military history: {sum(tp.battalions for tp in tps)} battalions in {sum(len(tp.armies) for tp in tps)} armies "
            f"for {len(p.tags)} tags; {sum(tp.ships for tp in tps)} ships in {sum(len(tp.fleets) for tp in tps)} fleets for "
            f"{sum(1 for tp in tps if tp.ships)} tags; {len(p.excluded)} land-owning tags field nothing "
            f"({', '.join(sorted(p.excluded))})")
