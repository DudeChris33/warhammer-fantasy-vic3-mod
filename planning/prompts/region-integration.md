# Prompt: research a region and file its full-integration epic

Copy everything below the line into a new session. Fill the `{...}` slots first; delete any line that does not apply. Derived from the Nippon run (2026-11-25, epic #12034).

---

Research {REGION}'s Warhammer Fantasy lore in depth, then turn it into maestro board items (via `/maestro-task`) that take {REGION} from its current state to fully playable for the 2502–2602 IC game.

## Slots

- Region: **{REGION}** (realm stem `{NN_stem}`, e.g. `13_cathay`)
- Peoples already authored: {culture ids, religion ids, or "none"}
- Real-world analogue in vanilla Victoria 3: {e.g. China / CHI, or "none"}
- Name rule in force: {e.g. real names allowed / invented only; cite the ruling and date}
- Maestro project to create: **{PROJECT NAME}** (I authorize creating it)
- Extra rulings: {any}

## Standing rulings (check each against the repo and memory; the repo wins)

- 2502–2602 IC. No Storm of Chaos or End Times content. End Times or Storm of Chaos text may be read only as evidence of what existed before it, never scripted.
- Ported vanilla content keeps its DLC gate (`dlc = …`, `has_dlc_feature = …`).
- Strategic regions are mine (my .ora exports). State borders and sources are mine. Never hand-edit generated files.
- "The Old World" means Games Workshop's 2024 tabletop game.

## Phase 0: before anything else (read-only)

1. **Check for parallel work.** Search the board (`search_items("{REGION}", include_finished=true)`) and other sessions (`list_sessions`, `search_session_transcripts("{REGION}")`), plus `git branch -a` and `git worktree list`. If a map, regen or tag item for {REGION} is in flight, build on it. **Never run a map regen in this session.** If the map is stale, it is its own item, or it is already being done elsewhere.
2. **Audit what exists. Don't trust this prompt's list.** Look at:
   - cultures, religions, traits and their modifiers
   - power bloc names and clothing triggers
   - the tag registry, country definitions and `mapgen/config/country_history/`
   - the `map_data/state_regions/{NN_stem}.txt` keys, against `mapgen/derived/state_ownership.json` (drawn vs placeholder)
   - `in_scope_additions.json` and `out_of_scope_continents.json`

   Generated loc keeps names for state keys that no longer exist, by design. Don't report those as live.

## Phase 1: research (read-only, no repo edits)

Sources, in trust order. Cite every claim:

1. **GW canon:** WFB army books, rulebooks, White Dwarf, Black Library, WFRP sourcebooks, canon maps (note which map labels what).
2. **Warhammer: The Old World** and its Arcane Journals.
3. **Total War: Warhammer I–III.** The TW wiki is behind a Cloudflare challenge: don't bypass it.
4. **Secondary sources, as leads only:**
   - **ChaosRobie's IEE mod**, read locally. Loc is in `sources/cr_immortal_empires_expanded/text/db/*.loc.tsv` (`regions_onscreen_*`, `provinces_onscreen_*`, `campaign_areas_of_interest_*`). Regions are in the lookup `campaign_maps/cr_combi_expanded_map_1/cr_combi_expanded_lookup.tga`, decoded with `worldgen.cr_partition.decode_lookup`, with names via `propose_cr_borders.read_cr_names`.
   - Fan maps such as gitzmansgallery.com.
   - The wikis: **Lexicanum** via the browser pane, with same-origin `fetch('/wiki/…')` and `/mediawiki/api.php?action=query&list=search&srwhat=text`. **Warhammer Fantasy wiki** via `?action=raw` and `/api.php`. A **local scrape** in `wiki_references/whfb_fandom/pages/`.

**What to cover:**
- geography and named places
- peoples
- government, offices and rulers
- religion
- military, ships and monsters
- economy and trade (goods, partners)
- magic
- history to 2502
- relations
- canon events inside 2502–2602

**Labelling rules:**
- Give every fact a confidence tag: canon / canon-ET / author-QA / TW / fan-mod / fan map / wiki / real-history analogue / INVENTED.
- Flag contradictions and parody (1st–3rd edition puns). Say "canon silent" where it is.
- A lore name that echoes a real-world or vanilla name is used as written; never offer a coined alternative for the resemblance (Chris, 2026-12-10). Flag only real names that have no lore source.

**Name projection:** if IEE covers the region, project its region names onto our states. Use an existing warp: `scratchpad/dots/<region>/corr.npz` pairs, or a `mapgen/registration/*` record. The IEE dots frame (1580×950) is the 1600×970 map PNG cropped at (10, 10). The lookup is 2× the PNG. Reference script: `scratchpad/nippon/render_names.py`.

**Output:** `scratchpad/{region}/dossier.md`. It isn't authorized for use until I approve.

## Phase 2: integration map

Read the vanilla counterpart and the mod's current state for each system:
- tags and history, heraldry, state and hub names
- cultures, religion, interest groups and characters, laws, government types
- companies, journal entries, decisions, events, buildings and production methods
- formables, power bloc names, diplomacy, units, loc

For each system, list:
- what canon supports and what must be invented
- the mechanic to reuse
- dependencies

**Vanilla-analogue option:** if a real-world analogue exists in vanilla, inventory its content: journal entries, laws, government types, social hierarchies, decisions, events, companies, characters. Note each piece's DLC gate. Note what's in `replace_paths` and what was never restored.

Follow `.claude/rules/peoples.md`, `localization.md`, `heraldry.md`, `scripting.md` and `testing.md`.

## Phase 3: STOP and show me

- The dossier's headline findings: canon gaps, parody, and each proposed invention.
- **A labelled map render** of our states with the projected names, the proposed ownership and the outlying islands. I judge names and ownership on a picture, not a list.
- A draft item table: title, scope, depends-on, priority, lore confidence.
- Open decisions as yes/no questions. Always ask:
  - Tag count, and who owns which state.
  - The capital.
  - Port the vanilla analogue's content and reflavour it? If yes: **vanilla ids** (culture, religion, tag, traits) with display names overridden in `localization/replace/`, or the mod's own ids?
  - Canon names vs invented names for the faith and the culture.
  - How much invented content is allowed.
  - Region-only mechanics (journal entries, laws, events) even if other regions have none?

Don't file anything until I approve the table.

## Phase 4: file (after approval)

1. `/maestro-task`. Board from `.claude/maestro.json`; stamp product `project` and the new Maestro project (`milestone` column) on every item.
2. Create the Maestro project with `manage_project(action=create)`.
3. Store the dossier once as a workspace doc: `upsert_workspace_doc(kind=fact, slug={region}-lore-dossier)`. Include the rulings, the name projection table and the vanilla content list. Every item cites it by slug, because `scratchpad/` is gitignored.
4. File one epic, "{REGION}: full integration", then each child with `parent=<epic>`.
5. Each child is a self-contained workspec:
   - the human block on top
   - the guide files it must read
   - the shared constraints stated **in full** (no "see other item")
   - dependencies
   - a render or in-game approval gate where it's visual
6. Split on separable work. Roll trivia into one housekeeping item. One child always brings the records up to date: the tag registry, guide exceptions, and Maestro decisions via `update_knowledge`.
7. Set the epic's plan: `update_board_item(plan={waves, depends})`.
8. Report as a table: id link, title, priority, parent, depends-on. Then list the open questions left for scoping.

Save any new ruling I make to Claude Code memory, with the date and the reason.
