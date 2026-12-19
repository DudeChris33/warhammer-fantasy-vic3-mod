# Core Rules

Always loaded, like `CLAUDE.md`. Everything here is non-negotiable; area detail lives in the path-scoped guides (routing table in `CLAUDE.md`).

## Trust order

On conflict, in this order — then fix the losing side to match:

1. `docs/*.log` — what the game engine actually accepts.
2. The vanilla install — what shipped content actually does.
3. `.claude/rules/` — this repo's conventions.
4. Existing script patterns already committed in `common/`/`events/`.

## Vanilla install

The unmodded Victoria 3 install is on disk and is the authority on the shape of the data this mod replaces (file formats, naming, what a "normal" entry looks like). **Read the vanilla file before authoring its mod counterpart.** `docs/*.log` says what syntax is legal; vanilla says what real content looks like.

```
C:\Program Files (x86)\Steam\steamapps\common\Victoria 3\game
```

Its layout mirrors this mod's (`common/`, `events/`, `gui/`, `interface/`, `gfx/`, `localization/english/`, `map_data/`, …). Useful starting points: `game/map_data/` and `game/map_data/state_regions/` (map and state formats — see [testing.md](testing.md)), `game/common/<db>/` (canonical example set for any database — see [scripting.md](scripting.md)), `game/localization/english/` (vanilla key names — see [localization.md](localization.md)).

A private, read-only GitHub mirror of vanilla's `common/`, `events/`, `localization/` and `map_data/` exists for machines where the Steam install isn't reachable; ask the user for its URL when needed. It is not part of this repo and nothing from it is committed here. Copy what's needed into this mod folder and modify the copy.

External references are fine for background — the Vic3 modding wiki (`https://vic3.paradoxwikis.com/Modding`) and Paradox dev diaries (design intent behind a mechanic). `docs/*.log` or the live vanilla install wins on exact syntax and current behaviour; older dev diaries predate patches, so flag one that may be outdated.

## Guardrails

Each is one line here; the detail is in the owning guide. A breach is costly or hard to reverse, so these are never moved behind a guide.

- **The repo is not the mod folder.** The repo lives at `Documents/Modding/Vic3/warhammer-fantasy`; `Documents/Paradox Interactive/Victoria 3/mod/warhammer-fantasy` is a deploy target (only `.metadata`, `common`, `events`, `gfx`, `gui`, `interface`, `localization`, `map_data`, `music`, `thumbnail.png`) so `sources/`, `mapgen/`, `.git`, `planning/`, `.claude/` stay out of the Workshop upload. Edit in the repo, never in the deployed copy; `deploy.ps1` mirrors repo → mod folder and refuses to overwrite files the game or map editor wrote there until you run `deploy.ps1 -Pull`. A new shipping folder must be added to `$shipDirs` in `deploy.ps1`.
- **Never write to the vanilla install** — read-only reference; copy and edit the copy. Note the in-game map editor itself writes into the base-game folder (`mapgen/MAP_RUNBOOK.md`), so follow its steps and `git diff` after every editor save.
- **Never hand-edit `docs/*.log`** — the game generates them.
- **Confirm before use**: every effect, trigger, modifier, event target, on_action and custom-loc key must be confirmed in the matching `docs/*.log`; never invent content or leave a `{{...}}` placeholder. Detail: [scripting.md](scripting.md).
- **Determinism**: the mod is multiplayer-synchronized (`.metadata/metadata.json`). No non-seeded randomness, nothing reading time/filesystem/OS state, no debug-only effects. Use the game's seeded `random_list`/`random`. Script cannot read or write outside this mod folder, and nothing should assume it can.
- **Never hand-edit a generated map file**; regenerate through the file's owner — a `mapgen/` script or, for `map_data/heightmap.heightmap`, the in-game map editor. The ownership table is in [testing.md](testing.md). Generated files: `map_data/` except `default.map`'s hand-authored keys (`sea_starts` and `lakes` are generated) and the authored readme `map_data/state_regions/state_regions.md`; everything tracked under `mapgen/derived/`; `mapgen/registration/*.json`; `common/strategic_regions/*`; `common/history/states/*`; `common/history/pops/*`; `common/history/population/*`; `common/history/countries/*`; `common/history/buildings/*`; `common/history/military_formations/*` (owner `mapgen/generate_military_history.py`, #12074); `common/strait_definitions/canals.txt`; `mapgen/config/building_history/vanilla_buildings.json` and `vanilla_pm_mix.json` (owner `mapgen/measure_vanilla_buildings.py`, from the vanilla install, #12166, #14384); `localization/**/map/*` (including `localization/replace/english/map/states_l_english.yml`); `gfx/map/map_object_data/generated_map_object_locators_*`; `gfx/map/spline_network/spline_network.splnet` (owner `mapgen/generate_spline_network.py`; its naval layer comes from the map editor's naval step, `mapgen/MAP_RUNBOOK.md`); `gfx/map/textures/{flatmap,land_mask}.dds`; `gfx/map/textures/colormap.dds` (owner `mapgen/generate_colormap.py`, from the terrain TGAs, #6618); `gfx/map/dynamic_masks/exclusion_mask.dds`; `gfx/map/water/{watercolor_rgb_waterspec_a,flowmap,foam_map}.dds` and `gfx/map/masks/coast_distance.dds` (owner `mapgen/generate_sea_surface_textures.py`); `gfx/map/terrain/detail_{index,intensity}.tga` and `mask_*.png` (owner `mapgen/generate_terrain_masks.py`; the TGAs are gitignored and rebuilt from the masks by `--from-masks`); `gfx/map/masks/mask_dynamic_*.png` and the 24 `gfx/map/map_object_data/generated/*_dynamic_*_objects_generator_*.txt` (owner `mapgen/generate_dynamic_masks.py`; the text files are gitignored and rebuilt from the masks by `--from-masks`); `common/terrain_manipulators/provinces/allowed_provinces.txt` (owner the map editor's SAVE, copied in by `mapgen/check_allowed_provinces.py --stamp`, `mapgen/MAP_RUNBOOK.md`, #13606); `gfx/map/masks/season_placement_mask.dds`, `gfx/map/masks/snow_carve_mask.png` and `gfx/map/environment/season_settings.txt` (owner `mapgen/generate_season_masks.py`; never save the in-game season panel over them); the 41 non-dynamic `gfx/map/map_object_data/generated/*.txt`, their `gfx/map/map_object_data/*.bin` and `gfx/map/textures/{colormap_tree,windmap_tree}.dds` (owner `mapgen/generate_vegetation.py`). Hand-authored inputs meant to be edited deliberately are listed in testing.md. The same holds for interface art `artgen/` owns: the `gfx/` overrides listed in `artgen/currency_icons.json` are regenerated by `artgen/currency_icons.py`, never painted by hand ([interface.md](interface.md)).
- **Sources and state borders are Chris's to change** — imagery in `sources/`, the magenta state-border network, the `province_merges` and `state_merges` layers of `full.ora`. Province cuts inside a state may move via the generator; state borders stay frozen. If a result is capped by the source, say so and ask for imagery — never browse for or substitute your own. `--update-manifest` follows a user source change, never precedes one.
- **The rendered map is the gate**: render it, send the PNG, state what you see, and wait for Chris's verdict before committing map bitmaps or calling a map done. A green offline check is a precondition, never a stopping point.
- **Git**: no `git add -A` (stage specific files), no `git push` of `main` unless asked (task branches may be pushed; Chris, 2026-12-02), no personal absolute paths in committed script, loc, gui or gfx files.
- **No drive-by refactors**: touch only what the task needs; no new top-level folders without checking.
- **Every board item gets a Horizon and a Stage** when it is filed, by any skill or session, and keeps both: Horizon is column `moscow` (`horizon` on Bugs and Operations), a sub-item takes its parent's; Stage is column `stage`, `inbox` for new work. Never clear either, and after moving an item to another project check both survived. The meanings (Chris, 2026-12-17): `now` is urgent, used only when Chris says pick it up immediately; `next` is standard work and the default; `later` is an idea Chris wants written down so it isn't forgotten but not built yet, so a `later` task sits in the project it fits, in no goal, and no one builds it until Chris promotes it. A PreToolUse hook (`.claude/hooks/require_board_fields.py`) blocks a `create_board_item` missing either and an `update_board_item` that clears either (Chris, 2026-11-29; Stage added 2026-12-17 after 7 items without a horizon and 12 without a stage). Items filed in the Maestro web app bypass the hook: an agent that meets one without a horizon or stage sets `next` / `inbox` and says so.
- **Only humans launch the game.** No AI of any kind (Claude sessions, sub-agents, Maestro agents, any other tool or model) starts Victoria 3, its launcher or the map editor (no `victoria3.exe`, Steam link or computer-use `open_application`); Chris launches it. A session deploys when its task allows (`deploy.ps1` refuses while the game runs), then hands the in-game check to Chris and moves the item to `review` with the check listed. When Chris asks a session to drive the game he already has open, it refocuses that window and never starts another. A PreToolUse hook (`.claude/hooks/block_game_launch.py`) blocks the launch commands (Chris, 2026-11-29: a session's own launch put a second copy beside his map editor, which ran out of memory). **One exception** (Chris, 2026-12-15, #13977): an agent may run the startup check, `powershell -NoProfile -ExecutionPolicy Bypass -File .\startup_check.ps1` from the repo root, alone and on `main`'s unedited copy; it refuses while the game, map editor or launcher runs, never clicks, and closes the game itself. Before each run the agent tells Chris, where he is working with it, that the game is about to open on his machine (#14099; a notice, not a request: it does not wait for an answer). The hook allows nothing else ([testing.md](testing.md), "Startup check (agents)").

## Build + test gate

There is no compiler and no automated test suite for Clausewitz script — validation is loading the mod in Victoria 3.

1. If the change touches `map_data/`, `common/strategic_regions/`, map loc or source-registration data, run the offline map gate first (see [testing.md](testing.md)).
2. Run `.\deploy.ps1` (repo root) to mirror the shipping folders into the game's mod folder (it runs `mapgen/validate_references.py`, the reference and text check, first and refuses on any error; [testing.md](testing.md)), then run the startup check (command in [testing.md](testing.md)) and fix any new line naming a mod file before the load goes to Chris (exit codes in [testing.md](testing.md), "Startup check (agents)"). Then ask Chris to launch Victoria 3 with this mod enabled (only humans launch it, see Guardrails). He gets into a game session if the change touches `events/` or `history/` — main-menu parsing alone won't catch every error.
3. Check `logs/error.log` (`Documents/Paradox Interactive/Victoria 3/logs/error.log`; the deployed mod is `.../Victoria 3/mod/warhammer-fantasy/`) after every change touching `common/`, `events/`, `gui/`, `localization/` or `map_data/`.
4. Any new line referencing a file of this mod is a failure. Fix the **script**, never the log; never edit `error.log` or any game-owned file to make an error disappear.
5. Never claim a change is "tested" without having loaded the mod in-game and checked the log.

**Regression rule.** When fixing a bug confirmed via `error.log` or in-game behaviour, first reproduce it (capture the exact error line or observed behaviour) before changing script, so the fix can be verified against the same reproduction.

Docs-only changes touch no game-read file and have no in-game gate.

## Localization and presentation

Domain logic lives in `common/` and `events/`; presentation text in `localization/`; UI layout in `gui/` + `interface/`. Never hardcode display text in script — every new user-facing key gets an entry in `localization/english/` (overrides of vanilla text go in `localization/replace/english/`, never by editing base-game files). Detail: [localization.md](localization.md).

## Philosophy

- Read before editing — the relevant `docs/*.log` entry, the vanilla counterpart, and sibling files in the target folder first.
- Minimal changes — a bug fix touches the smallest set of files that fixes it.
- Confirm with the user when a design decision isn't pinned down by the item's `## Approach` (legacy `## Plan`).
- Judgment: when a technical call is Claude's to make, make it with a rationale rather than deferring; treat inherited tooling and scaffolding as suspect and audit it rather than preserving it blindly.

## Delivery checklist

- [ ] Every effect/trigger/modifier/event target used is confirmed present in the matching `docs/*.log`
- [ ] New user-facing text has a `localization/english/` (or `localization/replace/english/`) entry
- [ ] No non-deterministic script added
- [ ] Mod loaded in-game and `logs/error.log` checked clean for this mod's files
- [ ] Only specific, relevant files staged — no `git add -A`
- [ ] Board item landed at `review`/`done` with its activity trail updated (commits, verification) — via the maestro MCP, not a local file move

**When to move an item to `review`** (Chris, 2026-10-28): as soon as the files for the task are written and committed and all that remains is a final check — a deploy and in-game load Chris must unblock, an offline gate that could not run, an accepted render. That is exactly what `review` is for. State the unrun checks in the activity trail; do not hold the item at `building` waiting for them. `building` means files are still being written.
