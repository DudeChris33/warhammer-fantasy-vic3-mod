"""Starting state ownership as game script: ``common/history/states/NN_*.txt``.

``mapgen/derived/state_ownership.json`` (read off the painted
``state_ownership.png`` by ``read_state_ownership.py``) says who owns each land
state at the start date. This module turns it into the vanilla history shape::

    STATES = {
    	s:STATE_X = {
    		create_state = {
    			country = c:TAG
    			owned_provinces = { xRRGGBB ... }
    		}
    	}
    }

(vanilla ``game/common/history/states/00_states.txt``: tab indent, ``s:``/``c:``
scopes, one ``create_state`` per owner of a split state, partial ownership
legal). ``generate_state_history.py`` is the CLI; ``validate_map.py`` re-reads the
emitted files through :func:`check`.

Rules
-----
* One history file per land ``map_data/state_regions/NN_<stem>.txt``, same file
  name (``99_seas.txt`` is skipped). Every one is rewritten, so all are
  generator-owned; a file with no state in it carries the header comment only.
* The ``unowned`` and ``placeholder`` owner tokens are not tags: :data:`TOKEN_OWNER`
  maps both to ``UNO`` (Unclaimed Lands, the decentralized placeholder owner,
  #6391). An out-of-scope (``placeholder``-scope) state emits one ``c:UNO``
  ``create_state`` with every province; an ``unowned`` drawn state or slice becomes
  a ``c:UNO`` slice. A drawn state painted ``placeholder`` is an error.
* A whole-state owner gets every province of the state (vanilla includes
  impassable provinces in ``owned_provinces``).
* A split (``owners: [{owner, provinces}]``) emits one ``create_state`` per
  defined-tag slice (slices that map to the same tag are merged).
* An owner tag with no non-dynamic ``common/country_definitions`` entry is
  **held back**: its state (or slice) emits nothing and is reported, so the
  generator never writes a dangling ``c:TAG`` -- ``UNO`` included. ``validate_map``
  decides whether a hold-back fails the gate (``HELD_BACK_IS_ERROR``).
* Generator and validator take the expected owners from one helper,
  :func:`owner_slices`, so a missing or wrong ``c:UNO`` block fails ``check()`` the
  same way any other owner mismatch does.
* Homelands (#8604): ``add_homeland = cu:<c>`` lines come only from the hand-authored
  ``mapgen/config/state_homelands.json`` (one row per land state, keyed ``STATE_<NAME>`` plus
  its ``naming_anchor``, value = ordered culture ids, ``[]`` = no homelands, any state). Owner
  ``cultures`` no longer feed it; :func:`derive_homelands` survives only as the seeder behind
  :func:`sync_homelands` (``--seed-homelands`` / ``--sync-homelands``), which adds new states from
  their owners, carries a rename with a unique anchor match over with its edits, and never deletes
  or edits an existing row. :func:`check_homelands` (config vs map_data/ownership/cultures) is the
  one source of the config errors for generator and validator. A state with no create_state
  carries none.
* Claims (#12081): ``add_claim = c:<TAG>`` lines come only from the hand-authored, sparse
  ``mapgen/config/state_claims.json`` (``{"states": {"STATE_X": {"anchor": [x, y], "claims": [TAG, ...]}}}``,
  only states that carry a claim; an absent file means none). They follow the ``add_homeland`` lines
  inside the state block, one per claimant sorted by tag (no blank line after homelands; one blank
  line after the last ``create_state`` when the state has no homelands). :func:`check_claims`
  (config vs map_data/ownership/defined tags) is the one source of the config errors for generator
  and validator: a key that is not a land state, an anchor that differs from the state's naming
  anchor, an empty/duplicate claim list, an undefined tag, ``UNO``, a claimant that is the whole
  state's only owner, and a row on a state with no ``create_state``. A state with no claims renders
  byte-identically to before.
* State types (#14193): a ``state_type = <type>`` line inside one owner's ``create_state``, right after
  ``country`` (vanilla ``game/common/history/states/00_states.txt:105-109``), comes only from the
  hand-authored, sparse ``mapgen/config/state_types.json``
  (``{"states": {"STATE_X": {"anchor": [x, y], "owner": TAG, "state_type": "unincorporated"}}}``; an absent
  file means none). ``owner`` names the block, since a split state has one per owner. :func:`check_state_types`
  is the one source of the config errors: a key that is not a land state, a moved anchor, a type outside
  :data:`STATE_TYPES`, a row on a state with no ``create_state``, and an owner that is not one of the state's
  emitted ``create_state`` tags. A block with no row renders byte-identically to before.
* Ordering is stable: states by key, ``create_state`` blocks by tag, provinces
  by hex token -- a land-regions regen that reorders blocks does not churn this.

Pure and deterministic: no clock, no filesystem beyond the paths handed in.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .state_ownership import PLACEHOLDER, UNOWNED, OwnershipError, State, parse_state_text

HEADER = ("# GENERATED by mapgen/generate_state_history.py from mapgen/derived/state_ownership.json"
          " - never hand-edit; repaint mapgen/config/state_ownership.png, re-read it"
          " (read_state_ownership.py) and regenerate.\n")

_TAG_HEADER = re.compile(r"^([A-Z][A-Z0-9]{2})\s*=\s*\{", re.M)
_DYNAMIC = re.compile(r"\bdynamic_country_definition\s*=\s*yes\b")
_HISTORY_STATE = re.compile(r"\bs:(STATE_\w+)\s*=\s*\{")
_CREATE = re.compile(r"\bcreate_state\s*=\s*\{")
_COUNTRY = re.compile(r"\bcountry\s*=\s*c:(\w+)")
_OWNED = re.compile(r"\bowned_provinces\s*=\s*\{([^}]*)\}")
_HEX = re.compile(r"x[0-9A-Fa-f]{6}")
_CULTURES = re.compile(r"\bcultures\s*=\s*\{([^}]*)\}")
_HOMELAND = re.compile(r"\badd_homeland\s*=\s*cu:(\w+)")
_CLAIM = re.compile(r"\badd_claim\s*=\s*c:(\w+)")
_STATE_TYPE = re.compile(r"\bstate_type\s*=\s*(\w+)")
_TOP_KEY = re.compile(r"^(\w+)\s*=\s*\{", re.M)

#: The decentralized placeholder tag that owns unowned / out-of-scope land (#6391). It
#: carries a stand-in culture but its states get no homelands.
UNO_TAG = "UNO"

#: ``state_ownership.json`` owner tokens that are not tags -> the tag that owns that land.
TOKEN_OWNER: dict[str, str] = {UNOWNED: UNO_TAG, PLACEHOLDER: UNO_TAG}

#: ``[(state_key, [(tag, [province, ...]), ...]), ...]`` -- one history file.
Entries = list[tuple[str, list[tuple[str, list[str]]]]]


def _norm(token: str) -> str:
    return "x" + token[1:].upper()


def _match_brace(text: str, open_idx: int) -> int:
    depth = 0
    for i in range(open_idx, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    raise OwnershipError("unbalanced braces in a history file")


def _strip_comments(text: str) -> str:
    return re.sub(r"#[^\n]*", "", text)


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def load_states_by_file(state_regions_dir: Path) -> dict[str, list[State]]:
    """``{file name: [State, ...]}`` for every land ``NN_*.txt`` (``99_`` skipped)."""
    out: dict[str, list[State]] = {}
    for path in sorted(Path(state_regions_dir).glob("*.txt")):
        if path.name.startswith("99_"):
            continue
        out[path.name] = parse_state_text(path.read_text(encoding="utf-8-sig"))
    return out


def parse_country_tags(text: str) -> set[str]:
    """Tags defined by one ``country_definitions`` file, excluding the runtime
    ``dynamic_country_definition = yes`` slots (D00-D99), which are not
    start-date countries."""
    text = _strip_comments(text.lstrip("﻿"))
    tags: set[str] = set()
    for m in _TAG_HEADER.finditer(text):
        open_idx = text.index("{", m.end() - 1)
        body = text[open_idx + 1:_match_brace(text, open_idx)]
        if not _DYNAMIC.search(body):
            tags.add(m.group(1))
    return tags


def parse_country_cultures(text: str) -> dict[str, list[str]]:
    """``{tag: [culture id, ...]}`` for every non-dynamic tag one ``country_definitions``
    file defines (``[]`` when the entry has no ``cultures`` block). Culture ids keep
    their listed order."""
    text = _strip_comments(text.lstrip("﻿"))
    out: dict[str, list[str]] = {}
    for m in _TAG_HEADER.finditer(text):
        open_idx = text.index("{", m.end() - 1)
        body = text[open_idx + 1:_match_brace(text, open_idx)]
        if _DYNAMIC.search(body):
            continue
        cm = _CULTURES.search(body)
        out[m.group(1)] = cm.group(1).split() if cm else []
    return out


def load_country_cultures(country_definitions_dir: Path) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in sorted(Path(country_definitions_dir).glob("*.txt")):
        out.update(parse_country_cultures(path.read_text(encoding="utf-8-sig")))
    return out


def parse_culture_ids(text: str) -> set[str]:
    """Top-level culture ids of one ``common/cultures`` file (entries nest braces, so
    only keys at brace depth 0 count)."""
    text = _strip_comments(text.lstrip("﻿"))
    ids: set[str] = set()
    idx = 0
    while True:
        m = _TOP_KEY.search(text, idx)
        if not m:
            return ids
        ids.add(m.group(1))
        idx = _match_brace(text, text.index("{", m.end() - 1)) + 1


def load_culture_ids(cultures_dir: Path) -> set[str]:
    ids: set[str] = set()
    for path in sorted(Path(cultures_dir).glob("*.txt")):
        ids |= parse_culture_ids(path.read_text(encoding="utf-8-sig"))
    return ids


def load_country_tags(country_definitions_dir: Path) -> set[str]:
    tags: set[str] = set()
    for path in sorted(Path(country_definitions_dir).glob("*.txt")):
        tags |= parse_country_tags(path.read_text(encoding="utf-8-sig"))
    return tags


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------

@dataclass
class Plan:
    files: dict[str, Entries]
    held_back: list[tuple[str, str]] = field(default_factory=list)   # (state key, tag)
    unowned: list[str] = field(default_factory=list)
    placeholder: list[str] = field(default_factory=list)
    homelands: dict[str, list[str]] = field(default_factory=dict)   # state key -> culture ids
    claims: dict[str, list[str]] = field(default_factory=dict)      # state key -> claimant tags (sorted)
    state_types: dict[tuple[str, str], str] = field(default_factory=dict)   # (state key, tag) -> state type

    @property
    def create_states(self) -> int:
        return sum(len(c) for e in self.files.values() for _, c in e)


def _slices(key: str, rec: dict, state: State) -> list[tuple[str, list[str]]]:
    """``[(owner token, sorted provinces)]`` for a drawn state's JSON record."""
    if "owner" in rec:
        return [(rec["owner"], sorted(state.provinces))]
    if "owners" not in rec:
        raise OwnershipError(f"{key}: record has neither 'owner' nor 'owners'")
    own = set(state.provinces)
    seen: dict[str, str] = {}
    out: list[tuple[str, list[str]]] = []
    for sl in rec["owners"]:
        provs = [_norm(t) for t in sl["provinces"]]
        for t in provs:
            if t not in own:
                raise OwnershipError(f"{key}: split province {t} ({sl['owner']}) is not a province of the state")
            if t in seen:
                raise OwnershipError(f"{key}: split province {t} is listed under both {seen[t]} and {sl['owner']}")
            seen[t] = sl["owner"]
        out.append((sl["owner"], sorted(provs)))
    missing = sorted(own - set(seen))
    if missing:
        raise OwnershipError(f"{key}: split leaves {len(missing)} province(s) without an owner (first: {missing[:3]})")
    return out


def _check_doc(doc: dict, states_by_file: dict[str, list[State]]) -> dict[str, dict]:
    states = doc.get("states")
    if not isinstance(states, dict):
        raise OwnershipError("state_ownership.json has no 'states' object")
    land = {s.key: s for ss in states_by_file.values() for s in ss}
    unknown = sorted(set(states) - set(land))
    if unknown:
        raise OwnershipError(f"state_ownership.json names {len(unknown)} state(s) not in map_data "
                             f"(first: {unknown[:5]}) -- re-run read_state_ownership.py")
    missing = sorted(set(land) - set(states))
    if missing:
        raise OwnershipError(f"{len(missing)} map_data land state(s) missing from state_ownership.json "
                             f"(first: {missing[:5]}) -- re-run read_state_ownership.py")
    for key, rec in states.items():
        if rec.get("id") != land[key].id:
            raise OwnershipError(f"{key}: state_ownership.json id {rec.get('id')} != map_data id {land[key].id}"
                                 " -- re-run read_state_ownership.py")
        if rec.get("scope") == "placeholder" and rec.get("owner") != PLACEHOLDER:
            raise OwnershipError(f"{key}: placeholder-scope state must have owner 'placeholder'")
    return states


def derive_homelands(owner_tags, country_cultures: dict[str, list[str]]) -> list[str]:
    """Ordered, de-duplicated cultures of ``owner_tags`` (taken in sorted order);
    ``UNO`` contributes none."""
    out: list[str] = []
    for tag in sorted(set(owner_tags)):
        if tag == UNO_TAG:
            continue
        for c in country_cultures.get(tag, []):
            if c not in out:
                out.append(c)
    return out


def owner_slices(key: str, rec: dict, state: State,
                 defined_tags: set[str]) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """``([(tag, sorted provinces)], [held-back tag])`` that one state's JSON record
    implies -- the single source of the expected ``create_state`` blocks for both
    :func:`plan` and :func:`check`. Owner tokens map through :data:`TOKEN_OWNER`
    (a placeholder-scope state is wholly ``UNO``), slices of the same tag merge, and
    a tag with no definition is held back. Raises :class:`OwnershipError` for a
    malformed split or a drawn state owned by ``placeholder``."""
    if rec.get("scope") == "placeholder":
        slices = [(PLACEHOLDER, sorted(state.provinces))]
    else:
        slices = _slices(key, rec, state)
        if any(owner == PLACEHOLDER for owner, _ in slices):
            raise OwnershipError(f"{key}: drawn state owned by 'placeholder'")
    merged: dict[str, list[str]] = {}
    for owner, provs in slices:
        merged.setdefault(TOKEN_OWNER.get(owner, owner), []).extend(provs)
    creates = [(tag, sorted(provs)) for tag, provs in sorted(merged.items()) if tag in defined_tags]
    held = [tag for tag in sorted(merged) if tag not in defined_tags]
    return creates, held


def plan(ownership_doc: dict, states_by_file: dict[str, list[State]], defined_tags: set[str],
         homelands: "Homelands | None" = None, claims: "Claims | None" = None,
         state_types: "StateTypes | None" = None) -> Plan:
    """What to emit, per history file. Raises :class:`OwnershipError` when the
    JSON does not match ``map_data`` (stale read), a split is malformed, or ``homelands``
    gives a non-empty list to a state that gets no ``create_state``.
    With ``homelands`` (:func:`load_homelands`), ``Plan.homelands`` carries each emitted
    state's non-empty configured list; ``claims`` (:func:`load_claims`) does the same for
    ``Plan.claims`` (sorted tags) and raises on a row for a state with no ``create_state``;
    ``state_types`` (:func:`load_state_types`) fills ``Plan.state_types`` and raises on a row whose
    owner gets no ``create_state`` in that state.
    ``Plan.unowned`` / ``Plan.placeholder`` list the whole states that went to ``UNO``
    through each token."""
    states = _check_doc(ownership_doc, states_by_file)
    out = Plan(files={})
    for fname in sorted(states_by_file):
        entries: Entries = []
        for st in sorted(states_by_file[fname], key=lambda s: s.key):
            rec = states[st.key]
            if rec.get("scope") == "placeholder":
                out.placeholder.append(st.key)
            elif rec.get("owner") == UNOWNED:
                out.unowned.append(st.key)
            creates, held = owner_slices(st.key, rec, st, defined_tags)
            out.held_back += [(st.key, tag) for tag in held]
            row = homelands.get(st.key) if homelands is not None else None
            crow = claims.get(st.key) if claims is not None else None
            if creates:
                entries.append((st.key, creates))
                if row is not None and row[1]:
                    out.homelands[st.key] = list(row[1])
                if crow is not None and crow[1]:
                    out.claims[st.key] = sorted(crow[1])
            elif row is not None and row[1]:
                raise OwnershipError(f"{st.key}: state_homelands.json gives homelands {row[1]} to a state "
                                     "that gets no create_state (owner tag held back)")
            if not creates and crow is not None and crow[1]:
                raise OwnershipError(f"{st.key}: state_claims.json gives claims {crow[1]} to a state "
                                     "that gets no create_state (owner tag held back)")
            trow = state_types.get(st.key) if state_types is not None else None
            if trow is not None:
                if trow[1] not in {tag for tag, _ in creates}:
                    raise OwnershipError(f"{st.key}: state_types.json gives state_type {trow[2]} to c:{trow[1]}, "
                                         "which gets no create_state there")
                out.state_types[(st.key, trow[1])] = trow[2]
        out.files[fname] = entries
    return out


# ---------------------------------------------------------------------------
# Homelands config (#8604)
# ---------------------------------------------------------------------------

#: ``{state key: (naming anchor | None, [culture id, ...])}``
Homelands = dict[str, tuple[tuple[int, int] | None, list[str]]]

HOMELANDS_COMMENT = [
    "HAND-AUTHORED (#8604). The only source of add_homeland in common/history/states: edit the lists, then",
    "run generate_state_history.py and generate_pop_history.py (a homeland edit changes the pop mix) and load the game.",
    "One row per land state, keyed STATE_<NAME> plus its naming anchor (from state_ownership.json; null for unnamed states).",
    "cultures = ordered culture ids from common/cultures; [] = no homelands (any state). Owner cultures do not feed this.",
    "After a map regen run generate_state_history.py --sync-homelands: it adds new states from their owners and moves a",
    "rename with a unique anchor match, edits intact; anything it cannot match stays a hard error for you to fix by hand.",
]


def _no_dupes(pairs):
    seen: dict = {}
    for k, v in pairs:
        if k in seen:
            raise OwnershipError(f"state_homelands.json: duplicate key {k!r}")
        seen[k] = v
    return seen


def _anchor(v, where: str) -> tuple[int, int] | None:
    if v is None:
        return None
    if (isinstance(v, (list, tuple)) and len(v) == 2
            and all(isinstance(n, int) and not isinstance(n, bool) for n in v)):
        return (v[0], v[1])
    raise OwnershipError(f"{where}: anchor must be null or [x, y] integers, got {v!r}")


def parse_homelands_config(text: str) -> Homelands:
    """Structural parse of ``state_homelands.json`` text (BOM and CRLF tolerated). Raises
    :class:`OwnershipError` naming the state for a malformed row, a duplicate state key or a
    culture id repeated within a row."""
    try:
        doc = json.loads(text.lstrip("﻿"), object_pairs_hook=_no_dupes)
    except ValueError as exc:
        raise OwnershipError(f"state_homelands.json: {exc}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("states"), dict):
        raise OwnershipError("state_homelands.json: needs a top-level 'states' object")
    extra = sorted(set(doc) - {"_comment", "states"})
    if extra:
        raise OwnershipError(f"state_homelands.json: unknown top-level key(s) {extra}")
    out: Homelands = {}
    for key, row in doc["states"].items():
        if not isinstance(row, dict) or set(row) != {"anchor", "cultures"}:
            raise OwnershipError(f"state_homelands.json {key}: row must be exactly "
                                 '{"anchor": [x, y] | null, "cultures": [...]}')
        cultures = row["cultures"]
        if not isinstance(cultures, list) or not all(isinstance(c, str) and c for c in cultures):
            raise OwnershipError(f"state_homelands.json {key}: 'cultures' must be a list of culture ids")
        dup = sorted({c for c in cultures if cultures.count(c) > 1})
        if dup:
            raise OwnershipError(f"state_homelands.json {key}: duplicate culture id(s) {dup}")
        out[key] = (_anchor(row["anchor"], f"state_homelands.json {key}"), list(cultures))
    return out


def load_homelands(path: Path) -> Homelands:
    return parse_homelands_config(Path(path).read_text(encoding="utf-8-sig"))


def dump_homelands(rows: Homelands) -> str:
    """The config text: one state per line, keys sorted, cultures in emit order, LF, trailing newline."""
    lines = ["{", '  "_comment": [']
    lines += [f"    {json.dumps(c)}" + ("," if i < len(HOMELANDS_COMMENT) - 1 else "")
              for i, c in enumerate(HOMELANDS_COMMENT)]
    lines += ["  ],", '  "states": {']
    keys = sorted(rows)
    for i, key in enumerate(keys):
        anchor, cultures = rows[key]
        row = json.dumps({"anchor": list(anchor) if anchor else None, "cultures": cultures})
        lines.append(f"    {json.dumps(key)}: {row}" + ("," if i < len(keys) - 1 else ""))
    lines += ["  }", "}"]
    return "\n".join(lines) + "\n"


def _current_anchors(ownership_doc: dict, states_by_file: dict[str, list[State]]) -> dict[str, tuple[int, int] | None]:
    states = _check_doc(ownership_doc, states_by_file)
    return {s.key: _anchor(states[s.key].get("naming_anchor"), f"state_ownership.json {s.key}")
            for ss in states_by_file.values() for s in ss}


def _find_rekeys(config: Homelands, current: dict[str, tuple[int, int] | None]) -> list[tuple[str, str]]:
    """``[(old key, new key)]``: a stale row whose non-null anchor is the anchor of exactly one
    current state without a row, and no other stale row shares that anchor. A null anchor never matches."""
    new_by_anchor: dict[tuple[int, int], list[str]] = {}
    for key, a in current.items():
        if key not in config and a is not None:
            new_by_anchor.setdefault(a, []).append(key)
    stale_by_anchor: dict[tuple[int, int], list[str]] = {}
    for key, (a, _) in config.items():
        if key not in current and a is not None:
            stale_by_anchor.setdefault(a, []).append(key)
    out = []
    for a, olds in stale_by_anchor.items():
        news = new_by_anchor.get(a, [])
        if len(olds) == 1 and len(news) == 1:
            out.append((olds[0], news[0]))
    return sorted(out)


def check_homelands(config: Homelands, ownership_doc: dict, states_by_file: dict[str, list[State]],
                    culture_ids: set[str] | None = None) -> tuple[list[str], list[tuple[str, str]]]:
    """Errors in the homelands config against the land states, their naming anchors and the
    ``common/cultures`` ids, plus the ``rekeys`` (:func:`_find_rekeys`) that
    :func:`sync_homelands` would apply. A rekey is still an error until applied. A stored null
    anchor on a state that now has one is not an error (sync adopts it)."""
    try:
        current = _current_anchors(ownership_doc, states_by_file)
    except OwnershipError as exc:
        return [str(exc)], []
    errors: list[str] = []
    rekeys = _find_rekeys(config, current)
    old_new = dict(rekeys)
    new_old = {n: o for o, n in rekeys}
    for old, new in rekeys:
        errors.append(f"state_homelands.json: {old} is now {new} (same anchor): run "
                      "generate_state_history.py --sync-homelands")
    for key in sorted(current):
        if key in config:
            stored, current_a = config[key][0], current[key]
            if stored is not None and stored != current_a:
                errors.append(f"state_homelands.json {key}: anchor {list(stored)} differs from "
                              f"state_ownership.json naming_anchor {list(current_a) if current_a else None}"
                              " -- fix the row by hand")
        elif key not in new_old:
            errors.append(f"state_homelands.json: land state {key} has no row -- run "
                          "generate_state_history.py --sync-homelands")
    for key in sorted(config):
        if key not in current and key not in old_new:
            errors.append(f"state_homelands.json: {key} names no land state (stale after a regen) -- "
                          "move its row by hand or delete it")
    if culture_ids is not None:
        for key in sorted(config):
            for c in config[key][1]:
                if c not in culture_ids:
                    errors.append(f"state_homelands.json {key}: culture {c!r} has no common/cultures definition")
    return errors, rekeys


def sync_homelands(config: Homelands | None, ownership_doc: dict, states_by_file: dict[str, list[State]],
                   defined_tags: set[str], country_cultures: dict[str, list[str]]
                   ) -> tuple[Homelands, dict[str, list[str]]]:
    """Bring the config in line with the land states without touching an edit: apply the
    unambiguous rekeys, adopt a null anchor that now has a value, and seed every state with no
    row from its owners (:func:`derive_homelands`; held-back tags and ``UNO`` give ``[]``). Never
    deletes a row or changes an existing row's cultures. ``config=None`` seeds everything.
    Returns ``(rows, report)``; ``report`` has ``added``, ``rekeyed``, ``adopted`` and ``stale``."""
    states = _check_doc(ownership_doc, states_by_file)
    land = {s.key: s for ss in states_by_file.values() for s in ss}
    current = _current_anchors(ownership_doc, states_by_file)
    rows: Homelands = dict(config or {})
    report: dict[str, list[str]] = {"added": [], "rekeyed": [], "adopted": [], "stale": []}
    for old, new in _find_rekeys(rows, current):
        rows[new] = rows.pop(old)
        report["rekeyed"].append(f"{old} -> {new}")
    for key in sorted(land):
        if key in rows:
            if rows[key][0] is None and current[key] is not None:
                rows[key] = (current[key], rows[key][1])
                report["adopted"].append(key)
            continue
        creates, _ = owner_slices(key, states[key], land[key], defined_tags)
        rows[key] = (current[key], derive_homelands((t for t, _ in creates), country_cultures))
        report["added"].append(key)
    report["stale"] = sorted(set(rows) - set(land))
    return rows, report


# ---------------------------------------------------------------------------
# Claims config (#12081)
# ---------------------------------------------------------------------------

#: ``{state key: (naming anchor | None, [claimant tag, ...])}`` -- sparse: only states with a claim.
Claims = dict[str, tuple[tuple[int, int] | None, list[str]]]

CLAIMS_COMMENT = [
    "HAND-AUTHORED (#12081). The only source of add_claim in common/history/states: edit the rows, then",
    "run generate_state_history.py and load the game. Sparse: only a state that carries a claim has a row.",
    "Row: STATE_<NAME>: {\"anchor\": [x, y], \"claims\": [TAG, ...]} -- anchor = the state's naming anchor in",
    "state_ownership.json (null only for an unnamed state); claims = a non-empty list of distinct tags, emitted",
    "sorted as add_claim = c:TAG after the add_homeland lines. Errors: the key is not a land state, the anchor",
    "moved, an empty or duplicate list, a tag with no non-dynamic common/country_definitions entry, UNO, a claimant",
    "that is the sole owner of the whole state, a row on a state that emits no create_state. No file = no claims.",
]


def _claims_no_dupes(pairs):
    seen: dict = {}
    for k, v in pairs:
        if k in seen:
            raise OwnershipError(f"state_claims.json: duplicate key {k!r}")
        seen[k] = v
    return seen


def parse_claims_config(text: str) -> Claims:
    """Structural parse of ``state_claims.json`` text (BOM and CRLF tolerated). Raises
    :class:`OwnershipError`, listing every bad row, for a malformed row, an empty or non-list
    ``claims`` or a tag repeated within a row; a duplicate JSON key is refused outright."""
    try:
        doc = json.loads(text.lstrip("\ufeff"), object_pairs_hook=_claims_no_dupes)
    except ValueError as exc:
        raise OwnershipError(f"state_claims.json: {exc}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("states"), dict):
        raise OwnershipError("state_claims.json: needs a top-level 'states' object")
    extra = sorted(set(doc) - {"_comment", "states"})
    if extra:
        raise OwnershipError(f"state_claims.json: unknown top-level key(s) {extra}")
    out: Claims = {}
    errors: list[str] = []
    for key, row in doc["states"].items():
        where = f"state_claims.json {key}"
        if not isinstance(row, dict) or set(row) != {"anchor", "claims"}:
            errors.append(f"{where}: row must be exactly "
                          '{"anchor": [x, y] | null, "claims": [...]}')
            continue
        claimants = row["claims"]
        if not isinstance(claimants, list) or not all(isinstance(c, str) and c for c in claimants):
            errors.append(f"{where}: 'claims' must be a list of tags")
            continue
        if not claimants:
            errors.append(f"{where}: 'claims' is empty (drop the row)")
            continue
        dup = sorted({c for c in claimants if claimants.count(c) > 1})
        if dup:
            errors.append(f"{where}: duplicate claimant(s) {dup}")
            continue
        try:
            anchor = _anchor(row["anchor"], where)
        except OwnershipError as exc:
            errors.append(str(exc))
            continue
        out[key] = (anchor, list(claimants))
    if errors:
        raise OwnershipError("\n  ".join(errors))
    return out


def load_claims(path: Path) -> Claims:
    """The claims config; an absent file means no claims."""
    path = Path(path)
    if not path.is_file():
        return {}
    return parse_claims_config(path.read_text(encoding="utf-8-sig"))


def check_claims(config: Claims, ownership_doc: dict, states_by_file: dict[str, list[State]],
                 defined_tags: set[str]) -> list[str]:
    """Errors in the claims config against the land states, their naming anchors, the defined
    tags and the owners each state emits: a key that is not a land state, a moved anchor, a tag with no
    non-dynamic definition, ``UNO``, a claimant that is the sole owner of the whole state, and a row on a
    state that emits no ``create_state``."""
    try:
        states = _check_doc(ownership_doc, states_by_file)
        current = _current_anchors(ownership_doc, states_by_file)
    except OwnershipError as exc:
        return [str(exc)]
    land = {s.key: s for ss in states_by_file.values() for s in ss}
    errors: list[str] = []
    for key in sorted(config):
        anchor, tags = config[key]
        if key not in land:
            errors.append(f"state_claims.json: {key} names no land state in map_data/state_regions")
            continue
        if anchor != current[key]:
            errors.append(f"state_claims.json {key}: anchor {list(anchor) if anchor else None} differs from "
                          f"state_ownership.json naming_anchor {list(current[key]) if current[key] else None}"
                          " -- fix the row by hand")
        try:
            creates, _ = owner_slices(key, states[key], land[key], defined_tags)
        except OwnershipError as exc:
            errors.append(str(exc))
            continue
        if not creates:
            errors.append(f"state_claims.json {key}: row on a state that emits no create_state")
        whole = sorted(land[key].provinces)
        for tag in sorted(tags):
            if tag == UNO_TAG:
                errors.append(f"state_claims.json {key}: {UNO_TAG} cannot claim a state")
            elif tag not in defined_tags:
                errors.append(f"state_claims.json {key}: claimant {tag} has no (non-dynamic) "
                              "common/country_definitions entry")
            elif creates == [(tag, whole)]:
                errors.append(f"state_claims.json {key}: {tag} is the sole owner of the whole state "
                              "and cannot claim it")
    return errors


# ---------------------------------------------------------------------------
# State types config (#14193)
# ---------------------------------------------------------------------------

#: ``{state key: (naming anchor | None, owner tag, state type)}`` -- sparse: only blocks with a type.
StateTypes = dict[str, tuple[tuple[int, int] | None, str, str]]

#: The types a row may set. ``treaty_port`` needs more script than a history line; add it when asked.
STATE_TYPES = ("unincorporated",)

STATE_TYPES_COMMENT = [
    "HAND-AUTHORED (#14193). The only source of state_type in common/history/states: edit the rows, then",
    "run generate_state_history.py and load the game. Sparse: only a create_state that carries a type has a row.",
    "Row: STATE_<NAME>: {\"anchor\": [x, y], \"owner\": TAG, \"state_type\": \"unincorporated\"} -- anchor = the state's",
    "naming anchor in state_ownership.json (null only for an unnamed state); owner = the create_state the type goes",
    "in (a split state has one per owner); emitted as state_type = <type> right after country = c:TAG, as vanilla",
    "00_states.txt does. Errors: the key is not a land state, the anchor moved, a type other than unincorporated,",
    "a row on a state that emits no create_state, an owner that is not one of its create_state tags. No file = none.",
]


def _state_types_no_dupes(pairs):
    seen: dict = {}
    for k, v in pairs:
        if k in seen:
            raise OwnershipError(f"state_types.json: duplicate key {k!r}")
        seen[k] = v
    return seen


def parse_state_types_config(text: str) -> StateTypes:
    """Structural parse of ``state_types.json`` text (BOM and CRLF tolerated). Raises
    :class:`OwnershipError`, listing every bad row, for a malformed row, a missing owner or a type
    outside :data:`STATE_TYPES`; a duplicate JSON key is refused outright."""
    try:
        doc = json.loads(text.lstrip("﻿"), object_pairs_hook=_state_types_no_dupes)
    except ValueError as exc:
        raise OwnershipError(f"state_types.json: {exc}") from None
    if not isinstance(doc, dict) or not isinstance(doc.get("states"), dict):
        raise OwnershipError("state_types.json: needs a top-level 'states' object")
    extra = sorted(set(doc) - {"_comment", "states"})
    if extra:
        raise OwnershipError(f"state_types.json: unknown top-level key(s) {extra}")
    out: StateTypes = {}
    errors: list[str] = []
    for key, row in doc["states"].items():
        where = f"state_types.json {key}"
        if not isinstance(row, dict) or set(row) != {"anchor", "owner", "state_type"}:
            errors.append(f"{where}: row must be exactly "
                          '{"anchor": [x, y] | null, "owner": TAG, "state_type": "..."}')
            continue
        if not isinstance(row["owner"], str) or not row["owner"]:
            errors.append(f"{where}: 'owner' must be a tag")
            continue
        if row["state_type"] not in STATE_TYPES:
            errors.append(f"{where}: unknown state_type {row['state_type']!r} (allowed: {', '.join(STATE_TYPES)})")
            continue
        try:
            anchor = _anchor(row["anchor"], where)
        except OwnershipError as exc:
            errors.append(str(exc))
            continue
        out[key] = (anchor, row["owner"], row["state_type"])
    if errors:
        raise OwnershipError("\n  ".join(errors))
    return out


def load_state_types(path: Path) -> StateTypes:
    """The state-types config; an absent file means no types."""
    path = Path(path)
    if not path.is_file():
        return {}
    return parse_state_types_config(path.read_text(encoding="utf-8-sig"))


def check_state_types(config: StateTypes, ownership_doc: dict, states_by_file: dict[str, list[State]],
                      defined_tags: set[str]) -> list[str]:
    """Errors in the state-types config against the land states, their naming anchors and the owners
    each state emits: a key that is not a land state, a moved anchor, a row on a state that emits no
    ``create_state``, and an owner that is not one of its ``create_state`` tags."""
    try:
        states = _check_doc(ownership_doc, states_by_file)
        current = _current_anchors(ownership_doc, states_by_file)
    except OwnershipError as exc:
        return [str(exc)]
    land = {s.key: s for ss in states_by_file.values() for s in ss}
    errors: list[str] = []
    for key in sorted(config):
        anchor, owner, _ = config[key]
        if key not in land:
            errors.append(f"state_types.json: {key} names no land state in map_data/state_regions")
            continue
        if anchor != current[key]:
            errors.append(f"state_types.json {key}: anchor {list(anchor) if anchor else None} differs from "
                          f"state_ownership.json naming_anchor {list(current[key]) if current[key] else None}"
                          " -- fix the row by hand")
        try:
            creates, _ = owner_slices(key, states[key], land[key], defined_tags)
        except OwnershipError as exc:
            errors.append(str(exc))
            continue
        if not creates:
            errors.append(f"state_types.json {key}: row on a state that emits no create_state")
        elif owner not in {tag for tag, _ in creates}:
            errors.append(f"state_types.json {key}: owner {owner} has no create_state in the state "
                          f"(its owners: {', '.join(tag for tag, _ in creates)})")
    return errors


# ---------------------------------------------------------------------------
# Render / parse
# ---------------------------------------------------------------------------

def render_file(entries: Entries, homelands: dict[str, list[str]] | None = None,
                claims: dict[str, list[str]] | None = None,
                state_types: dict[tuple[str, str], str] | None = None) -> str:
    """One history file (no BOM, LF). Header comment only when ``entries`` is empty.
    ``homelands`` adds ``add_homeland`` lines after a state's ``create_state`` blocks
    (a blank line first, as in vanilla); ``claims`` adds one ``add_claim = c:TAG`` per
    claimant, sorted, after the homelands (the blank line comes before them only when the
    state has no homelands); ``state_types`` adds ``state_type = <type>`` right after
    ``country`` in its (state, tag) block. Output is unchanged when all three are empty."""
    if not entries:
        return HEADER
    lines = [HEADER.rstrip("\n"), "STATES = {"]
    for key, creates in entries:
        lines.append(f"\ts:{key} = {{")
        for tag, provs in creates:
            lines += ["\t\tcreate_state = {",
                      f"\t\t\tcountry = c:{tag}"]
            stype = state_types.get((key, tag)) if state_types else None
            if stype:
                lines.append(f"\t\t\tstate_type = {stype}")
            lines += [f"\t\t\towned_provinces = {{ {' '.join(provs)} }}",
                      "\t\t}"]
        homes = homelands.get(key) if homelands else None
        if homes:
            lines.append("")
            lines += [f"\t\tadd_homeland = cu:{c}" for c in homes]
        owed = claims.get(key) if claims else None
        if owed:
            if not homes:
                lines.append("")
            lines += [f"\t\tadd_claim = c:{t}" for t in sorted(owed)]
        lines.append("\t}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def parse_history_text(text: str) -> list[tuple[str, list[tuple[str | None, list[str]]]]]:
    """``[(state key, [(tag | None, [provinces])])]`` in file order (duplicates kept,
    so the validator can see them). Comments are ignored."""
    text = _strip_comments(text.lstrip("﻿"))
    out = []
    idx = 0
    while True:
        m = _HISTORY_STATE.search(text, idx)
        if not m:
            break
        open_idx = text.index("{", m.end() - 1)
        close_idx = _match_brace(text, open_idx)
        body = text[open_idx + 1:close_idx]
        creates = []
        j = 0
        while True:
            cm = _CREATE.search(body, j)
            if not cm:
                break
            c_open = body.index("{", cm.end() - 1)
            c_close = _match_brace(body, c_open)
            cbody = body[c_open + 1:c_close]
            tm = _COUNTRY.search(cbody)
            pm = _OWNED.search(cbody)
            creates.append((tm.group(1) if tm else None,
                            [_norm(t) for t in _HEX.findall(pm.group(1))] if pm else []))
            j = c_close + 1
        out.append((m.group(1), creates))
        idx = close_idx + 1
    return out


def parse_homelands(text: str) -> dict[str, list[str]]:
    """``{state key: [culture id, ...]}`` of the ``add_homeland`` lines in one history
    file; states without any are absent. Comments are ignored."""
    text = _strip_comments(text.lstrip("﻿"))
    out: dict[str, list[str]] = {}
    idx = 0
    while True:
        m = _HISTORY_STATE.search(text, idx)
        if not m:
            return out
        open_idx = text.index("{", m.end() - 1)
        close_idx = _match_brace(text, open_idx)
        homes = _HOMELAND.findall(text[open_idx + 1:close_idx])
        if homes:
            out.setdefault(m.group(1), []).extend(homes)
        idx = close_idx + 1


def parse_claims(text: str) -> dict[str, list[str]]:
    """``{state key: [claimant tag, ...]}`` (file order) of the ``add_claim`` lines in one
    history file; states without any are absent. Comments are ignored."""
    text = _strip_comments(text.lstrip("\ufeff"))
    out: dict[str, list[str]] = {}
    idx = 0
    while True:
        m = _HISTORY_STATE.search(text, idx)
        if not m:
            return out
        open_idx = text.index("{", m.end() - 1)
        close_idx = _match_brace(text, open_idx)
        owed = _CLAIM.findall(text[open_idx + 1:close_idx])
        if owed:
            out.setdefault(m.group(1), []).extend(owed)
        idx = close_idx + 1


def parse_state_types(text: str) -> dict[tuple[str, str], list[str]]:
    """``{(state key, tag): [state type, ...]}`` of the ``state_type`` lines inside each
    ``create_state`` of one history file (a list, so a doubled line shows); blocks without one are
    absent, and a block with no ``country`` is keyed by ``""``. Comments are ignored."""
    text = _strip_comments(text.lstrip("﻿"))
    out: dict[tuple[str, str], list[str]] = {}
    idx = 0
    while True:
        m = _HISTORY_STATE.search(text, idx)
        if not m:
            return out
        open_idx = text.index("{", m.end() - 1)
        close_idx = _match_brace(text, open_idx)
        body = text[open_idx + 1:close_idx]
        j = 0
        while True:
            cm = _CREATE.search(body, j)
            if not cm:
                break
            c_open = body.index("{", cm.end() - 1)
            c_close = _match_brace(body, c_open)
            cbody = body[c_open + 1:c_close]
            types = _STATE_TYPE.findall(cbody)
            if types:
                tm = _COUNTRY.search(cbody)
                out.setdefault((m.group(1), tm.group(1) if tm else ""), []).extend(types)
            j = c_close + 1
        idx = close_idx + 1


def normalize_text(text: str) -> str:
    """For byte-compare freshness checks: drop a BOM and CRLF -> LF (git's
    ``core.autocrlf`` checks generated LF files out as CRLF)."""
    return text.lstrip("﻿").replace("\r\n", "\n")


# ---------------------------------------------------------------------------
# Validate emitted files
# ---------------------------------------------------------------------------

def check(history_texts: dict[str, str], ownership_doc: dict, states_by_file: dict[str, list[State]],
          defined_tags: set[str], homelands: Homelands | None = None,
          culture_ids: set[str] | None = None,
          claims: Claims | None = None,
          state_types: StateTypes | None = None) -> tuple[list[str], list[tuple[str, str]]]:
    """Validate emitted history against ``map_data``, the JSON and the defined
    tags. Returns ``(errors, held_back)``; ``held_back`` lists JSON owners whose
    tag is undefined (the caller decides whether that is an error). The expected
    blocks come from :func:`owner_slices`, as in :func:`plan`, so an unowned or
    out-of-scope state without its ``c:UNO`` block (or with another owner) fails as
    an owner mismatch.

    ``culture_ids`` (the ``common/cultures`` ids) makes every emitted ``add_homeland``
    id without a culture definition an error. ``homelands`` (the config, #8604) runs
    :func:`check_homelands` and makes each land state's emitted list equal its config row
    (``[]`` included -- an owned state may have none), and refuses homelands on a state
    without a ``create_state``. ``claims`` (the config, #12081; ``{}`` = none) runs
    :func:`check_claims` and makes each land state's emitted ``add_claim`` tags equal its
    row's, sorted (a state with no row must emit none). ``state_types`` (the config, #14193;
    ``{}`` = none) runs :func:`check_state_types` and makes the emitted ``state_type`` lines equal
    the rows: one line in the row's owner block, none anywhere else."""
    errors: list[str] = []
    try:
        states = _check_doc(ownership_doc, states_by_file)
    except OwnershipError as exc:
        return [str(exc)], []
    if homelands is not None:
        errors += check_homelands(homelands, ownership_doc, states_by_file, culture_ids)[0]
    if claims is not None:
        errors += check_claims(claims, ownership_doc, states_by_file, defined_tags)
    if state_types is not None:
        errors += check_state_types(state_types, ownership_doc, states_by_file, defined_tags)
    land = {s.key: s for ss in states_by_file.values() for s in ss}
    file_of = {s.key: f for f, ss in states_by_file.items() for s in ss}

    emitted: dict[str, list[tuple[str | None, list[str]]]] = {}
    emitted_homes: dict[str, list[str]] = {}
    emitted_claims: dict[str, list[str]] = {}
    emitted_types: dict[tuple[str, str], list[str]] = {}
    for fname in sorted(history_texts):
        if fname not in states_by_file:
            errors.append(f"history/states/{fname}: no map_data/state_regions/{fname} counterpart")
        try:
            parsed = parse_history_text(history_texts[fname])
        except OwnershipError as exc:
            errors.append(f"history/states/{fname}: {exc}")
            continue
        for key, creates in parsed:
            where = f"history/states/{fname} s:{key}"
            if key not in land:
                errors.append(f"{where}: not a land state in map_data")
                continue
            if file_of[key] != fname:
                errors.append(f"{where}: belongs in {file_of[key]} (its map_data file)")
            if key in emitted:
                errors.append(f"{where}: state appears more than once in history")
                continue
            emitted[key] = creates
        for key, homes in parse_homelands(history_texts[fname]).items():
            if key in land:
                emitted_homes.setdefault(key, homes)
        for key, owed in parse_claims(history_texts[fname]).items():
            if key in land:
                emitted_claims.setdefault(key, owed)
        for (key, tag), types in parse_state_types(history_texts[fname]).items():
            if key in land:
                emitted_types.setdefault((key, tag), types)

    if state_types is not None:
        want_types = {(key, row[1]): [row[2]] for key, row in state_types.items()}
        for kt in sorted(set(want_types) | set(emitted_types)):
            if emitted_types.get(kt, []) != want_types.get(kt, []):
                errors.append(f"s:{kt[0]} c:{kt[1]}: state_type {emitted_types.get(kt, [])} differs from "
                              f"state_types.json {want_types.get(kt, [])} -- regenerate")

    for fname in sorted(states_by_file):
        if fname not in history_texts:
            errors.append(f"history/states/{fname} is missing -- run generate_state_history.py")

    held_back: list[tuple[str, str]] = []
    claimed: dict[str, str] = {}
    for key in sorted(land):
        rec = states[key]
        creates = emitted.get(key, [])
        st = land[key]
        own = set(st.provinces)
        homes = emitted_homes.get(key, [])
        if culture_ids is not None:
            for c in homes:
                if c not in culture_ids:
                    errors.append(f"s:{key}: add_homeland = cu:{c} has no common/cultures definition")
        if homelands is not None and homes and not creates:
            errors.append(f"s:{key}: add_homeland on a state without a create_state")
        for tag, provs in creates:
            if tag is None:
                errors.append(f"s:{key}: create_state without 'country = c:TAG'")
                continue
            if tag not in defined_tags:
                errors.append(f"s:{key}: c:{tag} has no (non-dynamic) common/country_definitions entry")
            for t in provs:
                if t not in own:
                    errors.append(f"s:{key}: owned province {t} is not a province of the state")
                elif t in claimed:
                    errors.append(f"s:{key}: province {t} assigned twice ({claimed[t]} and c:{tag})")
                else:
                    claimed[t] = f"c:{tag}"
        try:
            expected, held = owner_slices(key, rec, st, defined_tags)
        except OwnershipError as exc:
            errors.append(str(exc))
            continue
        held_back += [(key, tag) for tag in held]
        if homelands is not None and key in homelands and creates and homes != homelands[key][1]:
            errors.append(f"s:{key}: add_homeland {homes} differs from state_homelands.json "
                          f"{homelands[key][1]} -- regenerate")
        if claims is not None:
            want = sorted(claims[key][1]) if key in claims else []
            have = emitted_claims.get(key, [])
            if have != want:
                errors.append(f"s:{key}: add_claim {have} differs from state_claims.json "
                              f"{want} -- regenerate")
        got = sorted((t or "", sorted(p)) for t, p in creates)
        if got != sorted(expected):
            if not expected and creates:
                errors.append(f"s:{key}: emitted owner(s) {sorted({t for t, _ in got})} but the ownership map "
                              "gives no defined owner")
            elif {t for t, _ in got} != {t for t, _ in expected}:
                errors.append(f"s:{key}: emitted owner(s) {sorted({t for t, _ in got})} differ from "
                              f"state_ownership.json {sorted({t for t, _ in expected})} -- regenerate")
            else:
                errors.append(f"s:{key}: owned_provinces differ from state_ownership.json "
                              "(missing or extra provinces) -- regenerate")
    return errors, held_back
