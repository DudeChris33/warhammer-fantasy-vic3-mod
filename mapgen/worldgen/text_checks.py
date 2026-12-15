"""Text checks for the whole mod (board #14003): bugs a text file carries that no reference check sees.

Read-only, on the same :class:`~worldgen.references.Tree` interface as ``references.py``
(``files``, ``read``, ``exists`` and ``raw`` for the bytes), so the self-test runs on a
``MemTree``. ``references.run`` calls :func:`run` and reports what it returns as
``category = "text"`` findings, through the same allowlist.

Rules and severities (the Lead's call on #14003; "mod-authored" means the path does not
exist in the vanilla install)::

    kind                       rule                                                          severity
    loc_syntax                 every line of localization/**/*.yml is blank, a comment, the  error, file:line
                               l_<lang>: header or key:N "value" closed on that line
    loc_bom                    every localization/**/*.yml starts with a UTF-8 BOM           error
    loc_duplicate              a key defined twice for one language, one file or across      error, the second
                                                                                             site (via: the first)
    loc_shadow                 a localization/english/ key (not replace/) vanilla english    error
                               also defines; overrides belong in replace/
    script_bom                 a .txt/.gui under common/, events/, gui/ with a non-ASCII     error
                               byte and no BOM (engine: lexer.cpp:285 "should be in
                               utf8-bom encoding")
    script_bom_style           the same file ASCII-only, in a folder where every vanilla     warning
                               file has a BOM
    diplo_notification_loc     a mod diplomatic action without requires_approval = yes and   error
                               no <key>_action_notification_name / _desc loc, mod or
                               vanilla (engine: diplomatic_action_type.cpp:1903)
    diplo_lens_icon            a mod diplomatic action without show_in_lens = no and no      error
                               gfx/interface/icons/lens_toolbar_icons/<key>.dds, mod or
                               vanilla (the lens reads that file whatever texture = says,
                               #13589)
    unread_variable            a variable set in a mod-authored script file that no other    warning
                               mention reads (mod script, gui and loc); names with $ or a
                               trailing _ are dynamic and skipped
    unguarded_remove_modifier  remove_modifier = X in a mod-authored script file with no     warning
                               has_modifier = X in a limit/trigger block of an enclosing
                               block before it (braces walked, not a line window)

Each rule was measured against vanilla before it was written (scoping, #14003): every
vanilla action that does not require approval has both notification keys (46/46), every
vanilla action shown in the lens has its file (41/41), and vanilla leaves about a third of
its ``remove_modifier`` calls unguarded, hence a warning.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass

BOM = b"\xef\xbb\xbf"
ERROR = "error"
WARNING = "warning"
SEVERITY = {
    "loc_syntax": ERROR, "loc_bom": ERROR, "loc_duplicate": ERROR, "loc_shadow": ERROR,
    "script_bom": ERROR, "script_bom_style": WARNING,
    "diplo_notification_loc": ERROR, "diplo_lens_icon": ERROR,
    "unread_variable": WARNING, "unguarded_remove_modifier": WARNING,
}
SCRIPT_DIRS = ("common", "events", "gui")
DIPLO_DIR = "common/diplomatic_actions"
LENS_ICON_DIR = "gfx/interface/icons/lens_toolbar_icons"
NOTIFICATION_SUFFIXES = ("_action_notification_name", "_action_notification_desc")
#: Blocks whose contents are a condition: a has_modifier there guards a later remove_modifier.
GUARD_BLOCKS = frozenset({"limit", "trigger", "potential", "possible", "is_valid", "is_shown", "visible",
                          "filter", "condition"})

_LOC_OK = re.compile(r"^\s*(?:#.*)?$"
                     r"|^\s*l_[a-z_]+:\s*(?:#.*)?$"
                     r"|^\s*[A-Za-z0-9_.\-']+:\d*\s*\".*\"\s*(?:#.*)?$")
_LOC_KEY = re.compile(r"^\s*([A-Za-z0-9_.\-']+):\d*\s*\"")
_LOC_HEADER = re.compile(r"^\s*(l_[a-z_]+):")
_TOP_BLOCK = re.compile(r"(?m)^([A-Za-z0-9_]+)\s*=\s*\{")
_SET_VAR = re.compile(r"(?<![A-Za-z0-9_])(?:set|change|clamp)_(?:global_|local_)?variable\s*=\s*"
                      r"(?:\{[^}]*?(?<![A-Za-z0-9_])name\s*=\s*)?([A-Za-z0-9_$]+)")
_REMOVE_VAR = re.compile(r"(?<![A-Za-z0-9_])remove_(?:global_|local_)?variable\s*=\s*([A-Za-z0-9_$]+)")
_REMOVE_MOD = re.compile(r"(?<![A-Za-z0-9_])remove_modifier\s*=\s*([A-Za-z0-9_]+)")
_WORD = re.compile(r"[A-Za-z0-9_]+")
_BLOCK_NAME = re.compile(r"([A-Za-z0-9_]+)\s*\??=\s*$")


@dataclass(frozen=True)
class TextFinding:
    kind: str
    ident: str
    file: str
    line: int
    detail: str = ""

    @property
    def severity(self) -> str:
        return SEVERITY[self.kind]


def _split_comment(line: str) -> str:
    """The code part of a script line (a ``#`` outside double quotes starts the comment)."""
    if "#" not in line:
        return line
    inq = False
    for i, ch in enumerate(line):
        if ch == '"':
            inq = not inq
        elif ch == "#" and not inq:
            return line[:i]
    return line


def _code(text: str) -> str:
    return "\n".join(_split_comment(ln) for ln in text.splitlines())


def _line_at(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _mod_authored(van, rel: str) -> bool:
    return not van.exists(rel)


# --------------------------------------------------------------------------- loc

def check_loc(mod, van_loc: set[str]) -> list[TextFinding]:
    out: list[TextFinding] = []
    first: dict[tuple[str, str], tuple[str, int]] = {}
    for rel in mod.files("localization", (".yml",)):
        raw = mod.raw(rel) or b""
        if not raw.startswith(BOM):
            out.append(TextFinding("loc_bom", rel.rsplit("/", 1)[-1], rel, 0, "no UTF-8 BOM"))
        text = raw.decode("utf-8-sig", errors="replace")
        lang = "l_english"
        for n, line in enumerate(text.splitlines(), 1):
            if not _LOC_OK.match(line):
                m = _LOC_KEY.match(line)
                ident = m.group(1) if m else (line.strip()[:40] or "(blank)")
                out.append(TextFinding("loc_syntax", ident, rel, n,
                                       "not blank, a comment, the header or key:N \"value\" closed on the line"))
                continue
            h = _LOC_HEADER.match(line)
            if h and not _LOC_KEY.match(line):
                lang = h.group(1)
                continue
            m = _LOC_KEY.match(line)
            if not m or line.lstrip().startswith("#"):
                continue
            key = m.group(1)
            if (lang, key) in first:
                f0, n0 = first[(lang, key)]
                out.append(TextFinding("loc_duplicate", key, rel, n, f"first defined at {f0}:{n0}"))
            else:
                first[(lang, key)] = (rel, n)
            if rel.startswith("localization/english/") and lang == "l_english" and key in van_loc:
                out.append(TextFinding("loc_shadow", key, rel, n,
                                       "vanilla defines it; an override belongs in localization/replace/english/"))
    return out


# --------------------------------------------------------------------------- BOM

def check_script_bom(mod, van) -> list[TextFinding]:
    out: list[TextFinding] = []
    folder_all_bom: dict[str, bool] = {}
    for sub in SCRIPT_DIRS:
        for rel in mod.files(sub, (".txt", ".gui")):
            raw = mod.raw(rel) or b""
            if raw.startswith(BOM):
                continue
            if any(b > 0x7F for b in raw):
                out.append(TextFinding("script_bom", rel.rsplit("/", 1)[-1], rel, 0,
                                       "non-ASCII text and no UTF-8 BOM (lexer.cpp:285)"))
                continue
            folder = rel.rsplit("/", 1)[0]
            if folder not in folder_all_bom:
                vfiles = [f for f in van.files(folder, (".txt", ".gui")) if f.rsplit("/", 1)[0] == folder]
                folder_all_bom[folder] = bool(vfiles) and all((van.raw(f, 3) or b"") == BOM for f in vfiles)
            if folder_all_bom[folder]:
                out.append(TextFinding("script_bom_style", rel.rsplit("/", 1)[-1], rel, 0,
                                       "ASCII-only, no BOM; every vanilla file in this folder has one"))
    return out


# --------------------------------------------------------------------------- diplomatic actions

def _blocks(code: str):
    """``(key, start, body)`` for every depth-0 ``key = { ... }`` of comment-stripped code."""
    for m in _TOP_BLOCK.finditer(code):
        depth, i = 1, m.end()
        while depth and i < len(code):
            depth += {"{": 1, "}": -1}.get(code[i], 0)
            i += 1
        yield m.group(1), m.start(), code[m.end():i - 1]


def check_diplomatic_actions(mod, van, loc_keys: set[str]) -> list[TextFinding]:
    out: list[TextFinding] = []
    for rel in mod.files(DIPLO_DIR, (".txt",)):
        code = _code(mod.read(rel) or "")
        for key, start, body in _blocks(code):
            n = _line_at(code, start)
            if not re.search(r"(?<![A-Za-z0-9_])requires_approval\s*=\s*yes", body):
                missing = [key + s for s in NOTIFICATION_SUFFIXES if key + s not in loc_keys]
                if missing:
                    out.append(TextFinding("diplo_notification_loc", key, rel, n,
                                           "no loc for " + ", ".join(missing)))
            if not re.search(r"(?<![A-Za-z0-9_])show_in_lens\s*=\s*no", body):
                icon = f"{LENS_ICON_DIR}/{key}.dds"
                if not mod.exists(icon) and not van.exists(icon):
                    out.append(TextFinding("diplo_lens_icon", key, rel, n, f"no {icon}"))
    return out


# --------------------------------------------------------------------------- variables

def check_unread_variables(mod, van) -> list[TextFinding]:
    texts: list[str] = []
    sets: dict[str, tuple[str, int]] = {}
    for sub in SCRIPT_DIRS:
        for rel in mod.files(sub, (".txt", ".gui")):
            code = _code(mod.read(rel) or "")
            texts.append(code)
            if rel.endswith(".txt") and _mod_authored(van, rel):
                for m in _SET_VAR.finditer(code):
                    name = m.group(1)
                    if "$" in name or name.endswith("_"):
                        continue
                    sets.setdefault(name, (rel, _line_at(code, m.start(1))))
    for rel in mod.files("localization", (".yml",)):
        texts.append(mod.read(rel) or "")
    if not sets:
        return []
    mentions: dict[str, int] = defaultdict(int)
    writes: dict[str, int] = defaultdict(int)
    for t in texts:
        for w in _WORD.findall(t):
            if w in sets:
                mentions[w] += 1
        for m in _SET_VAR.finditer(t):
            writes[m.group(1)] += 1
        for m in _REMOVE_VAR.finditer(t):
            writes[m.group(1)] += 1
    out = []
    for name, (rel, n) in sorted(sets.items()):
        if mentions[name] - writes[name] <= 0:
            out.append(TextFinding("unread_variable", name, rel, n, "set, changed or removed, never read"))
    return out


# --------------------------------------------------------------------------- remove_modifier

def _enclosing_guarded(code: str, pos: int, name: str) -> bool:
    """True when a ``has_modifier = name`` sits in a guard block (:data:`GUARD_BLOCKS`) that is a
    direct child of a block enclosing ``pos`` and closes before it."""
    has = re.compile(r"(?<![A-Za-z0-9_])has_modifier\s*=\s*" + re.escape(name) + r"(?![A-Za-z0-9_])")
    # one frame per open block: (open index, block name, closed guard-block children)
    stack: list[tuple[int, str | None, list[str]]] = [(-1, None, [])]
    for i in range(pos):
        ch = code[i]
        if ch == "{":
            m = _BLOCK_NAME.search(code, max(0, i - 80), i)
            stack.append((i, m.group(1) if m else None, []))
        elif ch == "}" and len(stack) > 1:
            start, bname, _guards = stack.pop()
            if bname in GUARD_BLOCKS:
                stack[-1][2].append(code[start:i])
    return any(has.search(body) for _start, _name, guards in stack for body in guards)


def check_remove_modifier(mod, van) -> list[TextFinding]:
    out = []
    for sub in ("common", "events"):
        for rel in mod.files(sub, (".txt",)):
            if not _mod_authored(van, rel):
                continue
            text = mod.read(rel) or ""
            if "remove_modifier" not in text:
                continue
            code = _code(text)
            for m in _REMOVE_MOD.finditer(code):
                if not _enclosing_guarded(code, m.start(), m.group(1)):
                    out.append(TextFinding("unguarded_remove_modifier", m.group(1), rel, _line_at(code, m.start()),
                                           f"no has_modifier = {m.group(1)} in an enclosing limit or trigger"))
    return out


# --------------------------------------------------------------------------- run

def run(mod, van, mod_loc: set[str], van_loc: set[str]) -> list[TextFinding]:
    """Every text finding, sorted. ``mod_loc``/``van_loc``: the loc keys the scanner already read."""
    out = check_loc(mod, van_loc)
    out += check_script_bom(mod, van)
    out += check_diplomatic_actions(mod, van, mod_loc | van_loc)
    out += check_unread_variables(mod, van)
    out += check_remove_modifier(mod, van)
    return sorted(set(out), key=lambda f: (f.kind, f.file, f.line, f.ident))
