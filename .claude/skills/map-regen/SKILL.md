---
name: map-regen
description: Regenerate the map after Chris re-exports full.ora - manifest, provinces through adjacencies, offline gate, state-level renders, deploy, error.log triage, commits
user-invocable: true
---

Full regen after a source change (`/map-regen`). Distilled from the 2026-10-15 run. Guardrails stay in `.claude/rules/core.md`; step detail in `.claude/rules/testing.md`. Scripts live next to this file; paths are repo-relative.

## Ground rules

- Run the loop autonomously; **stop for**: Chris's sources/paint, per-run exemptions, naming/design calls, and the visual verdict.
- `--update-manifest` only after Chris says he re-exported. Then `sources.py --verify` must pass. Missing or moved files (`WIP/` is excluded by design, `archive/` too): stop and ask; never copy or substitute imagery.
- **Alpha 0 is never paint.** Read layers only through `sources.read_source_rgba` / `worldgen.raster.read_rgb_png`. Ad-hoc analysis that opens the `.ora` with raw `convert("RGB")` shows ghost pixels (erased strokes keep RGB) and gives wrong diagnoses.
- Chris is often still in GIMP. A manifest that fails minutes after passing means a file is still being written: wait, re-check, don't chase.

## Steps

1. `python mapgen/worldgen/sources.py --update-manifest` (after his say-so), then `--verify`. Report the CHANGED lines.
   **Coast fill changed** (`mapgen/config/coastline_fill.png`, outside the manifest since 2026-11-28): if it has more than two colours, run `python mapgen/binarize_cyan_mask.py` first (an unbinarized export grew every coast 1 px and closed the river channels on 2026-11-28), then `generate_coastline_mask.py --from-fill`, diff the new `mapgen/derived/land_sea_mask.png` against `HEAD` (changes should sit only where Chris redrew), `generate_heightmap.py`, and run the chain with `--from rivers`.
2. `python .claude/skills/map-regen/regen_chain.py` (provinces -> sea regions -> climate layer -> biome grid -> land regions -> history, with the pop pass run again after military history as `pop_barracks` for the barracks carve (#8465) -> adjacencies -> locators -> heatmap -> terrain, dressing and season masks, then the offline gate). `--from <step>` resumes; `--from rivers` when coast/river/sea sources changed; `--list` shows steps. Run in the background, it takes 10-15 min (provinces ~6). It re-anchors drifted pop/building overrides itself (<= 40 px) and stops on anything else.
3. Fix the stop with the playbook below, resume with `--from`.
4. Offline gate green is a precondition only. **Render and send**: `render_states.py` (state-level, never the province partition) and, for adjacencies, `generate_adjacencies.py --review` (`scratchpad/adjacencies_preview.png`), and the terrain-material preview the `terrain` step wrote (`scratchpad/terrain_preview{,_oldworld}.png`; its 36 masks are binary, so they wait for the verdict too), and the wind-layer render of the `climate` step whenever the layer changed (stop playbook). Run `python mapgen/render_city_hubs_preview.py` (city hubs moved onto Chris's canon city dots against `HEAD`, #10764) and send `scratchpad/city_hubs_preview.png` + `city_hubs_crops.png`; report the land-regions step's `city dots (#10764)` line (moved / swapped / port-held per file) and the dots the render lists near another state. Report the provinces step's `hub worksheet: N rows -> P placed (k promoted), U unplaced (...)` line (#11763; 1,670 / 106 on the 2026-11-25 source) and any `re-hosted` lines. When the run changed `hub_worksheet.json` anchors (a `propose_hub_anchors.py --apply`, #9786), also send the `scratchpad/hub_anchor_proposal_crops.png` rendered for the proposal you applied (render before `--apply`: afterwards the tool proposes from the edited worksheet) and report `propose_hub_anchors.py --audit`'s release/keep line on the provinces pass before and after: the per-state passable count must not move. Confirm the 12 names whose floating rows #11763 retired from `hub_names.json` (Glimmgrube, Grossfurre, Marienburg, Suiddock, Broekwater, Lyonesse, Montfort, Champ-Fort, Isberg, Queekwell, Almagora, Great Slave Port; #12139 replaced Glimmwald with Grossfurre and Kruiersgat with Broekwater in the same slots) are all in `hub_anchors_index.json` `hubs`; restore the floating row (`git show 68607ed:mapgen/config/hub_names.json`, under the slot's current name) of any that is not, and re-run land regions. Say what you see, wait for the verdict.
5. Commit only after Chris accepts the visual (below), then deploy, run the startup check, and have him load the game; triage `error.log`.

## Stop playbook

| Stop | Cause | Action |
|---|---|---|
| `verify`: manifest mismatch / file missing | re-export, or Chris moved sources | update-manifest only after his say-so; moved/missing: ask. A layer that moved into `full.ora` needs `source_layers.json` repointed (`...full.ora#<layer>`). |
| provinces: hub 'X' resolves into island-override archipelago | a `province_merges` line overlaps the main landmass, fusing it | check visible (alpha > 0) red only; send the touch sites; Chris trims them. |
| provinces: `state_merges` ... join in-scope land to out-of-scope land | generator rule rejects lines Chris considers fine (generator fix is an open follow-up) | ask; **only if he says so for this run**, `regen_chain.py --skip-mixed-state-merges` (logs each dropped line, changes nothing in the repo). The exemption does not carry to the next run. |
| climate: the layer's picture changed (`generate_climate_zones.py --check` was stale before the run) | the coast, the heightmap, the province cut under a row, or the composed Total War class under land no row covers moved | the `climate` step rewrites the layer and renders it (`scratchpad/climate_zones_{flat,preview}.png`, `climate_before_after.png`, `climate_source_kinds.png`). Send them to Chris with the regen's other renders: farmland, the biome grid and the season masks all follow the layer, so it waits for his verdict like the masks (#3677). |
| climate: `climate_assignment.json: climate row 'X': STATE_Y anchor [...] is not on a land region`, `... (same rank) both list the region at ...` or `... selects no land` | a re-cut moved a `states` row's anchor off its state, or a redraw left two same-rank rows on one region (#11869) | fix the row's anchor (or drop the duplicate entry; the citations stay), then `--from climate`. |
| land_regions: `climate_assignment.json: N state key(s) no longer name the state at their anchor` (every drift listed) | a state in a climate assignment row was renamed or re-cut (#11869) | fix each listed row's key or anchor (the citations stay), then `--from climate`. |
| climate: `ulthuan_climate.json: STATE_X anchor [...] is not on land` / `lies outside Ulthuan`, or `validate_ulthuan_climate.py` `nagarythe keys: FAIL` | a Nagarythe state was renamed or re-cut (#11805) | fix the row's state key or anchor in `mapgen/config/ulthuan_climate.json` (its canon `source` stays), then `--from climate`. |
| land_regions: `land pixel(s) are sea in the layer` / `biome_grid.png ... not found` or `not the raster ... describes` | the climate layer or the biome grid is older than the coast or the cut | resume with `--from climate` (it runs the layer, then the grid, then land regions). |
| terrain: `biome grid stale` | the grid's inputs moved after the `biome_grid` step (a hub or `climate_overrides.json` edit mid-run) | `--from biome_grid`: farmland was computed from the committed grid, so land regions and building history re-run too. |
| land_regions: economics worksheet "not a state ... row dead" / "re-anchor by hand" | states renamed, merged away, or centroids moved | run `generate_land_regions.py --rekey-economics`: it re-keys a renamed state and re-anchors a row whose old anchor is still inside its state. The rest is Chris's (the rows carry lore values since #3677): send him what it lists as not auto-fixable, never delete or rewrite a row yourself. |
| land_regions: `climate_overrides.json: anchor ... lies in STATE_Y` | a state with a whole-state biome override was renamed or re-cut | fix the row's state key or anchor (the canon citation stays), then `--from biome_grid`. |
| ownership: `STATE_X: drawn state painted with the placeholder colour` | a new state has no paint | `render_state_ownership.py --adopt-new-states` (paints it unowned, touches only fully-placeholder states); say which. |
| pop weights: no entry for STATE_X | new state | `generate_pop_history.py --refresh-weights` (the chain already runs it). |
| building history: `X is not a state` / key rules naming a vanished state | a state name was dropped/changed | map each to current region (anchor -> worksheet row); **Chris decides** restore name / re-key / drop. Never guess. |
| building history: `N jobs exceed 40% of M pops` | merged state's auto farms fill the whole budget, owner (manor) jobs added later push it over | tag-level `set` in `profiles.json` (e.g. `workforce_share` 0.35) with a `justify` entry; state it in the report. |
| adjacencies `--sync` parked rows / new blank rows | lines redrawn | see Adjacencies. |
| adjacencies `--write`: type 'sea' joins land to land (or reverse) | a line's endpoints changed province | Chris retypes the row. |
| splines: `naval layer is stale for the current map` | state ids or ports changed, so the shipped harbours no longer match | after the deploy, Chris runs the desktop naval step (`mapgen/MAP_RUNBOOK.md`, "Route network"); move its output into the repo, then `--from splines`. |

## Adjacencies

- `--review` writes the numbered table + render. **Number = table 'number' column / the number on the render.** The `--sync` line "untyped rows (numbers as in the review table)" is the worksheet row index and is off whenever a drawn line was skipped. Never quote it.
- `prefill_adjacency_numbers.py` writes `#N` into the comment of blank rows (matched by endpoints) so Chris can match rows to the render without counting. It never touches typed rows. Re-run `--review` first after any `--sync`.
- `--sync` parks rows whose line vanished under `stale` (never deletes). Report parked typed rows: a typed canal whose line was redrawn as a plain crossing is Chris's call (he may want it as `sea`); a vanished canal line means the strait definition goes away on `--write`, which can be intentional.
- Untyped = missing strait/crossing definitions. They need type + comment from Chris; `--write` skips blank rows.
- Row typing is Chris's; ask, or propose a table (type + comment per row, with the render) and wait for his yes.

## Commit (after he accepts the visual)

Specific paths, no `git add -A`, no push, end with the `Co-Authored-By` line from the session reminder. `.claude/` is git-ignored: new skill files need `git add -f`. Three commits:

1. tooling/code (`mapgen/*.py`, `worldgen/`, `run_fixture.py`)
2. hand-authored inputs (`mapgen/config/**`, `SOURCES.md`, `state_ownership.png`)
3. generated output (`map_data/`, `common/{history,strategic_regions,strait_definitions}`, `gfx/map/map_object_data`, `localization/**/map`, `mapgen/derived/*` that changed)

`full.ora` is tracked (LFS): commit it only if Chris says so. Leave other sessions' untracked files alone.

## Deploy and in-game check

`.\deploy.ps1`. Its drift guard counts files that exist only in the repo (new files) as "drift" and refuses. Before `-Force`, prove there is no real drift: scan the mod folder for files missing from the repo or newer **and** different. Only then `.\deploy.ps1 -Force`. Verify a few deployed hashes.

Startup check (#14099), before the hand-over:
- If the `splines` stop fired, Chris's desktop naval step comes first (stop playbook); the check refuses while the map editor runs (exit 3).
- Tell Chris that the check is about to open the game on his machine for a few minutes, then run, from the repo root and alone, `powershell -NoProfile -ExecutionPolicy Bypass -File .\startup_check.ps1` (exit codes and output: [testing.md](../../rules/testing.md), "Startup check (agents)").
- Exit 0: hand over, naming the report (`scratchpad/startup_check/<stamp>/report.md`) and how many "other" lines it listed. Exit 1: stop; the new lines are this regen's or the build's, so triage them as in the list below, fix the script, deploy again and re-run. Exit 3, 4, 5 or 6: stop and report the exit and the reason the script gave; do not hand over.

Chris loads the game; then read `Documents/Paradox Interactive/Victoria 3/logs/error.log`. The check covers only up to the main menu, so his load and the triage below still stand.

Triage by source tag (the log names no files; normalise tags/numbers and count):
- `travel_connection_definition`: the route network (`generate_spline_network.py`, #9555) cleared the "no connection node" lines (0 on 2026-10-29). Any `:393`/`:398` line, or a `route_graphics.cpp:734` "non-adjacent" line, is this regen's: the land layer is stale or `PAIR_RULE` no longer matches the engine. `:252` "none of the nodes are connected to another state region" on an island state is a harbour the editor's naval step gave no strip (#9784).
- `country_law_manager` Mercantilism, `concept_religious_trait` loc, `je_meiji_restoration_get_faction_sgui`, `culture_graphics_type`, variable lint: not map output; report, don't fix unprompted.
- Anything naming `map_data`, a state, province, adjacency, pop or building is this regen's: fix the script, never the log.
- The log cannot say whether a session started; ask Chris. Don't call the in-game gate passed without it.

## Reporting

Short. What changed, what is unverified, what is Chris's. Each decision as a one-line question with a recommendation.
