#!/usr/bin/env python3
"""Fit the Immortal Empires border network to our land as a face partition (#9018).

Reads, through #9016's API (``worldgen.ie_projection.load_projection``): the traced IE border
network (the ``borders`` layer of ``iee_parchment - borders_aligned.ora``, in IE master px),
the IE land mask, the snapped zones and each mapped zone's thin-plate warp. Also our land
(``mapgen/derived/land_sea_mask.png``) and the snap features of ``propose_cr_borders.Layers``
(``full.ora#rivers``, impassable edges, high ground from the heightmap). Rules in
``worldgen/ie_network.py``.

Writes only to ``--out-dir`` (default ``scratchpad/ie_network/``), never ``sources/``,
``full.ora`` or the review app:

- ``ie_borders_guide_layer.png``: the guide layer for Chris's ``.ora`` master (transparent,
  exact colours, our land only). #9016's projected layer stays a diagnostic;
- ``ie_faces_canvas.png`` (16-bit face ids, 0 = no guide) and ``ie_faces.csv``: the
  face-labelled canvas partition and its face table, the hand-off to #9024;
- ``ie_pairs.csv``: one row per adjacent face pair with at least one mapped face;
- ``ie_network.json``: input hashes, parameters, per-zone inverse checks, snap, the
  stage-cause list, coast order, the merge and island lists, unassigned land, trace closure;
- ``ie_network_review.png`` (half scale on the reprojected globe) and
  ``ie_network_zone<z>.png`` (full resolution per zone).

Two runs give byte-identical outputs. Exit 1 when a zone is skipped (fold over its faces or a
round trip over the limit) or land in a guided component is left unassigned, else 0.

Usage (repo root, mapgen venv)::

    python mapgen/fit_ie_borders.py [--out-dir DIR]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

from worldgen import cells, cr_partition, raster, sources  # noqa: E402
from worldgen import ie_network as ien  # noqa: E402
from worldgen import ie_projection as iep  # noqa: E402

REPO = TOOLS_DIR.parent
SCRATCH_DIR = TOOLS_DIR.parent / "scratchpad"
OUT_DEFAULT = SCRATCH_DIR / "ie_network"
ZONE_RGB = {1: (60, 200, 60), 2: (230, 60, 200), 3: (60, 120, 255), 4: (255, 150, 0)}
FLAG_RGB = (255, 230, 0)
EXTRA_RGB = (255, 175, 255)
SNAP_RGB = (0, 170, 255)
LINE_RGB = ien.MAGENTA
OUTSIDE_RGB = (230, 30, 30)


def log(msg: str, t0: float) -> None:
    print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)


def _rel(p: Path) -> str:
    try:
        return Path(p).resolve().relative_to(REPO).as_posix()
    except ValueError:
        return Path(p).name


def _manifest_sha(name: str) -> str:
    rows = {r.file: r for r in sources.parse_manifest(sources.MANIFEST_PATH.read_text(encoding="utf-8"))}
    return rows[sources.split_ref(name)[0]].sha256


# ----------------------------------------------------------------------------- render

def render(out, C, rows, land, globe, table):
    from PIL import Image, ImageDraw
    from scipy import ndimage as nd
    final = C["final"]
    H, W = final.shape
    img = globe.astype(np.float32) * 0.55 + 255 * 0.15
    yy, xx = np.mgrid[0:H, 0:W]
    hatch = ((xx + yy) % 10) < 2
    for z in C["live"]:
        zm = np.isin(final, [i for i in C["keep"] if table[i]["zone"] == z])
        img[zm] = img[zm] * 0.7 + np.array(ZONE_RGB[z], np.float32) * 0.3
        edge = zm & ~nd.binary_erosion(zm)
        img[nd.binary_dilation(edge, iterations=3) & ~zm] = ZONE_RGB[z]
    img[C["shield_land"] & hatch] = (150, 150, 150)
    outside = np.zeros((H, W), bool)
    lab_out, _ = nd.label(land & (final == 0) & ~C["shield_land"])
    for it in C["fill_rep"]["island_outside"] + C["fill_rep"]["beyond_reach"]:
        x, y = it["at"]
        if lab_out[y, x]:
            outside |= lab_out == lab_out[y, x]
    img[outside & hatch] = OUTSIDE_RGB
    lines = ien.guide_lines(C["guide"], land, C["is_own"])
    cls = {}
    for r in rows:
        p = (r["a"], r["b"])
        if r["kind"] in ("river", "mountain"):
            cls[p] = "snap"
        elif r["adjacency"] != "kept" or {"untraced", "zone_edge"} & set(r["flags"]):
            cls[p] = "flag"
        elif "extrapolated" in r["flags"]:
            cls[p] = "extra"
    masks = {k: np.zeros(H * W, bool) for k in ("line", "extra", "flag", "snap")}
    for p, px in lines.items():
        masks[cls.get(p, "line")][px] = True
    for k, col in (("line", LINE_RGB), ("extra", EXTRA_RGB), ("flag", FLAG_RGB), ("snap", SNAP_RGB)):
        m = masks[k]
        mm = nd.binary_dilation(m.reshape(H, W), iterations=1)
        img[mm] = col
    full = img.clip(0, 255).astype(np.uint8)
    half = Image.fromarray(full).resize((W // 2, H // 2), Image.LANCZOS)
    d = ImageDraw.Draw(half)
    d.rectangle([5, H // 2 - 80, 1180, H // 2 - 5], fill=(255, 255, 255), outline=(0, 0, 0))
    leg = ["IE faces fitted to our land (#9018): tint and outline = zone (1 green, 2 pink, 3 blue, 4 orange); "
           "magenta = fitted border",
           "yellow = flagged border (neighbours changed, untraced neck, zone edge); pale pink = extrapolated "
           "(outside the zone's pairs); blue = snapped to a river or high-ground edge",
           "grey hatch = unmapped land reached through a shield (no guide); red hatch = land the guide does not "
           f"reach: beyond {ien.FILL_REACH_PX} px of the warped IE land, or an island it lacks (listed)"]
    for k, t in enumerate(leg):
        d.text((10, H // 2 - 74 + 22 * k), t, fill=(0, 0, 0))
    raster.write_rgb_png(out / "ie_network_review.png", np.asarray(half))
    for z, inv in sorted(C["invs"].items()):
        crop = cr_partition.crop_box(full, inv.box, wrap=True)
        raster.write_rgb_png(out / f"ie_network_zone{z}.png", np.ascontiguousarray(crop))


# ----------------------------------------------------------------------------- main

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=OUT_DEFAULT)
    args = ap.parse_args(argv)
    t0 = time.time()
    import propose_cr_borders as pcb

    cfg = iep.load_config()
    P = iep.load_projection()
    L = lambda m: log(m, t0)  # noqa: E731
    L(f"projection: zones {sorted(P.warps)}, priority {P.priority}")
    ie = ien.fit_ie(P.net_ie, P.land, P.zones, int(P.snap["erode_px"]), int(P.snap["dilate_px"]), log=L)
    reg, table, fz, ie_pairs = ie["reg"], ie["table"], ie["fz"], ie["pairs"]
    untraced, slivers = ie["untraced"], ie["slivers"]
    layers = pcb.Layers()
    land = layers.land
    H, W = land.shape
    feat_kinds = {"rivers": layers.features(("rivers",)), "impassable": layers.features(("impassable",)),
                  "high_ground": layers.high_ground((0, 0, W, H), ien.HIGH_GROUND_M) & land}
    features = feat_kinds["rivers"] | feat_kinds["impassable"] | feat_kinds["high_ground"]
    C = ien.fit_canvas(reg, fz, {z: w.forward for z, w in P.warps.items()}, P.priority, land, features,
                       feat_kinds["rivers"], log=L)
    for z, zr in C["zrep"].items():
        zr["lam"], zr["pairs"] = P.warps[z].lam, len(P.warps[z].ids)
        if z in C["invs"]:
            box = C["invs"][z].box
            lc = cr_partition.crop_box(land, box, wrap=True)
            zr["feature_px"] = {k: int((cr_partition.crop_box(m, box, wrap=True) & lc).sum())
                                for k, m in feat_kinds.items()}
    final = C["final"]
    rows, diff, coast = ien.border_table(ie, C, land, {z: w.inside_hull for z, w in P.warps.items()})
    multi = C["multi_piece"]
    can_anc = ien.anchors(final)
    can_area = np.bincount(final.ravel(), minlength=len(fz))
    L(f"tables: {len(rows)} pairs, {len(diff)} adjacency changes, {len(multi)} multi-piece faces")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    raster.write_rgba_png(out / "ie_borders_guide_layer.png", ien.paint_guide(C["guide"], land, is_own=C["is_own"]))
    cells.write_labels(out / "ie_faces_canvas.png", final)

    nb_ie, nb_can = {}, {}
    for (a, b) in ie_pairs:
        nb_ie.setdefault(a, []).append(b)
        nb_ie.setdefault(b, []).append(a)
    for (a, b) in C["stages"]["snap"]:
        nb_can.setdefault(a, []).append(b)
        nb_can.setdefault(b, []).append(a)
    below = set(C["below"])
    multi_s = set(multi)
    with open(out / "ie_faces.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["face", "key", "province", "class", "zone", "zone_share", "ie_area_px", "canvas_area_px",
                    "anchor_ie_x", "anchor_ie_y", "anchor_canvas_x", "anchor_canvas_y", "ie_neighbours",
                    "canvas_neighbours", "flags"])
        for i in sorted(table):
            r = table[i]
            fl = list(r["flags"])
            if i in below:
                fl.append("merged_below_floor")
            if i in multi_s:
                fl.append("multi_piece")
            if r["zone"] in C["skipped"]:
                fl.append("skipped_zone")
            ca = can_anc.get(i)
            w.writerow([i, r["key"], "" if r["province"] is None else r["province"], r["class"], r["zone"],
                        r["zone_share"], r["ie_area_px"], int(can_area[i]) if i < len(can_area) else 0,
                        r["anchor_ie"][0], r["anchor_ie"][1], "" if ca is None else ca[0],
                        "" if ca is None else ca[1],
                        ";".join(table[j]["key"] for j in sorted(nb_ie.get(i, []))),
                        ";".join(table[j]["key"] for j in sorted(nb_can.get(i, []))), ";".join(sorted(fl))])
    with open(out / "ie_pairs.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        cols = ["a", "b", "a_key", "b_key", "zone_a", "zone_b", "province_class", "coast_contact", "kind",
                "snap_share_moved", "adjacency", "flags", "contact_px_ie", "contact_px_canvas"]
        w.writerow(cols)
        for r in rows:
            w.writerow(["" if r[c] is None else (";".join(r[c]) if c == "flags" else r[c]) for c in cols])

    counts = {}
    for r in rows:
        counts[r["adjacency"]] = counts.get(r["adjacency"], 0) + 1
    flagc = {}
    for r in rows:
        for f in r["flags"]:
            flagc[f] = flagc.get(f, 0) + 1
    kinds = {}
    for r in rows:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    face_flags = {}
    for i, r in table.items():
        for f in r["flags"]:
            face_flags.setdefault(f, []).append(r["key"])
    rep = {
        "inputs": {
            "lines": {"ref": cfg["frames"]["lines"]["source"], "sha256": _manifest_sha(cfg["frames"]["lines"]["source"])},
            "ie_land": {"ref": cfg["frames"]["land"]["source"], "sha256": _manifest_sha(cfg["frames"]["land"]["source"])},
            "land_sea_mask": {"ref": _rel(pcb.MASK_PATH), "sha256": sources.sha256_of(pcb.MASK_PATH)},
            "pairs": {"ref": _rel(iep.PAIRS_PATH), "sha256_lf": iep.sha_lf(iep.PAIRS_PATH)},
            "projection_config": {"ref": _rel(iep.CONFIG_PATH), "sha256_lf": iep.sha_lf(iep.CONFIG_PATH)},
            "note": "#9016's warps are rebuilt from the pairs and config through load_projection, not read "
                    "from its scratch report",
        },
        "params": {**ien.params(), "erode_px": P.snap["erode_px"], "dilate_px": P.snap["dilate_px"],
                   "priority": list(P.priority), "line_classes": "single (the IEE borders layer has one colour)"},
        "trace_closure": {"raw_faces": {k: v for k, v in ie["closure_raw"].items() if k != "mask"},
                          "after_merges": {k: v for k, v in ie["closure"].items() if k != "mask"},
                          "definition": "traced line px on IE land, off the coast, whose window of "
                                        "2 (dilate + 1) + 1 px holds one face only (the line does not close)"},
        "faces": {"ie": len(table), "own": len(C["keep"]),
                  "by_zone": {str(z): sum(1 for r in table.values() if r["zone"] == z) for z in range(1, 7)},
                  "flags": {k: sorted(v) for k, v in sorted(face_flags.items())}},
        "zones": {str(z): v for z, v in sorted(C["zrep"].items())},
        "skipped_zones": {str(z): v for z, v in sorted(C["skipped"].items())},
        "seam_overlap_px": C["overlap"],
        "untraced": [{**m, "key": table[m["face"]]["key"]} for m in untraced],
        "trace_sliver": [{**m, "into": table[m["face"]]["key"]} for m in slivers],
        "fill": {"islets_assigned": [{**m, "to": table[m["to"]]["key"] if m["to"] in table else m["to"]}
                                     for m in C["fill_rep"]["islets_assigned"]],
                 "island_outside": C["fill_rep"]["island_outside"], "beyond_reach": C["fill_rep"]["beyond_reach"],
                 "unassigned_land_in_guided_components": C["unassigned"]},
        "merged_below_floor": [table[i]["key"] for i in C["below"]],
        "multi_piece": [table[i]["key"] for i in multi],
        "snap": {str(z): {"snapped": [[table[a]["key"], table[b]["key"], f] for a, b, f in r["snapped"]],
                          "kind": {f"{table[int(k.split('/')[0])]['key']}/{table[int(k.split('/')[1])]['key']}": v
                                   for k, v in sorted(r["kind"].items())},
                          "not_followed": r["not_followed"], "not_splitting": r["not_splitting"],
                          "overlap_skipped": r["overlap_skipped"],
                          "moved_px": r["moved_px"],
                          "moved_share_by_face": {table[i]["key"]: v for i, v in sorted(r["moved_share_by_face"].items())}}
                 for z, r in sorted(C["snap_rep"].items())},
        "adjacency": {"counts": dict(sorted(counts.items())),
                      "changes": [[table[a]["key"], table[b]["key"], c] for (a, b), c in sorted(diff.items())],
                      "stage_pairs": {s: len(v) for s, v in C["stages"].items()}},
        "coast_order": {"ie_pairs": coast["ie"], "canvas_pairs": coast["canvas"],
                        "ie_only": [[table[a]["key"], table[b]["key"]] for a, b in coast["ie_only"]],
                        "canvas_only": [[table[a]["key"], table[b]["key"]] for a, b in coast["canvas_only"]]},
        "borders": {"rows": len(rows), "kinds": dict(sorted(kinds.items())), "flags": dict(sorted(flagc.items()))},
        "crossings": "none by construction (label partition); see multi_piece",
    }
    (out / "ie_network.json").write_text(json.dumps(rep, indent=1, sort_keys=True) + "\n", encoding="utf-8",
                                         newline="\n")
    globe = sources.load_source_image(cfg["frames"]["canvas"]["source"])
    render(out, C, rows, land, globe, table)
    L(f"adjacency {dict(sorted(counts.items()))}; borders {dict(sorted(kinds.items()))}; flags "
        f"{dict(sorted(flagc.items()))}")
    L(f"coast order: {coast['ie']} IE / {coast['canvas']} canvas coast pairs, {len(coast['ie_only'])} IE-only, "
        f"{len(coast['canvas_only'])} canvas-only")
    rc = 0
    for z, why in sorted(C["skipped"].items()):
        print(f"WARNING zone {z} skipped: {why}")
        rc = 1
    if C["unassigned"]:
        print(f"WARNING {C['unassigned']} px of land in guided components left unassigned")
        rc = 1
    print(f"wrote {_rel(out)}/")
    return rc


if __name__ == "__main__":
    sys.exit(main())
