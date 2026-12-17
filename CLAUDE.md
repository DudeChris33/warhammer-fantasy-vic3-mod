# Warhammer Fantasy Overhaul

A total-conversion mod for Victoria 3 that reskins the base game into the Warhammer Fantasy setting, using Clausewitz script (`.txt`), the PDX GUI format (`.gui`) and localization YAML (`.yml`). The supported game version is `supported_game_version` in `.metadata/metadata.json`. The mod is multiplayer-synchronized (`multiplayer_synchronized` in the same file), so scripted content must stay deterministic across clients.

**Scope.** Drawn as states (Chris): the Old World; Ulthuan (2026-10-11); the High Elf colonies (2026-10-12: islands off Lustria and the Southlands, the Gates of Calith and the Lost Isles of Elithis); every island that is not a continent (2026-10-24); Lustria (2026-11-03); Albion (2026-11-12, three states); Nippon (2026-11-22, 26 states; 369, 673 and 678 stay in the painted `far_ocean_islands` realm). Land the generator cannot find by the density of state borders or would give the wrong realm (the colonies, the islands, Albion, Nippon) is listed in `mapgen/config/in_scope_additions.json`. Most Ulthuan, colony and Lustria states have owners and names; the rest of them, Albion and the Naggaroth, Nippon and Cathay states are still unowned (`c:UNO`), and an unnamed state carries a generated `Land NNN` name (`# AUTOGEN` in `localization/replace/english/map/states_l_english.yml`). **Timeline.** The game runs 2502.1.1 to 2602.1.1 IC (`common/defines/00_wh_defines.txt`). The Storm of Chaos and the End Times are out of scope: no scripted content for either (Chris, 2026-10-12); a possible future submod. All oceans are modelled globally; all other land (the Naggaroth, Southlands and eastern mainlands) is emitted as placeholder regions (seeded from `mapgen/config/out_of_scope_continents.json`; `placeholder_regions` in `mapgen/derived/land_regions_index.json` counts them), not as playable content.

## How guidance is organised

Two files are always loaded: this one and [core.md](.claude/rules/core.md) (trust order, vanilla-install rules, **all guardrails**, the build/test gate). Everything else is a **guide** in `.claude/rules/` with a `paths:` frontmatter, loaded when a session reads a matching file with the Read tool.

Auto-loading and the routing table below are a starting point, not a limit: read any other guide whenever you think it would help, and read a neighbour when your work touches its area (a culture needs the localization guide; a map change needs localization for generated names). Observed 2026-09-29 (#5850 canary probes): a Read of a matching file loads its guides in the main session and in sub-agents; Bash `cat`/`head` and a Write with no prior Read load nothing — if you reach files that way, open the guide yourself.

| Working on | Read |
|---|---|
| map, mapgen, sources, strategic regions, straits, map loc | [testing.md](.claude/rules/testing.md) (+ [localization.md](.claude/rules/localization.md)) |
| cultures, religions, traits, countries, formables, tag registry | [peoples.md](.claude/rules/peoples.md) + [localization.md](.claude/rules/localization.md) (+ [heraldry.md](.claude/rules/heraldry.md) for new tags) |
| coats of arms, flags, colour palette | [heraldry.md](.claude/rules/heraldry.md) (+ [peoples.md](.claude/rules/peoples.md)) |
| other `common/`, `events/`, vanilla restoration, neutralizing real-world refs anywhere | [scripting.md](.claude/rules/scripting.md) |
| localization | [localization.md](.claude/rules/localization.md) |
| `gfx/`, `interface/`, `gui/` | [interface.md](.claude/rules/interface.md) (+ [scripting.md](.claude/rules/scripting.md); [testing.md](.claude/rules/testing.md) for `gfx/map/`) |
| docs, rules, memory, agents, skills | [docs.md](.claude/rules/docs.md) |

## Layout

| Path | Contents |
|---|---|
| `common/` | Script "database" definitions, one subfolder per game database. Which vanilla folders are blanked is governed by `replace_paths` in `.metadata/metadata.json` — see [scripting.md](.claude/rules/scripting.md) before assuming an empty folder is a gap. |
| `events/` | Event script files (`.txt`) |
| `interface/` | `.gfx` sprite/icon declarations (currently only `.gitkeep`) |
| `gui/` | `.gui` overrides; today one blank override of vanilla's tsar-points journal widgets, which fail to parse once `common/game_concepts` is replaced (#10327) |
| `gfx/` | Art assets and script-like gfx overrides — see [interface.md](.claude/rules/interface.md) |
| `music/` | Override copies of two vanilla DLC music files (#10327); shipped by `deploy.ps1` |
| `localization/english/`, `localization/replace/english/` | New loc, and loc that overrides vanilla text |
| `map_data/` | Map and state regions — generated; see [testing.md](.claude/rules/testing.md) |
| `mapgen/` | Offline map generator + validator toolchain (Python); named `mapgen`, not `tools`, because vanilla reserves a `tools` folder — see [testing.md](.claude/rules/testing.md) and `mapgen/MAP_RUNBOOK.md` |
| `artgen/` | Offline interface-art generator (Python, runs in `mapgen/.venv`): rebuilds vanilla icons by recipe from the vanilla file plus a committed master, as overrides at their vanilla `gfx/` paths. Not shipped (not in `deploy.ps1`) — see [interface.md](.claude/rules/interface.md) and `artgen/README.md` |
| `sources/` | Local-only reference imagery, git-ignored except three key sources tracked in Git LFS (the `!sources/...` lines in `.gitignore`, among them `full.ora`); provenance in `mapgen/SOURCES.md` |
| `scratchpad/` | Git-ignored, local-only: Claude's renders, previews and QA overlays (the `render_*.py` and `--render` outputs). `mapgen/derived/` keeps only the artifacts other stages read — see [testing.md](.claude/rules/testing.md) |
| `docs/` | Read-only game-generated script reference (`docs/*.log`) |
| `planning/` | Review-panel targets, `tag_registry.md`, `planning/economics/` (economics design notes) and the maestro skills' gitignored `.cache/` scratch. Not the tracker — the maestro board is. |
| `.metadata/metadata.json` | Mod descriptor |
| `deploy.ps1` | Mirrors the shipping folders into `Documents/Paradox Interactive/Victoria 3/mod/warhammer-fantasy` (the repo itself lives outside the game's mod folder — see [core.md](.claude/rules/core.md)); `-Pull` copies editor/game output back, `-Force` discards it |
| `startup_check.ps1` | The one launch an agent may make (#13977): starts the game on the deployed build, waits for the main menu, closes it and reports new `error.log` lines naming mod files or keys; run after `deploy.ps1`, before a load goes to Chris — see [testing.md](.claude/rules/testing.md), "Startup check (agents)" |

## How to work here

- **Skills** in `.claude/skills/`, invoked with `/<name>`. Work tracking runs on the **maestro board** (via the maestro MCP), not local files; the board item's markdown workspec is the work record. `maestro-*` and `sites-verify` are Maestro pack skills — don't edit them locally. `review-panel`, `project-memory`, `map-regen`, `dot-warp` and `anchor-dots` belong to this repo.
  - `/maestro-task <description>` — explore, clarify, file work item(s) (stage=inbox)
  - `/maestro-scope <item-ids>` — scope item(s), append a `## Approach`, push back (stage=planned)
  - `/maestro-build <item-ids>` — claim, execute the plan with full build discipline, land at review/done
  - `/maestro-auto <item-ids>` — scope + build in one mostly-autonomous run, one approval gate
  - `/maestro-run <plan-id>` — execute an approved Plan in waves with fresh sub-agents
  - `/maestro-review` — commit-bound verdict for a teammate's ask, or the closing pass of your own build; code reviews of `common/`/`events/` diffs also answer the review checklist in [scripting.md](.claude/rules/scripting.md)
  - `/maestro-vibe <description>` — small change with build discipline, no board ceremony; in this repo it files no history item (skip the skill's step 9; a step 10 lesson names the commit) — the commit is the record
  - `/maestro-release-note` — draft the next release note from the actual diffs
  - `/sites-verify <url>` — look at a deployed maestro site (real pixels)
  - `/map-regen` — full map regen after Chris re-exports `full.ora`: manifest, provinces through adjacencies, offline gate, state-level renders, commit/deploy/`error.log` triage, with the stop-and-fix playbook from the 2026-10-15 run
  - `/dot-warp <what>` — warp a source map onto the canvas through paired dots (Chris's dot `.ora` sheets, dots Claude proposes, or a handle transform he shows) and project its borders, cities, rivers and art into `scratchpad/dotwarp/`; the one home of the dot-warp method, rulings and lessons
  - `/anchor-dots <source>` — propose paired anchor dots between any source image and the canvas for Chris's review: precise shared landmarks, leave-one-out fit, disagreement renders and the two dot sheets, all in `scratchpad/dots/`
  - `/review-panel <target>` — convene the five-expert review panel on a plan, a diff, or a rendered artifact
  - `/project-memory` — show memory state
- `.claude/maestro.json` holds `workspace` only (checked 2026-12-10), so the skills stamp no Product; they prompt to create the file if missing. A Maestro "project" (Kislev, Bretonnia, The Empire of Man, Nippon & Oceania, …) is a workspace effort with its own board, listed by `list_projects(workspace)`. Since 2026-12-17 workspace 70 has one project per region (Chris), and every task is filed into a project, never the Intake: a task about one region goes to that region's project (Sylvanian vampires belong to The Empire of Man); Skaven work goes to Skaven and Chaos work to Chaos, wherever it sits; map pipeline, textures, hubs, sea zones, climate and strategic regions go to Map; work spanning more than one region goes to Global; tooling, docs, rules, skills and Maestro upkeep that touch no game content go to Operations (Chris, 2026-12-17). Every bugfix task goes to Bugs (project 241), whatever its region or area; this beats the routing above, and new content, redesigns and balance passes still go where they fit (Chris, 2026-12-17; workspace rule `bugfixes-go-to-bugs`). A task on the Later horizon also goes to the project it fits, but in no goal, and the agent team does not pick it up (Chris, 2026-12-17; this reverses his 2026-12-10 ruling, and the Later project is archived). Each regional project carries one goal per in-game load test; the workspace rule `regional-deep-dive-goal-versions` says which goal a new task joins and holds the current counters.
- **No `Apply rules:` lines.** A new workspec names the guide file to read (`.claude/rules/<name>.md`) instead. Older items carry `Apply rules: rules-<name>`; those slugs pointed at the Maestro copy of the guides, retired 2026-11-12 (#10780), so a work packet lists them under `rules.missing`. That is expected: read `.claude/rules/<name>.md` and carry on.
- **Sub-agents** in `.claude/agents/`: `docs-updater` (update docs from a diff) and `security-review` (MP-desync and content-integrity review) are spawned by the build skills; `loremaster` (canon), `cartographer` (map craft), `geographer` (physical plausibility), `vic3-modding-expert` (engine correctness) and `game-designer` (play and scope) are the read-only `/review-panel` reviewers. Each starts from the guides named in its brief and may read others.

### Workflow chain

```
Bug or feature idea
      │
      ▼
/maestro-task   ── files ──►  board item, stage=inbox (the workspec)
      │
      ▼
/maestro-scope  ── appends ─►  ## Approach on the workspec (legacy name: ## Plan), stage=planned
      │
      ▼
/maestro-build  ── executes ─►  commits + activity trail, stage=review/done
```

`/maestro-scope` must never be skipped — it is where file-level decisions get pinned down. `/maestro-auto` runs scope + build as one approval-once run; `/maestro-vibe` is the lightweight path for a change too small to track, and leaves no board item here. `/review-panel` is optional and can run at any point; its ruling is advisory and on anything visual the user is the final gate.

### Autonomy model

The generation/iteration loop is where to run long and unattended; sourcing and the visual verdict are where to stop and hand back. The failures on this project have come from stopping too early inside the loop (at an offline-green checkpoint) and from trying to own the two ends that are the user's.

- **Run autonomously** inside the tooling loop: edit a generator, LUT or hand-authored input, re-derive, run the offline gate, **render the map and send the PNG**, read it, diagnose, go again. Iterate to convergence; chain several regen→render passes in one turn. The concrete commands are in [testing.md](.claude/rules/testing.md).
- **Always stop and hand back** for: sourcing (choosing, adding, swapping or marking up imagery in `sources/` is Chris's — better source beats more tuning; if a result is capped by the source, say so and ask); the visual verdict (render, send, say what you see and what you'd change, then wait for accept/reject); and irreversible or scope-widening steps (`git commit` of map bitmaps only after the user accepted the visual; `git push` of `main`; new top-level folders).
- A loop-shaped request ("get the coastline right") means: iterate to convergence, render, return the PNG plus a recommendation — not a single edit-then-ask cycle.

## Memory layers

- **Claude Code memory** (`~/.claude/projects/.../memory/`) — per-device, per the memory-system instructions in the system prompt.
- **Maestro knowledge** — one base: the workspace (`workspace` in `.claude/maestro.json`), which work packets read automatically. Do not mirror Claude Code memories into it, and do not write to the Product knowledge base (the `project` id): it is frozen as a searchable archive (2026-11-12, #10780 — nothing surfaced it, so the memory copies written there were never read). A lesson a later session needs from a work packet goes to the workspace once, through the maestro skills' own lesson step (`add_knowledge`, or `update_knowledge` on a match; at most one per item), and not at all when a guide in `.claude/rules/` already carries it. **Maestro knowledge can be stale**: treat a hit as a lead, not a fact, and verify it against the repo (`.claude/rules/`, the code, `git log`) or the current Claude Code memory before acting on it. When the two disagree, the repo wins; correct the entry with `update_knowledge` or retire it with `deprecate_knowledge`. Chris works on a single machine with no Maestro agents (2026-11-12), so the repo and Claude Code memory are the record.
- Current work state lives on the maestro board, not in a repo scratchpad. Long-lived conventions belong in a guide under `.claude/rules/`.
