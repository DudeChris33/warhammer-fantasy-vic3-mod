# Starting armies and fleets (`mapgen/config/military_history/`)

Hand-authored input for `mapgen/generate_military_history.py` (#12074), which writes `common/history/military_formations/NN_<stem>.txt` (one file per `map_data/state_regions/NN_<stem>.txt`, header-only where no tag is placed). Nothing here is game-read. The output is gitignored and rebuilt from the committed inputs; run the generator after `generate_pop_history.py` and `generate_country_history.py`, and before `deploy.ps1`. The rules themselves are in the docstring of `mapgen/worldgen/military_history.py`.

`--report-md PATH` writes the lore-review sheet: one row per tag (faction, pops, weight, battalions, emitted mix, unit types, armies, regions, ships, fleet HQ), the factions, overrides and navies with their sources, and the tags that field nothing. Review the numbers there, change them here.

## `formations.json`

Every row carries `source` (a canon citation, a wiki page, `army-book character, unverified`, or `invented`) and `why`.

| Key | Contents |
|---|---|
| `totals` | `target_battalions` 1,636 and `target_ships` 658. Vanilla 1.15's world totals are 3,272 battalions and 658 ships (`common/history/military_formations/0*.txt`, measured 2026-11-25); the battalions are half of vanilla's by Chris's ruling of 2026-11-29 (every country's army halved after the first in-game look), the ships are at vanilla's total, the parity rule in `.claude/rules/testing.md` ("Global starting totals"). Hit exactly. |
| `limits` | `min_battalions` per armed tag (1); `max_formation_battalions` (40) and `max_fleet_ships` (50), past which a region's or a navy's total splits into near-equal formations; `min_region_battalions` (3), below which a strategic region's share folds into the tag's main region; `pops_per_battalion` (20,000), the pops cap per (state, tag); the barracks cap below also applies. |
| `factions` | Keyed by the starting-technology preset (`effect_starting_technology_<faction>_tech` in the tag's country history; `brettonia` is the preset's own spelling). `weight` multiplies the tag's pops when the battalions are shared out; `mix` is the infantry / cavalry / artillery split in percent (sums to 100). A start tag whose faction has no row is a hard error, so the far-lands and Dark Elf rows exist before any owner does. |
| `tags` | Per-tag overrides of `faction`, `weight` or `mix`, or `"none": "<reason>"` to field nothing. Seeded with `VSY`, `VMP`, `LAH` and `LHX` (vampire realms whose cultures take the Empire, Bretonnia or Tomb Kings preset under #9035, set to the `vampire` faction) and `MOO` (halfling militia, weight 0.4). A row for a tag that is undefined or owns no state warns and is ignored. |
| `navies` | `{TAG: {weight, source, why}}`: the only tags with fleets. `target_ships` is shared by weight. A listed armed tag with no port hub province of its own is a hard error; a listed tag that fields no army (dormant, decentralized) warns. The lore check of 2026-11-25 read each realm's page in the local wiki scrape (`sources/wiki/pages/`); none says the realm has no fleet, so none was dropped. Lexicanum was not consulted. |
| `fleet_mix` | Percent of each fleet built as `capital` and `troop` ships; the rest are screens. |
| `ship_types` | One vanilla ship type per role, with the techs it needs (`common/ship_types` is not in `replace_paths`, so these are vanilla's: `ship_type_frigate` :827 and `ship_type_early_troop_ship` :1007 need none, `ship_type_ship_of_the_line` :2 needs `drydocks` at :58). A tag without the capital type's techs gets screens instead; the screen type must need no tech. **Re-check the line numbers and techs after a game patch.** |

## What the generator decides (not configurable)

- **Who**: every owner `common/history/states` creates, except `c:UNO` and `decentralized` tags (no vanilla decentralized tag has a formation). Dormant tags own nothing and are not seen.
- **Unit types**: per group, the last type in `common/combat_unit_types` file order whose every unlocking tech the tag has (the engine's own default rule, fail-closed). A group with none goes to infantry; `combat_unit_type_irregular_infantry` needs no tech. So Bretonnia and the High Elves field no artillery today: their presets lack `artillery`. Marines and other groups are not used.
- **Barracks cap** (#12114): a (state, tag) holds at most its army-model law's `state_building_barrack_max_level_add` (militia 5, levies 25, warrior caste 50, professional 100) less the `building_barrack` levels `common/history/buildings` already places there, since the engine adds a barracks level per battalion and cuts the excess at load (`building_manager.cpp:1579`). A tag's share is held to its capacity and the overflow goes to tags with room, so the world total stays at `target_battalions`. To give a realm a bigger standing army, change its army-model law (`mapgen/config/country_history`), not this file.
- **Where**: states by pops, then strategic regions; every unit's state lies in its formation's `hq_region`. A fleet's `hq_region` is the land region with most of the tag's own port hubs (ties: the capital's region).
- **Names**: none in the formations. Ships take names from `common/ship_name_definitions/99_ship_name_definitions_fallbacks.txt` (the owner's states and hubs, then culture surnames). Generals are not assigned.
