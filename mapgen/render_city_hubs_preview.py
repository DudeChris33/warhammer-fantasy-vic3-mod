#!/usr/bin/env python3
"""Dev-only review render of city-hub changes against a git ref (#10764).

An auto-picked city hub prefers a province holding one of Chris's canon city
dots (``worldgen.statefile._prefer_city_dot``, applied by
``generate_land_regions.py``). This render is the review of that change after a
regen: it compares the land state files at ``--ref`` (default ``HEAD``, read
with ``git show``) with the ones in the working tree and, for every state whose
``city``/``farm``/``mine``/``wood``/``port`` changed, draws the old city province
(red outline), the new city province (magenta fill and ring), any other slot that moved
(green outline, labelled), the canon city dots (cyan) and the state key, over
the reprojected globe with the parchment drape and the province and state
edges. The province geometry is the working tree's ``map_data/provinces.png``;
an old hub whose colour no longer exists there is reported, not drawn.

It also prints the count of changed states per state file, the dot-bearing
states whose city still sits off every dot (with the slots that hold the dots:
a worksheet city stays put, and a port or a worksheet slot keeps its dot, since
the rule never moves either), and
every dot within 3 px of another land state. Those dots are reported, never
moved: dots, sources and borders are Chris's.

Outputs (gitignored ``scratchpad/``, created on demand):
``city_hubs_preview.png`` (whole canvas, half scale), ``city_hubs_crops.png``
(one tile per changed state) and ``city_hubs_report.json``. With no change it
writes only the report, prints ``0 changed`` and exits 0. Reads the sources
for the backdrop only when there is something to draw. ``--tree DIR`` reads the
new state files from ``DIR/map_data/state_regions`` instead of the working tree
(for reviewing a captured dry run before a regen).

Usage::

    python mapgen/render_city_hubs_preview.py [--ref HEAD] [--tree DIR]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

from config import map_config  # noqa: E402
from worldgen import raster  # noqa: E402

REPO_ROOT = TOOLS_DIR.parent
DERIVED_DIR = TOOLS_DIR / "derived"
SCRATCH_DIR = TOOLS_DIR.parent / "scratchpad"  # QA renders and previews; gitignored at the repo root
STATE_REGIONS_REL = "map_data/state_regions"
PROVINCES_PNG = REPO_ROOT / "map_data" / "provinces.png"
CITY_DOTS_INDEX = DERIVED_DIR / "canon_city_provinces_index.json"
OUT_PREVIEW = SCRATCH_DIR / "city_hubs_preview.png"
OUT_CROPS = SCRATCH_DIR / "city_hubs_crops.png"
OUT_REPORT = SCRATCH_DIR / "city_hubs_report.json"

CANVAS_W, CANVAS_H = map_config.PROVINCES_SIZE
WRAP_X = map_config.WRAP_X
SLOTS = ("city", "farm", "mine", "wood", "port")
BORDER_DOT_PX = 3
TILE_PAD = 60
TILE_PX = 360
TILE_COLS = 6

_STATE_RE = re.compile(r"^(STATE_\w+) = \{\n(.*?)^\}", re.S | re.M)
_PROVS_RE = re.compile(r"^\s+provinces = \{([^}]*)\}", re.M)
_SLOT_RE = {s: re.compile(rf"^\s+{s} = (x[0-9A-Fa-f]{{6}})\s*$", re.M) for s in SLOTS}


def log(msg: str, t0: float | None = None) -> None:
    print((f"[{time.time() - t0:6.1f}s] " if t0 is not None else "") + msg, flush=True)


def parse_states(text: str, stem: str) -> dict[str, dict]:
    """``{key: {"file", "provinces", <slot>: Color}}`` for one state file's text."""
    out: dict[str, dict] = {}
    for m in _STATE_RE.finditer(text.lstrip("﻿").replace("\r\n", "\n")):
        body = m.group(2)
        pm = _PROVS_RE.search(body)
        rec: dict = {"file": stem,
                     "provinces": [raster.hex_to_color(t) for t in pm.group(1).split()] if pm else []}
        for s, rx in _SLOT_RE.items():
            sm = rx.search(body)
            if sm:
                rec[s] = raster.hex_to_color(sm.group(1))
        out[m.group(1)] = rec
    return out


def _land_file_names(names) -> list[str]:
    return sorted(n for n in names if re.fullmatch(r"\d\d_\w+\.txt", n) and not n.startswith("99_"))


def load_tree_states(root: Path) -> dict[str, dict]:
    d = root / STATE_REGIONS_REL
    if not d.is_dir():
        raise SystemExit(f"{d} is not a directory")
    out: dict[str, dict] = {}
    for name in _land_file_names(p.name for p in d.iterdir()):
        out.update(parse_states((d / name).read_text(encoding="utf-8-sig"), Path(name).stem))
    return out


def load_ref_states(ref: str) -> dict[str, dict]:
    ls = subprocess.run(["git", "ls-tree", "--name-only", f"{ref}:{STATE_REGIONS_REL}"],
                        cwd=REPO_ROOT, capture_output=True, text=True)
    if ls.returncode != 0:
        raise SystemExit(f"git ls-tree {ref}:{STATE_REGIONS_REL} failed: {ls.stderr.strip()}")
    out: dict[str, dict] = {}
    for name in _land_file_names(ls.stdout.split()):
        show = subprocess.run(["git", "show", f"{ref}:{STATE_REGIONS_REL}/{name}"],
                              cwd=REPO_ROOT, capture_output=True)
        if show.returncode != 0:
            raise SystemExit(f"git show {ref}:{STATE_REGIONS_REL}/{name} failed: "
                             f"{show.stderr.decode(errors='replace').strip()}")
        out.update(parse_states(show.stdout.decode("utf-8-sig"), Path(name).stem))
    return out


def _color_code(c) -> int:
    return (int(c[0]) << 16) | (int(c[1]) << 8) | int(c[2])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ref", default="HEAD", help="git ref holding the old state files (default HEAD)")
    ap.add_argument("--tree", type=Path, default=REPO_ROOT,
                    help="root holding the new map_data/state_regions (default: the working tree)")
    args = ap.parse_args(argv)
    t0 = time.time()
    for p in (PROVINCES_PNG, CITY_DOTS_INDEX):
        if not p.is_file():
            raise SystemExit(f"missing {p} - run generate_provinces.py first")

    old = load_ref_states(args.ref)
    new = load_tree_states(args.tree)
    log(f"{len(old)} land state(s) at {args.ref}, {len(new)} in {args.tree}", t0)

    # Province colour -> state key (new side), and the per-pixel state index.
    rgb = raster.read_rgb_png(PROVINCES_PNG)
    code = ((rgb[..., 0].astype(np.int64) << 16) | (rgb[..., 1].astype(np.int64) << 8)
            | rgb[..., 2].astype(np.int64))
    keys = sorted(new)
    key_idx = {k: i + 1 for i, k in enumerate(keys)}
    code_state: dict[int, int] = {}
    for k, rec in new.items():
        for c in rec["provinces"]:
            code_state[_color_code(c)] = key_idx[k]
    uniq, inv = np.unique(code, return_inverse=True)
    inv = inv.reshape(code.shape)
    state_lab = np.array([code_state.get(int(u), 0) for u in uniq.tolist()], dtype=np.int64)[inv]
    uniq_pos = {int(u): i for i, u in enumerate(uniq.tolist())}

    dots = [c for c in json.loads(CITY_DOTS_INDEX.read_text(encoding="utf-8"))["cities"]
            if c.get("province_hex")]
    dot_colors = {raster.hex_to_color(c["province_hex"]) for c in dots if not c.get("impassable")}

    # Changed states (same key on both sides).
    changes = []
    for k in sorted(set(old) & set(new)):
        o, n = old[k], new[k]
        moved = [s for s in SLOTS if o.get(s) != n.get(s)]
        if moved:
            changes.append({"state": k, "file": n["file"], "slots": moved,
                            "old": {s: raster.color_to_hex(o[s]) for s in moved if s in o},
                            "new": {s: raster.color_to_hex(n[s]) for s in moved if s in n},
                            "new_city_on_dot": n.get("city") in dot_colors})
    only_old, only_new = sorted(set(old) - set(new)), sorted(set(new) - set(old))

    # Dot-bearing states whose city still sits off every dot.
    off_dot = []
    for k, rec in sorted(new.items()):
        here = [c for c in rec["provinces"] if c in dot_colors]
        if here and rec.get("city") not in here:
            off_dot.append({"state": k, "file": rec["file"],
                            "dot_slots": sorted(s for s in SLOTS if rec.get(s) in here)})

    # Dots within BORDER_DOT_PX of another land state.
    near = []
    r = BORDER_DOT_PX
    for c in dots:
        x, y = (int(v) for v in c["anchor"])
        own = int(state_lab[y, x])
        ys = slice(max(0, y - r), min(CANVAS_H, y + r + 1))
        xs = [(x + dx) % CANVAS_W if WRAP_X else x + dx for dx in range(-r, r + 1)]
        xs = [v for v in xs if 0 <= v < CANVAS_W]
        win = state_lab[ys][:, xs]
        others = sorted({keys[i - 1] for i in np.unique(win).tolist() if i and i != own})
        if others:
            near.append({"anchor": [x, y], "state": keys[own - 1] if own else None, "near": others})

    by_file: dict[str, list[int]] = {}
    for ch in changes:
        row = by_file.setdefault(ch["file"], [0, 0, 0])
        row[0] += 1
        row[1] += "city" in ch["slots"]
        row[2] += any(s in ch["slots"] for s in ("farm", "mine", "wood"))
    report = {"ref": args.ref, "tree": str(args.tree), "changed": changes,
              "by_file": {f: {"states": v[0], "city_moved": v[1], "swapped": v[2]}
                          for f, v in sorted(by_file.items())},
              "city_off_dot": off_dot, "dots_near_other_state": near,
              "states_only_at_ref": only_old, "states_only_in_tree": only_new}
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    OUT_REPORT.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")

    print(f"{'file':28s} {'states':>6s} {'city':>5s} {'swap':>5s}")
    for f, (n_s, n_c, n_w) in sorted(by_file.items()):
        print(f"{f:28s} {n_s:6d} {n_c:5d} {n_w:5d}")
    print(f"{len(changes)} changed ({sum(v[1] for v in by_file.values())} city move(s), "
          f"{sum(v[2] for v in by_file.values())} with a farm/mine/wood swap)")
    if only_old or only_new:
        print(f"keys only at {args.ref}: {len(only_old)}, only in the tree: {len(only_new)} "
              f"(renamed or redrawn states are not compared)")
    print(f"{len(off_dot)} dot-bearing state(s) with the city off every dot (after a regen: a worksheet city, or "
          f"every dot under the port or a worksheet slot):")
    for o in off_dot:
        print(f"  {o['file']:24s} {o['state']:34s} dots under {', '.join(o['dot_slots']) or 'no hub'}")
    print(f"{len(near)} dot(s) within {BORDER_DOT_PX} px of another land state (reported, never moved):")
    for d in near:
        print(f"  {tuple(d['anchor'])} in {d['state']} near {', '.join(d['near'])}")
    log(f"wrote {OUT_REPORT}", t0)
    if not changes:
        return 0

    # --- the render ---------------------------------------------------------
    import render_land_regions_preview as rlr  # deferred: reads sources/ for the backdrop

    backdrop, _placed = rlr._parchment_drape_triangle(t0)
    out = (backdrop.astype(np.float32) * 0.8 + 255 * 0.2).astype(np.uint8)
    land_prov = np.where(state_lab > 0, inv + 1, 0)
    out[rlr._edges(land_prov, WRAP_X)] = (90, 70, 60)
    out[rlr._edges(state_lab, WRAP_X)] = (20, 20, 20)

    def mask_of(color) -> np.ndarray | None:
        i = uniq_pos.get(_color_code(color))
        return None if i is None else inv == i

    def outline(m: np.ndarray) -> np.ndarray:
        e = np.zeros_like(m)
        dx = m[:, 1:] != m[:, :-1]
        dy = m[1:, :] != m[:-1, :]
        e[:, 1:] |= dx
        e[:, :-1] |= dx
        e[1:, :] |= dy
        e[:-1, :] |= dy
        return e & m

    missing = []
    labels = []  # (x, y, text)
    rings = []  # new city centroids: a ring keeps a tiny province visible under its dot
    for ch in changes:
        o, n = old[ch["state"]], new[ch["state"]]
        if "city" in ch["slots"]:
            nm = mask_of(n["city"])
            if nm is not None:
                out[nm] = (out[nm].astype(np.float32) * 0.25 + np.array([230, 0, 160]) * 0.75).astype(np.uint8)
                ys, xs = np.nonzero(nm)
                rings.append((int(xs.mean()), int(ys.mean())))
            om = mask_of(o["city"])
            if om is None:
                missing.append((ch["state"], "city", raster.color_to_hex(o["city"])))
            else:
                e = outline(om)
                e = e | np.roll(e, 1, axis=0) | np.roll(e, 1, axis=1)
                out[e] = (220, 0, 0)
        for s in ch["slots"]:
            if s == "city" or s not in n:
                continue
            sm = mask_of(n[s])
            if sm is None:
                continue
            out[outline(sm)] = (0, 170, 60)
            ys, xs = np.nonzero(sm)
            labels.append((int(xs.mean()), int(ys.mean()), s))
        ys, xs = np.nonzero(state_lab == key_idx[ch["state"]])
        labels.append((int(xs.mean()), int(ys.min()) - 14, ch["state"][len("STATE_"):]))

    img = Image.fromarray(out)
    draw = ImageDraw.Draw(img)
    for c in dots:
        x, y = (int(v) for v in c["anchor"])
        draw.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(0, 230, 255), outline=(0, 0, 0))
    for x, y in rings:
        draw.ellipse([x - 10, y - 10, x + 10, y + 10], outline=(230, 0, 160), width=3)
    font = rlr._load_font(14)
    for x, y, text in labels:
        draw.text((x, y), text, fill=(0, 0, 0), font=font, anchor="mm",
                  stroke_width=2, stroke_fill=(255, 255, 255))

    img.resize((CANVAS_W // 2, CANVAS_H // 2), Image.LANCZOS).save(OUT_PREVIEW)
    log(f"wrote {OUT_PREVIEW}  ({CANVAS_W // 2}x{CANVAS_H // 2})", t0)

    # One tile per changed state: its bounding box + pad, scaled to TILE_PX.
    tiles = []
    for ch in changes:
        ys, xs = np.nonzero(state_lab == key_idx[ch["state"]])
        x0, x1 = max(0, int(xs.min()) - TILE_PAD), min(CANVAS_W, int(xs.max()) + TILE_PAD)
        y0, y1 = max(0, int(ys.min()) - TILE_PAD), min(CANVAS_H, int(ys.max()) + TILE_PAD)
        side = max(x1 - x0, y1 - y0)
        tile = img.crop((x0, y0, x0 + side, y0 + side)).resize((TILE_PX, TILE_PX), Image.LANCZOS)
        td = ImageDraw.Draw(tile)
        td.rectangle([0, 0, TILE_PX - 1, 22], fill=(255, 255, 255))
        td.text((4, 3), f"{ch['file']}: {ch['state'][len('STATE_'):]} [{', '.join(ch['slots'])}]",
                fill=(0, 0, 0), font=font)
        tiles.append(tile)
    rows = (len(tiles) + TILE_COLS - 1) // TILE_COLS
    sheet = Image.new("RGB", (TILE_COLS * TILE_PX, rows * TILE_PX), (255, 255, 255))
    for i, tile in enumerate(tiles):
        sheet.paste(tile, ((i % TILE_COLS) * TILE_PX, (i // TILE_COLS) * TILE_PX))
    sheet.save(OUT_CROPS)
    log(f"wrote {OUT_CROPS}  ({len(tiles)} tile(s))", t0)
    for k, s, h in missing:
        print(f"  note: {k} old {s} {h} is not in the tree's provinces.png (not drawn)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
