---
name: dot-warp
description: Warp a source map onto the canvas through paired dots - Chris's dot sheets (two .ora files), dots Claude proposes with anchor-dots, or a GIMP handle transform Chris shows - and project its borders, cities, rivers and art; with every lesson from the Lustria, Cathay and Southlands runs
user-invocable: true
---

`/dot-warp <what to warp>` puts a source map (a parchment, a Total War map, a fan map) onto the canvas with a thin-plate spline through paired dots, and projects its layers. The output is a review set in `scratchpad/`; Chris is the visual gate and nothing is committed or registered. This file is the one place the method lives; each run that teaches something new adds it here.

History it is built from: the 8k world map (`/anchor-dots`, 2026-10-19), Lustria/Naggaroth (2026-11-04; its script was lost and had to be rebuilt), Cathay (2026-11-26, accepted, `scratchpad/cathay_warp/mixed/`), Nippon (2026-11-22, per-island silhouette fits) and the Southlands/Araby/Nehekhara run (2026-11-29, `scratchpad/dots/southlands_combi7/`).

## Pick the path

| Chris gives | Path | Tool |
|---|---|---|
| Two `.ora` files with a `dots` layer each (same colour = same place) | **A**: pair his dots, warp, project his layers | `warp.py extract / pair / fit / project` |
| A source and "place dots for me to review" | **B**: propose dots, then warp | `/anchor-dots` (`dots.py`), then `warp.py from-dots` if layers must be projected |
| A GIMP handle transform of an outline ("I want roughly this shape") | **C**: fit his transform exactly, then turn it into editable dots | `warp.py homography`, `ht-dots`, then path A |

Run everything from the repo root with `mapgen/.venv/Scripts/python.exe`. `warp.py` has its own work folders under `scratchpad/dotwarp/<name>/`; `dots.py` under `scratchpad/dots/<source stem>/`. Both take `--work DIR`.

## Standing rulings (Chris)

- **A dot is one precise shared landmark** (2026-10-19): a bay head beside a recognisable run of coast, a small spit's tip, a river mouth or confluence, a distinctive river bend, the two ends of a lake, the centre of a matching border bend. Never a label, a label position, an icon or a settlement marker. A vague pick ("mid coast", a lake centre) is not a dot. High error at a correct pair is a finding, not a reason to drop it.
- **Never ask Chris for dots** (2026-10-14). When he supplies them, use them; otherwise place your own.
- **Leave out what one map puts in the wrong place.** He excluded the Isle of Dawn because TWW3 draws it on the wrong side of the continent (2026-11-29). An island that flips sides relative to its mainland folds the warp; drop it and say so.
- **Scope is his**: "include Araby and Nehekhara", "Southlands only". Dot only that land, but dot its outermost coast: the warp is only defined inside the convex hull of the dots, and "make sure most of the land is covered" means the hull, not the dot count.
- **His drawn borders win** over any projected network; he hand-picks lines from it (2026-11-29, #12159). A projection is a guide layer he traces from, never something written into `full.ora` or `sources/`.
- **Sources are his.** Never edit an original, never add to `sources/` or the manifest. If the source caps the result, say so and ask for better input. Look for an existing aligned file in `sources/` before saying something does not exist (the TWW3 rivers map below was there all along).
- **Read layers by name, at their x/y offsets.** He reorders, adds, hides and renames layers between exports. Ignore alpha-0 pixels (erased strokes keep their RGB).
- **Visual gate.** Send the PNGs, say what you see, wait. Show tables in the final message, not mid-turn.

## Path A: Chris's dot sheets

1. `warp.py extract --parch P.ora --canvas C.ora --name <job>`. Dots are the exact-colour components of the **visible** layers whose name contains `dot`. The bottom (base) layer and any layer over 2% opaque are skipped even when the name matches (`cathay-dots-parchment.png` is an image, not dots). Hidden dot layers are ignored: Chris hides an experiment that way. Components under 4 px are specks (the remains of an erased dot) and are dropped; components over `--max-dot-px` are strays (a disc painted on the wrong layer, a brush stroke) and are reported. The re-run prints what moved since the last `pairs.json`. If the canvas sheet is a crop of the canvas (the Lustria `tgr` sheet), pass `--canvas-offset X Y` and project with `--canvas-image` set to the full canvas.
2. `warp.py pair`. Unique colours pair directly. A repeated colour (Lustria's sheets reuse a few colours for every dot; Cathay repeats several) is assigned one-to-one with the Hungarian method against an affine fit, iterated until stable. It prints count mismatches, unpaired dots and the residual per pair. **Check every mismatch with Chris before guessing**: the Cathay doubles were the same landmark in two visible layers (his old dot plus a new one), and the fix was his.
3. `warp.py fit`: leave-one-out for thin-plate and affine, folds, worst pairs.
4. `warp.py project --lines borders,cities --flat impassable --images "<art layers>"`. Line layers keep unbroken at full alpha (bilinear alpha >= 0.3 at the nearest colour), flat fills sample nearest, art is bilinear. The output folder gets `warped_<layer>.png`, `<job>_on_canvas.ora` (canvas dots visible, the warped parchment dots hidden for checking, lines at full opacity, art at 50% with the first art layer visible) and `review.png` (the footprint, our coast in cyan, each dot labelled with its leave-one-out miss). `report.json` lists each layer's component counts before and after: borders should stay one connected set and every city mark should survive (Cathay: 1 to 1 and 45 to 45). It also gives the share of each layer outside the dot hull, which is extrapolated.
5. **When one dot disagrees with the rest, render it out**: `warp.py compare --drop NAME --lines borders`. That shows the same crop with and without the dot, the + where the other dots put it, and the numbers table. The Cathay maroon dot sat on the wrong river: without it, the other 24 put it 126 px south; Chris moved it 140 px south and every number improved.
6. **Re-export loop.** Chris re-exports and says "run it again": extract, pair, fit, project, then report the change against the last pass as a table. Keep the accepted version untouched and run experiments into `--out test_<x>`. When he says "go back to the accepted one", restore it, and remind him the source still holds the experiment.

## Path B: proposing dots (`/anchor-dots`)

Follow the anchor-dots workflow, plus these lessons from the Southlands run:

- **Identify features on a labelled twin of the same map.** `sources/originals/tww3_ie_parchment.jpg` is the labelled vanilla IE parchment at 0.643x of `wh3_main_combi_map.png` (zero offset; checked by eye, not measured). Use it to name what you are dotting, then pick on the clean map.
- **Water masks.** The blue-water rule finds nothing on a sepia parchment: `init --dark-water X0 Y0 X1 Y1` (brightness <= 150, border lines closed, water joined to the box edge only). It can leak into dark mountains and jungle stipple. Snap (`coast`) only on open coast and use `point` elsewhere.
- **Never read a pixel off a gridded crop by eye.** That was off by 15-90 px on most first picks. Use `extreme s|c water|land|coast <box> <dir>`: it gives the exact bay head, spit tip or cape, and warns when the answer sits on the box edge (the extreme is outside, or a border line leaked into the mask). Use `ascii` to see the mask when in doubt.
- **Zoom-check every pick before any report**: `zoom` makes one montage. Each dot must sit ON its landmark on both sides; most of the first eleven Southlands picks were off, some in the water beside their capes.
- **Read the warp, not just the numbers.** `wcrop <canvas box>` shows the warped source under our coast and rivers; `wside` shows warped source and canvas side by side. A long stretched sliver of land in the warp means a mispaired dot: `sj_cape` paired the inlet mouth with a cape 150 px further south, and re-pairing it dropped p95 from 173 to 136. Folds mean two dots flip their relative order (Isle of Dawn west of the tip on one map, south on the other).
- **Matching sequences beat single features.** Read a coast as a run on both maps (bay head, cape, deep narrow bay, cape) and pair the run. Chris's own eye found Araby's south coast that way, from a screenshot of the warp view. Map a feature seen in the warp view back to source pixels with the inverse warp before picking.
- **Islands by shape and layout, never by nearest position.** Pair a group by its layout (NE elongated, W, beside-mainland, S for the Sorcerer's Islands), then use island ends, not centres (a centre only for an islet under ~20 px).
- **Inland.** Rivers come from an aligned export when one exists: `overlay <png> --scale SX SY --rgb R G B` draws it on every source panel, then pair mouths, confluences and bends with the canvas rivers. Mountain crests are diffuse; a crest bend both maps share is at most low confidence.
- **What more dots cannot fix**: a coast drawn too differently (the Southlands mangrove fingers against the canvas's smooth coast), land one map has and the other lacks, a region the source compresses (Lustria's northern Naggaroth is stretched about 1.9x: the parchment has more land there than the canvas has room for). Say so instead of adding dots.

## Path C: Chris's handle transform

If he draws an outline, places it roughly and handle-transforms it in GIMP to show the shape he wants:

1. Find both outline layers (before and after) in the canvas `.ora`. They were `Layer` and `Layer #1` in Cathay, hidden. `warp.py homography BEFORE.png AFTER.png` fits the projective transform from their polygon vertices (Cathay: max vertex residual under 2 px, a closer match than GIMP's rounded matrix).
2. Chain it with however the parchment reached the "before" layer. In Cathay the rough-placed layer was the labelled map, registered to the parchment by its roads. Then project with that one homography for a first look.
3. **He wants dots, not a transform** ("no, I want to try to recreate that with a dot warp"). `warp.py ht-dots --H file.json` writes a full-canvas dots layer with each parchment dot where the transform puts it. He pastes it in and edits dot by dot, and you run path A on his export. The accepted Cathay warp is that mix: 6 dots where the transform put them, 22 his own.

## Frames and files worth knowing

- **Canvas**: 8192x3616. Review base `sources/originals/terraqueous_globe_reprojected.png`. Our coast and rivers are the `coasts` and `rivers` layers of `sources/oldworld-first/terraqueous_globe_reprojected - full.ora`; the land/sea mask is `mapgen/derived/land_sea_mask.png`.
- **TWW3 vanilla Immortal Empires**: `sources/tww3_vanilla/campaign_maps/wh3_main_combi_map_7/wh3_main_combi_map.png` (5760x4480, label-free, the only PNG of the full parchment). Its labelled twin is `sources/originals/tww3_ie_parchment.jpg` (3703x2880, scale 0.643, zero offset by eye). The lookup `.tga` needs the 16-bit palette decoder (`worldgen.cr_partition.decode_lookup`); PIL cannot open it.
- **ChaosRobie's expanded IE parchment** (`sources/cr_immortal_empires_expanded/campaign_maps/cr_combi_expanded_map_1/cr_combi_expanded_map.dds`, 6400x4480) is pixel-identical to the vanilla parchment at zero offset and extends 640 px east.
- **ChaosRobie's debug export** `cr_combi_expanded_map.png` (1600x970) maps onto that parchment at x4.0 and y4480/970, with zero offset. Its colours:
  - rivers: pure blue (0,0,255);
  - roads: brown (139,69,19);
  - sea: (53,67,255);
  - passable land: green (16,248,0);
  - impassable land: (46,46,46);
  - borders: orange (252,170,0);
  - settlements: magenta.

  One export pixel is about 4x4.6 parchment px, so river points are good to about ±5 px.
- **ChaosRobie's Old World**: `old_world_map.png` (2048x1774) is the same kind of export. Only its stretched 2048x2048 copy lines up with `cr_oldworld_map.png` (8192, scale 4); see `mapgen/render_old_world_map_overlay.py`.

## Reading the numbers

- **Leave-one-out**: drop a dot, fit the rest, measure the miss in canvas px. It mixes pick error with real disagreement. Error grows about 0.4-0.6x with distance to the nearest dot, so an isolated dot always scores badly.
- **Thin-plate must beat affine clearly.** If it doesn't, either the source projection is the problem or one pair is wrong: run `compare` on the worst.
- **Folds must be 0.**
- **Reference results**:

| Run | Pairs | Thin-plate LOO median / p95 | Affine LOO median |
|---|---|---|---|
| Cathay (accepted) | 27 | 23 / 71 | 50 |
| Southlands + Araby + Nehekhara | 39 | 51 / 130 | 79 |
| Lustria + Naggaroth (last pass, `scratchpad/ln_warp/report.json`) | 37 | 94 / 172 | 158 |

## Deliver

Send the review PNG (or `disagreement.png`, `warp_blend.png`, `wcrop`/`warp_south_*` views on path B) and the `.ora`. Then report:

- the pairs and numbers against the last pass, as a table in the final message;
- the worst dots, and what each says about where the maps disagree;
- what was left out, and why;
- what more dots cannot fix.

Once Chris accepts, save a memory naming the accepted folder and its numbers. Leave any one-off script beside its outputs; the tools themselves live in this skill, so a later session can rebuild everything from the job's `config.json` and `pairs.json`.
