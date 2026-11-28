#!/usr/bin/env python3
"""Unstack hubs that have room (#9786): audit, propose, render and apply own anchors for
``stack_on`` rows in ``mapgen/config/hub_worksheet.json``.

Chris's rule (2026-10-28, strict since 2026-11-25): a state gives its own province to min(P, S)
hubs, P its passable provinces and S its slots (5 with a passable sea coast, else 4), and adds no
province to do it. Only slot-holding rows count: under the equal join (#11763) a merged state holds
one row per kind, and the other members' rows are ``unplaced``. Partial states (P < S) release their
stacked rows into the spare provinces (P minus the seeded rows) in the order farm, mine, wood, port
(Chris, 2026-11-25). The placement rules live in ``worldgen/hub_placement.py``.

Reads committed and derived files only, never ``sources/``: ``map_data/provinces.png``,
``mapgen/derived/{provinces_index,land_regions_index,hub_anchors_index,canon_city_provinces_index,
sea_zones_index}.json``, ``mapgen/config/hub_worksheet.json``, ``mapgen/derived/arable_heatmap.png``,
``map_data/heightmap.png`` and ``gfx/map/terrain/mask_woodlands_0{1,2,3}.png``; the land state files
only to label a state with its ``STATE_`` key (a stale file after a provinces-only pass shows ``?``).
Run it on a provinces pass (``generate_provinces.py`` alone): state membership is
``land_regions_index.json``, so the stale state files do not matter.

Modes (combinable; output in the gitignored ``scratchpad/``):

* ``--audit``: ``hub_unstack_audit.{csv,md}``, one row per state with a stacked worksheet row;
* ``--propose``: ``hub_anchor_proposal.{json,csv}``, the released rows' new anchors and the kept
  stacks' counts, with the input hashes;
* ``--render``: ``hub_anchor_proposal.png`` (half scale) and ``hub_anchor_proposal_crops.png``
  (a tile per releasing state): old host (red ring), new anchor (kind colour), other anchors,
  hub-free canon dots (cyan), province edges on a height and woodland backdrop (``--globe`` draws
  on the committed reprojected globe instead);
* ``--apply``: an explicit authoring action, like ``--rekey-economics``. It edits only the rows the
  proposal names: a released row gets its new ``anchor``, loses ``stack_on`` and its stacking and
  old placement note clauses, and gains ``anchor: <rule> (#9786)``; a kept stack's note gets
  ``stacked: P passable provinces for S slots (#9786)``. Name and ``source`` are untouched, one
  ``json.dumps(row, ensure_ascii=False)`` per line as the file is laid out. It refuses a proposal
  whose input hashes no longer match, one made on an index older than #11763 (no ``unplaced``
  list: slot holders there are predicted, not read), and an anchor another row already holds.

An index without ``unplaced`` (older than #11763) is audited by predicting the slot holders the way
the 2026-11-25 scoping audit did (seeded beats stacked, then the placed row, then authored order;
rows the old filter dropped resolve to the nearest state province), so ``--audit`` at that HEAD
reproduces its verdicts. Deterministic: integer scores, ties to the lowest y then x.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

from config import map_config  # noqa: E402
from worldgen import hub_placement as hp  # noqa: E402
from worldgen import raster, schema  # noqa: E402
from worldgen.state_adjacency import parse_state_files  # noqa: E402

Image.MAX_IMAGE_PIXELS = None  # the 16384x7232 heightmap

REPO_ROOT = TOOLS_DIR.parent
DERIVED_DIR = TOOLS_DIR / "derived"
SCRATCH_DIR = TOOLS_DIR.parent / "scratchpad"  # QA renders and previews; gitignored at the repo root
STATE_DIR = REPO_ROOT / "map_data" / "state_regions"
GLOBE_PATH = REPO_ROOT / "sources" / "originals" / "terraqueous_globe_reprojected.png"  # --globe only
PATHS = {
    "worksheet": TOOLS_DIR / "config" / "hub_worksheet.json",
    "hub_index": DERIVED_DIR / "hub_anchors_index.json",
    "provinces_png": REPO_ROOT / "map_data" / "provinces.png",
    "provinces_index": DERIVED_DIR / "provinces_index.json",
    "land_regions_index": DERIVED_DIR / "land_regions_index.json",
    "canon_cities": DERIVED_DIR / "canon_city_provinces_index.json",
    "sea_zones_index": DERIVED_DIR / "sea_zones_index.json",
}
FIELD_PATHS = {
    "arable": DERIVED_DIR / "arable_heatmap.png",
    "heightmap": REPO_ROOT / "map_data" / "heightmap.png",
    "wood": [REPO_ROOT / "gfx" / "map" / "terrain" / f"mask_woodlands_0{i}.png" for i in (1, 2, 3)],
}
#: The files a proposal is only valid against (``--apply`` re-hashes them).
HASHED = ("worksheet", "hub_index", "provinces_png", "provinces_index", "land_regions_index",
          "canon_cities")
CANVAS_W, CANVAS_H = map_config.PROVINCES_SIZE
WRAP_X = map_config.WRAP_X
KINDS = ("city", "port", "farm", "mine", "wood")
CROP_MARGIN = 24
#: Search radius for the state of a row the pre-#11763 filter dropped (the scoping audit's).
DROPPED_RADIUS = 40
_STACK_CLAUSE = re.compile(r"\bstack(ed)?\b", re.I)


def log(msg: str, t0: float | None = None) -> None:
    print((f"[{time.time() - t0:6.1f}s] " if t0 is not None else "") + msg, flush=True)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _code(h: str) -> int:
    return int(h.lstrip("xX"), 16)


def _hex(code: int) -> str:
    return f"x{int(code):06X}"


def _shift4(a: np.ndarray, wrap_x: bool) -> list[np.ndarray]:
    """The four 4-neighbour views (x wraps when ``wrap_x``, y never); 0 off-canvas."""
    up = np.zeros_like(a)
    up[:-1] = a[1:]
    down = np.zeros_like(a)
    down[1:] = a[:-1]
    if wrap_x:
        left, right = np.roll(a, 1, axis=1), np.roll(a, -1, axis=1)
    else:
        left = np.zeros_like(a)
        left[:, 1:] = a[:, :-1]
        right = np.zeros_like(a)
        right[:, :-1] = a[:, 1:]
    return [left, right, up, down]


# ---------------------------------------------------------------------------
# The world, from the derived files
# ---------------------------------------------------------------------------

class World:
    """Province labels, state (region) membership, passable seas and flags off the derived files."""

    def __init__(self, paths: dict, t0: float | None = None) -> None:
        rgb = raster.read_rgb_png(paths["provinces_png"])
        if rgb.shape[:2] != (CANVAS_H, CANVAS_W):
            raise SystemExit(f"{paths['provinces_png']}: expected {CANVAS_W}x{CANVAS_H}")
        pi = json.loads(paths["provinces_index"].read_text(encoding="utf-8"))
        self.n_land = int(pi["land_provinces"])
        cells = pi["cells"]
        n = max(int(c["label"]) for c in cells)
        code = ((rgb[..., 0].astype(np.int32) << 16) | (rgb[..., 1].astype(np.int32) << 8)
                | rgb[..., 2].astype(np.int32))
        del rgb
        c2l = {_code(c["hex"]): int(c["label"]) for c in cells}
        uniq, inv = np.unique(code, return_inverse=True)
        missing = [int(k) for k in uniq.tolist() if int(k) not in c2l]
        if missing:
            raise SystemExit(f"provinces.png colours not in provinces_index.json: "
                             f"{[_hex(k) for k in missing[:6]]} (stale index)")
        self.lab = np.array([c2l[int(k)] for k in uniq.tolist()], dtype=np.int32)[inv].reshape(code.shape)
        del code, inv
        self.cell = {int(c["label"]): c for c in cells}
        self.label_of_code = c2l
        self.is_land = np.zeros(n + 1, dtype=bool)
        self.impassable = np.zeros(n + 1, dtype=bool)
        self.archipelago = np.zeros(n + 1, dtype=bool)
        self.placeholder = np.zeros(n + 1, dtype=bool)
        for c in cells:
            lab = int(c["label"])
            self.is_land[lab] = c["kind"] == "land"
            self.impassable[lab] = bool(c.get("impassable"))
            self.archipelago[lab] = bool(c.get("archipelago"))
            self.placeholder[lab] = bool(c.get("placeholder"))
        lr = json.loads(paths["land_regions_index"].read_text(encoding="utf-8"))
        self.region_of = np.zeros(n + 1, dtype=np.int32)
        self.regions: dict[int, dict] = {}
        for c in lr["cells"]:
            self.regions[int(c["region"])] = c
            for p in c["provinces"]:
                self.region_of[int(p)] = int(c["region"])
        self.reg = self.region_of[self.lab]
        # Passable sea state per sea label: zones sharing a key are one state (min id), impassable
        # if any member is (generate_land_regions._sea_state_of_zone / _impassable_sea_states).
        zones = json.loads(paths["sea_zones_index"].read_text(encoding="utf-8"))["cells"]
        groups: dict[str, list[dict]] = {}
        for z in zones:
            groups.setdefault(z["key"], []).append(z)
        sea_of = np.zeros(n + 1, dtype=np.int32)
        for members in groups.values():
            sid = min(int(m["id"]) for m in members)
            if any(m.get("impassable") for m in members):
                continue
            for m in members:
                sea_of[self.n_land + int(m["label"])] = sid
        self.sea = sea_of[self.lab]
        touch = np.zeros(self.lab.shape, dtype=bool)
        for nb in _shift4(self.sea, WRAP_X):
            touch |= nb > 0
        land_px = self.is_land[self.lab]
        self.coastal_labels = set(np.unique(self.lab[land_px & touch]).tolist())
        if t0 is not None:
            log(f"world: {self.n_land} land provinces, {len(self.regions)} land regions", t0)

    def state_info(self, r: int) -> dict:
        provs = [int(p) for p in self.regions[r]["provinces"]]
        pas = [p for p in provs if not self.impassable[p]]
        coast = [p for p in pas if p in self.coastal_labels]
        return {"region": r, "kind": self.regions[r]["kind"], "provinces": provs,
                "passable": len(pas), "coastal": bool(coast), "coastal_passable": len(coast),
                "slots": 5 if coast else 4}

    def nearest_region(self, x: int, y: int, radius: int = DROPPED_RADIUS) -> tuple[int, int, int]:
        """``(region, px, py)`` of the nearest state pixel to ``(x, y)``: the smallest Chebyshev ring
        holding one, then the smallest Euclidean distance, then scan order. ``(0, x, y)`` if none."""
        dy, dx = np.mgrid[-radius:radius + 1, -radius:radius + 1]
        ys, xs = y + dy, (x + dx) % CANVAS_W
        ok = (ys >= 0) & (ys < CANVAS_H)
        reg = np.zeros(dy.shape, dtype=np.int32)
        reg[ok] = self.reg[ys[ok], xs[ok]]
        hit = reg > 0
        if not hit.any():
            return 0, x, y
        cheb = np.maximum(np.abs(dx), np.abs(dy))[hit]
        d2 = (dx * dx + dy * dy)[hit]
        order = np.lexsort((dx[hit], dy[hit], d2, cheb))
        i = int(order[0])
        return int(reg[hit][i]), int(xs[hit][i]), int(ys[hit][i])


def state_keys(world: World) -> dict[int, str]:
    """Best-effort ``STATE_`` key per region from the committed land state files: the key holding
    all of its provinces, else ``?`` (the files are stale after a provinces-only pass)."""
    if not STATE_DIR.is_dir():
        return {}
    land, _sea = parse_state_files(STATE_DIR)
    key_of = {}
    for st in land.values():
        for p in st["provinces"]:
            key_of[p] = st["key"]
    out = {}
    for r, c in world.regions.items():
        keys = {key_of.get(_code(world.cell[int(p)]["hex"])) for p in c["provinces"]}
        out[r] = keys.pop() if len(keys) == 1 and None not in keys else "?"
    return out


# ---------------------------------------------------------------------------
# Rows -> states -> verdicts
# ---------------------------------------------------------------------------

def _key(h: dict) -> tuple:
    return (tuple(int(v) for v in h["anchor"]), h["hub"], h["name"])


def build_states(world: World, worksheet: list[dict], hub_index: dict) -> tuple[dict, dict]:
    """Per state with a stacked worksheet row: its rows, slot holders and verdict. Returns
    ``(states, meta)``; ``meta`` holds the index mode and the landlocked port rows."""
    new_index = "unplaced" in hub_index
    order = {_key(r): i for i, r in enumerate(worksheet)}
    ws_by_key = {_key(r): r for r in worksheet}
    rows_by_state: dict[int, list[dict]] = collections.defaultdict(list)
    seen = set()
    for h in hub_index["hubs"]:
        k = _key(h)
        rx, ry = int(h["resolved"][0]), int(h["resolved"][1])
        lab = int(world.lab[ry, rx])
        if _hex(_code(world.cell[lab]["hex"])) != _hex(_code(h["province_hex"])):
            raise SystemExit(f"hub '{h['name']}': index province {h['province_hex']} != provinces.png "
                             f"{world.cell[lab]['hex']} at ({rx},{ry}) - stale index")
        r = int(world.reg[ry, rx])
        ws = ws_by_key.get(k)
        if ws is None:
            same = [w for w in worksheet if (w["hub"], w["name"], w["state"]) == (h["hub"], h["name"], h["state"])]
            if len(same) != 1:
                raise SystemExit(f"hub '{h['name']}' ({h['hub']}) at {list(k[0])} is in the index but not "
                                 f"the worksheet - stale index")
            ws = same[0]
            k = _key(ws)
            print(f"WARNING: hub '{h['name']}' ({h['hub']}): index anchor {h['anchor']} != worksheet "
                  f"{ws['anchor']} (the index predates a worksheet edit; regen owed)", flush=True)
        seen.add(k)
        rows_by_state[r].append({"row": ws, "order": order[k], "live": True, "px": (rx, ry),
                                 "province": lab, "stacked": bool(h.get("stack_on")),
                                 "promoted": h.get("promoted", "")})
    if new_index:
        for u in hub_index["unplaced"]:
            k = _key(u)
            seen.add(k)
            rows_by_state[int(u["region"])].append(
                {"row": ws_by_key.get(k, u), "order": order.get(k, 10 ** 9), "live": False,
                 "px": None, "province": 0, "stacked": bool(u.get("stack_on")), "promoted": "",
                 "reason": u.get("reason", "")})
    for r_ in worksheet:
        k = _key(r_)
        if k in seen:
            continue
        reg, px, py = world.nearest_region(k[0][0], k[0][1])
        rows_by_state[reg].append({"row": r_, "order": order[k], "live": False, "px": (px, py),
                                   "province": int(world.lab[py, px]), "stacked": bool(r_.get("stack_on")),
                                   "promoted": "", "reason": "dropped (pre-#11763 filter)"})

    states: dict[int, dict] = {}
    landlocked_ports = []
    for r, items in sorted(rows_by_state.items()):
        if r <= 0:
            continue
        info = world.state_info(r)
        for it in items:
            if it["live"] and it["row"]["hub"] == "port" and not info["coastal"]:
                landlocked_ports.append((r, it["row"]["name"]))
        if not any(it["row"].get("stack_on") for it in items):
            continue
        holders = {}
        for kind in KINDS:
            ks = [it for it in items if it["row"]["hub"] == kind]
            if new_index:
                ks = [it for it in ks if it["live"]]
            if not ks or (kind == "port" and not info["coastal"]):
                continue
            holders[kind] = min(ks, key=lambda it: (it["stacked"], not it["live"], it["order"]))
        seeded = sum(1 for it in holders.values() if not it["stacked"])
        stacked_kinds = [k for k, it in holders.items() if it["stacked"]]
        release, keep = hp.plan_releases(info["passable"], info["slots"], seeded, stacked_kinds)
        if not stacked_kinds:
            verdict = "nothing-live-to-unstack (stacks are slotless duplicates)"
        elif not keep:
            verdict = "unstack"
        elif not release:
            verdict = "keep-stacked"
        else:
            verdict = f"partial (release {len(release)}, keep {len(keep)})"
        ws_stacked = [it for it in items if it["row"].get("stack_on")]
        # Anchors that seed at the cut: the live seeded rows, plus (pre-#11763 index) a dropped seeded
        # row that the equal join will make a slot holder.
        seeds = [it for it in items if it["live"] and not it["stacked"]]
        seeds += [it for it in holders.values() if not it["live"] and not it["stacked"] and it["px"]]
        info.update(
            items=items, holders=holders, seeded=seeded, stacked_kinds=stacked_kinds,
            release=release, keep=keep, verdict=verdict,
            labels=sorted({it["row"]["state"] for it in items}),
            rows_live=sum(it["live"] for it in items), rows_unplaced=sum(not it["live"] for it in items),
            ws_stacked=len(ws_stacked),
            stacked_without_slot=len(ws_stacked) - sum(1 for it in holders.values() if it["row"].get("stack_on")),
            promoted=sum(1 for it in items if it["promoted"]),
            seed_px=[it["px"] for it in seeds], seed_provs={it["province"] for it in seeds})
        states[r] = info
    meta = {"index_mode": "unplaced" if new_index else "pre-11763", "landlocked_ports": landlocked_ports}
    return states, meta


def load_dots(world: World, path: Path) -> dict[int, list[tuple[int, int, int]]]:
    """Passable canon city dots per state: ``(x, y, province label)``."""
    out: dict[int, list] = collections.defaultdict(list)
    if not path.is_file():
        return out
    for c in json.loads(path.read_text(encoding="utf-8"))["cities"]:
        if c.get("impassable") or not c.get("province_hex"):
            continue
        x, y = int(c["anchor"][0]), int(c["anchor"][1])
        lab = int(world.lab[y, x])
        if world.label_of_code.get(_code(c["province_hex"])) != lab:
            raise SystemExit(f"canon city {c['anchor']}: index province {c['province_hex']} != "
                             f"provinces.png at that pixel - stale canon_city_provinces_index.json")
        out[int(world.reg[y, x])].append((x, y, lab))
    return out


def clean_capacity(world: World, st: dict, dots: list) -> int:
    """Provinces of the state that a released anchor may take: passable, not archipelago or
    placeholder, no seeded anchor, no canon dot."""
    dirty = set(st["seed_provs"]) | {p for _x, _y, p in dots}
    return sum(1 for p in st["provinces"]
               if not (world.impassable[p] or world.archipelago[p] or world.placeholder[p])
               and p not in dirty)


# ---------------------------------------------------------------------------
# Placement
# ---------------------------------------------------------------------------

class Fields:
    """The per-kind score fields at canvas size (integers)."""

    def __init__(self, t0: float | None = None) -> None:
        self.arable = raster.read_gray16_png(FIELD_PATHS["arable"]).astype(np.int32)
        hm = raster.read_gray16_png(FIELD_PATHS["heightmap"]).astype(np.int32)
        if hm.shape != (CANVAS_H * 2, CANVAS_W * 2):
            raise SystemExit(f"heightmap.png is {hm.shape[1]}x{hm.shape[0]}, expected 2x the canvas")
        self.height = hm.reshape(CANVAS_H, 2, CANVAS_W, 2).sum(axis=(1, 3))
        del hm
        wood = np.zeros((CANVAS_H, CANVAS_W), dtype=np.int32)
        for p in FIELD_PATHS["wood"]:
            with Image.open(p) as im:
                if im.mode != "L":
                    raise SystemExit(f"{p}: expected an 8-bit grayscale mask, got {im.mode}")
                wood += np.asarray(im, dtype=np.int32)
        self.wood = wood
        for name, a in (("arable", self.arable), ("height", self.height), ("wood", self.wood)):
            if a.shape != (CANVAS_H, CANVAS_W):
                raise SystemExit(f"{name} field is {a.shape}, expected the canvas")
        if t0 is not None:
            log("score fields loaded (arable, heightmap / 2, woodland x3)", t0)


def state_window(world: World, r: int, margin: int = CROP_MARGIN) -> tuple[int, int, np.ndarray]:
    """``(y0, y1, xs)`` of a crop around state ``r``; ``xs`` contiguous modulo the canvas width."""
    ys, xs = np.nonzero(world.reg == r)
    ux = np.unique(xs)
    gaps = np.diff(np.r_[ux, ux[0] + CANVAS_W])
    i = int(np.argmax(gaps))
    start = int(ux[(i + 1) % len(ux)])
    width = (int(ux[i]) - start) % CANVAS_W + 1
    cols = (start - margin + np.arange(width + 2 * margin)) % CANVAS_W
    if len(cols) > CANVAS_W:
        cols = np.arange(CANVAS_W)
    return max(0, int(ys.min()) - margin), min(CANVAS_H, int(ys.max()) + margin + 1), cols


def make_crop(world: World, fields: Fields, st: dict, dots: list) -> hp.StateCrop:
    r = st["region"]
    y0, y1, xs = state_window(world, r)

    def cut(a: np.ndarray) -> np.ndarray:
        return np.take(a[y0:y1], xs, axis=1)

    lab = cut(world.lab)
    land = world.is_land[lab]
    prov = np.where(land, lab, 0)
    reg = cut(world.reg)
    state = reg == r
    sea = cut(world.sea)
    seas = []
    nbs = _shift4(sea, False)
    for sid in sorted(set(np.unique(sea).tolist()) - {0}):
        m = np.zeros(state.shape, dtype=bool)
        n = 0
        for nb in nbs:
            hit = state & (nb == sid)
            m |= hit
            n += int(hit.sum())
        if n:
            seas.append((int(sid), n, m))
    seas.sort(key=lambda s: (-s[1], s[0]))
    return hp.StateCrop(
        y0=y0, xs=xs.astype(np.int64), width=CANVAS_W, prov=prov, state=state,
        other=land & (reg > 0) & ~state,
        eligible=state & ~world.impassable[prov] & ~world.archipelago[prov] & ~world.placeholder[prov],
        impassable=land & world.impassable[prov], seas=seas,
        arable=cut(fields.arable), height=cut(fields.height), wood=cut(fields.wood),
        anchors=list(st["seed_px"]), anchor_provs=set(st["seed_provs"]), dots=list(dots),
        taken=world.taken)


def kept_note(passable: int, slots: int) -> str:
    """The note clause of a stack the count forces."""
    return f"stacked: {passable} passable province{'' if passable == 1 else 's'} for {slots} slots (#9786)"


def propose(world: World, fields: Fields, states: dict, dots: dict, keys: dict, t0=None) -> dict:
    released, kept, no_site = [], [], []
    for r, st in sorted(states.items()):
        if not st["release"] and not st["keep"]:
            continue
        crop = make_crop(world, fields, st, dots.get(r, [])) if st["release"] else None
        placements = hp.place_state(crop, st["release"]) if crop is not None else []
        base = {"region": r, "state_key": keys.get(r, "?"), "labels": st["labels"],
                "passable": st["passable"], "slots": st["slots"]}
        for pl in placements:
            it = st["holders"][pl.kind]
            ws = it["row"]
            ent = dict(base, row={k: ws[k] for k in ("state", "hub", "name", "anchor")},
                       stack_on=ws.get("stack_on", ""), old_anchor=list(ws["anchor"]),
                       host_px=list(it["px"]) if it["px"] else None)
            if pl.x is None:
                no_site.append(dict(ent, reason="no candidate pixel and no hub-free dot"))
                continue
            ent.update(new_anchor=[pl.x, pl.y], province_hex=world.cell[pl.province]["hex"],
                       rule=pl.rule, fallback=pl.fallback, flags=list(pl.flags), note=pl.note)
            released.append(ent)
        for kind in st["keep"]:
            ws = st["holders"][kind]["row"]
            kept.append(dict(base, row={k: ws[k] for k in ("state", "hub", "name", "anchor")},
                             stack_on=ws.get("stack_on", ""), note=kept_note(st["passable"], st["slots"])))
    if t0 is not None:
        log(f"proposal: {len(released)} released, {len(kept)} kept, {len(no_site)} with no site", t0)
    return {"released": released, "kept": kept, "no_site": no_site}


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

AUDIT_FIELDS = ("region", "state_key", "labels", "merged", "passable_provinces", "slots", "coastal",
                "coastal_passable_provinces", "rows_live", "rows_unplaced", "worksheet_stacked_rows",
                "promoted", "seeded_slot_rows", "stacked_slot_kinds", "stacked_rows_without_slot",
                "release", "release_kinds", "keep_stacked", "keep_kinds", "clean_free_provinces",
                "capacity_short", "verdict", "stacked_names")


def audit_rows(world: World, states: dict, dots: dict, keys: dict) -> list[dict]:
    out = []
    for r, st in sorted(states.items()):
        cap = clean_capacity(world, st, dots.get(r, []))
        out.append({
            "region": r, "state_key": keys.get(r, "?"), "labels": " | ".join(st["labels"]),
            "merged": len(st["labels"]) > 1, "passable_provinces": st["passable"], "slots": st["slots"],
            "coastal": st["coastal"], "coastal_passable_provinces": st["coastal_passable"],
            "rows_live": st["rows_live"], "rows_unplaced": st["rows_unplaced"],
            "worksheet_stacked_rows": st["ws_stacked"], "promoted": st["promoted"],
            "seeded_slot_rows": st["seeded"], "stacked_slot_kinds": "+".join(st["stacked_kinds"]),
            "stacked_rows_without_slot": st["stacked_without_slot"],
            "release": len(st["release"]), "release_kinds": "+".join(st["release"]),
            "keep_stacked": len(st["keep"]), "keep_kinds": "+".join(st["keep"]),
            "clean_free_provinces": cap, "capacity_short": bool(st["release"]) and cap < len(st["release"]),
            "verdict": st["verdict"],
            "stacked_names": "; ".join(
                f"{it['row']['hub']}:{it['row']['name']}{'' if it['live'] else ' (unplaced)'}"
                for it in sorted(st["items"], key=lambda it: it["order"]) if it["row"].get("stack_on")),
        })
    return out


def summary(rows: list[dict], meta: dict) -> dict:
    kinds = collections.Counter(k for d in rows for k in d["release_kinds"].split("+") if k)
    return {
        "index_mode": meta["index_mode"],
        "states_with_stacked_row": len(rows),
        "released_rows": sum(d["release"] for d in rows),
        "releasing_states": sum(1 for d in rows if d["release"]),
        "kept_rows": sum(d["keep_stacked"] for d in rows),
        "keeping_states": sum(1 for d in rows if d["keep_stacked"]),
        "slotless_stacked_rows": sum(d["stacked_rows_without_slot"] for d in rows),
        "promoted_rows": sum(d["promoted"] for d in rows),
        "capacity_short_states": [d["state_key"] if d["state_key"] != "?" else d["labels"]
                                  for d in rows if d["capacity_short"]],
        "released_by_kind": dict(sorted(kinds.items())),
        "verdicts": dict(collections.Counter(d["verdict"].split(" (")[0] for d in rows)),
        "landlocked_port_rows": len(meta["landlocked_ports"]),
    }


def write_audit(rows: list[dict], summ: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "hub_unstack_audit.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=AUDIT_FIELDS)
        w.writeheader()
        w.writerows(rows)
    lines = ["# Stacked hubs audit (#9786)", "",
             f"Index mode: `{summ['index_mode']}`. Rule: own province for min(P, S) hubs, no province "
             f"added; partial states release in the order farm, mine, wood, port.", "",
             f"- states with a stacked worksheet row: {summ['states_with_stacked_row']}",
             f"- release {summ['released_rows']} rows in {summ['releasing_states']} states "
             f"({', '.join(f'{k} {v}' for k, v in summ['released_by_kind'].items())})",
             f"- keep {summ['kept_rows']} rows in {summ['keeping_states']} states",
             f"- slotless stacked rows: {summ['slotless_stacked_rows']}; promoted: {summ['promoted_rows']}",
             f"- capacity short ({len(summ['capacity_short_states'])}): "
             f"{', '.join(summ['capacity_short_states']) or 'none'}",
             f"- landlocked port rows: {summ['landlocked_port_rows']}",
             f"- verdicts: {', '.join(f'{k} {v}' for k, v in summ['verdicts'].items())}", "",
             "| region | state | labels | P | S | seeded | stacked slots | release | keep | clean | verdict |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for d in rows:
        lines.append(f"| {d['region']} | {d['state_key']} | {d['labels']} | {d['passable_provinces']} | "
                     f"{d['slots']} | {d['seeded_slot_rows']} | {d['stacked_slot_kinds']} | "
                     f"{d['release_kinds']} | {d['keep_kinds']} | {d['clean_free_provinces']} | "
                     f"{d['verdict']} |")
    (out_dir / "hub_unstack_audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_proposal(prop: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "hub_anchor_proposal.json").write_text(
        json.dumps(prop, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    with open(out_dir / "hub_anchor_proposal.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["action", "region", "state_key", "hub", "name", "old_anchor", "new_anchor",
                    "rule", "fallback", "flags", "P", "S", "note"])
        for e in prop["released"]:
            w.writerow(["release", e["region"], e["state_key"], e["row"]["hub"], e["row"]["name"],
                        e["old_anchor"], e["new_anchor"], e["rule"], e["fallback"], "+".join(e["flags"]),
                        e["passable"], e["slots"], e["note"]])
        for e in prop["kept"]:
            w.writerow(["keep", e["region"], e["state_key"], e["row"]["hub"], e["row"]["name"],
                        e["row"]["anchor"], "", "", "", "", e["passable"], e["slots"], e["note"]])
        for e in prop["no_site"]:
            w.writerow(["no_site", e["region"], e["state_key"], e["row"]["hub"], e["row"]["name"],
                        e["old_anchor"], "", "", "", "", e["passable"], e["slots"], e["reason"]])


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

_HUB_DOT = {"city": (220, 40, 40), "port": (40, 90, 240), "farm": (235, 195, 40),
            "mine": (150, 150, 165), "wood": (40, 180, 70)}


def _backdrop(world: World, fields: Fields, globe: bool) -> np.ndarray:
    land = world.is_land[world.lab]
    if globe and GLOBE_PATH.is_file():
        out = raster.read_rgb_png(GLOBE_PATH).astype(np.float32)
    else:
        h = fields.height.astype(np.float32)
        lo, hi = np.percentile(h[land], [2, 99.5])
        t = np.clip((h - lo) / max(hi - lo, 1.0), 0, 1)[..., None]
        out = (np.array([214, 204, 170], np.float32) * (1 - t) + np.array([120, 96, 72], np.float32) * t)
        w = np.clip(fields.wood.astype(np.float32) / 255.0, 0, 1)[..., None]
        out = out * (1 - 0.55 * w) + np.array([40, 120, 50], np.float32) * (0.55 * w)
        out = np.where(land[..., None], out, np.array([70, 105, 150], np.float32))
    imp = land & world.impassable[world.lab]
    out[imp] = out[imp] * 0.45 + np.array([60, 60, 60], np.float32) * 0.55
    return out.astype(np.uint8)


def render(world: World, fields: Fields, prop: dict, states: dict, dots: dict, out_dir: Path,
           globe: bool, t0=None) -> None:
    from PIL import ImageDraw

    import render_land_regions_preview as rlr  # reuse its province edges and font

    base = _backdrop(world, fields, globe)
    edges = rlr._edges(np.where(world.is_land[world.lab], world.lab, 0), WRAP_X)
    base[edges] = (45, 30, 20)
    reg = world.reg
    st_edge = rlr._edges(reg, WRAP_X)
    base[st_edge] = (250, 250, 250)
    out_dir.mkdir(parents=True, exist_ok=True)

    # whole canvas at half scale
    half = Image.fromarray(base).resize((CANVAS_W // 2, CANVAS_H // 2), Image.NEAREST)
    d = ImageDraw.Draw(half)
    for e in prop["released"]:
        (ox, oy), (nx, ny) = e["old_anchor"], e["new_anchor"]
        col = _HUB_DOT[e["row"]["hub"]]
        d.line([ox / 2, oy / 2, nx / 2, ny / 2], fill=(255, 0, 255), width=1)
        d.ellipse([ox / 2 - 4, oy / 2 - 4, ox / 2 + 4, oy / 2 + 4], outline=(220, 0, 0), width=2)
        d.ellipse([nx / 2 - 3, ny / 2 - 3, nx / 2 + 3, ny / 2 + 3], fill=col, outline=(0, 0, 0))
    half.save(out_dir / "hub_anchor_proposal.png")
    if t0 is not None:
        log(f"wrote {out_dir / 'hub_anchor_proposal.png'}", t0)

    # a tile per releasing state
    by_state: dict[int, list[dict]] = collections.defaultdict(list)
    for e in prop["released"] + prop["no_site"]:
        by_state[e["region"]].append(e)
    tile, cap_h, cols_n = 360, 84, 6
    tiles = []
    font = rlr._load_font(12)
    for r in sorted(by_state):
        st = states[r]
        y0, y1, xs = state_window(world, r, margin=30)
        crop = np.take(base[y0:y1], xs, axis=1)
        outside = np.take(reg[y0:y1], xs, axis=1) != r     # fade everything but the state
        crop = np.where(outside[..., None], (crop.astype(np.uint16) + 255) // 2, crop).astype(np.uint8)
        h, w = crop.shape[:2]
        f = max(1, min(6, (tile - 8) // max(h, w)))
        img = Image.fromarray(crop).resize((w * f, h * f), Image.NEAREST)
        if img.width > tile or img.height > tile:
            img.thumbnail((tile, tile), Image.NEAREST)
            f = img.width / w
        dr = ImageDraw.Draw(img)

        def at(x: int, y: int) -> tuple[float, float]:
            col = int(np.flatnonzero(xs == x)[0]) if (xs == x).any() else 0
            return (col + 0.5) * f, (y - y0 + 0.5) * f

        for x, y, _p in dots.get(r, []):
            px, py = at(x, y)
            dr.rectangle([px - 2, py - 2, px + 2, py + 2], fill=(0, 230, 230), outline=(0, 0, 0))
        for it in st["items"]:
            if it["live"] and not it["stacked"]:
                px, py = at(*it["px"])
                dr.ellipse([px - 4, py - 4, px + 4, py + 4], fill=_HUB_DOT[it["row"]["hub"]], outline=(0, 0, 0))
        for e in by_state[r]:
            ox, oy = at(*e["old_anchor"])
            dr.ellipse([ox - 8, oy - 8, ox + 8, oy + 8], outline=(230, 0, 0), width=2)
            if e.get("new_anchor"):
                nx, ny = at(*e["new_anchor"])
                dr.line([ox, oy, nx, ny], fill=(255, 0, 255), width=2)
                dr.ellipse([nx - 6, ny - 6, nx + 6, ny + 6], fill=_HUB_DOT[e["row"]["hub"]],
                           outline=(0, 0, 0), width=2)
        t = Image.new("RGB", (tile, tile + cap_h), (255, 255, 255))
        t.paste(img, ((tile - img.width) // 2, (tile - img.height) // 2))
        td = ImageDraw.Draw(t)
        head = f"{r} {st.get('state_key') or ''} {' | '.join(st['labels'])[:44]}  P{st['passable']} S{st['slots']}"
        td.text((4, tile + 2), head, fill=(0, 0, 0), font=font)
        for i, e in enumerate(by_state[r][:5]):
            tag = (f"{e['row']['hub']}: {e['row']['name']}"
                   + (f" [{e['rule']}{', dot' if e.get('fallback') == 'dot' else ''}"
                      f"{', ' + '+'.join(e['flags']) if e.get('flags') else ''}]" if e.get("new_anchor")
                      else " [NO SITE]"))
            td.text((4, tile + 16 + 13 * i), tag[:60], fill=(0, 0, 0), font=font)
        tiles.append(t)
    if tiles:
        rows_n = (len(tiles) + cols_n - 1) // cols_n
        sheet = Image.new("RGB", (cols_n * tile, rows_n * (tile + cap_h)), (200, 200, 200))
        for i, t in enumerate(tiles):
            sheet.paste(t, ((i % cols_n) * tile, (i // cols_n) * (tile + cap_h)))
        sheet.save(out_dir / "hub_anchor_proposal_crops.png")
        if t0 is not None:
            log(f"wrote {out_dir / 'hub_anchor_proposal_crops.png'} ({len(tiles)} tiles)", t0)


# ---------------------------------------------------------------------------
# Apply (explicit authoring action)
# ---------------------------------------------------------------------------

def _edited_row(d: dict, anchor: list | None, note: str, drop_stack: bool, hub: str) -> dict:
    clauses = [c for c in (d.get("note") or "").split("; ") if c]
    clauses = [c for c in clauses if not _STACK_CLAUSE.search(c)]
    if drop_stack:
        clauses = [c for c in clauses if not re.match(rf"(now )?{hub}:", c)]
    new_note = "; ".join(clauses + [note])
    out: dict = {}
    for k, v in d.items():
        if k == "stack_on" and drop_stack:
            continue
        if k == "anchor" and anchor is not None:
            v = [int(anchor[0]), int(anchor[1])]
        if k == "note":
            v = new_note
        out[k] = v
        if k == "source" and "note" not in d:
            out["note"] = new_note
    return out


def apply_proposal(worksheet_path: Path, proposal: dict) -> dict:
    """Edit ``worksheet_path`` in place for ``proposal``'s released and kept rows only. Every other
    byte stays as it was (line endings included). Returns ``{"released": n, "kept": n}``."""
    if proposal.get("index_mode") != "unplaced":
        raise SystemExit("--apply: the proposal was made on a hub_anchors_index.json older than #11763 "
                         "(no 'unplaced' list); run generate_provinces.py (pass 1) and --propose again")
    text = worksheet_path.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    targets: dict[tuple, tuple] = {}
    for e in proposal["released"]:
        targets[_key(e["row"])] = ("release", e)
    for e in proposal["kept"]:
        targets[_key(e["row"])] = ("keep", e)
    taken = set()
    for line in lines:
        s = line.strip()
        if s.startswith('{"'):
            taken.add(tuple(json.loads(s.rstrip(","))["anchor"]))
    for act, e in targets.values():
        if act == "release" and tuple(e["new_anchor"]) in taken:
            raise SystemExit(f"--apply: new anchor {e['new_anchor']} of '{e['row']['name']}' is already a "
                             f"worksheet anchor")
    done = collections.Counter()
    for i, line in enumerate(lines):
        s = line.strip()
        if not s.startswith('{"'):
            continue
        comma = s.endswith(",")
        d = json.loads(s[:-1] if comma else s)
        hit = targets.pop(_key(d), None)
        if hit is None:
            continue
        act, e = hit
        if not d.get("stack_on"):
            raise SystemExit(f"--apply: '{d['name']}' has no stack_on in the worksheet; stale proposal")
        if act == "release":
            new = _edited_row(d, e["new_anchor"], e["note"], True, d["hub"])
        else:
            new = _edited_row(d, None, e["note"], False, d["hub"])
        indent = line[:len(line) - len(line.lstrip())]
        lines[i] = indent + json.dumps(new, ensure_ascii=False) + ("," if comma else "")
        done[act] += 1
    if targets:
        raise SystemExit(f"--apply: {len(targets)} proposal row(s) not in the worksheet: "
                         f"{[k[2] for k in list(targets)[:6]]}; stale proposal")
    new_text = nl.join(lines)
    data = json.loads(new_text)
    rows = [schema.HubRow.from_dict(h, f"{worksheet_path.name}.hubs[{i}]")
            for i, h in enumerate(data["hubs"])]
    schema.check_hub_stacking(rows, worksheet_path.name)
    worksheet_path.write_bytes(new_text.encode("utf-8"))
    return {"released": done["release"], "kept": done["keep"]}


# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--audit", action="store_true", help="write scratchpad/hub_unstack_audit.{csv,md}")
    ap.add_argument("--propose", action="store_true", help="write scratchpad/hub_anchor_proposal.{json,csv}")
    ap.add_argument("--render", action="store_true", help="write scratchpad/hub_anchor_proposal{,_crops}.png")
    ap.add_argument("--apply", action="store_true",
                    help="edit hub_worksheet.json from scratchpad/hub_anchor_proposal.json (explicit authoring action)")
    ap.add_argument("--globe", action="store_true",
                    help="--render on the committed reprojected globe instead of the height/woodland backdrop")
    ap.add_argument("--out-dir", type=Path, default=SCRATCH_DIR, help="output folder (default scratchpad/)")
    args = ap.parse_args(argv)
    if not (args.audit or args.propose or args.render or args.apply):
        ap.error("pick at least one of --audit, --propose, --render, --apply")
    t0 = time.time()
    prop_path = args.out_dir / "hub_anchor_proposal.json"

    if args.apply and not (args.audit or args.propose or args.render):
        if not prop_path.is_file():
            raise SystemExit(f"--apply: {prop_path} not found; run --propose first")
        prop = json.loads(prop_path.read_text(encoding="utf-8"))
        stale = [n for n in HASHED if prop["inputs"].get(n) != sha256(PATHS[n])]
        if stale:
            raise SystemExit(f"--apply: {', '.join(stale)} changed since the proposal; run --propose again")
        res = apply_proposal(PATHS["worksheet"], prop)
        log(f"applied to {PATHS['worksheet'].relative_to(REPO_ROOT)}: {res['released']} released, "
            f"{res['kept']} kept-stack notes; {len(prop['no_site'])} with no site left as they were "
            f"(review with git diff)", t0)
        return 0
    if args.apply:
        ap.error("--apply runs alone, on a proposal you have reviewed")

    for p in PATHS.values():
        if not p.is_file():
            raise SystemExit(f"missing {p}")
    world = World(PATHS, t0)
    worksheet = json.loads(PATHS["worksheet"].read_text(encoding="utf-8"))["hubs"]
    world.taken = frozenset(tuple(int(v) for v in h["anchor"]) for h in worksheet)
    hub_index = json.loads(PATHS["hub_index"].read_text(encoding="utf-8"))
    states, meta = build_states(world, worksheet, hub_index)
    dots = load_dots(world, PATHS["canon_cities"])
    keys = state_keys(world)
    for st in states.values():
        st["state_key"] = keys.get(st["region"], "?")
    rows = audit_rows(world, states, dots, keys)
    summ = summary(rows, meta)
    log(f"index mode {summ['index_mode']}: {summ['states_with_stacked_row']} states with a stacked row; "
        f"release {summ['released_rows']} rows in {summ['releasing_states']} states "
        f"{summ['released_by_kind']}; keep {summ['kept_rows']} in {summ['keeping_states']}; "
        f"{summ['slotless_stacked_rows']} slotless; {summ['promoted_rows']} promoted; "
        f"capacity short {len(summ['capacity_short_states'])}: {summ['capacity_short_states']}; "
        f"landlocked port rows {summ['landlocked_port_rows']}", t0)
    if args.audit:
        write_audit(rows, summ, args.out_dir)
        log(f"wrote {args.out_dir / 'hub_unstack_audit.csv'} + .md", t0)
    if args.propose or args.render:
        fields = Fields(t0)
        prop = propose(world, fields, states, dots, keys, t0)
        prop = {"index_mode": meta["index_mode"],
                "inputs": {n: sha256(PATHS[n]) for n in HASHED}, "summary": summ, **prop}
        if args.propose:
            write_proposal(prop, args.out_dir)
            log(f"wrote {prop_path} + .csv", t0)
        if args.render:
            render(world, fields, prop, states, dots, args.out_dir, args.globe, t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
