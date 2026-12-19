"""Starting buildings as game script: ``common/history/buildings/NN_*.txt``.

Turns the hand-authored ``mapgen/config/building_history/`` (see its README) into the
vanilla history shape::

    BUILDINGS = {
    	s:STATE_X = {
    		region_state:TAG = {
    			create_building = {
    				building = "building_wheat_farm"
    				add_ownership = { building = { type = "building_manor_house" country = "c:TAG" levels = 5 region = "STATE_X" } }
    				reserves = 1
    				activate_production_methods = { "pm_simple_farming" ... }
    			}
    		}
    	}
    }

THE TECH GATE (the rule this module exists to enforce)
-------------------------------------------------------
A building or production method placed in a country that has not researched its
unlocking technology crashes the game at load. So nothing is emitted unless the owner's
starting tech and laws allow it, and every failure goes *closed*:

* A tag's techs and laws come ONLY from what the files in ``common/history/countries/``
  runs for it: ``add_technology_researched`` lines and nested scripted effects
  (``common/scripted_effects``), ``activate_law`` (last law of a group wins) and
  ``if``/``else`` on ``is_country_type``. The lines that gate nothing are skipped: tax and taxed goods,
  ``add_modifier`` and the package's ruling IGs (``ig:<ig> ?= { ... }``), institution levels and next
  election (#6638 phase B), and ``add_company`` with its ``company:<id> = { ... }`` block (#12148; the company types
  are read into ``TagState.companies``). Any other construct it cannot evaluate, a missing tag
  block or a duplicated block makes the tag **unresolved**: it then has no techs and no
  laws (so only tech-free buildings and law-free methods can be placed).
* A building needs **every** tech in its ``unlocking_technologies``, and is skipped
  outright if it has a ``possible`` trigger (not provable statically).
* One production method per group of the building. A method needs every tech in
  ``unlocking_technologies``, at least one law in ``unlocking_laws``, none of
  ``disallowing_laws`` (a tag with unresolved laws fails any method that has either law
  list), every method in ``unlocking_production_methods`` among those already chosen for
  the building, and none of ``unlocking_principles`` / ``unlocking_identity`` /
  ``unlocking_company_categories`` / ``unlocking_geographic_regions``. The ``is_default``
  method is preferred, else the first permitted one (the method mix below then re-picks among the
  permitted methods); a group with no permitted method drops the building (reported).
* A hand-authored override asking for a building or method the owner has not unlocked is a
  :class:`BuildingHistoryError` naming tag, state, building / method and the missing tech.
* ``validate_building_history.py`` re-checks the *emitted* files with separate code.

START COMPANIES (#12148)
------------------------
A ``state_overrides.json`` row may map some of its buildings to a company type (``companies``); that building is
emitted with ``add_ownership = { company = { type = <id> country = "c:TAG" levels = N } }`` (vanilla's Krupp shape).
The company owns **every** level the row places: it replaces the manor house, financial district or country owner the
laws would give, never splits with it (vanilla's start companies own their buildings whole), so no owner-building
jobs are counted for it. Fails closed: a mapped building missing from the row's ``buildings``, a company type not
defined in ``common/company_types``, or one the owner's ``common/history/countries`` block does not ``add_company``.

PORT COVERAGE (#10453)
----------------------
After the profile ports, every piece of a tag's land (states joined by passable-province contact,
``worldgen/state_adjacency.py``) that needs a port gets one level of ``building_port`` in a state with a port hub whose
hub province the tag owns, unless the profile already placed one there. A piece needs one when the tag has several
pieces or the piece is off the largest landmass. A tag without the port's technology gets the drop reported (the review
sheet's "Port coverage" section), not an error; a piece with no port site is reported as landlocked.

IDLE TOP-UP (#11821)
--------------------
Each (state, owner) unit gets an idle estimate: max(``WORKING_ADULT_RATIO`` x pops - jobs (owner buildings included) -
subsistence jobs per level (read from the state's subsistence building's methods) x the arable levels no farm works, 0).
After the small-state minimum, a unit over ``idle_target`` of its working adults gets levels of its archetype's ``topup``
buildings (else ``topup_default``: capped, non-arable resource buildings only) from its own unused resources, through
the ordinary gate, until it reaches the target; an ``accepted_idle`` row skips it, and a unit left over is warned with
the reason.

VANILLA PARITY (#12166)
-----------------------
Every type's starting levels stay at or under vanilla's world total of it, and no (state, owner) holding starts above
vanilla's largest holding of it; both come from the generated ``vanilla_buildings.json`` (``measure_vanilla_buildings.py``;
a type it lacks is capped at 0). Overrides are checked against both before planning (``_check_parity_overrides``: a row
over the holding cap needs a ``cap_exceptions`` entry recording Chris's acceptance on a canon row; the world cap has no
exception). Every other placement is clamped to the holding cap where it is made. The plan runs twice: the first pass
measures each holding's demand per type and class (``fixed`` override, ``struct`` port coverage and small-state minimum,
``auto`` profiles and top-up); ``parity_quotas`` shares each type's world total out over it (structural first; then a
level per holding when the room covers one each; then the holdings the top-up closes, whole, fewest levels first; then
the rest in proportion, ties by pops); the second pass places within the quotas. ``Unit.cap_cut`` and ``Plan.parity``
carry the trim report.

PRODUCTION-METHOD MIX (#14384)
-----------------------------
After both passes, ``mix_pms`` re-picks the methods of the placed buildings so each group carries vanilla's start mix
(the generated ``vanilla_pm_mix.json``, ``measure_vanilla_buildings.py``) among the methods each owner may use, through
the same gate: per bucket (group and vanilla stratum) exact quotas by largest remainder, largest holdings first, no
pick that cuts a building's jobs or passes the holding's job cap, ``pm_mix_exempt`` archetypes kept on today's pick but
counted, ``best_permitted_groups`` on their last permitted method, and a supply guard that steps picks back while a good
they input is under ``GUARD_RATIO`` of its demand. Law, ownership, automation, home-workshop, training and military
groups keep the default-first pick (``mix_class``). ``Plan.mix``, ``goods``, ``mix_unmatched`` and ``guard`` carry the
report; rule and order in ``mix_pms`` and the README.

Pure and deterministic: no clock, no filesystem beyond the paths handed in.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import state_history as sh
from .state_adjacency import state_neighbours

HEADER = ("# GENERATED by mapgen/generate_building_history.py from mapgen/config/building_history/*.json,"
          " the state resources in map_data/state_regions, common/history/{states,pops,countries} and the"
          " building / production-method definitions in common/ - never hand-edit; edit the JSON inputs and"
          " regenerate (any change to country history requires a re-run).\n")

#: Total jobs in a (state, owner) region_state may not exceed this share of its pops.
JOB_SHARE_CAP = 0.40
#: Working adults per pop for the idle estimate (#11821): vanilla ``WORKING_ADULT_RATIO_BASE``
#: (``common/defines/00_defines.txt:1498``), not overridden by this mod.
WORKING_ADULT_RATIO = 0.25
#: ``Placed.why`` of a building entry the idle top-up creates (#11821).
TOPUP_WHY = "idle top-up (#11821)"
#: Method fields that gate on things the generator never promises: never choose such a method.
FORBIDDEN_PM_FIELDS = ("unlocking_principles", "unlocking_identity", "unlocking_company_categories",
                       "unlocking_geographic_regions")
AGRI_OWNER = "building_manor_house"
PRIVATE_OWNER = "building_financial_district"
UNO = sh.UNO_TAG
#: building definition files whose buildings are limited by the state's resource lists.
RESOURCE_FILES = ("02_agro.txt", "03_mines.txt", "04_plantations.txt", "09_misc_resource.txt")
ARABLE_FILES = ("02_agro.txt", "04_plantations.txt")
CATEGORY_BY_FILE = {
    "01_industry.txt": "industry", "02_agro.txt": "agriculture", "03_mines.txt": "mining",
    "04_plantations.txt": "agriculture", "05_military.txt": "military", "06_urban_center.txt": "urban",
    "07_government.txt": "government", "08_monuments.txt": "monument", "09_misc_resource.txt": "resource",
    "11_private_infrastructure.txt": "infrastructure", "12_subsistence.txt": "subsistence",
    "13_construction.txt": "government", "14_companies.txt": "company",
}


class BuildingHistoryError(Exception):
    """A hard error: bad id, bad override, tech-gate violation, resource or job-limit breach."""


# ---------------------------------------------------------------------------
# Clausewitz parsing (small, tolerant; shares nothing with the verifier)
# ---------------------------------------------------------------------------

_TOK = re.compile(r'"[^"]*"|[{}]|[=<>!?]+|[^\s{}=<>!?"]+')


def parse(text: str) -> list[tuple[str | None, str | None, object]]:
    """``[(key, op, value)]``; value is a string or a nested list; bare tokens have key None."""
    toks = _TOK.findall(re.sub(r"#[^\n]*", "", text.lstrip("﻿")))
    pos = 0

    def block() -> list:
        nonlocal pos
        out: list = []
        while pos < len(toks):
            t = toks[pos]
            if t == "}":
                pos += 1
                return out
            if pos + 2 < len(toks) and toks[pos + 1] in ("=", "?=", ">=", "<=", ">", "<", "!="):
                op = toks[pos + 1]
                if toks[pos + 2] == "{":
                    pos += 3
                    out.append((t.strip('"'), op, block()))
                else:
                    out.append((t.strip('"'), op, toks[pos + 2].strip('"')))
                    pos += 3
            else:
                out.append((None, None, t.strip('"')))
                pos += 1
        return out

    return block()


def _get(items, key):
    for k, _, v in items:
        if k == key:
            return v
    return None


def _bare(items) -> list[str]:
    return [v for k, _, v in items if k is None and isinstance(v, str)]


def _list_field(items, key) -> list[str]:
    v = _get(items, key)
    return _bare(v) if isinstance(v, list) else []


# ---------------------------------------------------------------------------
# Definitions
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Building:
    id: str
    techs: tuple[str, ...]
    groups: tuple[str, ...]
    has_possible: bool
    ownership_type: str      # self | other | (blank: country only)
    buildable: bool
    city_type: str
    file: str

    @property
    def category(self) -> str:
        return CATEGORY_BY_FILE.get(self.file, "other")


@dataclass(frozen=True)
class Pm:
    id: str
    techs: tuple[str, ...]
    laws_in: tuple[str, ...]
    laws_out: tuple[str, ...]
    pms_in: tuple[str, ...]
    forbidden: tuple[str, ...]
    is_default: bool
    jobs: int
    goods: tuple[tuple[str, float], ...] = ()   # net goods per level at full staffing, (good, output - input) (#14384)


def load_buildings(d: Path) -> dict[str, Building]:
    out: dict[str, Building] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if not isinstance(v, list):
                continue
            own = _get(v, "ownership_type")
            bld = _get(v, "buildable")
            out[k] = Building(k, tuple(_list_field(v, "unlocking_technologies")),
                              tuple(_list_field(v, "production_method_groups")),
                              _get(v, "possible") is not None,
                              own if isinstance(own, str) else "",
                              bld != "no", _get(v, "city_type") or "", p.name)
    return out


def load_groups(d: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if isinstance(v, list):
                out[k] = _list_field(v, "production_methods")
    return out


def _jobs(v) -> int:
    bm = _get(v, "building_modifiers")
    if not isinstance(bm, list):
        return 0
    ls = _get(bm, "level_scaled")
    if not isinstance(ls, list):
        return 0
    total = 0
    for k, _, x in ls:
        if k and k.startswith("building_employment_") and k.endswith("_add") and isinstance(x, str):
            total += int(float(x))
    return total


def _goods(v) -> tuple[tuple[str, float], ...]:
    """Net goods per level at full staffing: ``workforce_scaled`` ``goods_output_<good>_add`` less
    ``goods_input_<good>_add`` (#14384's supply guard), sorted by good."""
    bm = _get(v, "building_modifiers")
    ws = _get(bm, "workforce_scaled") if isinstance(bm, list) else None
    net: dict[str, float] = {}
    if isinstance(ws, list):
        for k, _, x in ws:
            if not (k and isinstance(x, str) and k.endswith("_add")):
                continue
            for prefix, sign in (("goods_input_", -1.0), ("goods_output_", 1.0)):
                if k.startswith(prefix):
                    try:
                        net[k[len(prefix):-4]] = net.get(k[len(prefix):-4], 0.0) + sign * float(x)
                    except ValueError:
                        pass
    return tuple(sorted(net.items()))


def load_pms(d: Path) -> dict[str, Pm]:
    out: dict[str, Pm] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if not isinstance(v, list):
                continue
            forb = tuple(f for f in FORBIDDEN_PM_FIELDS if _get(v, f) is not None)
            out[k] = Pm(k, tuple(_list_field(v, "unlocking_technologies")), tuple(_list_field(v, "unlocking_laws")),
                        tuple(_list_field(v, "disallowing_laws")), tuple(_list_field(v, "unlocking_production_methods")),
                        forb, _get(v, "is_default") == "yes", _jobs(v), _goods(v))
    return out


def load_law_groups(d: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if isinstance(v, list):
                g = _get(v, "group")
                out[k] = g if isinstance(g, str) else k
    return out


def load_tech_eras(d: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if isinstance(v, list):
                e = _get(v, "era")
                if isinstance(e, str) and e.startswith("era_"):
                    out[k] = int(e[4:])
    return out


def load_country_types(d: Path) -> dict[str, str | None]:
    """``{tag: country_type}`` of the non-dynamic tags."""
    out: dict[str, str | None] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if isinstance(v, list) and re.fullmatch(r"[A-Z][A-Z0-9]{2}", k) and _get(v, "dynamic_country_definition") != "yes":
                t = _get(v, "country_type")
                out[k] = t if isinstance(t, str) else None
    return out


def load_capitals(d: Path) -> dict[str, str]:
    """``{tag: capital STATE_KEY}`` of the non-dynamic tags that declare one."""
    out: dict[str, str] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if isinstance(v, list) and re.fullmatch(r"[A-Z][A-Z0-9]{2}", k) and _get(v, "dynamic_country_definition") != "yes":
                cap = _get(v, "capital")
                if isinstance(cap, str):
                    out[k] = cap
    return out


def components(neighbours: dict[str, set[str]], keys=None) -> list[frozenset[str]]:
    """Connected groups of ``keys`` (default: every state) under ``neighbours``, sorted by their smallest key."""
    pool = set(neighbours) if keys is None else set(keys)
    seen: set[str] = set()
    out: list[frozenset[str]] = []
    for k in sorted(pool):
        if k in seen:
            continue
        group, stack = {k}, [k]
        while stack:
            for n in neighbours.get(stack.pop(), ()):
                if n in pool and n not in group:
                    group.add(n)
                    stack.append(n)
        seen |= group
        out.append(frozenset(group))
    return out


def largest_group(neighbours: dict[str, set[str]]) -> frozenset[str]:
    """The biggest connected group of states (ties: the one holding the smallest key)."""
    groups = sorted(components(neighbours), key=lambda g: (-len(g), min(g)))
    return groups[0] if groups else frozenset()


# ---------------------------------------------------------------------------
# The tech gate: what a tag has researched / which laws it runs
# ---------------------------------------------------------------------------

class _Unresolved(Exception):
    pass


def load_effect_defs(d: Path) -> dict[str, list]:
    out: dict[str, list] = {}
    for p in sorted(Path(d).glob("*.txt")):
        for k, _, v in parse(p.read_text(encoding="utf-8-sig")):
            if isinstance(v, list):
                out[k] = v
    return out


def _run_effects(items, ctype, techs: set, laws: dict, defs, law_groups, stack: tuple) -> None:
    last_if: bool | None = None       # result of the immediately preceding ``if`` (for its ``else``)
    for k, op, v in items:
        prev, last_if = last_if, None
        if k == "add_technology_researched" and isinstance(v, str):
            techs.add(v)
        elif (k == "add_era_researched" or k in ("set_tax_level", "add_taxed_goods", "add_modifier",
                                                 "set_institution_investment_level", "set_next_election_date",
                                                 "add_company")
              or (k or "").startswith(("ig:", "company:"))):
            pass   # no effect on the techs or laws a building is gated on (add_modifier: effect_native_conscription_N;
            # ig:/institutions/election: the country-history package, #6638 phase B; add_company and its company:
            # block, #12148: resolve_tags reads the companies separately)
        elif k == "activate_law" and isinstance(v, str) and v.startswith("law_type:"):
            law = v[len("law_type:"):]
            laws[law_groups.get(law, law)] = law
        elif k == "if" and isinstance(v, list):
            lim = _get(v, "limit")
            if not (isinstance(lim, list) and len(lim) == 1 and lim[0][0] == "is_country_type"
                    and isinstance(lim[0][2], str)):
                raise _Unresolved("unevaluable if-limit")
            last_if = ctype == lim[0][2]
            if last_if:
                _run_effects([i for i in v if i[0] != "limit"], ctype, techs, laws, defs, law_groups, stack)
        elif k == "else" and isinstance(v, list):
            if prev is None:
                raise _Unresolved("else without if")
            if not prev:
                _run_effects(v, ctype, techs, laws, defs, law_groups, stack)
        elif isinstance(v, str) and v == "yes" and k in defs:
            if k in stack:
                raise _Unresolved("effect cycle")
            _run_effects(defs[k], ctype, techs, laws, defs, law_groups, stack + (k,))
        else:
            raise _Unresolved(f"cannot evaluate {k!r}")


@dataclass(frozen=True)
class TagState:
    techs: frozenset[str]
    laws: frozenset[str]
    resolved: bool
    why: str = ""
    companies: frozenset[str] = frozenset()   # company types its block adds (``add_company``, #12148)


def resolve_tags(setup_text: str | None, defs, law_groups, ctypes) -> dict[str, TagState]:
    """``{tag: TagState}`` for every tag the start setup mentions. An unresolvable or duplicated
    block gives an empty, ``resolved=False`` state."""
    out: dict[str, TagState] = {}
    if not setup_text:
        return out
    blocks = [(m.group(1), m.start()) for m in re.finditer(r"\bc:(\w+)\s*\?=\s*\{", re.sub(r"#[^\n]*", "", setup_text))]
    seen: dict[str, int] = {}
    for tag, _ in blocks:
        seen[tag] = seen.get(tag, 0) + 1
    items = parse(setup_text)
    root = [e for k, _, v in items if k == "COUNTRIES" and isinstance(v, list) for e in v]
    for k, _, v in root:
        if not (k and k.startswith("c:") and isinstance(v, list)):
            continue
        tag = k[2:]
        if seen.get(tag, 0) != 1:
            out[tag] = TagState(frozenset(), frozenset(), False, "tag appears more than once")
            continue
        if tag not in ctypes:
            out[tag] = TagState(frozenset(), frozenset(), False, "no country definition")
            continue
        techs: set[str] = set()
        laws: dict[str, str] = {}
        try:
            _run_effects(v, ctypes[tag], techs, laws, defs, law_groups, ())
        except _Unresolved as exc:
            out[tag] = TagState(frozenset(), frozenset(), False, str(exc))
            continue
        companies = frozenset(x[len("company_type:"):] for k2, _, x in v
                              if k2 == "add_company" and isinstance(x, str) and x.startswith("company_type:"))
        out[tag] = TagState(frozenset(techs), frozenset(laws.values()), True, companies=companies)
    return out


def pm_gate(pm: Pm, ts: TagState, chosen: set[str]) -> str | None:
    """None when ``pm`` may be placed for this tag, else why not."""
    if pm.forbidden:
        return f"{pm.id} needs {pm.forbidden[0]}"
    miss = [t for t in pm.techs if t not in ts.techs]
    if miss:
        return f"{pm.id} needs tech {miss[0]}"
    if pm.laws_in or pm.laws_out:
        if not ts.resolved:
            return f"{pm.id} has a law condition and the tag's laws are unresolved"
        if pm.laws_in and not any(l in ts.laws for l in pm.laws_in):
            return f"{pm.id} needs law {' or '.join(pm.laws_in)}"
        bad = [l for l in pm.laws_out if l in ts.laws]
        if bad:
            return f"{pm.id} is disallowed by law {bad[0]}"
    miss = [p for p in pm.pms_in if p not in chosen]
    if miss:
        return f"{pm.id} needs method {miss[0]}"
    return None


def building_gate(b: Building, ts: TagState) -> str | None:
    if b.has_possible:
        return f"{b.id} has a possible trigger"
    miss = [t for t in b.techs if t not in ts.techs]
    if miss:
        return f"{b.id} needs tech {miss[0]}"
    return None


def choose_pms(b: Building, groups, pms, ts: TagState) -> tuple[list[str] | None, str]:
    """One permitted method per group, default first, else first permitted; ``(None, why)`` when a group has none."""
    chosen: list[str] = []
    for g in b.groups:
        if g not in groups:
            raise BuildingHistoryError(f"{b.id}: production method group {g} is not defined")
        cands = [m for m in groups[g]]
        for m in cands:
            if m not in pms:
                raise BuildingHistoryError(f"{g}: production method {m} is not defined")
        ordered = [m for m in cands if pms[m].is_default] + [m for m in cands if not pms[m].is_default]
        pick, why = None, ""
        for m in ordered:
            r = pm_gate(pms[m], ts, set(chosen))
            if r is None:
                pick = m
                break
            if not why:
                why = r
        if pick is None:
            return None, f"group {g}: no permitted method ({why})"
        chosen.append(pick)
    return chosen, ""


# ---------------------------------------------------------------------------
# World + config
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StateRes:
    key: str
    arable_land: int
    arable: tuple[str, ...]
    capped: tuple[tuple[str, int], ...]
    port: bool
    port_prov: str = ""             # the port hub province colour (``xRRGGBB``, upper-case), "" without a port hub
    subsistence: str = ""           # the state's ``subsistence_building``, "" without one


@dataclass
class World:
    files: dict[str, list[str]]                 # region file -> state keys (file order)
    res: dict[str, StateRes]
    anchors: dict[str, list[int]]
    owners: dict[str, list[str]]                # state -> owner tags (non-UNO, sorted)
    pops: dict[tuple[str, str], int]
    buildings: dict[str, Building]
    groups: dict[str, list[str]]
    pms: dict[str, Pm]
    tags: dict[str, TagState]
    eras: dict[str, int]
    known_tags: set[str]
    # (state, tag) -> (passable provinces the owner holds, passable provinces in the state), split states only
    shares: dict[tuple[str, str], tuple[int, int]] = field(default_factory=dict)
    # port coverage (#10453): land adjacency by PAIR_RULE, tag -> capital state, (state, tag) -> provinces the tag
    # owns (history/states), and the states of the largest connected landmass
    neighbours: dict[str, set[str]] = field(default_factory=dict)
    capitals: dict[str, str] = field(default_factory=dict)
    owned: dict[tuple[str, str], frozenset[str]] = field(default_factory=dict)
    main_landmass: frozenset[str] = frozenset()
    company_types: frozenset[str] = frozenset()   # ids defined in common/company_types (#12148)

    def res_for(self, key: str, tag: str) -> StateRes:
        """The state's resources as one owner of a split state gets them.

        The engine hands a region_state the share of the state's arable land and capped resources that matches the
        passable provinces it holds (observed 2026-10-24 in error.log: a lone impassable province gets 0 arable, 2 of
        6 passable provinces get 1 of a cap of 4). Rounded down, so the plan never asks for more than the engine
        supports; the engine's own rounding is not documented, so this is the safe side of it."""
        r = self.res[key]
        sh_ = self.shares.get((key, tag))
        if sh_ is None:
            return r
        num, den = sh_
        return StateRes(key, r.arable_land * num // den, r.arable,
                        tuple((b, c * num // den) for b, c in r.capped), r.port, r.port_prov, r.subsistence)


def parse_state_resources(text: str) -> dict[str, StateRes]:
    out: dict[str, StateRes] = {}
    for k, _, v in parse(text):
        if not (k and k.startswith("STATE_") and isinstance(v, list)):
            continue
        al = _get(v, "arable_land")
        cap = _get(v, "capped_resources")
        capped = tuple((a, int(c)) for a, _, c in cap if a and isinstance(c, str)) if isinstance(cap, list) else ()
        pp = _get(v, "port")
        sb = _get(v, "subsistence_building")
        out[k] = StateRes(k, int(al) if isinstance(al, str) else 0, tuple(_list_field(v, "arable_resources")),
                          capped, pp is not None, sh._norm(pp) if isinstance(pp, str) else "",
                          sb if isinstance(sb, str) else "")
    return out


def parse_state_provinces(text: str) -> dict[str, tuple[list[str], list[str]]]:
    """state key -> (all province colours, impassable province colours) from a state-region file."""
    out: dict[str, tuple[list[str], list[str]]] = {}
    for k, _, v in parse(text):
        if k and k.startswith("STATE_") and isinstance(v, list):
            out[k] = (_list_field(v, "provinces"), _list_field(v, "impassable"))
    return out


def parse_pops(text: str) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = {}
    root = next((v for k, _, v in parse(text) if k == "POPS" and isinstance(v, list)), [])
    for sk, _, sv in root:
        if not (sk and sk.startswith("s:") and isinstance(sv, list)):
            continue
        for rk, _, rv in sv:
            if rk and rk.startswith("region_state:") and isinstance(rv, list):
                tot = 0
                for ck, _, cv in rv:
                    if ck == "create_pop" and isinstance(cv, list):
                        s = _get(cv, "size")
                        tot += int(s) if isinstance(s, str) else 0
                out[(sk[2:], rk[len("region_state:"):])] = out.get((sk[2:], rk[len("region_state:"):]), 0) + tot
    return out


def load_world(root: Path) -> World:
    sr = root / "map_data" / "state_regions"
    files: dict[str, list[str]] = {}
    res: dict[str, StateRes] = {}
    provs: dict[str, tuple[list[str], list[str]]] = {}
    for p in sorted(sr.glob("*.txt")):
        if p.name.startswith("99_"):
            continue
        text = p.read_text(encoding="utf-8-sig")
        r = parse_state_resources(text)
        provs.update(parse_state_provinces(text))
        files[p.name] = list(r)
        res.update(r)
    own = json.loads((root / "mapgen" / "derived" / "state_ownership.json").read_text(encoding="utf-8"))
    anchors = {k: v.get("naming_anchor") for k, v in own["states"].items()}
    owners: dict[str, list[str]] = {}
    owned: dict[tuple[str, str], frozenset[str]] = {}
    # A decentralized country has no economy (vanilla ``has_economy = no``, country_types:53,60), so it
    # gets no buildings: its states are left out of the owners, like UNO. A zero-level archetype would
    # not do: the small-state minimum places a farm in every unit with no jobs (#10181).
    ctypes = load_country_types(root / "common" / "country_definitions")
    decentralized = {t for t, ct in ctypes.items() if ct == "decentralized"}
    for p in sorted((root / "common" / "history" / "states").glob("*.txt")):
        for key, creates in sh.parse_history_text(p.read_text(encoding="utf-8-sig")):
            tags = sorted({t for t, _ in creates if t and t != UNO and t not in decentralized})
            if tags:
                owners[key] = tags
            for t_, provs_ in creates:
                if t_:
                    owned[(key, t_)] = owned.get((key, t_), frozenset()) | frozenset(provs_)
    pops: dict[tuple[str, str], int] = {}
    for p in sorted((root / "common" / "history" / "pops").glob("*.txt")):
        pops.update(parse_pops(p.read_text(encoding="utf-8-sig")))
    c = root / "common"
    setup = sorted((c / "history" / "countries").glob("*.txt"))
    law_groups = load_law_groups(c / "laws")
    tags = resolve_tags("\n".join(f.read_text(encoding="utf-8-sig") for f in setup),
                        load_effect_defs(c / "scripted_effects"), law_groups, load_country_types(c / "country_definitions"))
    shares: dict[tuple[str, str], tuple[int, int]] = {}
    for key, st in own["states"].items():
        split = st.get("owners")
        if not split or len(split) < 2 or key not in provs:
            continue
        passable = {c for c in provs[key][0] if c not in set(provs[key][1])}
        for o in split:
            shares[(key, o["owner"])] = (len(passable & set(o["provinces"])), max(len(passable), 1))
    neighbours = state_neighbours(root)
    return World(files, res, anchors, owners, pops, load_buildings(c / "buildings"),
                 load_groups(c / "production_method_groups"), load_pms(c / "production_methods"), tags,
                 load_tech_eras(c / "technology" / "technologies"), set(load_country_types(c / "country_definitions")),
                 shares, neighbours, load_capitals(c / "country_definitions"), owned, largest_group(neighbours),
                 load_company_types(c / "company_types"))


def load_company_types(d: Path) -> frozenset[str]:
    """The company type ids defined in ``common/company_types/*.txt`` (empty when the folder is absent)."""
    return frozenset(k for p in sorted(Path(d).glob("*.txt"))
                     for k, _, v in parse(p.read_text(encoding="utf-8-sig")) if k and isinstance(v, list))


@dataclass
class Config:
    job_cap: float
    archetypes: dict[str, dict]
    tags: dict[str, dict]
    overrides: list[dict]
    blocked_res: list[dict]
    blocked_tech: list[dict]
    gaps: list[dict]
    idle_target: float = 0.5                                    # idle top-up (#11821): target idle share of the workforce
    topup_default: list[str] = field(default_factory=list)      # top-up order of an archetype without its own ``topup``
    accepted_idle: list[dict] = field(default_factory=list)     # (state, tag) units Chris accepts over the target, by name
    # vanilla parity (#12166): {building: (world total, largest holding)} from vanilla_buildings.json; absent = (0, 0)
    parity: dict[str, tuple[int, int]] = field(default_factory=dict)
    parity_version: str = ""
    # method mix (#14384): {group: [{"permitted": (pm, ...), "picks": {pm: blocks}}]} from vanilla_pm_mix.json; the
    # groups that take the best permitted method instead (profiles.json best_permitted_groups, #14188); and the
    # archetypes kept on today's pick per group (profiles.json pm_mix_exempt)
    mix: dict[str, list[dict]] = field(default_factory=dict)
    mix_version: str = ""
    best_groups: tuple[str, ...] = ()
    mix_exempt: dict[str, dict] = field(default_factory=dict)

    def cap(self, bid: str) -> tuple[int, int]:
        """(world cap, holding cap) of a building type; a type vanilla never starts with is capped at 0 (fail closed)."""
        return self.parity.get(bid, (0, 0))


def _need(d: dict, keys, where: str) -> None:
    for k in keys:
        if k not in d or d[k] in ("", None):
            raise BuildingHistoryError(f"{where}: missing {k!r}")


ARCH_FIELDS = ("admin", "construction", "port_level", "port_states", "trade_level", "trade_states", "farm_share", "logging_share", "workforce_share", "industry")
INDUSTRY_FILE = "01_industry.txt"
MINE_FILE = "03_mines.txt"                    # a run of these in a top-up order is one round-robin tier (#11821)


def _check_industry(value, where: str) -> None:
    if not isinstance(value, dict) or not all(isinstance(b, str) and isinstance(n, int) and not isinstance(n, bool)
                                              and n >= 0 for b, n in value.items()):
        raise BuildingHistoryError(f"{where}: industry must be an object {{building id: levels >= 0}}")


def _check_topup_list(value, where: str) -> None:
    if (not isinstance(value, list) or not value or not all(isinstance(b, str) and b for b in value)
            or len(set(value)) != len(value)):
        raise BuildingHistoryError(f"{where}: topup must be a non-empty list of distinct building ids")


BARRACKS_RULE = "barracks come from the military formations at load (#14322)"


def _no_barracks(fields: dict, where: str) -> None:
    """History barracks are never emitted: the engine mans every level with a battalion in an army of its own, on top of
    the military formations, and adds one barracks level per formation battalion anyway (#14322, #12114)."""
    for f in ("barracks_levels", "barracks_states"):
        if f in fields:
            raise BuildingHistoryError(f"{where}: {f} -- {BARRACKS_RULE}")


def load_config(d: Path) -> Config:
    prof = json.loads((d / "profiles.json").read_text(encoding="utf-8"))
    ov = json.loads((d / "state_overrides.json").read_text(encoding="utf-8"))
    bl = json.loads((d / "blocked.json").read_text(encoding="utf-8"))
    cap = float(prof.get("job_share_cap", JOB_SHARE_CAP))
    if cap > JOB_SHARE_CAP:
        raise BuildingHistoryError(f"profiles.json: job_share_cap {cap} exceeds the hard cap {JOB_SHARE_CAP}")
    target = prof.get("idle_target")
    if isinstance(target, bool) or not isinstance(target, (int, float)) or not 0 < target <= 1:
        raise BuildingHistoryError(f"profiles.json: idle_target must be a number with 0 < idle_target <= 1 (got {target!r})")
    _check_topup_list(prof.get("topup_default"), "profiles.json topup_default")
    for n, a in prof["archetypes"].items():
        _no_barracks(a, f"profiles.json archetype {n}")
        _need(a, ARCH_FIELDS + ("source", "why"), f"profiles.json archetype {n}")
        if a["workforce_share"] > cap:
            raise BuildingHistoryError(f"profiles.json archetype {n}: workforce_share {a['workforce_share']} exceeds job_share_cap {cap}")
        _check_industry(a["industry"], f"profiles.json archetype {n}")
        if "topup" in a:
            _check_topup_list(a["topup"], f"profiles.json archetype {n}")
            if not {"source", "why"} <= set(a.get("justify", {}).get("topup", {})):
                raise BuildingHistoryError(f"profiles.json archetype {n}: topup needs a justify entry with source and why")
    for t, e in prof["tags"].items():
        _no_barracks(e.get("set", {}), f"profiles.json tag {t}")
        _need(e, ("archetype",), f"profiles.json tag {t}")
        if e["archetype"] not in prof["archetypes"]:
            raise BuildingHistoryError(f"profiles.json tag {t}: unknown archetype {e['archetype']!r}")
        for f, val in e.get("set", {}).items():
            if f not in ARCH_FIELDS:
                raise BuildingHistoryError(f"profiles.json tag {t}: unknown field {f!r}")
            if f not in e.get("justify", {}) or not {"source", "why"} <= set(e["justify"][f]):
                raise BuildingHistoryError(f"profiles.json tag {t}: field {f!r} override needs a justify entry with source and why")
            if f == "industry":
                _check_industry(val, f"profiles.json tag {t}")
    for n, o in enumerate(ov["states"]):
        _need(o, ("key", "anchor", "buildings", "source", "why"), f"state_overrides.json state {n}")
        if "building_barrack" in o["buildings"]:
            raise BuildingHistoryError(f"state_overrides.json state {n} ({o['key']}): building_barrack -- {BARRACKS_RULE}")
        if "companies" in o:
            c = o["companies"]
            if not isinstance(c, dict) or not c or not all(isinstance(b, str) and isinstance(i, str) and i
                                                           for b, i in c.items()):
                raise BuildingHistoryError(f"state_overrides.json state {n}: companies must be a non-empty object "
                                           f"{{building id: company type}}")
            for b in c:
                if b not in o["buildings"]:
                    raise BuildingHistoryError(f"state_overrides.json state {n}: companies names {b!r}, which is not "
                                               f"in the row's buildings")
    for n, o in enumerate(bl["blocked_by_resources"]):
        _need(o, ("key", "anchor", "building", "source", "why"), f"blocked.json blocked_by_resources {n}")
    for n, o in enumerate(bl["blocked_by_tech"]):
        _need(o, ("key", "anchor", "tag", "building", "source", "why"), f"blocked.json blocked_by_tech {n}")
    accepted = ov.get("accepted_idle", [])
    seen: set[tuple[str, str]] = set()
    for n, o in enumerate(accepted):
        _need(o, ("key", "anchor", "tag", "source", "why"), f"state_overrides.json accepted_idle {n}")
        if (o["key"], o["tag"]) in seen:
            raise BuildingHistoryError(f"state_overrides.json accepted_idle {n}: {o['key']} / {o['tag']} is listed twice")
        seen.add((o["key"], o["tag"]))
    if "topup_mine_budget" in prof:
        raise BuildingHistoryError(f"profiles.json topup_mine_budget: retired by #12166 -- the world caps of every type, "
                                   f"mines included, are {PARITY_FILE} (mapgen/measure_vanilla_buildings.py)")
    for n, o in enumerate(ov["states"]):
        _check_cap_exceptions(o, f"state_overrides.json state {n} ({o['key']})")
    best = prof.get("best_permitted_groups", [])
    if not isinstance(best, list) or not all(isinstance(g, str) and g for g in best) or len(set(best)) != len(best):
        raise BuildingHistoryError("profiles.json best_permitted_groups must be a list of distinct production method "
                                   "group ids (#14188)")
    exempt = prof.get("pm_mix_exempt", {})
    if not isinstance(exempt, dict):
        raise BuildingHistoryError("profiles.json pm_mix_exempt must be an object {group: {archetypes, except_tags, "
                                   "source, why}} (#14384)")
    for g, e in exempt.items():
        where = f"profiles.json pm_mix_exempt {g}"
        if not isinstance(e, dict):
            raise BuildingHistoryError(f"{where}: must be an object {{archetypes, except_tags, source, why}}")
        _need(e, ("archetypes", "source", "why"), where)
        arch, et = e["archetypes"], e.get("except_tags", [])
        if not isinstance(arch, list) or not all(isinstance(a, str) for a in arch):
            raise BuildingHistoryError(f"{where}: archetypes must be a list of archetype names")
        for a in arch:
            if a not in prof["archetypes"]:
                raise BuildingHistoryError(f"{where}: unknown archetype {a!r}")
        if not isinstance(et, list) or not all(isinstance(t, str) and t for t in et):
            raise BuildingHistoryError(f"{where}: except_tags must be a list of tags")
        if g in best:
            raise BuildingHistoryError(f"{where}: the group is also in best_permitted_groups, which the mix never "
                                       f"touches")
    parity, version = load_parity(d / PARITY_FILE)
    mix, mix_version = load_mix(d / MIX_FILE)
    return Config(cap, prof["archetypes"], prof["tags"], ov["states"], bl["blocked_by_resources"],
                  bl["blocked_by_tech"], bl.get("gaps", []), float(target), list(prof["topup_default"]), accepted,
                  parity, version, mix, mix_version, tuple(best), exempt)


MIX_FILE = "vanilla_pm_mix.json"


def load_mix(path: Path) -> tuple[dict[str, list[dict]], str]:
    """``({group: [{"permitted": (pm, ...), "picks": {pm: blocks}}]}, game version)`` from the generated
    ``vanilla_pm_mix.json`` (#14384, ``measure_vanilla_buildings.py``). Missing or malformed is an error (fail closed)."""
    if not path.exists():
        raise BuildingHistoryError(f"{MIX_FILE} is missing in {path.parent} -- run mapgen/measure_vanilla_buildings.py "
                                   f"(#14384)")
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    groups = doc.get("groups")
    if not isinstance(groups, dict):
        raise BuildingHistoryError(f"{MIX_FILE}: no 'groups' object -- regenerate it")
    out: dict[str, list[dict]] = {}
    for g, row in sorted(groups.items()):
        strata = []
        for s in row.get("strata", []) if isinstance(row, dict) else []:
            perm, picks = s.get("permitted"), s.get("picks")
            if (not isinstance(perm, list) or len(perm) < 2 or not all(isinstance(m, str) for m in perm)
                    or not isinstance(picks, dict)
                    or not all(m in perm and isinstance(v, list) and len(v) == 2 and all(isinstance(i, int) for i in v)
                               for m, v in picks.items())):
                raise BuildingHistoryError(f"{MIX_FILE}: {g}: a stratum is malformed -- regenerate it")
            strata.append({"permitted": tuple(perm), "picks": {m: v[0] for m, v in picks.items()}})
        out[g] = strata
    return out, str(doc.get("game_version", ""))


PARITY_FILE = "vanilla_buildings.json"
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def load_parity(path: Path) -> tuple[dict[str, tuple[int, int]], str]:
    """``({building: (world total, largest holding)}, game version)`` from the generated ``vanilla_buildings.json``
    (#12166; written by ``mapgen/measure_vanilla_buildings.py``, never by hand)."""
    if not path.exists():
        raise BuildingHistoryError(f"{path.name} is missing -- run mapgen/measure_vanilla_buildings.py (#12166)")
    doc = json.loads(path.read_text(encoding="utf-8-sig"))
    types = doc.get("types")
    if not isinstance(types, dict) or not types:
        raise BuildingHistoryError(f"{path.name}: needs a non-empty 'types' object")
    out: dict[str, tuple[int, int]] = {}
    for b, r in types.items():
        vals = [r.get(f) if isinstance(r, dict) else None for f in ("total", "largest")]
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in vals) or vals[1] > vals[0]:
            raise BuildingHistoryError(f"{path.name}: {b!r} needs integer total >= largest >= 0 (got {r!r})")
        out[b] = (vals[0], vals[1])
    return out, str(doc.get("game_version", ""))


def _check_cap_exceptions(o: dict, where: str) -> None:
    """Shape of an override row's ``cap_exceptions`` (#12166): ``{building: {levels, accepted, words}}``, each building
    one of the row's, ``levels`` the row's own, ``accepted`` an ISO date and ``words`` Chris's acceptance, on a row whose
    ``source`` cites canon. Whether the row needs one is checked against the caps in ``_check_parity_overrides``."""
    ex = o.get("cap_exceptions")
    if ex is None:
        return
    if not isinstance(ex, dict) or not ex:
        raise BuildingHistoryError(f"{where}: cap_exceptions must be a non-empty object {{building: {{levels, accepted, words}}}}")
    if not str(o.get("source", "")).startswith("canon:"):
        raise BuildingHistoryError(f"{where}: cap_exceptions needs a row whose source cites canon ('canon: ...'); the "
                                   f"holding cap has an exception only for cited canon (#12166)")
    for b, e in ex.items():
        if b not in o["buildings"]:
            raise BuildingHistoryError(f"{where}: cap_exceptions names {b}, which the row does not place")
        if not isinstance(e, dict) or e.get("levels") != o["buildings"][b]:
            raise BuildingHistoryError(f"{where}: cap_exceptions {b} must record the row's levels "
                                       f"({o['buildings'][b]}; got {e.get('levels') if isinstance(e, dict) else e!r})")
        if not (isinstance(e.get("accepted"), str) and _DATE.fullmatch(e["accepted"])):
            raise BuildingHistoryError(f"{where}: cap_exceptions {b} needs 'accepted' as the date of Chris's acceptance (YYYY-MM-DD)")
        if not (isinstance(e.get("words"), str) and e["words"].strip()):
            raise BuildingHistoryError(f"{where}: cap_exceptions {b} needs 'words': Chris's acceptance in his words")


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------

@dataclass
class Placed:
    building: str
    levels: int
    pms: list[str]
    private: str | None = None      # ownership building id, or None for country-owned
    why: str = ""
    company: str | None = None      # company type that owns every level (an override's ``companies``, #12148)


@dataclass
class Unit:
    key: str
    tag: str
    pop: int
    placed: list[Placed] = field(default_factory=list)
    owner_levels: dict[str, int] = field(default_factory=dict)
    dropped: list[tuple[str, str]] = field(default_factory=list)   # (building, reason)
    jobs: int = 0
    # idle estimate (#11821): working adults, idle before the top-up and at the end (owner-building jobs included)
    workforce: float = 0.0
    idle_before: float = 0.0
    idle_after: float = 0.0
    accepted: bool = False                                          # an ``accepted_idle`` row names this unit
    topup: list[tuple[str, int]] = field(default_factory=list)      # (building, levels) the top-up added
    topup_short: str = ""                                           # why the unit stays over the target, "" otherwise
    # vanilla parity (#12166): levels placed per (building, class) -- class "fixed" (override), "struct" (port
    # coverage, small-state minimum) or "auto" (profiles and top-up) -- and levels the caps held back per
    # (building, "world" | "holding")
    by_class: dict[tuple[str, str], int] = field(default_factory=dict)
    cap_cut: dict[tuple[str, str], int] = field(default_factory=dict)


@dataclass
class ParityRow:
    """One building type under the vanilla parity caps (#12166): vanilla's world total and largest holding, the levels
    overrides place (``fixed``), the structural levels (port coverage, small-state minimum), the profile and top-up levels
    the first pass asked for with no world cap (``wanted``), the levels placed in all, and the holdings a cap trimmed."""
    building: str
    total: int
    largest: int
    fixed: int
    struct: int
    wanted: int
    placed: int
    holdings_cut: int


@dataclass
class MixRow:
    """One bucket of the method mix (#14384): a group and the vanilla stratum its entries copy (``()`` for a
    ``best_permitted_groups`` group), with vanilla's blocks per method, the quotas, what was placed, and why entries
    kept today's pick (exempt archetype, a refused check) or were stepped back by the supply guard."""
    group: str
    stratum: tuple[str, ...]
    vanilla: dict[str, int] = field(default_factory=dict)
    entries: int = 0
    expected: dict[str, int] = field(default_factory=dict)
    placed: dict[str, int] = field(default_factory=dict)
    exempt: int = 0
    refused: dict[str, int] = field(default_factory=dict)
    stepped_back: dict[str, int] = field(default_factory=dict)


@dataclass
class Plan:
    files: dict[str, list[Unit]]
    units: list[Unit]
    warnings: list[str]
    coverage: list["PortPiece"] = field(default_factory=list)
    idle_target: float = 0.5
    parity: list[ParityRow] = field(default_factory=list)
    # method mix (#14384): the buckets, (good, supply, demand before, supply, demand after) for every good whose
    # history demand moved, the (group, permitted) choices no vanilla stratum covers, and the supply guard's
    # step-backs per good
    mix: list[MixRow] = field(default_factory=list)
    goods: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    mix_unmatched: dict[tuple[str, tuple[str, ...]], int] = field(default_factory=dict)
    guard: dict[str, int] = field(default_factory=dict)
    mix_changed: int = 0                                 # choice slots whose method the mix changed


def _ownership_mode(b: Building, laws: frozenset[str], resolved: bool) -> str | None:
    """The private owner building for ``b`` (or None = country-owned), from the tag's starting laws.
    Matches vanilla ``common/history/buildings``: resource buildings (farms, ranches, plantations, mines,
    logging) are owned by a manor house, industry (incl. shipyards) by a financial district; ports, trade
    centres, government, military and construction are country-owned. Vanilla never creates the owner
    buildings itself -- the game makes them from ``add_ownership``."""
    if b.ownership_type != "self" or not resolved:
        return None
    if b.file in RESOURCE_FILES:
        return None if "law_collectivized_agriculture" in laws else AGRI_OWNER
    if b.file == "01_industry.txt":
        return None if "law_command_economy" in laws else PRIVATE_OWNER
    return None


def _split(total: int, n: int) -> list[int]:
    return [total // n + (1 if i < total % n else 0) for i in range(n)] if n > 0 else []


def _check_override_keys(cfg: Config, world: World) -> None:
    for where, rows in (("state_overrides.json", cfg.overrides), ("blocked.json blocked_by_resources", cfg.blocked_res),
                        ("blocked.json blocked_by_tech", cfg.blocked_tech),
                        ("state_overrides.json accepted_idle", cfg.accepted_idle)):
        for n, o in enumerate(rows):
            k = o["key"]
            if k not in world.res:
                raise BuildingHistoryError(f"{where} {n}: {k} is not a state")
            if list(o["anchor"]) != list(world.anchors.get(k) or []):
                raise BuildingHistoryError(f"{where} {n}: {k} anchor {list(o['anchor'])} no longer matches the state's "
                                           f"naming anchor {world.anchors.get(k)} -- the state was renamed or re-cut; re-anchor the override")
            for b in ([o["building"]] if "building" in o else list(o.get("buildings", {}))):
                if b not in world.buildings:
                    raise BuildingHistoryError(f"{where} {n}: unknown building {b!r}")
            for b, cid in sorted(o.get("companies", {}).items()):
                if cid not in world.company_types:
                    raise BuildingHistoryError(f"{where} {n}: {b}: company type {cid!r} is not defined in "
                                               f"common/company_types")


def _check_industry_ids(cfg: Config, world: World) -> None:
    rows = [(f"profiles.json archetype {n}", a["industry"]) for n, a in cfg.archetypes.items()]
    rows += [(f"profiles.json tag {t}", e["set"]["industry"]) for t, e in cfg.tags.items() if "industry" in e.get("set", {})]
    for where, industry in rows:
        for bid in industry:
            b = world.buildings.get(bid)
            if b is None:
                raise BuildingHistoryError(f"{where}: industry names unknown building {bid!r}")
            if b.file != INDUSTRY_FILE:
                raise BuildingHistoryError(f"{where}: industry building {bid!r} is not in common/buildings/{INDUSTRY_FILE}")


def _check_topup_ids(cfg: Config, world: World) -> None:
    """Top-up orders (#11821) name only capped, non-arable resource buildings (fishing, logging, mines)."""
    rows = [("profiles.json topup_default", cfg.topup_default)]
    rows += [(f"profiles.json archetype {n}", a["topup"]) for n, a in cfg.archetypes.items() if "topup" in a]
    for where, ids in rows:
        for bid in ids:
            b = world.buildings.get(bid)
            if b is None:
                raise BuildingHistoryError(f"{where}: topup names unknown building {bid!r}")
            if b.file not in RESOURCE_FILES or b.file in ARABLE_FILES:
                raise BuildingHistoryError(f"{where}: topup building {bid!r} is not a capped (non-arable) resource building")


def _override_owners(o: dict, world: World) -> list[str]:
    return [o["owner"]] if o.get("owner") else list(world.owners.get(o["key"], []))


def _check_parity_overrides(cfg: Config, world: World) -> list[str]:
    """The parity caps on the canon overrides (#12166), before anything is placed. A row asking for more of a type than
    vanilla's largest holding needs a ``cap_exceptions`` entry (shape checked by ``_check_cap_exceptions``); the
    overrides of a type summed over the world (each owner of a state the row applies to) must fit vanilla's world total,
    which has no exception. Returns the warnings (an exception the row no longer needs)."""
    warnings: list[str] = []
    fixed: dict[str, int] = {}
    for n, o in enumerate(cfg.overrides):
        ex = o.get("cap_exceptions") or {}
        owners = _override_owners(o, world)
        for bid, lv in o["buildings"].items():
            largest = cfg.cap(bid)[1]
            fixed[bid] = fixed.get(bid, 0) + int(lv) * len(owners)
            if int(lv) > largest and bid not in ex:
                raise BuildingHistoryError(
                    f"state_overrides.json state {n} ({o['key']}): {bid} {lv} levels exceed vanilla's largest holding "
                    f"of it, {largest} ({PARITY_FILE}); size the row within the cap, or record Chris's acceptance in "
                    f"cap_exceptions (#12166)")
            if bid in ex and int(lv) <= largest:
                warnings.append(f"state_overrides.json {o['key']}: cap_exceptions {bid} is no longer needed ({lv} levels, "
                                f"holding cap {largest}) -- drop it")
    for bid, lv in sorted(fixed.items()):
        if lv > cfg.cap(bid)[0]:
            raise BuildingHistoryError(f"state_overrides.json: the overrides place {lv} levels of {bid}, over vanilla's "
                                       f"world total of it, {cfg.cap(bid)[0]} ({PARITY_FILE}); the world cap has no "
                                       f"exception (#12166)")
    return warnings


def subsistence_jobs_per_level(world: World, key: str, tag: str) -> int:
    """Jobs per level of the state's subsistence building, from the methods ``choose_pms`` picks for ``tag`` (default
    first, gated on its techs and laws). Where a group has no permitted method (an unresolved tag) each group's
    default-first method is read ungated: only the jobs are used, nothing is emitted. 0 without a subsistence building."""
    b = world.buildings.get(world.res[key].subsistence)
    if b is None:
        return 0
    ts = world.tags.get(tag) or TagState(frozenset(), frozenset(), False)
    pms, _ = choose_pms(b, world.groups, world.pms, ts)
    if pms is None:
        pms = []
        for g in b.groups:
            cands = world.groups.get(g, [])
            pms += ([m for m in cands if world.pms[m].is_default] + [m for m in cands if not world.pms[m].is_default])[:1]
    return sum(world.pms[m].jobs for m in pms)


def idle_estimate(world: World, u: Unit, jobs: int, sub_jobs: int | None = None) -> float:
    """Idle working adults of a unit (#11821): max(``WORKING_ADULT_RATIO`` x pops - jobs - subsistence jobs per level x
    the arable levels no farm works, 0), on the unit's ``res_for`` share of the arable land. ``jobs`` must include the
    owner buildings' jobs."""
    r = world.res_for(u.key, u.tag)
    farmed = sum(x.levels for x in u.placed if world.buildings[x.building].file in ARABLE_FILES)
    sj = subsistence_jobs_per_level(world, u.key, u.tag) if sub_jobs is None else sub_jobs
    return max(WORKING_ADULT_RATIO * u.pop - jobs - sj * max(r.arable_land - farmed, 0), 0.0)


@dataclass
class PortPiece:
    """One connected piece of a tag's land (states joined by ``PAIR_RULE``), for the port coverage rule (#10453)."""
    tag: str
    states: tuple[str, ...]
    needs: bool                     # the tag has several pieces, or this one is off the largest landmass
    hosts: tuple[str, ...]          # states that can take a port: port hub, hub province held by the tag; best first
    outcome: str = ""               # not needed | covered | placed | tech-dropped | dropped | landlocked
    state: str = ""                 # the state the port went to (placed)


def port_pieces(tag: str, units: list[Unit], world: World) -> list[PortPiece]:
    """The tag's pieces with the states that can host a coverage port, best host first (capital, most pops, key)."""
    by_key = {u.key: u for u in units}
    groups = components(world.neighbours, by_key)
    multi = len(groups) > 1
    cap = world.capitals.get(tag)
    out: list[PortPiece] = []
    for g in groups:
        hosts = []
        for k in g:
            r = world.res.get(k)
            if r is None or not r.port:
                continue
            held = world.owned.get((k, tag))
            if held and r.port_prov and r.port_prov not in held:
                continue                    # split state: another owner holds the hub province
            hosts.append(k)
        hosts.sort(key=lambda k: (k != cap, -by_key[k].pop, k))
        out.append(PortPiece(tag, tuple(sorted(g)), multi or not g <= world.main_landmass, tuple(hosts)))
    return out


def _check_mix_ids(cfg: Config, world: World) -> None:
    for g in cfg.best_groups:
        if g not in world.groups:
            raise BuildingHistoryError(f"profiles.json best_permitted_groups: unknown production method group {g!r}")
    for g in cfg.mix_exempt:
        if g not in world.groups:
            raise BuildingHistoryError(f"profiles.json pm_mix_exempt: unknown production method group {g!r}")


#: The supply guard (#14384): a good whose history-building demand the mix raised must keep history-building supply
#: at least this share of demand. Vanilla's own start history is at 0.81 at worst (iron), on the same count.
GUARD_RATIO = 0.8
MIX_KEPT = ("ownership", "automation", "home_workshops")


def mix_class(g: str, b: Building, cfg: Config, world: World) -> str:
    """How the mix treats group ``g`` of building ``b`` (#14384): ``best`` (``best_permitted_groups``), ``mixed``, or
    the reason it keeps today's default-first pick: ``military`` (a ``05_military.txt`` building or a
    ``pmg_training*`` group), ``ownership`` / ``automation`` / ``home_workshops`` (by group id), ``law`` (a method with
    ``unlocking_laws`` or ``disallowing_laws``)."""
    if g in cfg.best_groups:
        return "best"
    if b.file == "05_military.txt" or g.startswith("pmg_training"):
        return "military"
    for word in MIX_KEPT:
        if word in g:
            return word
    if any(world.pms[m].laws_in or world.pms[m].laws_out for m in world.groups.get(g, []) if m in world.pms):
        return "law"
    return "mixed"


def mix_pms(cfg: Config, world: World, units: list[Unit]):
    """The method mix (#14384), a post-pass over the placed plan: ``(rows, goods, unmatched, guard, changed)``.

    Entries are taken largest first, ``(-levels, state, tag, building)``, and their groups in building order, so a
    method's ``unlocking_production_methods`` sees the picks before it. A ``mixed`` group with two or more permitted
    methods joins the bucket of the vanilla stratum with the same list, else the largest vanilla list inside it (ties:
    more vanilla blocks, then the ids); with none it keeps today's pick (``unmatched``). Each bucket's quotas are
    vanilla's block shares of its entries, by largest remainder (ties to the later method in group order). Each entry
    takes the highest-ranked method with quota left that passes the checks, else keeps today's pick and its slot passes
    on: an exempt archetype (``pm_mix_exempt``) keeps today's pick and still counts in the bucket. A ``best`` group takes
    its last permitted method. The checks: no later group of the building loses its method, no building's jobs fall,
    the holding stays within ``JOB_SHARE_CAP``. Then the supply guard: while a good whose history demand rose has
    supply under ``GUARD_RATIO`` x demand (first by id), the last entry in the order whose picks input more of it than
    its default-first methods steps those methods back (the whole entry back, when that leaves a gate broken or fewer
    jobs). ``Placed.pms``, ``Unit.jobs`` and ``Unit.idle_after`` are updated in place."""
    pms = world.pms
    entries = sorted(((u, x) for u in units for x in u.placed),
                     key=lambda t: (-t[1].levels, t[0].key, t[0].tag, t[1].building))
    orig = {id(x): list(x.pms) for _, x in entries}
    unresolved = TagState(frozenset(), frozenset(), False, "no country history block")
    rows: dict[tuple, MixRow] = {}
    slot: dict[tuple[int, int], tuple] = {}
    unmatched: dict[tuple[str, tuple[str, ...]], int] = {}

    def jobs(ms) -> int:
        return sum(pms[m].jobs for m in ms)

    def gated(tag: str, ms: list[str], start: int) -> bool:
        ts = world.tags.get(tag) or unresolved
        return all(pm_gate(pms[ms[i]], ts, set(ms[:i])) is None for i in range(start, len(ms)))

    def swap(u: Unit, x: Placed, pos: int, pick: str) -> str:
        """Take ``pick`` for group ``pos`` of ``x``: "" when taken, else why not."""
        if x.pms[pos] == pick:
            return ""
        trial = x.pms[:pos] + [pick] + x.pms[pos + 1:]
        if not gated(u.tag, trial, pos + 1):
            return "a later group needs today's pick"
        if jobs(trial) < jobs(x.pms):
            return "cuts jobs"
        dj = x.levels * (jobs(trial) - jobs(x.pms))
        if u.pop and u.jobs + dj > JOB_SHARE_CAP * u.pop:
            return "job cap"
        u.jobs += dj
        x.pms = trial
        return ""

    def bump(d: dict, k: str, n: int = 1) -> None:
        d[k] = d.get(k, 0) + n

    maxpos = max((len(world.buildings[x.building].groups) for _, x in entries), default=0)
    for pos in range(maxpos):
        buckets: dict[tuple, list[tuple[Unit, Placed]]] = {}
        for u, x in entries:
            b = world.buildings[x.building]
            if pos >= len(b.groups):
                continue
            g = b.groups[pos]
            cls = mix_class(g, b, cfg, world)
            if cls not in ("mixed", "best"):
                continue
            ts = world.tags.get(u.tag) or unresolved
            permitted = tuple(m for m in world.groups[g] if pm_gate(pms[m], ts, set(x.pms[:pos])) is None)
            if len(permitted) < 2:
                continue
            if cls == "best":
                row = rows.setdefault((g, ()), MixRow(g, ()))
                row.entries += 1
                bump(row.expected, permitted[-1])
                slot[(id(x), pos)] = (g, ())
                why = swap(u, x, pos, permitted[-1])
                if why:
                    bump(row.refused, why)
                continue
            vs = [s for s in cfg.mix.get(g, []) if set(s["permitted"]) <= set(permitted)]
            if not vs:
                unmatched[(g, permitted)] = unmatched.get((g, permitted), 0) + 1
                continue
            st = max(vs, key=lambda s: (len(s["permitted"]), sum(s["picks"].values()), sorted(s["permitted"])))
            buckets.setdefault((g, st["permitted"]), []).append((u, x))
        for key in sorted(buckets):
            g, vperm = key
            items = buckets[key]
            order = world.groups[g]
            st = next(s for s in cfg.mix[g] if s["permitted"] == vperm)
            counts = {m: st["picks"].get(m, 0) for m in vperm}
            tot, n = sum(counts.values()), len(items)
            q = {m: n * c // tot for m, c in counts.items()} if tot else {m: 0 for m in vperm}
            rem = sorted(vperm, key=lambda m: (-(n * counts[m] % tot if tot else 0), -order.index(m)))
            for m in rem[:n - sum(q.values())]:
                q[m] += 1
            row = rows.setdefault(key, MixRow(g, vperm, dict(counts)))
            row.entries += n
            for m, v in q.items():
                bump(row.expected, m, v)
            rank = sorted(vperm, key=lambda m: -order.index(m))
            ex = cfg.mix_exempt.get(g)
            for u, x in items:
                slot[(id(x), pos)] = key
                if ex and cfg.tags[u.tag]["archetype"] in ex["archetypes"] and u.tag not in ex.get("except_tags", []):
                    row.exempt += 1
                    continue
                first = ""
                for m in rank:
                    if q[m] <= 0:
                        continue
                    why = swap(u, x, pos, m)
                    if not why:
                        q[m] -= 1
                        break
                    first = first or why
                else:
                    bump(row.refused, first or "no quota left")
    # the supply guard
    def tally(which) -> tuple[dict[str, float], dict[str, float]]:
        sup: dict[str, float] = {}
        dem: dict[str, float] = {}
        for _, x in entries:
            for m in which(x):
                for good, v in pms[m].goods:
                    d = sup if v > 0 else dem
                    d[good] = d.get(good, 0.0) + abs(v) * x.levels
        return sup, dem

    def need(ms, good: str) -> float:
        return -sum(min(dict(pms[m].goods).get(good, 0.0), 0.0) for m in ms)

    sup0, dem0 = tally(lambda x: orig[id(x)])
    guard: dict[str, int] = {}
    for _ in range(sum(1 for _, x in entries for a, o in zip(x.pms, orig[id(x)]) if a != o) + 1):
        sup, dem = tally(lambda x: x.pms)
        short = sorted(good for good in dem if dem[good] > dem0.get(good, 0.0) + 1e-9
                       and sup.get(good, 0.0) < GUARD_RATIO * dem[good])
        if not short:
            break
        good = short[0]
        cands = [(u, x) for u, x in entries if need(x.pms, good) > need(orig[id(x)], good) + 1e-9]
        if not cands:
            break
        u, x = cands[-1]
        back = [o if m != o and dict(pms[m].goods).get(good, 0.0) < 0 else m for m, o in zip(x.pms, orig[id(x)])]
        if not gated(u.tag, back, 0) or jobs(back) < jobs(orig[id(x)]):
            back = list(orig[id(x)])
        for i, (m, o) in enumerate(zip(x.pms, back)):
            if m != o and (id(x), i) in slot:
                bump(rows[slot[(id(x), i)]].stepped_back, m)
        u.jobs += x.levels * (jobs(back) - jobs(x.pms))
        x.pms = back
        bump(guard, good)
    else:
        raise BuildingHistoryError("method mix: the supply guard did not settle")
    by_id = {id(x): x for _, x in entries}
    for (xid, pos), key in sorted(slot.items(), key=lambda t: (t[1], t[0][1], t[0][0])):
        bump(rows[key].placed, by_id[xid].pms[pos])
    for u in units:
        u.idle_after = idle_estimate(world, u, u.jobs)
    sup, dem = tally(lambda x: x.pms)
    goods = [(good, sup0.get(good, 0.0), dem0.get(good, 0.0), sup.get(good, 0.0), dem.get(good, 0.0))
             for good in sorted(set(dem) | set(dem0) | set(guard))
             if abs(dem.get(good, 0.0) - dem0.get(good, 0.0)) > 1e-9 or good in guard]
    changed = sum(1 for (xid, pos) in slot if by_id[xid].pms[pos] != orig[xid][pos])
    return ([rows[k] for k in sorted(rows)], goods, dict(sorted(unmatched.items())), dict(sorted(guard.items())),
            changed)


def plan(cfg: Config, world: World) -> Plan:
    _check_override_keys(cfg, world)
    _check_industry_ids(cfg, world)
    _check_topup_ids(cfg, world)
    _check_mix_ids(cfg, world)
    warnings: list[str] = []
    by_tag: dict[str, list[Unit]] = {}
    for key, tags in world.owners.items():
        for t in tags:
            by_tag.setdefault(t, []).append(Unit(key, t, world.pops.get((key, t), 0)))
    for t in sorted(by_tag):
        if t not in cfg.tags:
            raise BuildingHistoryError(f"c:{t} owns a state but has no profiles.json entry")
        if t not in world.known_tags:
            raise BuildingHistoryError(f"c:{t} has no non-dynamic country definition")
    for t in cfg.tags:
        if t not in by_tag:
            warnings.append(f"profiles.json has an entry for {t}, which owns no state")
    for o in cfg.overrides:
        for tag in ([o["owner"]] if o.get("owner") else world.owners.get(o["key"], [])):
            if tag not in world.owners.get(o["key"], []):
                raise BuildingHistoryError(f"state_overrides.json: {o['key']} is not owned by {tag} (owners: {world.owners.get(o['key'])})")
    for o in cfg.accepted_idle:
        if o["tag"] not in world.owners.get(o["key"], []):
            raise BuildingHistoryError(f"state_overrides.json accepted_idle: {o['key']} is not owned by {o['tag']} "
                                       f"(owners: {world.owners.get(o['key'])})")
    for o in cfg.blocked_tech:
        ts = world.tags.get(o["tag"])
        need = [t for t in world.buildings[o["building"]].techs if ts is None or t not in ts.techs]
        if world.buildings[o["building"]].techs and not need:
            warnings.append(f"blocked_by_tech: {o['tag']} now has the techs for {o['building']} in {o['key']} -- move it to state_overrides.json")
    for o in cfg.blocked_res:
        r = world.res[o["key"]]
        b = world.buildings[o["building"]]
        have = o["building"] in r.arable or o["building"] in dict(r.capped)
        if have:
            warnings.append(f"blocked_by_resources: {o['key']} now has {o['building']} -- move it to state_overrides.json")
        elif b.file not in RESOURCE_FILES:
            raise BuildingHistoryError(f"blocked.json: {o['building']} is not a resource building")

    def run(quotas):
        units_by_tag = {t: [Unit(u.key, u.tag, u.pop) for u in us] for t, us in by_tag.items()}
        cov: list[PortPiece] = []
        for tag in sorted(units_by_tag):
            units = sorted(units_by_tag[tag], key=lambda u: (-u.pop, u.key))
            ts = world.tags.get(tag) or TagState(frozenset(), frozenset(), False, "no country history block")
            prof = dict(cfg.archetypes[cfg.tags[tag]["archetype"]])
            prof.update(cfg.tags[tag].get("set", {}))
            cov += _plan_tag(tag, units, ts, prof, cfg, world, quotas)
        return units_by_tag, cov

    warnings += _check_parity_overrides(cfg, world)
    # vanilla parity (#12166): pass 1 places with the holding cap only and measures each holding's demand per type and
    # class; parity_quotas shares each type's world total out over that demand; pass 2 places within the quotas
    first, _ = run(None)
    quotas, rows = parity_quotas(cfg, [u for us in first.values() for u in us])
    by_tag, coverage = run(quotas)
    final = [u for us in by_tag.values() for u in us]
    # the trim report: per holding and type, what the holding cap clamped in the first pass and what the world cap took
    # between the passes (structural, profile and top-up levels; overrides are never cut)
    asked = {(u.key, u.tag): u for us in first.values() for u in us}
    for u in final:
        a = asked[(u.key, u.tag)]
        cut = {k: n for k, n in a.cap_cut.items() if n > 0}
        for bid in sorted({b for b, c in list(a.by_class) + list(u.by_class) if c != "fixed"}):
            n = sum(v for (b, c), v in a.by_class.items() if b == bid and c != "fixed") - \
                sum(v for (b, c), v in u.by_class.items() if b == bid and c != "fixed")
            if n > 0:
                cut[(bid, "world")] = n
        u.cap_cut = dict(sorted(cut.items()))
    for row in rows:
        row.placed = sum(x.levels for u in final for x in u.placed if x.building == row.building)
        row.holdings_cut = sum(1 for u in final if any(b == row.building for b, _ in u.cap_cut))
        if row.placed > row.total:
            raise BuildingHistoryError(f"{row.building}: {row.placed} levels placed, over vanilla's world total {row.total}")
    for u in final:
        for x in u.placed:
            if x.levels > cfg.cap(x.building)[1] and not _excepted(cfg, u, x.building, x.levels):
                raise BuildingHistoryError(f"{u.key} / c:{u.tag}: {x.building} {x.levels} levels, over vanilla's largest "
                                           f"holding {cfg.cap(x.building)[1]}")
    # method mix (#14384): placement, quotas and job fit above stay default-first; the mix re-picks methods after them
    mix, goods, unmatched, guard, changed = mix_pms(cfg, world, sorted(final, key=lambda u: (u.key, u.tag)))
    for u in sorted((u for us in by_tag.values() for u in us), key=lambda u: (u.key, u.tag)):
        over = u.idle_after > cfg.idle_target * u.workforce
        if u.accepted and not over:
            warnings.append(f"accepted_idle: {u.key} / c:{u.tag} is at {u.idle_after / (u.workforce or 1):.1%} idle, within the "
                            f"{cfg.idle_target:.0%} target -- the row is no longer needed")
        elif over and not u.accepted:
            warnings.append(f"idle top-up: {u.key} / c:{u.tag} stays at {u.idle_after / u.workforce:.1%} idle "
                            f"({u.idle_after:,.0f} of {u.workforce:,.0f}; target {cfg.idle_target:.0%}): {u.topup_short}")
    files: dict[str, list[Unit]] = {f: [] for f in world.files}
    file_of = {k: f for f, ks in world.files.items() for k in ks}
    allu = [u for us in by_tag.values() for u in us]
    for u in sorted(allu, key=lambda u: (u.key, u.tag)):
        files[file_of[u.key]].append(u)
    return Plan(files, sorted(allu, key=lambda u: (u.key, u.tag)), warnings, coverage, cfg.idle_target, rows, mix, goods,
                unmatched, guard, changed)


def share_budget(demand: dict[tuple[str, str], int], room: int,
                 pops: dict[tuple[str, str], int] | None = None) -> dict[tuple[str, str], int]:
    """Share ``room`` levels out over the holdings in proportion to their ``demand`` (largest remainder; ties to the
    holding with the most ``pops``, then by (state, tag)). Everyone gets their whole demand when it fits; nobody gets
    more than it."""
    total = sum(demand.values())
    if total <= room:
        return dict(demand)
    room = max(room, 0)
    pops = pops or {}
    out = {k: room * d // total for k, d in demand.items()}
    rest = room - sum(out.values())
    for k in sorted(demand, key=lambda k: (-(room * demand[k] % total), -pops.get(k, 0), k))[:rest]:
        out[k] += 1
    return out


#: placement classes of the parity quotas (#12166), from ``Placed.why``
STRUCT_WHY = ("small-state minimum", "port coverage (#10453)")


def _class_of(why: str, override: bool) -> str:
    return "fixed" if override else "struct" if why in STRUCT_WHY else "auto"


def _excepted(cfg: Config, u: Unit, bid: str, levels: int) -> bool:
    """An override row for this holding records Chris's acceptance of ``levels`` of ``bid`` over the holding cap."""
    for o in cfg.overrides:
        if o["key"] == u.key and (not o.get("owner") or o["owner"] == u.tag):
            e = (o.get("cap_exceptions") or {}).get(bid)
            if e and e["levels"] >= levels:
                return True
    return False


@dataclass
class Quotas:
    """The second pass's world-cap limits (#12166): each holding's quota per (building, class), and per type the room
    no quota took (``pool``), which any placement may draw on once its own quota is spent, first come in plan order, so a
    holding whose need moved between the passes can still use a type the world is not short of."""
    holding: dict[tuple[str, str], dict[tuple[str, str], int]]
    pool: dict[str, int]

    def own(self, u: "Unit", bid: str, cls: str) -> int:
        return max(self.holding.get((u.key, u.tag), {}).get((bid, cls), 0) - u.by_class.get((bid, cls), 0), 0)

    def left(self, u: "Unit", bid: str, cls: str) -> int:
        return self.own(u, bid, cls) + max(self.pool.get(bid, 0), 0)

    def take(self, u: "Unit", bid: str, cls: str, levels: int) -> None:
        """Book ``levels`` placed (before ``u.by_class`` counts them): the holding's quota first, then the pool."""
        extra = levels - self.own(u, bid, cls)
        if extra > 0:
            self.pool[bid] = self.pool.get(bid, 0) - extra


def parity_quotas(cfg: Config, units: list[Unit]) -> tuple[Quotas, list[ParityRow]]:
    """Per-holding quotas under the vanilla parity world caps (#12166), from the first pass's ``units`` (holding cap
    applied, no world cap); ``Quotas.holding`` is ``{(state, tag): {(building, class): levels}}``.

    Per type, the room is vanilla's world total less the override levels (never cut; ``_check_parity_overrides`` already
    holds them under the total). Structural levels (port coverage, small-state minimum) are funded first, whole. Then
    the profile and top-up levels, as one pool:

    1. a type whose whole demand fits gets it; otherwise, when the room covers one level per holding with demand, every
       such holding gets one (proportional rounding would zero the one-level demands);
    2. the holdings over the idle target before the top-up that the first pass brings to the target (not
       ``accepted_idle``) are funded whole, fewest levels first (ties by state, tag), while every type they still need
       has the room -- a partial fill that leaves a holding over the target closes nothing (the world mine budget's
       rule, #11821, across every type);
    3. each type's room left is shared over the rest in proportion to demand (``share_budget``, ties by pops).

    What no step gives out stays in ``Quotas.pool`` (only a type the world is not short of has any): a placement the
    first pass did not make, or one past its quota, draws on it first come in plan order."""
    pops = {(u.key, u.tag): u.pop for u in units}
    fixed: dict[str, int] = {}
    struct: dict[str, dict[tuple[str, str], int]] = {}
    dem: dict[tuple[str, str], dict[str, int]] = {}
    for u in sorted(units, key=lambda u: (u.key, u.tag)):
        k = (u.key, u.tag)
        for (bid, cls), n in sorted(u.by_class.items()):
            if n <= 0:
                continue
            if cls == "fixed":
                fixed[bid] = fixed.get(bid, 0) + n
            elif cls == "struct":
                struct.setdefault(bid, {})[k] = n
            else:
                dem.setdefault(k, {})[bid] = n
    wanted = {b: sum(d.get(b, 0) for d in dem.values()) for b in {b for d in dem.values() for b in d}}
    types = sorted(set(fixed) | set(struct) | set(wanted))
    quotas: dict[tuple[str, str], dict[tuple[str, str], int]] = {k: {} for k in pops}
    room: dict[str, int] = {}
    for b in types:
        r = max(cfg.cap(b)[0] - fixed.get(b, 0), 0)
        given = share_budget(struct.get(b, {}), r, pops)
        for k, n in given.items():
            quotas[k][(b, "struct")] = n
        room[b] = r - sum(given.values())

    def give(k, b, n):
        if n > 0:
            quotas[k][(b, "auto")] = quotas[k].get((b, "auto"), 0) + n
            room[b] -= n
            dem[k][b] -= n

    for b in types:
        ks = sorted(k for k in dem if dem[k].get(b, 0) > 0)
        need = sum(dem[k][b] for k in ks)
        if need <= room[b]:
            for k in ks:
                give(k, b, dem[k][b])
        elif len(ks) <= room[b]:
            for k in ks:
                give(k, b, 1)
    closes = {(u.key, u.tag) for u in units if not u.accepted and u.idle_before > cfg.idle_target * u.workforce
              and u.idle_after <= cfg.idle_target * u.workforce}
    for k in sorted((k for k in dem if k in closes and any(n > 0 for n in dem[k].values())),
                    key=lambda k: (sum(n for n in dem[k].values() if n > 0), k)):
        need = {b: n for b, n in sorted(dem[k].items()) if n > 0}
        if all(room[b] >= n for b, n in need.items()):
            for b, n in need.items():
                give(k, b, n)
    for b in types:
        for k, n in share_budget({k: dem[k][b] for k in sorted(dem) if dem[k].get(b, 0) > 0}, room[b], pops).items():
            give(k, b, n)
    rows = [ParityRow(b, cfg.cap(b)[0], cfg.cap(b)[1], fixed.get(b, 0), sum(struct.get(b, {}).values()),
                      wanted.get(b, 0), 0, 0) for b in types]
    pool = {b: max(cfg.cap(b)[0] - fixed.get(b, 0), 0) for b in cfg.parity}
    for qs in quotas.values():
        for (b, _), n in qs.items():
            pool[b] = pool.get(b, 0) - n
    return Quotas(quotas, {b: n for b, n in sorted(pool.items()) if n > 0}), rows


class _Ctx:
    def __init__(self, tag, ts, world, cfg, quotas=None):
        self.tag, self.ts, self.world, self.cfg, self.quotas = tag, ts, world, cfg, quotas


def _try_place(u: Unit, bid: str, levels: int, ctx: _Ctx, remaining: list[int], arable_left: dict, capped_left: dict,
               override: bool, why: str, company: str | None = None) -> None:
    """Place ``levels`` of ``bid`` in ``u`` or record why not. Overrides raise instead of dropping. A ``company``
    owns every level, in place of the manor house, financial district or country the laws would give (#12148)."""
    w, ts = ctx.world, ctx.ts
    b = w.buildings[bid]
    res = w.res_for(u.key, u.tag)

    def fail(msg: str, tech: bool = False) -> None:
        if override:
            raise BuildingHistoryError(f"override {u.key} / c:{u.tag}: {bid}: {msg}")
        u.dropped.append((bid, msg))

    if levels <= 0:
        return
    if not b.buildable or b.ownership_type == "other":
        return fail("not a buildable building")
    r = building_gate(b, ts)
    if r:
        return fail(f"tech gate: {r}" + (f" (tag {u.tag}; state {u.key})" if override else ""))
    if b.city_type == "port" and not res.port:
        return fail("state has no port hub")
    is_arable = b.file in ARABLE_FILES
    if b.file in RESOURCE_FILES:
        if is_arable:
            if bid not in res.arable:
                return fail("state resources lack this arable building")
            levels = min(levels, arable_left["n"]) if not override else levels
            if levels > arable_left["n"]:
                return fail(f"{levels} levels exceed the {arable_left['n']} arable levels left")
        else:
            cap = dict(res.capped).get(bid)
            if cap is None:
                return fail("state resources lack this capped building")
            left = cap - capped_left.get(bid, 0)
            if levels > left:
                if override:
                    return fail(f"{levels} levels exceed the cap {cap}")
                levels = left
    if levels <= 0:
        return fail("no resource capacity left")
    pms, why_not = choose_pms(b, w.groups, w.pms, ts)
    if pms is None:
        return fail(f"tech gate: {why_not}" + (f" (tag {u.tag}; state {u.key})" if override else ""))
    # vanilla parity (#12166): overrides were held to both caps up front (_check_parity_overrides); everything else is
    # clamped to the holding cap (counting what the holding already has of the type, so a top-up merging into a profile
    # entry stays under it) and, in the second pass, to the holding's world-cap quota for its class
    cls = _class_of(why, override)
    if not override:
        cap = ctx.cfg.cap(bid)[1]
        room = cap - sum(x.levels for x in u.placed if x.building == bid)
        if levels > room:
            u.cap_cut[(bid, "holding")] = u.cap_cut.get((bid, "holding"), 0) + levels - max(room, 0)
            levels = max(room, 0)
            if levels <= 0:
                return fail(f"holding cap: vanilla's largest holding of it is {cap} ({PARITY_FILE})")
        if ctx.quotas is not None:
            q = ctx.quotas.left(u, bid, cls)
            if levels > q:
                levels = q
                if levels <= 0:
                    return fail(f"world cap: vanilla's world total of it is reached ({PARITY_FILE})")
    jpl = sum(w.pms[m].jobs for m in pms)
    if jpl > 0:
        fit = remaining[0] // jpl
        if levels > fit:
            if override:
                return fail(f"{levels} levels need {levels * jpl} jobs but only {remaining[0]} fit the workforce share")
            levels = fit
        if levels <= 0:
            return fail("workforce share exhausted (rest stays on subsistence)")
    private = None if company else _ownership_mode(b, ts.laws, ts.resolved)
    if private is not None:
        ob = w.buildings.get(private)
        og = building_gate(ob, ts) if ob else "missing"
        opm, _ = choose_pms(ob, w.groups, w.pms, ts) if ob and not og else (None, "")
        if ob is None or og or opm is None:
            u.dropped.append((bid, f"private ownership via {private} not placeable; placed country-owned"))
            private = None
    remaining[0] -= levels * jpl
    u.jobs += levels * jpl
    if is_arable:
        arable_left["n"] -= levels
    elif b.file in RESOURCE_FILES:
        capped_left[bid] = capped_left.get(bid, 0) + levels
    u.placed.append(Placed(bid, levels, pms, private, why, company))
    if ctx.quotas is not None and not override:
        ctx.quotas.take(u, bid, cls, levels)
    u.by_class[(bid, cls)] = u.by_class.get((bid, cls), 0) + levels
    if private:
        u.owner_levels[private] = u.owner_levels.get(private, 0) + levels


def _plan_tag(tag, units, ts, prof, cfg, world, quotas=None) -> list[PortPiece]:
    ctx = _Ctx(tag, ts, world, cfg, quotas)
    state: dict[str, dict] = {}
    for u in units:
        r = world.res_for(u.key, u.tag)
        state[u.key] = {"rem": [int(prof["workforce_share"] * u.pop)], "ar": {"n": r.arable_land}, "cap": {}}

    def put(u, bid, levels, override=False, why="", company=None):
        s = state[u.key]
        _try_place(u, bid, levels, ctx, s["rem"], s["ar"], s["cap"], override, why, company)

    by_key = {u.key: u for u in units}
    # 1. overrides first: they are the canon specifics and are errors when impossible.
    for o in cfg.overrides:
        if o["key"] not in by_key:
            continue
        if o.get("owner") and o["owner"] != tag:
            continue
        u = by_key[o["key"]]
        companies = o.get("companies", {})
        for bid, cid in sorted(companies.items()):
            if cid not in ts.companies:   # fail closed: the company must exist in the tag's country history
                raise BuildingHistoryError(f"override {u.key} / c:{tag}: {bid}: company {cid} is not added by c:{tag}'s "
                                           f"common/history/countries block (add it to the tag's companies in "
                                           f"mapgen/config/country_history and regenerate)")
        for bid, lv in o["buildings"].items():
            put(u, bid, int(lv), True, f"override ({o['source']})", companies.get(bid))
    taken = {(u.key, p.building) for u in units for p in u.placed}

    def auto(u, bid, levels, why):
        if (u.key, bid) in taken:
            return
        put(u, bid, levels, False, why)

    coverage: list[PortPiece] = []
    if units:
        if prof["admin"]:
            auto(units[0], "building_government_administration", prof["admin"], "profile admin")
        if prof["construction"]:
            auto(units[0], "building_construction_sector", prof["construction"], "profile construction")
        # industry goes to the capital before ports, trade and farms, so the capital's workforce share feeds it first;
        # the tech gate drops what the owner cannot build (reported as a drop)
        for bid, lv in sorted(prof["industry"].items()):
            auto(units[0], bid, lv, "profile industry")
        ports = [u for u in units if world.res_for(u.key, u.tag).port]
        if prof["port_level"]:
            for u in ports[:prof["port_states"]]:
                auto(u, "building_port", prof["port_level"], "profile port")
        coverage = _cover_ports(tag, units, by_key, ts, world, auto)
        if prof["trade_level"]:
            order = ports + [u for u in units if not world.res_for(u.key, u.tag).port]
            for u in order[:prof["trade_states"]]:
                auto(u, "building_trade_center", prof["trade_level"], "profile trade")
        for u in units:
            r = world.res_for(u.key, u.tag)
            n_ar = int(prof["farm_share"] * r.arable_land + 0.5)
            if r.arable:
                for i, bid in enumerate(r.arable):
                    lv = n_ar // len(r.arable) + (1 if i < n_ar % len(r.arable) else 0)
                    auto(u, bid, lv, "profile farms")
            for bid, cap in r.capped:
                if bid == "building_logging_camp":
                    auto(u, bid, int(prof["logging_share"] * cap + 0.5), "profile logging")
    # small-state minimum: a unit that ended with no job-bearing building gets one level of its first eligible farm,
    # else its logging camp, even past its workforce share, but never past the hard job cap (the owner building's
    # jobs count against it). A unit too small for one level stays on subsistence.
    for u in units:
        if u.jobs:
            continue
        r = world.res_for(u.key, u.tag)
        candidates = list(r.arable) + (["building_logging_camp"] if "building_logging_camp" in dict(r.capped) else [])
        s = state[u.key]
        mark, placed_before = len(u.dropped), len(u.placed)
        for bid in candidates:
            b = world.buildings[bid]
            owner_jobs = 0
            private = _ownership_mode(b, ts.laws, ts.resolved)
            if private is not None and private in world.buildings:
                opms, _ = choose_pms(world.buildings[private], world.groups, world.pms, ts)
                owner_jobs = sum(world.pms[m].jobs for m in opms) if opms else 0
            budget = [int(JOB_SHARE_CAP * u.pop) - owner_jobs]
            _try_place(u, bid, 1, ctx, budget, s["ar"], s["cap"], False, "small-state minimum")
            if len(u.placed) > placed_before:
                break
        if len(u.placed) == placed_before:
            del u.dropped[mark:]
            u.dropped.append(("small-state minimum", "nothing fits within the job cap (rest stays on subsistence)"))
    _topup(units, ts, prof, cfg, world, ctx, state, quotas)
    # the game creates the owner buildings (manor house / financial district) from add_ownership; their
    # employment still counts against the job share, so add it here without emitting them
    for u in units:
        u.jobs += _owner_jobs(u, world, ts)
        if u.pop and u.jobs > JOB_SHARE_CAP * u.pop:
            raise BuildingHistoryError(f"{u.key} / c:{u.tag}: {u.jobs} jobs exceed {JOB_SHARE_CAP:.0%} of {u.pop} pops")
        u.idle_after = idle_estimate(world, u, u.jobs)
    return coverage


def _owner_jpl(world: World, ob: str, ts: TagState) -> int:
    pms, _ = choose_pms(world.buildings[ob], world.groups, world.pms, ts)
    assert pms is not None
    return sum(world.pms[m].jobs for m in pms)


def _owner_jobs(u: Unit, world: World, ts: TagState) -> int:
    """Jobs of the owner buildings (manor house / financial district) the unit's placements add so far."""
    return sum(lv * _owner_jpl(world, ob, ts) for ob, lv in sorted(u.owner_levels.items()))


def _ceil_div(a: float, b: int) -> int:
    return -(-int(round(a * 4)) // (b * 4))         # ceil(a / b) for a in steps of 0.25 (the ratio times whole pops)


def _topup_tiers(order: list[str], world: World) -> list[list[str]]:
    """The top-up order cut into tiers: each run of consecutive mines (``03_mines.txt``) is one tier, filled round-robin;
    every other building is a tier of its own."""
    tiers: list[list[str]] = []
    prev_mine = False
    for bid in order:
        mine = world.buildings[bid].file == MINE_FILE
        if mine and prev_mine:
            tiers[-1].append(bid)
        else:
            tiers.append([bid])
        prev_mine = mine
    return tiers


def _topup(units, ts, prof, cfg, world, ctx, state, quotas=None) -> None:
    """Idle top-up (#11821). A unit whose idle estimate is over ``idle_target`` of its workforce gets levels of the
    archetype's ``topup`` buildings (else ``topup_default``) from its own unused capped resources, until the estimate
    reaches the target. The order is taken tier by tier (``_topup_tiers``): a fishing wharf or logging camp is a tier of
    its own, and a run of mines is one tier filled one level at a time round-robin over the mine types the unit has (in
    the listed sequence), so the mines spread in proportion to the resources instead of the first type taking them all.
    Each placement goes through ``_try_place(override=False)``, so the tech gate, the caps and the port rule drop instead
    of raising; the budget is what is left of the unit's ``workforce_share`` and of the 40 % hard cap, counting the
    owner-building jobs each level adds. Levels of a building the unit already has (profile or override) are added to
    that entry, so there is one ``create_building`` per building. A unit an ``accepted_idle`` row names is skipped. Why a
    unit stays over the target is kept in ``Unit.topup_short``. A building is also limited by the vanilla parity caps
    (#12166): what the holding cap leaves of the type in this holding and, in the second pass (``quotas``, from
    ``parity_quotas``), the holding's world-cap quota of it."""
    tiers = _topup_tiers(prof.get("topup") or cfg.topup_default, world)
    order = [bid for t in tiers for bid in t]
    accepted = {(o["key"], o["tag"]) for o in cfg.accepted_idle}
    for u in units:
        u.workforce = WORKING_ADULT_RATIO * u.pop
        sj = subsistence_jobs_per_level(world, u.key, u.tag)
        u.idle_before = idle_estimate(world, u, u.jobs + _owner_jobs(u, world, ts), sj)
        if (u.key, u.tag) in accepted:
            u.accepted = True
            continue
        goal = cfg.idle_target * u.workforce
        if u.idle_before <= goal:
            continue
        r = world.res_for(u.key, u.tag)
        s = state[u.key]
        capped = dict(r.capped)
        reasons: list[str] = []
        held: list[str] = []
        budget_out = False

        def excess() -> float:
            return idle_estimate(world, u, u.jobs + _owner_jobs(u, world, ts), sj) - goal


        def resource_left(bid: str) -> int:
            return capped.get(bid, 0) - s["cap"].get(bid, 0)

        def holding_left(bid: str) -> int:
            return cfg.cap(bid)[1] - sum(x.levels for x in u.placed if x.building == bid)

        def quota_left(bid: str) -> int:
            return resource_left(bid) if quotas is None else quotas.left(u, bid, "auto")

        def left(bid: str) -> int:
            if any(x.building == bid and x.company for x in u.placed):
                return 0   # a start company owns every level its override row places (#12148): the top-up adds none
            return min(resource_left(bid), holding_left(bid), quota_left(bid))

        def hard() -> int:
            return int(JOB_SHARE_CAP * u.pop) - u.jobs - _owner_jobs(u, world, ts)

        def jobs_of(bid: str) -> tuple[int, int] | None:
            """(jobs per level, owner-building jobs per level), or None (reason recorded) when it cannot be placed."""
            b = world.buildings[bid]
            if b.city_type == "port" and not r.port:
                reasons.append(f"{bid} needs a port hub")
                return None
            g = building_gate(b, ts)
            pms, why_not = (None, g) if g else choose_pms(b, world.groups, world.pms, ts)
            if pms is None:
                reasons.append(f"tech gate: {why_not}")
                return None
            private = _ownership_mode(b, ts.laws, ts.resolved)
            ob = world.buildings.get(private) if private else None
            placeable = ob is not None and not building_gate(ob, ts) and choose_pms(ob, world.groups, world.pms, ts)[0]
            jpl, ojpl = sum(world.pms[m].jobs for m in pms), (_owner_jpl(world, private, ts) if placeable else 0)
            return (jpl, ojpl) if jpl + ojpl > 0 else None

        def place(bid: str, lv: int, jpl: int, ojpl: int) -> int:
            n, mark = len(u.placed), len(u.dropped)
            _try_place(u, bid, lv, ctx, [lv * jpl], s["ar"], s["cap"], False, TOPUP_WHY)
            if len(u.placed) == n:
                reasons.extend(f"{b_}: {w_}" for b_, w_ in u.dropped[mark:])
                del u.dropped[mark:]
                return 0
            new = u.placed[-1]
            s["rem"][0] -= new.levels * (jpl + (ojpl if new.private else 0))
            i = next((i for i, (b_, _) in enumerate(u.topup) if b_ == bid), None)
            if i is None:
                u.topup.append((bid, new.levels))
            else:
                u.topup[i] = (bid, u.topup[i][1] + new.levels)
            old = next((x for x in u.placed[:-1] if x.building == bid and x.pms == new.pms and x.private == new.private
                        and x.company == new.company), None)
            if old is not None:                             # one create_building per building: add to the earlier entry
                old.levels += new.levels
                u.placed.pop()
            return new.levels

        for tier in tiers:
            if budget_out or excess() <= 0:
                break
            cands = []
            for bid in tier:
                if left(bid) <= 0:
                    continue                                # no such resource, used up already, or no quota left
                j = jobs_of(bid)
                if j is not None:
                    cands.append((bid, *j))
            while cands and not budget_out:
                for c in list(cands):
                    bid, jpl, ojpl = c
                    ex = excess()
                    if ex <= 0:
                        cands = []
                        break
                    per = jpl + ojpl
                    room = min(s["rem"][0], hard()) // per
                    if room <= 0:
                        reasons.append("workforce share used up" if s["rem"][0] <= hard() else "40 % job cap reached")
                        budget_out = True
                        break
                    step = min(_ceil_div(ex, per), left(bid), room) if len(cands) == 1 else 1
                    if not place(bid, step, jpl, ojpl) or left(bid) <= 0:
                        cands.remove(c)
        if excess() > 0:
            if not budget_out:
                # buildings the unit could still place (resource left, gate open) but a parity cap withholds (#12166)
                held = [b_ for b_ in order if left(b_) <= 0 < resource_left(b_) and jobs_of(b_) is not None]
            if held:
                reasons.append("the vanilla parity caps (#12166) hold back resource left: "
                               + ", ".join(f"{b_} {resource_left(b_)} ({'holding' if holding_left(b_) <= 0 else 'world'} cap)"
                                           for b_ in dict.fromkeys(held))
                               + "; the rest of the top-up order is used up")
            elif not budget_out:
                unused = {b_: left(b_) for b_ in order if left(b_) > 0}
                reasons.append("resources: no unused capacity left in the top-up order's buildings"
                               + (f" (left but not placeable: {', '.join(f'{k} {v}' for k, v in unused.items())})" if unused else ""))
            u.topup_short = "; ".join(dict.fromkeys(reasons))


def _cover_ports(tag, units, by_key, ts, world, auto) -> list[PortPiece]:
    """Port coverage (#10453): every piece of the tag's land that needs a port and has a port site starts with one.

    The profile ports go to the most populous port states, whatever their connectivity, so a cut-off piece (an island,
    a state behind impassable paint) can end with none. A piece needs a port when the tag has more than one piece or the
    piece is off the largest landmass; it is covered by any port the profile already placed. Otherwise one level goes to
    its best host (capital, then most pops), under the same tech gate and job cap as any building: a tag without the
    port's technology gets the drop reported, not an error. A piece with no host (no port hub, or the tag lacks the hub
    province of a split state) is reported as landlocked."""
    port = world.buildings["building_port"]
    gate = building_gate(port, ts) if port else "building_port is not defined"
    pieces = port_pieces(tag, units, world)
    for pc in pieces:
        if not pc.needs:
            pc.outcome = "not needed"
        elif any(x.building == "building_port" for k in pc.states for x in by_key[k].placed):
            pc.outcome = "covered"
            pc.state = next(k for k in pc.states if any(x.building == "building_port" for x in by_key[k].placed))
        elif not pc.hosts:
            pc.outcome = "landlocked"
        elif gate:
            pc.outcome = "tech-dropped"
        else:
            pc.outcome = "dropped"
            for h in pc.hosts:
                u, n = by_key[h], len(by_key[h].placed)
                auto(u, "building_port", 1, "port coverage (#10453)")
                if len(u.placed) > n:
                    pc.outcome, pc.state = "placed", h
                    break
    return pieces


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def render_file(units: list[Unit]) -> str:
    units = [u for u in units if u.placed]
    if not units:
        return HEADER
    L = [HEADER.rstrip("\n"), "BUILDINGS = {"]
    cur = None
    for u in units:
        if u.key != cur:
            if cur is not None:
                L.append("\t}")
            L.append(f"\ts:{u.key} = {{")
            cur = u.key
        L.append(f"\t\tregion_state:{u.tag} = {{")
        for p in u.placed:
            L.append("\t\t\tcreate_building = {")
            L.append(f'\t\t\t\tbuilding = "{p.building}"')
            if p.company:   # vanilla 00_west_europe.txt (Krupp): type unquoted, the country that holds the company
                L.append("\t\t\t\tadd_ownership = {")
                L.append("\t\t\t\t\tcompany = {")
                L.append(f"\t\t\t\t\t\ttype = {p.company}")
                L.append(f'\t\t\t\t\t\tcountry = "c:{u.tag}"')
                L.append(f"\t\t\t\t\t\tlevels = {p.levels}")
                L.append("\t\t\t\t\t}")
                L.append("\t\t\t\t}")
            elif p.private:
                L.append("\t\t\t\tadd_ownership = {")
                L.append("\t\t\t\t\tbuilding = {")
                L.append(f'\t\t\t\t\t\ttype = "{p.private}"')
                L.append(f'\t\t\t\t\t\tcountry = "c:{u.tag}"')
                L.append(f"\t\t\t\t\t\tlevels = {p.levels}")
                L.append(f'\t\t\t\t\t\tregion = "{u.key}"')
                L.append("\t\t\t\t\t}")
                L.append("\t\t\t\t}")
            else:
                L.append("\t\t\t\tadd_ownership = {")
                L.append("\t\t\t\t\tcountry = {")
                L.append(f'\t\t\t\t\t\tcountry = "c:{u.tag}"')
                L.append(f"\t\t\t\t\t\tlevels = {p.levels}")
                L.append("\t\t\t\t\t}")
                L.append("\t\t\t\t}")
            L.append("\t\t\t\treserves = 1")
            L.append("\t\t\t\tactivate_production_methods = { " + " ".join(f'"{m}"' for m in p.pms) + " }")
            L.append("\t\t\t}")
        L.append("\t\t}")
    L.append("\t}")
    L.append("}")
    return "\n".join(L) + "\n"


def render_all(p: Plan) -> dict[str, str]:
    return {f: render_file(us) for f, us in p.files.items()}


# ---------------------------------------------------------------------------
# Invariants on the plan and the emitted text (resources, ports, jobs, ids)
# ---------------------------------------------------------------------------

def parse_emitted(text: str) -> list[tuple[str, str, list[dict]]]:
    """``[(state, tag, [{building, levels, pms, owner_type, owner_levels}])]`` of one emitted file (``owner_type``: the
    owner building or company type, None for country ownership)."""
    out = []
    root = next((v for k, _, v in parse(text) if k == "BUILDINGS" and isinstance(v, list)), [])
    for sk, _, sv in root:
        if not (sk and sk.startswith("s:") and isinstance(sv, list)):
            raise BuildingHistoryError(f"unexpected top-level entry {sk!r}")
        for rk, _, rv in sv:
            if not (rk and rk.startswith("region_state:") and isinstance(rv, list)):
                raise BuildingHistoryError(f"{sk}: unexpected entry {rk!r}")
            bl = []
            for ck, _, cv in rv:
                if ck != "create_building" or not isinstance(cv, list):
                    raise BuildingHistoryError(f"{sk}: unexpected entry {ck!r}")
                own = _get(cv, "add_ownership")
                lv, ot = None, None
                if isinstance(own, list):
                    inner = own[0][2] if own else []
                    ot = _get(inner, "type") if isinstance(inner, list) else None
                    lvs = _get(inner, "levels") if isinstance(inner, list) else None
                    lv = int(lvs) if isinstance(lvs, str) else None
                else:
                    lvs = _get(cv, "level")
                    lv = int(lvs) if isinstance(lvs, str) else None
                bl.append({"building": _get(cv, "building"), "levels": lv, "owner_type": ot,
                           "pms": _bare(_get(cv, "activate_production_methods") or [])})
            out.append((sk[2:], rk[len("region_state:"):], bl))
    return out


def invariants(p: Plan, cfg: Config, world: World) -> list[str]:
    errs: list[str] = []
    for u in p.units:
        r = world.res_for(u.key, u.tag)
        arable = sum(x.levels for x in u.placed if world.buildings[x.building].file in ARABLE_FILES)
        if arable > r.arable_land:
            errs.append(f"{u.key}/{u.tag}: {arable} arable levels exceed arable_land {r.arable_land}")
        for x in u.placed:
            b = world.buildings[x.building]
            if b.file in ARABLE_FILES and x.building not in r.arable:
                errs.append(f"{u.key}/{u.tag}: {x.building} is not an arable resource of the state")
            if b.file in RESOURCE_FILES and b.file not in ARABLE_FILES:
                cap = dict(r.capped).get(x.building)
                if cap is None or x.levels > cap:
                    errs.append(f"{u.key}/{u.tag}: {x.building} {x.levels} exceeds the capped resource {cap}")
            if b.city_type == "port" and not r.port:
                errs.append(f"{u.key}/{u.tag}: {x.building} in a state with no port hub")
        if u.pop and u.jobs > JOB_SHARE_CAP * u.pop:
            errs.append(f"{u.key}/{u.tag}: jobs {u.jobs} exceed {JOB_SHARE_CAP:.0%} of pops {u.pop}")
        if u.tag == UNO:
            errs.append(f"{u.key}: buildings for c:UNO")
    errs += _coverage_errors(p, world)
    return errs


def _coverage_errors(p: Plan, world: World) -> list[str]:
    """Port coverage (#10453), recomputed from the placed units: every piece that needs a port and has a host either
    has a port, or its tag cannot build one (tech gate), or the placement was tried and dropped and reported."""
    errs: list[str] = []
    port = world.buildings.get("building_port")
    by_tag: dict[str, list[Unit]] = {}
    for u in p.units:
        by_tag.setdefault(u.tag, []).append(u)
    for tag, units in sorted(by_tag.items()):
        by_key = {u.key: u for u in units}
        ts = world.tags.get(tag)
        gated = port is None or ts is None or building_gate(port, ts)
        for pc in port_pieces(tag, units, world):
            if not pc.needs or not pc.hosts:
                continue
            has = any(x.building == "building_port" for k in pc.states for x in by_key[k].placed)
            tried = any(b == "building_port" and why for k in pc.hosts for b, why in by_key[k].dropped)
            if not (has or gated or tried):
                errs.append(f"c:{tag}: the piece {', '.join(pc.states)} has a port site ({', '.join(pc.hosts)}) but no port and no reported drop")
    return errs


def check_texts(texts: dict[str, str], world: World) -> list[str]:
    """Ids and brace balance of the emitted text, plus (state, owner) pairs that history/states creates."""
    errs: list[str] = []
    for name, text in sorted(texts.items()):
        if text.count("{") != text.count("}"):
            errs.append(f"{name}: braces do not balance")
            continue
        try:
            rows = parse_emitted(text)
        except BuildingHistoryError as exc:
            errs.append(f"{name}: {exc}")
            continue
        for st, tag, bl in rows:
            if tag not in world.owners.get(st, []):
                errs.append(f"{name}: {st}/c:{tag} is not a (state, owner) pair history/states creates")
            for x in bl:
                if x["building"] not in world.buildings:
                    errs.append(f"{name}: unknown building {x['building']}")
                for m in x["pms"]:
                    if m not in world.pms:
                        errs.append(f"{name}: unknown production method {m}")
    return errs


# ---------------------------------------------------------------------------
# Review sheet
# ---------------------------------------------------------------------------

def _tech_rank(world: World, techs) -> tuple[int, str]:
    best = (-1, "")
    for t in techs:
        best = max(best, (world.eras.get(t, 0), t))
    return best


def markdown_report(cfg: Config, world: World, p: Plan) -> str:
    L: list[str] = []
    by_tag: dict[str, list[Unit]] = {}
    for u in p.units:
        by_tag.setdefault(u.tag, []).append(u)
    L += ["## Tech gate: most advanced building and production method per tag\n",
          "Techs come only from the `common/history/countries/` files; `none` = no technology needed. Ranked by the era of the "
          "unlocking tech, then name. *Techs relied on* is every distinct tech any emitted building or method of the tag needs.\n",
          "| Tag | Resolved | Most advanced building | Unlocked by | Most advanced method | Unlocked by | Techs relied on |",
          "|---|---|---|---|---|---|---|"]
    for tag in sorted(by_tag):
        ts = world.tags.get(tag)
        bb, bm = ("none", (-1, "")), ("none", (-1, ""))
        bt, mt = "none", "none"
        used: set[str] = set()
        for u in by_tag[tag]:
            for x in u.placed:
                b = world.buildings[x.building]
                used |= set(b.techs)
                rk = _tech_rank(world, b.techs)
                if bb[0] == "none" or rk > bb[1]:
                    bb, bt = (x.building, rk), ", ".join(b.techs) or "none"
                for m in x.pms:
                    used |= set(world.pms[m].techs)
                    mrk = _tech_rank(world, world.pms[m].techs)
                    if bm[0] == "none" or mrk > bm[1]:
                        bm, mt = (m, mrk), ", ".join(world.pms[m].techs) or "none"
        L.append(f"| {tag} | {'yes' if ts and ts.resolved else 'NO'} | {bb[0]} | {bt} | {bm[0]} | {mt} | {', '.join(sorted(used)) or 'none'} |")
    cats = sorted({c for c in CATEGORY_BY_FILE.values()})
    L += ["", "## Jobs vs. pops, and buildings emitted per tag by category (levels)\n",
          f"Hard cap: total jobs in a (state, owner) may not exceed {JOB_SHARE_CAP:.0%} of its pops; each archetype "
          f"sets its own `workforce_share` at or below that. The rest of the pops stay on subsistence.\n",
          "| Tag | Pops | Jobs share | Highest state share | Levels by category |", "|---|---|---|---|---|"]
    for tag in sorted(by_tag):
        us = by_tag[tag]
        pop, jobs = sum(u.pop for u in us), sum(u.jobs for u in us)
        hi = max((u.jobs / u.pop if u.pop else 0) for u in us)
        row = {c: 0 for c in cats}
        for u in us:
            for x in u.placed:
                row[world.buildings[x.building].category] += x.levels
        cs = ", ".join(f"{c} {n}" for c, n in row.items() if n) or "none"
        L.append(f"| {tag} | {pop:,} | {jobs / pop:.1%} | {hi:.1%} | {cs} |" if pop else f"| {tag} | 0 | - | - | {cs} |")
    L += ["", "## Overrides\n", "| State | Owner | Buildings | Source | Why |", "|---|---|---|---|---|"]
    for o in cfg.overrides:
        L.append(f"| {o['key']} | {o.get('owner', 'all')} | {', '.join(f'{b} x{v}' for b, v in o['buildings'].items())} | {o['source']} | {o['why']} |")
    L += ["", "## Blocked by resources (not emitted)\n", "| State | Building | Source | Why |", "|---|---|---|---|"]
    for o in cfg.blocked_res:
        L.append(f"| {o['key']} | {o['building']} | {o['source']} | {o['why']} |")
    L += ["", "## Blocked by technology (not emitted)\n", "| State | Tag | Building | Needs | Source | Why |", "|---|---|---|---|---|---|"]
    for o in cfg.blocked_tech:
        need = ", ".join(world.buildings[o["building"]].techs) or "(a production method)"
        L.append(f"| {o['key']} | {o['tag']} | {o['building']} | {o.get('needs', need)} | {o['source']} | {o['why']} |")
    L += ["", "## Warhammer concepts with no fitting building (gaps)\n"]
    L += [f"- **{g['concept']}**: {g['why']}" for g in cfg.gaps] or ["- none"]
    L += ["", "## Dropped or skipped\n"]
    agg: dict[str, dict[str, dict[str, int]]] = {}
    for u in p.units:
        for b, why in u.dropped:
            kind = ("tech gate" if why.startswith("tech gate") else "workforce share" if why.startswith("workforce")
                    else "resource" if "resource" in why or "capacity" in why else "other")
            if kind == "tech gate":
                need = why.split(" needs ")[-1] if " needs " in why else why
                b = f"{b} [{need}]"
            elif kind == "other":
                b = f"{b} ({why})"
            d = agg.setdefault(u.tag, {}).setdefault(kind, {})
            d[b] = d.get(b, 0) + 1
    for t in sorted(agg):
        parts = [f"{k}: " + ", ".join(f"{b} x{n}" for b, n in sorted(v.items())) for k, v in sorted(agg[t].items())]
        L.append(f"- **{t}** -- " + "; ".join(parts))
    if not agg:
        L.append("- none")
    L += ["", "## Port coverage (#10453)\n",
          "Each tag's land is split into pieces (states joined by passable-province contact). A piece needs a port when the tag has "
          "more than one piece or the piece is off the largest landmass; it gets one level of `building_port` in its best host "
          "(a state with a port hub whose hub province the tag holds; capital, then most pops), unless the profile already put a "
          "port there. *tech-dropped*: the tag lacks the port's technology. *landlocked*: no host (no port hub, or the hub province "
          "belongs to another owner of a split state).\n",
          "| Tag | Piece | Outcome | Port in |", "|---|---|---|---|"]
    cov = [pc for pc in p.coverage if pc.outcome not in ("", "not needed")]
    for pc in sorted(cov, key=lambda c: (c.outcome, c.tag, c.states)):
        L.append(f"| {pc.tag} | {', '.join(pc.states)} | {pc.outcome} | {pc.state or ', '.join(pc.hosts[:1]) or '-'} |")
    if not cov:
        L.append("| - | - | none | - |")
    counts: dict[str, int] = {}
    for pc in cov:
        counts[pc.outcome] = counts.get(pc.outcome, 0) + 1
    L += ["", "Totals: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none")]
    L += ["", "## Idle workers at start (#11821)\n",
          f"Estimate per (state, owner): idle = max({WORKING_ADULT_RATIO} x pops - jobs - subsistence jobs per level x "
          f"unworked arable levels, 0); jobs include the owner buildings, the subsistence jobs come from the state's "
          f"subsistence building's methods, the arable land is the owner's share. Over {p.idle_target:.0%} of the workforce, a "
          f"holding gets the top-up (its archetype's `topup` order, else `topup_default`) from its own unused capped "
          f"resources, unless `accepted_idle` names it. *Held back by the caps* are the levels the vanilla parity caps "
          f"(#12166) took from the holding, per type (the trim table below). Sorted by idle share before the top-up.\n",
          "| State | Owner | Pops | Workforce | Idle before | Idle after | Top-up levels | Held back by the caps | Over target because |",
          "|---|---|---|---|---|---|---|---|---|"]
    for u in sorted(p.units, key=lambda u: (-(u.idle_before / u.workforce if u.workforce else 0), u.key, u.tag)):
        if not u.workforce:
            continue
        add = ", ".join(f"{b.removeprefix('building_')} {n}" for b, n in u.topup) or "-"
        cut = ", ".join(f"{b.removeprefix('building_')} {n}" for b, n in _cut_by_type(u).items()) or "-"
        why = "accepted (`accepted_idle`)" if u.accepted else (u.topup_short or "-")
        L.append(f"| {u.key} | {u.tag} | {u.pop:,} | {u.workforce:,.0f} | {u.idle_before / u.workforce:.1%} | "
                 f"{u.idle_after / u.workforce:.1%} | {add} | {cut} | {why} |")
    L += ["", "## Vanilla parity per type (#12166)\n",
          f"Each type's starting levels stay at or under vanilla's world total (*Vanilla total*), and no (state, owner) "
          f"holding starts above vanilla's largest holding of it (*Largest*), both measured from the install into "
          f"`{PARITY_FILE}` by `mapgen/measure_vanilla_buildings.py`. *Fixed*: the canon overrides (never cut). "
          f"*Structural*: port coverage and the small-state minimum (funded first). *Wanted*: what the profiles and the "
          f"top-up asked for under the holding cap alone. Rules in `mapgen/config/building_history/README.md`.\n",
          "| Type | Vanilla total | Largest | Fixed | Structural | Wanted | Placed | Holdings trimmed |",
          "|---|---|---|---|---|---|---|---|"]
    for r in p.parity:
        L.append(f"| {r.building} | {r.total:,} | {r.largest} | {r.fixed:,} | {r.struct:,} | {r.wanted:,} | {r.placed:,} | "
                 f"{r.holdings_cut} |")
    L += ["", "### Trimmed by the caps\n",
          "Per holding and type: the levels the holding cap clamped in the first pass (*holding*) and the levels the "
          "world cap took between the two passes (*world*).\n",
          "| State | Owner | Building | Placed | Held back (holding cap) | Held back (world cap) |", "|---|---|---|---|---|---|"]
    trims = [(u, b) for u in p.units for b in _cut_by_type(u)]
    for u, b in sorted(trims, key=lambda t: (t[1], t[0].key, t[0].tag)):
        placed = sum(x.levels for x in u.placed if x.building == b)
        L.append(f"| {u.key} | {u.tag} | {b} | {placed} | {u.cap_cut.get((b, 'holding'), 0)} | {u.cap_cut.get((b, 'world'), 0)} |")
    if not trims:
        L.append("| - | - | none | - | - | - |")
    L += ["", "## Production-method mix (#14384)\n",
          f"Starting methods copy vanilla's mix per group among the methods each owner may use (`{MIX_FILE}`, measured "
          f"by `mapgen/measure_vanilla_buildings.py`). *Stratum*: the vanilla list of permitted methods the bucket copies "
          f"(*best* for a `best_permitted_groups` group, which takes the last permitted method). *Vanilla*: vanilla's "
          f"blocks per method in that stratum. *Expected*: the quotas over the bucket's entries. *Exempt*: entries a "
          f"`pm_mix_exempt` archetype keeps on today's pick. *Refused*: entries that kept today's pick because a check "
          f"failed. *Stepped back*: picks the supply guard returned (supply under {GUARD_RATIO:.0%} of demand). Rules in "
          f"`mapgen/config/building_history/README.md`.\n",
          "| Group | Stratum | Vanilla | Entries | Expected | Placed | Exempt | Refused | Stepped back |",
          "|---|---|---|---|---|---|---|---|---|"]

    def fmt(d: dict) -> str:
        return ", ".join(f"{k.removeprefix('pm_')} {v}" for k, v in sorted(d.items()) if v) or "-"
    for r in p.mix:
        st = ", ".join(m.removeprefix("pm_") for m in r.stratum) or "best"
        L.append(f"| {r.group} | {st} | {fmt(r.vanilla)} | {r.entries} | {fmt(r.expected)} | {fmt(r.placed)} | "
                 f"{r.exempt or '-'} | {fmt(r.refused)} | {fmt(r.stepped_back)} |")
    if not p.mix:
        L.append("| none | - | - | - | - | - | - | - | - |")
    L += ["", "### Goods from history buildings, before and after the mix\n",
          "Every good whose demand the mix moved, at full staffing (`workforce_scaled` goods of the methods x levels; pops, "
          "construction and trade are not counted, so this is a proxy, not a market). *Guard*: the step-backs it caused.\n",
          "| Good | Supply before | Demand before | Supply after | Demand after | Guard |", "|---|---|---|---|---|---|"]
    for good, s0, d0, s1, d1 in p.goods:
        L.append(f"| {good} | {s0:,.0f} | {d0:,.0f} | {s1:,.0f} | {d1:,.0f} | {p.guard.get(good, 0) or '-'} |")
    if not p.goods:
        L.append("| none | - | - | - | - | - |")
    L += ["", "### Choices no vanilla stratum covers (kept on today's pick)\n", "| Group | Permitted | Entries |",
          "|---|---|---|"]
    L += [f"| {g} | {', '.join(m.removeprefix('pm_') for m in perm)} | {n} |" for (g, perm), n in p.mix_unmatched.items()] \
        or ["| none | - | - |"]
    L += ["", idle_summary(p), mix_summary(p)]
    L += ["", "**Warnings:**", ""] + ([f"- {w}" for w in p.warnings] or ["- none"])
    return "\n".join(L) + "\n"


def summary(p: Plan, world: World) -> str:
    n = sum(len(u.placed) for u in p.units)
    dropped = sum(len(u.dropped) for u in p.units)
    unresolved = sorted(t for t in {u.tag for u in p.units} if not (world.tags.get(t) and world.tags[t].resolved))
    s = f"{n} buildings in {sum(1 for u in p.units if u.placed)} region_states, {dropped} drops"
    if unresolved:
        s += f"; UNRESOLVED tech sets (tech-free only): {', '.join(unresolved)}"
    return s + "\n" + idle_summary(p) + "\n" + mix_summary(p)


def mix_summary(p: Plan) -> str:
    """The method mix line (#14384): slots off today's pick, exempt and refused entries, guard step-backs."""
    slots = sum(r.entries for r in p.mix)
    exempt = sum(r.exempt for r in p.mix)
    refused = sum(sum(r.refused.values()) for r in p.mix)
    guard = ", ".join(f"{g} {n}" for g, n in p.guard.items()) or "none"
    return (f"method mix (#14384): {slots} choice slots in {len(p.mix)} buckets, {p.mix_changed} changed from "
            f"default-first; "
            f"exempt {exempt}, refused {refused}; supply-guard step-backs: {guard}; "
            f"{sum(p.mix_unmatched.values())} slots with no vanilla stratum")


def idle_summary(p: Plan) -> str:
    """The idle estimate's world line (#11821): idle share before and after the top-up, holdings over the target."""
    wf = sum(u.workforce for u in p.units) or 1.0
    before, after = sum(u.idle_before for u in p.units), sum(u.idle_after for u in p.units)
    over_b = sum(1 for u in p.units if u.idle_before > p.idle_target * u.workforce)
    over_a = [u for u in p.units if u.idle_after > p.idle_target * u.workforce]
    acc = sum(1 for u in over_a if u.accepted)
    lv = sum(n for u in p.units for _, n in u.topup)
    s = (f"idle estimate (#11821): {after:,.0f} of {wf:,.0f} working adults idle ({after / wf:.1%}; {before / wf:.1%} "
         f"before the top-up); holdings over {p.idle_target:.0%}: {over_b} -> {len(over_a)} ({acc} accepted); "
         f"top-up {lv} levels in {sum(1 for u in p.units if u.topup)} holdings")
    return s + "\n" + parity_summary(p)


def _cut_by_type(u: Unit) -> dict[str, int]:
    out: dict[str, int] = {}
    for (b, _), n in sorted(u.cap_cut.items()):
        out[b] = out.get(b, 0) + n
    return out


def parity_summary(p: Plan) -> str:
    """The vanilla parity line (#12166): how many emitted types sit at their world total and what the caps held back."""
    world = sum(n for u in p.units for (_, c), n in u.cap_cut.items() if c == "world")
    hold = sum(n for u in p.units for (_, c), n in u.cap_cut.items() if c == "holding")
    at = [r for r in p.parity if r.placed >= r.total]
    trimmed = ", ".join(f"{r.building.removeprefix('building_')} {r.fixed + r.struct + r.wanted}->{r.placed}/{r.total}"
                        for r in p.parity if r.fixed + r.struct + r.wanted > r.placed)
    return (f"vanilla parity (#12166): {len(at)} of {len(p.parity)} emitted types at vanilla's world total; the caps held "
            f"back {world + hold:,} levels (world cap {world:,}, holding cap {hold:,}) in "
            f"{sum(1 for u in p.units if u.cap_cut)} holdings" + (f"; asked->placed/total: {trimmed}" if trimmed else ""))
