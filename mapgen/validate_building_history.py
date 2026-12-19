#!/usr/bin/env python3
"""Independent tech-gate verifier for ``common/history/buildings/*.txt``.

A building or production method in a country that has not researched its unlocking
technology crashes the game at load. This script re-derives the answer from scratch and
shares **no code** with ``generate_building_history.py`` / ``worldgen/building_history.py``
(own scanner, own effect evaluator, own gate), so a bug in the generator's selection logic
cannot hide here.

It parses the **emitted** building files and the **current** ``common/history/countries``
and fails on:

* a tag whose techs / laws cannot be fully resolved from its start-setup block and that
  still has a building or method needing any tech or law (unresolved = no techs, no laws; the
  tax, ruling-IG, institution and election lines, ``add_company`` and its ``company:<id>`` block are skipped,
  they gate nothing);
* a company ownership (``add_ownership = { company = { ... } }``, #12148) whose type the owner's country-history block
  does not ``add_company``, or whose country is not the owner;
* a building whose ``unlocking_technologies`` are not all researched by the owner, or that
  has a ``possible`` trigger;
* a production method whose techs are not all researched, whose ``unlocking_laws`` has none
  active, whose ``disallowing_laws`` are active, whose ``unlocking_production_methods``
  are not all among the building's chosen methods, or that carries an
  ``unlocking_principles`` / ``unlocking_identity`` / ``unlocking_company_categories`` /
  ``unlocking_geographic_regions`` entry;
* a building without exactly one method per production method group;
* the method mix (#14384): a group the mix leaves alone (a method with ``unlocking_laws`` or ``disallowing_laws``, an
  ``ownership`` / ``automation`` / ``home_workshops`` group, a ``pmg_training*`` group or any group of a
  ``05_military.txt`` building) whose method is not the default-first one the owner may use, given the building's
  earlier methods; and a building whose methods employ fewer people per level than its default-first set (the
  ``is_default`` method, else the first permitted, group by group). A group in ``best_permitted_groups``
  (``profiles.json``) is exempt from the first check;
* a ``region_state`` the state history does not create, a ``c:UNO`` block, an owner that is
  not a defined country, an unknown building / method id;
* the vanilla parity caps (#12166), read from ``vanilla_buildings.json`` and the ``cap_exceptions`` of
  ``state_overrides.json`` in the config folder: a type whose levels summed over the world exceed vanilla's world total
  of it (a type the table lacks is capped at 0), a (state, owner) holding above vanilla's largest holding of a type
  with no exception recording at least its levels, and two ``create_building`` blocks of one type in one holding (the
  engine keeps the larger level, so the second would not add). A block's level is the sum of every ownership entry's
  ``levels``, or its ``level``.

Gate semantics are deliberately the strict reading (every listed tech / law / method is
required) so that the verifier can only reject more than the engine, never less.

Usage::

    python mapgen/validate_building_history.py            # exit 1 on any violation
    python mapgen/validate_building_history.py --root DIR # another mod root (fixtures)
    python mapgen/validate_building_history.py --config-dir DIR  # another building_history config folder
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parent.parent
GATE_FIELDS_BLOCK = ("unlocking_principles", "unlocking_identity", "unlocking_company_categories",
                     "unlocking_geographic_regions")


# --- a tiny scanner: depth-aware statement list -------------------------------------------

def _clean(text: str) -> str:
    return re.sub(r"#[^\n]*", "", text.replace("﻿", ""))


def _statements(body: str) -> list[tuple[str, str | None, str]]:
    """Statements of one block body as ``(key, kind, value)`` where kind is ``'='`` and value a
    scalar, ``'{'`` and value the raw inner text of a block, or ``(None-key)`` bare words."""
    out: list[tuple[str, str | None, str]] = []
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c.isspace():
            i += 1
            continue
        j = i
        if c == '"':
            j = body.index('"', i + 1) + 1
        else:
            while j < n and not body[j].isspace() and body[j] not in "={}":
                j += 1
        key = body[i:j].strip('"')
        k = j
        while k < n and body[k].isspace():
            k += 1
        if k < n and body[k] in "=<>!?" and key:
            while k < n and body[k] in "=<>!?":
                k += 1
            while k < n and body[k].isspace():
                k += 1
            if k < n and body[k] == "{":
                depth, m = 0, k
                while m < n:
                    if body[m] == "{":
                        depth += 1
                    elif body[m] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    m += 1
                else:
                    raise ValueError("unbalanced braces")
                out.append((key, "{", body[k + 1:m]))
                i = m + 1
            else:
                if body[k] == '"':
                    e = body.index('"', k + 1) + 1
                else:
                    e = k
                    while e < n and not body[e].isspace() and body[e] not in "{}":
                        e += 1
                out.append((key, "=", body[k:e].strip('"')))
                i = e
        else:
            if key:
                out.append((key, None, ""))
            i = max(j, i + 1)
    return out


def _words(body: str) -> list[str]:
    return [k for k, kind, _ in _statements(body) if kind is None]


def _blocks(path: Path) -> dict[str, str]:
    return {k: v for k, kind, v in _statements(_clean(path.read_text(encoding="utf-8"))) if kind == "{"}


def _field_words(body: str, name: str) -> list[str]:
    for k, kind, v in _statements(body):
        if k == name and kind == "{":
            return _words(v)
    return []


def _has(body: str, name: str) -> bool:
    return any(k == name for k, _, _ in _statements(body))


# --- definitions ----------------------------------------------------------------------------

def load_defs(root: Path):
    c = root / "common"
    buildings, groups, pms, law_group, ctypes = {}, {}, {}, {}, {}
    for p in sorted((c / "buildings").glob("*.txt")):
        for k, v in _blocks(p).items():
            buildings[k] = {"techs": _field_words(v, "unlocking_technologies"),
                            "groups": _field_words(v, "production_method_groups"), "possible": _has(v, "possible"),
                            "file": p.name}
    for p in sorted((c / "production_method_groups").glob("*.txt")):
        for k, v in _blocks(p).items():
            groups[k] = _field_words(v, "production_methods")
    for p in sorted((c / "production_methods").glob("*.txt")):
        for k, v in _blocks(p).items():
            pms[k] = {"techs": _field_words(v, "unlocking_technologies"), "laws_in": _field_words(v, "unlocking_laws"),
                      "laws_out": _field_words(v, "disallowing_laws"), "pms_in": _field_words(v, "unlocking_production_methods"),
                      "bad": [f for f in GATE_FIELDS_BLOCK if _has(v, f)],
                      "default": any(a == "is_default" and d == "=" and x == "yes" for a, d, x in _statements(v)),
                      "jobs": _employment(v)}
    for p in sorted((c / "laws").glob("*.txt")):
        for k, v in _blocks(p).items():
            g = [x for kk, kind, x in _statements(v) if kk == "group" and kind == "="]
            law_group[k] = g[0] if g else k
    for p in sorted((c / "country_definitions").glob("*.txt")):
        for k, v in _blocks(p).items():
            if re.fullmatch(r"[A-Z][A-Z0-9]{2}", k) and not re.search(r"dynamic_country_definition\s*=\s*yes", v):
                m = re.search(r"country_type\s*=\s*(\w+)", v)
                ctypes[k] = m.group(1) if m else None
    effects = {}
    for p in sorted((c / "scripted_effects").glob("*.txt")):
        effects.update(_blocks(p))
    return buildings, groups, pms, law_group, ctypes, effects


def _employment(body: str) -> int:
    """People employed per level: the ``building_employment_*_add`` lines of ``building_modifiers.level_scaled``."""
    for k, kd, v in _statements(body):
        if k == "building_modifiers" and kd == "{":
            for k2, kd2, v2 in _statements(v):
                if k2 == "level_scaled" and kd2 == "{":
                    return sum(int(float(x)) for a, ad, x in _statements(v2)
                               if a.startswith("building_employment_") and a.endswith("_add") and ad == "=")
    return 0


# --- tech / law resolution (from the emitted country history only) ---------------------------

class Unresolved(Exception):
    pass


def _run(body: str, ctype, techs: set, laws: dict, effects, law_group, stack=()):
    prev = None
    for key, kind, val in _statements(body):
        was, prev = prev, None
        if key == "add_technology_researched" and kind == "=":
            techs.add(val)
        elif (key == "add_era_researched" or key.startswith(("ig:", "company:"))
              or key in ("set_tax_level", "add_taxed_goods", "add_modifier", "set_institution_investment_level",
                         "set_next_election_date", "add_company")):
            pass   # effect_native_conscription_N adds a modifier; ruling IGs, institutions and the election date
            # (#6638 phase B); a start company and its company: block (#12148); no effect on techs or laws
        elif key == "activate_law" and kind == "=" and val.startswith("law_type:"):
            law = val.split(":", 1)[1]
            laws[law_group.get(law, law)] = law
        elif key == "if" and kind == "{":
            inner = _statements(val)
            lim = [s for s in inner if s[0] == "limit"]
            if len(lim) != 1 or lim[0][1] != "{":
                raise Unresolved("if without evaluable limit")
            conds = _statements(lim[0][2])
            if len(conds) != 1 or conds[0][0] != "is_country_type" or conds[0][1] != "=":
                raise Unresolved("unevaluable limit")
            prev = (ctype == conds[0][2])
            if prev:
                rest = "\n".join(f"{k} = {{ {v} }}" if kd == "{" else (f"{k} = {v}" if kd == "=" else k)
                                 for k, kd, v in inner if k != "limit")
                _run(rest, ctype, techs, laws, effects, law_group, stack)
        elif key == "else" and kind == "{":
            if was is None:
                raise Unresolved("else without if")
            if not was:
                _run(val, ctype, techs, laws, effects, law_group, stack)
        elif kind == "=" and val == "yes" and key in effects:
            if key in stack:
                raise Unresolved("cycle")
            _run(effects[key], ctype, techs, laws, effects, law_group, stack + (key,))
        else:
            raise Unresolved(f"cannot evaluate {key}")


def tag_sets(root: Path, ctypes, effects, law_group) -> dict[str, tuple[set, set] | None]:
    """``{tag: (techs, laws)}`` or ``None`` for an unresolvable / duplicated / undefined tag."""
    out: dict[str, tuple[set, set] | None] = {}
    seen: dict[str, int] = {}
    for p in sorted((root / "common" / "history" / "countries").glob("*.txt")):
        for key, kind, val in _statements(_clean(p.read_text(encoding="utf-8"))):
            if key != "COUNTRIES" or kind != "{":
                continue
            for k2, kd2, v2 in _statements(val):
                if not (k2.startswith("c:") and kd2 == "{"):
                    continue
                tag = k2[2:]
                seen[tag] = seen.get(tag, 0) + 1
                if tag not in ctypes or seen[tag] > 1:
                    out[tag] = None
                    continue
                techs: set = set()
                laws: dict = {}
                try:
                    _run(v2, ctypes[tag], techs, laws, effects, law_group)
                    out[tag] = (techs, set(laws.values()))
                except (Unresolved, ValueError):
                    out[tag] = None
    return out


def tag_companies(root: Path) -> dict[str, set[str]]:
    """``{tag: company types}`` its ``common/history/countries`` block adds with ``add_company`` (#12148)."""
    out: dict[str, set[str]] = {}
    for p in sorted((root / "common" / "history" / "countries").glob("*.txt")):
        for key, kind, val in _statements(_clean(p.read_text(encoding="utf-8"))):
            if key == "COUNTRIES" and kind == "{":
                for k2, kd2, v2 in _statements(val):
                    if k2.startswith("c:") and kd2 == "{":
                        out.setdefault(k2[2:], set()).update(
                            v.split(":", 1)[1] for k, kd, v in _statements(v2)
                            if k == "add_company" and kd == "=" and v.startswith("company_type:"))
    return out


# --- emitted buildings --------------------------------------------------------------------------

def _owners(root: Path) -> dict[str, set[str]]:
    res: dict[str, set[str]] = {}
    for p in sorted((root / "common" / "history" / "states").glob("*.txt")):
        for key, kind, val in _statements(_clean(p.read_text(encoding="utf-8"))):
            if key != "STATES" or kind != "{":
                continue
            for sk, sd, sv in _statements(val):
                if sk.startswith("s:") and sd == "{":
                    for ck, cd, cv in _statements(sv):
                        if ck == "create_state" and cd == "{":
                            for k3, d3, v3 in _statements(cv):
                                if k3 == "country" and d3 == "=" and v3.startswith("c:"):
                                    res.setdefault(sk[2:], set()).add(v3[2:])
    return res


def _parity(config_dir: Path, owners: dict[str, set[str]]):
    """``({building: (world total, largest holding)}, {(state, tag, building): accepted levels}, errors)``."""
    pf = config_dir / "vanilla_buildings.json"
    if not pf.exists():
        return {}, {}, [f"{pf.name}: missing in {config_dir} -- run mapgen/measure_vanilla_buildings.py (#12166)"]
    caps = {}
    for b, r in (json.loads(pf.read_text(encoding="utf-8-sig")).get("types") or {}).items():
        caps[b] = (int(r["total"]), int(r["largest"]))
    accepted = {}
    ov = config_dir / "state_overrides.json"
    rows = json.loads(ov.read_text(encoding="utf-8-sig")).get("states", []) if ov.exists() else []
    for o in rows:
        tags = [o["owner"]] if o.get("owner") else sorted(owners.get(o["key"], set()))
        for b, e in (o.get("cap_exceptions") or {}).items():
            for t in tags:
                accepted[(o["key"], t, b)] = max(accepted.get((o["key"], t, b), 0), int(e.get("levels", 0)))
    return caps, accepted, []


def _block_level(body: str) -> int:
    total = 0
    for k, kd, v in _statements(body):
        if k == "add_ownership" and kd == "{":
            for _, od, ov in _statements(v):
                if od == "{":
                    total += sum(int(x) for a, ad, x in _statements(ov) if a == "levels" and ad == "=")
        elif k == "level" and kd == "=" and v.lstrip("-").isdigit():
            total += int(v)
    return total


def verify_texts(texts: dict[str, str], root: Path, config_dir: Path | None = None) -> list[str]:
    buildings, groups, pms, law_group, ctypes, effects = load_defs(root)
    sets = tag_sets(root, ctypes, effects, law_group)
    firms = tag_companies(root)
    owners = _owners(root)
    cdir = config_dir or root / "mapgen" / "config" / "building_history"
    caps, accepted, errs = _parity(cdir, owners)
    prof = cdir / "profiles.json"
    best = frozenset(json.loads(prof.read_text(encoding="utf-8-sig")).get("best_permitted_groups", [])
                     if prof.exists() else [])
    held: dict[tuple[str, str, str], list[int]] = {}
    for name, text in sorted(texts.items()):
        try:
            top = [(k, kd, v) for k, kd, v in _statements(_clean(text))]
        except ValueError as exc:
            errs.append(f"{name}: {exc}")
            continue
        if text.count("{") != text.count("}"):
            errs.append(f"{name}: braces do not balance")
            continue
        for k, kd, v in top:
            if k != "BUILDINGS" or kd != "{":
                errs.append(f"{name}: unexpected top-level entry {k!r}")
                continue
            for sk, sd, sv in _statements(v):
                if not (sk.startswith("s:") and sd == "{"):
                    errs.append(f"{name}: unexpected entry {sk!r} under BUILDINGS")
                    continue
                state = sk[2:]
                for rk, rd, rv in _statements(sv):
                    if not (rk.startswith("region_state:") and rd == "{"):
                        errs.append(f"{name}: {state}: unexpected entry {rk!r}")
                        continue
                    tag = rk.split(":", 1)[1]
                    where = f"{name}: {state}/c:{tag}"
                    if tag == "UNO":
                        errs.append(f"{where}: buildings for c:UNO")
                    if ctypes.get(tag) == "decentralized":
                        errs.append(f"{where}: buildings for decentralized c:{tag} (no economy)")
                    if tag not in owners.get(state, set()):
                        errs.append(f"{where}: history/states does not create this (state, owner)")
                    if tag not in sets:
                        errs.append(f"{where}: no c:{tag} block in common/history/countries")
                    s = sets.get(tag)
                    techs, laws = s if s else (set(), set())
                    for bk, bd, bv in _statements(rv):
                        if bk != "create_building" or bd != "{":
                            errs.append(f"{where}: unexpected entry {bk!r}")
                            continue
                        errs += _check_building(where, tag, s is not None, techs, laws, bv, buildings, groups, pms,
                                                firms.get(tag, set()), best)
                        bid = next((x for kk, kdd, x in _statements(bv) if kk == "building" and kdd == "="), None)
                        if bid:
                            held.setdefault((state, tag, bid), []).append(_block_level(bv))
    world: dict[str, int] = {}
    for (state, tag, bid), lvs in sorted(held.items()):
        if len(lvs) > 1:
            errs.append(f"{state}/c:{tag}: {len(lvs)} create_building blocks of {bid} (the engine keeps the larger "
                        f"level; emit one block per building)")
        lv = max(lvs)
        world[bid] = world.get(bid, 0) + lv
        largest = caps.get(bid, (0, 0))[1]
        if caps and lv > largest and accepted.get((state, tag, bid), 0) < lv:
            errs.append(f"{state}/c:{tag}: {bid} {lv} levels, over vanilla's largest holding {largest} "
                        f"(vanilla_buildings.json) with no accepted cap_exceptions row (#12166)")
    for bid, lv in sorted(world.items()):
        if caps and lv > caps.get(bid, (0, 0))[0]:
            errs.append(f"{bid}: {lv} levels over the world, over vanilla's world total {caps.get(bid, (0, 0))[0]} "
                        f"(vanilla_buildings.json, #12166)")
    return errs


def _allowed(p: dict, resolved: bool, techs, laws, chosen) -> bool:
    """The strict gate on one method, as the checks below apply it."""
    if p["bad"] or any(t not in techs for t in p["techs"]) or any(x not in chosen for x in p["pms_in"]):
        return False
    if p["laws_in"] or p["laws_out"]:
        if not resolved or (p["laws_in"] and not any(l in laws for l in p["laws_in"])):
            return False
        if any(l in laws for l in p["laws_out"]):
            return False
    return True


def _default_first(g: str, groups, pms, resolved, techs, laws, chosen) -> str | None:
    cands = [m for m in groups.get(g, []) if m in pms]
    ordered = [m for m in cands if pms[m]["default"]] + [m for m in cands if not pms[m]["default"]]
    return next((m for m in ordered if _allowed(pms[m], resolved, techs, laws, chosen)), None)


def _kept_group(g: str, b: dict, groups, pms) -> bool:
    """A group the method mix (#14384) never re-picks."""
    return (b["file"] == "05_military.txt" or g.startswith("pmg_training")
            or any(w in g for w in ("ownership", "automation", "home_workshops"))
            or any(pms[m]["laws_in"] or pms[m]["laws_out"] for m in groups.get(g, []) if m in pms))


def _check_mix(where, bid, b, chosen, groups, pms, resolved, techs, laws, best) -> list[str]:
    """The method mix's two promises (#14384): kept groups stay default-first, and no building employs fewer people per
    level than its default-first set."""
    errs: list[str] = []
    picks: list[str] = []
    for g in b["groups"]:
        pick = next((m for m in chosen if m in groups.get(g, [])), None)
        if pick is None:
            return errs                          # reported above
        if g not in best and _kept_group(g, b, groups, pms):
            want = _default_first(g, groups, pms, resolved, techs, laws, picks)
            if want is not None and pick != want:
                errs.append(f"{where}: {bid}: group {g} is not mixed (#14384) but carries {pick}, not its "
                            f"default-first {want}")
        picks.append(pick)
    base: list[str] = []
    for g in b["groups"]:
        m = _default_first(g, groups, pms, resolved, techs, laws, base)
        if m is None:
            return errs
        base.append(m)
    have = sum(pms[m]["jobs"] for m in picks if m in pms)
    floor = sum(pms[m]["jobs"] for m in base)
    if have < floor:
        errs.append(f"{where}: {bid}: its methods employ {have} per level, fewer than its default-first set's {floor} "
                    f"(#14384: the mix never cuts jobs)")
    return errs


def _check_building(where, tag, resolved, techs, laws, body, buildings, groups, pms, companies=frozenset(),
                    best=frozenset()) -> list[str]:
    errs: list[str] = []
    st = _statements(body)
    bid = next((v for k, kd, v in st if k == "building" and kd == "="), None)
    if bid is None or bid not in buildings:
        return [f"{where}: unknown building {bid!r}"]
    b = buildings[bid]
    if b["possible"]:
        errs.append(f"{where}: {bid} has a possible trigger (not provable statically)")
    for t in b["techs"]:
        if t not in techs:
            errs.append(f"{where}: {bid} needs tech {t}, which c:{tag} has not researched"
                        + ("" if resolved else " (tech set unresolved)"))
    own = next((v for k, kd, v in st if k == "add_ownership" and kd == "{"), None)
    if own is not None:
        for k, kd, v in _statements(own):
            if kd == "{":
                inner = {a: c for a, ad, c in _statements(v) if ad == "="}
                if k == "building":
                    ob = inner.get("type")
                    if ob not in buildings:
                        errs.append(f"{where}: ownership building {ob!r} is unknown")
                    else:
                        for t in buildings[ob]["techs"]:
                            if t not in techs:
                                errs.append(f"{where}: ownership building {ob} needs tech {t}, which c:{tag} has not researched")
                        if buildings[ob]["possible"]:
                            errs.append(f"{where}: ownership building {ob} has a possible trigger")
                    if inner.get("country") != f"c:{tag}":
                        errs.append(f"{where}: ownership country {inner.get('country')!r} is not c:{tag}")
                elif k == "country" and inner.get("country") != f"c:{tag}":
                    errs.append(f"{where}: ownership country {inner.get('country')!r} is not c:{tag}")
                elif k == "company":
                    if inner.get("type") not in companies:
                        errs.append(f"{where}: ownership company {inner.get('type')!r} is not added by c:{tag}'s "
                                    f"common/history/countries block")
                    if inner.get("country") != f"c:{tag}":
                        errs.append(f"{where}: ownership country {inner.get('country')!r} is not c:{tag}")
    apm = next((v for k, kd, v in st if k == "activate_production_methods" and kd == "{"), None)
    chosen = _words(apm) if apm is not None else []
    for m in chosen:
        if m not in pms:
            errs.append(f"{where}: {bid}: unknown production method {m}")
        elif not any(m in groups.get(g, []) for g in b["groups"]):
            errs.append(f"{where}: {bid}: {m} is not a method of any of the building's groups")
    for g in b["groups"]:                       # methods are shared between groups, so count per group
        members = [m for m in chosen if m in groups.get(g, [])]
        if not members:
            errs.append(f"{where}: {bid}: no method for group {g}")
        elif len(members) > 1:
            errs.append(f"{where}: {bid}: two methods ({', '.join(members)}) for group {g}")
    for m in chosen:
        if m not in pms:
            continue
        p = pms[m]
        for t in p["techs"]:
            if t not in techs:
                errs.append(f"{where}: {bid}: {m} needs tech {t}, which c:{tag} has not researched"
                            + ("" if resolved else " (tech set unresolved)"))
        for x in p["bad"]:
            errs.append(f"{where}: {bid}: {m} carries {x}")
        if p["laws_in"] or p["laws_out"]:
            if not resolved:
                errs.append(f"{where}: {bid}: {m} has a law condition and c:{tag}'s laws are unresolved")
            else:
                if p["laws_in"] and not any(l in laws for l in p["laws_in"]):
                    errs.append(f"{where}: {bid}: {m} needs law {' or '.join(p['laws_in'])}")
                for l in p["laws_out"]:
                    if l in laws:
                        errs.append(f"{where}: {bid}: {m} is disallowed by law {l}")
        for x in p["pms_in"]:
            if x not in chosen:
                errs.append(f"{where}: {bid}: {m} needs method {x} among the building's methods")
    if not errs:
        errs += _check_mix(where, bid, b, chosen, groups, pms, resolved, techs, laws, best)
    return errs


def verify(root: Path, config_dir: Path | None = None) -> list[str]:
    d = root / "common" / "history" / "buildings"
    texts = {p.name: p.read_text(encoding="utf-8") for p in sorted(d.glob("*.txt"))}
    return verify_texts(texts, root, config_dir)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--config-dir", type=Path, default=None,
                    help="the building_history config folder (default <root>/mapgen/config/building_history)")
    args = ap.parse_args(argv)
    n = len(list((args.root / "common" / "history" / "buildings").glob("*.txt")))
    if n == 0:
        print("validate_building_history: no files in common/history/buildings; run generate_building_history.py first",
              file=sys.stderr)
        return 1
    errs = verify(args.root, args.config_dir)
    for e in errs:
        print(f"ERROR: {e}", file=sys.stderr)
    if errs:
        print(f"validate_building_history: {len(errs)} violation(s)", file=sys.stderr)
        return 1
    print(f"validate_building_history: {n} files pass the tech gate and the vanilla parity caps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
