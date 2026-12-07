"""Starting pops as game script: ``common/history/pops/NN_*.txt`` and
``common/history/population/NN_*.txt``.

Hand-authored inputs (``mapgen/config/pop_history/``) say how many people each
start tag has (``calibration.json``), how that total spreads over the tag's
states (``distribution.json`` + the derived ``state_weights.json``), which
cultures and faiths live in each state (``state_overrides.json``) and how rich /
literate each country starts (``population.json``). This module turns them into
the vanilla history shape::

    POPS = {
    	s:STATE_X = {
    		region_state:TAG = {
    			create_pop = { culture = <cu> size = <n> }
    			create_pop = { culture = <cu> religion = <rel> size = <n> }
    			create_pop = { pop_type = <pt> culture = <cu> size = <n> }
    		}
    	}
    }
    POPULATION = {
    	c:TAG ?= {
    		effect_starting_pop_wealth_<level> = yes
    		effect_starting_pop_literacy_<level> = yes
    	}
    }

Rules
-----
* The (state, owner) pairs come from the emitted ``common/history/states`` files,
  never from the ownership JSON, so a pair is only written when the game will
  actually have that ``region_state``. Owners the ownership map names but that
  have no country definition are reported as skipped.
* Every integer is exact: a tag's calibration total is split over its states by
  largest remainder (weights are integers / :class:`~fractions.Fraction`), each
  state's allotment over its mix likewise. ``emitted + skipped + dropped ==
  allotment`` for every state, and the allotments of a tag sum to its total.
* The default mix of a (state, owner) is the state's homelands
  (``common/history/states`` ``add_homeland``), the owner's primary cultures
  counting double; a state with no homelands falls back to the owner's primary
  cultures. **Split states (#12075):** in a state with two or more non-``UNO``
  owners, each owner's homeland base drops the cultures that are a co-owner's
  primary culture and not its own, so one owner's founding people never fill
  another's slice; if nothing is left the slice falls back to the owner's primary
  cultures. The rule covers the base of an ``add`` row too; a ``replace`` row and a
  ``tags`` mix are taken as written, and ``UNO`` is never a co-owner. Real mixing
  across the split is authored with an override row.
* A culture, religion or pop type that does not resolve in this mod is skipped
  and reported (never emitted); ``slaves`` is emitted only where the owner's
  slavery law (``mapgen/config/country_history``) allows it and that data is
  present. A pop under ``min_pop_size`` is dropped and reported.
* ``state_overrides.json`` ``religion_splits`` move a percent of one culture's
  default-faith people in a tag to another religion. The split runs after the
  per-entry rounding, inside each already-rounded entry (largest remainder), so
  every other culture's pops are untouched and the culture's per-unit total is
  preserved. Undefined ids, a tag with no definition, a religion equal to the
  culture's default and shares over 100 are hard errors; a rule that finds no
  people, and a tag holding a ruled culture with no rule of its own, are warnings.
  A row is keyed by exactly one of ``tags`` (every state the tag owns) or ``states``
  (a list of ``{key, anchor}``: that state, whoever owns it); both or neither is a
  hard error. A state rule is checked like a state override (key exists, anchor
  still matches, so a renamed or re-cut state refuses), covers every owner of the
  state, and shares its error rules with tag rules. A (state, owner) unit that has a
  state rule and a tag rule on the same culture is a hard error, so no rule silently
  wins. The "no rule" warning counts only units with a rule of neither kind.
* ``state_overrides.json`` ``barracks_staff`` (#8465) staffs the day-1 barracks of the listed tags from one
  typed row: for each (state, tag) that fields battalions in the emitted
  ``common/history/military_formations`` (read back with the military generator's parser), battalions x the
  unit type's ``max_manpower`` (``common/combat_unit_types``) is the workforce, split by the row's production
  method's ``profession_ratio`` (``common/production_methods``) into officers and soldiers by largest
  remainder, and each part is divided by the pop type's ``working_adult_ratio`` or else NPops
  ``WORKING_ADULT_RATIO_BASE`` (the mod's ``common/defines``, else vanilla's) and rounded up. Those people move
  out of the ``from`` row (culture + pop type, default faith) into ``officers`` and ``soldiers`` pops of the
  same culture, after the merge and before the drop pass, so no total and no culture share moves. Staff of
  another culture, an unknown id and a ``from`` row too small are hard errors; with no military history yet
  the carve is skipped with a warning. Building and military history read only pop totals per (state,
  owner), so the second pop pass the pipeline runs after ``generate_military_history.py`` is a fixed point.
* ``UNO`` (the owner of unowned and out-of-scope land, #6391) is not a start nation
  and has no calibration total. Each (state, ``UNO``) pair instead gets one fixed
  pop, ``calibration.json`` ``unclaimed_pop`` (``culture``, ``size``; #6395), so no
  owned state starts empty; it gets a ``POPULATION`` entry like any owner. These
  people are reported on their own line, outside the calibrated tag totals, and a
  culture that does not resolve or a size under ``min_pop_size`` is a hard error.
* Output is sorted (state key, owner tag, size descending) and byte-stable.

Pure and deterministic: no clock, no randomness, no filesystem beyond the paths
handed in (the optional ``refresh_weights`` reads the province bitmap and arable
heatmap and needs numpy/Pillow).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import state_history as sh

HEADER_POPS = ("# GENERATED by mapgen/generate_pop_history.py from mapgen/config/pop_history/*.json"
               " - never hand-edit; edit the JSON inputs and regenerate.\n")
HEADER_POPULATION = HEADER_POPS

WEALTH_LEVELS = ("very_high", "high", "medium", "low")
LITERACY_LEVELS = ("very_high", "high", "middling", "low", "very_low", "baseline")
CONFIDENCES = ("high", "medium", "low")
from .country_config import SLAVERY_BANNED, load_resolved, slavery_law  # noqa: E402  (re-exported)


class PopHistoryError(ValueError):
    """An input that cannot be used as given (always a hard error)."""


# ---------------------------------------------------------------------------
# Exact arithmetic
# ---------------------------------------------------------------------------

def frac(value, where: str) -> Fraction:
    """A JSON number or numeric string as an exact Fraction (never via float
    arithmetic: ``0.1`` becomes 1/10)."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise PopHistoryError(f"{where}: expected a number, got {value!r}")
    try:
        return Fraction(str(value))
    except (ValueError, ZeroDivisionError):
        raise PopHistoryError(f"{where}: {value!r} is not a number") from None


def largest_remainder(total: int, weights: list[Fraction]) -> list[int]:
    """Split integer ``total`` proportionally to ``weights``: floor quotas, then
    the leftover units go to the largest fractional remainders, ties to the
    lower index. Always sums to ``total`` exactly."""
    if total < 0:
        raise PopHistoryError(f"cannot split a negative total {total}")
    s = sum(weights, Fraction(0))
    if s <= 0:
        raise PopHistoryError("cannot split over weights that sum to 0")
    quotas = [Fraction(total) * w / s for w in weights]
    out = [int(q) for q in quotas]  # floor: quotas are non-negative
    left = total - sum(out)
    order = sorted(range(len(weights)), key=lambda i: (-(quotas[i] - out[i]), i))
    for i in order[:left]:
        out[i] += 1
    return out


# ---------------------------------------------------------------------------
# Script parsing (country definitions, cultures, religions, pop types)
# ---------------------------------------------------------------------------

def top_level_blocks(text: str) -> list[tuple[str, str]]:
    """``[(name, body)]`` for every top-level ``name = { ... }`` of a script file."""
    text = sh._strip_comments(text.lstrip("﻿"))
    out = []
    i = 0
    pat = re.compile(r"(?m)^([A-Za-z_][\w.]*)\s*=\s*\{")
    while True:
        m = pat.search(text, i)
        if not m:
            return out
        open_idx = text.index("{", m.end() - 1)
        close_idx = sh._match_brace(text, open_idx)
        out.append((m.group(1), text[open_idx + 1:close_idx]))
        i = close_idx + 1


@dataclass(frozen=True)
class Country:
    tag: str
    stem: str                 # NN_<region> of its country_definitions file
    cultures: tuple[str, ...]


def load_countries(country_defs_dir: Path) -> dict[str, Country]:
    out: dict[str, Country] = {}
    for path in sorted(Path(country_defs_dir).glob("*.txt")):
        for name, body in top_level_blocks(path.read_text(encoding="utf-8-sig")):
            if not re.fullmatch(r"[A-Z][A-Z0-9]{2}", name) or sh._DYNAMIC.search(body):
                continue
            m = re.search(r"\bcultures\s*=\s*\{([^}]*)\}", body)
            out[name] = Country(name, path.stem, tuple(m.group(1).split()) if m else ())
    return out


def load_cultures(cultures_dir: Path) -> dict[str, str | None]:
    """``{culture id: default religion id}`` over ``common/cultures/*.txt``."""
    out: dict[str, str | None] = {}
    for path in sorted(Path(cultures_dir).glob("*.txt")):
        for name, body in top_level_blocks(path.read_text(encoding="utf-8-sig")):
            m = re.search(r"(?m)^\s*religion\s*=\s*(\w+)", body)
            out[name] = m.group(1) if m else None
    return out


def load_ids(path_or_dir: Path) -> set[str]:
    """Top-level ids of one script file, or of every ``*.txt`` in a folder."""
    p = Path(path_or_dir)
    files = sorted(p.glob("*.txt")) if p.is_dir() else [p]
    return {n for f in files for n, _ in top_level_blocks(f.read_text(encoding="utf-8-sig"))}


def load_slavery(country_history_dir: Path | None) -> dict[str, str] | None:
    """``{tag: slavery law}`` from ``mapgen/config/country_history/*.json`` (baseline
    <- profile <- tag, via ``country_config``), or ``None`` when that data is not in the tree."""
    resolved = load_resolved(country_history_dir)
    if resolved is None:
        return None
    return {tag: slavery_law(resolved, tag) for tag in resolved}


# --- the barracks carve's inputs (#8465) --------------------------------------

_NUM = r"(-?\d+(?:\.\d+)?)"


def load_manpower(unit_types_dir: Path) -> dict[str, int]:
    """``{combat unit type: max_manpower}`` over ``common/combat_unit_types/*.txt``."""
    out: dict[str, int] = {}
    for path in sorted(Path(unit_types_dir).glob("*.txt")):
        for name, body in top_level_blocks(path.read_text(encoding="utf-8-sig")):
            m = re.search(r"(?m)^\s*max_manpower\s*=\s*(\d+)", body)
            if m:
                out[name] = int(m.group(1))
    return out


def load_profession_ratios(pm_dir: Path) -> dict[str, dict[str, int]]:
    """``{production method: {pop type: share}}`` for every method with a ``profession_ratio`` block."""
    out: dict[str, dict[str, int]] = {}
    for path in sorted(Path(pm_dir).glob("*.txt")):
        for name, body in top_level_blocks(path.read_text(encoding="utf-8-sig")):
            m = re.search(r"\bprofession_ratio\s*=\s*\{([^}]*)\}", body)
            if m:
                out[name] = {k: int(v) for k, v in re.findall(r"(\w+)\s*=\s*(\d+)", m.group(1))}
    return out


def load_define(files: list[Path], name: str) -> Fraction | None:
    """The first ``name = <number>`` in ``files`` (in order; missing files skipped), or None."""
    pat = re.compile(rf"(?m)^\s*{re.escape(name)}\s*=\s*{_NUM}")
    for f in files:
        if Path(f).is_file():
            m = pat.search(sh._strip_comments(Path(f).read_text(encoding="utf-8-sig")))
            if m:
                return Fraction(m.group(1))
    return None


def load_pop_type_adult_ratios(pop_types_dir: Path) -> dict[str, Fraction]:
    """``{pop type: working_adult_ratio}`` for the pop types that override the define."""
    out: dict[str, Fraction] = {}
    for path in sorted(Path(pop_types_dir).glob("*.txt")):
        for name, body in top_level_blocks(path.read_text(encoding="utf-8-sig")):
            m = re.search(rf"(?m)^\s*working_adult_ratio\s*=\s*{_NUM}", body)
            if m:
                out[name] = Fraction(m.group(1))
    return out


def load_battalions(formations_dir: Path) -> dict[tuple[str, str], dict[str, int]] | None:
    """``{(state, tag): {unit type: battalions}}`` from the emitted ``common/history/military_formations``,
    parsed by the military generator's own reader; ``None`` when no such file exists yet."""
    files = sorted(Path(formations_dir).glob("*.txt")) if Path(formations_dir).is_dir() else []
    if not files:
        return None
    from . import military_history as mh   # deferred: only the carve needs it
    out: dict[tuple[str, str], dict[str, int]] = {}
    for f in files:
        for tag, _kind, _hq, items, *_name_scope in mh.parse_emitted(f.read_text(encoding="utf-8-sig")):
            for kind, uid, count, state in items:
                if kind != "unit":
                    continue
                cell = out.setdefault((state.removeprefix("s:"), tag), {})
                t = uid.removeprefix("unit_type:")
                cell[t] = cell.get(t, 0) + count
    return out


def _carve_barracks(u: "Unit", merged: dict, row: dict, world: "World", carved: list) -> None:
    """Move one (state, owner)'s day-1 barracks garrison out of the ``from`` row into officers and soldiers of
    the same culture (#8465). ``merged`` is the unit's ``{(culture, religion, pop_type): Pop}``; totals and
    culture shares never move."""
    cells = (world.battalions or {}).get((u.key, u.tag))
    if not cells:
        return
    where = f"state_overrides.json barracks_staff c:{u.tag} {u.key}"
    workforce = 0
    for t, n in sorted(cells.items()):
        if t not in world.manpower:
            raise PopHistoryError(f"{where}: unit type {t} has no max_manpower in common/combat_unit_types")
        workforce += n * world.manpower[t]
    ratio = world.pm_ratios.get(row["pm"])
    if ratio is None or not ratio.get("soldiers") or not ratio.get("officers"):
        raise PopHistoryError(f"{where}: production method {row['pm']} has no soldiers/officers profession_ratio "
                              "in common/production_methods")
    if world.adult_ratio is None:
        raise PopHistoryError(f"{where}: no NPops WORKING_ADULT_RATIO_BASE in the mod's or vanilla's common/defines")
    wf_soldiers, wf_officers = largest_remainder(workforce, [Fraction(ratio["soldiers"]), Fraction(ratio["officers"])])

    def people(wf: int, pt: str) -> int:   # workforce -> pops (dependents included), rounded up to staff fully
        r = world.pop_type_adult_ratio.get(pt, world.adult_ratio)
        q = Fraction(wf) / r
        return q.numerator // q.denominator + (1 if q.denominator != 1 else 0)

    n_off, n_sol = people(wf_officers, "officers"), people(wf_soldiers, "soldiers")
    from_pt = row["from"].get("pop_type")   # None = the culture's untyped row (#8465: peasants cannot be unemployed)
    src_key = (row["from"]["culture"], None, from_pt)
    src = merged.get(src_key)
    have = src.size if src else 0
    if have < n_off + n_sol:
        raise PopHistoryError(f"{where}: {sum(cells.values())} battalion(s) need {n_off + n_sol:,} "
                              f"{row['from']['culture']} people ({n_off:,} officers, {n_sol:,} soldiers) but the "
                              f"{from_pt or 'untyped'} row holds {have:,}")
    src.size -= n_off + n_sol
    for pt, n in (("officers", n_off), ("soldiers", n_sol)):
        k = (row["officers"] if pt == "officers" else row["soldiers"][0], None, pt)
        if k in merged:
            merged[k].size += n
        else:
            merged[k] = Pop(k[0], n, None, pt)
    carved.append((u.key, u.tag, sum(cells.values()), n_off, n_sol))


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

@dataclass
class Config:
    scale: int
    min_pop: int
    totals: dict[str, int]                 # tag -> game total
    calib: dict[str, dict]                 # tag -> {canon, source, why, confidence}
    floor_permille: int
    city_boost: Fraction
    canon_city_boost: Fraction
    dist_overrides: list[dict]
    tag_mixes: dict[str, list[dict]]
    state_mixes: list[dict]
    population: dict[str, dict]            # tag -> {wealth, literacy, source, why}
    weights: dict[str, dict]               # state key -> {area_px, arable_milli, cities, canon_cities}
    unclaimed: dict | None = None          # calibration.json unclaimed_pop: {culture, size, source, why}
    # (tag, culture) -> [{religion, share (Fraction, percent of the culture's people), source, why}]
    religion_splits: dict[tuple[str, str], list[dict]] = field(default_factory=dict)
    # (state key, culture) -> the same rule dicts plus the state's naming ``anchor``; the rule covers
    # every owner of the state
    state_religion_splits: dict[tuple[str, str], list[dict]] = field(default_factory=dict)
    # state_overrides.json barracks_staff rows (#8465): {tags, pm, officers, soldiers, from {culture[, pop_type]}, source, why}
    barracks_staff: list[dict] = field(default_factory=list)


def _need(d: dict, keys: tuple[str, ...], where: str) -> None:
    for k in keys:
        if k not in d or d[k] in ("", None):
            raise PopHistoryError(f"{where}: missing '{k}'")


def _expand_groups(doc: dict, fields: tuple[str, ...], where: str) -> dict[str, dict]:
    """Merge a ``tags`` object and a ``groups`` list into ``{tag: entry}``."""
    out: dict[str, dict] = {}

    def put(tag: str, entry: dict) -> None:
        if tag in out:
            raise PopHistoryError(f"{where}: tag {tag} listed twice")
        out[tag] = entry

    for tag, e in doc.get("tags", {}).items():
        _need(e, fields, f"{where} {tag}")
        put(tag, e)
    for n, g in enumerate(doc.get("groups", [])):
        _need(g, fields + ("tags",), f"{where} group {n}")
        for tag in g["tags"]:
            put(tag, g)
    return out


def load_config(config_dir: Path) -> Config:
    d = Path(config_dir)

    def rd(name: str) -> dict:
        p = d / name
        if not p.exists():
            raise PopHistoryError(f"missing {p}")
        return json.loads(p.read_text(encoding="utf-8"))

    cal = rd("calibration.json")
    scale = cal.get("scale_factor")
    if not isinstance(scale, int) or scale < 1:
        raise PopHistoryError("calibration.json: scale_factor must be a positive integer")
    min_pop = cal.get("min_pop_size")
    if not isinstance(min_pop, int) or min_pop < 1:
        raise PopHistoryError("calibration.json: min_pop_size must be a positive integer")
    calib = _expand_groups(cal, ("canon", "source", "why", "confidence"), "calibration.json")
    totals = {}
    for tag, e in calib.items():
        if not isinstance(e["canon"], int) or e["canon"] < 0:
            raise PopHistoryError(f"calibration.json {tag}: canon must be a non-negative integer")
        if e["confidence"] not in CONFIDENCES:
            raise PopHistoryError(f"calibration.json {tag}: confidence must be one of {CONFIDENCES}")
        totals[tag] = e["canon"] * scale
    if sh.UNO_TAG in calib:
        raise PopHistoryError(f"calibration.json: c:{sh.UNO_TAG} takes no calibration total; "
                              "its per-state pop is 'unclaimed_pop'")
    unclaimed = cal.get("unclaimed_pop")
    if unclaimed is not None:
        _need(unclaimed, ("culture", "size", "source", "why"), "calibration.json unclaimed_pop")
        if not isinstance(unclaimed["size"], int) or isinstance(unclaimed["size"], bool) or unclaimed["size"] < min_pop:
            raise PopHistoryError(f"calibration.json unclaimed_pop: size must be an integer >= min_pop_size ({min_pop})")

    dist = rd("distribution.json")
    ovr = dist.get("overrides", [])
    for n, o in enumerate(ovr):
        _need(o, ("key", "anchor", "source", "why"), f"distribution.json override {n}")
        if ("multiplier" in o) == ("share" in o):
            raise PopHistoryError(f"distribution.json {o['key']}: give exactly one of 'multiplier' or 'share'")

    so = rd("state_overrides.json")
    tag_mixes = {}
    for tag, e in so.get("tags", {}).items():
        _need(e, ("mix",), f"state_overrides.json tags.{tag}")
        tag_mixes[tag] = e["mix"]
    states = so.get("states", [])
    for n, e in enumerate(states):
        _need(e, ("key", "anchor", "mode", "mix"), f"state_overrides.json state {n}")
        if e["mode"] not in ("add", "replace"):
            raise PopHistoryError(f"state_overrides.json {e['key']}: mode must be 'add' or 'replace'")

    splits: dict[tuple[str, str], list[dict]] = {}
    state_splits: dict[tuple[str, str], list[dict]] = {}
    seen_splits: set[tuple[str, str, str]] = set()
    seen_state_splits: set[tuple[str, str, str]] = set()
    for n, r in enumerate(so.get("religion_splits", [])):
        where = f"state_overrides.json religion_splits {n}"
        _need(r, ("culture", "religion", "share", "source", "why"), where)
        if ("tags" in r) == ("states" in r):
            raise PopHistoryError(f"{where}: give exactly one of 'tags' or 'states'")
        s = frac(r["share"], f"{where} share")
        if not 0 < s <= 100:
            raise PopHistoryError(f"{where}: share {r['share']} must be above 0 and at most 100")
        if "tags" in r:
            if not isinstance(r["tags"], list) or not r["tags"]:
                raise PopHistoryError(f"{where}: 'tags' must be a non-empty list")
            for tag in r["tags"]:
                k = (tag, r["culture"], r["religion"])
                if k in seen_splits:
                    raise PopHistoryError(f"{where}: c:{tag} {r['culture']} -> {r['religion']} listed twice")
                seen_splits.add(k)
                splits.setdefault((tag, r["culture"]), []).append(
                    {"religion": r["religion"], "share": s, "source": r["source"], "why": r["why"]})
            continue
        if not isinstance(r["states"], list) or not r["states"]:
            raise PopHistoryError(f"{where}: 'states' must be a non-empty list of {{key, anchor}}")
        for m, st in enumerate(r["states"]):
            _need(st, ("key", "anchor"), f"{where} state {m}")
            k = (st["key"], r["culture"], r["religion"])
            if k in seen_state_splits:
                raise PopHistoryError(f"{where}: {st['key']} {r['culture']} -> {r['religion']} listed twice")
            seen_state_splits.add(k)
            state_splits.setdefault((st["key"], r["culture"]), []).append(
                {"religion": r["religion"], "share": s, "source": r["source"], "why": r["why"],
                 "anchor": list(st["anchor"])})
    for (tag, cu), rules in splits.items():
        total = sum((x["share"] for x in rules), Fraction(0))
        if total > 100:
            raise PopHistoryError(f"state_overrides.json religion_splits: c:{tag} {cu} shares sum to "
                                  f"{float(total)}, over 100")
    for (key, cu), rules in state_splits.items():
        total = sum((x["share"] for x in rules), Fraction(0))
        if total > 100:
            raise PopHistoryError(f"state_overrides.json religion_splits: {key} {cu} shares sum to "
                                  f"{float(total)}, over 100")

    staff = so.get("barracks_staff", [])
    staffed: set[str] = set()
    for n, r in enumerate(staff):
        where = f"state_overrides.json barracks_staff {n}"
        _need(r, ("tags", "pm", "officers", "soldiers", "from", "source", "why"), where)
        if not isinstance(r["tags"], list) or not r["tags"]:
            raise PopHistoryError(f"{where}: 'tags' must be a non-empty list")
        for tag in r["tags"]:
            if tag in staffed:
                raise PopHistoryError(f"{where}: c:{tag} is listed in two barracks_staff rows")
            staffed.add(tag)
        if not isinstance(r["soldiers"], list) or not r["soldiers"] or len(set(r["soldiers"])) != len(r["soldiers"]):
            raise PopHistoryError(f"{where}: 'soldiers' must be a non-empty list of distinct cultures")
        if not isinstance(r["from"], dict):
            raise PopHistoryError(f"{where}: 'from' must be {{culture[, pop_type]}}")
        _need(r["from"], ("culture",), f"{where} from")   # pop_type optional: absent = the untyped row
        # the carve moves people between jobs, never between cultures: every staff pop is the from row's culture
        cu = r["from"]["culture"]
        if r["officers"] != cu or any(s != cu for s in r["soldiers"]):
            raise PopHistoryError(f"{where}: officers and soldiers must be of the from row's culture '{cu}' "
                                  "(the carve never moves people between cultures)")

    pop = _expand_groups(rd("population.json"), ("wealth", "literacy", "source", "why"), "population.json")
    for tag, e in pop.items():
        if e["wealth"] not in WEALTH_LEVELS:
            raise PopHistoryError(f"population.json {tag}: wealth '{e['wealth']}' not in {WEALTH_LEVELS}")
        if e["literacy"] not in LITERACY_LEVELS:
            raise PopHistoryError(f"population.json {tag}: literacy '{e['literacy']}' not in {LITERACY_LEVELS}")

    w = rd("state_weights.json")
    return Config(
        scale=scale, min_pop=min_pop, totals=totals, calib=calib,
        floor_permille=int(dist.get("floor_permille", 50)),
        city_boost=frac(dist.get("city_boost", "0"), "distribution.json city_boost"),
        canon_city_boost=frac(dist.get("canon_city_boost", "0"), "distribution.json canon_city_boost"),
        dist_overrides=ovr, tag_mixes=tag_mixes, state_mixes=states, population=pop,
        weights=w.get("states", {}), unclaimed=unclaimed, religion_splits=splits,
        state_religion_splits=state_splits, barracks_staff=staff,
    )


@dataclass
class World:
    """Everything read from the mod tree, so the fixture can point it elsewhere."""
    states_by_file: dict[str, list]            # map_data/state_regions
    ownership: dict                            # state_ownership.json
    history: dict[str, list]                   # state-history file -> parse_history_text()
    countries: dict[str, Country]
    cultures: dict[str, str | None]
    religions: set[str]
    pop_types: set[str]
    slavery: dict[str, str] | None             # None: country_history data absent
    homelands: dict[str, list[str]] = field(default_factory=dict)   # state key -> add_homeland culture ids
    # the barracks carve's inputs (#8465): (state, tag) -> {unit type: battalions} from the emitted
    # common/history/military_formations (None: no such files yet), max_manpower per unit type
    # (common/combat_unit_types), profession_ratio per production method (common/production_methods),
    # NPops WORKING_ADULT_RATIO_BASE (mod defines, else vanilla's) and each pop type's own working_adult_ratio
    battalions: dict[tuple[str, str], dict[str, int]] | None = None
    manpower: dict[str, int] = field(default_factory=dict)
    pm_ratios: dict[str, dict[str, int]] = field(default_factory=dict)
    adult_ratio: Fraction | None = None
    pop_type_adult_ratio: dict[str, Fraction] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------

@dataclass
class Pop:
    culture: str
    size: int
    religion: str | None = None
    pop_type: str | None = None


@dataclass
class Unit:
    """One (state, owner) pair the game creates."""
    key: str
    tag: str
    fname: str
    weight: Fraction = Fraction(0)
    allot: int = 0
    pops: list[Pop] = field(default_factory=list)
    skipped: list[tuple[Pop, str]] = field(default_factory=list)   # (pop, reason)
    dropped: list[Pop] = field(default_factory=list)


@dataclass
class Plan:
    units: list[Unit]
    files: dict[str, list[Unit]]               # pops file -> units (sorted)
    population: dict[str, list[tuple[str, dict]]]   # population file -> [(tag, entry)]
    skipped_owners: list[tuple[str, str]]      # (state key, tag): owner has no definition
    unowned_overrides: list[str]
    warnings: list[str]
    # (tag or state key, culture, religion) -> people: a tag rule's first element is a tag, a state rule's a state key
    split_moved: dict[tuple[str, str, str], int] = field(default_factory=dict)
    # barracks carve (#8465): (state key, tag, battalions, officers, soldiers) per staffed (state, owner)
    barracks: list[tuple[str, str, int, int, int]] = field(default_factory=list)


def _anchors(world: World) -> dict[str, list[int]]:
    return {k: v.get("naming_anchor") for k, v in world.ownership["states"].items()}


def _check_anchor(item: dict, anchors: dict, where: str) -> None:
    key = item["key"]
    if key not in anchors:
        raise PopHistoryError(f"{where}: {key} is not a state in state_ownership.json / map_data")
    if list(item["anchor"]) != list(anchors[key]):
        raise PopHistoryError(f"{where}: {key} anchor {list(item['anchor'])} no longer matches the state's "
                              f"naming anchor {list(anchors[key])} -- the state was renamed or re-cut; "
                              "re-anchor the override")


def _discover_units(world: World) -> tuple[list[Unit], list[tuple[str, str]], dict[str, Fraction]]:
    """(state, owner) pairs from the emitted state history, the owners skipped for
    lack of a definition, and each unit's share of its state (provinces owned /
    provinces of the state)."""
    land = {s.key: s for ss in world.states_by_file.values() for s in ss}
    file_of = {s.key: f for f, ss in world.states_by_file.items() for s in ss}
    units: list[Unit] = []
    share: dict[str, Fraction] = {}
    seen: set[tuple[str, str]] = set()
    for hname in sorted(world.history):
        for key, creates in world.history[hname]:
            if key not in land:
                raise PopHistoryError(f"history/states/{hname}: s:{key} is not a land state in map_data")
            for tag, provs in creates:
                # UNO (unclaimed / out-of-scope land) is a unit too; plan() gives it the
                # fixed unclaimed_pop instead of a calibrated share
                if tag is None or (key, tag) in seen:
                    raise PopHistoryError(f"history/states/{hname} s:{key}: bad or duplicate create_state")
                seen.add((key, tag))
                u = Unit(key, tag, file_of[key])
                units.append(u)
                share[f"{key}|{tag}"] = Fraction(len(provs), max(1, len(land[key].provinces)))
    units.sort(key=lambda u: (u.key, u.tag))
    skipped: list[tuple[str, str]] = []
    for key, rec in sorted(world.ownership["states"].items()):
        if rec.get("scope") != "drawn":
            continue
        owners = [rec["owner"]] if "owner" in rec else [o["owner"] for o in rec.get("owners", [])]
        for o in owners:
            if o in ("unowned", "placeholder") or (key, o) in seen:
                continue
            if o not in world.countries:
                skipped.append((key, o))
    return units, sorted(skipped), share


def _co_owner_cultures(units: list[Unit], world: World) -> dict[tuple[str, str], frozenset[str]]:
    """``{(state, owner): cultures}``: the primary cultures of the state's other
    non-``UNO`` owners that are not this owner's own (the split-state rule, #12075)."""
    owners: dict[str, list[str]] = {}
    for u in units:
        if u.tag != sh.UNO_TAG:
            owners.setdefault(u.key, []).append(u.tag)
    out: dict[tuple[str, str], frozenset[str]] = {}
    for key, tags in owners.items():
        for tag in tags:
            others = {c for t in tags if t != tag for c in world.countries[t].cultures}
            out[(key, tag)] = frozenset(others - set(world.countries[tag].cultures))
    return out


def _mix_shares(unit: Unit, cfg: Config, world: World, override: dict | None,
                co_owner_cultures: frozenset[str] = frozenset()) -> list[tuple[dict, Fraction]]:
    """``[(entry, percent)]`` summing to exactly 100 for one (state, owner).
    ``co_owner_cultures`` are dropped from the homeland base (the split-state rule)."""
    where = f"{unit.key}/{unit.tag}"
    if unit.tag in cfg.tag_mixes:
        base_entries = cfg.tag_mixes[unit.tag]
        base = [(e, frac(e["share"], f"tags.{unit.tag}.mix share")) for e in base_entries]
        if sum(p for _, p in base) != 100:
            raise PopHistoryError(f"state_overrides.json tags.{unit.tag}.mix: shares sum to "
                                  f"{float(sum(p for _, p in base))}, not 100")
    else:
        primary = world.countries[unit.tag].cultures
        # split state: a co-owner's founding people stay in its own slice; when nothing
        # is left this slice falls back to the owner's primary cultures
        homes = [c for c in world.homelands.get(unit.key) or [] if c not in co_owner_cultures] or list(primary)
        if not homes:
            raise PopHistoryError(f"c:{unit.tag} has no homelands or primary cultures and no tags.{unit.tag}.mix")
        # the state's homelands, the owner's primary cultures counting double
        wts = [Fraction(2 if c in primary else 1) for c in homes]
        base = [({"culture": c}, 100 * w / sum(wts)) for c, w in zip(homes, wts)]
    if override is None:
        return base
    mix = [(e, frac(e["share"], f"{where} mix share")) for e in override["mix"]]
    for e, _ in mix:
        _need(e, ("culture", "share", "source", "why"), f"state_overrides.json {where}")
    total = sum(p for _, p in mix)
    if override["mode"] == "replace":
        if total != 100:
            raise PopHistoryError(f"state_overrides.json {where} (replace): shares sum to {float(total)}%, not 100%")
        return mix
    if not 0 < total < 100:
        raise PopHistoryError(f"state_overrides.json {where} (add): minority shares sum to {float(total)}%, "
                              "must be above 0 and below 100")
    keep = (100 - total) / 100
    return [(e, p * keep) for e, p in base] + mix


def plan(cfg: Config, world: World) -> Plan:
    anchors = _anchors(world)
    for n, o in enumerate(cfg.dist_overrides):
        _check_anchor(o, anchors, f"distribution.json override {n}")
    for n, o in enumerate(cfg.state_mixes):
        _check_anchor(o, anchors, f"state_overrides.json state {n}")

    all_units, skipped_owners, share = _discover_units(world)
    # UNO units take the fixed unclaimed_pop below and are invisible to every
    # calibrated step (distribution, overrides, mixes, tag totals)
    units = [u for u in all_units if u.tag != sh.UNO_TAG]
    uno_units = [u for u in all_units if u.tag == sh.UNO_TAG]
    warnings: list[str] = []
    unowned: list[str] = []

    def find(o: dict, where: str) -> list[Unit]:
        hits = [u for u in units if u.key == o["key"] and ("tag" not in o or u.tag == o["tag"])]
        if not hits:
            unowned.append(o["key"])
            warnings.append(f"{where}: {o['key']} has no emitted (state, owner) pair; override unused")
        elif len(hits) > 1 and "tag" not in o:
            raise PopHistoryError(f"{where}: {o['key']} is split between {[u.tag for u in hits]}; add a 'tag'")
        return hits

    # --- distribution ---------------------------------------------------
    mult: dict[tuple[str, str], Fraction] = {}
    fixed: dict[tuple[str, str], Fraction] = {}
    for n, o in enumerate(cfg.dist_overrides):
        for u in find(o, f"distribution.json override {n}"):
            k = (u.key, u.tag)
            if k in mult or k in fixed:
                raise PopHistoryError(f"distribution.json: {u.key}/{u.tag} has two overrides")
            if "multiplier" in o:
                m = frac(o["multiplier"], f"distribution.json {u.key} multiplier")
                if m <= 0:
                    raise PopHistoryError(f"distribution.json {u.key}: multiplier must be positive")
                mult[k] = m
            else:
                s = frac(o["share"], f"distribution.json {u.key} share")
                if not 0 < s < 1:
                    raise PopHistoryError(f"distribution.json {u.key}: share must be between 0 and 1")
                fixed[k] = s

    for u in units:
        w = cfg.weights.get(u.key)
        if w is None:
            raise PopHistoryError(f"state_weights.json has no entry for {u.key} -- run "
                                  "generate_pop_history.py --refresh-weights")
        base = Fraction(w["arable_milli"] + cfg.floor_permille * w["area_px"])
        boost = 1 + cfg.city_boost * w.get("cities", 0) + cfg.canon_city_boost * len(w.get("canon_cities", []))
        u.weight = base * boost * mult.get((u.key, u.tag), 1) * share[f"{u.key}|{u.tag}"]

    tag_units: dict[str, list[Unit]] = {}
    for u in units:
        tag_units.setdefault(u.tag, []).append(u)
    for tag in sorted(tag_units):
        if tag not in cfg.totals:
            raise PopHistoryError(f"c:{tag} owns {len(tag_units[tag])} state(s) but has no calibration.json entry")
        total = cfg.totals[tag]
        us = tag_units[tag]
        fx = [u for u in us if (u.key, u.tag) in fixed]
        free = [u for u in us if (u.key, u.tag) not in fixed]
        fsum = sum((fixed[(u.key, u.tag)] for u in fx), Fraction(0))
        if (free and fsum >= 1) or (not free and fsum != 1):
            raise PopHistoryError(f"distribution.json {tag}: fixed shares sum to {float(fsum)} "
                                  f"({'must stay below 1 while other states remain' if free else 'must be exactly 1'})")
        # fixed units take their share of the total; the rest split what is left
        if free:
            weights = [fixed[(u.key, u.tag)] for u in fx] + [
                (1 - fsum) * u.weight / sum((x.weight for x in free), Fraction(0)) for u in free]
        else:
            weights = [fixed[(u.key, u.tag)] for u in fx]
        order = fx + free
        for u, a in zip(order, largest_remainder(total, weights)):
            u.allot = a
    for tag in cfg.totals:
        if tag not in tag_units and tag in world.countries:
            warnings.append(f"calibration.json: c:{tag} has a total but owns no emitted state")

    # --- mix ------------------------------------------------------------
    smix: dict[tuple[str, str], dict] = {}
    for n, o in enumerate(cfg.state_mixes):
        for u in find(o, f"state_overrides.json state {n}"):
            if (u.key, u.tag) in smix:
                raise PopHistoryError(f"state_overrides.json: {u.key}/{u.tag} has two overrides")
            smix[(u.key, u.tag)] = o
    # religion splits: a deliberate authoring step, so every id must resolve (no silent skip)
    for (tag, cu), rules in sorted(cfg.religion_splits.items()):
        where = f"state_overrides.json religion_splits c:{tag} {cu}"
        if tag not in world.countries:
            raise PopHistoryError(f"{where}: c:{tag} has no country definition")
        if cu not in world.cultures:
            raise PopHistoryError(f"{where}: culture '{cu}' is not defined in this mod")
        for r in rules:
            if r["religion"] not in world.religions:
                raise PopHistoryError(f"{where}: religion '{r['religion']}' is not defined in this mod")
            if r["religion"] == world.cultures[cu]:
                raise PopHistoryError(f"{where}: religion '{r['religion']}' equals the culture default; "
                                      "the unsplit remainder already follows it")
    # state rules: the anchor must still match, so a renamed or re-cut state is a hard error
    for (key, cu), rules in sorted(cfg.state_religion_splits.items()):
        where = f"state_overrides.json religion_splits {key} {cu}"
        for r in rules:
            _check_anchor({"key": key, "anchor": r["anchor"]}, anchors, where)
        if cu not in world.cultures:
            raise PopHistoryError(f"{where}: culture '{cu}' is not defined in this mod")
        for r in rules:
            if r["religion"] not in world.religions:
                raise PopHistoryError(f"{where}: religion '{r['religion']}' is not defined in this mod")
            if r["religion"] == world.cultures[cu]:
                raise PopHistoryError(f"{where}: religion '{r['religion']}' equals the culture default; "
                                      "the unsplit remainder already follows it")
    # a unit takes one kind of rule per culture: a state rule and a tag rule on the same people never both apply
    state_rule_cultures: dict[str, list[str]] = {}
    for key, cu in sorted(cfg.state_religion_splits):
        state_rule_cultures.setdefault(key, []).append(cu)
    for u in units:
        for cu in state_rule_cultures.get(u.key, []):
            if (u.tag, cu) in cfg.religion_splits:
                raise PopHistoryError(f"state_overrides.json religion_splits: {u.key}/{u.tag} {cu} has both a "
                                      f"state rule and a tag rule (c:{u.tag}); give it one")
    split_cultures = {cu for _, cu in cfg.religion_splits} | {cu for _, cu in cfg.state_religion_splits}
    split_moved = {(t, cu, r["religion"]): 0 for (t, cu), rs in cfg.religion_splits.items() for r in rs}
    split_moved.update({(k, cu, r["religion"]): 0 for (k, cu), rs in cfg.state_religion_splits.items() for r in rs})
    split_pool: dict[tuple[str, str], int] = {}    # (tag, culture) -> default-faith people under a tag rule
    state_pool: dict[tuple[str, str], int] = {}    # (state key, culture) -> default-faith people under a state rule
    no_rule_pool: dict[tuple[str, str], int] = {}  # (tag, culture) -> default-faith people of a unit with neither rule
    slavery = world.slavery
    co_owner = _co_owner_cultures(units, world)
    # barracks carve (#8465): a deliberate authoring step, so every id must resolve
    staff_of: dict[str, dict] = {}
    for n, r in enumerate(cfg.barracks_staff):
        where = f"state_overrides.json barracks_staff {n}"
        for tag in r["tags"]:
            if tag not in world.countries:
                raise PopHistoryError(f"{where}: c:{tag} has no country definition")
            staff_of[tag] = r
        if r["from"]["culture"] not in world.cultures:
            raise PopHistoryError(f"{where}: culture '{r['from']['culture']}' is not defined in this mod")
        for pt in ("officers", "soldiers", r["from"].get("pop_type")):
            if pt is not None and pt not in world.pop_types:
                raise PopHistoryError(f"{where}: pop type '{pt}' is not defined in this mod")
    if staff_of and world.battalions is None:
        warnings.append("barracks_staff: no common/history/military_formations yet; barracks carve skipped "
                        "(run generate_military_history.py, then this generator again)")
    carved: list[tuple[str, str, int, int, int]] = []
    for u in units:
        entries = _mix_shares(u, cfg, world, smix.get((u.key, u.tag)), co_owner.get((u.key, u.tag), frozenset()))
        sizes = largest_remainder(u.allot, [p for _, p in entries]) if u.allot else [0] * len(entries)
        # split after rounding, inside each entry's integer: other cultures never move
        parts: list[tuple[dict, int]] = []
        for (e, _), size in zip(entries, sizes):
            cu, rel = e["culture"], e.get("religion")
            if cu not in split_cultures or (rel is not None and rel != world.cultures.get(cu)):
                parts.append((e, size))
                continue
            tag_rules = cfg.religion_splits.get((u.tag, cu), [])
            state_rules = cfg.state_religion_splits.get((u.key, cu), [])   # never both: refused above
            if tag_rules:
                split_pool[(u.tag, cu)] = split_pool.get((u.tag, cu), 0) + size
            elif state_rules:
                state_pool[(u.key, cu)] = state_pool.get((u.key, cu), 0) + size
            else:
                no_rule_pool[(u.tag, cu)] = no_rule_pool.get((u.tag, cu), 0) + size
                parts.append((e, size))
                continue
            rules, owner = (tag_rules, u.tag) if tag_rules else (state_rules, u.key)
            rest = 100 - sum((r["share"] for r in rules), Fraction(0))
            cut = largest_remainder(size, [rest] + [r["share"] for r in rules])
            parts.append((e, cut[0]))
            for r, n in zip(rules, cut[1:]):
                parts.append(({**e, "religion": r["religion"]}, n))
                split_moved[(owner, cu, r["religion"])] += n
        merged: dict[tuple, Pop] = {}
        for e, size in parts:
            cu, rel, pt = e["culture"], e.get("religion"), e.get("pop_type")
            reason = None
            if cu not in world.cultures:
                reason = f"culture '{cu}' is not defined in this mod"
            elif rel is not None and rel not in world.religions:
                reason = f"religion '{rel}' is not defined in this mod"
            elif pt is not None and pt not in world.pop_types:
                reason = f"pop type '{pt}' is not defined in this mod"
            elif pt == "slaves":
                if slavery is None:
                    reason = "pop type 'slaves' needs the owner's slavery law (mapgen/config/country_history absent)"
                elif slavery.get(u.tag, SLAVERY_BANNED) == SLAVERY_BANNED:
                    raise PopHistoryError(f"{u.key}/{u.tag}: 'slaves' pop but c:{u.tag} has {SLAVERY_BANNED}")
            if reason is None and rel is not None and rel == world.cultures[cu]:
                rel = None   # the culture's default faith is implied
            k = (cu, rel, pt)
            if reason:
                u.skipped.append((Pop(cu, size, rel, pt), reason))
            elif k in merged:
                merged[k].size += size
            else:
                merged[k] = Pop(cu, size, rel, pt)
        if u.tag in staff_of and world.battalions is not None:
            _carve_barracks(u, merged, staff_of[u.tag], world, carved)
        for p in merged.values():
            if p.size == 0:
                continue
            (u.dropped if p.size < cfg.min_pop else u.pops).append(p)
        u.pops.sort(key=lambda p: (-p.size, p.culture, p.religion or "", p.pop_type or ""))
        u.dropped.sort(key=lambda p: (p.culture, p.religion or "", p.pop_type or ""))
    for tag, cu in sorted(cfg.religion_splits):
        if not split_pool.get((tag, cu)):
            warnings.append(f"religion_splits: c:{tag} has no {cu} people to split; rule unused")
    for key, cu in sorted(cfg.state_religion_splits):
        if not state_pool.get((key, cu)):
            warnings.append(f"religion_splits: {key} has no {cu} people to split; rule unused")
    for (tag, cu), n in sorted(no_rule_pool.items()):
        if n:
            warnings.append(f"religion_splits: c:{tag} has {n:,} {cu} people but no rule (all default faith)")
    if world.battalions is not None:
        for tag in sorted(set(staff_of) - {t for _, t, *_ in carved}):
            warnings.append(f"barracks_staff: c:{tag} fields no battalion in common/history/military_formations; "
                            "row unused for it")

    # --- unclaimed land (UNO): one fixed pop per state, outside calibration ---
    if uno_units:
        uc = cfg.unclaimed
        if uc is None:
            raise PopHistoryError(f"c:{sh.UNO_TAG} owns {len(uno_units)} state(s) but calibration.json has no "
                                  "'unclaimed_pop' (culture, size, source, why)")
        if uc["culture"] not in world.cultures:
            raise PopHistoryError(f"calibration.json unclaimed_pop: culture '{uc['culture']}' is not defined in this mod")
        for u in uno_units:
            u.allot = uc["size"]
            u.pops = [Pop(uc["culture"], uc["size"])]   # the culture's default faith is implied
        tag_units[sh.UNO_TAG] = uno_units
    elif cfg.unclaimed is not None:
        warnings.append(f"calibration.json: unclaimed_pop is set but c:{sh.UNO_TAG} owns no emitted state")
    units = sorted(units + uno_units, key=lambda u: (u.key, u.tag))

    # --- files -----------------------------------------------------------
    files: dict[str, list[Unit]] = {f: [] for f in sorted(world.states_by_file)}
    for u in units:
        files[u.fname].append(u)

    stems = {f[:-4] for f in world.states_by_file}
    population: dict[str, list[tuple[str, dict]]] = {f: [] for f in sorted(world.states_by_file)}
    for tag in sorted(tag_units):
        if tag not in cfg.population:
            raise PopHistoryError(f"c:{tag} owns states but has no population.json entry")
        stem = world.countries[tag].stem
        fname = stem + ".txt" if stem in stems else tag_units[tag][0].fname
        population[fname].append((tag, cfg.population[tag]))
    for tag in cfg.population:
        if tag not in tag_units:
            warnings.append(f"population.json: c:{tag} owns no emitted state; entry unused")
    return Plan(units, files, population, skipped_owners, sorted(set(unowned)), warnings, split_moved, carved)


# ---------------------------------------------------------------------------
# Render / parse
# ---------------------------------------------------------------------------

def _pop_line(p: Pop) -> str:
    parts = []
    if p.pop_type:
        parts.append(f"pop_type = {p.pop_type}")
    parts.append(f"culture = {p.culture}")
    if p.religion:
        parts.append(f"religion = {p.religion}")
    parts.append(f"size = {p.size}")
    return f"\t\t\tcreate_pop = {{ {' '.join(parts)} }}"


def render_pops(units: list[Unit]) -> str:
    """One pops file (no BOM, LF). Header only when no unit has a pop to emit."""
    units = [u for u in units if u.pops]
    if not units:
        return HEADER_POPS
    lines = [HEADER_POPS.rstrip("\n"), "POPS = {"]
    cur = None
    for u in sorted(units, key=lambda u: (u.key, u.tag)):
        if u.key != cur:
            if cur is not None:
                lines.append("\t}")
            lines.append(f"\ts:{u.key} = {{")
            cur = u.key
        lines.append(f"\t\tregion_state:{u.tag} = {{")
        lines += [_pop_line(p) for p in u.pops]
        lines.append("\t\t}")
    lines += ["\t}", "}"]
    return "\n".join(lines) + "\n"


def render_population(entries: list[tuple[str, dict]]) -> str:
    if not entries:
        return HEADER_POPULATION
    lines = [HEADER_POPULATION.rstrip("\n"), "POPULATION = {"]
    for tag, e in sorted(entries):
        lines += [f"\tc:{tag} ?= {{",
                  f"\t\teffect_starting_pop_wealth_{e['wealth']} = yes",
                  f"\t\teffect_starting_pop_literacy_{e['literacy']} = yes",
                  "\t}"]
    lines.append("}")
    return "\n".join(lines) + "\n"


def render_all(p: Plan) -> tuple[dict[str, str], dict[str, str]]:
    return ({f: render_pops(us) for f, us in p.files.items()},
            {f: render_population(es) for f, es in p.population.items()})


_POP_BLOCK = re.compile(r"\bcreate_pop\s*=\s*\{([^}]*)\}")
_REGION_STATE = re.compile(r"\bregion_state:(\w+)\s*=\s*\{")
_STATE_SCOPE = re.compile(r"\bs:(STATE_\w+)\s*=\s*\{")


def parse_pops_text(text: str) -> list[tuple[str, list[tuple[str, list[dict]]]]]:
    """``[(state key, [(tag, [pop fields])])]`` in file order."""
    text = sh._strip_comments(text.lstrip("﻿"))
    out = []
    idx = 0
    while True:
        m = _STATE_SCOPE.search(text, idx)
        if not m:
            return out
        o = text.index("{", m.end() - 1)
        c = sh._match_brace(text, o)
        body = text[o + 1:c]
        regions = []
        j = 0
        while True:
            rm = _REGION_STATE.search(body, j)
            if not rm:
                break
            ro = body.index("{", rm.end() - 1)
            rc = sh._match_brace(body, ro)
            pops = []
            for pm in _POP_BLOCK.finditer(body[ro + 1:rc]):
                fields = dict(re.findall(r"(\w+)\s*=\s*(\S+)", pm.group(1)))
                pops.append(fields)
            regions.append((rm.group(1), pops))
            j = rc + 1
        out.append((m.group(1), regions))
        idx = c + 1


# ---------------------------------------------------------------------------
# Static check of emitted text
# ---------------------------------------------------------------------------

def check_texts(pops_texts: dict[str, str], population_texts: dict[str, str], world: World) -> list[str]:
    """Resolve every s:, region_state:, c:, culture, religion and pop_type of the
    emitted files; braces balance; every pair exists in ``common/history/states``
    and every pair that file creates for a defined country has at least one pop."""
    errors: list[str] = []
    land = {s.key: s for ss in world.states_by_file.values() for s in ss}
    file_of = {s.key: f for f, ss in world.states_by_file.items() for s in ss}
    created = {(k, t) for ents in world.history.values() for k, cs in ents for t, _ in cs}
    for fname in sorted(world.states_by_file):
        for label, texts in (("pops", pops_texts), ("population", population_texts)):
            if fname not in texts:
                errors.append(f"history/{label}/{fname} is missing -- run generate_pop_history.py")
    for label, texts in (("pops", pops_texts), ("population", population_texts)):
        for fname in sorted(texts):
            t = sh._strip_comments(texts[fname])
            if t.count("{") != t.count("}"):
                errors.append(f"history/{label}/{fname}: braces do not balance")
            if fname not in world.states_by_file:
                errors.append(f"history/{label}/{fname}: no map_data/state_regions/{fname} counterpart")
    seen: set[str] = set()
    populated: set[tuple[str, str]] = set()
    for fname in sorted(pops_texts):
        try:
            parsed = parse_pops_text(pops_texts[fname])
        except sh.OwnershipError as exc:
            errors.append(f"history/pops/{fname}: {exc}")
            continue
        for key, regions in parsed:
            where = f"history/pops/{fname} s:{key}"
            if key not in land:
                errors.append(f"{where}: not a land state in map_data")
            elif file_of[key] != fname:
                errors.append(f"{where}: belongs in {file_of[key]}")
            if key in seen:
                errors.append(f"{where}: state appears more than once")
            seen.add(key)
            for tag, pops in regions:
                if (key, tag) not in created:
                    errors.append(f"{where}: region_state:{tag} is not created by common/history/states")
                if tag not in world.countries:
                    errors.append(f"{where}: c:{tag} has no country definition")
                if not pops:
                    errors.append(f"{where} region_state:{tag}: no create_pop")
                else:
                    populated.add((key, tag))
                for f in pops:
                    bad = set(f) - {"culture", "religion", "pop_type", "size"}
                    if bad:
                        errors.append(f"{where}/{tag}: unknown create_pop field(s) {sorted(bad)}")
                    if f.get("culture") not in world.cultures:
                        errors.append(f"{where}/{tag}: culture {f.get('culture')} does not resolve")
                    if "religion" in f and f["religion"] not in world.religions:
                        errors.append(f"{where}/{tag}: religion {f['religion']} does not resolve")
                    if "pop_type" in f and f["pop_type"] not in world.pop_types:
                        errors.append(f"{where}/{tag}: pop_type {f['pop_type']} does not resolve")
                    if not f.get("size", "").isdigit() or int(f["size"]) < 1:
                        errors.append(f"{where}/{tag}: size {f.get('size')} is not a positive integer")
    # the reverse direction: every region_state the game creates starts with people
    # (an empty one, UNO's included, is the "There are no pops" load class, #6395)
    for key, tag in sorted(created - populated):
        if tag is not None and tag in world.countries:
            errors.append(f"history/pops/{file_of.get(key, '?')} s:{key}: region_state:{tag} is created by "
                          "common/history/states but has no create_pop")
    for fname in sorted(population_texts):
        t = sh._strip_comments(population_texts[fname])
        for tag, body in re.findall(r"\bc:(\w+)\s*\?=\s*\{([^}]*)\}", t):
            if tag not in world.countries:
                errors.append(f"history/population/{fname}: c:{tag} has no country definition")
            w = re.findall(r"effect_starting_pop_wealth_(\w+)\s*=\s*yes", body)
            lt = re.findall(r"effect_starting_pop_literacy_(\w+)\s*=\s*yes", body)
            if len(w) != 1 or w[0] not in WEALTH_LEVELS or len(lt) != 1 or lt[0] not in LITERACY_LEVELS:
                errors.append(f"history/population/{fname}: c:{tag} needs exactly one valid wealth and literacy effect")
    return errors


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

def summary(p: Plan, cfg: Config) -> str:
    cal = [u for u in p.units if u.tag != sh.UNO_TAG]
    uno = [u for u in p.units if u.tag == sh.UNO_TAG]
    pops = sum(len(u.pops) for u in cal)
    size = sum(x.size for u in cal for x in u.pops)
    skipped = [(u, s, r) for u in p.units for s, r in u.skipped]
    dropped = [(u, d) for u in p.units for d in u.dropped]
    lines = [f"{len(cal)} (state, owner) pairs, {pops} create_pop, {size:,} people emitted of "
             f"{sum(u.allot for u in cal):,} allotted ({len(set(u.tag for u in cal))} tags)",
             f"unclaimed land c:{sh.UNO_TAG} (outside calibration): {len(uno)} (state, owner) pairs, "
             f"{sum(len(u.pops) for u in uno)} create_pop, {sum(x.size for u in uno for x in u.pops):,} people"
             + (f" ({cfg.unclaimed['culture']} x {cfg.unclaimed['size']:,})" if uno and cfg.unclaimed else ""),
             f"skipped owners (no country definition): {len(p.skipped_owners)}"]
    lines += [f"  {k} -> c:{t}" for k, t in p.skipped_owners]
    lines.append(f"skipped pops (unresolved culture/religion/pop type): {len(skipped)}, "
                 f"{sum(s.size for _, s, _ in skipped):,} people")
    by: dict[str, int] = {}
    for u, sp, r in skipped:
        by[r] = by.get(r, 0) + sp.size
    lines += [f"  {n:>10,}  {r}" for r, n in sorted(by.items())]
    lines.append(f"dropped pops under {cfg.min_pop}: {len(dropped)}, {sum(d.size for _, d in dropped):,} people")
    lines += [f"  {u.key}/{u.tag}: {d.culture} {d.size}" for u, d in dropped]
    lines.append(f"religion splits: {len(p.split_moved)} rules, {sum(p.split_moved.values()):,} people moved")
    lines.append(f"barracks carve: {len(p.barracks)} (state, owner) pairs, {sum(b[2] for b in p.barracks)} battalions, "
                 f"{sum(b[3] for b in p.barracks):,} officers, {sum(b[4] for b in p.barracks):,} soldiers")
    lines += [f"  {k}/{t}: {b} battalions -> {o:,} officers, {s:,} soldiers" for k, t, b, o, s in p.barracks]
    lines += [f"warning: {w}" for w in p.warnings]
    return "\n".join(lines)


def invariants(p: Plan, cfg: Config) -> list[str]:
    """The exact-sum guarantees, as errors when broken (a bug, not an input problem)."""
    errs = []
    per_tag: dict[str, int] = {}
    for u in p.units:
        got = sum(x.size for x in u.pops) + sum(x.size for x, _ in u.skipped) + sum(x.size for x in u.dropped)
        if got != u.allot:
            errs.append(f"{u.key}/{u.tag}: emitted+skipped+dropped {got} != allotment {u.allot}")
        if u.tag == sh.UNO_TAG:
            if cfg.unclaimed is None or u.allot != cfg.unclaimed["size"] or len(u.pops) != 1:
                errs.append(f"{u.key}/{u.tag}: unclaimed land must carry exactly one unclaimed_pop")
            continue
        per_tag[u.tag] = per_tag.get(u.tag, 0) + u.allot
    for tag, n in sorted(per_tag.items()):
        if n != cfg.totals[tag]:
            errs.append(f"c:{tag}: allotments sum to {n}, calibration says {cfg.totals[tag]}")
    return errs


# ---------------------------------------------------------------------------
# Derived weights (needs numpy / Pillow; the only image-reading step)
# ---------------------------------------------------------------------------

def refresh_weights(provinces_png: Path, arable_png: Path, states_by_file: dict[str, list],
                    hub_worksheet: Path, canon_cities: Path) -> dict:
    """``state_weights.json`` content: per land state, province pixel area, the
    arable heatmap summed over it (milli-units, so the weight stays integer), the
    count of named ``city`` hubs and the canon cities whose anchor lies in it."""
    import numpy as np
    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    p = np.asarray(Image.open(provinces_png).convert("RGB")).astype(np.uint32)
    code2d = (p[..., 0] << 16) | (p[..., 1] << 8) | p[..., 2]
    code = code2d.ravel()
    a = np.asarray(Image.open(arable_png)).astype(np.float64).ravel()
    scale = 65535.0 if a.max() > 1.0 else 1.0
    u, inv = np.unique(code, return_inverse=True)
    cnt = np.bincount(inv)
    mass = np.bincount(inv, weights=a / scale)
    prov = {f"x{int(c):06X}": (int(n), float(m)) for c, n, m in zip(u, cnt, mass)}
    state_of = {t: s.key for ss in states_by_file.values() for s in ss for t in s.provinces}
    h, w = p.shape[:2]

    def state_at(xy) -> str | None:
        x, y = int(xy[0]), int(xy[1])
        if not (0 <= x < w and 0 <= y < h):
            return None
        c = int(code2d[y, x])
        return state_of.get(f"x{c:06X}")

    out = {s.key: {"area_px": 0, "arable_milli": 0, "cities": 0, "canon_cities": []}
           for ss in states_by_file.values() for s in ss}
    for s in (s for ss in states_by_file.values() for s in ss):
        for t in s.provinces:
            n, m = prov.get(t, (0, 0.0))
            out[s.key]["area_px"] += n
            out[s.key]["arable_milli"] += int(round(m * 1000))
    for row in json.loads(Path(hub_worksheet).read_text(encoding="utf-8"))["hubs"]:
        if row.get("hub") == "city" and not row.get("stack_on"):
            k = state_at(row["anchor"])
            if k in out:
                out[k]["cities"] += 1
    for row in json.loads(Path(canon_cities).read_text(encoding="utf-8"))["cities"]:
        k = state_at(row["anchor"])
        if k in out:
            out[k]["canon_cities"].append(row["name"])
    for v in out.values():
        v["canon_cities"].sort()
    return {"_comment": "GENERATED by mapgen/generate_pop_history.py --refresh-weights from map_data/provinces.png, "
                        "mapgen/derived/arable_heatmap.png, hub_worksheet.json and canon_cities.json. Never hand-edit. "
                        "area_px = province pixels; arable_milli = sum of the arable heatmap (0..1) over the state x 1000; "
                        "cities = named city hubs; canon_cities = canon_cities.json rows inside.",
            "states": {k: out[k] for k in sorted(out)}}
