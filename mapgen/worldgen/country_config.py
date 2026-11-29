"""The resolved per-tag view of ``mapgen/config/country_history/*.json``.

One merge (a shared profile from ``profiles.json`` or the region baseline, then the tag, per law group) serves every
consumer, so they cannot disagree: the slave-pop gate (``pop_history.load_slavery``)
and the package ``generate_country_history`` emits (#6638 phase B): every law group
(``starting_laws``, ``country_history.plan(laws=...)``), the ruling IGs, institutions and next election
(``starting_politics``, ``plan(politics=...)``), the tax lines (``starting_budget``), the native
conscription of a decentralized tag (``starting_conscription``) and the start companies (``starting_companies``,
``plan(companies=...)``, #12148). Neutral on purpose: the pop generator must
not import the country emitter.

Pure and deterministic: files are read in sorted order, no clock, no randomness.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

SLAVERY_BANNED = "law_slavery_banned"
SLAVERY_GROUP = "lawgroup_slavery"


PROFILES_FILE = "profiles.json"
#: Package fields other than ``laws`` (which merge per law group); a tag value replaces the whole field.
DIRECT_FIELDS = ("ruling_igs", "tax_level", "taxed_goods", "tariffs", "institutions", "next_election",
                 "suggested_ig_names", "native_conscription", "companies")
#: Direct fields only a tag entry may set (never a baseline or a profile): a company is one tag's, in one home state.
TAG_ONLY_FIELDS = ("companies",)


class ConfigError(ValueError):
    """The country_history data is inconsistent (a tag names a missing profile, ...)."""


@dataclass(frozen=True)
class Resolved:
    laws: dict[str, str] = field(default_factory=dict)   # law group -> law id, merged
    package: dict = field(default_factory=dict)          # laws + every direct field, merged (no None)


def region_files(country_history_dir: Path) -> list[Path]:
    """The ``NN_<stem>.json`` region files, sorted (``profiles.json`` and ``dormant/`` are not regions)."""
    return sorted(Path(country_history_dir).glob("[0-9][0-9]_*.json"))


def load_profiles(country_history_dir: Path) -> dict[str, dict]:
    """``{name: full package}`` from ``profiles.json`` ({} when the file is absent)."""
    path = Path(country_history_dir) / PROFILES_FILE
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8")).get("profiles", {})


def layer(base: dict, top: dict) -> dict:
    """``top`` over ``base``: direct fields replace (a ``null`` removes one), ``laws`` merge per law group."""
    eff = {k: v for k, v in base.items() if k in DIRECT_FIELDS}
    eff["laws"] = dict(base.get("laws", {}))
    for name in DIRECT_FIELDS:
        if name in top:
            eff[name] = top[name]
    eff["laws"].update(top.get("laws", {}))
    return {k: v for k, v in eff.items() if v is not None}


def tag_package(entry: dict, baseline: dict, profiles: dict[str, dict]) -> dict:
    """One tag's resolved package: its profile (a full package, so the region baseline is skipped) or the
    region baseline, then the tag's own overrides. Raises :class:`ConfigError` for an unknown profile."""
    name = entry.get("profile")
    if name is None:
        return layer(baseline, entry)
    if name not in profiles:
        raise ConfigError(f"profile {name!r} is not in {PROFILES_FILE}")
    return layer(profiles[name], entry)


def load_resolved(country_history_dir: Path | None) -> dict[str, Resolved] | None:
    """``{tag: Resolved}`` over every region file in the folder, or ``None`` when the folder or
    its JSON files are not in the tree."""
    if country_history_dir is None or not Path(country_history_dir).is_dir():
        return None
    files = region_files(country_history_dir)
    if not files:
        return None
    profiles = load_profiles(country_history_dir)
    out: dict[str, Resolved] = {}
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        base = d.get("baseline", {})
        for tag, v in d.get("tags", {}).items():
            pkg = tag_package(v, base, profiles)
            out[tag] = Resolved(laws=pkg["laws"], package=pkg)
    return out


def slavery_law(resolved: dict[str, Resolved], tag: str) -> str:
    """The tag's ``lawgroup_slavery`` law, or ``law_slavery_banned`` (the engine's own fallback)."""
    r = resolved.get(tag)
    return r.laws.get(SLAVERY_GROUP, SLAVERY_BANNED) if r else SLAVERY_BANNED


def starting_budget(resolved: dict[str, Resolved]) -> dict[str, tuple[str, list[str]]]:
    """``{tag: (tax_level, taxed goods in file order)}`` from the resolved packages (#6638 phase A)."""
    return {tag: (r.package["tax_level"], list(r.package.get("taxed_goods", [])))
            for tag, r in sorted(resolved.items()) if "tax_level" in r.package}


def starting_conscription(resolved: dict[str, Resolved]) -> dict[str, int]:
    """``{tag: N}`` for the tags whose package sets ``native_conscription``: the generator emits
    ``effect_native_conscription_<N>`` for them. Only a decentralized country may carry one (the effect is
    guarded by ``is_country_type = decentralized``); ``country_history.plan`` and the validator enforce it."""
    return {tag: r.package["native_conscription"] for tag, r in sorted(resolved.items())
            if "native_conscription" in r.package}


def starting_companies(resolved: dict[str, Resolved]) -> dict[str, list[tuple[str, str, str | None]]]:
    """``{tag: [(company type, home state, establishment date or None)]}`` in data order, for the tags whose package
    sets ``companies`` (#12148). The generator emits ``add_company`` and the ``company:<id>`` block for each."""
    return {tag: [(c["type"], c["state"], c.get("established")) for c in r.package["companies"]]
            for tag, r in sorted(resolved.items()) if r.package.get("companies")}


def starting_laws(resolved: dict[str, Resolved]) -> dict[str, list[str]]:
    """``{tag: [law id, ...]}``: every law of the tag's resolved package, sorted by law group (#6638 phase B), so the
    order does not depend on how the baseline, profile and tag merged. The generator activates them all in place of
    ``effect_starting_politics_traditional``; the data covers every unlinked group, plus a group linked to the
    social hierarchy the tag's definition names (``lawgroup_lizardmen_caste``, #8465; the validator's cardinality
    rule)."""
    return {tag: [law for _, law in sorted(resolved[tag].laws.items())] for tag in sorted(resolved)}


def starting_politics(resolved: dict[str, Resolved]) -> dict[str, tuple[list[str], list[tuple[str, int]], str | None]]:
    """``{tag: (ruling IGs in file order, [(institution, level)] sorted by id with levels above 0 only, next election
    date or None)}`` from the resolved packages (#6638 phase B). The IG order is the data's: the generator relies on
    no meaning of the first ruling IG."""
    out: dict[str, tuple[list[str], list[tuple[str, int]], str | None]] = {}
    for tag in sorted(resolved):
        pkg = resolved[tag].package
        inst = [(i, int(lvl)) for i, lvl in sorted(pkg.get("institutions", {}).items()) if int(lvl) > 0]
        out[tag] = (list(pkg.get("ruling_igs", [])), inst, pkg.get("next_election"))
    return out
