#!/usr/bin/env python3
"""Sea depth from the globe's painted bathymetry, as a canvas-frame layer (board #11807).

The Terraqueous globe (``terraqueous_globe.jpg``, the geometric authority) paints its
seas in six legend bands, deepest first: < -7000, -7000..-5000, -5000..-3000,
-3000..-1000, -1000..-200 and -200..0 m (``mapgen/lut/terraqueous_elevation.json``,
bands 0..5). This stage classifies those bands once, in the globe's own (native)
pixel space, and carries them to the canvas, so ``generate_sea_surface_textures.py``
can colour the water by depth instead of by distance to the coast alone.

Chain (native space, then canvas):

1. ``generate_heightmap.terraqueous_fields``: the heightmap's own classify chain
   (denoise, degrid, LUT classify, polar-waste rule, ink inpaint). Its ``band`` field
   is the winning swatch index, de-inked with the same mask as the elevation.
2. Globe sea = ``band < sea_band_count``, not polar page and not sea lettering. The
   sea names and coast strokes are navy ink; the heightmap's ink test catches only the
   darkest cores of the big ocean names (and none of the small sea names), so their
   anti-aliased edges classify as mid or shelf bands and would print each name as a
   shallow bank. Every swatch is greener than it is blue (B - G = -8 .. -12) and the
   ink is far bluer, so ``B - G > LETTER_BLUE_EXCESS`` grown by ``LETTER_DILATE``
   marks it. Every other pixel (lettering, globe land, the polar page) takes the band
   of the nearest valid sea pixel (``lut.inpaint_nearest``), so our sea under globe
   land still gets a depth.
3. ``MODE_PX`` x ``MODE_PX`` mode filter over the six bands (per-band box counts,
   argmax, ties to the deeper band): drops isolated specks the lettering halo or the
   JPEG leave behind without moving a band edge.
4. Area opening: a connected piece of one band smaller than ``MIN_SPECK_PX`` that
   touches no globe land is refilled from its surroundings (nearest fill). The
   open-ocean wash is painted over a paper grain that flips between neighbouring
   bands, and about 900 such pieces outlive the mode filter as bright pocks across the
   Far Ocean and the Ocean of Dread (measured 2026-11-25: 840 under 100 px, 96 more
   under 600). A piece that holds globe land is an island's shelf and stays.
5. Band index -> float level (0 = deepest .. 5 = shelf), Gaussian ``DEPTH_SIGMA``
   native px so the band steps become slopes before the upscale.
6. Reprojected to the canvas (``ingest.clamped_source_coords`` + bilinear
   ``reproject.resample``, in row blocks; clamped at the antimeridian, no wrap).

Output: ``mapgen/derived/sea_depth.png``, 8-bit grey, 8192x3616 (the canvas: the
water colour ramp is evaluated per canvas pixel before its 2x2 reduction to the
4096x1808 texture, so this is the grid it is read on and no resample happens
downstream). Value = ``round(LEVEL_SCALE * level)``: 0 deepest .. 250 shelf. Every
pixel is valued, land included; the coast is not an input. The layer goes stale with
the globe, the LUT, the Terraqueous registration or the ingest code, never with our
coastline.

Source check: the globe is read through ``sources.load_source_image``, which confirms
its own SHA-256 against ``mapgen/SOURCES.md`` and refuses on a mismatch. This stage
deliberately does not run the whole-manifest ``sources.verify_or_refuse``: that guard
is scoped to the ``full.ora`` readers (``.claude/rules/testing.md``), and a pending
re-export of an unrelated source would block a layer that reads only the globe.
``--sources-dir`` points the read at another checkout's ``sources/`` (a worktree has
no copy of the globe).

Usage::

    python mapgen/generate_sea_depth.py                    # write mapgen/derived/sea_depth.png
    python mapgen/generate_sea_depth.py --check            # rebuild in memory, compare decoded pixels
    python mapgen/generate_sea_depth.py --render           # also write scratchpad/sea_depth_{levels,globe}.png
    python mapgen/generate_sea_depth.py --selftest         # synthetic swatch image, no sources
    python mapgen/generate_sea_depth.py --sources-dir PATH # read the globe from PATH

Deterministic: no RNG; median, box and Gaussian filters and a nearest-fill only.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import map_config  # noqa: E402
from worldgen import ingest, lut, raster, reproject, schema, sources  # noqa: E402

import generate_heightmap  # noqa: E402

Image.MAX_IMAGE_PIXELS = None

TOOLS_DIR = Path(__file__).resolve().parent
DERIVED_DIR = TOOLS_DIR / "derived"
SCRATCH_DIR = TOOLS_DIR.parent / "scratchpad"
OUT_PATH = DERIVED_DIR / "sea_depth.png"
MASK_PATH = DERIVED_DIR / "land_sea_mask.png"
LAKE_PATH = DERIVED_DIR / "lake_mask.png"

CANVAS_W, CANVAS_H = map_config.PROVINCES_SIZE
BLOCK_ROWS = 256

#: Sea lettering: a raw pixel with blue minus green above this is navy ink (swatches
#: sit at -8 .. -12; measured, -4 marks every sea name and coast stroke and none of
#: the open-sea wash), grown by ``LETTER_DILATE`` px for the anti-aliased halo.
LETTER_BLUE_EXCESS = -4
LETTER_DILATE = 1
#: Mode-filter window, native px. 11 px is about 45-170 canvas px across the band:
#: wide enough to swallow a lettering halo, narrow next to a real ridge or trench.
MODE_PX = 11
#: Area opening: band pieces below this many native px with no globe land are refilled.
MIN_SPECK_PX = 200
#: Gaussian on the float level, native px (about 25-90 canvas px): rounds the band steps
#: into slopes. Picked on the render (2026-11-25): at 2 the six bands read as hard
#: contour terraces, at 4 still stepped in the overview; at 6 the steps soften while the
#: Great Ocean ridge chain, the Ulthuan ring shelf and the Inner Sea basins stay clear.
DEPTH_SIGMA = 6.0
#: Grey value per level (6 levels, 0..250).
LEVEL_SCALE = 50

#: Quarter-resolution render palette per level, deepest first (dark to pale).
LEVEL_RENDER_RGB = [(20, 24, 70), (35, 55, 120), (40, 100, 160), (60, 150, 180), (120, 200, 190), (210, 240, 200)]
LAND_RENDER_RGB = (150, 140, 120)
RED = (220, 30, 30)


def log(msg: str, t0: float | None = None) -> None:
    stamp = f" [{time.time() - t0:5.1f}s]" if t0 is not None else ""
    print(msg + stamp, flush=True)


# ---------------------------------------------------------------------------
# Native-space depth
# ---------------------------------------------------------------------------

def mode_filter(band: np.ndarray, n: int, size: int) -> np.ndarray:
    """Most common band in each ``size`` x ``size`` window; ties go to the deeper band.

    Counts are box sums rounded back to integers, so the comparison is exact; bands
    are visited deepest first and a later band wins only on a strictly larger count.
    """
    best = np.zeros(band.shape, dtype=np.int16)
    best_n = np.full(band.shape, -1, dtype=np.int32)
    area = size * size
    for k in range(n):
        c = ndimage.uniform_filter((band == k).astype(np.float64), size=size, mode="nearest")
        c = np.rint(c * area).astype(np.int32)
        win = c > best_n
        best[win] = k
        best_n[win] = c[win]
    return best


def drop_specks(b: np.ndarray, n: int, globe_land: np.ndarray, min_px: int) -> np.ndarray:
    """Refill each 4-connected one-band piece under ``min_px`` px that touches no globe land."""
    small = np.zeros(b.shape, dtype=bool)
    for k in range(n):
        lab, count = ndimage.label(b == k)
        if not count:
            continue
        sizes = np.bincount(lab.ravel(), minlength=count + 1)
        on_land = np.bincount(lab.ravel(), weights=globe_land.ravel(), minlength=count + 1) > 0
        drop = (sizes < min_px) & ~on_land
        drop[0] = False
        small |= drop[lab]
    return lut.inpaint_nearest(b, small) if small.any() else b


def sea_lettering(rgb: np.ndarray) -> np.ndarray:
    """Navy sea-name and coast-stroke ink: ``B - G > LETTER_BLUE_EXCESS``, dilated."""
    excess = rgb[..., 2].astype(np.int16) - rgb[..., 1].astype(np.int16)
    mask = excess > LETTER_BLUE_EXCESS
    if LETTER_DILATE > 0:
        mask = ndimage.binary_dilation(mask, iterations=LETTER_DILATE)
    return mask


def native_levels(band: np.ndarray, polar: np.ndarray, sea_band_count: int,
                  letter: np.ndarray | None = None, *,
                  mode_px: int = MODE_PX, min_speck_px: int = MIN_SPECK_PX,
                  sigma: float = DEPTH_SIGMA) -> np.ndarray:
    """Float32 depth level (0 deepest .. sea_band_count - 1 shelf) on the source grid."""
    sea = (band < sea_band_count) & ~polar
    if letter is not None:
        sea &= ~letter
    if not sea.any():
        raise ValueError("no globe sea pixel: cannot derive a depth")
    b = lut.inpaint_nearest(band.astype(np.int16), ~sea)
    b = mode_filter(b, sea_band_count, mode_px)
    if min_speck_px > 0:
        b = drop_specks(b, sea_band_count, (band >= sea_band_count) | polar, min_speck_px)
    level = b.astype(np.float32)
    if sigma > 0:
        level = ndimage.gaussian_filter(level, sigma, mode="nearest").astype(np.float32)
    return level


def encode(level: np.ndarray) -> np.ndarray:
    """Float level -> uint8 grey, ``round(LEVEL_SCALE * level)``."""
    return np.clip(np.rint(np.float32(LEVEL_SCALE) * level), 0, 255).astype(np.uint8)


# ---------------------------------------------------------------------------
# The real globe
# ---------------------------------------------------------------------------

def globe_inputs(sources_dir: Path, t0: float):
    """``(reg, fit, elut, fields)`` for the Terraqueous globe (per-file SHA check only)."""
    regs = {r.source: r for r in schema.load_registrations(sources.REGISTRATION_DIR)}
    reg = regs[generate_heightmap.TERRAQUEOUS]
    elut = schema.load_elevation_lut(generate_heightmap.LUT_PATH)
    fit = reproject.fit_parametric(reg)
    log(f"NE-II fit rms {fit.rms_px:.3f} px; LUT {len(elut.bands)} bands, {elut.sea_band_count} ocean", t0)
    fields = generate_heightmap.terraqueous_fields(reg, elut, fit, t0, sources_dir=sources_dir)
    return reg, fit, elut, fields


def build(sources_dir: Path, t0: float | None = None):
    """``(layer_u8, context)``: the canvas layer and what the render needs."""
    t0 = time.time() if t0 is None else t0
    reg, fit, elut, fields = globe_inputs(sources_dir, t0)
    n = elut.sea_band_count
    inside = generate_heightmap._crop_inside(reg, fields.band.shape)
    sea = (fields.band < n) & ~fields.polar & inside
    counts = np.bincount(fields.band[sea].astype(np.int64), minlength=n)[:n]
    log("globe sea bands (crop, de-inked): " + ", ".join(
        f"{k}:{100 * c / max(1, counts.sum()):.1f}%" for k, c in enumerate(counts)), t0)
    rgb = sources.load_source_image(generate_heightmap.TERRAQUEOUS, sources_dir=sources_dir)
    letter = sea_lettering(rgb)
    log(f"sea lettering masked: {100 * (letter & sea).sum() / max(1, sea.sum()):.2f}% of globe sea", t0)
    level = native_levels(fields.band, fields.polar, n, letter)
    log(f"native level field {level.shape[1]}x{level.shape[0]} (mode {MODE_PX} px, specks < {MIN_SPECK_PX} px, "
        f"sigma {DEPTH_SIGMA})", t0)
    canvas = ingest.reproject_plane(reg, fit, level, CANVAS_W, CANVAS_H, block_rows=BLOCK_ROWS, order=1)
    layer = encode(canvas)
    log(f"canvas layer {CANVAS_W}x{CANVAS_H}: min {layer.min()} max {layer.max()}", t0)
    return layer, {"reg": reg, "fit": fit, "rgb": rgb}


def read_layer(path: Path = OUT_PATH) -> np.ndarray:
    with Image.open(path) as im:
        if im.mode != "L":
            raise SystemExit(f"{path}: mode {im.mode}, expected 8-bit grey (L)")
        return np.asarray(im).copy()


def write_layer(path: Path, layer: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(layer, mode="L").save(path, optimize=True)


# ---------------------------------------------------------------------------
# Renders (gitignored scratchpad/)
# ---------------------------------------------------------------------------

def _coast(land: np.ndarray) -> np.ndarray:
    return ndimage.binary_dilation(land) ^ ndimage.binary_erosion(land)


def write_renders(layer: np.ndarray, ctx: dict) -> None:
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    land = raster.read_mask_png(MASK_PATH)
    lake = raster.read_mask_png(LAKE_PATH)
    water = ~land

    # Levels, quarter resolution, our coast red, the compare crops boxed.
    q = 4
    lv = layer.astype(np.float32)[::q, ::q] / LEVEL_SCALE
    pal = np.array(LEVEL_RENDER_RGB, dtype=np.float32)
    xs = np.arange(len(LEVEL_RENDER_RGB), dtype=np.float32)
    img = np.stack([np.interp(lv, xs, pal[:, c]) for c in range(3)], axis=2)
    lq = land[::q, ::q]
    img[lq] = LAND_RENDER_RGB
    img = np.clip(np.rint(img), 0, 255).astype(np.uint8)
    edge = np.asarray(Image.fromarray(_coast(land).astype(np.uint8) * 255).resize(
        (CANVAS_W // q, CANVAS_H // q), Image.BOX)) > 40
    img[edge] = RED
    im = Image.fromarray(img)
    try:
        import generate_sea_surface_textures as sst
        draw = ImageDraw.Draw(im)
        for name, (x0, y0, x1, y1) in sst.PREVIEW_CROPS.items():
            draw.rectangle((x0 // q, y0 // q, x1 // q, y1 // q), outline=(255, 255, 255), width=2)
            draw.text((x0 // q + 4, y0 // q + 4), name, fill=(255, 255, 255))
    except (ImportError, AttributeError) as e:  # boxes are a convenience only
        log(f"crop boxes skipped ({e})")
    path = SCRATCH_DIR / "sea_depth_levels.png"
    im.save(path)
    log(f"render: {path}")

    # The globe's own colours carried to the 4096x1808 texture grid, masked to our sea.
    reg, fit = ctx["reg"], ctx["fit"]
    rgb = ctx["rgb"]
    tw, th = CANVAS_W // 2, CANVAS_H // 2
    out = np.empty((th, tw, 3), dtype=np.uint8)
    planes = [rgb[:, :, c].astype(np.float32) for c in range(3)]
    for y0 in range(0, th, BLOCK_ROWS):
        y1 = min(th, y0 + BLOCK_ROWS)
        sx, sy = ingest.clamped_source_coords(reg, fit, np.arange(y0, y1), tw, th)
        for c in range(3):
            out[y0:y1, :, c] = np.clip(np.rint(reproject.resample(planes[c], sx, sy, order=1)), 0, 255)
    sea_t = (water & ~lake)[::2, ::2]
    out[~sea_t] = (70, 70, 70)
    path = SCRATCH_DIR / "sea_depth_globe.png"
    Image.fromarray(out).save(path)
    log(f"render: {path}")


# ---------------------------------------------------------------------------
# Self-test
# ---------------------------------------------------------------------------

def selftest() -> int:
    t0 = time.time()
    elut = schema.load_elevation_lut(generate_heightmap.LUT_PATH)
    n = elut.sea_band_count
    sw = [np.array(b.rgb, dtype=np.uint8) for b in elut.bands]
    h, w = 150, 200
    img = np.empty((h, w, 3), dtype=np.uint8)
    img[:, :100] = sw[1]           # deep west (-7000..-5000)
    img[:, 100:160] = sw[5]        # shelf east (-200..0)
    img[:, 160:] = sw[8]           # land
    img[30:34, 40:44] = sw[3]      # a 4x4 speck of mid depth in the deep sea (mode filter)
    img[8:20, 60:72] = sw[3]       # a 12x12 speck: outlives the mode filter, not the area opening
    img[124:136, 56:68] = sw[5]    # an islet's shelf ...
    img[128:132, 60:64] = sw[8]    # ... around globe land: kept
    img[80:82, 10:90] = (96, 8, 5)  # a 2-px lettering stroke (the map's dark red)
    # a navy sea name's anti-aliased edge: 25% ink over the deep swatch classifies as a
    # mid band and is no ink to the heightmap; only the blue test catches it
    navy = np.array((30, 50, 100), dtype=np.float32)
    img[50:56, 20:80] = np.rint(0.75 * sw[1] + 0.25 * navy).astype(np.uint8)

    def run():
        f = ingest.classify_source(img, elut, denoise_size=3, majority=3)
        return f, native_levels(f.band, f.polar, n, sea_lettering(img))

    f, level = run()
    _, level2 = run()
    assert f.band is not None and f.band.shape == (h, w), "SourceFields.band missing or misshaped"
    assert level.dtype == np.float32 and level.shape == (h, w), f"level {level.dtype} {level.shape}"
    assert level.tobytes() == level2.tobytes(), "native level not deterministic"
    assert int(f.band[81, 50]) == 1, f"stroke not inpainted: band {int(f.band[81, 50])}"
    assert abs(float(level[32, 42]) - 1.0) < 1e-4, f"speck survived the mode filter: level {level[32, 42]:.3f}"
    assert abs(float(level[14, 66]) - 1.0) < 1e-4, f"speck survived the area opening: level {level[14, 66]:.3f}"
    assert int(mode_filter(f.band, n, MODE_PX)[14, 66]) == 3, "area-opening test is vacuous: the mode filter took it"
    sharp = native_levels(f.band, f.polar, n, sea_lettering(img), sigma=0)
    assert float(sharp[130, 58]) == 5.0, f"islet shelf dropped: band {sharp[130, 58]:.0f}"
    assert abs(float(level[81, 50]) - 1.0) < 1e-4, f"stroke left a mark: level {level[81, 50]:.3f}"
    assert int(f.band[52, 50]) != 1, "navy edge test is vacuous: it classified as the deep band"
    assert abs(float(level[52, 50]) - 1.0) < 1e-4, f"navy lettering left a bank: level {level[52, 50]:.3f}"
    row = level[60, 60:140]
    assert (np.diff(row) >= -1e-5).all(), "level not monotone across the deep -> shelf edge"
    assert row[0] < 1.01 and row[-1] > 4.99, f"edge ends {row[0]:.2f} .. {row[-1]:.2f}"
    assert abs(float(level[60, 190]) - 5.0) < 1e-4, "globe land not filled from the nearest sea band"
    u8 = encode(level)
    assert u8.dtype == np.uint8 and int(u8.min()) == 50 and int(u8.max()) == 250
    # ties go to the deeper band
    tie = np.zeros((1, 2), dtype=np.int16)
    tie[0, 1] = 3
    assert int(mode_filter(tie, n, 3)[0, 0]) == 0, "mode tie did not go to the deeper band"
    log("selftest ok", t0)
    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true", help="rebuild in memory and compare decoded pixels with disk")
    p.add_argument("--render", action="store_true", help="also write scratchpad/sea_depth_{levels,globe}.png")
    p.add_argument("--selftest", action="store_true", help="synthetic swatch image, no sources")
    p.add_argument("--sources-dir", type=Path, default=sources.SOURCES_DIR,
                   help="the sources/ folder to read the globe from (default: this checkout's)")
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()

    t0 = time.time()
    layer, ctx = build(args.sources_dir, t0)
    if args.check:
        if not OUT_PATH.exists():
            print(f"{OUT_PATH.relative_to(TOOLS_DIR.parent)}: missing")
            print("run: python mapgen/generate_sea_depth.py")
            return 1
        disk = read_layer(OUT_PATH)
        if disk.shape != layer.shape or not np.array_equal(disk, layer):
            diff = "shape " + str(disk.shape) if disk.shape != layer.shape else f"{int((disk != layer).sum()):,} px differ"
            print(f"{OUT_PATH.relative_to(TOOLS_DIR.parent)}: stale ({diff})")
            print("run: python mapgen/generate_sea_depth.py")
            return 1
        log("sea depth layer current", t0)
        return 0
    write_layer(OUT_PATH, layer)
    log(f"wrote {OUT_PATH.relative_to(TOOLS_DIR.parent)} ({OUT_PATH.stat().st_size:,} bytes)", t0)
    if args.render:
        write_renders(layer, ctx)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
