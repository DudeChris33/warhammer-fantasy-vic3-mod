"""Dev-only: write a cleaned copy of the Terraqueous canvas, cleaned in the globe's own pixels.

The canvas (`terraqueous_globe_reprojected.png`) is the order-1 reprojection of the native globe
(`terraqueous_globe.jpg`, Natural Earth II) onto the Miller frame. Its apparent stretching is the
globe's paper hatch, JPEG noise and lettering enlarged 1.8-4.5x (and sheared toward the top
corners) by that projection change; no geography is misplaced. So this tool cleans the native
globe, where hatch, noise and line widths are uniform, and carries only the *change* to the canvas
through the committed fit (`ingest.clamped_source_coords`, order 1): canvas = original + resampled
(cleaned - original globe). Every pixel the cleaning does not touch stays byte-identical to the
original, and registration holds by construction.

The cleaning (Chris's rescope, 2026-10: edge-preserving, never a blur, steppes first):
  * a light bilateral smooth of the region gives the band colour per pixel;
  * only land pixels deep inside the two lowest land bands are touched (the whole 11x11
    neighbourhood is low-band), so foothills, mountains and band edges stay exactly as drawn;
  * those pixels are pulled `SNAP_PULL` of the way to their local majority band colour, which
    removes the paper hatch and speckle and keeps the natural shading;
  * rivers, coast and long slim dark lines (`build_keep`) are never touched.
`--fill-grid` additionally fills the lon/lat graticule (meridians every 10 deg, parallels every
15 deg) from the nearest clean pixel of the same kind; it is off by default until that look is
accepted. `--fill-text` removes land lettering (`build_ink`, `land_lettering`) inside Chris's word
areas (`WORDS_PATH`) by carrying the elevation bands across each word (`band_fill`), puts back the
water and ice it took with their drawn rims (`restore_areas`) and every river it took by following
Chris's trace (`fill_lettering`); `--preview` shows the detection. `--fill-text` needs
opencv-python-headless in the venv, by hand (the area restore inpaints water from water).

Band fill (Chris 2026-11-28: "carry the hypsometric band field across the word, then colour by band and
redraw band edges"; it replaced an NS inpaint that diffused colour across band edges into pale blotches
and smears): every known pixel takes its band from a blur that reads known pixels only (`band_labels`);
the drawing between a word's strokes counts when its band is common round the word and its colour near
that band's. One harmonic score per band is solved over the strokes, rivers and grid; each hidden pixel
takes its top band, and its distance to the edge with the runner-up. It is coloured from the local plain
colour of the two bands, the edge profile the drawing paints between that pair (`band_edge_profiles`:
on the plains a dark line some 10 lum below the lower band about 1-1.5 px inside it; higher edges a soft
step) and grain copied from the same band beside the word. Water is never carried as a band.

Exemplar fill (Chris 2026-11-28, "fix weak spots"; on by default, `TEXTURE_FILL`): flat band colour read as
pale blotches and hard-edged blobs wherever the drawing round a word is mottle or stripes (TROLL COUNTRY,
SHARPSTONE DESERT, ACIENT GIANT LAND, the Isle of Great Beasts), and no measure of the drawing round a
word told those from the clear-band words (NORSCA and SHARPSTONE score alike on edge density, run length
and small-patch share), so every word is filled by `texture_fill`: patches of the drawing itself, matched
on the colours round the hole and on the band field `band_fill` carried across it. Band edges still run
where the band field puts them, now drawn with the drawing's own edge lines and grain. A filled pixel is
pulled by `clean_low_bands` as much as the drawing round it is, and only where it passes the low-band test
itself. The drawing in a word far enough from every stroke is kept as drawn, so a fill meets the drawing
along the letters' outline, never along a straight side of a word area; a letter in a word area is taken
whole with its halo up to WORD_SPILL px past the area, a red one wider (its JPEG ringing) and on either side
of a water's edge (`restore_areas` puts the edge back).

Verify also reports (never fails on) the letter-like ink left on land in or near a word area: word-red or
near-black pieces off the river and coast traces, listed by size and tiled on
`qa_clean_canvas_leftovers_<tag>.png` beside the original (`leftover_ink`).

The trace (`load_trace`, Chris 2026-11-28: "follow that ... instead of having to re-trace") is the
`rivers` layer of full.ora (a 1 px pure-blue line) plus the navigable rivers of its `coasts` layer:
those are drawn as a water channel 4-7 px wide in the land fill, banked by two cyan coast lines, so
their trace is the centre line of the narrow water a closing of the land mask fills. Open sea coast is
never part of it. Both layers are canvas-native and pushed to globe px through the fit. Inside a filled
word each piece of trace is redrawn anti-aliased, in the width and colour of the original river where
it leaves the word; a river end on the word's rim with no trace through the word is left open, listed
and marked on `qa_clean_canvas_untraced_<tag>.png` (still to trace), unless it runs along water or ice:
then it is that area's rim, not a river.

Water and ice (Chris 2026-11-28: "restore rims", found from the image, never traced): lakes and the
polar ice are fills of no terrain colour (a sea band or the page of the elevation LUT) bounded by a
drawn dark rim. A word standing on one only interrupts it, so the shape under the letters is carried
across them from the drawing between and around the strokes (an area score made harmonic under the
strokes, rim pixels at one half), the fill is redone from the area's own pixels on its side of the
recovered edge and from the land on the other, and the rim is redrawn anti-aliased along that edge in
the width and colour of the rim where it leaves the word (`area_masks`, `restore_areas`). The layers are read unverified
(`sources.read_source_rgba`): this tool writes nothing the pipeline reads, and Chris re-exports the
.ora as he traces.

Regions: `steppes` (the Eastern Steppes / Kurgan Lands / Hung Lands / Great Eastern Steppes belt)
is the testing ground; `all` runs the whole globe band.

Not touched: the original canvas, the source manifest, anything committed under `sources/`. Output
and sheets are git-ignored (`sources/WIP/`, `scratchpad/`). Not part of the offline gate.
Supersedes `remove_map_text.py` and `snap_land_palette.py`, which are left as they are.

Usage (from the repo root):
    mapgen/.venv/Scripts/python.exe mapgen/clean_globe_canvas.py                    # steppes
    mapgen/.venv/Scripts/python.exe mapgen/clean_globe_canvas.py --pull 0.9         # stronger
    mapgen/.venv/Scripts/python.exe mapgen/clean_globe_canvas.py --preview          # class overlay only
    mapgen/.venv/Scripts/python.exe mapgen/clean_globe_canvas.py --fill-text --out scratchpad/clean_steppes_text.png --tag text
    mapgen/.venv/Scripts/python.exe mapgen/clean_globe_canvas.py --region all --fill-text --out scratchpad/clean_all.png --tag all
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from skimage.morphology import reconstruction, skeletonize
from skimage.restoration import denoise_bilateral

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mapgen"))
from worldgen.raster import read_rgb_png  # noqa: E402
from config import canvas_frame  # noqa: E402
from worldgen import ingest, reproject, river_network, schema, sources  # noqa: E402

Image.MAX_IMAGE_PIXELS = None

TERRAQUEOUS = "terraqueous_globe.jpg"
CANVAS_ORIGINAL = ROOT / "sources" / "originals" / "terraqueous_globe_reprojected.png"
DEFAULT_OUT = ROOT / "sources" / "WIP" / "terraqueous_globe_reprojected_clean.png"
WORDS_PATH = ROOT / "sources" / "WIP" / "terraqueous_globe_reprojected-words.png"   # Chris's crop: opaque = may hold words
MASK_PATH = ROOT / "mapgen" / "derived" / "land_sea_mask.png"
TRACE_KEYS = ("rivers", "coast_trace")   # source_layers.json: Chris's river trace; the coasts holding navigable rivers
LUT_PATH = ROOT / "mapgen" / "lut" / "terraqueous_elevation.json"
SHEET_DIR = ROOT / "scratchpad"
WIDTH, HEIGHT = canvas_frame.WIDTH, canvas_frame.HEIGHT

BILATERAL_COLOR, BILATERAL_SPATIAL = 0.06, 2.5   # smooth that gives each pixel its band colour
SNAP_PULL = 0.7       # share of the way a low-band pixel is pulled to its band colour; --pull overrides
SNAP_WIN = 7          # majority-vote window (globe px) that decides the band of a pixel
SNAP_WIN_FILL = 15    # majority-vote window (globe px) that decides the band a filled pixel is pulled to
SNAP_LOW = 2          # only the lowest this-many land bands are touched
PULL_FOLLOW = 4.0     # gaussian sigma (globe px) of the drawn land round a filled pixel whose pulled share it takes
SNAP_DIST = 40 / 255  # a pixel farther than this from every band colour is ink or a line, not terrain
REGIONS = {           # name: globe box (x0, y0, x1, y1) in native globe px
    "steppes": (2100, 150, 3400, 650),
}
BAND_PAD = 4          # globe px kept around the registration crop so order-3 sampling sees real data
MERIDIAN_STEP, PARALLEL_STEP = 10, 15   # degrees between printed graticule lines
GRID_HALF = 2         # strip half-width, globe px (1 px core + 1 px shoulder each side, plus slack)
GRID_SEG = 32         # px per segment when centring a strip on its local ridge
GRID_SEARCH = 2       # px either side of the prediction the ridge is searched in
GRID_GAIN = 1.25      # an off-prediction ridge must beat the predicted position by this factor
GRID_MIN_RIDGE = 2.0  # mean thin-dark level (luminance units) a predicted line must show
GRID_STRAY_FRAC = 0.6 # an unpredicted 5-degree line this strong relative to real ones fails the run
TOPHAT = 12           # luminance below the 9 px median that counts as thin dark
COAST_BAND = 2        # globe px from the land edge within which thin dark line is coast
RIVER_NEAR = 3        # globe px from the river trace within which thin dark line is river
RIVER_MIN_LEN = 40    # a connected thin-dark component this long and slim is a river or a ridge line
RIVER_MAX_FAT = 6.0   # component px per px of bbox diagonal above which it is text, not a line
FILL_BLUR = 1.0       # gaussian sigma applied to filled pixels only
INK_DIST = 40         # RGB distance from every band (and the page) past which a pixel is palette-far
INK_TOPHAT = 35       # luminance below the 9 px median that counts as ink (grain is 10-30, lettering 60-120)
INK_TOPHAT15 = 45     # luminance below the 15 px median: strokes up to ~7 px wide (bold capitals)
INK_FAR_TOPHAT15 = 25 # a palette-far pixel is ink when at least this far below the 15 px median
INK_MIN_AREA = 10     # px; smaller ink components are specks (grain flecks, chroma dots), not lettering
INK_HIGH_BAND = 11    # nearest band of a sigma-3 blur at or above this is mountain core territory
INK_DARK_TOPHAT = 60  # a stroke this far below the 9 px median is lettering, even on a core or as a speck
INK_LUM_ON_STRIP = 95 # on a graticule strip only ink this dark can be a crossing letter (grid core >= 100)
INK_DROP_ON_STRIP = 45 # ...and at least this far below the 21 px closing (grid over a dark core drops ~35)
INK_GROW = 4          # globe px the land lettering mask grows by: the anti-aliased rim and the JPEG's pale halo
INK_RED_MARGIN = 60   # red minus blue above which ink is red lettering (rivers sit near 0)
INK_HIGH_SHARE_MAX = 0.15  # preview: share of bands 11-13 in a window that may be marked as lettering
INPAINT_RADIUS = 5    # globe px of surroundings the lettering fill reads
INK_RED_EXTRA = 2     # globe px more a red letter's lettering grows by (its ringing reaches 5-6 px)
LABEL_CHUNK_JOIN = 2  # px; letter bodies this close are one chunk of a label
LABEL_GAP = 2.5       # letter heights two chunks on one line may stand apart and still be one label
LABEL_STACK_OVERLAP = 0.3  # share of the narrower chunk's width two lines must overlap by to be one label
LABEL_LINE_GAP = 1.0  # letter heights between two lines of one label
LABEL_SEARCH = 60     # px between chunk centres within which they are compared
LABEL_COLOUR_DIST = 45   # RGB; chunks whose ink differs more are different labels (BOILING SEA's blue, ISLE's black)
LABEL_COAST_SHARE = 0.9  # a glyph component this much on the drawn coast is a stretch of coast, not a letter
LABEL_LAND_MIN = 4    # px of letter body on land (or on the water, for a coastal label) that count
LABEL_STATS = {}      # filled by `land_lettering` for the run log
WORD_SPILL = 4        # globe px past Chris's word area a letter in it, and its halo, is still taken
LETTER_HOLE_MAX = 40  # px; a pocket the grown letters close round, no bigger than this, is taken with them
LETTER_RIVER_NEAR = 7 # globe px; a line stroke this close to a letter is filled with it and redrawn from the trace
LAND_CLOSE = 9        # canvas px; the land mask's closing, which fills a navigable river's channel (4-7 px wide)
CHANNEL_MIN_LEN = 40  # canvas px of centre line; a shorter channel the closing fills is a nook of the coast
RIVER_END_REACH = 10  # globe px of river outside the lettering that gives an end its width and colour
RIVER_END_MIN = 12    # px; a smaller river piece at the lettering's rim is a fragment, not an end
RIVER_END_SPAN = 30   # globe px; ...and so is one whose whole river spans less than this (stipple, letter crumbs)
RIVER_END_TRACE = 4   # globe px; an end this close to the trace is that traced river's end, else it is untraced
RIVER_STYLE_REACH = 40  # globe px; a traced piece with no end takes the style of the traced river within this
AREA_DIST = 30        # median-3 colour this close (RGB) to a sea band or the page is water or ice, not terrain
AREA_OPEN = 2         # disk radius of the opening that strips rivers (2-4 px wide) from the water mask
AREA_HALF_MIN = 3.0   # an area holds a pixel this far from its edge (the Hunger lake 3.6; river blobs reach 2.8)
AREA_INK_GROW = 1     # px around a stroke of ink that is its anti-aliased fringe, not the drawing
AREA_REACH = 12       # lettering px this close to an area are filled from one side of its rim only
AREA_SIGMA, AREA_SIGMA_WIDE = 1.0, 4.0   # gaussian that makes the area score sub-pixel; normalized convolution seeding it under a letter
AREA_RELAX = 150      # Jacobi sweeps that make the score harmonic under the strokes (strokes are <= 6 px wide)
AREA_SMOOTH, AREA_SMOOTH_DEPTH = 2.5, 3.0   # gaussian on the score that bridges strokes; px into the word over which it takes over
AREA_SUPPORT = 0.05   # least wide-kernel share of known pixels for a side to be trusted (inside the FROZEN WASTELANDS strokes 0.08-0.2)
COAST_STEP, COAST_REACH = 0.5, 4.0   # coast cross-section: bin width and reach either side of the trace (px)
COAST_MIN = 6         # samples a cross-section bin needs
COAST_FAR_REACH = 45  # px round a label the drawn coast is measured within where too little is drawn nearer
COAST_OLD_OFF = 1.5   # px from the trace beyond which a drawn coast line has parted from it
COAST_OLD_NEAR = 2.0  # px; a label pixel this close to a coast line drawn outside the label is not darkened again
COAST_DRAWN_DROP = 15 # lum a redraw must darken a pixel by to count as drawn coast (kept from the cleaning)
COAST_PROFILE = []    # (canvas xy, mismatch after, before) per redrawn label, for verify
CHANNEL_CLOSE = 5     # globe px; the closing of the land mask that fills a navigable river's channel
RIVER_PROF_STEP, RIVER_PROF_REACH = 0.5, 3.0   # river cross-section: bin width and reach from the trace (px)
RIVER_CORE_KEEP = 1.0   # river cross-section: px from the trace the match may only darken; beyond, only lighten
RIVER_LINE_NEAR = 2.5   # river cross-section: px from the trace in which the drawn line's centre is found
RIVER_PROF_MIN = 6    # samples a river cross-section bin needs
RIVER_PROFILE = []    # (canvas xy, mismatch after, before) per river piece matched, for verify
SEAM_RUN, SEAM_STEP = 15, 12   # verify: a straight run of the fill's edge this long (px) stepping this much (RGB)
SEAM_SIDE, SEAM_WOBBLE = 2, 3  # ... the colour read this many px either side; the run at most this many px off straight
SEAMS = []            # (canvas xy, run px, mean step) found by `straight_seams`, for verify
COAST_TRACE_GAP = 2   # px; an edge of the land/sea mask inside a coastal label this far from the coast trace is a gap in it
RIM_NEAR = 3          # px; a thin dark pixel this close to an area is its rim
RIM_STYLE_REACH = 15  # px of drawn rim outside the lettering that gives a restored rim its width and colour
RIM_CORE = 0.25       # a rim is a 1-2 px line: its colour is the median of its darkest quarter (its anti-aliased edge is the rest)
RIM_END_SHARE = 0.5   # an open river end whose piece lies at least this much along an area is its rim (steppes: 1.00 or 0.00)
BAND_LABEL_SIGMA = 1.0  # gaussian (globe px, unknown pixels excluded) before each pixel takes its nearest band
BAND_BOLD_HALF = 1.5  # px; a letter whose stroke is thicker than twice this is bold and hides one px more
BAND_RED_GROW = 3     # px a red letter's strokes hide: its chroma fringe reads as a green band
BAND_INK_GROW = 1     # px around a stroke that is its fringe and pale JPEG halo: unknown to the band scores
BAND_SCORE_SIGMA = 1.0  # gaussian on the band scores before a pixel takes its band and its edge distance
BAND_EVIDENCE_MIN, BAND_EVIDENCE_SHARE = 20, 0.02   # px (and share) of the drawing around a word a band needs to count there
BAND_EVIDENCE_AREA = 3   # px; a smaller patch of one band between strokes that does not touch it outside is noise
BAND_EVIDENCE_DIST = 30  # RGB; a pixel between strokes further than this from its band's local colour is tinted, not evidence
BAND_TEXTURE_CLEAR = 2.0  # px from every band edge a pixel must be to lend its grain (the edge line sits 1-1.5 px in)
BAND_TEXTURE_SIGMA, BAND_TEXTURE_MAX = 2.0, 60.0   # the grain is a pixel less its gaussian (sigma, globe px), clipped (RGB)
TEXTURE_SHIFTS = [(int(round(r * np.sin(t))), int(round(r * np.cos(t))))   # rings 3..30 px, 16 per ring: where a
                  for r in range(3, 31) for t in np.arange(16) * np.pi / 8]   # word's grain may come from
SHIFT_DY, SHIFT_DX = (np.array(v) for v in zip(*TEXTURE_SHIFTS))
TEXTURE_PROBE = 64    # pixels of a piece every shift is scored on
TEXTURE_FILL = True
TEXTURE_KEEP = 2      # px past the hidden ring round the strokes from which the drawing in a word is kept as drawn
TEXTURE_SHORE_WEIGHT = 8.0   # RGB units per px of difference in distance from the coast, in the patch match
TEXTURE_SHORE_REACH = 8       # px either side of the coast the distance is measured to (clipped beyond)
TEXTURE_STRIP_CLEAR = 3   # px a source patch keeps clear of a grid strip
TEXTURE_SOURCE_CLEAR = 3  # px a source patch keeps clear of the word being filled
TEXTURE_EDGE_SHORE = 4   # px from the coast inside which the drawing does not lend the word's outline its mean
TEXTURE_EDGE_SIGMA, TEXTURE_EDGE_REACH = 2.0, 6   # the word's outline: local means (px) and how far in they are evened
TEXTURE_SEAM_STEP = 6   # lum step of the local mean across a seam between copies from which it is softened
TEXTURE_SEAM_SIGMA = 1.5  # px; gaussian of the local mean a seam between copied patches is judged and softened on
TEXTURE_PATCH = 7     # globe px; exemplar patch side (a letter is about 6 px tall)
TEXTURE_SEARCH = 50   # globe px around a pixel its patch is looked for in
TEXTURE_BAND_WEIGHT = 25.0   # RGB units per band of difference in the patch match
BAND_WORD_PAD = 12    # globe px of drawing around a word the band scores are carried from
BAND_INTERIOR = 2.0   # px from every other band from which a pixel shows its band's plain colour
BAND_COLOUR_SIGMAS = (4.0, 12.0, 40.0)   # local band colour: the first gaussian with enough same-band support
BAND_COLOUR_MIN = 0.02  # least gaussian weight of same-band plain pixels for a band colour to be local
EDGE_REACH, EDGE_STEP = 4.0, 0.5   # band-edge profile: signed px either side of an edge, bin width
EDGE_MIN = 200        # samples a profile bin needs to count; else the edge there is a plain blend
LINE_MIN_LEN = 24    # skeleton px between junctions from which a thin stroke is a line, not a glyph
LINE_COUNTER_MIN = 4  # px of background a stroke closes round for it to be a letter's counter, not a river
LINE_TRACE_BAND = 1.5  # px; in a word area a traced river's line stroke is river this close to the trace
CHANNEL_BANK_NEAR = 6  # px from a navigable river's centre line within which the coast trace is its bank
LINE_MAX_HALF = 2.5   # median half-width (globe px) of such a stroke
LINE_LONG = 45        # a stroke this long is a line whatever its width: no letter is this tall
LINE_TRACE_LEN = 8    # a shorter stroke still counts as river when it follows the river trace...
LINE_TRACE_SHARE = 0.6  # ...over this share of its length...
LINE_TRACE_HALF = 4.0   # ...and is no wider than this
LEFTOVER_NEAR = 6     # verify (report): canvas px round a word area the leftover-ink scan reaches
LEFTOVER_RED = 85     # ...red over the larger of green and blue for word red (a mountain core reaches 60-80)
LEFTOVER_DARK = 60    # ...luminance under which a pixel is near-black ink
LEFTOVER_TRACE = 3    # ...canvas px from the river and coast traces inside which dark is a line, not ink
LEFTOVER_MIN = 3      # ...least canvas px of a piece
LEFTOVER_TILES = 24   # ...pieces listed and tiled on the sheet
BLOCK_ROWS = 256
SHIFT_MAX = 3         # verify: best integer shift must be (0, 0) within +-this
BAND_BLUR = 2.0       # verify: gaussian sigma (canvas px) applied to both images before counting bands
BAND_BLUR_REACH = 6   # verify: canvas px around filled lettering the band counts skip (the blur spreads ink)
BAND_LOSS_MAX = 0.03  # verify: no land band loses more than this share of its pixels
RIVER_DARK_NEAR = 2   # verify: canvas px within which a trace pixel must sit near a dark line
RIVER_SLACK = 0.01    # verify: river share may fall at most this far below the original's
COAST_IOU_SLACK = 0.005
COAST_RING = 4        # verify: canvas px ring around the mask edge for the coast difference

WINDOWS = {  # name: canvas (x, y) of a 512 px review window
    "ne_corner": (300, 60), "norsca": (3900, 250), "far_east": (7300, 150), "empire_n": (4000, 600),
    "equator_mid": (4200, 2000), "west": (700, 1100), "south": (4300, 3050), "east_n": (6400, 700),
    "worlds_edge": (4600, 700), "steppe_w": (5000, 250), "steppe_n": (5800, 100), "steppe_e": (6200, 450),
}
WIN = 512


def log(msg: str, t0: float | None = None) -> None:
    print(f"[{time.time() - t0:6.1f}s] {msg}" if t0 else msg, flush=True)


def luminance(a: np.ndarray) -> np.ndarray:
    return a.astype(np.float32) @ np.array([0.3, 0.59, 0.11], np.float32)


def thin_dark(lum: np.ndarray) -> np.ndarray:
    """How far each pixel sits below its 9 px median (thin dark features score high)."""
    return np.maximum(ndi.median_filter(lum, size=9) - lum, 0)


# ---------------------------------------------------------------------------
# Coordinates and masks
# ---------------------------------------------------------------------------

def canvas_to_source(fit, x, y):
    lon, lat = canvas_frame.canvas_to_lonlat(x, y, WIDTH, HEIGHT)
    return fit.to_source(lon, lat)


def land_mask_in_source(fit, x0, y0, x1, y1) -> np.ndarray:
    """Closed canvas land mask, nearest-sampled for every globe pixel of the band."""
    land0 = np.asarray(Image.open(MASK_PATH)).astype(bool)
    land = ndi.binary_closing(land0, np.ones((LAND_CLOSE, LAND_CLOSE), bool))  # navigable rivers cut channels in the fill
    xs = np.arange(x0, x1, dtype=np.float64)[None, :] + 0.5
    ys = np.arange(y0, y1, dtype=np.float64)[:, None] + 0.5
    lon, lat = fit.to_lonlat(xs, ys)           # lat is (H, 1): the inverse bisects on rows only
    cx, cy = canvas_frame.lonlat_to_canvas(lon, lat, WIDTH, HEIGHT)
    cx = np.clip(np.floor(cx).astype(int), 0, WIDTH - 1)
    cy = np.clip(np.floor(np.broadcast_to(cy, cx.shape)).astype(int), 0, HEIGHT - 1)
    return land[cy, cx], land0


def load_trace(land0) -> np.ndarray:
    """Chris's river trace on the canvas, 1 px wide: the blue line of the `rivers` layer, plus the centre
    line of each navigable river. He draws those in the land fill as a channel banked by two lines of
    the `coasts` layer, so a navigable river is narrow water the land mask's closing fills, banked by
    coast trace, whose centre line runs at least CHANNEL_MIN_LEN; the open sea coast is never one.
    Alpha-0 pixels are no paint (`read_source_rgba` zeroes them)."""
    layers = []
    for key in TRACE_KEYS:
        ref = sources.source_ref(key)
        rgba = sources.read_source_rgba(ref, allow_empty=True)
        if rgba is None:
            raise SystemExit(f"missing trace layer: {ref}")
        if rgba.shape[:2] != (HEIGHT, WIDTH):
            raise SystemExit(f"{ref} is {rgba.shape[1]}x{rgba.shape[0]}, expected {WIDTH}x{HEIGHT}")
        layers.append(rgba[:, :, 3] > 0)
        if key == "rivers":
            layers[-1] &= river_network.blue_lines(rgba[:, :, :3])
        del rgba
    blue, coast = layers
    narrow = ndi.binary_closing(land0, np.ones((LAND_CLOSE, LAND_CLOSE), bool)) & ~land0
    channel = grow_within(coast & narrow, narrow)
    centre = skeletonize(channel)
    lab, n = ndi.label(centre, structure=np.ones((3, 3), int))
    long_ = np.bincount(lab.ravel(), minlength=n + 1) >= CHANNEL_MIN_LEN
    long_[0] = False
    centre = long_[lab]
    print(f"  trace: rivers layer {blue.sum()} px, coasts layer {coast.sum()} px, of which banking narrow "
          f"water {(coast & narrow).sum()} px; navigable centre lines {centre.sum()} px in {long_.sum()} "
          f"pieces (shorter channels dropped: {n - long_.sum()})", flush=True)
    return blue | centre


def trace_in_source(fit, trace_c, x0, y0, x1, y1):
    """The canvas trace pushed to globe px: (raster of the band, (N, 2) exact (y, x) band coords of
    every trace pixel). Source coordinates put pixel i's centre at i (`reproject.resample`)."""
    ys, xs = np.nonzero(trace_c)
    sx, sy = canvas_to_source(fit, xs + 0.5, ys + 0.5)
    pts = np.stack([sy - y0, sx - x0], 1)
    iy, ix = np.rint(pts).astype(int).T
    ok = (ix >= 0) & (iy >= 0) & (ix < x1 - x0) & (iy < y1 - y0)
    trace = np.zeros((y1 - y0, x1 - x0), bool)
    trace[iy[ok], ix[ok]] = True
    return trace, pts[ok]


# ---------------------------------------------------------------------------
# Graticule
# ---------------------------------------------------------------------------

def graticule_lines(fit, x0, y0, x1, y1, lons, lats):
    """(kind, degrees, xs, ys): analytic polylines of the lines that cross the band, 1 px steps."""
    out = []
    lat_dense = np.linspace(-90, 90, 4000)
    for lon in lons:
        sx, sy = fit.to_source(np.full_like(lat_dense, lon), lat_dense)
        out.append(("lon", lon, sx - x0, sy - y0))
    lon_dense = np.linspace(-180, 180, 8000)
    for lat in lats:
        sx, sy = fit.to_source(lon_dense, np.full_like(lon_dense, lat))
        out.append(("lat", lat, sx - x0, sy - y0))
    return out


def trace_line(kind, xs, ys, w, h):
    """Resample a polyline to unit steps in the dominant axis, keeping only points inside the band."""
    if kind == "lat":
        t = np.arange(np.ceil(xs.min()), np.floor(xs.max()) + 1)
        px, py = t, np.interp(t, xs, ys)
    else:
        order = np.argsort(ys)
        t = np.arange(np.ceil(ys.min()), np.floor(ys.max()) + 1)
        px, py = np.interp(t, ys[order], xs[order]), t
    ok = (px >= 0) & (px <= w - 1) & (py >= 0) & (py <= h - 1)
    return px[ok], py[ok]


def build_graticule(fit, td, x0, y0, shape, t0):
    """Strip mask centred on each line's local ridge; prints the largest deviation per line."""
    h, w = shape
    lons = [l for l in range(-180 + MERIDIAN_STEP, 180, MERIDIAN_STEP)]
    lats = [l for l in range(-90 + PARALLEL_STEP, 90, PARALLEL_STEP)]
    strips = np.zeros(shape, bool)
    levels = []
    missing = []
    for kind, deg, lx, ly in graticule_lines(fit, x0, y0, x0 + w, y0 + h, lons, lats):
        px, py = trace_line(kind, lx, ly, w, h)
        if len(px) < GRID_SEG:
            continue
        worst = 0.0
        seg_levels = []
        for s in range(0, len(px), GRID_SEG):
            sx_, sy_ = px[s:s + GRID_SEG], py[s:s + GRID_SEG]
            best, best_off, level0 = -1.0, 0, 0.0
            for off in range(-GRID_SEARCH, GRID_SEARCH + 1):
                if kind == "lat":
                    ix, iy = np.rint(sx_).astype(int), np.rint(sy_ + off).astype(int)
                else:
                    ix, iy = np.rint(sx_ + off).astype(int), np.rint(sy_).astype(int)
                ok = (ix >= 0) & (iy >= 0) & (ix < w) & (iy < h)
                if not ok.any():
                    continue
                val = td[iy[ok], ix[ok]].mean()
                if off == 0:
                    level0 = val
                if val > best:
                    best, best_off = val, off
            if best < GRID_GAIN * level0:
                best, best_off = level0, 0
            seg_levels.append(best)
            worst = max(worst, abs(best_off))
            for d in range(-GRID_HALF, GRID_HALF + 1):
                if kind == "lat":
                    ix, iy = np.rint(sx_).astype(int), np.rint(sy_ + best_off + d).astype(int)
                else:
                    ix, iy = np.rint(sx_ + best_off + d).astype(int), np.rint(sy_).astype(int)
                ok = (ix >= 0) & (iy >= 0) & (ix < w) & (iy < h)
                strips[iy[ok], ix[ok]] = True
        level = float(np.median(seg_levels))
        levels.append(level)
        if level < GRID_MIN_RIDGE:
            missing.append((kind, deg, level))
        print(f"  {kind} {deg:+4d}: ridge {level:5.1f}  max offset {worst:.0f} px", flush=True)
    if missing:
        raise SystemExit(f"predicted graticule lines with no ridge: {missing}")
    # An unpredicted 5-degree line (tropics, polar circles) would mean the list is incomplete.
    real = float(np.median(levels))
    stray = []
    for kind, rng, step in (("lon", range(-175, 180, 10), None), ("lat", range(-80, 90, 15), None),
                            ("lat", [-66.5, -23.5, 23.5, 66.5], None)):
        for deg in rng:
            for _k, _d, lx, ly in graticule_lines(fit, x0, y0, x0 + w, y0 + h,
                                                   [deg] if kind == "lon" else [], [deg] if kind == "lat" else []):
                px, py = trace_line(kind, lx, ly, w, h)
                if len(px) < GRID_SEG:
                    continue
                ix, iy = np.rint(px).astype(int), np.rint(py).astype(int)
                # a stray line must be strong everywhere along its length, not just at crossings
                if np.median(td[iy, ix]) > GRID_STRAY_FRAC * real:
                    stray.append((kind, deg))
    if stray:
        raise SystemExit(f"straight line at unpredicted positions: {stray}")
    log(f"graticule: {len(levels)} lines, {strips.sum()} strip px", t0)
    return strips


# ---------------------------------------------------------------------------
# Keep mask and fill
# ---------------------------------------------------------------------------

def line_classes(td, land, trace, strips):
    """(coast band, river neighbourhood, long slim thin-dark lines): what lettering must never take."""
    edge = ((land & (ndi.distance_transform_edt(land) <= COAST_BAND)) |
            (~land & (ndi.distance_transform_edt(~land) <= COAST_BAND)))
    near_trace = ndi.distance_transform_edt(~trace) <= RIVER_NEAR
    cand = (td > TOPHAT) & ~strips
    lab, n = ndi.label(cand, structure=np.ones((3, 3), int))
    area = np.bincount(lab.ravel(), minlength=n + 1)
    slim = np.zeros(n + 1, bool)
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        hh, ww = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        diag = float(np.hypot(hh, ww))
        if diag >= RIVER_MIN_LEN and area[i] / diag < RIVER_MAX_FAT:
            slim[i] = True
    return edge, near_trace, slim[lab]


def build_keep(td, land, trace, strips):
    """Thin-dark pixels that are coast, river or part of a long slim line; never filled."""
    edge, near_trace, slim = line_classes(td, land, trace, strips)
    return (td > TOPHAT) & (edge | near_trace | slim)


def grow_within(seed, mask):
    """Every pixel of `mask` 8-connected to `seed`."""
    return reconstruction(seed.astype(np.uint8), mask.astype(np.uint8), method="dilation").astype(bool)


def mountain_cores(band, land, elut, exclude=None):
    """Land whose nearest band of a sigma-3 blur is a high one; `exclude` pixels add no colour to the blur."""
    pal = np.array([b.rgb for b in elut.bands], np.float32)
    w = np.ones(land.shape, np.float32) if exclude is None else (~exclude).astype(np.float32)
    wb = np.maximum(ndi.gaussian_filter(w, 3.0), 1e-3)
    blur = np.stack([ndi.gaussian_filter(band[:, :, c].astype(np.float32) * w, 3.0) / wb for c in range(3)], -1)
    nearest = np.zeros(land.shape, np.int16)
    for r0 in range(0, land.shape[0], BLOCK_ROWS):
        nearest[r0:r0 + BLOCK_ROWS] = ((blur[r0:r0 + BLOCK_ROWS][:, :, None, :] - pal[None, None]) ** 2).sum(-1).argmin(-1)
    return (nearest >= INK_HIGH_BAND) & land


def build_ink(band, lum, td, land, strips, keep, elut, words=None):
    """Every stroke of ink on the band, the graticule's own pixels excluded. Inside the `words` areas a
    glyph on a mountain core is taken whole once any pixel of it passes INK_DARK_TOPHAT (hysteresis):
    the 2 of a "20 deg" label on the Mountains core reached 63 at one pixel and 33-53 elsewhere.

    Ink is a stroke, dark against a 9 or 15 px median: a core wider than the window is its own median.
    A 21 px closing fires on every core narrower than that, so it must not come back here.
    """
    pal = np.array([b.rgb for b in elut.bands] + [list(elut.paper_rgb)], np.float32)  # the page is not ink
    far = np.zeros(lum.shape, bool)
    for r0 in range(0, lum.shape[0], BLOCK_ROWS):
        blk = band[r0:r0 + BLOCK_ROWS].astype(np.float32)
        far[r0:r0 + BLOCK_ROWS] = np.sqrt(((blk[:, :, None, :] - pal[None, None]) ** 2).sum(-1).min(-1)) > INK_DIST
    td15 = np.maximum(ndi.median_filter(lum, size=15) - lum, 0)
    ink = (td > INK_TOPHAT) | (td15 > INK_TOPHAT15) | (far & (td15 > INK_FAR_TOPHAT15))
    lab, n = ndi.label(ink, structure=np.ones((3, 3), int))
    area = np.bincount(lab.ravel(), minlength=n + 1)
    peak = np.asarray(ndi.maximum(td, lab, index=np.arange(n + 1)))
    ink &= (area[lab] >= INK_MIN_AREA) | (peak[lab] > INK_DARK_TOPHAT)   # small-cap letters score 60+
    ink0 = ink.copy()
    # On a core the blotches pass the stroke tests too: ink there must run on from a lower band or be
    # very dark and thin (black italics such as "Mountains of Hunger").
    high = mountain_cores(band, land, elut)
    low_ink = ink & ~high
    conn = grow_within(ndi.binary_dilation(low_ink, iterations=1) & ink, ink)
    dark = ink & high & (td > INK_DARK_TOPHAT)
    ink = low_ink | (ink & high & conn) | dark
    if words is not None:   # inside a word area a glyph on a core is whole once any of it is that dark (the 2 of 20 deg)
        ink |= grow_within(dark & words, ink0 & high & words)
    # On a strip the grid passes every test above: keep only ink dark enough to be a letter or river
    # crossing the line, connected to ink off the strip or big enough to stand alone.
    off_strip = keep | (ink & ~strips)
    drop = ndi.grey_closing(lum, size=(21, 21)) - lum
    cand = strips & ink & (lum < INK_LUM_ON_STRIP) & (drop > INK_DROP_ON_STRIP)
    on_strip = grow_within(ndi.binary_dilation(off_strip, iterations=1) & cand, cand)
    lab, n = ndi.label(cand & ~on_strip, structure=np.ones((3, 3), int))
    on_strip |= (cand & ~on_strip) & (np.bincount(lab.ravel(), minlength=n + 1)[lab] >= INK_MIN_AREA)
    ink = (ink & ~strips) | on_strip
    # A stroke wider than the median window is its own median, so bold capitals come out hollow: the
    # palette-far pixels joined to them are the rest of the letter.
    return ink | grow_within(ink, ink | (far & ~strips))


def line_strokes(ink, near_trace):
    """The part of `ink` that is a line, not a glyph: split at skeleton junctions, so a letter a river
    touches stays a letter and only the river's own stroke is taken."""
    comp, nc = ndi.label(ink, structure=np.ones((3, 3), int))
    diag = np.zeros(nc + 1)
    for i, sl in enumerate(ndi.find_objects(comp), 1):
        diag[i] = np.hypot(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start)
    comp_trace = np.asarray(ndi.mean(near_trace, comp, index=np.arange(nc + 1)))
    river_bit = (diag < LINE_LONG) & (comp_trace >= LINE_TRACE_SHARE)   # a short broken piece of a traced river
    # ...unless it closes round a counter: the D of WORLD sits on a traced river and is still a letter
    holes = ndi.binary_fill_holes(ink) & ~ink
    hlab, nh = ndi.label(holes)
    big = np.bincount(hlab.ravel(), minlength=nh + 1) >= LINE_COUNTER_MIN
    big[0] = False
    counter = np.zeros(nc + 1, bool)
    counter[np.unique(comp[ndi.binary_dilation(big[hlab], iterations=1) & ink])] = True
    river_bit &= ~counter
    river_bit[0] = False
    long_comp = diag >= LINE_LONG                                       # a lone glyph has no line stroke
    sk = skeletonize(ink)
    half = ndi.distance_transform_edt(ink)
    neighbours = ndi.convolve(sk.astype(np.uint8), np.ones((3, 3), np.uint8), mode="constant")
    lab, n = ndi.label(sk & (neighbours <= 3), structure=np.ones((3, 3), int))
    ids = np.arange(n + 1)
    length = np.bincount(lab.ravel(), minlength=n + 1)
    width = np.asarray(ndi.median(half, lab, index=ids))
    on_trace = np.asarray(ndi.mean(near_trace, lab, index=ids))
    is_line = (((length >= LINE_MIN_LEN) & (width <= LINE_MAX_HALF)) | (length >= LINE_LONG) |
               ((length >= LINE_TRACE_LEN) & (on_trace >= LINE_TRACE_SHARE) & (width <= LINE_TRACE_HALF)))
    is_line[0] = False
    line_sk = is_line[lab] & long_comp[comp]
    line_sk |= ndi.binary_dilation(line_sk, iterations=1) & sk   # the junction pixels the split removed
    _, (iy, ix) = ndi.distance_transform_edt(~sk, return_indices=True)
    # of a broken river piece only the pixels on the trace are river: a letter it touches (the f and u of the
    # italic mountain labels at canvas 5999,1380 and 5024,700) stays a letter
    return (ink & line_sk[iy, ix]) | (river_bit[comp] & near_trace)


def sample_canvas_mask(mask_c, fit, x0, y0, x1, y1) -> np.ndarray:
    """A canvas mask nearest-sampled for every globe pixel of the band."""
    xs = np.arange(x0, x1, dtype=np.float64)[None, :] + 0.5
    ys = np.arange(y0, y1, dtype=np.float64)[:, None] + 0.5
    lon, lat = fit.to_lonlat(xs, ys)
    cx, cy = canvas_frame.lonlat_to_canvas(lon, lat, WIDTH, HEIGHT)
    cx = np.clip(np.floor(cx).astype(int), 0, WIDTH - 1)
    cy = np.clip(np.floor(np.broadcast_to(cy, cx.shape)).astype(int), 0, HEIGHT - 1)
    return mask_c[cy, cx]


def word_areas_in_source(fit, x0, y0, x1, y1) -> np.ndarray:
    """Chris's word areas (opaque pixels of `WORDS_PATH`), nearest-sampled for every globe pixel of the band."""
    with Image.open(WORDS_PATH) as im:
        if im.size != (WIDTH, HEIGHT):
            raise SystemExit(f"{WORDS_PATH.name} is {im.size}, expected {(WIDTH, HEIGHT)}")
        opaque = np.asarray(im.convert("RGBA"))[:, :, 3] > 0
    xs = np.arange(x0, x1, dtype=np.float64)[None, :] + 0.5
    ys = np.arange(y0, y1, dtype=np.float64)[:, None] + 0.5
    lon, lat = fit.to_lonlat(xs, ys)
    cx, cy = canvas_frame.lonlat_to_canvas(lon, lat, WIDTH, HEIGHT)
    cx = np.clip(np.floor(cx).astype(int), 0, WIDTH - 1)
    cy = np.clip(np.floor(np.broadcast_to(cy, cx.shape)).astype(int), 0, HEIGHT - 1)
    return opaque[cy, cx]


def channel_banks(land, trace):
    """Where the coast trace is a navigable river's bank, not a coast: inside the closed land mask (its closing
    fills the channel) and within CHANNEL_BANK_NEAR px of the river trace (its centre line)."""
    return land & (ndi.distance_transform_edt(~trace) <= CHANNEL_BANK_NEAR)


def group_labels(glyph, coastline, land, reach, rgb):
    """Group glyph ink into labels: (label id of every glyph component (0: a speck), number of labels, the
    glyph components).

    Letter bodies (glyph components of at least INK_MIN_AREA px that are not stretches of drawn coast: under
    LABEL_COAST_SHARE of them on `coastline`) within LABEL_CHUNK_JOIN px are one
    chunk; two chunks in the same word area (grown WORD_SPILL) are one label when they stand on one line (their
    vertical extents overlap by half and the gap between them is at most LABEL_GAP letter heights: widely
    spaced capitals such as N O R S C A) or are lines of one label (horizontal extents overlap by
    LABEL_STACK_OVERLAP and the gap is at most LABEL_LINE_GAP heights: DRAGON over ISLES), in inks no more
    than LABEL_COLOUR_DIST apart; extents and inks are read off the coast. Chris's word areas
    alone cannot be the label: one spans the whole band at y 928-1244 globe and holds dozens. A small glyph
    with no body of its own (a letter lying along the coast, the I of ISLE) joins the label of the body within
    LABEL_CHUNK_JOIN + 1 px; so does a stretch of drawn coast touching it (a letter overlapping the coast
    reads as coast: the R of S.T.R.O.M stands 97% on the coast trace), which is taken and redrawn from the
    trace with the label."""
    from scipy.spatial import cKDTree
    gl, ng = ndi.label(glyph, structure=np.ones((3, 3), int))
    idx = np.arange(ng + 1)
    on_coast = np.asarray(ndi.mean(coastline, gl, index=idx))
    letterish = (np.bincount(gl.ravel(), minlength=ng + 1) >= INK_MIN_AREA) & (on_coast < LABEL_COAST_SHARE)
    letterish[0] = False
    body = letterish[gl]
    ch, nc = ndi.label(ndi.binary_dilation(body, iterations=LABEL_CHUNK_JOIN) & reach, structure=np.ones((3, 3), int))
    ch_px = np.where(body, ch, 0)
    if not nc:
        return np.zeros(ng + 1, int), 0, gl
    g_ch = np.asarray(ndi.maximum(ch_px, gl, index=np.arange(ng + 1))).astype(int)
    area, _ = ndi.label(reach, structure=np.ones((3, 3), int))
    a_of = np.asarray(ndi.maximum(area, ch_px, index=np.arange(nc + 1))).astype(int)
    # a chunk's extent and colour are read off the coast: a letter crossing a coast drags a stretch of it in
    core = np.where(body & ~coastline, ch, 0)
    bb = np.zeros((nc + 1, 4))
    for src in (ch_px, core):
        for i, sl in enumerate(ndi.find_objects(src), 1):
            if sl is not None:
                bb[i] = (sl[0].start, sl[0].stop, sl[1].start, sl[1].stop)
    col = np.stack([np.asarray(ndi.mean(rgb[:, :, c].astype(np.float32), core, index=np.arange(nc + 1)))
                    for c in range(3)], -1)
    col = np.where(np.isfinite(col), col, -1000)
    parent = np.arange(nc + 1)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    hgt, wid = bb[:, 1] - bb[:, 0], bb[:, 3] - bb[:, 2]
    cen = np.stack([(bb[:, 0] + bb[:, 1]) / 2, (bb[:, 2] + bb[:, 3]) / 2], 1)
    for i, j in sorted(cKDTree(cen[1:]).query_pairs(LABEL_SEARCH)):
        i, j = i + 1, j + 1
        if a_of[i] != a_of[j] or not hgt[i] or not hgt[j]:
            continue
        if min(col[i, 0], col[j, 0]) > -1000 and np.linalg.norm(col[i] - col[j]) > LABEL_COLOUR_DIST:
            continue                                 # another ink: a blue sea label beside a black land one
        ovy = min(bb[i, 1], bb[j, 1]) - max(bb[i, 0], bb[j, 0])
        ovx = min(bb[i, 3], bb[j, 3]) - max(bb[i, 2], bb[j, 2])
        hmax = max(hgt[i], hgt[j])
        line = ovy >= 0.5 * min(hgt[i], hgt[j]) and -ovx <= LABEL_GAP * hmax
        stack = ovx >= LABEL_STACK_OVERLAP * min(wid[i], wid[j]) and -ovy <= LABEL_LINE_GAP * hmax
        if line or stack:
            parent[find(i)] = find(j)
    roots = np.array([find(i) for i in range(nc + 1)])
    _, lab_of_ch = np.unique(roots, return_inverse=True)   # root 0 (no chunk) sorts first: label 0
    g_lab = np.where(g_ch > 0, lab_of_ch[g_ch], 0)
    d, (iy, ix) = ndi.distance_transform_edt(ch_px == 0, return_indices=True)
    near = np.where(d <= LABEL_CHUNK_JOIN + 1, ch_px[iy, ix], 0)
    for g, sl in enumerate(ndi.find_objects(gl), 1):
        if sl is None or g_lab[g]:
            continue
        c = near[sl][gl[sl] == g]
        c = c[c > 0]
        if len(c):
            g_lab[g] = lab_of_ch[np.bincount(c).argmax()]
    return g_lab, int(lab_of_ch.max()), gl


def land_lettering(band, ink, td, land, trace, strips, words, coast=None):
    """(lettering, coastal): the lettering to fill, and the part of it that belongs to a label touching a coast.

    Glyph ink (ink in a word area, grown WORD_SPILL; never a river, grid or other line stroke) is grouped into
    labels (`group_labels`). A label with letter body on land (LABEL_LAND_MIN px) is erased whole, its letters
    on the water too (Chris 2026-11-29: "Erase them fully"; LOST ISLES OF ELITHIS, DRAGON ISLES, GORGON'S
    LAND); a red label always is (red is only ever a land label's ink); a label wholly on the water (BOILING
    SEA) is never touched. Where a label touches a coast its footprint reaches over the water, and the drawn
    coast inside it is taken with it: `fill_lettering` fills each side from its own side and redraws the coast
    along Chris's coast trace. Any line stroke within LETTER_RIVER_NEAR of a letter is taken too: a river
    through a word is redrawn from the river trace. The rest of the drawn coast beside a letter stays."""
    edge, near_trace, _ = line_classes(td, land, trace, strips)
    red = band[:, :, 0].astype(np.int16) > band[:, :, 2].astype(np.int16) + INK_RED_MARGIN
    lines = line_strokes(ink, near_trace) & ~red
    # A letter is taken whole, and its halo with it, up to WORD_SPILL px past the word area: Chris's areas
    # are drawn tight round the words, and a fill cut off by an area's straight side leaves a straight seam
    # (KISLEV) and the halo beyond it (its pink specks).
    reach = ndi.binary_dilation(words, iterations=WORD_SPILL + INK_RED_EXTRA)
    # In a word area a line stroke that follows a traced river is river only within LINE_TRACE_BAND px of the
    # trace: a letter it runs into (the italic S at canvas 7181,987, the u at 5024,700) is a letter, and the
    # river through it is redrawn from the trace.
    on_trace = ndi.distance_transform_edt(~trace) <= LINE_TRACE_BAND
    llab, nll = ndi.label(lines & reach, structure=np.ones((3, 3), int))
    traced = np.zeros(nll + 1, bool)
    traced[np.unique(llab[on_trace & (llab > 0)])] = True
    traced[0] = False
    lines &= ~(traced[llab] & ~on_trace)
    glyph = ink & reach & ~lines
    # the drawn coast: on Chris's coast trace where there is one (a letter of an archipelago label stands
    # almost wholly within the mask's coast band), else that band. A navigable river's banks are on the coast
    # trace too, inside the land the closed mask fills: they are a river, not a coast.
    if coast is None:
        coastline = edge
    else:
        coastline = ndi.binary_dilation(coast & ~channel_banks(land, trace), iterations=1)
    g_lab, nl, gl = group_labels(glyph, coastline, land, reach, band)
    lid = g_lab[gl]                                  # label of every glyph pixel (0: none)
    n_land = np.bincount(lid[glyph & land & ~coastline], minlength=nl + 1)
    n_red = np.bincount(lid[glyph & red], minlength=nl + 1)
    n_all = np.bincount(lid[glyph], minlength=nl + 1)
    n_wet = np.bincount(lid[glyph & (coastline | ~land)], minlength=nl + 1)
    erase = (n_land >= LABEL_LAND_MIN) | (n_red > 0.5 * n_all)
    erase[0] = False
    coast_l = erase & (n_wet >= LABEL_LAND_MIN)
    LABEL_STATS.update(labels=nl, erased=int(erase[1:].sum()), coastal=int(coast_l[1:].sum()),
                       sea=int((~erase[1:] & (n_all[1:] > 0)).sum()))
    letters = glyph & erase[lid]
    red_ink = letters & red
    wet = letters & coast_l[lid]
    taken = lines & land & words & ~edge & ndi.binary_dilation(letters, iterations=LETTER_RIVER_NEAR)
    grow = INK_GROW + INK_RED_EXTRA
    coastal = (ndi.distance_transform_edt(~wet) <= grow) & reach if wet.any() else np.zeros(land.shape, bool)
    coast_line = edge & (td > TOPHAT) & ~ndi.binary_dilation(letters, iterations=1) & ~coastal
    # grown by true distance (a disk, not the diamond of repeated cross dilations, which leaves notches
    # between letters where their halo survives); a red letter's JPEG ringing runs wider (pink specks above
    # KISLEV)
    grown = ((ndi.distance_transform_edt(~(letters | taken)) <= INK_GROW) |
             (ndi.distance_transform_edt(~red_ink) <= grow)) & reach & ~coast_line
    grown &= land | coastal
    # a pocket the grown letters close round is part of them (the A of LAND: its bar lies on a grid strip,
    # which is never ink, and its middle sat beyond the grow from either leg)
    holes = ndi.binary_fill_holes(grown) & ~grown
    hl, nh = ndi.label(holes)
    small = np.bincount(hl.ravel(), minlength=nh + 1) <= LETTER_HOLE_MAX
    small[0] = False
    grown |= small[hl]
    return grown, grown & coastal


def river_ends(box, lettering, river, near_area=None):
    """Every river end on the lettering's rim: (point, unit direction into the lettering, width, colour,
    river component id, share of the end's river piece inside `near_area`, or 0 without one)."""
    ring = ndi.binary_dilation(lettering, iterations=2) & ~lettering & river
    elab, m = ndi.label(ndi.binary_dilation(ring, iterations=2), structure=np.ones((3, 3), int))
    elab[~ring] = 0                              # two touches of one river a few px apart are one end
    rlab, _ = ndi.label(river, structure=np.ones((3, 3), int))
    span = np.zeros(rlab.max() + 1)
    for i, s in enumerate(ndi.find_objects(rlab), 1):
        span[i] = np.hypot(s[0].stop - s[0].start, s[1].stop - s[1].start)
    dist = ndi.distance_transform_edt(~lettering)
    half = ndi.distance_transform_edt(river)
    lum = luminance(box)
    h, w = lettering.shape
    ends = []
    for e, sl in enumerate(ndi.find_objects(elab), 1):
        if sl is None:
            continue
        ey, ex = (np.mean(v) for v in np.nonzero(elab[sl] == e))
        ey, ex = ey + sl[0].start, ex + sl[1].start
        comp = np.bincount(rlab[sl][elab[sl] == e]).argmax()
        r = RIVER_END_REACH + 2
        win = (slice(max(int(ey) - r, 0), min(int(ey) + r + 1, h)), slice(max(int(ex) - r, 0), min(int(ex) + r + 1, w)))
        piece = (rlab[win] == comp) & (dist[win] <= RIVER_END_REACH)
        outer = piece & (dist[win] >= RIVER_END_REACH / 2)
        if piece.sum() < RIVER_END_MIN or span[comp] < RIVER_END_SPAN or not outer.any():
            continue                             # a fragment of a letter, not a river
        oy, ox = (np.mean(v) for v in np.nonzero(outer))
        d = np.array([ey - oy - win[0].start, ex - ox - win[1].start])
        if not np.hypot(*d):
            continue
        sk = skeletonize(piece)
        width = max(2 * float(np.median(half[win][sk])) - 1, 1.5) if sk.any() else 2.0
        core = piece & (lum[win] <= np.median(lum[win][piece]))
        share = float(near_area[win][piece].mean()) if near_area is not None else 0.0
        ends.append((np.array([ey, ex]), d / np.hypot(*d), width, np.median(box[win][core], axis=0), comp, share))
    return ends


def area_masks(img, elut, ink):
    """Water and ice: land-side fills of no terrain colour, each bounded by a drawn rim. `img` is the box
    with the letters inpainted away. A pixel is area when its median-3 colour lies within AREA_DIST of a
    sea band or the page (`paper_rgb`), the LUT's non-terrain colours (lake water reads as a sea band,
    polar ice as band 0 or the page); the letters `ink` themselves are never area. Rivers share the water
    colour, so the mask is opened, the letters counted as area so a word does not thin the area it stands
    in, and only components (joined across the letters) with an area pixel AREA_HALF_MIN from its edge
    are kept. Measured on the steppes: the Hunger lake is 3.6 deep, river
    and junction blobs at most 2.8."""
    from skimage.morphology import disk
    pal = np.array([b.rgb for b in elut.bands] + [list(elut.paper_rgb)], np.float32)
    water = np.zeros(len(pal), bool)
    water[:elut.sea_band_count] = water[-1] = True
    med = np.stack([ndi.median_filter(img[:, :, c], size=3) for c in range(3)], -1).astype(np.float32)
    area = np.zeros(img.shape[:2], bool)
    for r0 in range(0, img.shape[0], BLOCK_ROWS):
        d = np.sqrt(((med[r0:r0 + BLOCK_ROWS][:, :, None, :] - pal[None, None]) ** 2).sum(-1))
        area[r0:r0 + BLOCK_ROWS] = water[d.argmin(-1)] & (d.min(-1) <= AREA_DIST)
    area &= ~ink                                 # an inpainted letter is a guess, never evidence
    area &= ndi.binary_dilation(ndi.binary_opening(area | ink, disk(AREA_OPEN)), disk(AREA_OPEN))
    lab, n = ndi.label(area | ink, structure=np.ones((3, 3), int))   # a strip under a word joins the area over it
    deep = np.asarray(ndi.maximum(ndi.distance_transform_edt(area), lab, index=np.arange(n + 1))) >= AREA_HALF_MIN
    deep[0] = False
    return area & deep[lab]


def restore_areas(box, out, lettering, ink, strips, fill_mask, elut, canvas_xy, land_band=None, skip=None):
    """Put back the water and ice a word fill took, and the rim drawn round them (Chris 2026-11-28:
    "restore rims", from the image itself, no tracing). `out` is the inpainted box (float RGB), changed
    in place; `fill_mask` what that fill inpainted.

    A letter only interrupts an area: the drawing between and around its strokes is still there. The
    strokes (grown AREA_INK_GROW for their anti-aliased fringe) are inpainted away first, so neither the
    area colour test (`area_masks`) nor the rim test sees a letter's dark; they and the graticule are the
    unknown pixels. Each known pixel scores 1 in an area, 1/2 on its rim (thin dark within RIM_NEAR of
    the area or of a letter standing in it: a rim often runs along the letters' feet), 0 elsewhere; the
    unknown pixels are seeded by normalized convolution and relaxed to harmonic (AREA_RELAX sweeps), so
    under a stroke the score never passes a rim it meets, and a light gaussian (AREA_SIGMA) makes it
    sub-pixel. Its 1/2 contour runs through the drawn rim wherever it shows (outside the words, 0.05 px
    from the rim's darkness centroid on the steppes ice) and continues it across each letter; deeper than
    AREA_SMOOTH_DEPTH into a word the score is smoothed so the contour bridges strokes without teeth.
    A piece of either side that reaches nothing of its own kind outside the word (a letter's counter)
    joins the side around it. Lettering within AREA_REACH of an area is refilled from one side of the
    contour only: the area side from area pixels, the other from the land beyond the rim, so neither colour
    bleeds across. The rim is drawn anti-aliased along the contour (its signed distance: score less 1/2
    over the score's gradient), in the width and colour of the drawn rim within RIM_STYLE_REACH outside
    the lettering (width as `river_ends` measures a river, colour its darkest RIM_CORE). Returns (rim drawn, footprint refilled,
    area mask, report rows)."""
    import cv2
    h, w = lettering.shape
    letters = ink & lettering
    if AREA_INK_GROW:
        letters = ndi.binary_dilation(letters, iterations=AREA_INK_GROW) & lettering
    bare = cv2.inpaint(box[:, :, ::-1].copy(), letters.astype(np.uint8) * 255, INPAINT_RADIUS, cv2.INPAINT_NS)[:, :, ::-1]
    area = area_masks(bare, elut, letters)
    known = ~(letters | strips)
    td = thin_dark(luminance(bare))
    a_known = area & known
    near_area = ndi.distance_transform_edt(~a_known) <= AREA_REACH
    # A rim may run along a word's foot: within RIM_NEAR of the area or of a letter standing in it.
    red = box[:, :, 0].astype(np.int16) > box[:, :, 2].astype(np.int16) + INK_RED_MARGIN   # a red letter left whole is no rim
    rim = (known & ~area & (td > TOPHAT) & near_area & ~red &
           (ndi.distance_transform_edt(~(a_known | (letters & near_area))) <= RIM_NEAR))
    v = (a_known + 0.5 * rim).astype(np.float64)
    g = lambda m, s: ndi.gaussian_filter(m.astype(np.float64), s)
    k2 = g(known, AREA_SIGMA_WIDE)
    unknown = ~known
    v[unknown] = (g(v * known, AREA_SIGMA_WIDE) / np.maximum(k2, 1e-6))[unknown]
    cross = np.array([[0, 1, 0], [1, 0, 1], [0, 1, 0]], np.float64) / 4
    for _ in range(AREA_RELAX):                  # harmonic under the strokes: never past a rim it meets
        v[unknown] = ndi.convolve(v, cross, mode="nearest")[unknown]
    score = g(v, AREA_SIGMA)
    depth = np.clip(ndi.distance_transform_edt(lettering) / AREA_SMOOTH_DEPTH, 0, 1)
    score = (1 - depth) * score + depth * ndi.gaussian_filter(score, AREA_SMOOTH)
    foot = lettering & (ndi.distance_transform_edt(~a_known) <= AREA_REACH) & (k2 >= AREA_SUPPORT)
    if skip is not None:
        foot &= ~skip                            # a coastal label's water and coast are `redraw_coast`'s
    inside = score > 0.5
    for side, own, flip in ((~inside, known & ~area & ~rim & ~lettering, 0.75), (inside, a_known & ~lettering, 0.25)):
        lab, n = ndi.label(side & lettering, structure=np.ones((3, 3), int))
        ok = np.zeros(n + 1, bool)
        ok[np.unique(lab[ndi.binary_dilation(own, iterations=1)])] = True
        ok[0] = True
        score[ndi.binary_dilation(~ok[lab], iterations=1) & lettering] = flip
    inside = score > 0.5
    gy, gx = np.gradient(score)
    sdist = (score - 0.5) / np.maximum(np.hypot(gy, gx), 0.01)
    src_area = a_known & ~fill_mask
    src_land = known & ~fill_mask & ~ndi.binary_dilation(area | rim, iterations=1)
    rim_px = rim & ~lettering
    rim_drawn = np.zeros((h, w), bool)
    rows = []
    lab, n = ndi.label(ndi.binary_dilation(foot, iterations=2) & lettering, structure=np.ones((3, 3), int))
    pad = AREA_REACH + 3 * INPAINT_RADIUS
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        y0, y1 = max(sl[0].start - pad, 0), min(sl[0].stop + pad, h)
        x0, x1 = max(sl[1].start - pad, 0), min(sl[1].stop + pad, w)
        win = (slice(y0, y1), slice(x0, x1))
        f = (lab[win] == i) & foot[win]
        if not f.any():
            continue
        img = np.clip(np.rint(out[win]), 0, 255).astype(np.uint8)[:, :, ::-1].copy()
        for is_land, side, src in ((False, inside[win], src_area[win]), (True, ~inside[win], src_land[win])):
            t = f & side
            if land_band is not None and is_land:
                t &= ~land_band[win]             # the land side keeps the band fill wherever it gave land
            if t.any() and src.any():
                fill = cv2.inpaint(img, (~src).astype(np.uint8) * 255, INPAINT_RADIUS, cv2.INPAINT_NS)[:, :, ::-1]
                out[win][t] = fill[t]
        rp = rim_px[win] & (ndi.distance_transform_edt(~f) <= RIM_STYLE_REACH)
        width, colour = 0.0, None
        if rp.sum() >= RIVER_END_MIN:
            sk = skeletonize(rp)
            half = ndi.distance_transform_edt(rp)
            width = max(2 * float(np.median(half[sk])) - 1, 1.5) if sk.any() else 2.0
            lum = luminance(box[win])
            colour = np.median(box[win][rp & (lum <= np.quantile(lum[rp], RIM_CORE))], axis=0)
            alpha = np.clip(width / 2 + 0.5 - np.abs(sdist[win]), 0, 1) * f
            out[win] = out[win] * (1 - alpha[..., None]) + colour * alpha[..., None]
            rim_drawn[win] |= alpha > 0.5
        ys, xs = np.nonzero(f)
        lum_a = luminance(box[win][src_area[win]])
        kind = "ice/page" if len(lum_a) and lum_a.mean() >= 195 else "water"
        rows.append((canvas_xy(int(xs.mean()) + x0, int(ys.mean()) + y0), kind, int(f.sum()),
                     int((f & inside[win]).sum()), int((rim_drawn[win] & f).sum()), width, colour))
    return rim_drawn, foot, area, rows


def band_labels(box, unknown, elut):
    """The elevation band of every known pixel: nearest LUT colour (sea bands, land bands, then the page as
    one more label) of a BAND_LABEL_SIGMA gaussian that reads known pixels only, as verify reads bands
    from a blur. Unknown pixels are -1. The painted bands are darker than their swatches, so a label is
    only a partition of the drawing: every colour is taken from same-label pixels, never the swatch."""
    pal = np.array([b.rgb for b in elut.bands] + [list(elut.paper_rgb)], np.float32)
    w = (~unknown).astype(np.float32)
    wb = ndi.gaussian_filter(w, BAND_LABEL_SIGMA)
    blur = np.stack([ndi.gaussian_filter(box[:, :, c].astype(np.float32) * w, BAND_LABEL_SIGMA) for c in range(3)], -1)
    blur /= np.maximum(wb, 1e-3)[..., None]
    lab = np.full(unknown.shape, -1, np.int16)
    for r0 in range(0, lab.shape[0], BLOCK_ROWS):
        lab[r0:r0 + BLOCK_ROWS] = ((blur[r0:r0 + BLOCK_ROWS][:, :, None, :] - pal[None, None]) ** 2).sum(-1).argmin(-1)
    lab[unknown] = -1
    return lab


def band_edge_profiles(box, lab):
    """How the drawing paints the edge between two bands, measured over the whole box: for every known
    pixel, its signed distance to the nearest pixel of another band (negative on the lower band's side,
    half a pixel off the pixel boundary, 0 on the edge) and its colour less its band's plain local colour
    (`band_colour`, sigma BAND_COLOUR_SIGMAS[0]). Binned by pair of bands and distance (EDGE_STEP, out to
    EDGE_REACH); a bin with fewer than EDGE_MIN samples is dropped. Returns {(lo, hi): (centres, mean offset
    (n, 3))}. Measured over the band (step 10): the 0-200 m | 200-500 m edge is drawn with a dark line 1-1.5 px
    inside the lower band, 10-11 lum below its plain colour (200-500 | 500-1000 m: 4-8 lum); the higher
    edges are a soft step with at most a 5-10 lum dip in their edge pixel."""
    n_lab = int(lab.max()) + 1
    bins = np.arange(-EDGE_REACH, EDGE_REACH + EDGE_STEP / 2, EDGE_STEP)
    acc = {}
    img = box.astype(np.float32)
    for a in range(n_lab):
        own = lab == a
        if not own.any():
            continue
        plain = own & (ndi.distance_transform_edt(own) >= BAND_INTERIOR)
        col = band_colour(img, plain, None, BAND_COLOUR_SIGMAS[:1])
        dist, (iy, ix) = ndi.distance_transform_edt(own, return_indices=True)
        sel = own & (dist <= EDGE_REACH + 0.5) & np.isfinite(col[:, :, 0])
        other = lab[iy[sel], ix[sel]]
        ok = other >= 0                          # an edge against an unknown pixel tells nothing
        d = dist[sel][ok] - 0.5
        b = other[ok]
        off = img[sel][ok] - col[sel][ok]
        sd = np.where(a < b, -d, d)
        k = np.rint((sd + EDGE_REACH) / EDGE_STEP).astype(int)
        good = (k >= 0) & (k < len(bins))
        for bb in np.unique(b[good]):
            m = good & (b == bb)
            key = (min(a, int(bb)), max(a, int(bb)))
            s, n = acc.setdefault(key, (np.zeros((len(bins), 3)), np.zeros(len(bins))))
            np.add.at(s, k[m], off[m])
            np.add.at(n, k[m], 1)
    out = {}
    for key, (s, n) in acc.items():
        keep = n >= EDGE_MIN
        if keep.sum() >= 2:
            out[key] = (bins[keep], s[keep] / n[keep, None])
    return out


def band_colour(img, plain, where, sigmas):
    """Local colour of the `plain` pixels (normalized gaussian), from the first sigma whose support at a
    pixel reaches BAND_COLOUR_MIN; NaN where none does. `where` limits the pixels it is wanted at (None: all)."""
    out = np.full(img.shape, np.nan, np.float32)
    need = np.ones(plain.shape, bool) if where is None else where.copy()
    w = plain.astype(np.float32)
    for s in sigmas:
        if not need.any():
            break
        wb = ndi.gaussian_filter(w, s)
        ok = need & (wb >= BAND_COLOUR_MIN)
        for c in range(3):
            out[:, :, c][ok] = (ndi.gaussian_filter(img[:, :, c] * w, s)[ok] / wb[ok])
        need &= ~ok
    return out


def band_fill(box, footprint, unknown, lab, profiles):
    """Fill `footprint` (the lettering) by carrying the band field across it (Chris 2026-11-28: "carry the
    hypsometric band field across the word, then colour by band and redraw band edges").

    Per word (its footprint grown BAND_WORD_PAD), each band present in the known drawing around it gets a score,
    1 on its own known pixels and 0 on the others, made harmonic over the unknown pixels (the footprint,
    and the ink, rivers and grid strips about it: a direct sparse solve of the 5-point Laplacian, one
    factorization for all bands); a hidden pixel takes the band of its highest score, so every band edge
    that enters the word runs on through it and meets the other edges in Y-junctions, never through an
    invented intermediate band. Its signed distance to the edge with its runner-up band is the score
    difference over that difference's gradient. Its colour is the local plain colour of each of the two
    bands (`band_colour`: same-band pixels at least BAND_INTERIOR from another band, nearest support first),
    blended over the pixel across the edge, plus the edge profile the drawing itself paints at that
    distance between that pair of bands (`band_edge_profiles`), so the drawn edge line, halo and softness
    continue through the word. Returns (filled box as float RGB, label of each footprint pixel (-1 elsewhere),
    the footprint pixels trusted as evidence)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.linalg import splu
    img = box.astype(np.float64)
    out = img.copy()
    flab = np.full(lab.shape, -1, np.int16)
    trusted_all = np.zeros(lab.shape, bool)      # the drawing between strokes that passed as evidence
    h, w = lab.shape
    # the drawing's grain (hatch, JPEG speckle): known pixels less their gaussian, read on plain band pixels
    src_ok = ~unknown & ~footprint & (lab >= 0)
    edge = (ndi.minimum_filter(lab, 3) != lab) | (ndi.maximum_filter(lab, 3) != lab)
    src_ok &= ndi.distance_transform_edt(~edge) > BAND_TEXTURE_CLEAR   # never the drawn edge line beside a band edge
    wk = src_ok.astype(np.float32)
    wkb = np.maximum(ndi.gaussian_filter(wk, BAND_TEXTURE_SIGMA), 1e-3)
    grain = np.stack([box[:, :, ch] - ndi.gaussian_filter(box[:, :, ch].astype(np.float32) * wk, BAND_TEXTURE_SIGMA) / wkb
                      for ch in range(3)], -1)
    grain = np.clip(grain, -BAND_TEXTURE_MAX, BAND_TEXTURE_MAX)
    del wk, wkb
    comp, n = ndi.label(ndi.binary_dilation(footprint, iterations=BAND_WORD_PAD), structure=np.ones((3, 3), int))
    prof = {k: (c_, np.asarray(v, np.float64)) for k, (c_, v) in profiles.items()}
    for i, sl in enumerate(ndi.find_objects(comp), 1):
        y0, y1 = max(sl[0].start - 1, 0), min(sl[0].stop + 1, h)
        x0, x1 = max(sl[1].start - 1, 0), min(sl[1].stop + 1, w)
        win = (slice(y0, y1), slice(x0, x1))
        inwin = comp[win] == i
        f = footprint[win] & inwin
        if not f.any():
            continue
        L = lab[win]
        unk = (unknown[win] | (L < 0)) & inwin   # the drawing between a word's strokes is evidence too...
        outside = inwin & ~f & ~unk
        cnt = np.bincount(L[outside].astype(np.int64), minlength=lab.max() + 1)
        around = np.flatnonzero(cnt >= max(BAND_EVIDENCE_MIN, BAND_EVIDENCE_SHARE * outside.sum()))
        if not len(around):
            continue
        cols_ = {}
        for k in around:                         # each band's plain local colour, from outside the word only
            own = outside & (L == k)
            plain = own & (ndi.distance_transform_edt(own) >= BAND_INTERIOR)
            cc = band_colour(img[win].astype(np.float32), plain if plain.any() else own, inwin, BAND_COLOUR_SIGMAS)
            miss = np.isnan(cc[:, :, 0]) & inwin
            cc[miss] = img[win][own].mean(0)
            cols_[k] = cc.astype(np.float64)
        # ...but only of a band the drawing around the word has, in about that band's colour: a counter or a
        # halo the stroke tints reads as some other band, or as this one in the wrong colour
        trusted = np.zeros(f.shape, bool)
        for k in around:
            m = f & ~unk & (L == k)
            trusted[m] = np.sqrt(((img[win][m] - cols_[k][m]) ** 2).sum(-1)) <= BAND_EVIDENCE_DIST
        unk |= (f & ~trusted) | (inwin & ~np.isin(L, around))   # a band too rare around the word is noise
        # and a speck of evidence between strokes, cut off from its band outside, is noise too
        ev = f & ~unk
        for k in np.unique(L[ev]):
            elab, ne = ndi.label(ev & (L == k))
            if not ne:
                continue
            size = np.bincount(elab.ravel(), minlength=ne + 1)
            joined = np.zeros(ne + 1, bool)
            joined[np.unique(elab[ndi.binary_dilation(outside & (L == k), iterations=1) & (elab > 0)])] = True
            small = (size < BAND_EVIDENCE_AREA) & ~joined
            small[0] = False
            unk |= small[elab]
        known = inwin & ~unk
        trusted_all[win] |= f & known
        bands = np.unique(L[known & ndi.binary_dilation(unk, iterations=2)])
        bands = bands[bands >= 0]
        if not len(bands):
            continue
        # sparse Laplacian over the unknown pixels; known neighbours go to the right-hand side
        idx = -np.ones(unk.shape, np.int64)
        uy, ux = np.nonzero(unk)
        idx[uy, ux] = np.arange(len(uy))
        rows, cols, deg = [], [], np.zeros(len(uy))
        rhs = np.zeros((len(uy), len(bands)))
        onehot = (L[..., None] == bands[None, None, :]).astype(np.float64)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = uy + dy, ux + dx
            ok = (ny >= 0) & (nx >= 0) & (ny < unk.shape[0]) & (nx < unk.shape[1])
            ok[ok] &= inwin[ny[ok], nx[ok]]
            deg += ok
            j = np.flatnonzero(ok)
            nu = unk[ny[j], nx[j]]
            rows.append(j[nu]); cols.append(idx[ny[j[nu]], nx[j[nu]]])
            kn = j[~nu]
            rhs[kn] += onehot[ny[kn], nx[kn]]
        r, c_ = np.concatenate(rows), np.concatenate(cols)
        A = coo_matrix((-np.ones(len(r)), (r, c_)), shape=(len(uy),) * 2).tocsc()
        A = A + coo_matrix((deg + 1e-9, (np.arange(len(uy)),) * 2), shape=(len(uy),) * 2).tocsc()
        sol = splu(A).solve(rhs)
        S = onehot.copy()
        S[uy, ux] = sol
        S = ndi.gaussian_filter(S, (BAND_SCORE_SIGMA, BAND_SCORE_SIGMA, 0))   # sub-pixel edges; no lone-pixel bands
        Gy, Gx = np.gradient(S, axis=(0, 1))
        order = np.argsort(-S, axis=-1)
        fy, fx = np.nonzero(f)
        ka = order[fy, fx, 0]
        kb = order[fy, fx, 1] if len(bands) > 1 else ka
        a, b = bands[ka], bands[kb]
        e = S[fy, fx, ka] - S[fy, fx, kb]
        gy = Gy[fy, fx, ka] - Gy[fy, fx, kb]
        gx = Gx[fy, fx, ka] - Gx[fy, fx, kb]
        dist = e / np.maximum(np.hypot(gy, gx), 1e-6)
        dist[a == b] = 1e3
        lo, hi = np.minimum(a, b), np.maximum(a, b)
        sd = np.where(a == hi, dist, -dist)     # signed: negative on the lower band's side of the edge
        c_lo = np.zeros((len(fy), 3))
        c_hi = np.zeros((len(fy), 3))
        for k in np.unique(np.concatenate([lo, hi])):
            m = lo == k
            c_lo[m] = cols_[k][fy[m], fx[m]]
            m = hi == k
            c_hi[m] = cols_[k][fy[m], fx[m]]
        t = np.clip(sd + 0.5, 0, 1)[:, None]
        colour = (1 - t) * c_lo + t * c_hi
        for key in set(zip(lo.tolist(), hi.tolist())):
            if key not in prof or key[0] == key[1]:
                continue
            m = (lo == key[0]) & (hi == key[1])
            cen, off = prof[key]
            s_ = np.clip(sd[m], cen[0], cen[-1])
            colour[m] += np.stack([np.interp(s_, cen, off[:, ch]) for ch in range(3)], -1) * \
                (np.abs(sd[m]) <= EDGE_REACH + EDGE_STEP)[:, None]
        # grain copied from the same band beside the word, one patch per piece of band: each piece takes the
        # shift (from rings of TEXTURE_SHIFTS) that lands most of it on plain pixels of its band, its leftover
        # pixels the next best, and so on; a shift maps distinct pixels to distinct sources (no smear) and a
        # whole piece shares one, so the grain has no seams fanning out from the word's rim
        tex = np.zeros((len(fy), 3))
        A = np.full(f.shape, -1, np.int16)
        A[fy, fx] = a
        pos = -np.ones(f.shape, np.int64)
        pos[fy, fx] = np.arange(len(fy))
        for k in np.unique(a):
            plab, npc = ndi.label(A == k, structure=np.ones((3, 3), int))
            for pi in range(1, npc + 1):
                py, px = np.nonzero(plab == pi)
                todo = np.arange(len(py))
                while len(todo):
                    # score every shift on up to TEXTURE_PROBE of the piece's pixels at once
                    pr = todo[:: max(len(todo) // TEXTURE_PROBE, 1)]
                    sy, sx = py[pr][None] + y0 + SHIFT_DY[:, None], px[pr][None] + x0 + SHIFT_DX[:, None]
                    inb = (sy >= 0) & (sx >= 0) & (sy < h) & (sx < w)
                    sy, sx = np.where(inb, sy, 0), np.where(inb, sx, 0)
                    score = (inb & src_ok[sy, sx] & (lab[sy, sx] == k)).sum(1)
                    if not score.max():
                        break
                    j = int(np.flatnonzero(score >= 0.9 * score.max())[0])   # the shortest near-best shift
                    best_d = (int(SHIFT_DY[j]), int(SHIFT_DX[j]))
                    sy, sx = py[todo] + y0 + best_d[0], px[todo] + x0 + best_d[1]
                    best_ok = (sy >= 0) & (sx >= 0) & (sy < h) & (sx < w)
                    best_ok[best_ok] &= src_ok[sy[best_ok], sx[best_ok]] & (lab[sy[best_ok], sx[best_ok]] == k)
                    if not best_ok.any():
                        break
                    t = todo[best_ok]
                    tex[pos[py[t], px[t]]] = grain[py[t] + y0 + best_d[0], px[t] + x0 + best_d[1]]
                    todo = todo[~best_ok]
        colour += tex * np.clip(np.abs(sd) - 0.5, 0, 1)[:, None]
        out[win][fy, fx] = colour
        flab[win][fy, fx] = a
    return out, flab, trusted_all


def texture_fill(box, footprint, unknown, lab, flab, keep_px=None, side=None, band_weight=TEXTURE_BAND_WEIGHT,
                 shore=None, strips=None):
    """Exemplar fill (Criminisi-style, deterministic) of `footprint`, guided by the band field `band_fill`
    carried across it: the drawing round a word is fine mottle and stripes as often as clear bands, and
    flat band colour over a whole word reads as a pale blotch (TROLL COUNTRY, SHARPSTONE DESERT, the Isle
    of Great Beasts). The front pixel whose TEXTURE_PATCH patch knows most is filled first; its patch is
    matched (`cv2.matchTemplate`, squared difference) within TEXTURE_SEARCH px against every patch of
    plain drawing (no ink, river, grid or word in it), on the colours it knows (the drawing round the word,
    the drawing between its strokes and what is already filled) and on the band of every pixel (the band
    field, weighted TEXTURE_BAND_WEIGHT per band of difference), and the best patch's pixels fill its
    unfilled ones. So band edges run where the band field puts them, drawn with real edge lines and grain,
    and mottle comes in as mottle. `side` (land or water) limits the sources and the matched colours to one
    side of a coast, so the sea under a label is filled from the sea round it and the land from the land;
    `shore` (signed px from the coast) is matched too (TEXTURE_SHORE_WEIGHT per px), so a patch next to the
    coast comes from as near the coast and brings its shelf and halo with it. Returns the filled box (float
    RGB)."""
    import cv2
    h, w = footprint.shape
    r = TEXTURE_PATCH // 2
    img = box.astype(np.float32).copy()
    guide = np.where(footprint, flab, lab).astype(np.float32)
    has_band = guide >= 0
    if side is None:
        side = np.ones(footprint.shape, bool)
    plain = ~unknown & ~footprint & side
    # a source patch is plain drawing throughout and clear of the word by TEXTURE_SOURCE_CLEAR px: a dark
    # word's pale JPEG halo reaches past its footprint, and copied in it came back as pale tiles (GORGON'S LAND)
    clear = plain & (ndi.distance_transform_edt(~footprint) > TEXTURE_SOURCE_CLEAR)
    if strips is not None:   # nor a grid line's shoulders: copied in they are vertical stripes (KISLEV)
        clear &= ndi.distance_transform_edt(~strips) > TEXTURE_STRIP_CLEAR
    valid = ndi.minimum_filter(clear, size=TEXTURE_PATCH, mode="constant", cval=False)
    evidence = footprint & ~unknown & (lab >= 0) & (lab == flab) & side
    if keep_px is None:
        keep_px = np.zeros(footprint.shape, bool)
    data = plain | evidence                      # colours a template may be matched on
    filled = ~footprint | keep_px                # nothing outside a word, nor the drawing kept in it, is written
    conf = (plain | keep_px).astype(np.float32) + 0.5 * (evidence & ~keep_px)
    sh = np.zeros(footprint.shape, np.float32) if shore is None else shore.astype(np.float32) * TEXTURE_SHORE_WEIGHT
    src4 = np.dstack([img, guide * band_weight, sh]).astype(np.float32)
    comp, n = ndi.label(ndi.binary_dilation(footprint, iterations=2), structure=np.ones((3, 3), int))
    src_id = np.full(footprint.shape, -1, np.int64)   # which copy each filled pixel came from
    copies = 0
    pad = TEXTURE_SEARCH + r
    k3 = np.ones((TEXTURE_PATCH, TEXTURE_PATCH), np.float32) / TEXTURE_PATCH ** 2
    for i, sl in enumerate(ndi.find_objects(comp), 1):
        y0, y1 = max(sl[0].start - pad, 0), min(sl[0].stop + pad, h)
        x0, x1 = max(sl[1].start - pad, 0), min(sl[1].stop + pad, w)
        todo = footprint[y0:y1, x0:x1] & ~keep_px[y0:y1, x0:x1] & (comp[y0:y1, x0:x1] == i)
        while todo.any():
            fl = filled[y0:y1, x0:x1]
            front = todo & ndi.binary_dilation(fl | data[y0:y1, x0:x1], structure=np.ones((3, 3), bool))
            if not front.any():
                front = todo
            pri = cv2.filter2D(conf[y0:y1, x0:x1], -1, k3, borderType=cv2.BORDER_CONSTANT)
            pri = np.where(front, pri, -1)
            py, px = np.unravel_index(int(np.argmax(pri)), pri.shape)
            py, px = py + y0, px + x0
            ty0, tx0 = py - r, px - r
            if ty0 < 0 or tx0 < 0 or ty0 + TEXTURE_PATCH > h or tx0 + TEXTURE_PATCH > w:
                todo[py - y0, px - x0] = False   # at the box edge: leave the band fill
                filled[py, px] = True
                continue
            tp = (slice(ty0, ty0 + TEXTURE_PATCH), slice(tx0, tx0 + TEXTURE_PATCH))
            known = (data[tp] | filled[tp]) & ~(footprint[tp] & ~filled[tp] & ~evidence[tp])
            tmpl = src4[tp].copy()
            mask = np.dstack([known] * 3 + [has_band[tp], np.ones(known.shape, bool)]).astype(np.float32)
            sy0, sy1 = max(py - TEXTURE_SEARCH - r, 0), min(py + TEXTURE_SEARCH + r + 1, h)
            sx0, sx1 = max(px - TEXTURE_SEARCH - r, 0), min(px + TEXTURE_SEARCH + r + 1, w)
            res = cv2.matchTemplate(src4[sy0:sy1, sx0:sx1], tmpl, cv2.TM_SQDIFF, mask=mask)
            ok = valid[sy0 + r:sy1 - r, sx0 + r:sx1 - r]
            res = np.where(ok, res, np.inf)
            if not np.isfinite(res).any():
                todo[py - y0, px - x0] = False
                filled[py, px] = True
                continue
            by, bx = np.unravel_index(int(np.argmin(res)), res.shape)
            sp = (slice(sy0 + by, sy0 + by + TEXTURE_PATCH), slice(sx0 + bx, sx0 + bx + TEXTURE_PATCH))
            put = footprint[tp] & ~filled[tp]
            img[tp][put] = box[sp][put]
            src_id[tp][put] = copies
            copies += 1
            src4[tp][put] = np.dstack([box[sp].astype(np.float32), src4[tp][:, :, 3:]])[put]
            c0 = float((conf[tp] * known).sum() / TEXTURE_PATCH ** 2)
            conf[tp][put] = c0
            filled[tp] |= put
            todo[ty0 - y0:ty0 - y0 + TEXTURE_PATCH, tx0 - x0:tx0 - x0 + TEXTURE_PATCH] &= ~put
    # A copy whose colour differs from its neighbours' shows as a square tile with hard edges (GORGON'S LAND):
    # where the local mean (gaussian TEXTURE_SEAM_SIGMA) steps by more than TEXTURE_SEAM_STEP across a seam
    # between copies, the local mean there is replaced by a wider one (2x the sigma). Only the mean moves: the
    # copied grain stays, so a stippled desert stays stippled (a plain blur of the seams smoothed it away).
    low = np.stack([ndi.gaussian_filter(img[:, :, ch], TEXTURE_SEAM_SIGMA) for ch in range(3)], -1)
    lum_low = luminance(low)
    seam = np.zeros(footprint.shape, bool)
    for ax in (0, 1):
        a = np.take(src_id, np.arange(1, src_id.shape[ax]), axis=ax)
        b = np.take(src_id, np.arange(0, src_id.shape[ax] - 1), axis=ax)
        la = np.take(lum_low, np.arange(1, src_id.shape[ax]), axis=ax)
        lb = np.take(lum_low, np.arange(0, src_id.shape[ax] - 1), axis=ax)
        d = (a != b) & (a >= 0) & (b >= 0) & (np.abs(la - lb) > TEXTURE_SEAM_STEP)
        if ax == 0:
            seam[1:] |= d
            seam[:-1] |= d
        else:
            seam[:, 1:] |= d
            seam[:, :-1] |= d
    seam = ndi.binary_dilation(seam, iterations=2) & footprint
    if seam.any():
        wide = np.stack([ndi.gaussian_filter(img[:, :, ch], 2 * TEXTURE_SEAM_SIGMA) for ch in range(3)], -1)
        img[seam] += (wide - low)[seam]
    # The copies meet the drawing round the word along the word's outline, a straight line under capitals:
    # where the band is the same on both sides but the copied colour is not (KISLEV's greyer lowland under
    # paler drawing), the outline shows as a seam. Each copied pixel on the outline takes the difference
    # between the local mean of the drawing beside it and that of the copies (gaussian TEXTURE_EDGE_SIGMA),
    # and the difference is spread into the word fading to nothing TEXTURE_EDGE_REACH px in: only the mean
    # moves, the copied grain stays.
    copied = src_id >= 0
    if copied.any():
        for sl in ndi.find_objects(ndi.label(ndi.binary_dilation(copied, iterations=2), structure=np.ones((3, 3), int))[0]):
            pad_e = TEXTURE_EDGE_REACH + 3 * int(TEXTURE_EDGE_SIGMA) + 2
            win = tuple(slice(max(a_.start - pad_e, 0), min(a_.stop + pad_e, n_)) for a_, n_ in zip(sl, (h, w)))
            # the drawing beside it, but not the coast's line, shelf and halo: drawn on either side of the
            # land mask's edge, they would tint a land fill blue (TROLL COUNTRY) or a sea fill brown
            cp, pl, im_ = copied[win], plain[win] & ndi.binary_erosion(side[win], iterations=TEXTURE_EDGE_SHORE), img[win]
            if not pl.any():
                continue
            dist, (ny, nx) = ndi.distance_transform_edt(~pl, return_indices=True)
            beside = lab[win][ny, nx]                 # the band beside it in the drawing is its own (or none:
            same = (guide[win] == beside) | (beside < 0)   # hatch too mottled to read as a band)
            rim = cp & (dist <= 1.5) & same
            if not rim.any():
                continue
            g = lambda a_: ndi.gaussian_filter(a_.astype(np.float32), TEXTURE_EDGE_SIGMA)
            wk, wc = np.maximum(g(pl), 1e-3), np.maximum(g(cp), 1e-3)
            delta = np.stack([g(im_[:, :, ch] * pl) / wk - g(im_[:, :, ch] * cp) / wc for ch in range(3)], -1)
            delta[~rim] = 0
            wr = np.maximum(g(rim), 1e-3)
            spread = np.stack([g(delta[:, :, ch]) / wr for ch in range(3)], -1)
            fade = np.clip(1 - (dist - 1) / TEXTURE_EDGE_REACH, 0, 1) * (g(rim) > 0.02)
            m = cp & same
            im_[m] += (spread * fade[..., None])[m]
            img[win] = im_
    return img.astype(np.float64)


def redraw_coast(box, out, coastal, lettering, land, coast, coast_pts, canvas_xy, banks=None):
    """Redraw the drawn coast through each coastal label to the drawing's own cross-section (`out` changed in
    place; returns the mask of pixels the redraw darkened).

    Chris's coast trace (the `coasts` layer, 1 px, pushed to globe px as exact points; a navigable river's
    banks, `banks`, left out) is the authority on where the coast runs under the letters. Every pixel near a
    label gets a signed distance to the nearest trace point (positive on land). The drawn coast's mean colour
    at each distance (bins of COAST_STEP px out to COAST_REACH, both sides) is read off the drawing round the
    label, within RIM_STYLE_REACH px of it (COAST_FAR_REACH where too little coast is drawn that near), and
    so is the filled label's; the difference is added to the label's pixels, tapered over the last px, so
    the label shows the same mean cross-section (line, shelf and halo) as the coast beside it, and the fill's
    own grain stays. A label pixel within COAST_OLD_NEAR px of a coast line drawn just outside the label off the
    trace (more than COAST_OLD_OFF px from it) is not darkened again: no double line where they part. Where the
    land/sea mask's edge inside a label has no trace within COAST_TRACE_GAP px the distance is taken to that
    edge instead, and the gap is printed by canvas position. Each label's remaining mismatch (mean absolute
    luminance difference between the profiles inside and outside) is kept in COAST_PROFILE for verify."""
    from scipy.spatial import cKDTree
    h, w = coastal.shape
    drawn = np.zeros((h, w), bool)
    lum = luminance(box)
    tr = coast.copy() if coast is not None else np.zeros((h, w), bool)
    pts = coast_pts if coast_pts is not None else np.zeros((0, 2))
    if banks is not None:
        tr &= ~banks
        if len(pts):
            ip = np.clip(np.rint(pts).astype(int), 0, [h - 1, w - 1])
            pts = pts[~banks[ip[:, 0], ip[:, 1]]]
    # a coast line drawn outside the label away from the trace (where the drawing and the trace part)
    dark_old = (thin_dark(lum) > TOPHAT) & ~lettering & (ndi.distance_transform_edt(~tr) > COAST_OLD_OFF)
    edge = (land ^ ndi.binary_erosion(land)) | (~land & ndi.binary_dilation(land))
    gap = edge & coastal & (ndi.distance_transform_edt(~tr) > COAST_TRACE_GAP)
    d_mask = np.maximum(np.abs(ndi.distance_transform_edt(land) - ndi.distance_transform_edt(~land)) - 0.5, 0)
    bins = np.arange(-COAST_REACH, COAST_REACH + COAST_STEP / 2, COAST_STEP)
    lab, n = ndi.label(ndi.binary_dilation(coastal, iterations=2), structure=np.ones((3, 3), int))
    pad = int(COAST_FAR_REACH + COAST_REACH + 2)
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        y0, y1 = max(sl[0].start - pad, 0), min(sl[0].stop + pad, h)
        x0, x1 = max(sl[1].start - pad, 0), min(sl[1].stop + pad, w)
        win = (slice(y0, y1), slice(x0, x1))
        f = (lab[win] == i) & coastal[win]
        if not f.any():
            continue
        xy = canvas_xy(int(np.nonzero(f)[1].mean()) + x0, int(np.nonzero(f)[0].mean()) + y0)
        gy, gx = np.mgrid[y0:y1, x0:x1]
        sel = (pts[:, 0] >= y0 - 6) & (pts[:, 0] < y1 + 6) & (pts[:, 1] >= x0 - 6) & (pts[:, 1] < x1 + 6) if len(pts) else np.zeros(0, bool)
        dist = np.full(f.shape, np.inf)
        if sel.any():
            dist = cKDTree(pts[sel]).query(np.stack([gy.ravel(), gx.ravel()], 1).astype(np.float64))[0].reshape(f.shape)
        g = gap[win] & f
        if g.any():                                  # no trace there: the mask's own edge
            gz = ndi.binary_dilation(g, iterations=int(COAST_REACH))
            dist = np.where(gz, np.minimum(dist, d_mask[win]), dist)
            ys, xs = np.nonzero(g)
            print(f"  coast trace gap near canvas {canvas_xy(int(xs.mean()) + x0, int(ys.mean()) + y0)}: "
                  f"{int(g.sum())} edge px measured to the land/sea mask", flush=True)
        sd = np.where(land[win], dist, -dist)
        k = np.rint((sd + COAST_REACH) / COAST_STEP).astype(int)
        inb = (np.abs(sd) <= COAST_REACH + COAST_STEP / 2) & (k >= 0) & (k < len(bins))
        img = box[win].astype(np.float64)
        prof_out = None
        for reach in (RIM_STYLE_REACH, COAST_FAR_REACH):
            src = inb & ~lettering[win] & (ndi.distance_transform_edt(~f) <= reach)
            cnt = np.bincount(k[src], minlength=len(bins))
            if (cnt >= COAST_MIN).sum() >= 0.75 * len(bins):
                prof_out = np.stack([np.bincount(k[src], weights=img[src][:, ch], minlength=len(bins)) for ch in range(3)], -1)
                prof_out = prof_out / np.maximum(cnt, 1)[:, None]
                ok_out = cnt >= COAST_MIN
                break
        if prof_out is None:
            print(f"  coast redraw near canvas {xy}: no drawn coast within {COAST_FAR_REACH} px to measure, none drawn",
                  flush=True)
            continue
        cur = out[win]
        tgt = f & inb
        cnt_in = np.bincount(k[tgt], minlength=len(bins))
        prof_in = np.stack([np.bincount(k[tgt], weights=cur[tgt][:, ch], minlength=len(bins)) for ch in range(3)], -1)
        prof_in = prof_in / np.maximum(cnt_in, 1)[:, None]
        ok = ok_out & (cnt_in > 0)
        if ok.sum() < 2:
            continue
        corr = prof_out - prof_in
        c_px = np.stack([np.interp(sd[tgt], bins[ok], corr[ok][:, ch]) for ch in range(3)], -1)
        taper = np.clip(COAST_REACH + COAST_STEP / 2 - np.abs(sd[tgt]), 0, 1)
        old = ndi.distance_transform_edt(~(dark_old[win] & ~f))[tgt]
        darken = luminance(c_px.astype(np.float32)) < 0
        keep_old = np.clip(old / COAST_OLD_NEAR, 0, 1)   # no second line beside one already drawn
        wgt = taper * np.where(darken, keep_old, 1.0)
        before = luminance(cur[tgt].astype(np.float32))
        cur[tgt] = cur[tgt] + c_px * wgt[:, None]
        out[win] = cur
        after = luminance(cur[tgt].astype(np.float32))
        dw = np.zeros(f.shape, bool)
        dw[tgt] = after < before - COAST_DRAWN_DROP
        drawn[win] |= dw
        # verify: the mismatch left between the label's cross-section and the drawing's
        prof_in2 = np.bincount(k[tgt], weights=after, minlength=len(bins)) / np.maximum(cnt_in, 1)
        lo = luminance(prof_out.astype(np.float32))
        mis = float(np.abs(prof_in2[ok] - lo[ok]).mean())
        COAST_PROFILE.append((xy, mis, float(np.abs(luminance(prof_in.astype(np.float32))[ok] - lo[ok]).mean())))
        print(f"  coast redraw near canvas {xy}: line {lo[np.argmin(np.abs(bins))]:.0f} lum against "
              f"{lo[0]:.0f}|{lo[-1]:.0f} at {COAST_REACH:.0f} px; profile mismatch {COAST_PROFILE[-1][2]:.1f} -> {mis:.1f}",
              flush=True)
    return drawn


def match_river_profiles(box, out, zone, lettering, trace, pts, canvas_xy):
    """Bring each river redrawn through a word to the drawn river's own cross-section (`out` changed in place;
    returns the mask of pixels it darkened).

    Every pixel near the river trace gets its distance to the nearest trace point; the drawn river's mean
    colour at each distance (bins of RIVER_PROF_STEP px out to RIVER_PROF_REACH) is read off the drawing within
    RIM_STYLE_REACH px outside the word, and the redrawn river's inside it, and the difference is added to the
    word's pixels, tapered over the last px: the redrawn river has the weight, darkness and halo of its own
    continuation (KISLEV's came out a pale hairline from a width-and-colour redraw). Each piece's remaining
    mismatch (mean absolute luminance difference) is kept in RIVER_PROFILE for verify."""
    from scipy.spatial import cKDTree
    h, w = zone.shape
    drawn = np.zeros((h, w), bool)
    if not len(pts):
        return drawn
    bins = np.arange(0, RIVER_PROF_REACH + RIVER_PROF_STEP / 2, RIVER_PROF_STEP)
    near = ndi.distance_transform_edt(~zone) <= RIVER_END_REACH
    lab, n = ndi.label(ndi.binary_dilation(trace, iterations=1) & near, structure=np.ones((3, 3), int))
    pad = RIM_STYLE_REACH + int(RIVER_PROF_REACH) + 2
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        if sl is None or not (zone[sl] & (lab[sl] == i)).any():
            continue
        y0, y1 = max(sl[0].start - pad, 0), min(sl[0].stop + pad, h)
        x0, x1 = max(sl[1].start - pad, 0), min(sl[1].stop + pad, w)
        win = (slice(y0, y1), slice(x0, x1))
        sel = (pts[:, 0] >= y0 - 4) & (pts[:, 0] < y1 + 4) & (pts[:, 1] >= x0 - 4) & (pts[:, 1] < x1 + 4)
        if sel.sum() < 2:
            continue
        gy, gx = np.mgrid[y0:y1, x0:x1]
        dist = cKDTree(pts[sel]).query(np.stack([gy.ravel(), gx.ravel()], 1).astype(np.float64))[0].reshape(gy.shape)
        k = np.rint(dist / RIVER_PROF_STEP).astype(int)
        inb = k < len(bins)
        z = zone[win]
        f = z & inb & ndi.binary_dilation(lab[win] == i, iterations=int(RIVER_PROF_REACH) + 1)
        # Outside the word the drawing is measured from its own line's centre, not from the trace: the trace
        # runs up to a px off the drawn line, and measured from it the line smears into its halo, reading
        # lighter at the centre and wider (a match to that widens the redraw and greys the land beside it).
        img = box[win].astype(np.float64)
        side = ~lettering[win] & ~z & (ndi.distance_transform_edt(~z) <= RIM_STYLE_REACH)
        line = skeletonize((thin_dark(luminance(img)) > TOPHAT) & (dist <= RIVER_LINE_NEAR) & side)
        if line.sum() >= RIVER_PROF_MIN:
            k_o = np.rint(ndi.distance_transform_edt(~line) / RIVER_PROF_STEP).astype(int)
        else:
            k_o = k
        src = (k_o < len(bins)) & (dist <= RIVER_PROF_REACH + 1) & side
        k_o = np.minimum(k_o, len(bins) - 1)
        cnt_o = np.bincount(k_o[src], minlength=len(bins))
        good = cnt_o >= RIVER_PROF_MIN               # pixel distances to a skeleton skip some bins (none is 0.5)
        if good.sum() < 3 or bins[good].max() < RIVER_PROF_REACH - 1 or not f.any():
            continue
        raw = np.stack([np.bincount(k_o[src], weights=img[src][:, ch], minlength=len(bins)) for ch in range(3)], -1)
        raw /= np.maximum(cnt_o, 1)[:, None]
        prof_out = np.stack([np.interp(bins, bins[good], raw[good][:, ch]) for ch in range(3)], -1)
        cnt = np.where(bins <= bins[good].max(), RIVER_PROF_MIN, 0)
        cur = out[win]
        cnt_in = np.bincount(k[f], minlength=len(bins))
        prof_in = np.stack([np.bincount(k[f], weights=cur[f][:, ch], minlength=len(bins)) for ch in range(3)], -1)
        prof_in /= np.maximum(cnt_in, 1)[:, None]
        ok = (cnt >= RIVER_PROF_MIN) & (cnt_in > 0)
        if ok.sum() < 2:
            continue
        corr = prof_out - prof_in
        # The line itself (within RIVER_CORE_KEEP px of the trace) is only ever darkened and the land beside it
        # only ever lightened: a redrawn river must not come out fainter than its own continuation (the drawn
        # river next to a word is often paled by the word's halo), nor wider (a darkened shoulder greys the
        # land beside it into the water's colour).
        lum_c = luminance(corr.astype(np.float32)[None])[0]
        corr[(bins <= RIVER_CORE_KEEP) & (lum_c > 0)] = 0
        corr[(bins > RIVER_CORE_KEEP) & (lum_c < 0)] = 0
        c_px = np.stack([np.interp(dist[f], bins[ok], corr[ok][:, ch]) for ch in range(3)], -1)
        taper = np.clip(RIVER_PROF_REACH + RIVER_PROF_STEP / 2 - dist[f], 0, 1)
        before = luminance(cur[f].astype(np.float32))
        cur[f] = cur[f] + c_px * taper[:, None]
        out[win] = cur
        after = luminance(cur[f].astype(np.float32))
        dw = np.zeros(z.shape, bool)
        dw[f] = after < before - COAST_DRAWN_DROP
        drawn[win] |= dw
        lo = luminance(prof_out.astype(np.float32))
        prof_in2 = np.bincount(k[f], weights=after, minlength=len(bins)) / np.maximum(cnt_in, 1)
        ys, xs = np.nonzero(f)
        RIVER_PROFILE.append((canvas_xy(int(xs.mean()) + x0, int(ys.mean()) + y0), float(np.abs(prof_in2[ok] - lo[ok]).mean()),
                              float(np.abs(luminance(prof_in.astype(np.float32))[ok] - lo[ok]).mean())))
    return drawn


def straight_seams(img, filled, canvas_xy):
    """Verify (report): every straight run of the fill's edge, at least SEAM_RUN px long and at most
    SEAM_WOBBLE px off a row or a column, across which the local colour (gaussian 1 px, read SEAM_SIDE px
    either side) steps by more than SEAM_STEP RGB: the outline of a word area or of a band edge the fill drew
    straight (KISLEV's capitals' tops). Returns [(canvas xy, run px, mean step)]."""
    low = np.stack([ndi.gaussian_filter(img[:, :, ch].astype(np.float32), 1.0) for ch in range(3)], -1)
    h, w = filled.shape
    d = SEAM_SIDE
    out = []
    for ax in (0, 1):
        e = np.zeros((h, w), bool)
        step = np.zeros((h, w), np.float32)
        if ax == 0:                                  # an edge between rows y-1 and y, read at y-d and y+d-1
            e[d:h - d + 1] = filled[d:h - d + 1] != filled[d - 1:h - d]
            step[d:h - d + 1] = np.linalg.norm(low[2 * d - 1:h] - low[0:h - 2 * d + 1], axis=-1)
        else:
            e[:, d:w - d + 1] = filled[:, d:w - d + 1] != filled[:, d - 1:w - d]
            step[:, d:w - d + 1] = np.linalg.norm(low[:, 2 * d - 1:w] - low[:, 0:w - 2 * d + 1], axis=-1)
        e &= step > SEAM_STEP
        lab, n = ndi.label(e, structure=np.ones((3, 3), int))
        if not n:
            continue
        mean = np.asarray(ndi.mean(step, lab, index=np.arange(n + 1)))
        for k, sl in enumerate(ndi.find_objects(lab), 1):
            if sl is None:
                continue
            run, across = (sl[1], sl[0]) if ax == 0 else (sl[0], sl[1])
            if run.stop - run.start >= SEAM_RUN and across.stop - across.start <= SEAM_WOBBLE:
                out.append((canvas_xy((sl[1].start + sl[1].stop) // 2, (sl[0].start + sl[0].stop) // 2),
                            int(run.stop - run.start), float(mean[k])))
    return out


def fill_lettering(box, lettering, ink, river, strips, trace, pts, fit, ox, oy, elut, coastal=None, land=None,
                   coast=None, coast_pts=None):
    """Fill land lettering (`band_fill` carries the band field, `texture_fill` paints it with patches of the
    drawing), put back the water and ice it took with their rims
    (`restore_areas`; its land side keeps the band fill), then redraw the rivers it took along Chris's
    trace. `box` is uint8 RGB; `ox, oy` its globe origin; `ink` the strokes (`build_ink`); `trace` the
    rasterised trace in box px and `pts` its exact (y, x) points.

    Chris (2026-11-02): a river may be deleted with a word as long as it is put back; (2026-11-28) put
    back along his trace, never re-traced. River and grid pixels beside a letter are unknown to the band
    fill and keep their own colour, so their dark ink never feeds it. Each piece of trace that enters the filled
    area is redrawn anti-aliased along the trace points, in the width and colour of the original river
    at the ends where it leaves the word (`river_ends`, blended by inverse squared distance when there
    are several); a piece with no end to sample takes the style of the traced river within
    RIVER_STYLE_REACH outside the word, else of every traced river of the region. A river end with no
    trace within RIVER_END_TRACE is the rim of water or ice, not a river, when its piece runs along an area
    (share RIM_END_SHARE; on the steppes every end measures 1.00 or 0.00), restored or only grazed by the
    fill; else it is left open (an end beside trace that never enters the word is a river the fill only
    grazed, and is neither). Returns (filled, redrawn mask (rivers
    and rims), area-restore footprint, open ends as canvas (x, y)).
    """
    import cv2  # dev-only, deliberately not in requirements.txt (its determinism caveats bar it from the pipeline)
    from scipy.spatial import cKDTree
    # The band field is carried across each word (`band_fill`); the drawing between its strokes is evidence,
    # the strokes with their fringe and halo, every other stroke of ink, the rivers and the grid are not.
    # A bold letter's pale JPEG halo is wider: its strokes hide one px more (ACIENT GIANT LAND's halo read as
    # a paler band and came back as pale blobs; the Isle's hairline letters leave too little drawing at 2).
    strokes = ink & lettering
    slab, ns = ndi.label(strokes, structure=np.ones((3, 3), int))
    bold = np.asarray(ndi.maximum(ndi.distance_transform_edt(strokes), slab, index=np.arange(ns + 1))) > BAND_BOLD_HALF
    # A red letter's JPEG chroma fringe is green-cyan, a band-6 green to the labels (KISLEV came back as a
    # flat dark-green slab under a light-green drawing, its top a straight seam along the capitals' tops):
    # its strokes hide BAND_RED_GROW px.
    redness = box[:, :, 0].astype(np.int16) > box[:, :, 2].astype(np.int16) + INK_RED_MARGIN
    red_l = np.asarray(ndi.mean(redness, slab, index=np.arange(ns + 1))) > 0.5
    grow = np.where(red_l, BAND_RED_GROW, np.where(bold, BAND_INK_GROW + 1, BAND_INK_GROW))
    grow[0] = 0
    hidden = river | strips | (ink & ~lettering)
    for gr in np.unique(grow[1:]):
        hidden |= ndi.binary_dilation(strokes & (grow[slab] == gr), iterations=int(gr)) & lettering
    lab = band_labels(box, hidden, elut)
    profiles = band_edge_profiles(box, lab)
    # water is never carried as a band: a word's lake or ice is `restore_areas`' to put back, and a river's
    # dark shoulder reads as a sea band
    lab_land = np.where(lab < elut.sea_band_count, -1, lab)
    out, flab, trusted = band_fill(box, lettering, hidden, lab_land, profiles)
    banks = keep_px = None
    if TEXTURE_FILL:
        # the drawing far enough from every stroke stays as drawn: the fill then meets it along the letters'
        # own outline, never along a straight side of the word area
        stroke_ring = hidden & lettering
        keep_px = (lettering & trusted & (ndi.distance_transform_edt(~stroke_ring) >= TEXTURE_KEEP) &
                   (lab_land == flab))   # trusted: its band is common round the word and it is near that band's colour
        if land is None:
            land = np.ones(lettering.shape, bool)
        # a navigable river's channel is open water in the mask but land under a word: its bed is a river,
        # redrawn from the trace, not a strip of sea
        closed = ndi.binary_closing(land, np.ones((CHANNEL_CLOSE, CHANNEL_CLOSE), bool))
        banks = closed & (ndi.distance_transform_edt(~trace) <= CHANNEL_BANK_NEAR)
        land = land | (closed & banks)
        # each side of a coast is filled from its own side, the sea under a label from the sea round it
        shore = np.clip(ndi.distance_transform_edt(land) - ndi.distance_transform_edt(~land),
                        -TEXTURE_SHORE_REACH, TEXTURE_SHORE_REACH)
        out = texture_fill(box, lettering & land, hidden, lab_land, flab, keep_px & land, side=land, shore=shore,
                           strips=strips)
        if (lettering & ~land).any():
            none = np.full(lettering.shape, -1, np.int16)
            out = texture_fill(np.clip(np.rint(out), 0, 255).astype(np.uint8), lettering & ~land, hidden, none, none,
                               None, side=~land, band_weight=0.0, shore=shore, strips=strips)
    for (lo, hi), (cen, off) in sorted(profiles.items()):
        if hi - lo == 1 and lo >= elut.sea_band_count:
            dl = luminance(np.clip(off, -255, 255).astype(np.float32)[None])[0]
            print(f"  band edge {lo}|{hi}: lum offset by signed px " +
                  " ".join(f"{x:+.1f}:{v:+.0f}" for x, v in zip(cen, dl)), flush=True)
    h, w = lettering.shape
    # A grid strip against a word hides where a river leaves it: the strip counts as part of the word.
    zone = lettering | (strips & ndi.binary_dilation(lettering, iterations=2 * GRID_HALF + 2))
    lum = luminance(box)
    half = ndi.distance_transform_edt(river)

    def canvas_xy(x, y):
        lon, lat = fit.to_lonlat(np.array([x + ox]), np.array([y + oy]))
        cx, cy = canvas_frame.lonlat_to_canvas(lon, lat, WIDTH, HEIGHT)
        return int(cx[0]), int(cy[0])

    land_band = (flab >= elut.sea_band_count) & (flab < len(elut.bands))   # the band fill gave land there
    beside = ndi.binary_dilation(river | strips, iterations=2) & ndi.binary_dilation(lettering, iterations=2 * INPAINT_RADIUS) & ~lettering
    traced = np.zeros(lettering.shape, bool) if coastal is None else ndi.binary_dilation(coastal, iterations=2)
    rim_drawn, area_foot, area, area_rows = restore_areas(box, out, lettering, ink, strips, lettering | beside, elut,
                                                          canvas_xy, land_band, skip=traced)
    if coastal is not None and coastal.any():
        coast_drawn = redraw_coast(box, out, coastal, lettering, land, coast, coast_pts, canvas_xy, banks)
        rim_drawn |= coast_drawn
    redrawn = rim_drawn.copy()
    rim_reach = ndi.distance_transform_edt(~rim_drawn)
    near_area = ndi.binary_dilation(area, iterations=RIM_NEAR + 1)

    def style(m):
        """(width, colour) of the river pixels `m`, measured as `river_ends` measures an end."""
        sk = skeletonize(m)
        width = max(2 * float(np.median(half[sk])) - 1, 1.5) if sk.any() else 2.0
        return width, np.median(box[m & (lum <= np.median(lum[m]))], axis=0)

    # A piece is the trace inside the zone with its stubs out to RIVER_END_REACH past the rim.
    pieces, n = ndi.label(ndi.binary_dilation(trace, iterations=1) & (ndi.distance_transform_edt(~zone) <= RIVER_END_REACH),
                          structure=np.ones((3, 3), int))
    inside = np.zeros(n + 1, bool)
    inside[np.unique(pieces[zone & trace])] = True
    inside[0] = False
    gap, (ny, nx) = ndi.distance_transform_edt(pieces == 0, return_indices=True)
    styles = {k: [] for k in range(1, n + 1)}
    open_ends, rim_ends = [], []
    ends = river_ends(box, zone, river, near_area)
    for p, _d, width, colour, _comp, along_area in ends:
        iy, ix = p.astype(int)
        k = pieces[ny[iy, ix], nx[iy, ix]]
        if gap[iy, ix] > RIVER_END_TRACE:
            if along_area >= RIM_END_SHARE:      # the drawn rim of water or ice, not a river
                rim_ends.append((canvas_xy(ix, iy), along_area, float(rim_reach[iy, ix])))
            else:
                open_ends.append(canvas_xy(ix, iy))
        elif inside[k]:                          # else the traced river only grazes the rim: nothing was cut
            styles[k].append((p, width, colour))
    traced_river = river & ndi.binary_dilation(trace, iterations=2) & ~zone
    region_style = style(traced_river) if traced_river.sum() >= RIVER_END_MIN else (2.0, np.array([90.0, 95.0, 100.0]))
    ip = np.rint(pts).astype(int)
    ok = (ip[:, 0] >= 0) & (ip[:, 1] >= 0) & (ip[:, 0] < h) & (ip[:, 1] < w)
    pts, ip = pts[ok], ip[ok]
    pts_piece = pieces[ip[:, 0], ip[:, 1]]
    defaults = []
    for k in np.flatnonzero(inside):
        P = pts[pts_piece == k]
        if len(P) < 2:
            continue
        if styles[k]:
            S = np.array([s[0] for s in styles[k]])
            sw = np.array([s[1] for s in styles[k]])
            sc = np.array([s[2] for s in styles[k]])
        else:                                    # no end to sample: the nearest traced river outside the word
            sl = tuple(slice(max(int(P[:, a].min()) - RIVER_STYLE_REACH, 0), int(P[:, a].max()) + RIVER_STYLE_REACH + 1) for a in (0, 1))
            m = np.zeros(lettering.shape, bool)
            m[sl] = traced_river[sl]
            src = "nearby" if m.sum() >= RIVER_END_MIN else "region"
            sw, sc = style(m) if src == "nearby" else region_style
            S, sw, sc = P[:1], np.array([sw]), np.array([sc])
            y, x = P[len(P) // 2]
            defaults.append((canvas_xy(int(x), int(y)), src, float(sw[0])))
        wgt = 1.0 / (((P[:, None, :] - S[None]) ** 2).sum(-1) + 1.0)
        wgt /= wgt.sum(1, keepdims=True)
        pw, pc = wgt @ sw, wgt @ sc
        r = int(np.ceil(pw.max())) + 2
        y0, x0 = max(int(P[:, 0].min()) - r, 0), max(int(P[:, 1].min()) - r, 0)
        y1, x1 = min(int(P[:, 0].max()) + r + 1, h), min(int(P[:, 1].max()) + r + 1, w)
        gy, gx = np.mgrid[y0:y1, x0:x1]
        dist, near = cKDTree(P).query(np.stack([gy.ravel(), gx.ravel()], 1).astype(np.float64))
        dist, near = dist.reshape(gy.shape), near.reshape(gy.shape)
        alpha = np.clip(pw[near] / 2 + 0.5 - dist, 0, 1) * zone[y0:y1, x0:x1]
        out[y0:y1, x0:x1] = out[y0:y1, x0:x1] * (1 - alpha[..., None]) + pc[near] * alpha[..., None]
        redrawn[y0:y1, x0:x1] |= alpha > 0.5
    redrawn |= match_river_profiles(box, out, zone, lettering, trace, pts, canvas_xy)
    filled_px = lettering if keep_px is None else lettering & ~keep_px
    SEAMS.extend(straight_seams(out, filled_px, canvas_xy))
    for xy, src, width in defaults:
        print(f"  traced river with no end to sample near canvas {xy}: {src} style, width {width:.1f}", flush=True)
    for xy, kind, n_foot, n_area, n_rim, width, colour in area_rows:
        style_ = f"rim width {width:.1f} colour {tuple(int(c) for c in colour)}" if colour is not None else "no drawn rim near: none drawn"
        print(f"  area restore near canvas {xy} ({kind}): refilled {n_foot} px, of which area {n_area}; rim {n_rim} px, {style_}", flush=True)
    for xy, share, reach in rim_ends:
        how = f"restored rim {reach:.1f} px away" if reach <= RIVER_END_TRACE else "rim only grazed, nothing to restore"
        print(f"  rim end near canvas {xy}: {share:.0%} of its piece along water or ice, {how}", flush=True)
    for xy in open_ends:
        print(f"  untraced river end near canvas {xy}", flush=True)
    sampled = sum(len(s) for s in styles.values())
    print(f"  river ends {len(ends)}: sampled for a redrawn river {sampled}, beside trace that never enters "
          f"the word {len(ends) - len(open_ends) - len(rim_ends) - sampled}, rim of water or ice {len(rim_ends)} "
          f"(restored {sum(r[2] <= RIVER_END_TRACE for r in rim_ends)}), "
          f"untraced {len(open_ends)}; trace pieces redrawn {int(inside.sum())}, of which with no end to sample "
          f"{len(defaults)}", flush=True)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8), redrawn, area_foot, open_ends


def fill_strips(den, strips, keep, land):
    """Nearest clean pixel of the same kind (land from land, sea from sea) over each strip."""
    fillable = strips & ~keep
    out = den.copy()
    for kind in (land, ~land):
        target = fillable & kind
        if not target.any():
            continue
        clean = kind & ~strips          # strip pixels are never a source; the other kind never is
        _, (iy, ix) = ndi.distance_transform_edt(~clean, return_indices=True)
        out[target] = den[iy[target], ix[target]]
    blurred = np.stack([ndi.gaussian_filter(out[:, :, c], FILL_BLUR) for c in range(3)], -1)
    out[fillable] = blurred[fillable]
    return out, fillable


def clean_low_bands(box, land, keep, pal, pull, filled=None):
    """Edge-preserving cleanup of the lowest land bands. `box` is 0..1 RGB; returns the same. A `filled`
    pixel (a word the fill redrew) is pulled by the share of the drawn land round it that is pulled
    (gaussian, sigma PULL_FOLLOW px), the fill counting as low-band for that land's own test (it neither
    helps nor blocks it): judged on its own a fill passes the low-band test where its surroundings fail and
    comes out paler than they do (the pale blotches of step 9: 57% of the TROLL COUNTRY fill pulled against
    25% of the drawing 8 px round it), and a yes/no decision per pixel leaves a pulled patch with an edge."""
    base = denoise_bilateral(box, sigma_color=BILATERAL_COLOR, sigma_spatial=BILATERAL_SPATIAL,
                             channel_axis=-1)
    k = np.zeros(base.shape[:2], np.int16)
    dmin = np.zeros(base.shape[:2], np.float32)
    for r0 in range(0, base.shape[0], BLOCK_ROWS):   # in row blocks: the full distance cube is 1.4 GB
        d = np.sqrt(((base[r0:r0 + BLOCK_ROWS, :, None, :] - pal[None, None]) ** 2).sum(-1))
        k[r0:r0 + BLOCK_ROWS], dmin[r0:r0 + BLOCK_ROWS] = d.argmin(-1), d.min(-1)
    votes = np.stack([ndi.uniform_filter((k == i).astype(np.float32), SNAP_WIN) for i in range(len(pal))], -1)
    mode = votes.argmax(-1)
    low = (k < SNAP_LOW) & (dmin < SNAP_DIST)
    filled_ = np.zeros(land.shape, bool) if filled is None else filled
    # a filled pixel must pass the test on its own too (the exemplar fill carries the drawing's grain, so
    # the test is as fair on it as on the drawing), softened so a pulled patch has no edge of its own
    own_low = ndi.gaussian_filter((ndi.minimum_filter(low, size=SNAP_WIN + 4) & (mode < SNAP_LOW)).astype(np.float32), 1.5)
    low |= filled_                               # a fill neither helps nor blocks the drawing beside it
    interior = ndi.minimum_filter(low, size=SNAP_WIN + 4)   # whole neighbourhood is low-band
    sel = land & interior & ~keep & (mode < SNAP_LOW)
    out = box.copy()
    target = (1 - pull) * base + pull * pal[mode]
    if filled_.any():
        # a filled pixel is pulled to the band most of the land round it holds (window SNAP_WIN_FILL): a few
        # px of another band the fill made would otherwise be pulled to that band's swatch and stand out as
        # a blob (the lighter blob in ELITHIS)
        votes_f = np.stack([ndi.uniform_filter((k == i).astype(np.float32), SNAP_WIN_FILL) for i in range(len(pal))], -1)
        mode_f = votes_f.argmax(-1)
        del votes_f
        target[filled_] = ((1 - pull) * base + pull * pal[mode_f])[filled_]
    del d, votes, base
    out[sel & ~filled_] = target[sel & ~filled_]
    if filled_.any():
        # a filled pixel is pulled by the share of the drawn land round it that is (gaussian, sigma
        # PULL_FOLLOW px; the nearest such share deeper inside a word), so the pull fades across a word as
        # it does across the drawing, with no edge of its own
        drawn = (land & ~filled_ & ~keep).astype(np.float32)
        wd = ndi.gaussian_filter(drawn, PULL_FOLLOW)
        share = ndi.gaussian_filter((sel & ~filled_).astype(np.float32), PULL_FOLLOW) / np.maximum(wd, 1e-6)
        _, (iy, ix) = ndi.distance_transform_edt(wd < 0.02, return_indices=True)
        share = np.clip(share[iy, ix], 0, 1) * own_low
        f = filled_ & land & ~keep & (mode < SNAP_LOW)
        out[f] = box[f] + share[f][:, None] * (target[f] - box[f])
    return out


def project_delta(reg, fit, delta, box_xy):
    """Order-1 canvas resample of a globe-space delta that is non-zero only inside `box_xy`: the canvas
    itself is an order-1 reprojection, so any other order leaves the outline of a filled letter behind."""
    bx0, by0, bx1, by1 = box_xy
    out = np.zeros((HEIGHT, WIDTH, 3), np.float32)
    for y0 in range(0, HEIGHT, BLOCK_ROWS):
        rows = np.arange(y0, min(y0 + BLOCK_ROWS, HEIGHT))
        sx, sy = ingest.clamped_source_coords(reg, fit, rows, WIDTH, HEIGHT)
        if not ((sx > bx0 - 4) & (sx < bx1 + 4) & (sy > by0 - 4) & (sy < by1 + 4)).any():
            continue                                         # block never samples the region
        for c in range(3):
            out[y0:y0 + len(rows), :, c] = reproject.resample(delta[:, :, c], sx, sy, order=1)
    return out


# ---------------------------------------------------------------------------
# Verify and sheets
# ---------------------------------------------------------------------------

def classify(rgb_block, pal):
    d = ((rgb_block.astype(np.float32)[:, :, None, :] - pal[None, None]) ** 2).sum(-1)
    return d.argmin(-1)


def land_band_stats(img, land, pal, first_land):
    """Per-land-band pixel counts and the land mask implied by the nearest band, in row blocks."""
    counts = np.zeros(len(pal), np.int64)
    is_land = np.zeros(land.shape, bool)
    for y0 in range(0, HEIGHT, BLOCK_ROWS):
        k = classify(img[y0:y0 + BLOCK_ROWS], pal)
        counts += np.bincount(k[land[y0:y0 + BLOCK_ROWS]], minlength=len(pal))
        is_land[y0:y0 + BLOCK_ROWS] = k >= first_land
    return counts, is_land


def best_shift(a, b):
    """Integer (dx, dy) within +-SHIFT_MAX that minimises the mean difference of a and shifted b."""
    m = SHIFT_MAX
    core = a[m:-m, m:-m]
    best = (1e9, (0, 0))
    for dy in range(-m, m + 1):
        for dx in range(-m, m + 1):
            sh = b[m + dy:b.shape[0] - m + dy, m + dx:b.shape[1] - m + dx]
            best = min(best, (float(np.abs(core - sh).mean()), (dx, dy)))
    return best[1]


def mask_to_canvas(reg, fit, shape, m, x0, y0, x1, y1):
    """Sample a band-space mask through the fit, nearest pixel. `shape` is the globe's (H, W)."""
    full = np.zeros(shape, bool)
    full[y0:y1, x0:x1] = m
    out = np.zeros((HEIGHT, WIDTH), bool)
    for y in range(0, HEIGHT, BLOCK_ROWS):
        sx, sy = ingest.clamped_source_coords(reg, fit, np.arange(y, min(y + BLOCK_ROWS, HEIGHT)), WIDTH, HEIGHT)
        out[y:y + BLOCK_ROWS] = full[np.rint(sy).astype(int), np.rint(sx).astype(int)]
    return out


def verify(orig, clean, land0, t0, filled=None, trace=None) -> bool:
    """`filled` (canvas mask) is lettering removed on purpose: its dark ink reads as the top bands, so
    the band counts skip it and judge only the land around it. `trace` (canvas mask) is Chris's trace
    (`load_trace`) inside the cleaned region's footprint: the share of it lying near a dark line must
    not fall. His trace follows the printed rivers of this very canvas, and only the region can lose
    one, so the share is not diluted by the untouched rest of the map."""
    ok = True

    def check(cond, msg):
        nonlocal ok
        ok &= bool(cond)
        log(f"  [{'ok' if cond else 'FAIL'}] {msg}")

    log("verify:", t0)
    check(clean.shape == (HEIGHT, WIDTH, 3), f"output is {clean.shape[1]}x{clean.shape[0]}")
    lo, lum_c = luminance(orig), luminance(clean)
    for name, (wx, wy) in WINDOWS.items():
        sl = (slice(wy, wy + WIN), slice(wx, wx + WIN))
        a, b = ndi.gaussian_filter(lo[sl], 2), ndi.gaussian_filter(lum_c[sl], 2)
        s = best_shift(a, b)
        check(s == (0, 0), f"{name}: best shift {s}")
    elut = schema.load_elevation_lut(LUT_PATH)
    pal = np.array([b.rgb for b in elut.bands], np.float32)
    first_land = elut.sea_band_count
    land = ndi.binary_closing(land0, np.ones((LAND_CLOSE, LAND_CLOSE), bool))
    if filled is not None:
        land &= ~ndi.binary_dilation(filled, iterations=BAND_BLUR_REACH)
    # Band counts are compared after the same blur on both: the original's hatch and noise scatter
    # pixels across neighbouring bands, so raw counts move even when no relief is lost.
    blur = lambda a: np.stack([ndi.gaussian_filter(a[:, :, c].astype(np.float32), BAND_BLUR)
                               for c in range(3)], -1)
    c0, il0 = land_band_stats(blur(orig), land, pal, first_land)
    c1, il1 = land_band_stats(blur(clean), land, pal, first_land)
    # Relief lost to the fill shows as land pixels falling out of "this band or higher"; a pixel that
    # only drifts to the adjacent band (smoothing a gradient) leaves that cumulative count alone.
    for k in range(first_land, len(pal)):
        a0, a1 = c0[k:].sum(), c1[k:].sum()
        loss = (a0 - a1) / max(a0, 1)
        check(loss <= BAND_LOSS_MAX, f"land at band {k} or higher: {a0} -> {a1} px ({-loss:+.1%})"
              f"   [band {k} alone {c0[k]} -> {c1[k]}]")
    iou = lambda m: (m & land0).sum() / (m | land0).sum()
    check(iou(il1) >= iou(il0) - COAST_IOU_SLACK, f"coast IoU {iou(il0):.4f} -> {iou(il1):.4f}")
    edge = ((land0 & (ndi.distance_transform_edt(land0) <= COAST_RING)) |
            (~land0 & (ndi.distance_transform_edt(~land0) <= COAST_RING)))
    for name, (wx, wy) in WINDOWS.items():
        sl = (slice(wy, wy + WIN), slice(wx, wx + WIN))
        e = edge[sl]
        if e.any():
            print(f"      coast-ring mean |diff| {name}: {np.abs(lo[sl] - lum_c[sl])[e].mean():.2f}")
    if trace is None or not trace.any():
        log("  [skip] no trace in the region")
        return ok
    ys, xs = np.nonzero(trace)
    m = RIVER_DARK_NEAR + 6                        # the 9 px median and the dilation see real data
    y_lo, x_lo = max(ys.min() - m, 0), max(xs.min() - m, 0)

    def river_share(lum):
        dark = thin_dark(lum[y_lo:ys.max() + m + 1, x_lo:xs.max() + m + 1]) > TOPHAT   # the trace's extent only
        near = ndi.binary_dilation(dark, iterations=RIVER_DARK_NEAR)
        return float(near[ys - y_lo, xs - x_lo].mean())

    r0, r1 = river_share(lo), river_share(lum_c)
    check(r1 >= r0 - RIVER_SLACK, f"trace near a dark line in the region ({len(ys)} px) {r0:.3f} -> {r1:.3f}")
    return ok


def leftover_ink(clean, land0, words_c, trace_c, coast_c, region_c):
    """Report only: every piece of letter-like ink left on land in or within LEFTOVER_NEAR px of a word area
    (canvas px): strong red (the word red, red over green and blue by LEFTOVER_RED) or near black (luminance
    under LEFTOVER_DARK) off Chris's river and coast traces and the mask's shore, where coasts and lake rims
    are drawn (LEFTOVER_TRACE px). Returns [(x, y, w, h, area,
    kind)] by size, largest first."""
    rgb = clean.astype(np.int16)
    red = (rgb[:, :, 0] - np.maximum(rgb[:, :, 1], rgb[:, :, 2])) > LEFTOVER_RED
    land = ndi.binary_closing(land0, np.ones((LAND_CLOSE, LAND_CLOSE), bool))
    shore = land0 ^ ndi.binary_erosion(land0)    # the drawn coast and lake rims run on the mask's edge
    off_trace = ndi.distance_transform_edt(~(trace_c | coast_c | shore)) > LEFTOVER_TRACE
    dark = (luminance(clean) < LEFTOVER_DARK) & off_trace
    near = ndi.distance_transform_edt(~words_c) <= LEFTOVER_NEAR
    out = []
    for kind, m in (("red", red), ("dark", dark)):
        lab, n = ndi.label(m & near & region_c, structure=np.ones((3, 3), int))
        if not n:
            continue
        area = np.bincount(lab.ravel(), minlength=n + 1)
        on_land = np.asarray(ndi.mean(land, lab, index=np.arange(n + 1)))
        for i, sl in enumerate(ndi.find_objects(lab), 1):
            if sl is None or area[i] < LEFTOVER_MIN or on_land[i] < 0.5:
                continue
            out.append((sl[1].start, sl[0].start, sl[1].stop - sl[1].start, sl[0].stop - sl[0].start, int(area[i]), kind))
    return sorted(out, key=lambda r: -r[4])


def write_leftover_sheet(orig, clean, pieces, tag) -> Path | None:
    """The largest LEFTOVER_TILES leftover pieces at 4x, original beside each, ringed in magenta."""
    if not pieces:
        return None
    t, z, cols = 32, 4, 4
    tiles = []
    for x, y, w, h, _a, _k in pieces[:LEFTOVER_TILES]:
        cx, cy = min(max(x + w // 2 - t // 2, 0), WIDTH - t), min(max(y + h // 2 - t // 2, 0), HEIGHT - t)
        pair = []
        for img in (orig, clean):
            p = np.asarray(Image.fromarray(img[cy:cy + t, cx:cx + t]).resize((t * z, t * z), Image.NEAREST)).copy()
            bx0, by0 = (x - cx) * z - 2, (y - cy) * z - 2
            bx1, by1 = (x - cx + w) * z + 1, (y - cy + h) * z + 1
            for yy in (by0, by1):
                if 0 <= yy < t * z:
                    p[yy, max(bx0, 0):min(bx1 + 1, t * z)] = (255, 0, 255)
            for xx in (bx0, bx1):
                if 0 <= xx < t * z:
                    p[max(by0, 0):min(by1 + 1, t * z), xx] = (255, 0, 255)
            pair.append(p)
        tiles.append(np.concatenate([pair[0], np.full((t * z, 4, 3), 255, np.uint8), pair[1]], 1))
    while len(tiles) % cols:
        tiles.append(np.full_like(tiles[0], 255))
    gap = lambda a: np.full((a.shape[0], 12, 3), 255, np.uint8)
    rows = [np.concatenate(sum([[tl, gap(tl)] for tl in tiles[r:r + cols]], [])[:-1], 1) for r in range(0, len(tiles), cols)]
    sheet = np.concatenate(sum([[r, np.full((12, r.shape[1], 3), 255, np.uint8)] for r in rows], [])[:-1], 0)
    path = SHEET_DIR / f"qa_clean_canvas_leftovers_{tag}.png"
    save_png(sheet, path)
    return path


def write_sheets(orig, clean, tag):
    SHEET_DIR.mkdir(parents=True, exist_ok=True)
    for name, (wx, wy) in WINDOWS.items():
        a, b = orig[wy:wy + WIN, wx:wx + WIN], clean[wy:wy + WIN, wx:wx + WIN]
        sheet = np.concatenate([a, np.full((WIN, 8, 3), 255, np.uint8), b], axis=1)
        Image.fromarray(sheet).save(SHEET_DIR / f"qa_clean_canvas_{name}_{tag}.png")


def write_untraced_overlay(clean, trace_c, filled_c, open_ends, tag) -> Path | None:
    """The cleaned canvas cut to the filled words (green rim), with Chris's trace (blue) and a red ring
    on every river end the fill took that has no trace through its word: what is still to trace."""
    ys, xs = np.nonzero(filled_c)
    if not len(ys):
        return None
    m, r_in, r_out = 60, 9, 12
    y0, x0 = max(ys.min() - m, 0), max(xs.min() - m, 0)
    y1, x1 = min(ys.max() + m + 1, HEIGHT), min(xs.max() + m + 1, WIDTH)
    ov = clean[y0:y1, x0:x1].copy()
    f = filled_c[y0:y1, x0:x1]
    ov[ndi.binary_dilation(f, iterations=2) & ~f] = (0, 170, 0)
    ov[trace_c[y0:y1, x0:x1]] = (0, 0, 255)
    gy, gx = np.mgrid[-r_out:r_out + 1, -r_out:r_out + 1]
    ring = (np.hypot(gy, gx) >= r_in) & (np.hypot(gy, gx) <= r_out)
    for cx, cy in open_ends:
        py, px = cy - y0 + gy[ring], cx - x0 + gx[ring]
        ok = (py >= 0) & (px >= 0) & (py < y1 - y0) & (px < x1 - x0)
        ov[py[ok], px[ok]] = (255, 0, 0)
    path = SHEET_DIR / f"qa_clean_canvas_untraced_{tag}.png"
    save_png(ov, path)
    return path


def save_png(arr, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in (1, 2):                       # a Windows save once failed transiently (Errno 22)
        try:
            Image.fromarray(arr).save(path)
            return
        except OSError:
            if attempt == 2:
                raise


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    global MASK_PATH
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--region", choices=[*REGIONS, "all"], default="steppes")
    p.add_argument("--pull", type=float, default=SNAP_PULL, help=f"band pull 0..1 (default {SNAP_PULL})")
    p.add_argument("--fill-grid", action="store_true", help="also fill the lon/lat graticule")
    p.add_argument("--fill-text", action="store_true",
                   help="also remove land lettering inside the word areas by carrying the elevation bands across "
                        "each word and filling it with patches of the surrounding drawing that fit them; restore the lake and ice shapes and rims it "
                        "took (found from the image), and redraw the rivers it took along Chris's trace (full.ora "
                        "rivers + navigable coasts); writes the untraced-ends overlay")
    p.add_argument("--mask", type=Path, default=MASK_PATH,
                   help="land/sea mask to read (default: the generated one; pass a copy of the committed mask "
                        "while a regen in the shared checkout has it rewritten)")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--tag", default=None, help="suffix for the review sheet names (default: region)")
    p.add_argument("--preview", action="store_true",
                   help="write a class overlay (graticule, keep, land lettering) instead of the cleaned canvas")
    args = p.parse_args(argv)
    tag = args.tag or args.region
    t0 = time.time()
    MASK_PATH = args.mask

    regs = {r.source: r for r in schema.load_registrations(sources.REGISTRATION_DIR)}
    reg = regs[TERRAQUEOUS]
    fit = reproject.fit_parametric(reg)
    src_path = sources.resolve_source_path(TERRAQUEOUS)
    if not src_path.is_file():
        raise SystemExit(f"missing source: {src_path}")
    if not CANVAS_ORIGINAL.is_file():
        raise SystemExit(f"missing original canvas: {CANVAS_ORIGINAL}")
    src = read_rgb_png(src_path)
    cx0, cy0, cx1, cy1 = (int(round(v)) for v in reg.crop)
    x0, y0 = max(cx0 - BAND_PAD, 0), max(cy0 - BAND_PAD, 0)
    x1, y1 = min(cx1 + BAND_PAD + 1, src.shape[1]), min(cy1 + BAND_PAD + 1, src.shape[0])
    band = src[y0:y1, x0:x1]
    log(f"globe {src.shape[1]}x{src.shape[0]}, band x {x0}..{x1} y {y0}..{y1}", t0)

    land, land0 = land_mask_in_source(fit, x0, y0, x1, y1)
    trace_c = load_trace(land0)
    trace, trace_pts = trace_in_source(fit, trace_c, x0, y0, x1, y1)
    log(f"masks: land {land.mean():.3f} of band, river trace {trace.sum()} px", t0)

    lum = luminance(band)
    td = thin_dark(lum)
    strips = build_graticule(fit, td, x0, y0, land.shape, t0)
    keep = build_keep(td, land, trace, strips)
    log(f"keep mask {keep.sum()} px, of which inside strips {(keep & strips).sum()}", t0)

    orig = read_rgb_png(CANVAS_ORIGINAL)
    elut = schema.load_elevation_lut(LUT_PATH)
    if args.preview:
        words = word_areas_in_source(fit, x0, y0, x1, y1)
        ink = build_ink(band, lum, td, land, strips, keep, elut, words)
        lettering, _ = land_lettering(band, ink, td, land, trace, strips, words)
        high = mountain_cores(band, land, elut, exclude=ink)   # a blurred letter must not read as a core
        log(f"ink {ink.sum()} px, land lettering {lettering.sum()} px", t0)

        to_canvas = lambda m: mask_to_canvas(reg, fit, src.shape[:2], m, x0, y0, x1, y1)
        ov = orig.copy()
        lettering_c = to_canvas(lettering)
        for m, col in ((to_canvas(strips), (255, 0, 255)), (to_canvas(keep), (0, 200, 255)), (lettering_c, (0, 255, 0))):
            ov[m] = col
        path = SHEET_DIR / f"qa_clean_canvas_preview_{tag}.png"
        save_png(ov, path)
        log(f"wrote {path}", t0)
        write_sheets(orig, ov, f"preview_{tag}")
        high_c = to_canvas(high)
        ok = True
        for name, (wx, wy) in WINDOWS.items():
            sl = (slice(wy, wy + WIN), slice(wx, wx + WIN))
            share = (lettering_c & high_c)[sl].sum() / max(high_c[sl].sum(), 1)
            ok &= bool(share <= INK_HIGH_SHARE_MAX)
            log(f"  [{'ok' if share <= INK_HIGH_SHARE_MAX else 'FAIL'}] {name}: {share:.1%} of bands "
                f"{INK_HIGH_BAND}+ marked ({high_c[sl].sum()} px), lettering {lettering_c[sl].sum()} px")
        return 0 if ok else 1

    pal = np.array([b.rgb for b in elut.bands[elut.sea_band_count:]], np.float64) / 255
    gx0, gy0, gx1, gy1 = (x0, y0, x1, y1) if args.region == "all" else REGIONS[args.region]
    gx0, gy0, gx1, gy1 = max(gx0, x0), max(gy0, y0), min(gx1, x1), min(gy1, y1)
    sl = (slice(gy0 - y0, gy1 - y0), slice(gx0 - x0, gx1 - x0))
    box = band[sl].astype(np.float64) / 255
    start, keep_s, filled_c, open_ends, filled_g = box, keep[sl], None, [], None
    if args.fill_text:
        words = word_areas_in_source(fit, x0, y0, x1, y1)
        ink = build_ink(band, lum, td, land, strips, keep, elut, words)
        coast_rgba = sources.read_source_rgba(sources.source_ref(TRACE_KEYS[1]), allow_empty=True)
        coast, coast_pts = trace_in_source(fit, coast_rgba[:, :, 3] > 0, x0, y0, x1, y1)
        del coast_rgba
        lettering, coastal = land_lettering(band, ink, td, land, trace, strips, words, coast)
        log(f"labels: {LABEL_STATS.get('labels', 0)}, erased {LABEL_STATS.get('erased', 0)} (touching a coast "
            f"{LABEL_STATS.get('coastal', 0)}), left whole on the water {LABEL_STATS.get('sea', 0)}", t0)
        land_open = sample_canvas_mask(land0, fit, x0, y0, x1, y1)   # the unclosed mask: a narrow bay is water
        river = (keep | ink) & ~lettering & ~strips
        filled, redrawn, area_foot, open_ends = fill_lettering(band[sl], lettering[sl], ink[sl], river[sl], strips[sl], trace[sl],
                                                               trace_pts - [gy0 - y0, gx0 - x0], fit, gx0, gy0, elut,
                                                               coastal[sl], land_open[sl], coast[sl],
                                                               coast_pts - [gy0 - y0, gx0 - x0])
        start, keep_s = filled.astype(np.float64) / 255, (keep[sl] & ~lettering[sl]) | redrawn
        filled_g = lettering[sl] & ~redrawn
        region = np.zeros(lettering.shape, bool)
        region[sl] = lettering[sl]
        filled_c = mask_to_canvas(reg, fit, src.shape[:2], region, x0, y0, x1, y1)
        log(f"filled {lettering[sl].sum()} lettering px, of which {area_foot.sum()} refilled beside water or ice", t0)
    keep_b = ndi.binary_dilation(keep_s, iterations=1)
    cleaned = clean_low_bands(start, land[sl], keep_b, pal, args.pull, filled_g)
    log(f"cleaned region {args.region} ({gx1 - gx0}x{gy1 - gy0} globe px, pull {args.pull})", t0)
    if args.fill_grid:
        filled_box, filled = fill_strips(cleaned * 255, strips[sl], keep_b, land[sl])
        cleaned = filled_box / 255
        log(f"filled {filled.sum()} strip px", t0)

    delta = np.zeros(src.shape, np.float32)
    delta[gy0:gy1, gx0:gx1] = (cleaned - box) * 255
    moved = project_delta(reg, fit, delta, (gx0, gy0, gx1, gy1))
    clean = np.clip(np.rint(orig.astype(np.float32) + moved), 0, 255).astype(np.uint8)
    log(f"carried to the canvas, {(np.abs(moved).max(-1) > 0.5).sum()} canvas px changed", t0)

    save_png(clean, args.out)
    log(f"wrote {args.out}", t0)
    write_sheets(orig, clean, tag)
    log(f"wrote review sheets qa_clean_canvas_*_{tag}.png", t0)
    if filled_c is not None:
        log(f"wrote {write_untraced_overlay(clean, trace_c, filled_c, open_ends, tag)} ({len(open_ends)} untraced ends)", t0)
    in_region = np.zeros(land.shape, bool)
    in_region[sl] = True
    foot = mask_to_canvas(reg, fit, src.shape[:2], in_region, x0, y0, x1, y1)
    ok = verify(orig, clean, land0, t0, filled_c, trace_c & foot)
    if args.fill_text:
        with Image.open(WORDS_PATH) as im:
            words_c = np.asarray(im.convert("RGBA"))[:, :, 3] > 0
        coast = sources.read_source_rgba(sources.source_ref(TRACE_KEYS[1]), allow_empty=True)
        coast_c = coast[:, :, 3] > 0
        del coast
        if RIVER_PROFILE:
            mis = sorted(RIVER_PROFILE, key=lambda r: -r[1])
            log(f"  [info] river cross-section in {len(mis)} redrawn pieces against the drawn river beside them: mean "
                f"|lum difference| {np.mean([m[1] for m in mis]):.1f} (before the match {np.mean([m[2] for m in mis]):.1f}); "
                "worst: " + ", ".join(f"{m[0]} {m[1]:.1f}" for m in mis[:5]), t0)
        sm = sorted(SEAMS, key=lambda r: -r[1] * r[2])
        log(f"  [info] straight seams (runs of {SEAM_RUN}+ globe px along the fill's edge stepping {SEAM_STEP}+ RGB): {len(sm)}"
            + ("; worst: " + ", ".join(f"{m[0]} {m[1]} px {m[2]:.0f} RGB" for m in sm[:12]) if sm else ""), t0)
        if COAST_PROFILE:
            mis = sorted(COAST_PROFILE, key=lambda r: -r[1])
            log(f"  [info] coast cross-section in {len(mis)} redrawn labels against the drawn coast beside them: mean "
                f"|lum difference| {np.mean([m[1] for m in mis]):.1f} (before the redraw {np.mean([m[2] for m in mis]):.1f}); "
                "worst: " + ", ".join(f"{m[0]} {m[1]:.1f}" for m in mis[:5]), t0)
        pieces = leftover_ink(clean, land0, words_c, trace_c, coast_c, foot)
        log(f"  [info] leftover letter-like ink on land in or near a word area: {len(pieces)} pieces "
            f"({sum(p[5] == 'red' for p in pieces)} red, {sum(p[5] == 'dark' for p in pieces)} dark), "
            f"{sum(p[4] for p in pieces)} canvas px", t0)
        for x, y, w, h, a, k in pieces[:LEFTOVER_TILES]:
            print(f"      {k:4s} {a:4d} px at canvas ({x + w // 2}, {y + h // 2}), {w}x{h}", flush=True)
        log(f"  wrote {write_leftover_sheet(orig, clean, pieces, tag)}", t0)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
