"""Cross-file reference checker for the whole mod (board #12156).

Lists (a) references to ids nothing defines (*dangling*) and (b) mod definitions
and loc keys nothing refers to (*unused*). Read-only: it reads the mod tree and
the vanilla install and writes nothing; ``validate_references.py`` is the CLI.

Inventory: what each kind resolves against and where it is referenced
(:data:`KINDS` is the machine form of this table)::

    kind               defined in                                referenced by (scanned)
    state              map_data/state_regions/*.txt              s:, home_region =, capital =, bare STATE_* tokens
    province           state files + provinces_index.json        xRRGGBB in script, default.map, adjacencies.csv
    tag                common/country_definitions                c:TAG; bare tags in mapgen/config JSON
    culture            common/cultures                           cu:
    religion           common/religions                          rel:
    strategic_region   common/strategic_regions                  sr:
    journal_entry      common/journal_entries                    je:
    ideology           common/ideologies                         ideology:
    law_type           common/laws                               law_type:
    interest_group     common/interest_groups                    ig:
    goods              common/goods                              g:
    building           common/buildings                          bt:
    institution        common/institutions                       institution:
    principle_group    common/power_bloc_principle_groups        principle_group:
    pop_type           common/pop_types                          pop_type:
    amendment_type     common/amendments                         amendment_type:
    character_template common/character_templates                template =, has_template =
    event              events/** (ns.N = {)                      trigger_event, id =, on_action events / random_events
    loc                localization/**/*.yml (+ vanilla english) desc / title / flavor / custom_tooltip fields
    scripted_trigger, scripted_effect, script_value, static_modifier, modifier_type
                       their common/ folders                     (unused check only: token referrers)
    hub name           HUB_NAME_<STATE>_<slot> loc keys          (unused check: a live state's slot)

"Defined" is the mod's top-level keys in the owning folder, plus vanilla's for a
folder that ``.metadata/metadata.json`` ``replace_paths`` does not blank,
excluding vanilla files the mod overrides by the same relative path (they
contribute neither definitions nor referrers).

References are read from ``.txt``/``.gui``/``.gfx`` under ``common/``, ``events/``
and ``gui/``, from ``map_data/default.map`` and ``adjacencies.csv``, and from
``mapgen/config/**/*.{json,csv}``. The gitignored generated
``common/history/{states,pops,population,countries,buildings,military_formations}``
are referrers only, so a clean clone and a regenerated tree report the same
dangling references (their own ``--check`` gates validate them).

A ``STATE_*`` token is a state reference unless it is a loc key that is not a
state name (state names: vanilla's ``mapgen/config/vanilla_state_loc_keys.txt``
plus the mod's generated ``states_l_english.yml``). That drops
``STATE_VALUE_*``, ``STATE_RELIGION_LAW`` and the like without a hand list.
Tokens touching ``$`` (macros) are skipped.

Classes of a dangling reference: ``live`` (script); in a comment ``neutralized``
(a port or neutralization record: the comment, or the paragraph of whole-line
comments it sits in, holds one of :data:`RESTORATION_MARKERS`: ``was:``,
``removed``, ``dropped``, ``stripped``, ``neutralized``, ``replaced``,
``real-world``, ``vanilla``), ``vanilla-origin`` (the line occurs in
vanilla's same-path file), ``vanilla-cited`` (a vanilla state key) or ``stale``;
in config ``prose`` (a note/source/why/comment/reason field or column) or
``label`` (``hub_worksheet.json`` ``state``); and ``allowlisted`` when a row of
``mapgen/config/reference_allowlist.json`` covers it (the original class is kept).

Unused definitions: referrers are live mod code (``common/``, ``events/``,
``gui/``, ``gfx/``, ``interface/``), merged vanilla script and vanilla ``gui/``,
``gfx/``, ``interface/``, loc values (``$KEY$``, ``concept_*``, ``'key'``),
``mapgen/config`` and string literals in ``mapgen/**/*.py`` (generators emit
script). Counted, never listed: vanilla-named definitions (restoration
doctrine), static modifiers and modifier types vanilla ships, strategic regions
and convention-referenced ids (``D00``-``D99``; culture and religion
``*_standard_of_living|cultural_acceptance|fervor_target_modifier_{positive,negative}``;
loc keys for a defined or used id plus ``_desc``/``_name``/``_adj``/``_ADJ``/``_title``/
``_tooltip``/``_tt``/``_effect``/``_flavor``/``_reason`` (a journal entry's objective text); ``STATE_*`` loc for a live state;
``HUB_NAME_<STATE>_<slot>`` for a live state's slot; ``TAG``/``TAG_ADJ`` for a
defined tag, a ``planning/tag_registry.md`` row or a legend ``proposed`` tag; loc
keys that override a vanilla key). Events are listed even when vanilla-named.
"""
from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from . import text_checks

# --------------------------------------------------------------------------- tree

SCRIPT_SUFFIXES = (".txt", ".gui", ".gfx")
#: Generated, gitignored history folders: referrers only (see module docstring).
GENERATED_HISTORY = tuple(f"common/history/{d}" for d in
                          ("states", "pops", "population", "countries", "buildings", "military_formations"))
STATE_LOC_FILE_NAME = "states_l_english.yml"
ALLOWLIST_REL = "mapgen/config/reference_allowlist.json"
VANILLA_STATE_KEYS_REL = "mapgen/config/vanilla_state_loc_keys.txt"
#: Files whose own literals would mask findings (the checker and its CLI).
SELF_FILES = ("mapgen/worldgen/references.py", "mapgen/worldgen/text_checks.py", "mapgen/validate_references.py")
#: Vanilla text files larger than this are skipped as referrers (map object dumps).
MAX_VANILLA_BYTES = 3_000_000
#: Merged vanilla folders that are pure portrait data (no script ids): not read as referrers.
VANILLA_DATA_FOLDERS = ("common/dna_data/", "common/ethnicities/", "common/genes/")


class Tree:
    """A read-only file tree keyed by POSIX relative path."""

    def files(self, prefix: str, suffixes: tuple[str, ...]) -> list[str]:  # pragma: no cover - interface
        raise NotImplementedError

    def read(self, rel: str) -> str | None:  # pragma: no cover - interface
        raise NotImplementedError

    def exists(self, rel: str) -> bool:
        return self.read(rel) is not None

    def raw(self, rel: str, limit: int | None = None) -> bytes | None:  # pragma: no cover - interface
        """The file's bytes (BOM kept), or its first ``limit`` bytes."""
        raise NotImplementedError


class DiskTree(Tree):
    def __init__(self, root: Path, max_bytes: int | None = None,
                 cache_prefixes: tuple[str, ...] | None = None) -> None:
        self.root = root
        self.max_bytes = max_bytes
        #: Only files under these prefixes are kept in memory (None: every file).
        self.cache_prefixes = cache_prefixes
        self._cache: dict[str, str | None] = {}

    def files(self, prefix: str, suffixes: tuple[str, ...]) -> list[str]:
        base = self.root / prefix
        if base.is_file():
            return [prefix] if base.suffix in suffixes else []
        if not base.is_dir():
            return []
        out = []
        for p in base.rglob("*"):
            if p.suffix in suffixes and p.is_file() and ".venv" not in p.parts and "__pycache__" not in p.parts:
                if self.max_bytes is not None and p.stat().st_size > self.max_bytes:
                    continue
                out.append(p.relative_to(self.root).as_posix())
        return sorted(out)

    def read(self, rel: str) -> str | None:
        if rel in self._cache:
            return self._cache[rel]
        try:
            text = (self.root / rel).read_bytes().decode("utf-8-sig", errors="replace")
        except OSError:
            text = None
        if self.cache_prefixes is None or rel.startswith(self.cache_prefixes):
            self._cache[rel] = text
        return text

    def exists(self, rel: str) -> bool:
        return (self.root / rel).is_file()

    def raw(self, rel: str, limit: int | None = None) -> bytes | None:
        try:
            with open(self.root / rel, "rb") as fh:
                return fh.read() if limit is None else fh.read(limit)
        except OSError:
            return None


class MemTree(Tree):
    """In-memory tree for the self-test."""

    def __init__(self, files: dict[str, str]) -> None:
        self._files = dict(files)

    def files(self, prefix: str, suffixes: tuple[str, ...]) -> list[str]:
        pre = prefix.rstrip("/")
        return sorted(k for k in self._files
                      if (k == pre or k.startswith(pre + "/")) and Path(k).suffix in suffixes)

    def read(self, rel: str) -> str | None:
        t = self._files.get(rel)
        return None if t is None else t.lstrip("﻿")

    def raw(self, rel: str, limit: int | None = None) -> bytes | None:
        t = self._files.get(rel)
        if t is None:
            return None
        b = t.encode("utf-8")
        return b if limit is None else b[:limit]


# --------------------------------------------------------------------------- kinds

@dataclass(frozen=True)
class Kind:
    name: str
    folder: str | None     # owning definition folder (None: special)
    prefix: str | None     # the scope-link prefix, e.g. "cu"


#: Every kind with a definition folder. ``prefix`` kinds are checked for dangling links.
KINDS: tuple[Kind, ...] = (
    Kind("tag", "common/country_definitions", "c"),
    Kind("culture", "common/cultures", "cu"),
    Kind("religion", "common/religions", "rel"),
    Kind("strategic_region", "common/strategic_regions", "sr"),
    Kind("journal_entry", "common/journal_entries", "je"),
    Kind("ideology", "common/ideologies", "ideology"),
    Kind("law_type", "common/laws", "law_type"),
    Kind("interest_group", "common/interest_groups", "ig"),
    Kind("goods", "common/goods", "g"),
    Kind("building", "common/buildings", "bt"),
    Kind("institution", "common/institutions", "institution"),
    Kind("principle_group", "common/power_bloc_principle_groups", "principle_group"),
    Kind("pop_type", "common/pop_types", "pop_type"),
    Kind("amendment_type", "common/amendments", "amendment_type"),
    Kind("character_template", "common/character_templates", None),
    Kind("scripted_trigger", "common/scripted_triggers", None),
    Kind("scripted_effect", "common/scripted_effects", None),
    Kind("script_value", "common/script_values", None),
    Kind("static_modifier", "common/static_modifiers", None),
    Kind("modifier_type", "common/modifier_type_definitions", None),
)
KIND_BY_PREFIX = {k.prefix: k.name for k in KINDS if k.prefix}
#: Kinds whose unused definitions are listed (others are only counted).
UNUSED_KINDS = ("tag", "culture", "religion", "ideology", "journal_entry", "character_template",
                "scripted_trigger", "scripted_effect", "script_value", "static_modifier", "modifier_type",
                "strategic_region", "event", "loc")
#: Kinds where a vanilla-named mod definition is restored content (counted, not listed).
VANILLA_NAMED_COUNTED = frozenset(UNUSED_KINDS) - {"event", "loc"}

LOC_SUFFIXES = ("_desc", "_name", "_adj", "_ADJ", "_title", "_tooltip", "_tt", "_effect", "_flavor", "_reason")
HUB_SLOTS = ("city", "port", "farm", "mine", "wood")
PROSE_JSON_FIELDS = frozenset({"_comment", "comment", "note", "notes", "source", "why", "reason"})
PROSE_CSV_WORDS = ("note", "source", "why", "comment")
#: (file, field) whose string values are labels, not references.
LABEL_JSON_FIELDS = {("mapgen/config/hub_worksheet.json", "state")}

# --------------------------------------------------------------------------- regexes

_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9_$])(" + "|".join(sorted((re.escape(p) for p in KIND_BY_PREFIX), key=len, reverse=True))
    + r"):([A-Za-z0-9_$]+)")
_S_LINK_RE = re.compile(r"(?<![A-Za-z0-9_$])s:(STATE_[A-Za-z0-9_$]+)")
_STATE_RE = re.compile(r"(?<![A-Za-z0-9_$:])STATE_[A-Z0-9_]*[A-Z0-9](?![A-Za-z0-9_$])")
_PROV_RE = re.compile(r"(?<![A-Za-z0-9_])x[0-9A-Fa-f]{6}(?![A-Za-z0-9_])")
_TEMPLATE_RE = re.compile(r"(?<![A-Za-z0-9_])(?:has_)?template\s*=\s*\"?([A-Za-z0-9_$]+)")
_VIA_RE = re.compile(r"(?<![A-Za-z0-9_])(home_region|capital)\s*=\s*(STATE_[A-Z0-9_]+)")
_EVENT_TOKEN = re.compile(r"(?<![A-Za-z0-9_.:])([a-z][a-z0-9_]*\.\d+)(?![A-Za-z0-9_.])")
_EVENT_SINGLE = re.compile(r"(?<![A-Za-z0-9_])(?:trigger_event\s*=\s*(?:\{\s*id\s*=\s*)?|id\s*=\s*)"
                           r"([a-z][a-z0-9_]*\.\d+)(?![A-Za-z0-9_.])")
_EVENT_BLOCK = re.compile(r"(?<![A-Za-z0-9_])(?:random_)?events\s*=\s*\{")
_EVENT_DEF = re.compile(r"^\s*([a-z][a-z0-9_]*\.\d+)\s*=\s*\{")
_LOC_FIELD = re.compile(r"(?<![A-Za-z0-9_])(desc|title|flavor|custom_tooltip)\s*=\s*\"?([A-Za-z][A-Za-z0-9_.]*)\"?"
                        r"(?=\s|$|\})")
_TOP_KEY = re.compile(r"^\s*(?:REPLACE:|INJECT:|TRY_INJECT:|REPLACE_OR_CREATE:|TRY_REPLACE:)?"
                      r"([A-Za-z0-9_.\-']+)\s*[?]?=")
_LOC_LINE = re.compile(r"^\s*([A-Za-z0-9_.\-']+):\d*\s*\"(.*)$")
_TOKEN = re.compile(r"[A-Za-z_@][A-Za-z0-9_.:'\-]*")
_PY_STRING = re.compile(r"\"([^\"\\\n]*(?:\\.[^\"\\\n]*)*)\"|'([^'\\\n]*(?:\\.[^'\\\n]*)*)'")
_LOC_VALUE_REFS = (re.compile(r"\$([A-Za-z0-9_.\-']+)\$"), re.compile(r"(concept_[A-Za-z0-9_]+)"),
                   re.compile(r"'([A-Za-z0-9_.\-]+)'"))
_HUB_SLOT_LINE = re.compile(r"(?m)^\s*(city|port|farm|mine|wood)\s*=\s*\"?x[0-9A-Fa-f]{6}")
_REGISTRY_ROW = re.compile(r"^\|\s*([A-Z][A-Z0-9]{2})\s*\|", re.M)
_BARE_TAG = re.compile(r"^[A-Z][A-Z0-9]{2}$")
_SM_CONVENTION = re.compile(r"^(.+)_(standard_of_living|cultural_acceptance|fervor_target)_modifier_(positive|negative)$")
_DYNAMIC_TAG = re.compile(r"^D\d\d$")


def split_comment(line: str) -> tuple[str, str]:
    """``(code, comment)``: split on the first ``#`` outside double quotes."""
    i = line.find("#")
    if i < 0:
        return line, ""
    if '"' not in line[:i]:
        return line[:i], line[i:]
    inq = False
    for i, ch in enumerate(line):
        if ch == '"':
            inq = not inq
        elif ch == "#" and not inq:
            return line[:i], line[i:]
    return line, ""


def top_keys(text: str) -> list[tuple[str, int]]:
    """``(key, line)`` for every depth-0 ``key = ...`` of a Clausewitz file (``@`` constants skipped)."""
    out = []
    depth = 0
    for n, raw in enumerate(text.splitlines(), 1):
        code, _ = split_comment(raw)
        if depth == 0:
            m = _TOP_KEY.match(code)
            if m and not m.group(1).startswith("@"):
                out.append((m.group(1), n))
        depth += code.count("{") - code.count("}")
        depth = max(depth, 0)
    return out


def tokens(text: str, code_only: bool = True) -> Counter:
    """Token counts of a script text's code parts; ``a:b`` also counts ``b``."""
    c: Counter = Counter()
    for raw in text.splitlines():
        code = split_comment(raw)[0] if code_only else raw
        for t in _TOKEN.findall(code):
            c[t] += 1
            if ":" in t:
                c[t.rsplit(":", 1)[1]] += 1
    return c


def py_literal_tokens(text: str) -> Counter:
    c: Counter = Counter()
    for m in _PY_STRING.finditer(text):
        s = m.group(1) if m.group(1) is not None else m.group(2)
        for t in _TOKEN.findall(s):
            c[t] += 1
            if ":" in t:
                c[t.rsplit(":", 1)[1]] += 1
    return c


# --------------------------------------------------------------------------- findings

@dataclass
class Finding:
    category: str          # "dangling" | "unused" | "text" (text_checks.py, #14003)
    kind: str
    ident: str
    file: str
    line: int
    cls: str               # final class ("allowlisted" when covered; a text finding's is "error" or "warning")
    via: str = ""          # how it was referenced (s:, home_region, token, ...); a text finding's detail
    orig_cls: str = ""     # class before the allowlist
    reason: str = ""       # allowlist reason, when covered

    def as_dict(self) -> dict:
        return {"category": self.category, "kind": self.kind, "id": self.ident, "file": self.file,
                "line": self.line, "class": self.cls, "via": self.via,
                "orig_class": self.orig_cls or self.cls, "reason": self.reason}

    def where(self) -> str:
        return f"{self.file}:{self.line}" if self.line else self.file


@dataclass
class Result:
    findings: list[Finding] = field(default_factory=list)
    counts: dict[str, Counter] = field(default_factory=dict)     # unused count-only buckets per kind
    defined: dict[str, int] = field(default_factory=dict)        # definitions per kind
    unmatched_allowlist: list[dict] = field(default_factory=list)
    allowlist_errors: list[str] = field(default_factory=list)

    def errors(self) -> list[Finding]:
        return [f for f in self.findings if (f.category == "dangling" and f.cls == "live")
                or (f.category == "text" and f.cls == text_checks.ERROR)]

    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.cls in ("stale", "label", "unused")
                or (f.category == "text" and f.cls == text_checks.WARNING)]


# --------------------------------------------------------------------------- scanner

class Scanner:
    def __init__(self, mod: Tree, van: Tree) -> None:
        self.mod = mod
        self.van = van
        meta = json.loads(mod.read(".metadata/metadata.json") or "{}")
        self.replaced = set(meta.get("game_custom_data", {}).get("replace_paths", []))
        self.defs: dict[str, dict[str, tuple[str, int]]] = defaultdict(dict)   # kind -> id -> first site (mod)
        self.def_sites: Counter = Counter()                                   # id -> mod def sites in code
        self.van_defs: dict[str, set[str]] = defaultdict(set)                 # kind -> merged vanilla ids
        self.van_named: dict[str, set[str]] = defaultdict(set)                # kind -> every vanilla id (blanked too)
        self.findings: list[Finding] = []

    # ---- helpers
    def blanked(self, rel_dir: str) -> bool:
        return rel_dir in self.replaced

    def vanilla_loaded(self, rel: str) -> bool:
        """A vanilla file loads when its folder is not blanked and the mod has no same-path file."""
        return not self.blanked(rel.rsplit("/", 1)[0]) and not self.mod.exists(rel)

    def mod_code_files(self) -> list[str]:
        out = []
        for sub in ("common", "events", "gui"):
            out += [f for f in self.mod.files(sub, SCRIPT_SUFFIXES)
                    if not f.startswith(GENERATED_HISTORY) and not f.endswith(".md")]
        return out

    # ---- definitions
    def load_definitions(self) -> None:
        for k in KINDS:
            for rel in self.mod.files(k.folder, (".txt",)):
                for key, n in top_keys(self.mod.read(rel) or ""):
                    self.defs[k.name].setdefault(key, (rel, n))
                    self.def_sites[key] += 1
            for rel in self.van.files(k.folder, (".txt",)):
                keys = [key for key, _n in top_keys(self.van.read(rel) or "")]
                self.van_named[k.name].update(keys)
                if self.vanilla_loaded(rel):
                    self.van_defs[k.name].update(keys)
        # states and their hub slots
        self.state_slots: dict[str, set[str]] = {}
        for rel in self.mod.files("map_data/state_regions", (".txt",)):
            text = self.mod.read(rel) or ""
            for key, n, body in _state_blocks(text):
                self.defs["state"].setdefault(key, (rel, n))
                self.state_slots[key] = set(_HUB_SLOT_LINE.findall(body))
        # provinces
        provs: set[str] = set()
        for rel in self.mod.files("map_data/state_regions", (".txt",)):
            provs |= {_norm_prov(p) for p in _PROV_RE.findall(split_code(self.mod.read(rel) or ""))}
        idx = self.mod.read("mapgen/derived/provinces_index.json")
        if idx:
            for cell in json.loads(idx).get("cells", []):
                if cell.get("hex"):
                    provs.add(_norm_prov(cell["hex"]))
        self.provinces = provs
        # events
        for rel in self.mod.files("events", (".txt",)):
            for n, raw in enumerate((self.mod.read(rel) or "").splitlines(), 1):
                m = _EVENT_DEF.match(split_comment(raw)[0])
                if m:
                    self.defs["event"].setdefault(m.group(1), (rel, n))
                    self.def_sites[m.group(1)] += 1
        for rel in self.van.files("events", (".txt",)):
            if self.vanilla_loaded(rel):
                self.van_defs["event"] |= {m.group(1) for raw in (self.van.read(rel) or "").splitlines()
                                           if (m := _EVENT_DEF.match(split_comment(raw)[0]))}
        # loc
        self.loc_defs: dict[str, tuple[str, int]] = {}
        self.loc_values: list[str] = []
        for rel in self.mod.files("localization", (".yml",)):
            for n, raw in enumerate((self.mod.read(rel) or "").splitlines(), 1):
                m = _LOC_LINE.match(raw)
                if m and not raw.lstrip().startswith("#"):
                    self.loc_defs.setdefault(m.group(1), (rel, n))
                    self.loc_values.append(m.group(2))
        self.van_loc: set[str] = set()
        for rel in self.van.files("localization/english", (".yml",)):
            for raw in (self.van.read(rel) or "").splitlines():
                m = _LOC_LINE.match(raw)
                if m and not raw.lstrip().startswith("#"):
                    self.van_loc.add(m.group(1))
                    self.loc_values.append(m.group(2))
        vs = self.mod.read(VANILLA_STATE_KEYS_REL) or ""
        self.vanilla_state_keys = {ln.strip() for ln in vs.splitlines()
                                   if ln.strip() and not ln.lstrip().startswith("#")}
        mod_state_names = {k for k, (rel, _n) in self.loc_defs.items() if rel.endswith("/" + STATE_LOC_FILE_NAME)}
        self.non_state_loc = (set(self.loc_defs) | self.van_loc) - self.vanilla_state_keys - mod_state_names

    def is_defined(self, kind: str, ident: str) -> bool:
        if kind == "province":
            return ident in self.provinces
        return ident in self.defs[kind] or ident in self.van_defs[kind]

    # ---- dangling references
    def add_ref(self, kind: str, ident: str, rel: str, line: int, cls: str, via: str) -> None:
        if "$" in ident:
            return
        if kind == "loc":
            if ident in self.loc_defs or ident in self.van_loc:
                return
        elif kind == "tag" and via == "bare":
            if self.is_defined("tag", ident) or ident in self.planned_tags:
                return
        elif self.is_defined(kind, ident):
            return
        self.findings.append(Finding("dangling", kind, ident, rel, line, cls, via))

    def state_tokens(self, part: str) -> list[tuple[str, str]]:
        out = []
        vias = {m.group(2): m.group(1) for m in _VIA_RE.finditer(part)}
        for m in _STATE_RE.finditer(part):
            tok = m.group(0)
            if tok in self.non_state_loc:
                continue
            out.append((tok, vias.get(tok, "token")))
        return out

    def scan_script(self, rel: str, text: str, events: bool = True, loc_fields: bool = True) -> None:
        van_lines: set[str] | None = None
        ev_depth: int | None = None
        depth = 0
        lines = text.splitlines()
        records = restoration_record_lines(lines)
        for n, raw in enumerate(lines, 1):
            code, com = split_comment(raw)
            for part, live in ((code, True), (com, False)):
                if not part.strip():
                    continue
                if live:
                    cls = "live"
                else:
                    if n - 1 in records:
                        cls = "neutralized"
                    else:
                        if van_lines is None:
                            van_lines = {ln.strip() for ln in (self.van.read(rel) or "").splitlines()}
                        cls = "vanilla-origin" if raw.strip() in van_lines else "stale"
                for m in _PREFIX_RE.finditer(part):
                    self.add_ref(KIND_BY_PREFIX[m.group(1)], m.group(2), rel, n, cls, m.group(1) + ":")
                for m in _S_LINK_RE.finditer(part):
                    self.add_ref("state", m.group(1), rel, n, self._state_cls(cls, m.group(1)), "s:")
                for tok, via in self.state_tokens(part):
                    self.add_ref("state", tok, rel, n, self._state_cls(cls, tok), via)
                for p in _PROV_RE.findall(part):
                    self.add_ref("province", _norm_prov(p), rel, n, cls, "xRRGGBB")
                for m in _TEMPLATE_RE.finditer(part):
                    self.add_ref("character_template", m.group(1), rel, n, cls, "template")
                if events:
                    for m in _EVENT_SINGLE.finditer(part):
                        self.add_ref("event", m.group(1), rel, n, cls, "id")
                if loc_fields and live:
                    for m in _LOC_FIELD.finditer(part):
                        ident = m.group(2)
                        if ident in ("yes", "no") or "." in ident and not re.search(r"\.\d+\.[a-z]+$", ident):
                            continue
                        self.add_ref("loc", ident, rel, n, cls, m.group(1))
            # on_action / random event lists, live code only
            if events:
                if ev_depth is not None:
                    for m in _EVENT_TOKEN.finditer(code):
                        if not _EVENT_SINGLE.match(code, m.start()):
                            self.add_ref("event", m.group(1), rel, n, "live", "events")
                bm = _EVENT_BLOCK.search(code)
                if ev_depth is None and bm:
                    ev_depth = depth
                    tail = code[bm.end():]
                    for m in _EVENT_TOKEN.finditer(tail):
                        self.add_ref("event", m.group(1), rel, n, "live", "events")
                depth += code.count("{") - code.count("}")
                if ev_depth is not None and depth <= ev_depth:
                    ev_depth = None

    def _state_cls(self, cls: str, ident: str) -> str:
        if cls in ("stale", "vanilla-origin") and ident in self.vanilla_state_keys:
            return "vanilla-cited"
        return cls

    def scan_references(self) -> None:
        reg = self.mod.read("planning/tag_registry.md") or ""
        self.planned_tags = set(_REGISTRY_ROW.findall(reg))
        legend = self.mod.read("mapgen/config/state_ownership_legend.json")
        if legend:
            for tag, row in json.loads(legend).get("tags", {}).items():
                if isinstance(row, dict) and row.get("proposed"):
                    self.planned_tags.add(tag)
        for rel in self.mod_code_files():
            self.scan_script(rel, self.mod.read(rel) or "")
        for rel in ("map_data/default.map",):
            text = self.mod.read(rel)
            if text is not None:
                self.scan_script(rel, text, events=False, loc_fields=False)
        adj = self.mod.read("map_data/adjacencies.csv")
        if adj is not None:
            for n, raw in enumerate(adj.splitlines(), 1):
                cells = raw.split(";")
                for p in _PROV_RE.findall(";".join(cells[:4])):
                    self.add_ref("province", _norm_prov(p), "map_data/adjacencies.csv", n, "live", "xRRGGBB")
        for rel in self.mod.files("mapgen/config", (".json",)):
            if rel == ALLOWLIST_REL:
                continue
            try:
                doc = json.loads(self.mod.read(rel) or "null")
            except ValueError:
                continue
            text = self.mod.read(rel) or ""
            self._walk_json(doc, rel, text, "live", None)
        for rel in self.mod.files("mapgen/config", (".csv",)):
            self._scan_csv(rel, self.mod.read(rel) or "")

    def _json_line(self, text: str, s: str) -> int:
        i = text.find(s)
        return text.count("\n", 0, i) + 1 if i >= 0 else 0

    def _walk_json(self, obj, rel: str, text: str, cls: str, key: str | None) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                kc = cls
                if cls == "live":
                    if k.lower() in PROSE_JSON_FIELDS:
                        kc = "prose"
                    elif (rel, k) in LABEL_JSON_FIELDS:
                        kc = "label"
                self._json_string(k, rel, text, cls, is_key=True)
                self._walk_json(v, rel, text, kc, k)
        elif isinstance(obj, list):
            for v in obj:
                self._walk_json(v, rel, text, cls, key)
        elif isinstance(obj, str):
            self._json_string(obj, rel, text, cls, is_key=False)

    def _json_string(self, s: str, rel: str, text: str, cls: str, is_key: bool) -> None:
        for tok, via in self.state_tokens(s):
            self.add_ref("state", tok, rel, self._json_line(text, tok), cls, "config")
        if cls == "live" and _BARE_TAG.match(s):
            self.add_ref("tag", s, rel, self._json_line(text, f'"{s}"'), cls, "bare")
        for m in _PREFIX_RE.finditer(s):
            self.add_ref(KIND_BY_PREFIX[m.group(1)], m.group(2), rel, self._json_line(text, m.group(0)), cls,
                         m.group(1) + ":")

    def _scan_csv(self, rel: str, text: str) -> None:
        header: list[str] | None = None
        lines = text.splitlines()
        for n, raw in enumerate(lines, 1):
            if raw.lstrip().startswith("#"):
                for tok, via in self.state_tokens(raw):
                    self.add_ref("state", tok, rel, n, self._state_cls("stale", tok), "config")
                continue
            row = next(csv.reader(io.StringIO(raw)), [])
            if header is None:
                header = [h.lower() for h in row]
                continue
            for ci, cell in enumerate(row):
                col = header[ci] if ci < len(header) else ""
                cls = "prose" if any(w in col for w in PROSE_CSV_WORDS) else "live"
                for tok, via in self.state_tokens(cell):
                    self.add_ref("state", tok, rel, n, cls, "config")

    # ---- unused definitions
    def referrer_tokens(self) -> Counter:
        refs: Counter = Counter()
        for sub in ("common", "events", "gui", "gfx", "interface"):
            for rel in self.mod.files(sub, SCRIPT_SUFFIXES):
                refs.update(tokens(self.mod.read(rel) or ""))
        for key, n in self.def_sites.items():
            refs[key] -= n
        van: Counter = Counter()
        for sub in ("common", "events"):
            for rel in self.van.files(sub, (".txt",)):
                if self.vanilla_loaded(rel) and not rel.startswith(VANILLA_DATA_FOLDERS):
                    van.update(tokens(self.van.read(rel) or ""))
        for sub in ("gui", "gfx", "interface"):
            for rel in self.van.files(sub, SCRIPT_SUFFIXES):
                if not self.mod.exists(rel):
                    van.update(tokens(self.van.read(rel) or ""))
        refs.update(van)
        for v in self.loc_values:
            for rx in _LOC_VALUE_REFS:
                refs.update(rx.findall(v))
        for rel in self.mod.files("mapgen/config", (".json", ".csv")):
            if rel != ALLOWLIST_REL:
                refs.update(tokens(self.mod.read(rel) or "", code_only=False))
        for rel in self.mod.files("mapgen", (".py",)):
            if rel not in SELF_FILES:
                refs.update(py_literal_tokens(self.mod.read(rel) or ""))
        return refs

    def scan_unused(self) -> dict[str, Counter]:
        refs = self.referrer_tokens()
        used = lambda k: refs[k] > 0  # noqa: E731
        counts: dict[str, Counter] = defaultdict(Counter)
        cultures = set(self.defs["culture"]) | set(self.defs["religion"])
        for kind in UNUSED_KINDS:
            if kind == "loc":
                continue
            for ident, (rel, n) in sorted(self.defs[kind].items()):
                if used(ident):
                    counts[kind]["used"] += 1
                    continue
                if kind == "strategic_region":
                    counts[kind]["count-only"] += 1
                elif kind == "tag" and _DYNAMIC_TAG.match(ident):
                    counts[kind]["convention"] += 1
                elif kind in ("static_modifier", "modifier_type") and ident in self.van_named[kind]:
                    counts[kind]["vanilla-shipped"] += 1
                elif kind in VANILLA_NAMED_COUNTED and ident in self.van_named[kind]:
                    counts[kind]["vanilla-named"] += 1
                elif (kind == "static_modifier" and (m := _SM_CONVENTION.match(ident))
                      and m.group(1) in cultures):
                    counts[kind]["convention"] += 1
                else:
                    counts[kind]["listed"] += 1
                    self.findings.append(Finding("unused", kind, ident, rel, n, "unused"))
        # loc keys
        all_ids = set(refs) | {k for d in self.defs.values() for k in d} | {k for d in self.van_defs.values() for k in d}
        all_ids |= self.all_top_keys()
        tags = set(self.defs["tag"]) | self.planned_tags
        for key, (rel, n) in sorted(self.loc_defs.items()):
            bucket = self._loc_bucket(key, rel, refs, all_ids, tags)
            counts["loc"][bucket] += 1
            if bucket == "listed":
                self.findings.append(Finding("unused", "loc", key, rel, n, "unused"))
        return counts

    def all_top_keys(self) -> set[str]:
        out: set[str] = set()
        for rel in self.mod.files("common", (".txt",)):
            if not rel.startswith(GENERATED_HISTORY):
                out.update(k for k, _n in top_keys(self.mod.read(rel) or ""))
        for rel in self.van.files("common", (".txt",)):
            if self.vanilla_loaded(rel) and not rel.startswith(VANILLA_DATA_FOLDERS):
                out.update(k for k, _n in top_keys(self.van.read(rel) or ""))
        return out

    def _loc_bucket(self, key: str, rel: str, refs: Counter, all_ids: set[str], tags: set[str]) -> str:
        if refs[key] > 0:
            return "used"
        if key.startswith("HUB_NAME_"):
            for slot in HUB_SLOTS:
                if key.endswith("_" + slot):
                    st = key[len("HUB_NAME_"):-len(slot) - 1]
                    if st in self.defs["state"] and slot in self.state_slots.get(st, set()):
                        return "convention"
            return "listed"
        if rel.endswith("/" + STATE_LOC_FILE_NAME):
            return "convention" if key in self.defs["state"] else "listed"
        if _BARE_TAG.match(key) or (key.endswith("_ADJ") and _BARE_TAG.match(key[:-4])):
            if key.split("_")[0] in tags:
                return "convention"
        if key in all_ids:
            return "used"
        for suf in LOC_SUFFIXES:
            if key.endswith(suf) and key[:-len(suf)] in all_ids:
                return "convention"
        if key in self.van_loc:
            return "overrides-vanilla"
        return "listed"


#: Words that mark a comment as a port or neutralization record (#3662 ``was:``, #6573
#: ``removed:``, #3410 "dropped", "neutralized", ...): it names a gone id on purpose.
RESTORATION_MARKERS = re.compile(r"was:|removed|dropped|stripped|neutrali[sz]|replaced|real-world|vanilla", re.I)


def restoration_record_lines(lines: list[str]) -> set[int]:
    """0-based indexes of lines whose comment is a restoration record: a trailing comment
    holding a marker, or a whole-line comment whose paragraph (the run of whole-line
    comments around it) holds one."""
    out: set[int] = set()
    i = 0
    while i < len(lines):
        if lines[i].lstrip().startswith("#"):
            j = i
            while j + 1 < len(lines) and lines[j + 1].lstrip().startswith("#"):
                j += 1
            if any(RESTORATION_MARKERS.search(lines[k]) for k in range(i, j + 1)):
                out.update(range(i, j + 1))
            i = j + 1
        else:
            if "#" in lines[i] and RESTORATION_MARKERS.search(split_comment(lines[i])[1]):
                out.add(i)
            i += 1
    return out


def split_code(text: str) -> str:
    return "\n".join(split_comment(ln)[0] for ln in text.splitlines())


def _norm_prov(p: str) -> str:
    return "x" + p[1:].upper()


def _state_blocks(text: str):
    """``(key, line, body)`` for every depth-0 ``STATE_* = { ... }`` block."""
    code = split_code(text)
    for m in re.finditer(r"(?m)^\s*(STATE_[A-Za-z0-9_]+)\s*=\s*\{", code):
        depth = 0
        for i in range(m.end() - 1, len(code)):
            if code[i] == "{":
                depth += 1
            elif code[i] == "}":
                depth -= 1
                if depth == 0:
                    break
        yield m.group(1), code.count("\n", 0, m.start()) + 1, code[m.end():i]


# --------------------------------------------------------------------------- allowlist

def load_allowlist(text: str | None) -> tuple[dict, list[str]]:
    """Parse ``reference_allowlist.json``; returns ``(doc, errors)``."""
    if text is None:
        return {"entries": [], "files": []}, []
    errors = []
    doc = json.loads(text)
    for i, row in enumerate(doc.get("entries", [])):
        for f in ("kind", "id", "class", "reason", "item"):
            if not row.get(f):
                errors.append(f"allowlist entries[{i}] ({row.get('id')}): missing '{f}'")
    for i, row in enumerate(doc.get("files", [])):
        for f in ("path", "kinds", "reason"):
            if not row.get(f):
                errors.append(f"allowlist files[{i}] ({row.get('path')}): missing '{f}'")
    return doc, errors


def apply_allowlist(findings: list[Finding], doc: dict) -> list[dict]:
    """Mark covered findings ``allowlisted``; return the rows that matched nothing."""
    unmatched = []
    for row in doc.get("entries", []):
        hit = False
        for f in findings:
            if (f.kind == row["kind"] and f.ident == row["id"] and (f.orig_cls or f.cls) == row["class"]
                    and (not row.get("file") or f.file == row["file"])):
                f.orig_cls = f.orig_cls or f.cls
                f.cls = "allowlisted"
                f.reason = row["reason"]
                hit = True
        if not hit:
            unmatched.append(row)
    for row in doc.get("files", []):
        hit = False
        for f in findings:
            if f.category == "dangling" and f.file == row["path"] and (
                    "*" in row["kinds"] or f.kind in row["kinds"]):
                f.orig_cls = f.orig_cls or f.cls
                f.cls = "allowlisted"
                f.reason = row["reason"]
                hit = True
        if not hit:
            unmatched.append(row)
    return unmatched


# --------------------------------------------------------------------------- run

def run(mod: Tree, van: Tree) -> Result:
    sc = Scanner(mod, van)
    sc.load_definitions()
    sc.scan_references()
    counts = sc.scan_unused()
    for t in text_checks.run(mod, van, set(sc.loc_defs), sc.van_loc):
        sc.findings.append(Finding("text", t.kind, t.ident, t.file, t.line, t.severity, t.detail))
    doc, errs = load_allowlist(mod.read(ALLOWLIST_REL))
    res = Result()
    # one finding per (category, kind, id, file, line, class, via)
    seen = set()
    for f in sc.findings:
        key = (f.category, f.kind, f.ident, f.file, f.line, f.cls, f.via)
        if key not in seen:
            seen.add(key)
            res.findings.append(f)
    res.findings.sort(key=lambda f: (f.category, f.kind, f.file, f.line, f.ident, f.via))
    res.unmatched_allowlist = apply_allowlist(res.findings, doc)
    res.allowlist_errors = errs
    res.counts = dict(counts)
    res.defined = {k: len(v) for k, v in sc.defs.items()}
    res.defined["province"] = len(sc.provinces)
    res.defined["loc"] = len(sc.loc_defs)
    return res


def summary_lines(res: Result) -> list[str]:
    lines = []
    dang: dict[str, Counter] = defaultdict(Counter)
    for f in res.findings:
        if f.category == "dangling":
            dang[f.kind][f.cls] += 1
    lines.append("dangling references by kind and class:")
    for kind in sorted(dang):
        lines.append(f"  {kind}: " + ", ".join(f"{c} {n}" for c, n in sorted(dang[kind].items())))
    if not dang:
        lines.append("  none")
    text: dict[str, Counter] = defaultdict(Counter)
    for f in res.findings:
        if f.category == "text":
            text[f.kind][f.cls] += 1
    lines.append("text checks by kind (#14003):")
    for kind in text_checks.SEVERITY:
        c = text[kind]
        lines.append(f"  {kind} ({text_checks.SEVERITY[kind]}): "
                     + (", ".join(f"{b} {n}" for b, n in sorted(c.items())) if c else "none"))
    lines.append("unused definitions by kind (listed = warned, allowlisted = covered; others counted only):")
    for kind in UNUSED_KINDS:
        c = Counter(res.counts.get(kind, Counter()))
        allow = sum(1 for f in res.findings if f.category == "unused" and f.kind == kind and f.cls == "allowlisted")
        if allow:
            c["listed"] -= allow
            c["allowlisted"] = allow
            if not c["listed"]:
                del c["listed"]
        lines.append(f"  {kind}: defined {res.defined.get(kind, 0)}; "
                     + ", ".join(f"{b} {n}" for b, n in sorted(c.items())))
    return lines


def render(res: Result) -> tuple[int, str]:
    out = []
    for e in res.allowlist_errors:
        out.append(f"ERROR: {e}")
    for f in res.errors():
        if f.category == "text":
            out.append(f"ERROR: {f.where()}: {f.kind} {f.ident}: {f.via}")
        else:
            out.append(f"ERROR: {f.where()}: {f.kind} {f.ident} is not defined (live, via {f.via})")
    for f in res.warnings():
        if f.category == "text":
            out.append(f"WARNING: {f.where()}: {f.kind} {f.ident}: {f.via}")
        elif f.category == "dangling":
            out.append(f"WARNING: {f.where()}: {f.kind} {f.ident} is not defined ({f.cls}, via {f.via})")
        else:
            out.append(f"WARNING: {f.where()}: {f.kind} {f.ident} has no referrer (unused)")
    for row in res.unmatched_allowlist:
        what = row.get("id") or row.get("path")
        out.append(f"WARNING: allowlist row matches nothing: {row.get('kind', row.get('kinds'))} {what}")
    out += summary_lines(res)
    n_err = len(res.errors()) + len(res.allowlist_errors)
    n_warn = len(res.warnings()) + len(res.unmatched_allowlist)
    out.append(f"validate_references: {n_err} error(s), {n_warn} warning(s)")
    return (1 if n_err else 0), "\n".join(out) + "\n"


def report_md(res: Result) -> str:
    lines = ["# Reference report (#12156)", "", "Generated by `mapgen/validate_references.py --report`.", ""]
    lines += ["## Summary", "", "```"] + summary_lines(res) + ["```", ""]
    for title, pred in (("Errors (live dangling)", lambda f: f.category == "dangling" and f.cls == "live"),
                        ("Errors (text)", lambda f: f.category == "text" and f.cls == text_checks.ERROR),
                        ("Warnings", lambda f: f.cls in ("stale", "label", "unused")
                         or (f.category == "text" and f.cls == text_checks.WARNING)),
                        ("Allowlisted", lambda f: f.cls == "allowlisted"),
                        ("Comment and config findings (informational)",
                         lambda f: f.category == "dangling" and f.cls in ("neutralized", "vanilla-origin",
                                                                            "vanilla-cited", "prose"))):
        rows = [f for f in res.findings if pred(f)]
        lines += [f"## {title} ({len(rows)})", ""]
        if rows:
            lines += ["| class | kind | id | where | via | reason |", "|---|---|---|---|---|---|"]
            lines += [f"| {f.orig_cls or f.cls} | {f.kind} | `{f.ident}` | `{f.where()}` | {f.via} | {f.reason} |"
                      for f in rows]
            lines.append("")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- self-test

def selftest() -> None:
    """A synthetic tree with one case of each class and the STATE_ token rule."""
    meta = json.dumps({"game_custom_data": {"replace_paths": ["common/cultures", "common/country_definitions",
                                                              "common/character_templates", "common/scripted_triggers"]}})
    mod = MemTree({
        ".metadata/metadata.json": meta,
        "map_data/state_regions/00_test.txt": "STATE_ALPHA = {\n\tid = 1\n\tprovinces = { \"xAA0001\" }\n"
                                              "\tcity = \"xAA0001\"\n}\n",
        "map_data/default.map": "sea_starts = { xAA0001 xBB0002 }\n",
        "common/cultures/00.txt": "alpha_people = { }\nlonely_people = { }\n",
        "common/country_definitions/00.txt": "AAA = { cultures = { alpha_people } capital = STATE_ALPHA }\n"
                                             "D00 = { dynamic_country_definition = yes }\n",
        "common/character_templates/00.txt": "AAA_hero_template = {\n\thome_region = STATE_GONE\n}\n",
        "common/scripted_triggers/00.txt": (
            "used_trigger = { always = yes }\nunused_trigger = { always = no }\n"
            "vanilla_trigger = { always = no }\nallowed_trigger = { always = no }\n"),
        "common/history/characters/00.txt": "c:AAA ?= { create_character = { template = AAA_hero_template } }\n",
        "common/decisions/00.txt": (
            "d = {\n"
            "\tpossible = { used_trigger = yes c:BBB ?= { } }\n"             # live dangling tag
            "\t# c:CCC was: neutralized\n"                                   # neutralized comment
            "\tx = 1\n"
            "\t# copied comment c:DDD\n"                                     # vanilla-origin comment
            "\tx = 2\n"
            "\t# old seat STATE_EASTERN_THRACE\n"                            # vanilla-cited comment
            "\tx = 3\n"
            "\t# moved from STATE_OLD_SEAT\n"                                # stale comment
            "\tx = 4\n"
            "\t# Dropped: the branch\n\t# that tested c:EEE\n"               # paragraph record
            "\tx = 5  # c:FFF dropped\n"                                     # trailing record
            "\tdesc = STATE_RELIGION_LAW\n"                                  # loc key, not a state
            "\tstate = s:STATE_$X$\n"                                        # macro skipped
            "\tculture = cu:alpha_people\n"
            "}\n"),
        "events/test.txt": "namespace = t\nt.1 = { }\nt.2 = { immediate = { trigger_event = { id = t.9 } } }\n",
        "common/on_actions/00.txt": "on_x = {\n\tevents = {\n\t\tt.2\n\t\tt.7\n\t}\n}\n",
        "localization/english/x_l_english.yml": "l_english:\n AAA:0 \"A\"\n AAA_ADJ:0 \"A\"\n ZZZ:0 \"Z\"\n"
                                               " STATE_RELIGION_LAW:0 \"x\"\n orphan_key:0 \"x\"\n"
                                               " used_trigger_desc:0 \"x\"\n",
        "localization/replace/english/map/states_l_english.yml": "l_english:\n STATE_ALPHA:0 \"Alpha\"\n"
                                                                 " STATE_OLD:0 \"Old\"\n",
        "localization/replace/english/map/wh_hub_names_l_english.yml": "l_english:\n HUB_NAME_STATE_ALPHA_city:0 \"A\"\n"
                                                                       " HUB_NAME_STATE_ALPHA_farm:0 \"A\"\n",
        "mapgen/config/vanilla_state_loc_keys.txt": "# header\nSTATE_EASTERN_THRACE\n",
        "mapgen/config/hub_worksheet.json": json.dumps({"hubs": [{"state": "STATE_LABEL_GONE", "note": "STATE_PROSE"}]}),
        "mapgen/config/x.json": json.dumps({"owner": "QQQ", "states": ["STATE_ALPHA", "STATE_CONFIG_GONE"]}),
        "mapgen/config/x.csv": "# STATE_CSV_COMMENT\nstate_key,note\nSTATE_CSV_GONE,STATE_CSV_PROSE\n",
        "mapgen/gen.py": "X = 'lonely_people'\n",
        ALLOWLIST_REL: json.dumps({"entries": [
            {"kind": "scripted_trigger", "id": "allowed_trigger", "class": "unused", "reason": "r", "item": "#1"},
            {"kind": "state", "id": "STATE_NOWHERE", "class": "live", "reason": "r", "item": "#1"}],
            "files": [{"path": "mapgen/config/x.csv", "kinds": ["state"], "reason": "r"}]}),
    })
    van = MemTree({
        "common/scripted_triggers/00.txt": "vanilla_trigger = { }\n",
        "common/decisions/00.txt": "d = {\n\t# copied comment c:DDD\n}\n",
        "localization/english/v_l_english.yml": "l_english:\n ZZZ:0 \"vanilla\"\n",
    })
    res = run(mod, van)
    got = {(f.kind, f.ident, f.orig_cls or f.cls, f.cls) for f in res.findings}

    def has(kind, ident, cls, final=None):
        assert (kind, ident, cls, final or cls) in got, (kind, ident, cls, final, sorted(got))

    has("tag", "BBB", "live")
    has("state", "STATE_GONE", "live")
    has("event", "t.9", "live")
    has("event", "t.7", "live")
    has("tag", "CCC", "neutralized")
    has("tag", "EEE", "neutralized")
    has("tag", "FFF", "neutralized")
    has("tag", "DDD", "vanilla-origin")
    has("state", "STATE_EASTERN_THRACE", "vanilla-cited")
    has("state", "STATE_OLD_SEAT", "stale")
    has("state", "STATE_LABEL_GONE", "label")
    has("state", "STATE_PROSE", "prose")
    has("state", "STATE_CONFIG_GONE", "live")
    has("tag", "QQQ", "live")
    has("state", "STATE_CSV_GONE", "live", "allowlisted")
    has("state", "STATE_CSV_PROSE", "prose", "allowlisted")
    has("state", "STATE_CSV_COMMENT", "stale", "allowlisted")
    has("scripted_trigger", "unused_trigger", "unused")
    has("scripted_trigger", "allowed_trigger", "unused", "allowlisted")
    has("loc", "orphan_key", "unused")
    has("loc", "STATE_OLD", "unused")
    has("event", "t.1", "unused")
    idents = {f.ident for f in res.findings if f.category != "text"}  # its loc has no BOM; text rules: selftest_text
    for absent in ("STATE_RELIGION_LAW", "STATE_ALPHA", "lonely_people", "vanilla_trigger", "used_trigger",
                   "AAA", "AAA_ADJ", "ZZZ", "used_trigger_desc", "HUB_NAME_STATE_ALPHA_city", "D00", "t.2",
                   "alpha_people", "xAA0001", "AAA_hero_template"):
        assert absent not in idents, (absent, [f for f in res.findings if f.ident == absent])
    has("loc", "HUB_NAME_STATE_ALPHA_farm", "unused")      # the state has no farm slot
    has("province", "xBB0002", "live")
    assert res.counts["scripted_trigger"]["vanilla-named"] == 1, res.counts
    assert res.counts["tag"]["convention"] == 1, res.counts
    assert [r["id"] for r in res.unmatched_allowlist] == ["STATE_NOWHERE"], res.unmatched_allowlist
    code, text = render(res)
    assert code == 1 and "ERROR: common/decisions/00.txt:2: tag BBB is not defined" in text, text
    assert "WARNING: allowlist row matches nothing: state STATE_NOWHERE" in text, text
    assert render(res) == (code, text), "render is deterministic"
    # a missing allowlist field is an error
    _doc, errs = load_allowlist(json.dumps({"entries": [{"kind": "tag", "id": "X"}]}))
    assert errs and "missing 'class'" in errs[0], errs
    selftest_text()


def selftest_text() -> None:
    """One failing and one passing case per text rule (#14003); load 6's two-line break is the loc_syntax one."""
    bom = "﻿"
    act = "{0} = {{\n\tgroups = {{ general }}\n{1}}}\n"
    mod = MemTree({
        ".metadata/metadata.json": "{}",
        # loc_syntax: the shape of load 6's break (44d91582, wh_government_types_bretonnia_l_english.yml:29-31)
        "localization/english/bad_l_english.yml": bom + "l_english:\n # comment\n\n good_key:0 \"fine\"  # note\n"
                                                  " broken_desc:0 \"opens here\n\n$OTHER_DESC$\"\n",
        "localization/english/ok_l_english.yml": bom + "l_english:\n ok_key:0 \"a \"quoted\" word\"\n"
                                                 " dup_key:0 \"x\"\n",
        "localization/english/nobom_l_english.yml": "l_english:\n nobom_key:0 \"x\"\n",
        "localization/replace/english/r_l_english.yml": bom + "l_english:\n dup_key:0 \"y\"\n"
                                                        " van_key:0 \"override\"\n",
        "localization/english/shadow_l_english.yml": bom + "l_english:\n van_shadow:0 \"x\"\n",
        # BOM on script
        "common/decisions/nonascii.txt": "d = { desc = \"Ã\" }\n",
        "common/decisions/nonascii_bom.txt": bom + "d2 = { desc = \"Ã\" }\n",
        "common/decisions/ascii.txt": "d3 = { }\n",
        "common/travel_network/net.txt": "nodes = { }\n",
        # diplomatic actions
        "common/diplomatic_actions/00.txt": (act.format("needs_loc", "")
                                             + act.format("has_loc", "")
                                             + act.format("approval", "\trequires_approval = yes\n\tshow_in_lens = no\n")
                                             + act.format("hidden", "\tshow_in_lens = no\n")),
        "localization/english/diplo_l_english.yml": bom + "l_english:\n has_loc_action_notification_name:0 \"x\"\n"
                                                    " has_loc_action_notification_desc:0 \"x\"\n"
                                                    " hidden_action_notification_name:0 \"x\"\n"
                                                    " hidden_action_notification_desc:0 \"x\"\n",
        "gfx/interface/icons/lens_toolbar_icons/has_loc.dds": "dds",
        # variables and remove_modifier (mod-authored: no vanilla file at the path)
        "common/scripted_effects/wh.txt": (
            "e = {\n\tset_variable = lonely_var\n\tset_variable = { name = read_var value = 1 }\n"
            "\tchange_variable = { name = read_var add = 1 }\n\tset_variable = dyn_$X$\n\tset_variable = feud_\n"
            "\tremove_modifier = bare_mod\n"
            "\tif = { limit = { has_modifier = guarded_mod } remove_modifier = guarded_mod }\n"
            "\tif = { limit = { has_modifier = sibling_mod } }\n\telse = { remove_modifier = sibling_mod }\n"
            "}\n"),
        "common/scripted_triggers/wh.txt": "t = { has_variable = read_var }\n",
        "events/ev.txt": "namespace = ev\nev.1 = {\n\ttrigger = { has_modifier = event_mod }\n"
                         "\timmediate = { remove_modifier = event_mod }\n}\n",
        "common/scripted_effects/00_vanilla_copy.txt": "v = { remove_modifier = copy_mod set_variable = copy_var }\n",
    })
    van = MemTree({
        "localization/english/v_l_english.yml": bom + "l_english:\n van_key:0 \"v\"\n van_shadow:0 \"v\"\n",
        "common/travel_network/v.txt": bom + "nodes = { }\n",
        "common/decisions/v1.txt": bom + "x = { }\n",
        "common/decisions/v2.txt": "y = { }\n",
        "common/scripted_effects/00_vanilla_copy.txt": "v = { }\n",
    })
    res = run(mod, van)
    got = {(f.kind, f.ident, f.file.rsplit("/", 1)[-1], f.line, f.cls) for f in res.findings if f.category == "text"}
    want = {
        ("loc_syntax", "broken_desc", "bad_l_english.yml", 5, "error"),
        ("loc_syntax", "$OTHER_DESC$\"", "bad_l_english.yml", 7, "error"),
        ("loc_bom", "nobom_l_english.yml", "nobom_l_english.yml", 0, "error"),
        ("loc_duplicate", "dup_key", "r_l_english.yml", 2, "error"),
        ("loc_shadow", "van_shadow", "shadow_l_english.yml", 2, "error"),
        ("script_bom", "nonascii.txt", "nonascii.txt", 0, "error"),
        ("script_bom_style", "net.txt", "net.txt", 0, "warning"),
        ("diplo_notification_loc", "needs_loc", "00.txt", 1, "error"),
        ("diplo_lens_icon", "needs_loc", "00.txt", 1, "error"),
        ("unread_variable", "lonely_var", "wh.txt", 2, "warning"),
        ("unguarded_remove_modifier", "bare_mod", "wh.txt", 7, "warning"),
        ("unguarded_remove_modifier", "sibling_mod", "wh.txt", 10, "warning"),
    }
    assert got == want, ("text findings", sorted(got - want), sorted(want - got))
    # The passing side of each rule is the same equality: good_key, ok_key (inner quotes), van_key in replace/,
    # nonascii_bom.txt, ascii.txt (its vanilla folder has a BOM-less file), has_loc, approval, hidden, read_var,
    # dyn_$X$, feud_, guarded_mod, event_mod and the vanilla-path copy_mod / copy_var raise nothing.
    code, text = render(res)
    assert code == 1 and "ERROR: localization/english/bad_l_english.yml:5: loc_syntax broken_desc:" in text, text
    assert "WARNING: common/scripted_effects/wh.txt:2: unread_variable lonely_var:" in text, text
    # an allowlist row covers a text finding by kind, id and class
    allow = {"entries": [{"kind": "diplo_lens_icon", "id": "needs_loc", "class": "error", "reason": "r", "item": "#1"}]}
    mod._files[ALLOWLIST_REL] = json.dumps(allow)
    res = run(mod, van)
    f = next(f for f in res.findings if f.kind == "diplo_lens_icon")
    assert f.cls == "allowlisted" and f not in res.errors() and not res.unmatched_allowlist, f
