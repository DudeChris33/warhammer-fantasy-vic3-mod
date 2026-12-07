"""Starting country setup as game script: one file per tag in ``common/history/countries/``.

Every tag that owns a state at the start date (``mapgen/derived/state_ownership.json``)
needs a starting setup or its laws and technology are empty. This module writes each owner's
resolved ``mapgen/config/country_history`` package in vanilla's layout of one file per country
(e.g. ``game/common/history/countries/gbr - great britain.txt``; named ``tag - country name.txt``
from the localized name; the engine reads every file name), in vanilla's order (#6638 phase B)::

    COUNTRIES = {
    	c:TAG ?= {
    		set_next_election_date = 2503.4.1
    		ig:ig_petty_bourgeoisie ?= { add_ruling_interest_group = yes }
    		effect_starting_technology_empire_tech = yes
    		add_technology_researched = mechanical_tools
    		set_tax_level = medium
    		add_taxed_goods = g:liquor
    		activate_law = law_type:law_professional_army
    		...                                   (one line per law group, sorted by group)
    		set_institution_investment_level = { institution = institution_schools level = 1 }
    		add_company = company_type:company_x
    		company:company_x = { set_company_establishment_date = 2012.1.1 set_company_state_region = s:STATE_X }
    	}
    }

The technology effect is one of this mod's per-culture-group presets in
``common/scripted_effects/00_starting_inventions.txt``. Everything else comes from
``mapgen/config/country_history`` through ``country_config`` (the same resolver the slave-pop gate
reads). ``UNO`` (no package) is the one tag that still runs ``effect_starting_politics_traditional``,
the vanilla effect restored in ``00_political_setup.txt``.

Rules
-----
* One file per owner tag (``file_name``), one block in it: every ``owner`` / ``owners[].owner`` tag, plus ``UNO``
  (Unclaimed Lands, #6391) whenever a state or slice is ``unowned`` or an
  out-of-scope ``placeholder`` -- the same token mapping the state history uses
  (``state_history.TOKEN_OWNER``). A tag with no non-dynamic
  ``common/country_definitions`` entry is **held back** (reported, no block),
  like the state history.
* Starting technology comes from the tag's **first listed culture** in its
  ``common/country_definitions`` entry (``CULTURE_TECH``), unless ``TAG_TECH``
  names the tag (UNO is unclaimed land with no technology). A culture, or a tag without one, that
  neither table covers is an error, never a default. A preset of ``None`` emits
  no technology effect. After the preset, the tag's extras from
  ``mapgen/config/starting_tech_extras.json`` (``add_technology_researched``, one per
  tech, file order; a tech id missing from ``common/technology`` is an error). A decentralized tag
  with a ``native_conscription`` level (``plan(conscription=...)``, #10182) then gets
  ``effect_native_conscription_<N> = yes``; on any other tag it is an error, because the effect is
  guarded by ``is_country_type = decentralized`` and would do nothing. A decentralized tag
  (``plan(country_types=...)``) gets no ``set_tax_level`` or ``add_taxed_goods`` (vanilla's decentralized
  countries have no economy, so the lines are dead).
* **The package** (``plan(politics=...)``, #6638 phase B): a tag with one gets, in order,
  ``set_next_election_date`` (when its data sets ``next_election``), one
  ``ig:<ig> ?= { add_ruling_interest_group = yes }`` per ruling IG (data order), the technology lines,
  the conscription line, the tax lines, one ``activate_law = law_type:<id>`` per law group
  (``plan(laws=...)``, sorted by group by ``country_config.starting_laws``) and one
  ``set_institution_investment_level = { institution = <id> level = <n> }`` per institution above level 0
  (sorted by id), then, last, per start company of the data (``plan(companies=...)``, #12148, data order)
  ``add_company = company_type:<id>`` and ``company:<id> = { set_company_establishment_date = <d>
  set_company_state_region = s:<STATE> }`` (vanilla ``pru - prussia.txt``; no date line when ``established`` is
  null), and **no** politics effect: the data covers all 24 unlinked groups (plus
  ``lawgroup_lizardmen_caste`` on a tag under ``lizardmen_caste_system``, #8465), the effect only 15. Blocks are one
  line each, so the one-string-per-effect model, the parser and the byte compare need no nesting. Tariffs are
  not emitted (no tag sets one).
* **Navy rule**: ``lawgroup_navy_model`` is enabled only for a country with a coastal state
  (``common/law_groups/00_laws.txt``), and vanilla never activates a navy law for a landlocked country. With
  ``plan(coastal=..., law_ids=...)`` a package tag outside ``coastal`` (``load_coastal_owners``: no wholly owned
  state with a ``naval_exit_id``, and no port hub province held in a split state) gets no navy line; the data
  keeps the group so the validator stays uniform.
* **Trade fallback** (#9256): ``law_mercantilism`` and ``law_free_trade`` unlock on ``international_trade``
  (``load_trade_gate`` reads both from ``common/laws``; a changed gate is an error) and the engine refuses a
  locked law, so a tag whose preset techs plus extras lack it has that law replaced **in place** by
  ``law_isolationism`` (never a second trade-group line). Any other locked law is the validator's error, not
  a silent swap (tech is knowledge, laws are policy, #9035).
* ``UNO`` and the fixtures' ``politics=None`` mode keep the old shape: technology lines, conscription,
  ``effect_starting_politics_traditional``, tax lines, then the laws (``UNO``: ``law_slavery_banned``, the
  engine default written out), plus an appended ``law_isolationism`` when the gate tech is missing and no
  gated trade law is listed, because the effect sets Mercantilism. With ``laws`` given, a defined owner with no
  entry is an error (fail closed); ``UNO`` is the exception. ``laws=None`` emits none.
* Ordering is stable (tags sorted), so an ownership repaint does not churn
  unrelated blocks.

Pure and deterministic: no clock, no filesystem beyond the paths handed in.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import state_history as sh
from .country_config import SLAVERY_BANNED
from .state_ownership import PLACEHOLDER, OwnershipError

HEADER = ("# GENERATED by mapgen/generate_country_history.py from mapgen/derived/state_ownership.json"
          ", the cultures in common/country_definitions and mapgen/config/country_history - never hand-edit; repaint"
          " mapgen/config/state_ownership.png, re-read it (read_state_ownership.py) and regenerate.\n")

#: Culture id -> starting-technology preset (``common/scripted_effects/00_starting_inventions.txt``),
#: by culture group: a country takes the preset of its first listed culture. ``None`` = no
#: starting technology. Cultures of groups with no definitions yet are
#: added with those groups.
_EMPIRE = "effect_starting_technology_empire_tech"
_SOUTHERN = "effect_starting_technology_southern_tech"
_DWARF = "effect_starting_technology_dwarf_tech"
_VAMPIRE = "effect_starting_technology_vampire_tech"
_GOBLIN = "effect_starting_technology_goblin_tech"
_FALLEN_HOLD = "effect_starting_technology_fallen_hold_tech"
_MOUSILLON = "effect_starting_technology_mousillon_tech"
CULTURE_TECH: dict[str, str | None] = {
    **dict.fromkeys(("reiklander", "middenlander", "nordlander", "hochlander", "ostlander", "ostermarker",
                     "talabeclander", "stirlander", "averlander", "wissenlander", "sollander", "sylvanian",
                     "marienburger", "halfling"), _EMPIRE),
    **dict.fromkeys(("bretonnian", "mousillon", "bregonnais"), "effect_starting_technology_brettonia_tech"),  # bregonnais: #12202
    "gospodar": "effect_starting_technology_kislev_tech",
    "ungol": "effect_starting_technology_ungol_tech",
    **dict.fromkeys(("tilean", "estalian", "border_princer", "sartosan"), _SOUTHERN),
    **dict.fromkeys(("dawi", "dawi_grey", "dawi_norse", "dawi_ancestral", "dawi_sotek"), _DWARF),
    "dawi_zharr": "effect_starting_technology_dark_dwarf_tech",
    "sylvanian_vampire": _EMPIRE,   # #9035: Sylvanian vampires know what the Empire knows; closed trade is law data
    "lahmian_vampire": "effect_starting_technology_tomb_kings_tech",
    **dict.fromkeys(("strigoi", "blood_dragon", "necrarch", "vampire_coast"), _VAMPIRE),
    "nehekharan": "effect_starting_technology_tomb_kings_tech",
    "norscan": "effect_starting_technology_norsca_tech",
    "ogre": "effect_starting_technology_ogre_tech",
    "wood_elf": "effect_starting_technology_wood_elf_tech",
    "amazon": "effect_starting_technology_wood_elf_tech",   # #10179: hand craft, no industry or gunpowder
    "high_elf": "effect_starting_technology_high_elf_tech",
    "colonial_high_elf": "effect_starting_technology_high_elf_tech",   # #11938: the colony-born Asur
    "dark_elf": "effect_starting_technology_dark_elf_tech",
    # #8465: the four Lizardmen species share one preset
    **dict.fromkeys(("slann", "skink", "saurus", "kroxigor"), "effect_starting_technology_lizardmen_tech"),
    "skaven": "effect_starting_technology_skaven_tech",
    "beastmen": "effect_starting_technology_beastmen_tech",
    "kurgan": "effect_starting_technology_chaos_tech",
    "arabyan": _SOUTHERN,
    "nipponese": "effect_starting_technology_nippon_tech",
    "khureshi": "effect_starting_technology_khuresh_tech",
    "ind": "effect_starting_technology_ind_tech",
    "cathayan": "effect_starting_technology_cathay_tech",
    **dict.fromkeys(("mountain_orc", "savage_orc", "dark_lands_orc", "badlands_orc", "cathayan_orc", "lustrian_orc"),
                    "effect_starting_technology_orc_tech"),
    **dict.fromkeys(("goblin", "hobgoblin"), _GOBLIN),
}
#: Per-tag exceptions to the culture rule.
TAG_TECH: dict[str, str | None] = {
    "UNO": None,   # Unclaimed Lands: no polity, no technology
    # Fallen Dwarf holds (#9034): exiles and garrisons start behind a living hold (no workshops, artillery train,
    # libraries or civic order); both presets keep international_trade, so Mercantilism stays legal (#9256)
    **dict.fromkeys(("KEP", "EKR", "KVN", "SLV", "VLG", "DRZ"), _FALLEN_HOLD),
    # Mousillon (#9034): a cursed, decayed duchy, behind Bretonnia (the culture's preset)
    "MOU": _MOUSILLON,
    # Vampire exceptions (#9035): VMP and STR use the sylvanian_vampire stand-in culture, now mapped to the Empire
    "VMP": "effect_starting_technology_brettonia_tech",   # Kemmler's host: Bretonnia's knowledge (Chris, 2026-10-25)
    "STR": _VAMPIRE,   # Strigoi keep the vampire preset (Chris, 2026-10-25)
}
POLITICS_EFFECT = "effect_starting_politics_traditional"

_CULTURES = re.compile(r"\bcultures\s*=\s*\{([^}]*)\}")
_COUNTRY_TYPE = re.compile(r"\bcountry_type\s*=\s*(\w+)")
_BLOCK = re.compile(r"\bc:(\w+)\s*\?=\s*\{")
#: One alternative per emitted line shape; the three package blocks come before the generic ``x = yes`` so an
#: ``ig:`` block is not read as the scripted effect ``add_ruling_interest_group`` (#6638 phase B).
_EFFECT_USE = re.compile(r"\badd_technology_researched\s*=\s*(\w+)|\bactivate_law\s*=\s*law_type:(\w+)"
                         r"|\bset_tax_level\s*=\s*(\w+)|\badd_taxed_goods\s*=\s*g:(\w+)"
                         r"|\big:(\w+)\s*\?=\s*\{\s*add_ruling_interest_group\s*=\s*yes\s*\}"
                         r"|\bset_institution_investment_level\s*=\s*\{\s*institution\s*=\s*(\w+)\s*level\s*=\s*(\d+)\s*\}"
                         r"|\bset_next_election_date\s*=\s*([\d.]+)"
                         r"|\badd_company\s*=\s*company_type:(\w+)"
                         r"|\bcompany:(\w+)\s*=\s*\{\s*(?:set_company_establishment_date\s*=\s*([\d.]+)\s*)?"
                         r"set_company_state_region\s*=\s*s:(\w+)\s*\}"
                         r"|\b(\w+)\s*=\s*yes\b")
_EFFECT_DEF = re.compile(r"^(\w+)\s*=\s*\{", re.M)
ADD_TECH = "add_technology_researched"
ACTIVATE_LAW = "activate_law = law_type:"
SET_TAX_LEVEL = "set_tax_level = "
ADD_TAXED_GOODS = "add_taxed_goods = g:"
RULING_IG = "ig:{} ?= {{ add_ruling_interest_group = yes }}"
SET_INSTITUTION = "set_institution_investment_level = {{ institution = {} level = {} }}"
SET_ELECTION = "set_next_election_date = "
ADD_COMPANY = "add_company = company_type:"
#: The company's own block (vanilla ``pru - prussia.txt``): its date line only when the data gives one (#12148).
COMPANY_BLOCK = "company:{} = {{ {}set_company_state_region = s:{} }}"
COMPANY_DATE = "set_company_establishment_date = {} "
#: Prefixes of the package lines that ``check()`` byte-compares against the plan instead of looking up.
PACKAGE_PREFIXES = ("ig:", "set_institution_investment_level = ", SET_ELECTION, ADD_COMPANY, "company:")
CONSCRIPTION_EFFECT = "effect_native_conscription_"
DECENTRALIZED = "decentralized"
TAX_LEVELS = ("very_low", "low", "medium", "high", "very_high")
ISOLATIONISM = "law_isolationism"
TRADE_GATE_TECH = "international_trade"
#: The trade laws that unlock on :data:`TRADE_GATE_TECH` (``common/laws/01_trade_policy.txt``; ``load_trade_gate``
#: checks both), replaced in place by ``law_isolationism`` when a tag lacks the tech (#9256).
TRADE_GATED_LAWS = ("law_mercantilism", "law_free_trade")
NAVY_GROUP = "lawgroup_navy_model"
_UNLOCKING = re.compile(r"\bunlocking_technologies\s*=\s*\{([^}]*)\}")
_STATE_BLOCK = re.compile(r"^(STATE_\w+)\s*=\s*\{", re.M)
_NAVAL_EXIT = re.compile(r"\bnaval_exit_id\s*=\s*\d+")
_PORT = re.compile(r"\bport\s*=\s*(x[0-9A-Fa-f]{6})")


@dataclass
class Plan:
    blocks: list[tuple[str, list[str]]]   # (tag, [effect, ...]) sorted by tag
    held_back: list[str] = field(default_factory=list)   # owner tags with no definition
    navy_omitted: list[str] = field(default_factory=list)   # package tags with no coastal state: no navy line
    trade_swaps: list[tuple[str, str]] = field(default_factory=list)   # (tag, gated trade law replaced by isolationism)


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def parse_country_cultures(text: str) -> dict[str, tuple[str, ...]]:
    """``{tag: cultures in listed order}`` for the non-dynamic tags one ``country_definitions``
    file defines (same tag rule as ``state_history.parse_country_tags``); a tag with no
    ``cultures`` block maps to ``()``."""
    text = sh._strip_comments(text.lstrip("﻿"))
    out: dict[str, tuple[str, ...]] = {}
    for m in sh._TAG_HEADER.finditer(text):
        open_idx = text.index("{", m.end() - 1)
        body = text[open_idx + 1:sh._match_brace(text, open_idx)]
        if sh._DYNAMIC.search(body):
            continue
        cm = _CULTURES.search(body)
        out[m.group(1)] = tuple(cm.group(1).split()) if cm else ()
    return out


def parse_country_types(text: str) -> dict[str, str | None]:
    """``{tag: country_type}`` for the non-dynamic tags one ``country_definitions`` file defines (same tag
    rule as :func:`parse_country_cultures`); ``None`` when a tag has no ``country_type``."""
    text = sh._strip_comments(text.lstrip("﻿"))
    out: dict[str, str | None] = {}
    for m in sh._TAG_HEADER.finditer(text):
        open_idx = text.index("{", m.end() - 1)
        body = text[open_idx + 1:sh._match_brace(text, open_idx)]
        if sh._DYNAMIC.search(body):
            continue
        tm = _COUNTRY_TYPE.search(body)
        out[m.group(1)] = tm.group(1) if tm else None
    return out


def load_country_types(country_definitions_dir: Path) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for path in sorted(Path(country_definitions_dir).glob("*.txt")):
        out.update(parse_country_types(path.read_text(encoding="utf-8-sig")))
    return out


def load_country_cultures(country_definitions_dir: Path) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for path in sorted(Path(country_definitions_dir).glob("*.txt")):
        out.update(parse_country_cultures(path.read_text(encoding="utf-8-sig")))
    return out


def tech_effect(tag: str, cultures: tuple[str, ...]) -> str | None:
    """The starting-technology preset for one tag (``None`` = none). Raises
    :class:`OwnershipError` when neither ``TAG_TECH`` nor the first culture maps."""
    if tag in TAG_TECH:
        return TAG_TECH[tag]
    if not cultures:
        raise OwnershipError(f"c:{tag}: country definition lists no culture, so it has no starting-technology "
                             f"preset (add one to the definition or to TAG_TECH)")
    if cultures[0] not in CULTURE_TECH:
        raise OwnershipError(f"c:{tag}: culture {cultures[0]!r} has no starting-technology preset "
                             f"(known: {', '.join(sorted(CULTURE_TECH))})")
    return CULTURE_TECH[cultures[0]]


def load_effect_names(scripted_effects_dir: Path) -> set[str]:
    """Top-level scripted-effect names defined in ``common/scripted_effects/*.txt``."""
    names: set[str] = set()
    for path in sorted(Path(scripted_effects_dir).glob("*.txt")):
        names |= set(_EFFECT_DEF.findall(sh._strip_comments(path.read_text(encoding="utf-8-sig"))))
    return names


def load_tech_extras(path: Path) -> dict[str, list[str]]:
    """``{tag: [tech id, ...]}`` from ``mapgen/config/starting_tech_extras.json``."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    tags = doc.get("tags")
    if not isinstance(tags, dict):
        raise OwnershipError(f"{path}: no 'tags' object")
    return {tag: list(techs) for tag, techs in tags.items()}


def load_tech_ids(technologies_dir: Path) -> set[str]:
    """Technology ids defined in ``common/technology/technologies/*.txt``."""
    ids: set[str] = set()
    for path in sorted(Path(technologies_dir).glob("*.txt")):
        ids |= set(_EFFECT_DEF.findall(sh._strip_comments(path.read_text(encoding="utf-8-sig"))))
    return ids


def load_preset_techs(scripted_effects_dir: Path) -> dict[str, set[str]]:
    """``{effect name: techs it researches}`` for the ``effect_starting_technology_*`` presets (flat
    ``add_technology_researched`` lists)."""
    out: dict[str, set[str]] = {}
    for path in sorted(Path(scripted_effects_dir).glob("*.txt")):
        text = sh._strip_comments(path.read_text(encoding="utf-8-sig"))
        for m in _EFFECT_DEF.finditer(text):
            if m.group(1).startswith("effect_starting_technology_"):
                open_idx = text.index("{", m.end() - 1)
                body = text[open_idx + 1:sh._match_brace(text, open_idx)]
                out[m.group(1)] = set(re.findall(r"\badd_technology_researched\s*=\s*(\w+)", body))
    return out


def load_trade_gate(laws_dir: Path) -> str:
    """The tech the :data:`TRADE_GATED_LAWS` (``law_mercantilism``, ``law_free_trade``) unlock on. Raises
    :class:`OwnershipError` unless each unlocks on exactly :data:`TRADE_GATE_TECH`, so a changed gate fails loudly
    instead of drifting."""
    found: set[str] = set()
    for path in sorted(Path(laws_dir).glob("*.txt")):
        text = sh._strip_comments(path.read_text(encoding="utf-8-sig"))
        for m in _EFFECT_DEF.finditer(text):
            if m.group(1) in TRADE_GATED_LAWS:
                open_idx = text.index("{", m.end() - 1)
                um = _UNLOCKING.search(text[open_idx + 1:sh._match_brace(text, open_idx)])
                techs = um.group(1).split() if um else []
                if techs != [TRADE_GATE_TECH]:
                    raise OwnershipError(f"{m.group(1)} unlocks on {techs}, expected [{TRADE_GATE_TECH!r}]: "
                                         f"update country_history.TRADE_GATE_TECH and the fallback rule (#9256)")
                found.add(m.group(1))
    missing = [law for law in TRADE_GATED_LAWS if law not in found]
    if missing:
        raise OwnershipError(f"no {', '.join(missing)} in {laws_dir}")
    return TRADE_GATE_TECH


def parse_coastal_states(text: str) -> dict[str, str]:
    """``{state key: port hub province ("" when none)}`` for the states of one state-region file that carry a
    ``naval_exit_id`` (the engine's coastal states, ``generate_land_regions.py``)."""
    text = sh._strip_comments(text.lstrip("﻿"))
    out: dict[str, str] = {}
    for m in _STATE_BLOCK.finditer(text):
        open_idx = text.index("{", m.end() - 1)
        body = text[open_idx + 1:sh._match_brace(text, open_idx)]
        if _NAVAL_EXIT.search(body):
            pm = _PORT.search(body)
            out[m.group(1)] = sh._norm(pm.group(1)) if pm else ""
    return out


def load_coastal_owners(state_regions_dir: Path, ownership_doc: dict) -> set[str]:
    """The tags that hold coast at the start (#6638 phase B, the navy rule): a tag that owns a whole state with a
    ``naval_exit_id``, or that holds the ``port`` hub province of a split one -- the test building history's port
    coverage uses (``building_history.port_pieces``). Reads the land files of ``map_data/state_regions`` (``99_seas``
    skipped). A split-state owner holding coast but not the port hub counts as landlocked: it then takes the navy
    group's default, never a law in a disabled group."""
    coastal: dict[str, str] = {}
    for path in sorted(Path(state_regions_dir).glob("*.txt")):
        if not path.name.startswith("99_"):
            coastal.update(parse_coastal_states(path.read_text(encoding="utf-8-sig")))
    states = ownership_doc.get("states")
    if not isinstance(states, dict):
        raise OwnershipError("state_ownership.json has no 'states' object")
    out: set[str] = set()
    for key, rec in sorted(states.items()):
        if key not in coastal or rec.get("scope") == "placeholder":
            continue
        if "owner" in rec:
            out.add(sh.TOKEN_OWNER.get(rec["owner"], rec["owner"]))
        else:
            port = coastal[key]
            for sl in rec.get("owners", []):
                if port and port in {sh._norm(t) for t in sl["provinces"]}:
                    out.add(sh.TOKEN_OWNER.get(sl["owner"], sl["owner"]))
    return out


def load_law_ids(laws_dir: Path) -> dict[str, str]:
    """``{law id: law group}`` for the laws in ``common/laws/*.txt`` (top-level blocks with a ``group =``)."""
    out: dict[str, str] = {}
    for path in sorted(Path(laws_dir).glob("*.txt")):
        text = sh._strip_comments(path.read_text(encoding="utf-8-sig"))
        for m in _EFFECT_DEF.finditer(text):
            open_idx = text.index("{", m.end() - 1)
            gm = re.search(r"\bgroup\s*=\s*(\w+)", text[open_idx + 1:sh._match_brace(text, open_idx)])
            if gm:
                out[m.group(1)] = gm.group(1)
    return out


def owner_tags(ownership_doc: dict) -> set[str]:
    """Every tag that owns a state or a slice of one at the start date. The
    ``unowned`` / ``placeholder`` tokens map to ``UNO`` (``state_history.TOKEN_OWNER``),
    so it is an owner whenever any state or slice carries one."""
    states = ownership_doc.get("states")
    if not isinstance(states, dict):
        raise OwnershipError("state_ownership.json has no 'states' object")
    tokens: set[str] = set()
    for key, rec in states.items():
        if rec.get("scope") == "placeholder":
            tokens.add(PLACEHOLDER)
        elif "owner" in rec:
            tokens.add(rec["owner"])
        elif "owners" in rec:
            tokens |= {sl["owner"] for sl in rec["owners"]}
        else:
            raise OwnershipError(f"{key}: record has neither 'owner' nor 'owners'")
    return {sh.TOKEN_OWNER.get(t, t) for t in tokens}


def owner_state_counts(ownership_doc: dict) -> dict[str, int]:
    """``{tag: states it owns or holds a slice of}`` at the start date (a split state counts once for each
    of its owners; the ``unowned`` / ``placeholder`` tokens count for ``UNO``)."""
    counts: dict[str, int] = {}
    for key, rec in ownership_doc["states"].items():
        if rec.get("scope") == "placeholder":
            tokens = {PLACEHOLDER}
        elif "owner" in rec:
            tokens = {rec["owner"]}
        else:
            tokens = {sl["owner"] for sl in rec["owners"]}
        for tag in {sh.TOKEN_OWNER.get(t, t) for t in tokens}:
            counts[tag] = counts.get(tag, 0) + 1
    return counts


# ---------------------------------------------------------------------------
# Plan / render
# ---------------------------------------------------------------------------

def plan(ownership_doc: dict, cultures: dict[str, tuple[str, ...]],
         extras: dict[str, list[str]] | None = None,
         laws: dict[str, list[str]] | None = None,
         preset_techs: dict[str, set[str]] | None = None,
         trade_gate: str | None = None,
         budget: dict[str, tuple[str, list[str]]] | None = None,
         country_types: dict[str, str | None] | None = None,
         conscription: dict[str, int] | None = None,
         *,
         politics: dict[str, tuple[list[str], list[tuple[str, int]], str | None]] | None = None,
         coastal: set[str] | None = None,
         law_ids: dict[str, str] | None = None,
         companies: dict[str, list[tuple[str, str, str | None]]] | None = None) -> Plan:
    """What to emit. Raises :class:`OwnershipError` for a defined owner whose culture
    has no starting-technology preset, or (when ``laws`` is given) one with no entry in it, or a
    ``conscription`` level on a tag that is not decentralized (or when ``country_types`` is not given).

    ``politics`` (``country_config.starting_politics``) switches a tag with a package to the full layout (no politics
    effect, #6638 phase B); a tag with starting laws but no package then raises. ``coastal``
    (:func:`load_coastal_owners`) drops the navy line of a package tag outside it, and needs ``law_ids``
    (``{law id: law group}``) to find that line. ``None`` keeps the old shape for every tag. ``companies``
    (``country_config.starting_companies``) appends each start company to a package tag's block; one on a tag with no
    package raises."""
    blocks: list[tuple[str, list[str]]] = []
    held: list[str] = []
    navy_omitted: list[str] = []
    swaps: list[tuple[str, str]] = []
    if coastal is not None and law_ids is None:
        raise OwnershipError("plan(coastal=...) needs law_ids to find the navy law line")
    for tag in sorted(owner_tags(ownership_doc)):
        if tag not in cultures:
            held.append(tag)
            continue
        tech = tech_effect(tag, cultures[tag])
        techs = [f"{ADD_TECH} = {x}" for x in (extras or {}).get(tag, [])]
        package = politics is not None and tag in politics
        tag_laws: list[str] = []
        if laws is not None:
            if tag in laws:
                tag_laws = list(laws[tag])
            elif tag == "UNO":
                tag_laws = [SLAVERY_BANNED]   # the engine default, written out
            else:
                raise OwnershipError(f"c:{tag}: no starting laws in mapgen/config/country_history "
                                     f"(every defined owner needs an entry)")
            if politics is not None and not package and tag != "UNO":
                raise OwnershipError(f"c:{tag}: starting laws but no politics package (ruling IGs, institutions) "
                                     f"in mapgen/config/country_history")
        if laws is not None and preset_techs is not None and trade_gate:
            have = (preset_techs.get(tech, set()) if tech else set()) | set((extras or {}).get(tag, []))
            if trade_gate not in have:
                gated = [law for law in tag_laws if law in TRADE_GATED_LAWS]
                if gated:   # locked without the gate tech: replaced in place, never a second trade-group line
                    tag_laws = [ISOLATIONISM if law in TRADE_GATED_LAWS else law for law in tag_laws]
                    swaps += [(tag, law) for law in gated]
                elif not package and ISOLATIONISM not in tag_laws:
                    tag_laws = [*tag_laws, ISOLATIONISM]   # the politics effect sets Mercantilism, locked here
        if package and coastal is not None and tag not in coastal:
            kept = [law for law in tag_laws if law_ids.get(law) != NAVY_GROUP]
            if len(kept) != len(tag_laws):
                navy_omitted.append(tag)
            tag_laws = kept
        decentralized = (country_types or {}).get(tag) == DECENTRALIZED
        conscript: list[str] = []
        if conscription and tag in conscription:
            if not decentralized:
                raise OwnershipError(f"c:{tag}: native_conscription is set but the tag is not a decentralized "
                                     f"country (country_type {(country_types or {}).get(tag)!r}); the effect "
                                     f"only acts on decentralized countries")
            conscript = [f"{CONSCRIPTION_EFFECT}{conscription[tag]}"]
        tax: list[str] = []
        if budget is not None and tag in budget and not decentralized:
            level, goods = budget[tag]
            if level not in TAX_LEVELS:
                raise OwnershipError(f"c:{tag}: tax_level {level!r} is not one of {', '.join(TAX_LEVELS)}")
            tax = [f"{SET_TAX_LEVEL}{level}"] + [f"{ADD_TAXED_GOODS}{g}" for g in goods]
        law_lines = [f"{ACTIVATE_LAW}{law}" for law in tag_laws]
        tech_lines = ([tech] if tech else []) + techs + conscript
        firms = (companies or {}).get(tag, [])
        if firms and not package:
            raise OwnershipError(f"c:{tag}: start companies but no politics package in mapgen/config/country_history")
        if package:
            igs, institutions, election = politics[tag]
            blocks.append((tag, ([f"{SET_ELECTION}{election}"] if election else [])
                           + [RULING_IG.format(ig) for ig in igs] + tech_lines + tax + law_lines
                           + [SET_INSTITUTION.format(i, lvl) for i, lvl in institutions]
                           + [line for cid, state, est in firms
                              for line in (f"{ADD_COMPANY}{cid}",
                                           COMPANY_BLOCK.format(cid, COMPANY_DATE.format(est) if est else "", state))]))
        else:
            blocks.append((tag, tech_lines + [POLITICS_EFFECT] + tax + law_lines))
    return Plan(blocks=blocks, held_back=held, navy_omitted=navy_omitted, trade_swaps=swaps)


_LOC_NAME = re.compile(r'^\s*([A-Z][A-Z0-9]{2}):\d*\s+"([^"]*)"', re.M)
_BAD_FILE_CHARS = re.compile(r'[<>:"/\|?*\x00-\x1f]')


def load_country_names(localization_dir: Path) -> dict[str, str]:
    """``{TAG: display name}`` from the ``TAG:0 "Name"`` lines of the English ``*.yml`` under ``localization/`` (new loc and ``replace/``)."""
    out: dict[str, str] = {}
    for path in sorted(Path(localization_dir).rglob("*.yml")):
        if "english" not in path.parts:
            continue
        for tag, name in _LOC_NAME.findall(path.read_text(encoding="utf-8-sig")):
            out.setdefault(tag, name)
    return out


def file_name(tag: str, names: dict[str, str]) -> str:
    """``dah - dahomey.txt`` for ``DAH`` -- vanilla's file-per-country layout; just
    ``dah.txt`` when the tag has no localized name."""
    name = _BAD_FILE_CHARS.sub("", names.get(tag, "")).strip().lower()
    return f"{tag.lower()} - {name}.txt" if name else f"{tag.lower()}.txt"


def render_file(tag: str, effects: list[str]) -> str:
    """One tag's history file (no BOM, LF)."""
    lines = [HEADER.rstrip("\n"), "COUNTRIES = {", f"\tc:{tag} ?= {{"]
    lines += [f"\t\t{e}" if " = " in e else f"\t\t{e} = yes" for e in effects]
    lines += ["\t}", "}"]
    return "\n".join(lines) + "\n"


def render(blocks: list[tuple[str, list[str]]], names: dict[str, str]) -> dict[str, str]:
    """``{file name: text}`` for every planned block."""
    return {file_name(tag, names): render_file(tag, effects) for tag, effects in blocks}


# ---------------------------------------------------------------------------
# Validate the emitted file
# ---------------------------------------------------------------------------

def _canonical(tech: str, law: str, lvl: str, good: str, ig: str, inst: str, inst_lvl: str, election: str,
               add_co: str, co: str, co_date: str, co_state: str, eff: str) -> str:
    """The plan's string for one :data:`_EFFECT_USE` match (whitespace folded to the emitted form)."""
    if add_co:
        return f"{ADD_COMPANY}{add_co}"
    if co:
        return COMPANY_BLOCK.format(co, COMPANY_DATE.format(co_date) if co_date else "", co_state)
    if tech:
        return f"{ADD_TECH} = {tech}"
    if law:
        return f"{ACTIVATE_LAW}{law}"
    if lvl:
        return f"{SET_TAX_LEVEL}{lvl}"
    if good:
        return f"{ADD_TAXED_GOODS}{good}"
    if ig:
        return RULING_IG.format(ig)
    if inst:
        return SET_INSTITUTION.format(inst, inst_lvl)
    if election:
        return f"{SET_ELECTION}{election}"
    return eff


def parse_history_text(text: str) -> list[tuple[str, list[str]]]:
    """``[(tag, [effect, ...])]`` in file order (duplicates kept). Comments ignored."""
    text = sh._strip_comments(text.lstrip("﻿"))
    out: list[tuple[str, list[str]]] = []
    idx = 0
    while True:
        m = _BLOCK.search(text, idx)
        if not m:
            break
        open_idx = text.index("{", m.end() - 1)
        close_idx = sh._match_brace(text, open_idx)
        out.append((m.group(1), [_canonical(*g) for g in _EFFECT_USE.findall(text[open_idx + 1:close_idx])]))
        idx = close_idx + 1
    return out


def check(texts: dict[str, str] | None, ownership_doc: dict, cultures: dict[str, tuple[str, ...]],
          effect_names: set[str], names: dict[str, str],
          extras: dict[str, list[str]] | None = None,
          tech_ids: set[str] | None = None,
          laws: dict[str, list[str]] | None = None,
          law_ids: dict[str, str] | None = None,
          preset_techs: dict[str, set[str]] | None = None,
          trade_gate: str | None = None,
          budget: dict[str, tuple[str, list[str]]] | None = None,
          country_types: dict[str, str | None] | None = None,
          conscription: dict[str, int] | None = None,
          *,
          politics: dict[str, tuple[list[str], list[tuple[str, int]], str | None]] | None = None,
          coastal: set[str] | None = None,
          companies: dict[str, list[tuple[str, str, str | None]]] | None = None) -> tuple[list[str], list[str]]:
    """Validate the emitted files (``{file name: text}``). Returns ``(errors, held_back)``;
    ``held_back`` lists JSON owners with no definition (the caller decides whether that is
    an error). ``politics``, ``coastal`` and ``companies`` are :func:`plan`'s (``coastal`` reuses ``law_ids``)."""
    try:
        p = plan(ownership_doc, cultures, extras, laws, preset_techs, trade_gate, budget, country_types, conscription,
                 politics=politics, coastal=coastal, law_ids=law_ids, companies=companies)
    except OwnershipError as exc:
        return [str(exc)], []
    if not texts:
        return ["common/history/countries has no files -- run generate_country_history.py"], p.held_back
    errors: list[str] = []
    seen: dict[str, int] = {}
    for fname, text in sorted(texts.items()):
        try:
            parsed = parse_history_text(text)
        except OwnershipError as exc:
            errors.append(f"history/countries/{fname}: {exc}")
            continue
        for tag, effects in parsed:
            seen[tag] = seen.get(tag, 0) + 1
            if fname != file_name(tag, names) or len(parsed) != 1:
                errors.append(f"c:{tag}: lives in {fname}, expected one block per file in {file_name(tag, names)}")
            if tag not in cultures:
                errors.append(f"c:{tag}: no (non-dynamic) common/country_definitions entry")
            groups: dict[str, str] = {}
            for e in effects:
                if e.startswith(ACTIVATE_LAW):
                    law = e[len(ACTIVATE_LAW):]
                    if law_ids is None:
                        continue
                    if law not in law_ids:
                        errors.append(f"c:{tag}: {e} names no law in common/laws")
                    elif law_ids[law] in groups:
                        errors.append(f"c:{tag}: {law} and {groups[law_ids[law]]} are both in {law_ids[law]}")
                    else:
                        groups[law_ids[law]] = law
                elif e.startswith((SET_TAX_LEVEL, ADD_TAXED_GOODS) + PACKAGE_PREFIXES):
                    continue   # compared byte for byte against the plan below
                elif e.startswith(ADD_TECH + " = "):
                    if tech_ids is not None and e.split(" = ", 1)[1] not in tech_ids:
                        errors.append(f"c:{tag}: {e} names no technology in common/technology")
                elif e not in effect_names:
                    errors.append(f"c:{tag}: {e} is not a scripted effect in common/scripted_effects")
    for tag, n in sorted(seen.items()):
        if n > 1:
            errors.append(f"c:{tag}: appears {n} times in the country history")
    expected = {tag for tag, _ in p.blocks}
    for tag in sorted(expected - set(seen)):
        errors.append(f"c:{tag}: owns a state but has no country history block -- regenerate")
    for tag in sorted(set(seen) - expected - {t for t in seen if t not in cultures}):
        errors.append(f"c:{tag}: has a country history block but owns no state -- regenerate")
    if not errors:
        want = render(p.blocks, names)
        for fname, text in sorted(texts.items()):
            if sh.normalize_text(text) != want[fname]:
                errors.append(f"history/countries/{fname} differs from what the generator emits (culture or effect changed) -- regenerate")
    return errors, p.held_back


def load_history_dir(history_dir: Path) -> dict[str, str]:
    """``{file name: text}`` for every ``*.txt`` in the country history folder."""
    d = Path(history_dir)
    return {p.name: p.read_bytes().decode("utf-8") for p in sorted(d.glob("*.txt"))} if d.is_dir() else {}
