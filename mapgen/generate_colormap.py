#!/usr/bin/env python3
"""Close-zoom terrain tint ``gfx/map/textures/colormap.dds`` from our material layer (board #6618).

Vanilla's ``colormap.dds`` is a world-sized colour picture of the real Earth (tan over
the Sahara, white over Greenland) that tints the ground at close zoom and bleeds
through the partial zoom transition. ``pdxterrain.shader:355-356`` samples it at
``(MapCoords.x, 1 - MapCoords.y)``, the same whole-map normalised UV as the flatmap,
and blends it over the detail diffuse with ``SoftLight(Diffuse, ColorMap, 1 -
DetailMaterial.r)`` (``clausewitz/gfx/FX/cw/utility.fxh:121-136``; 0.5 is neutral).
Meshes, decals and borders read it too; trees use the separate ``colormap_tree.dds``.

This generator rebuilds it from the mod's own terrain material layer, the two TGAs
``gfx/map/terrain/detail_index.tga`` / ``detail_intensity.tga`` (#6617's
``generate_terrain_masks.py``, rebuilt from the committed masks by ``--from-masks``), so
tint and ground always agree and neither carries Earth:

1. per pixel, ``tint = sum_k intensity_k / 255 * TINT[index_k]`` over the three slots
   (256-row blocks, float32);
2. a Gaussian blur of ``TINT_BLUR_PX`` canvas px, ``mode="nearest"``. The map wraps
   in x (``should_wrap_x = yes`` in ``map_data/heightmap.heightmap``) but this blur
   does not: the west/east join measured clean on 2026-12-15 (#14013), so it is left
   as it is;
3. a Pillow bicubic stretch from the 8192x3616 canvas to vanilla's 8192x4096 (the
   texture covers the whole map by UV, north at row 0, so the 4096 rows are the 3616
   canvas rows stretched);
4. a seeded fine grain (``numpy.random.Generator(PCG64(SEED))``, ``GRAIN_LEVELS``) as
   the BC1 dither;
5. DXT1 with 14 mips through ``worldgen/dds.py`` (vanilla's header form; mips are 2x2
   box means of the stored values, matching a sampler that declares no sRGB flag,
   ``terrain.fxh:91-99``): 22,369,768 bytes, as vanilla.

``TINT`` is in vanilla's own stored bytes, so the output is in vanilla's encoding
whatever the sampler does. Measured once (2026-11-28, Victoria 3 1.15.1, scratch
script not kept in the repo): the mean of vanilla's ``colormap.dds`` level 0,
box-resized to 8192x3616, over the pixels whose first slot in vanilla's
``detail_index.tga`` is that material at weight >= 150 in ``detail_intensity.tga``,
land and sea together, full resolution. A material with fewer than 2,000 such pixels
takes the pooled mean of its family: ``grasslands_08`` (1,307 px) takes the six
grasslands (1,383,139 px) and ``rocks_01`` (354 px) the four granite cliffs
(299,497 px). Every other material had 5,445 px or more.

``TINT_OPACITY`` (preview only) is ``1 - mean(red)/255`` of each material's vanilla
``*_properties.dds`` level 0, the ``DetailMaterial.r`` the shader blends with:
cliffs and rocks take almost none of the tint, grass, snow and woodland most of it.
The ``--render`` "approximation" panel uses it with ``generate_terrain_masks.MAT_RGB``
(mean diffuse per material), all in stored 0..1 values: a rough look, not the game.

Deterministic: the only randomness is the seeded grain.

Usage::

    python mapgen/generate_colormap.py              # write gfx/map/textures/colormap.dds
    python mapgen/generate_colormap.py --render     # also scratchpad/colormap_preview{,_oldworld}.png
    python mapgen/generate_colormap.py --check      # regenerate in memory, byte-compare with disk
    python mapgen/generate_colormap.py --selftest   # synthetic layers, needs no files
    python mapgen/generate_colormap.py --terrain-dir DIR   # read the two TGAs from DIR instead

Stale with the TGAs: any change to the masks (and so the TGAs) makes ``--check`` fail
until this script is re-run, rendered and the preview accepted again. It follows
``generate_terrain_masks.py`` in the regeneration pipeline (``.claude/rules/testing.md``).
"""
from __future__ import annotations

import argparse
import struct
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))

from generate_terrain_masks import MAT_RGB, MATERIALS, OLDWORLD_CROP  # noqa: E402
from worldgen import dds, raster  # noqa: E402

Image.MAX_IMAGE_PIXELS = None

TOOLS_DIR = Path(__file__).resolve().parent
REPO_DIR = TOOLS_DIR.parent
SCRATCH_DIR = REPO_DIR / "scratchpad"
TERRAIN_DIR = REPO_DIR / "gfx" / "map" / "terrain"
INDEX_TGA = "detail_index.tga"
INTENSITY_TGA = "detail_intensity.tga"
MASK_PATH = TOOLS_DIR / "derived" / "land_sea_mask.png"
OUT_PATH = REPO_DIR / "gfx" / "map" / "textures" / "colormap.dds"

CANVAS_W, CANVAS_H = 8192, 3616
OUT_W, OUT_H = 8192, 4096
MIP_COUNT = 14
EXPECTED_BYTES = 22_369_768          # vanilla colormap.dds
TGA_BYTES = 118_489_132              # 8192x3616 32-bit TGA, header + footer
BLOCK = 256

SEED = 6618
TINT_BLUR_PX = 12.0                  # Gaussian sigma, canvas px
GRAIN_LEVELS = 1.5                   # +/- levels of fine grain (std GRAIN_LEVELS / 2), the BC1 dither

#: Stored-byte RGB per material, measured from vanilla (method in the module docstring).
TINT = {
    "desert_01": (112, 97, 71),
    "desert_03": (118, 99, 72),
    "desert_04": (116, 97, 71),
    "desert_05": (104, 90, 65),
    "desert_06": (106, 88, 63),
    "beach_01": (98, 95, 71),
    "beach_02": (97, 94, 71),
    "beach_03": (96, 93, 70),
    "marchlands_01": (72, 75, 58),
    "marchlands_02": (74, 76, 55),
    "marchlands_03": (72, 75, 56),
    "marchlands_04": (73, 75, 58),
    "cliff_granite_01": (102, 99, 78),
    "cliff_granite_02": (96, 94, 73),
    "cliff_granite_06": (95, 92, 71),
    "cliff_granite_07": (85, 83, 64),
    "cliff_limestone_02": (97, 91, 67),
    "cliff_limestone_03": (97, 93, 71),
    "cliff_sandstone_03": (110, 93, 65),
    "cliff_sandstone_04": (100, 85, 60),
    "cliff_sandstone_05": (101, 87, 63),
    "snow": (125, 126, 122),
    "grasslands_01": (87, 87, 65),
    "grasslands_02": (77, 78, 59),
    "grasslands_05": (83, 81, 59),
    "grasslands_06": (79, 80, 60),
    "grasslands_07": (78, 79, 60),
    "grasslands_08": (79, 80, 59),       # family fallback (grasslands)
    "permafrost_01": (81, 81, 60),
    "permafrost_03": (74, 76, 57),
    "woodlands_01": (72, 75, 59),
    "woodlands_02": (71, 74, 57),
    "woodlands_03": (72, 75, 58),
    "rocks_01": (94, 92, 71),            # family fallback (granite cliffs)
    "savanna_01": (92, 77, 51),
    "savanna_03": (107, 83, 55),
}

#: Preview only: 1 - mean red of the material's vanilla ``*_properties.dds`` / 255
#: (``snow`` -> ``terrain_snow``, savanna -> the permafrost files it draws with).
TINT_OPACITY = {
    "desert_01": 0.19, "desert_03": 0.19, "desert_04": 0.19, "desert_05": 0.09, "desert_06": 0.09,
    "beach_01": 0.21, "beach_02": 0.21, "beach_03": 0.20,
    "marchlands_01": 0.83, "marchlands_02": 0.15, "marchlands_03": 0.41, "marchlands_04": 0.87,
    "cliff_granite_01": 0.00, "cliff_granite_02": 0.00, "cliff_granite_06": 0.14, "cliff_granite_07": 0.13,
    "cliff_limestone_02": 0.00, "cliff_limestone_03": 0.12,
    "cliff_sandstone_03": 0.06, "cliff_sandstone_04": 0.04, "cliff_sandstone_05": 0.13,
    "snow": 1.00,
    "grasslands_01": 1.00, "grasslands_02": 0.98, "grasslands_05": 1.00, "grasslands_06": 0.21,
    "grasslands_07": 1.00, "grasslands_08": 0.29,
    "permafrost_01": 1.00, "permafrost_03": 1.00,
    "woodlands_01": 0.96, "woodlands_02": 0.75, "woodlands_03": 0.18,
    "rocks_01": 0.00, "savanna_01": 1.00, "savanna_03": 1.00,
}

assert list(TINT) == MATERIALS and list(TINT_OPACITY) == MATERIALS


def log(msg: str, t0: float | None = None) -> None:
    stamp = f" [{time.time() - t0:5.1f}s]" if t0 is not None else ""
    print(msg + stamp, flush=True)


def _lut(table: dict) -> np.ndarray:
    """(256, c) float32 lookup by material index; row 255 (unused slot) is zero."""
    rows = np.asarray([table[m] for m in MATERIALS], dtype=np.float32)
    lut = np.zeros((256,) + rows.shape[1:], np.float32)
    lut[: len(MATERIALS)] = rows
    return lut


# --------------------------------------------------------------------------- inputs

def read_tga(path: Path) -> np.ndarray:
    """The RGB planes of one terrain TGA as (H, W, 3) uint8, with the guards of #6618."""
    if not path.exists():
        raise SystemExit(f"{path}: missing; run `python mapgen/generate_terrain_masks.py --from-masks` (#6617)")
    size = path.stat().st_size
    if size != TGA_BYTES:
        hint = " (a Git LFS pointer or a truncated file?)" if size < 1024 else ""
        raise SystemExit(f"{path}: {size:,} bytes, expected {TGA_BYTES:,}{hint}")
    # No alpha handling: detail_intensity.tga has alpha 0 over real data, so it must
    # not go through raster.read_rgb_png (which zeroes RGB under alpha 0).
    a = np.asarray(Image.open(path))[..., :3]
    if a.shape != (CANVAS_H, CANVAS_W, 3):
        raise SystemExit(f"{path}: expected {CANVAS_W}x{CANVAS_H}, got {a.shape[1]}x{a.shape[0]}")
    return a


def validate_layer(idx: np.ndarray, wts: np.ndarray) -> None:
    """Hard errors: an index outside 0-35 and 255, weights not summing to 255, weight on an unused slot."""
    n = len(MATERIALS)
    bad = ~((idx < n) | (idx == 255))
    if bad.any():
        vals = sorted(set(np.unique(idx[bad]).tolist()))
        raise SystemExit(f"detail_index: {int(bad.sum()):,} slots hold an index outside 0-{n - 1} and 255: {vals[:10]}")
    total = wts.astype(np.uint16).sum(axis=-1)
    if (total != 255).any():
        raise SystemExit(f"detail_intensity: {int((total != 255).sum()):,} pixels whose weights do not sum to 255")
    if ((idx == 255) & (wts > 0)).any():
        raise SystemExit("detail_intensity: weight on a slot whose index is 255 (unused)")


# --------------------------------------------------------------------------- build

def compose(idx: np.ndarray, wts: np.ndarray, table: dict) -> np.ndarray:
    """``sum_k wts_k / 255 * table[idx_k]`` per pixel, in BLOCK-row blocks, float32."""
    lut = _lut(table)
    h, w = idx.shape[:2]
    out = np.empty((h, w) + lut.shape[1:], np.float32)
    for r0 in range(0, h, BLOCK):
        r1 = min(h, r0 + BLOCK)
        i = idx[r0:r1]
        f = wts[r0:r1].astype(np.float32) * np.float32(1 / 255)
        acc = np.zeros((r1 - r0, w) + lut.shape[1:], np.float32)
        for k in range(3):
            fk = f[..., k] if lut.ndim == 1 else f[..., k, None]
            acc += fk * lut[i[..., k]]
        out[r0:r1] = acc
    return out


def blur(tint: np.ndarray, sigma: float = TINT_BLUR_PX) -> np.ndarray:
    out = np.empty_like(tint)
    for c in range(tint.shape[2]):
        ndimage.gaussian_filter(tint[..., c], sigma, output=out[..., c], mode="nearest")
    return out


def stretch(a: np.ndarray, w: int, h: int) -> np.ndarray:
    """Per-channel Pillow bicubic resize of a float (H, W, 3) array."""
    return np.stack([np.asarray(Image.fromarray(np.ascontiguousarray(a[..., c]), "F").resize((w, h), Image.BICUBIC))
                     for c in range(a.shape[2])], axis=-1)


def level0(idx: np.ndarray, wts: np.ndarray, out_w: int, out_h: int,
           sigma: float = TINT_BLUR_PX) -> tuple[np.ndarray, np.ndarray]:
    """(texture level 0 as float32 in stored levels, the blurred canvas tint)."""
    tint = blur(compose(idx, wts, TINT), sigma)
    big = stretch(tint, out_w, out_h)
    rng = np.random.Generator(np.random.PCG64(SEED))
    for c in range(3):
        big[..., c] += rng.standard_normal((out_h, out_w), dtype=np.float32) * np.float32(GRAIN_LEVELS / 2)
    np.clip(big, 0.0, 255.0, out=big)
    return big, tint


def build(idx: np.ndarray, wts: np.ndarray, out_w: int = OUT_W, out_h: int = OUT_H,
          mips: int = MIP_COUNT, sigma: float = TINT_BLUR_PX) -> tuple[bytes, np.ndarray]:
    validate_layer(idx, wts)
    lv0, tint = level0(idx, wts, out_w, out_h, sigma)
    data = dds.build_bc(lv0, fourcc="DXT1", mips=mips)
    return data, tint


# --------------------------------------------------------------------------- preview

def approximation(idx: np.ndarray, wts: np.ndarray, tint: np.ndarray) -> np.ndarray:
    """Rough ground look: ``lerp(base, SoftLight(base, tint), opacity)`` in stored 0..1 values."""
    base = compose(idx, wts, MAT_RGB) * np.float32(1 / 255)
    op = compose(idx, wts, TINT_OPACITY)[..., None]
    t = tint * np.float32(1 / 255)
    soft = (1 - 2 * t) * base * base + 2 * base * t
    return np.clip(np.rint((base + (soft - base) * op) * 255), 0, 255).astype(np.uint8)


def _label(im: Image.Image, text: str) -> Image.Image:
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 8 + 6 * len(text), 16), fill=(0, 0, 0))
    d.text((4, 3), text, fill=(255, 255, 255))
    return im


def _coast(land: np.ndarray, size: tuple[int, int] | None, box=None) -> np.ndarray:
    m = land if box is None else land[box[1]:box[3], box[0]:box[2]]
    edge = ndimage.binary_dilation(m) ^ ndimage.binary_erosion(m)
    if size is None:
        return edge
    return np.asarray(Image.fromarray(edge.astype(np.uint8) * 255).resize(size, Image.BOX)) > 40


def write_previews(idx: np.ndarray, wts: np.ndarray, tint: np.ndarray, t0: float) -> None:
    land = raster.read_mask_png(MASK_PATH)
    tint8 = np.clip(np.rint(tint), 0, 255).astype(np.uint8)
    look = approximation(idx, wts, tint)
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

    size = (2048, 904)
    coast = _coast(land, size)
    a = np.asarray(Image.fromarray(tint8).resize(size, Image.LANCZOS)).copy()
    a[coast] = (200, 40, 40)
    b = np.asarray(Image.fromarray(look).resize(size, Image.LANCZOS))
    sheet = Image.new("RGB", (size[0], size[1] * 2))
    sheet.paste(_label(Image.fromarray(a), f"colormap tint (stored bytes), blur {TINT_BLUR_PX:g} px, our coast red"), (0, 0))
    sheet.paste(_label(Image.fromarray(b), "approximation: SoftLight(material mean diffuse, tint) at 1 - properties.r"),
                (0, size[1]))
    p1 = SCRATCH_DIR / "colormap_preview.png"
    sheet.save(p1)
    log(f"preview: {p1}", t0)

    x0, y0, x1, y1 = OLDWORLD_CROP
    ca = tint8[y0:y1, x0:x1].copy()
    ca[_coast(land, None, OLDWORLD_CROP)] = (200, 40, 40)
    cb = look[y0:y1, x0:x1]
    crop = Image.new("RGB", (2 * (x1 - x0), y1 - y0))
    crop.paste(_label(Image.fromarray(ca), "tint, full resolution"), (0, 0))
    crop.paste(_label(Image.fromarray(cb), "approximation"), (x1 - x0, 0))
    p2 = SCRATCH_DIR / "colormap_preview_oldworld.png"
    crop.save(p2)
    log(f"preview: {p2}", t0)


# --------------------------------------------------------------------------- selftest + main

def selftest() -> int:
    t0 = time.time()
    h, w, oh = 28, 64, 32
    sd = GRAIN_LEVELS / 2

    def layer(slots):
        idx = np.full((h, w, 3), 255, np.uint8)
        wts = np.zeros((h, w, 3), np.uint8)
        for k, (m, wt) in enumerate(slots):
            idx[..., k], wts[..., k] = m, wt
        return idx, wts

    # a uniform one-material layer gives its TINT within the grain
    m = MATERIALS.index("desert_03")
    idx, wts = layer([(m, 255)])
    lv0, tint = level0(idx, wts, w, oh, 4.0)
    want = np.asarray(TINT["desert_03"], np.float32)
    assert np.abs(tint - want).max() < 1e-3, "compose of one material is not its TINT"
    assert np.abs(lv0 - want).max() < 6 * sd and np.abs(lv0.mean((0, 1)) - want).max() < 0.5, lv0.mean((0, 1))

    # a 50/50 two-material layer gives the mean
    a, b = MATERIALS.index("snow"), MATERIALS.index("woodlands_03")
    idx, wts = layer([(a, 128), (b, 127)])
    _, tint = level0(idx, wts, w, oh, 4.0)
    mid = (np.asarray(TINT["snow"], np.float32) * 128 + np.asarray(TINT["woodlands_03"], np.float32) * 127) / 255
    assert np.abs(tint - mid).max() < 1e-3, "two-material compose is not the weighted mean"

    # container invariants on a 64x32 texture
    idx, wts = layer([(m, 200), (b, 55)])
    data, _ = build(idx, wts, w, oh, mips=7, sigma=4.0)
    hdr = struct.unpack_from("<31I", data, 4)
    assert data[:4] == b"DDS " and hdr[0] == 124 and hdr[2] == oh and hdr[3] == w, hdr[:4]
    assert hdr[1] == dds.DDSD_FLAGS_BC and hdr[6] == 7 and data[84:88] == b"DXT1", (hex(hdr[1]), hdr[6])
    assert hdr[26] == dds.DDS_CAPS_CHAIN, hex(hdr[26])
    assert len(data) == 128 + sum(dds.bc_level_bytes(lw, lh, "DXT1") for lw, lh in dds.mip_dims(w, oh, 7))
    levels = dds.read_levels(data)
    assert len(levels) == 7 and levels[0].shape[:2] == (oh, w)
    want = (np.asarray(TINT["desert_03"], np.float32) * 200 + np.asarray(TINT["woodlands_03"], np.float32) * 55) / 255
    # Pillow's BC1 encoder snaps a near-flat block to its 565 endpoints: up to ~3 levels off in blue
    assert np.abs(levels[0][..., :3].astype(np.float32).mean((0, 1)) - want).max() < 4.0, "decoded level 0 drifted"
    # the real file size, from the same arithmetic
    assert 128 + sum(dds.bc_level_bytes(lw, lh, "DXT1") for lw, lh in dds.mip_dims(OUT_W, OUT_H, MIP_COUNT)) == EXPECTED_BYTES

    # guards
    bad_i, bad_w = idx.copy(), wts.copy()
    bad_i[0, 0, 0] = 40
    for i_, w_, what in ((bad_i, wts, "index 40"), (idx, bad_w * 0, "weights summing to 0")):
        try:
            validate_layer(i_, w_)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"validate_layer accepted {what}")

    # determinism
    assert build(idx, wts, w, oh, mips=7, sigma=4.0)[0] == data, "two runs differ"
    log("selftest ok", t0)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--render", action="store_true", help="also write the gitignored preview PNGs")
    p.add_argument("--check", action="store_true", help="regenerate in memory and byte-compare with disk")
    p.add_argument("--selftest", action="store_true", help="synthetic layers, needs no files")
    p.add_argument("--terrain-dir", type=Path, default=TERRAIN_DIR, help="folder holding the two detail TGAs")
    args = p.parse_args(argv)
    if args.selftest:
        return selftest()

    t0 = time.time()
    idx = read_tga(args.terrain_dir / INDEX_TGA)
    wts = read_tga(args.terrain_dir / INTENSITY_TGA)
    log(f"read {INDEX_TGA}, {INTENSITY_TGA} from {args.terrain_dir}", t0)
    data, tint = build(idx, wts)
    if len(data) != EXPECTED_BYTES:
        raise SystemExit(f"colormap.dds: {len(data):,} bytes, expected {EXPECTED_BYTES:,}")
    log(f"built colormap.dds ({len(data):,} bytes)", t0)

    if args.check:
        if not OUT_PATH.exists():
            print(f"{OUT_PATH.relative_to(REPO_DIR)}: missing")
        elif OUT_PATH.read_bytes() != data:
            print(f"{OUT_PATH.relative_to(REPO_DIR)}: stale (differs from a fresh generation)")
        else:
            log("colormap.dds current", t0)
            return 0
        print("run: python mapgen/generate_colormap.py")
        return 1

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_bytes(data)
    log(f"wrote {OUT_PATH.relative_to(REPO_DIR)}", t0)
    if args.render:
        write_previews(idx, wts, tint, t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
