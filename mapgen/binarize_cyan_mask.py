"""Binarize a cyan-marked coastline mask into pure black/white.

Input-preprocessing utility, not part of the game: reads and (by default)
overwrites the committed coastline fill ``mapgen/config/coastline_fill.png``.
Any cyan (0, 255, 255) pixel becomes black, black stays black, and every other
pixel becomes white.

The documented coastline workflow is: export ``land_sea_mask.xcf`` (in
``sources/oldworld-first/``) to ``mapgen/config/coastline_fill.png`` -> this
script -> ``generate_coastline_mask.py --from-fill``. The fill left ``sources/``
on 2026-11-28 (Chris): it is a hand-authored input now, no longer in the
SHA-256 manifest, and Claude may edit it.

The export must be a flat PNG: land opaque, sea black, coast trace cyan. Alpha 0
is never paint (``worldgen.raster.rgb_zero_transparent``), so a transparent pixel
reads as black and would silently become sea; an export whose land was
transparent binarized to an all-black mask on 2026-11-25. The script therefore
refuses an input with any alpha-0 pixel and a result with no land or no sea, and
writes nothing in either case (:func:`refusal`).

Usage (from the repo root, with mapgen/.venv active):
    python mapgen/binarize_cyan_mask.py                       # overwrite the resolved land_sea_mask.png
    python mapgen/binarize_cyan_mask.py --src A.png --out B.png
    python mapgen/binarize_cyan_mask.py --selftest            # synthetic, needs no source
"""
import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

from worldgen.raster import read_rgb_png  # noqa: E402
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SRC = ROOT / "mapgen" / "config" / "coastline_fill.png"

CYAN = (0, 255, 255)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)


def binarize(a: np.ndarray) -> np.ndarray:
    """Cyan -> black, then everything non-black -> white."""
    out = a.copy()
    cyan_mask = (a[:, :, 0] == CYAN[0]) & (a[:, :, 1] == CYAN[1]) & (a[:, :, 2] == CYAN[2])
    out[cyan_mask] = BLACK
    black_mask = (out[:, :, 0] == 0) & (out[:, :, 1] == 0) & (out[:, :, 2] == 0)
    out[~black_mask] = WHITE
    out[black_mask] = BLACK
    return out


def transparent_pixels(path) -> int:
    """Number of alpha-0 pixels in the image at ``path`` (0 when it has no alpha)."""
    with Image.open(path) as im:
        if "A" not in im.getbands() and "transparency" not in im.info:
            return 0
        return int((np.asarray(im.convert("RGBA"))[:, :, 3] == 0).sum())


def land_pixels(result: np.ndarray) -> int:
    """White (land) pixels of a binarized mask."""
    return int((result[:, :, 0] == 255).sum())


def refusal(transparent: int, result: np.ndarray) -> str | None:
    """Why this mask must not be written, or ``None`` when it is usable.

    ``transparent`` is the input's alpha-0 pixel count, ``result`` the binarized
    array. Any transparent pixel is refused: it would be read as sea, never as
    the land it most likely is. A result that is all sea or all land is refused
    whatever the cause (a hidden layer flattened onto black, the wrong file)."""
    if transparent:
        return (f"{transparent:,} px are transparent (alpha 0) and would be read as sea; "
                "export the fill as a flat PNG with the land opaque (mapgen/MAP_RUNBOOK.md)")
    land = land_pixels(result)
    total = result.shape[0] * result.shape[1]
    if land == 0:
        return f"the binarized mask is all sea (0 of {total:,} px white)"
    if land == total:
        return f"the binarized mask is all land ({total:,} of {total:,} px white)"
    return None


def selftest() -> None:
    """The colour rule and the refusals, on synthetic images in a temp dir."""
    a = np.zeros((4, 6, 3), np.uint8)                 # sea
    a[1:3, 1:5] = WHITE                               # land
    a[1, 1] = CYAN                                    # coast trace on the land's edge
    a[2, 4] = (120, 130, 140)                         # any other colour is land
    good = binarize(a)
    assert land_pixels(good) == 7, land_pixels(good)  # 8 land px minus the cyan one
    assert tuple(good[1, 1]) == BLACK and tuple(good[2, 4]) == WHITE and tuple(good[0, 0]) == BLACK
    assert np.array_equal(binarize(good), good), "binarize is not idempotent"
    assert refusal(0, good) is None
    assert "transparent" in refusal(3, good)
    assert "all sea" in refusal(0, binarize(np.zeros((4, 6, 3), np.uint8)))
    assert "all land" in refusal(0, binarize(np.full((4, 6, 3), 255, np.uint8)))

    with tempfile.TemporaryDirectory() as td:
        flat, clear, out = Path(td) / "flat.png", Path(td) / "clear.png", Path(td) / "out.png"
        Image.fromarray(a, "RGB").save(flat)
        # the 2026-11-25 export: sea opaque black, coast cyan, the land left transparent
        rgba = np.zeros((4, 6, 4), np.uint8)
        rgba[:, :, 3] = 255
        rgba[1:3, 1:5, 3] = 0
        rgba[1, 1] = (*CYAN, 255)
        Image.fromarray(rgba, "RGBA").save(clear)
        assert transparent_pixels(flat) == 0
        assert transparent_pixels(clear) == 7, transparent_pixels(clear)
        try:
            main(["--src", str(clear), "--out", str(out)])
        except SystemExit as e:
            assert "transparent" in str(e) and "nothing written" in str(e), e
        else:
            raise AssertionError("a transparent-land export was not refused")
        assert not out.exists(), "a refused mask was written"
        main(["--src", str(flat), "--out", str(out)])
        assert np.array_equal(read_rgb_png(out), good), "the written mask is not the binarized array"
    print("binarize_cyan_mask selftest ok")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Replace cyan with black, then non-black with white.")
    ap.add_argument("--src", type=Path, default=DEFAULT_SRC, help="mask PNG to read")
    ap.add_argument("--out", type=Path, default=None, help="PNG to write (default: overwrite --src)")
    ap.add_argument("--selftest", action="store_true", help="synthetic images, needs no source")
    args = ap.parse_args(argv)
    if args.selftest:
        selftest()
        return
    out_path = args.out or args.src

    result = binarize(read_rgb_png(args.src))
    why = refusal(transparent_pixels(args.src), result)
    if why:
        raise SystemExit(f"{args.src}: {why}; nothing written")
    Image.fromarray(result, "RGB").save(out_path)
    land = land_pixels(result)
    print(f"wrote {out_path} ({land:,} land px, {land / (result.shape[0] * result.shape[1]):.1%})")


if __name__ == "__main__":
    main()
