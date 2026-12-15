**Superseded 2026-12-02 (#12093).** This is the epic's original prompt (2026-11-25), kept as a record. Its tag
list (`KSV` and nine start tags) and the faith id `cult_of_ursun` predate the rulings: Kislev starts as the one
Tzardom `KIS` (#12081), `PRA`, `UNG` and `ERE` are releasable, the other six tags are retired (#12082). The rulings
are in the workspace knowledge entry `kislev-lore-dossier`.

Research Kislev's Warhammer Fantasy lore in depth, then turn it into maestro board items (via `/maestro-task`) that take Kislev from its current state to fully playable for the 2502–2602 IC game.

## Slots

- Region: **Kislev** (realm stem `01_kislev`). That realm file also holds northern Empire states (Talabecland, Ostermark, Nordland, Ostland, Schadensumpf, the Wasteland, Gryphon Wood, Laurelorn): out of scope here. Kislev here means the states owned by the Kislev tags, plus `STATE_TROLL_COUNTRY` (filed in `00_norsca.txt`, owned by TRO) and `STATE_HIGH_PASS` (in `01_kislev.txt`, unowned).
- Peoples already authored: cultures `gospodar`, `ungol` (`common/cultures/kislevite_humans.txt`); religion `cult_of_ursun` (`heritage_old_world_pantheon`). Uvetovsk (`UVE`, `05_southern_realms`) also carries both cultures.
- Tags already authored: 10, approved 2026-08-30 (`planning/tag_registry.md`, section 01 KISLEV): formable `KIS`; start tags `KSV ERE PRA UNG TRO BOL VOL DOL ROP`. Definitions in `common/country_definitions/01_kislev.txt`, history in `mapgen/config/country_history/01_kislev.json`.
- Real-world analogue in vanilla Victoria 3: **a Slavic mashup, not Russia alone** (Chris, 2026-11-25). Candidates to inventory: Russia (`RUS`; `common/journal_entries/03_russia.txt`, `08_russia_provisional_government.txt`, `events/russia_events*`), Poland (`00_poland.txt`, `08_ip5_congress_poland.txt`, `events/poland_events.txt`), and the Balkan Slavic content (`05_serbia.txt`, `05_bulgaria_je.txt`, `05_balkan_national_awakening.txt`, `05_balkan_wars.txt`, `05_creation_of_yugoslavia.txt`, `events/balkans_events`, `events/bulgaria_events.txt`). Pick per piece, not per country. `events/russia_events` is in `replace_paths` (blanked); check the rest.
- Name rule in force: real Russian/Slavic personal names are allowed. Kislev's Russian names were the precedent for the far-lands rule (Chris, 2026-10-18; memory `project-far-lands-naming-rule`). Whether that rule's ban on real place names, dynasties and famous figures applies is decided **case by case during scoping**, not up front: Kislev has far more lore than the far lands (Chris, 2026-11-25). The dossier flags each real-world name it finds; each item's scope rules on its own names.
- Maestro project to create: **Kislev Integration** (I authorize creating it)
- Extra rulings:
  - **Kislev starts unified, as in canon** (Chris, 2026-11-25). One Tzardom owns Kislev at 2502.1.1.
  - **The Tzardom is `KIS`** (Chris, 2026-11-25), today a formable; it becomes the start tag.
  - **The other nine tags** (`KSV ERE PRA UNG TRO BOL VOL DOL ROP`) no longer start. Whether each one is worth keeping as a releasable tag (like vanilla's `BRI` Brittany) or should be dropped is decided by the `loremaster` and `game-designer` agents, per tag (Chris, 2026-11-25). See Phase 2.
  - **Start ownership is set by the lore research** (Chris, 2026-11-25): which states `KIS` owns, including Troll Country and the High Pass. The dossier states it with citations. It comes from `mapgen/config/state_ownership.png` (read by `mapgen/read_state_ownership.py`): repainting it and re-reading is its own item, never a hand edit of `state_ownership.json`.
  - **The capital is Kislev city, in whichever state it lands in** (Chris, 2026-11-25). Today that is `STATE_THE_DOBRYRION`. Confirm it against the hub placement; don't assume it.

## Standing rulings (check each against the repo and memory; the repo wins)

- 2502–2602 IC. No Storm of Chaos or End Times content. End Times or Storm of Chaos text may be read only as evidence of what existed before it, never scripted.
- Ported vanilla content keeps its DLC gate (`dlc = …`, `has_dlc_feature = …`).
- Strategic regions are mine (my .ora exports). State borders and sources are mine. Never hand-edit generated files.
- "The Old World" means Games Workshop's 2024 tabletop game.

## Phase 0: before anything else (read-only)

1. **Check for parallel work.** Search the board (`search_items("Kislev", include_finished=true)`, also each tag id) and other sessions (`list_sessions`, `search_session_transcripts("Kislev")`), plus `git branch -a` and `git worktree list`. If a map, regen or tag item for Kislev is in flight, build on it. **Never run a map regen in this session.** If the map is stale, it is its own item, or it is already being done elsewhere.
2. **Audit what exists. Don't trust this prompt's list.** Look at:
   - cultures, religions, traits and their modifiers
   - power bloc names and clothing triggers
   - the tag registry, country definitions and `mapgen/config/country_history/01_kislev.json`
   - the `map_data/state_regions/01_kislev.txt` keys (and `STATE_TROLL_COUNTRY` in `00_norsca.txt`), against `mapgen/derived/state_ownership.json` (owner and drawn vs placeholder)
   - `in_scope_additions.json` and `out_of_scope_continents.json`
   - the states' current names: any `# AUTOGEN` entries in `localization/replace/english/map/states_l_english.yml`

   Generated loc keeps names for state keys that no longer exist, by design. Don't report those as live.

## Phase 1: research (read-only, no repo edits)

Sources, in trust order. Cite every claim:

1. **GW canon:** WFB army books (incl. the 6th-edition Kislev list), rulebooks, White Dwarf, Black Library, WFRP sourcebooks (e.g. *Realm of the Ice Queen*), canon maps (note which map labels what).
2. **Warhammer: The Old World** and its Arcane Journals.
3. **Total War: Warhammer I–III.** The TW wiki is behind a Cloudflare challenge: don't bypass it.
4. **Secondary sources, as leads only:**
   - **ChaosRobie's IEE mod**, read locally. Loc is in `sources/cr_immortal_empires_expanded/text/db/*.loc.tsv` (`regions_onscreen_*`, `provinces_onscreen_*`, `campaign_areas_of_interest_*`). Regions are in the lookup `campaign_maps/cr_combi_expanded_map_1/cr_combi_expanded_lookup.tga`, decoded with `worldgen.cr_partition.decode_lookup`, with names via `propose_cr_borders.read_cr_names`.
   - Fan maps such as gitzmansgallery.com.
   - The wikis: **Lexicanum** via the browser pane, with same-origin `fetch('/wiki/…')` and `/mediawiki/api.php?action=query&list=search&srwhat=text`. **Warhammer Fantasy wiki** via `?action=raw` and `/api.php`. A **local scrape** in `wiki_references/whfb_fandom/pages/`.

**What to cover:**
- geography and named places (oblasts, stanitsas, the Dobryrion, the Lynsk, the Tobol, the Urskoy, the High Pass, Troll Country)
- peoples (Gospodars, Ungols, Ropsmenn, Dolgans; Kislevites abroad)
- government, offices and rulers (Tzar/Tzarina, boyars, atamans, Ice Witches; who rules in 2502)
- religion (Ursun, Dazh, Tor, others; how Ulric and the Empire's gods figure)
- military, ships and monsters (Winged Lancers, horse archers, war bears, Streltsi, the war altar)
- economy and trade (goods, partners)
- magic (Ice Magic, its inheritance)
- history to 2502
- relations (Empire, Norsca, Kurgan, Dwarfs, Uvetovsk)
- canon events inside 2502–2602

**Labelling rules:**
- Give every fact a confidence tag: canon / canon-ET / author-QA / TW / fan-mod / fan map / wiki / real-history analogue / INVENTED.
- Flag contradictions and parody (1st–3rd edition puns, Russian-pun names). Say "canon silent" where it is.

**Name projection:** Kislev's states are already named. Use IEE only to check them, to name hubs, and to name any `# AUTOGEN` state. Use an existing warp: `scratchpad/dots/<region>/corr.npz` pairs, or a `mapgen/registration/*` record. The IEE dots frame (1580×950) is the 1600×970 map PNG cropped at (10, 10). The lookup is 2× the PNG. Reference script: `scratchpad/nippon/render_names.py`.

**Output:** `scratchpad/kislev/dossier.md`. It isn't authorized for use until I approve.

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

**Vanilla-analogue option:** the analogue is a Slavic mashup. Inventory the Russian, Polish and Balkan Slavic content listed in the slots: journal entries, laws, government types, social hierarchies, decisions, events, companies, characters. For each piece, say which Kislev canon it fits (e.g. Tzar/boyars, winged hussar-style lancers, Cossack-style stanitsas) or that it fits none. Note each piece's DLC gate. Note what's in `replace_paths` (`events/russia_events` is) and what was never restored.

**The nine former start tags:** spawn the `loremaster` and `game-designer` agents (`.claude/agents/`) in parallel. Give each the dossier and, per tag, its current definition, history and heraldry. Each returns a keep-as-releasable / drop verdict per tag, with reasons: canon standing in 2502 for the loremaster; whether releasing it is a real play choice for the game designer. Where they disagree, show both. Read vanilla's `BRI` (Brittany) as the releasable model: definition in `common/country_definitions/00_countries.txt`, and how it is released.

Follow `.claude/rules/peoples.md`, `localization.md`, `heraldry.md`, `scripting.md` and `testing.md`.

## Phase 3: STOP and show me

- The dossier's headline findings: canon gaps, parody, and each proposed invention.
- **A labelled map render** of the Kislev states with their names, the research's proposed `KIS` start ownership, Kislev city's state, and Troll Country / the High Pass. I judge names and ownership on a picture, not a list.
- The `loremaster` and `game-designer` verdicts on the nine tags, as a table: tag, keep/drop from each, reason.
- A draft item table: title, scope, depends-on, priority, lore confidence.
- Open decisions as yes/no questions. Always ask:
  - Accept the proposed `KIS` start ownership?
  - Accept the keep/drop verdict for each of the nine tags?
  - Port the Slavic vanilla content and reflavour it? If yes: **vanilla ids** (culture, religion, tag, traits) with display names overridden in `localization/replace/`, or the mod's own ids (`gospodar`, `ungol`, `cult_of_ursun`, `KIS`…)?
  - Canon names vs invented names for the faith and the culture.
  - How much invented content is allowed.
  - Region-only mechanics (journal entries, laws, events) even if other regions have none?

Don't file anything until I approve the table.

## Phase 4: file (after approval)

1. `/maestro-task`. Board from `.claude/maestro.json`; stamp product `project` and the new Maestro project (`milestone` column) on every item.
2. Create the Maestro project with `manage_project(action=create)`.
3. Store the dossier once as a workspace doc: `upsert_workspace_doc(kind=fact, slug=kislev-lore-dossier)`. Include the rulings, the name table and the vanilla content list. Every item cites it by slug, because `scratchpad/` is gitignored.
4. File one epic, "Kislev: full integration", then each child with `parent=<epic>`.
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
