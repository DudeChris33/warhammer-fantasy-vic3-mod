#!/usr/bin/env python3
"""The fitted IE border network beside the borders Chris drew, and split by them (#12159).

Reads the accepted network from ``--network-dir`` (default ``scratchpad/ie_network/``, written
by ``fit_ie_borders.py``, #9018): ``ie_borders_guide_layer.png``, ``ie_faces_canvas.png``,
``ie_faces.csv`` and ``ie_network.json``. Also ``full.ora#borders`` and the rest of the
generator's region stage through ``propose_cr_borders.Layers``. Rules in
``worldgen/ie_integration.py``.

Chris's **drawn land** is decided by the generator's own rule (``ie_integration.drawn_zone``):
a region of the region stage is drawn when most of it lies on the drawn mask. Lustria,
southern Naggaroth, the Dark Lands and Cathay are drawn; so is the steppe strip between his
two long strokes north of Cathay.

Writes only to ``--out-dir`` (default ``scratchpad/ie_integration/``), never ``sources/``,
``full.ora`` or the network's folder:

- ``ie_guide_undrawn_layer.png``: the accepted layer on undrawn land, exact magenta at alpha
  255. Where an IE face straddles his border and leaves only a thin strip or a scrap outside
  it, the strip is shared out among its undrawn neighbours (each px to the nearest), the
  network lines along it go and the borders between those neighbours are carried across it,
  so the guide's lines end on his borders. Those carried segments are the only px not taken
  from the accepted layer (``added_across_strips_px`` in the report);
- ``ie_guide_over_drawn_layer.png``: the accepted layer on drawn land, its own px untouched,
  in ``OVER_DRAWN_RGB``, for picking lines by hand;
- ``integration_<area>.png`` (full resolution, Lustria, Naggaroth, the Dark Lands, Cathay)
  and ``integration_review.png`` (the world at half scale) on the reprojected globe;
- ``integration.json``: input hashes, parameters, per-area agreement both ways beside its
  shifted baseline, the seam merges and drops by face key, the round trip, ``beyond_reach``.

Refuses (exit 2) when a network file is absent, when the network was fitted on another land
mask than today's (rerun ``fit_ie_borders.py``), or when the faces' contact lines are not
inside the accepted layer (the files are not from one run). Exit 1 when the round trip
through the generator's region stage changes a drawn state beyond ``ROUNDTRIP_TOL_PX`` or
gives two of them one label, else 0. Two runs give byte-identical outputs.

Usage (repo root, mapgen venv)::

    python mapgen/integrate_ie_borders.py [--out-dir DIR] [--network-dir DIR]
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

from worldgen import cells, raster, sources  # noqa: E402
from worldgen import ie_integration as iei  # noqa: E402
from worldgen import ie_network as ien  # noqa: E402

REPO = TOOLS_DIR.parent
SCRATCH_DIR = TOOLS_DIR.parent / "scratchpad"
OUT_DEFAULT = SCRATCH_DIR / "ie_integration"
NET_DEFAULT = SCRATCH_DIR / "ie_network"
NET_FILES = ("ie_borders_guide_layer.png", "ie_faces_canvas.png", "ie_faces.csv", "ie_network.json")
GLOBE = "terraqueous_globe_reprojected.png"
AREAS = (("lustria", (1560, 1700, 3200, 3200)), ("naggaroth", (700, 100, 2500, 1800)),
         ("dark_lands", (4400, 400, 5400, 1800)), ("cathay", (5700, 650, 7050, 1950)))
AREA_TITLE = {"lustria": "Lustria and southern Naggaroth", "naggaroth": "Naggaroth",
              "dark_lands": "The Dark Lands", "cathay": "Cathay"}
CROP_MARGIN = 2 * iei.SHIFT_PX    # px around an area box the distance fields see

HIS_AGREE_RGB = (0, 200, 80)
HIS_ONLY_RGB = (225, 0, 0)
HIS_UNGUIDED_RGB = (120, 75, 40)
NET_AGREE_RGB = (0, 120, 50)
NET_ONLY_RGB = (0, 90, 255)
GUIDE_RGB = ien.MAGENTA
GONE_RGB = (255, 185, 255)
ADDED_RGB = (150, 0, 200)
DRAWN_TINT = (250, 235, 160)
NO_GUIDE_RGB = (150, 150, 150)
MERGED_HATCH = (150, 0, 150)
DROPPED_HATCH = (60, 60, 60)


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


def _lines_mask(lines: dict, shape) -> np.ndarray:
    m = np.zeros(shape[0] * shape[1], bool)
    for px in lines.values():
        m[px] = True
    return m.reshape(shape)


def _crop(a: np.ndarray, box, margin: int = 0):
    x0, y0, x1, y1 = box
    H, W = a.shape[:2]
    return a[max(y0 - margin, 0):min(y1 + margin, H), max(x0 - margin, 0):min(x1 + margin, W)]


# ----------------------------------------------------------------------------- render

def compose(globe, land, drawn, faces, M) -> np.ndarray:
    """The full-canvas review picture (uint8 RGB)."""
    H, W = land.shape
    img = (globe.astype(np.float32) * 0.35 + 255 * 0.5)
    img[drawn] = img[drawn] * 0.6 + np.array(DRAWN_TINT, np.float32) * 0.4
    none = land & ~drawn & (faces == 0)
    img[none] = img[none] * 0.5 + np.array(NO_GUIDE_RGB, np.float32) * 0.5
    img = img.clip(0, 255).astype(np.uint8)
    yy, xx = np.mgrid[0:H, 0:W]
    hatch = ((xx + yy) % 8) < 2
    del yy, xx
    img[M["merged"] & hatch] = MERGED_HATCH
    img[M["dropped"] & hatch] = DROPPED_HATCH
    img[M["gone"]] = GONE_RGB
    img[M["undrawn"]] = GUIDE_RGB
    img[M["added"]] = ADDED_RGB
    img[M["over_only"]] = NET_ONLY_RGB
    img[M["over_agree"]] = NET_AGREE_RGB
    img[ien._dilate_wrap(M["his_unguided"], 1, True)] = HIS_UNGUIDED_RGB
    img[ien._dilate_wrap(M["his_only"], 1, True)] = HIS_ONLY_RGB
    img[ien._dilate_wrap(M["his_agree"], 1, True)] = HIS_AGREE_RGB
    return img


def legend(im, title: str, lines: list[str]) -> None:
    from PIL import ImageDraw
    d = ImageDraw.Draw(im)
    d.rectangle([4, 4, 1020, 14 + 18 * (len(lines) + 1)], fill=(255, 255, 255), outline=(0, 0, 0))
    d.text((10, 8), title, fill=(0, 0, 0))
    for k, t in enumerate(lines):
        d.text((10, 26 + 18 * k), t, fill=(0, 0, 0))


def _num(a: dict) -> str:
    if not a.get("count"):
        return f"no px ({', '.join(a.get('flags', []))})"
    return (f"{a['within']:.0%} within {a['tol_px']} px (shifted {iei.SHIFT_PX} px: {a['baseline_within']:.0%}), "
            f"median {a['median']} px (shifted: {a['baseline_median']} px), {a['count']:,} px")


KEY_LINES = [
    "his border (full.ora#borders, off the coast): green = within {tol} px of a network line, red = his only, "
    "brown = where the network gives no guide",
    "network over his drawn land (tinted): dark green = within {tol} px of his border, blue = network only",
    "magenta = the network on undrawn land (the guide layer); pale pink = network lines removed at the seam; "
    "violet = lines carried across a seam strip to his border (in the layer, magenta there)",
    "hatched: purple = seam strip shared out among its undrawn neighbours, dark = seam scrap dropped; "
    "grey = no IE guide",
]


# ----------------------------------------------------------------------------- main

def refuse(msg: str) -> int:
    print(f"REFUSED: {msg}")
    return 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=OUT_DEFAULT)
    ap.add_argument("--network-dir", type=Path, default=NET_DEFAULT)
    args = ap.parse_args(argv)
    t0 = time.time()
    net = Path(args.network_dir)
    missing = [f for f in NET_FILES if not (net / f).is_file()]
    if missing:
        return refuse(f"{', '.join(missing)} absent in {_rel(net)}/: run fit_ie_borders.py first")
    import propose_cr_borders as pcb

    rep_net = json.loads((net / "ie_network.json").read_text(encoding="utf-8"))
    mask_sha = sources.sha256_of(pcb.MASK_PATH)
    if rep_net["inputs"]["land_sea_mask"]["sha256"] != mask_sha:
        return refuse(f"the network is stale (fitted on land_sea_mask {rep_net['inputs']['land_sea_mask']['sha256'][:12]}, "
                      f"today's is {mask_sha[:12]}): rerun fit_ie_borders.py")
    layers = pcb.Layers()
    land = layers.land
    H, W = land.shape
    faces = np.where(land, cells.read_labels(net / "ie_faces_canvas.png"), 0)
    acc = sources.read_source_rgba(NET_FILES[0], sources_dir=net)[..., 3] > 0
    face_lines = ien._dilate_wrap(_lines_mask(ien.guide_lines(faces, land), land.shape), 1, True) & land
    stray = int((face_lines & ~acc).sum())
    if stray:
        return refuse(f"{stray} px of the faces' contact lines are not in the accepted layer: "
                      f"{NET_FILES[0]} and {NET_FILES[1]} are not from one run")
    keys = {}
    with open(net / "ie_faces.csv", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            keys[int(r["face"])] = r["key"]
    log(f"network: {int(acc.sum()):,} accepted px, {len(keys)} faces", t0)

    reg0, dmask0 = pcb.existing_regions(layers, layers.magenta, t0)
    drawn = iei.drawn_zone(reg0, dmask0, land)
    drawn_ids = np.unique(reg0[drawn])
    log(f"drawn land: {len(drawn_ids)} of {len(np.unique(reg0[land]))} regions, {int(drawn.sum()):,} px", t0)

    before, after, seam = iei.split_guide(faces, land, drawn, iei.SEAM_THIN_PX, ien.FLOOR_CANVAS_PX)
    n = int(before.max())
    undrawn_land = land & ~drawn
    unguided = set(np.unique(before[undrawn_land & (faces == 0)]).tolist()) - {0}
    gone_line, stay_line, added_line = iei.seam_lines(before, after, undrawn_land, unguided=unguided)
    gone = ien._dilate_wrap(gone_line, 1, True)
    stay = ien._dilate_wrap(stay_line, 1, True)
    added = ien._dilate_wrap(added_line, 1, True) & undrawn_land & ~acc
    undrawn = (acc & ~drawn & (~gone | stay)) | added
    over = acc & drawn
    removed = acc & ~drawn & ~undrawn
    n_after = len(np.unique(after[after > 0]))
    n_guided_after = len(set(np.unique(after[after > 0]).tolist()) - unguided)
    log(f"seam: {n} pieces on undrawn land -> {n_after}; {sum(s['action'] == 'split' for s in seam)} split, "
        f"{sum(s['action'] == 'drop' for s in seam)} dropped, {sum(s['action'] == 'sliver' for s in seam)} slivers "
        f"({sum(s['area_px'] for s in seam if s['action'] == 'sliver'):,} px) moved, {int(removed.sum()):,} line px removed, "
        f"{int(added.sum()):,} added across split strips", t0)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    lay = np.zeros((H, W, 4), np.uint8)
    lay[undrawn] = GUIDE_RGB + (255,)
    raster.write_rgba_png(out / "ie_guide_undrawn_layer.png", lay)
    lay[:] = 0
    lay[over] = iei.OVER_DRAWN_RGB + (255,)
    raster.write_rgba_png(out / "ie_guide_over_drawn_layer.png", lay)
    del lay

    reg1, _ = pcb.existing_regions(layers, layers.magenta | undrawn, t0)
    rt = iei.roundtrip(reg0, reg1, drawn, iei.ROUNDTRIP_TOL_PX)
    r1 = np.where(land, reg1, 0)
    tot1 = np.bincount(r1.ravel())
    und1 = np.bincount(r1[undrawn_land].ravel(), minlength=len(tot1))
    und1[0] = 0
    rt["undrawn_regions_after"] = int((und1 * 2 > tot1).sum())
    rt["undrawn_guided_pieces_after"] = n_guided_after
    del r1
    log(f"round trip: {'ok' if rt['ok'] else 'FAILED'} over {rt['drawn_regions']} drawn regions; worst "
        f"{[(r['region'], r['lost'], r['gained']) for r in rt['worst']]}; {rt['undrawn_regions_after']} regions "
        f"mostly on undrawn land beside {n_guided_after} guided pieces", t0)

    border = layers.magenta & land & (ien._edt_wrap(land, True) >= iei.COAST_PX)
    guided = faces > 0
    areas = {}
    for name, box in AREAS:
        x0, y0, x1, y1 = box
        inbox = np.zeros((H, W), bool)
        inbox[y0:y1, x0:x1] = True
        region = _crop(inbox & drawn & guided, box, CROP_MARGIN)
        b, a = _crop(border, box, CROP_MARGIN), _crop(acc, box, CROP_MARGIN)
        areas[name] = {"box": list(box),
                       "drawn_px": int((inbox & drawn).sum()), "drawn_guided_px": int(region.sum()),
                       "drawn_to_network": iei.agreement(b, a, region, iei.TOL_PX, iei.SHIFT_PX),
                       "network_to_drawn": iei.agreement(a, b, region, iei.TOL_PX, iei.SHIFT_PX),
                       "undrawn_guide_px": int((inbox & undrawn).sum())}
        log(f"{name}: drawn -> network {_num(areas[name]['drawn_to_network'])}", t0)
        log(f"{name}: network -> drawn {_num(areas[name]['network_to_drawn'])}", t0)

    from scipy import ndimage as nd
    d_net = nd.distance_transform_edt(~acc)
    his_agree = border & (d_net <= iei.TOL_PX)
    del d_net
    d_his = nd.distance_transform_edt(~border)
    over_agree = over & (d_his <= iei.TOL_PX)
    del d_his
    seam_ids = np.zeros(n + 1, np.int8)
    for s in seam:
        if s["action"] != "sliver":
            seam_ids[s["piece"]] = 1 if s["action"] == "split" else 2
    M = {"his_agree": his_agree & guided, "his_only": border & guided & ~his_agree,
         "his_unguided": border & ~guided, "over_agree": over_agree,
         "over_only": over & ~over_agree, "undrawn": undrawn, "added": added, "gone": removed,
         "merged": seam_ids[before] == 1, "dropped": seam_ids[before] == 2}
    from PIL import Image
    globe = sources.load_source_image(GLOBE)
    full = compose(globe, land, drawn, faces, M)
    del globe, M
    keyl = [k.format(tol=iei.TOL_PX) for k in KEY_LINES]
    for name, box in AREAS:
        im = Image.fromarray(np.ascontiguousarray(_crop(full, box)))
        A = areas[name]
        legend(im, f"{AREA_TITLE[name]}: the fitted IE network beside full.ora#borders (#12159)",
               keyl + [f"his border -> network: {_num(A['drawn_to_network'])}",
                       f"network -> his border: {_num(A['network_to_drawn'])}"])
        raster.write_rgb_png(out / f"integration_{name}.png", np.asarray(im))
    half = Image.fromarray(full).resize((W // 2, H // 2), Image.LANCZOS)
    legend(half, "The fitted IE network split by Chris's drawn land (#12159), half scale", keyl)
    raster.write_rgb_png(out / "integration_review.png", np.asarray(half))
    del full, half

    seam_rows = [{**s, "face_key": keys.get(s["face"], ""),
                  "into": [{**t, "face_key": keys.get(t["face"], "")} for t in s["into"]]} for s in seam]
    rep = {
        "inputs": {
            **{f: {"ref": _rel(net / f), "sha256": sources.sha256_of(net / f)} for f in NET_FILES},
            "land_sea_mask": {"ref": _rel(pcb.MASK_PATH), "sha256": mask_sha},
            "borders": {"ref": pcb.gp.STATE_REGIONS_SOURCE, "sha256": _manifest_sha(pcb.gp.STATE_REGIONS_SOURCE)},
        },
        "params": {**iei.params(), "floor_px": ien.FLOOR_CANVAS_PX, "crop_margin": CROP_MARGIN},
        "drawn": {"regions": int(len(drawn_ids)), "px": int(drawn.sum()),
                  "rule": "generator region stage, region drawn when drawn px * 2 > its px "
                          "(land_provinces.py:1161-1167)"},
        "layers": {"accepted_px": int(acc.sum()), "undrawn_px": int(undrawn.sum()), "over_drawn_px": int(over.sum()),
                   "removed_at_seam_px": int(removed.sum()), "added_across_strips_px": int(added.sum())},
        "seam": {"pieces_before": n, "pieces_after": n_after, "unguided_pieces_before": len(unguided),
                 "changes": seam_rows},
        "areas": areas,
        "roundtrip": rt,
        "beyond_reach": rep_net.get("fill", {}).get("beyond_reach", []),
    }
    (out / "integration.json").write_text(json.dumps(rep, indent=1, sort_keys=True) + "\n", encoding="utf-8",
                                          newline="\n")
    print(f"wrote {_rel(out)}/")
    if not rt["ok"]:
        for r in rt["over_tolerance"]:
            print(f"WARNING drawn region {r['region']}: lost {r['lost']} px, gained {r['gained']} px "
                  f"(tolerance {rt['tol_px']})")
        for a, b, lab in rt["shared_labels"]:
            print(f"WARNING drawn regions {a} and {b} share label {lab} after the round trip")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
