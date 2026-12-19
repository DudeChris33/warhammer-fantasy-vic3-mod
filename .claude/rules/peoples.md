---
paths:
  - "common/cultures/**/*"
  - "common/religions/**/*"
  - "common/discrimination_trait_groups/**/*"
  - "common/discrimination_traits/**/*"
  - "common/country_definitions/**/*"
  - "common/country_formation/**/*"
  - "common/country_creation/**/*"
  - "common/modifier_type_definitions/{culture,religion}_*"
  - "common/static_modifiers/{culture,religion}_*"
  - "planning/tag_registry.md"
---

# Peoples and Polities (`cultures`, `religions`, `country_definitions`)

**Read when:** you are editing cultures, religions, heritage/language trait groups and traits, country definitions, formables, or `planning/tag_registry.md`. **Covers:** entry schemas, the modifier-type/static-modifier registrations every culture and religion needs, and the country/formable layout. Loads automatically when you open a matching file with the Read tool — a starting point, not a boundary: read any other guide that would help, and read a neighbour whenever your work touches its area.

**Related guides:**
- [localization.md](localization.md) — display-name keys, the shared names file, country loc (including `replace/` for tags that collide with vanilla)
- [heraldry.md](heraldry.md) — every new tag needs a coat of arms and a flag definition
- [scripting.md](scripting.md) — `replace_paths`, the `docs/*.log` authority, resolve-or-dangle checks against authored ids
- [testing.md](testing.md) — capital `STATE_*` ids come from the generated state files

## Naming

- `common/cultures/` groups by RACE/CULTURE-GROUP, not by region (the culture foundation itself uses zero-padded `NN_<topic>.txt` files — see [scripting.md](scripting.md), *Naming*): a plain descriptive snake_case filename per group (`norscan_humans.txt`, `imperial_humans.txt`, `dwarven.txt`, `greenskin.txt`, `vampire.txt`, `chaos_dwarf.txt`, `nehekharan_araby.txt`, etc.), with every culture belonging to that race/group defined inside it regardless of which region's states its population actually lives in (Chris, 2026-09-03; supersedes this folder's original `NN_<region>.txt` layout from board item #3405). A culture id is global and referenced by other files (e.g. `common/country_definitions/`) purely by id, so this reshuffle never touches those ids — only which file defines them.

## `common/cultures/` entry schema

Nothing in `docs/*.log` documents the `common/cultures` database — this schema was confirmed against a vanilla reference install/repo via real in-game `error.log` testing, not guessed. (Established by the Old World cultures work.) Every culture entry needs:

- `color = rgb{ R G B }` (0-255 integers; `hsv{ h s v }` is the other valid form) — cosmetic only.
- `religion = <id>` — a religion id from `common/religions/`.
- `heritage = <id>` and `language = <id>` — **separate top-level fields**, each a single discrimination-trait id from `common/discrimination_traits/`. They are NOT wrapped in a `traits = { }` block — that shape was tried and is rejected outright by the parser.
- **A new `heritage_*` trait must join a power bloc name family (#10451).** Bloc names are drawn by the leader's heritage: `common/scripted_triggers/03_wh_power_bloc_name_triggers.txt` holds one `wh_pb_leader_<family>` per family (29 families covering all 34 heritages; `wh_pb_leader_lizardmen` takes the whole `heritage_group_lizardmen`; `heritage_mousillon` has its own family, `wh_pb_leader_mousillon`, and Mousillon's undead culture `mousillon_undead` is `heritage_vampire`, in the undead family, #13392) plus the umbrella `wh_pb_leader_has_name_family`. Add the trait to an existing family trigger or create a family, and give it at least 2 names with no identity gate in `common/power_bloc_names/00_power_bloc_names.txt` (with loc in `wh_power_blocs_l_english.yml`); otherwise that leader falls through to the 3 generic fallback names.
- `traditions = { }` — required; empty for most cultures. Tradition traits live in `common/discrimination_traits/03_traditions.txt` (vanilla shape: `type = tradition`, no trait group; loc in `culture_foundation_traditions_l_english.yml`). Use a shared tradition, not a heritage-group move, to show a canon link between peoples of different groups: it adds only `country_acceptance_shared_tradition_trait_add` (+15 under National Supremacy) and leaves each people's kin as they are (vanilla `kalmyk`: Mongol heritage, `tradition_russosphere`). The first: `tradition_scythian` on `gospodar`, `ungol` and `kurgan` (the Scythians are the ancestors of the Kurgan and the Gospodars), 2026-12-13.
- `obsessions = { }` — goods ids (`common/goods/` is not in `replace_paths`, so vanilla's goods load); empty for most cultures, `bretonnian` carries `wine` (#12191).
- Name lists (`male_common_first_names`, `female_common_first_names`, `noble_last_names`, `common_last_names`), `graphics` and `ethnicities` using vanilla portrait/graphics ids (custom art is out of scope for now). `graphics = european` also opts the culture's rulers, heirs, commanders and IG leaders into European rank clothing (`european_clothes_trigger`, #6639). #9046 added `graphics = arabic` (`arabic_clothes_trigger`) and `graphics = south_asian` (`indian_clothes_trigger`); `east_asian` is shared across unrelated peoples, so there the triggers key on culture id instead: `cu:cathayan` (Chinese court/imperial dress), `cu:nipponese` (Japanese dress), and `khureshi`, `hobgoblin`, `cathayan_orc`, `kurgan` plus the four Lizardmen species (`decentralised_americas`; by `heritage_group_lizardmen`, #8465) are added to `european_clothes_trigger`. A new culture on any other graphics value, or a new `east_asian` culture not named in those triggers, stays in default peasant clothes until `common/scripted_triggers/00_clothes_triggers.txt` takes it.
- **Lore names are used as written (Chris, 2026-12-10).** A resemblance to a real-world or vanilla name is never a reason to avoid, alter or replace a culture, tag, name-list entry or any other content that is in Warhammer Fantasy lore. The far-lands ban on real place names, ethnonyms, dynasties, religious figures and famous persons (Maestro decision `far-lands-culture-naming-rule`) catches real names with no lore source only, never a lore name. Detail: *Name citations* in [testing.md](testing.md).
- **A colony-born offshoot reuses its parent's `heritage` and `language` outright** (#11938, `colonial_high_elf` "Uranai" from `high_elf`). Under `law_national_supremacy` a shared trait gives 40+30 acceptance and a shared trait group only 20+15 (`common/laws/00_citizenship.txt:290-301`), so a new trait in the same group would open a 20-35 point gap between colony and homeland; vanilla `australian` reuses `heritage_british` and `language_anglophone` the same way. With no new heritage it needs no power bloc name family change.

Every culture additionally requires, elsewhere:

- Three modifier-type registrations in `common/modifier_type_definitions/`: `country_<culture>_cultural_acceptance_add`, `country_fervor_target_<culture>_add`, `state_<culture>_standard_of_living_add` — each `{decimals=1 color=good game_data={ai_value=0}}` — appended to `culture_cultural_acceptance_modifier_types.txt`, `culture_fervor_target_modifier_types.txt` and `culture_standard_of_living_modifier_types.txt` respectively.
- Six static-modifier blocks (a `_positive`/`_negative` pair for each of the three concepts above) appended to the matching `common/static_modifiers/culture_*_modifiers.txt` file. Victoria 3 requires both variants for every culture id or it's an in-game error. Both use magnitude `1`, differing only by icon (`modifier_flag_positive.dds` / `modifier_flag_negative.dds`) — this is genuine vanilla behavior, confirmed against the vanilla reference, not a mistake to "fix".

These three modifier-type files and three static-modifier files are append-only — every later culture-authoring item adds its own entries to the existing files rather than creating new ones per culture.

`common/static_modifiers` merges with vanilla (#11809), so vanilla's per-culture and per-religion files (`07_culture_standard_of_living.txt`, `08_religion_standard_of_living.txt`, `10_culture_cultural_acceptance_modifiers.txt`, `11_culture_fervor_target_modifiers.txt`) are kept out of the load by empty same-name overrides. The `culture_*`/`religion_*` files replace them; do not rename them onto vanilla's filenames.

### Species cultures and species-pinned professions (#8465, #10188)

The Lizardmen are four cultures, `slann`, `skink`, `saurus`, `kroxigor` (`common/cultures/lizardmen.txt`), that differ only by heritage (`heritage_slann` … `heritage_kroxigor`, all in `heritage_group_lizardmen`) and first names. Match the people by the group (`has_discrimination_trait_group = heritage_group_lizardmen`), never by one culture id. Which work a species does is pinned by pop-type qualifications, switched on by a caste law, and the species are sorted into strata by a caste system (Chris, 2026-11-28, reversing #10188's "no caste law, no hierarchy"):

- **Caste system.** `lizardmen_caste_system` (`common/social_hierarchies/00_social_hierarchies.txt`, `pop_criteria` `wh_pop_is_lizardmen`) is named by `social_hierarchy =` in the 20 Lizardmen country definitions (`19_lustria.txt`, after `tier`, as vanilla `00_countries.txt`); no other tag carries it, and any non-Lizardmen pop in those countries falls back to the default hierarchy. Its 8 classes (`common/social_classes/01_lizardmen_caste_system.txt`): `lizardmen_slann` (upper, every profession), `lizardmen_skink_upper` (aristocrats, capitalists, clergymen; Skink clergy are upper), `lizardmen_skink_middle`, `lizardmen_skink_lower`, `lizardmen_saurus_officers` (middle), `lizardmen_saurus` (soldiers, peasants), `lizardmen_kroxigor` (laborers, soldiers, peasants) and the catch-all `lizardmen_casteless` (every profession, no criteria), which must stay **last** (vanilla `social_classes/readme.md`: every covered pop must match exactly one class). A Lizardmen pop under a foreign owner (Skeggi's Skink slaves) is in the default hierarchy.
- **Caste law.** `lawgroup_lizardmen_caste` (`common/law_groups/00_laws.txt`, `linked_social_hierarchy = lizardmen_caste_system`) holds `law_lizardmen_caste_enforced` (the start law of the `temple_city` and `ruined_temple_city` profiles and the `19_lustria` baseline, i.e. LZA-LZE) and `law_lizardmen_caste_relaxed` (`ai_will_do = { always = no }`), in `common/laws/00_lizardmen_caste.txt`. The enforced law's two class modifiers are declared in `common/modifier_type_definitions/09_social_class_modifier_types.txt`: `modifier_type_definitions` is in `replace_paths`, so a `country_<class>_<suffix>` modifier exists only once declared there (and the dump in `docs/modifiers.log` was taken with the mod loaded, so it lists none of them). `validate_country_history.py` requires a linked group exactly when the tag's definition names its hierarchy and rejects it on any other tag. Loc: `wh_social_hierarchy_l_english.yml`.
- The triggers live in `common/scripted_triggers/05_wh_species_triggers.txt` (pop scope, plus the state-scope `wh_state_is_lizardmen_homeland`).
- Each barred pop type gets the bar as the **last** statement of its `qualifications`: `if = { limit = { <trigger> = yes } multiply = { value = 0 desc = "QUALIFICATIONS_WH_SPECIES" } }`, tagged `[#8465]` (loc in `wh_pop_types_l_english.yml`). The limit is a **law-gated** trigger, `wh_pop_caste_bar_civilian` or `wh_pop_caste_bar_officers` (the species test plus `owner ?= { has_law = law_type:law_lizardmen_caste_enforced }`), so the bars fire only while the owner enforces the caste law. Civilian professions, capitalists included, take Skinks only; officers take Saurus only; peasants are open.
- Warrior-caste exemption: officers' `law_warrior_caste` bar reads `NOR = { strata = upper  wh_pop_is_saurus = yes }`, so Saurus officers need not be upper strata.
- Soldiers, laborers and slaves are `can_always_hire = yes` with no `qualifications` block, so they are not pinned by the bars. The soldiers probe (`can_always_hire = no` plus a law-gated species bar on soldiers, its own revertable commit) **passed the 2026-11-28 in-game probe** (observe mode, 2 years): Reikland's armies stayed at full manpower (9.00K/9.00K and 5.00K/5.00K at 15 months, 8.00K/8.00K at 2 years after the AI disbanded one battalion over its deficit), and Xlanhuapec's soldiers and officers stayed all Saurus. Not observed: a mobilization, or a newly built barracks level hiring. Revert the probe commit if either shows a problem. Laborers are not probed (`DEFAULT_POP_TYPE` and the unemployment sink).
- **Day-1 jobs are typed pop rows**, since a `create_pop` with no `pop_type` spawns a laborer (vanilla `DEFAULT_POP_TYPE`): in `mapgen/config/pop_history/state_overrides.json` the temple-cities' Kroxigor start as laborers, and Saurus, LZA-LZE's Kroxigor and Skinks are untyped (so they start as laborers and drift to subsistence work). Never type a `peasants` row: `peasants` cannot be unemployed (`unemployment = no`), and typed Saurus peasants with no subsistence job tripped an engine assertion on the 2026-11-28 load. The temple-cities' day-1 barracks are staffed by Saurus only through the `barracks_staff` carve (`worldgen/pop_history.py`, [testing.md](testing.md)), which needs the pop pass to run again after `generate_military_history.py`.
- No Slann pops are placed at start (`mapgen/config/pop_history/state_overrides.json` mixes skink/saurus/kroxigor only); Slann appear as characters, though `lizardmen_slann` exists so a Slann pop would have a class.

**Culture-tied laws in a vanilla law group.** The second instance after the caste law: `law_free_stanitsas` (`common/laws/01_land_reform.txt`, #12081), Kislev's land-reform law. It sits in vanilla's `lawgroup_land_reform` as a `parent = law_tenant_farmers` variant, so it inherits that law's ideological stances; `is_visible` limits it to countries with a primary culture of `heritage_kislevite_human`; and its `country_can_found_cossack_host_bool` modifier is what lets a country found Stanitsas (`building_cossack_host`, #12088). `KIS` starts with it (`mapgen/config/country_history/01_kislev.json`). The third is Bretonnia's `law_wh_peasants_duty` (#14182), a `parent = law_serfdom` variant in the same group gated on its social hierarchy; it replaced a law group of its own. Copy this shape (vanilla group, `parent`, heritage-gated `is_visible`) for the next people-specific law rather than adding a law group.

### Profession-keyed estates: Bretonnia (#12183)

A Bretonnian noble and peasant share one culture, so the estates key on **profession**, not species (shape: vanilla `social_classes/01_edo_system.txt`). A class is `allowed_professions` plus `pop_criteria` and is not stored: a pop's class follows its current work. Decisions 1 to 7 of #12183 are open with Chris; each comment names the line that reverses it.

- **Hierarchy.** `bretonnian_estates` (`common/social_hierarchies/00_social_hierarchies.txt`, `pop_criteria` the culture's `heritage_bretonnian_human`, so a later Bretonnian culture joins by heritage; `mousillon` joins by `heritage_mousillon`, an Old World human heritage since #12191) is named by `social_hierarchy =` on `BRE`, the thirteen dukedoms and `MOU` in `03_brettonia.txt`, after `tier`. A releasable Bretonnian tag needs the line too.
- **Classes** (`common/social_classes/02_bretonnian_estates.txt`, no class `pop_criteria`): `bretonnian_nobility` (upper: aristocrats, officers), `bretonnian_freemen` (middle: academics, bureaucrats, capitalists, clergymen, clerks, engineers, machinists, shopkeepers), `bretonnian_yeomen` (middle: farmers), `bretonnian_peasantry` (lower: laborers, peasants, slaves, soldiers). The four partition the 15 professions; a new pop type joins one of the four estates (no catch-all, #14182: an overlap leaves the class unspecified, vanilla `social_classes/readme.md`).
- **Law.** No law group since #14182 (Chris, 2026-12-17: "kill the bretonnian caste system law and give bretonnia a unique variant of serfdom that includes the peasant education access malus"). `law_wh_peasants_duty`, "The Peasant's Duty" (`common/laws/01_land_reform.txt`), is a `parent = law_serfdom` variant in vanilla's `lawgroup_land_reform` (vanilla `law_manorialism`'s shape), visible under `has_social_hierarchy = bretonnian_estates`: serfdom's body plus `country_bretonnian_peasantry_education_access_mult = -0.5` (declared in `09_social_class_modifier_types.txt`). It takes serfdom's stances through `parent`, `has_law_or_variant = law_type:law_serfdom` counts it, and the AI never enacts it (serfdom's `ai_will_do = no`). It is the `03_brettonia` baseline's land law, so `BRE`'s dukedoms and `MOU` start in it (B3); `BRG` keeps its colonial profile's tenant farming and has no Duty (B2). Plain serfdom stays visible beside it, so a realm may shed the malus and the bar by switching (B4); an AI leaves it with serfdom as vanilla's tenant-farmers weights pull it out.
- **The bar beside the start laws.** `law_serfdom` already zeroes a `peasants` pop's aristocrat and officer qualification (`is_peasant_under_serfdom`) and `law_warrior_caste` every non-upper officer candidate, so the Duty bars only what neither does: `wh_pop_estates_bar_aristocrats` (peasant-born via `wh_pop_is_peasant_born`, i.e. `has_social_class` peasantry or yeomen; `is_peasant_under_serfdom = no`; owner holds `law_wh_peasants_duty`, B1) and `wh_pop_estates_bar_officers` (that, while the owner lacks `law_warrior_caste`), in `common/scripted_triggers/07_wh_bretonnia_triggers.txt`. Each is the last branch of its pop type's `qualifications`, `desc = "QUALIFICATIONS_WH_ESTATES"`, tagged `[#12183]`. No pop takes two zeroes; a duke who leaves the Duty lifts the bar with it, and the Duty takes the officers over if he drops the warrior caste or the vow.
- **Unproven in game:** `has_social_class` inside a qualification (vanilla never uses it in script). A commented-out profession-based `wh_pop_is_peasant_born` sits above the live one, ready to swap. Loc: `wh_social_hierarchy_l_english.yml`, `wh_pop_types_l_english.yml`.

## `common/religions/` standard-of-living + icon requirements

Religions carry the same standard-of-living obligation as cultures, and it is a **hard engine
error** if missed (`religion.cpp:92 Missing religion sol static modifier`). Every religion id in
`common/religions/` additionally requires, elsewhere:

- one `state_<religion>_standard_of_living_add` modifier-type registration (`{decimals=1 color=good
  game_data={ai_value=0}}`) in `common/modifier_type_definitions/religion_standard_of_living_modifier_types.txt`
  — vanilla keeps these in its own `99_todo_sort_into_other_files.txt`, this repo splits them out to
  mirror the culture equivalent;
- a `<religion>_standard_of_living_modifier_positive` / `_negative` static-modifier pair in
  `common/static_modifiers/religion_standard_of_living_modifiers.txt`, both magnitude `1`, differing
  only by icon — genuine vanilla behavior, confirmed against vanilla's own
  `common/static_modifiers/08_religion_standard_of_living.txt`, not a mistake to "fix".

Both files are **append-only**: a later religion adds its entries to them rather than creating new
per-religion files.

A religion's `icon` must name a file that actually exists under vanilla's
`gfx/interface/icons/religion_icons/`, or it is a `virtualfilesystem.cpp:569` missing-texture error.
The full vanilla set is: `animist`, `atheist`, `catholic`, `confucianism`, `coptic`, `gelugpa`,
`hindu`, `ibadi`, `jewish`, `mahayana`, `orthodox`, `protestant`, `shiite`, `shinto`, `sikh`,
`sunni`, `theravada` (all `.dds`). Note `confucianism`, not `confucian`, and there is no
`oriental_orthodox` — use `coptic`. These vanilla icons are placeholders pending custom art.

## `common/country_definitions/` + `common/country_formation/` entry schema

Neither database is documented in `docs/*.log`; these shapes were confirmed against the vanilla
install during scoping. **Both folders are listed in `.metadata/metadata.json`'s `replace_paths`**, so
vanilla's own tags do not load — a tag exists only if this mod's files define it.

Files follow an `NN_<region>.txt` shape, one file per Old World region (unlike `common/cultures/`, which groups by race),
named for the region it covers (`02_empire.txt`), with formables split into a sibling
`common/country_formation/NN_<region>_formables.txt`. The tag roster itself is frozen in
`planning/tag_registry.md`; check a code there before authoring it.

**A tag's file is chosen by geography, not by its culture.** A tag lives in the
`NN_<region>.txt` for the region it's physically located in, even when its culture is defined in a
different (and, since `common/cultures/` now groups by race rather than region, differently-named)
`common/cultures/` file — that's a legal cross-file reference, since culture ids are global. Example:
`MOR` (Massif Orcal, a Greenskin holdout in the Bretonnian heartland) and `SKZ` (Skullsmasherz, the
Grey Mountains on Bretonnia's southern flank) are both defined in `03_brettonia.txt` and use
`mountain_orc`/`goblin` culture ids from `common/cultures/greenskin.txt`, because both sit geographically
inside/against Bretonnia even though their population isn't bretonnian. A tag near a region border
needs a real judgment call on which side it reads as.

**Exception — a people with its own registry region keeps its roster together.** When
`planning/tag_registry.md` gives a tag a region whose file is that people's own, the registry's region
column wins over the geography of its states: the Norse dwarf holds (`KRD`, `KOR`, `KRV`) live in
`04_karaz_ankor.txt` and the ogre tribes in `11_ogre_kingdoms.txt` although their states sit in other
regions' state files (#6373). Say so in the file or block comment. A people with no region file of its
own — the wood elves — files each tag by geography as above.

A country definition entry:

```
TAG = {
	color = { R G B }
	country_type = recognized | unrecognized | colonial | company | decentralized
	tier = city_state | principality | grand_principality | kingdom | hegemony | empire
	cultures = { culture_id_1 culture_id_2 ... }
	capital = STATE_<KEY>
}
```

- A start-owner's starting technology comes from its first listed `cultures` entry, not its `tier`: `generate_country_history.py` maps each culture to a culture-group preset (`effect_starting_technology_<group>_tech` in `common/scripted_effects/00_starting_inventions.txt`) through `CULTURE_TECH` in `mapgen/worldgen/country_history.py`, with `TAG_TECH` for exceptions (`UNO`). A new culture, or a tag with no `cultures`, needs a row there or the generator errors ([testing.md](testing.md)). Each preset sits on one vanilla tier (3-7 of vanilla's `00_starting_inventions.txt`), named in its header comment with any lore removals; tiers 3-4 grant `international_relations` unless a lore removal is written there (Chris, 2026-12-04, #12642). A new preset states its tier the same way.
- `color` uses the **brace** form `{ R G B }` (0-255 integers), not `common/cultures/`' `rgb{ }`.
  Convention: reuse the polity's already-shipped culture color so tag and culture read as one thing;
  a formable that has no culture of its own takes a distinct shade of its heartland's color.
  **Exception — tags defined for the painted start map:** a tag first painted in
  `mapgen/config/state_ownership.png` copies its colour exactly from
  `mapgen/config/state_ownership_legend.json`, because the PNG is keyed on that RGB and the legend
  wins (#6373). Say so in the file's comment above those blocks, and drop the legend entry's
  `proposed` flag (setting its final `name` and `note`) in the same change.
- **A painted start owner needs a definition.** Every owner tag in `mapgen/derived/state_ownership.json`
  must have a non-dynamic entry here (the D00-D99 `dynamic_country_definition` slots don't count), or
  `generate_state_history.py` holds its states back and `validate_map.py` fails ([testing.md](testing.md)).
  It also needs a `mapgen/config/pop_history/calibration.json` total and a `population.json`
  wealth/literacy entry (directly or through a `groups` row), or `generate_pop_history.py` errors, and a
  `mapgen/config/building_history/profiles.json` `tags` row, or `generate_building_history.py` errors (#8444). It also needs a `mapgen/config/country_history/NN_<stem>.json` entry (or a `profile` from `profiles.json`): `validate_country_history.py` fails an owner with no entry, and `generate_country_history.py` errors on one with no starting laws (#9036).
- **Start state religion.** A tag takes its first culture's faith unless its definition carries vanilla's optional `religion = <id>` key, right after `cultures` (vanilla `MUG`, `WUR` in `00_countries.txt`). Use it when the realm's faith must differ from its people's; it is hand-authored, not generated, and holds for a tag re-created later. First use: `MOU`, the Lady over a Taal-and-Rhya people (#13392).
- **Mousillon's undead keep Nagash (#13403).** Conversion is blocked by culture, not by state religion: a monthly sweep (`wh_mousillon_undead_keep_nagash`, called from `on_monthly_pulse`) turns any `mousillon_undead` pop that drifted back to `cult_of_nagash`, wherever it lives, while the living `mousillon` folk convert normally; no culture- or pop-level conversion modifier exists to do it instead.
- `cultures` ids must exist somewhere under `common/cultures/` — in whichever race/group file that culture is defined (see *Naming* above; no longer a matching-region file).
- A tag's `cultures` no longer drive homelands (#8604): `add_homeland` comes only from the hand-authored `mapgen/config/state_homelands.json` ([testing.md](testing.md)). The owner's `cultures` only seed a new state's row (`--sync-homelands`) and still set the pop-mix fallback for a state whose list is `[]`.
- **Placeholder tags.** A state owner the setting needs but no named polity can yet represent may get
  a deliberately generic stand-in rather than an invented nation, filed by the geography of its states,
  with heraldry per [heraldry.md](heraldry.md)'s placeholder rule and each block's comment stating its
  limits. The codes are frozen like any shipped tag, so a real polity gets a **new** code and supersedes
  the placeholder, which is never renamed. The one set so far, the ten Skaven `XS*` tags, is retired
  (#10199): six real clans (`MDR SRY SAA SKB SCU ESH`) replaced seven of them, and **every Skaven tag is a
  clan**, never a city or council polity. Record each tag in `planning/tag_registry.md`.
- **`UNO` (Unclaimed Lands)** is the one placeholder that is not painted: the `decentralized`
  owner of every `unowned` and out-of-scope `placeholder` state, mapped from those tokens by
  `generate_state_history.py` (#6391). `common/country_definitions/98_unclaimed.txt`,
  `principality`, `goblin` as a disclosed stand-in culture, no capital, no homelands in its
  states, no legend entry. Never paint it and never rename it into a real polity.
- **Other decentralized start tags** exist besides `UNO`: `LZA`-`LZE` (Lustria's wild Lizardmen holdings,
  #10181) and `TRC` (the Ungols of the Troll Country, #12209). They are painted and have legend entries, take `law_chiefdom` (from their `country_history`
  data, emitted with the rest of the package since #6638 phase B) and a native-conscription level (`native_conscription` in their `country_history` data, emitted as
  `effect_native_conscription_<N>`; a decentralized tag gets no tax lines, #10182), and get **no buildings**: `building_history.py` leaves decentralized owners out (vanilla
  `has_economy = no`), so they need no `profiles.json` row.
- **Disclosed stand-in cultures.** When no authored culture fits a tag, use the most honest existing
  one and say in the block comment and the registry row what it does not describe (e.g. `BRK`
  `norscan` for a Chaos garrison, `VMP` `sylvanian_vampire` for Kemmler's non-vampire host). Do not
  author a new culture to fill the gap inside a tag item.
- **`capital`** goes right after `cultures`, as in vanilla's `00_countries.txt`, and names a
  `STATE_*` key from `map_data/state_regions/` (Chris-approved, #3658):
  - **C1 canon seat.** A tag's capital is the state holding its canon seat's city hub (any hub
    type), whoever owns that state at start. Claimants and formables keep their canon seat as
    capital even when another tag holds it; vanilla does the same (`POL`, `ITA`, and 12 tags on
    `STATE_AMHARA`). Comment the seat where the state name doesn't make it obvious.
    **Where no named hub exists** (Ulthuan and the High Elf colonies, #8444, Chris-accepted
    2026-10-21), C1 is the state judged to hold the canon seat from the state name and canon
    geography, commented `seat inferred: no named hub`; a seat that cannot be placed with
    confidence falls to C2. A seat that straddles states takes the larger by province count
    (Lothern: `STATE_LOTHERN_WEST`).
  - **C2 no canon seat, owns land.** Use its largest owned state by province count in
    `mapgen/derived/state_ownership.json`, commented `non-canon`; a tie goes to the higher
    `arable_land` (#8444).
  - **C3 no canon seat, owns nothing.** Omit `capital` and write `# capital: none - <reason>`.
  - Never use a `STATE_LAND_<n>` key: it is an unnamed state's key and changes on regeneration.
  - Full `validate_map.py` fails a `capital` that names no land state in `map_data/state_regions`
    (#11541; the game logs it as `country_definition.cpp:266` "invalid capital"), and
    `validate_references.py` fails a character template's `home_region` that names no state (#12156).
    Both check the key
    exists, not that it is the right land: a key remap or redraw can leave a capital resolving to
    other land, silently. After one, remap capitals (and character `home_region`s) by seat hub,
    reading `wh_hub_names_l_english.yml`, not by old key or state id (#11541: the Lustria TWW3
    remap moved the land under kept ids). Skip its `# AUTOGEN` lines: they are provisional
    "<state> (<slot>)" names (#9823), not seats.

  Per-file status (a file still marked pending keeps its `# capital: <Name> — TODO` comments and
  is not yet out of compliance):
  - `02_empire.txt` — done (#3658).
  - `00_norsca.txt`, `01_kislev.txt`, `03_brettonia.txt` — done (#3659). `01_kislev.txt` re-checked
    2026-12-03 after #12081/#12082/#12209: `KIS` capital The Dobryrion, `TRC` Troll Country; the releasables
    `ERE` and `PRA` take C1 seats, and `UNG` keeps a capital as the releasable exception to C3.
  - `04_karaz_ankor.txt`, `10_dark_lands.txt` — done (#3660).
  - `05_southern_realms.txt`, `06_badlands.txt`, `07_nehekhara.txt` — done (#3661).
  - `17_ulthuan.txt` — done (#8444).
  - `19_lustria.txt` — done (#10181).
  - `11_ogre_kingdoms.txt` — pending. `98_unclaimed.txt` (`UNO`) has no capital by design, and
    `99_dynamic.txt` holds the dynamic slots.

A formation entry stays in the **minor/culture-based shape**:

```
TAG = {
	use_culture_states = yes
	required_states_fraction = 0.75
	ai_will_do = { always = yes }

	possible = {
		is_country_type = recognized
		OR = { country_has_primary_culture = cu:<culture> ... }
	}
}
```

`EMP` (`02_empire_formables.txt`) is the one formable with `ai_will_do = { always = no }` and a crown
gate: its `possible` names `wh_holds_imperial_crown` through a `custom_tooltip`, closed until the
unification journal (#12144) exists (#12134).
`BRE` (`03_brettonia_formables.txt`, #12201) is the first journal-gated formable: an explicit `states`
list (the dukedoms' 24 start states, fraction 0.55), `potential` on `wh_holds_bretonnian_crown`, and
`possible` and `ai_will_do` on the variable `wh_one_kingdom_ready`, which the One Kingdom journal sets.

Do **not** add `unification_play`, `leadership_play`, `geographic_region` or any other
major-formation key until the matching plays and regions are authored. `common/diplomatic_plays` now
holds 31 generic plays but none for unification or leadership, and `common/geographic_regions` is still
empty, so such a reference would dangle.
`is_country_type` and `country_has_primary_culture` are both confirmed country-scope triggers in
`docs/triggers.log`.

**Releasable tags** (#12082). A tag that is defined, owns nothing at the start and can be released from its
conqueror needs an entry in `common/country_creation/` (the mod's first file is `01_kislev_releasables.txt`;
the folder is in `replace_paths`, so vanilla's entries never load). Shape, from vanilla's same-culture releases
(`BAV`, `BAD`, `SAX`):

```
TAG = {
	states = { STATE_<KEY> ... }
	ai_will_do = { always = no }
}
```

- **No entry, not releasable** (observed in game 2026-11-29): a defined, landless tag showed "No Releasable Countries"
  in the Diplomacy panel's Release Subject tab. With an entry, the tab lists the tag, offers release as a subject or as
  an independent country, names the states the list hands over, and shows the definition's `cultures` in the order
  written. No `error.log` line named `country_creation`.
- **List or `use_culture_states`.** A list (`states = { }`) when the tag's cultures are shared by other tags, since
  `use_culture_states = yes` (with `required_num_states`, as vanilla `RUS`) offers every state with a homeland of the
  tag's cultures. Kislev's `PRA`, `ERE` and `UNG` use lists because every Kislev homeland is `gospodar` and/or `ungol`;
  `KIS` uses culture states so a conquered Tzardom can return.
- **Capital exception to C3.** A releasable tag keeps its `capital` although it owns nothing, because its list gives it
  land by rule; the capital must lie inside the list (`UNG` keeps `STATE_UNGOL_STEPPES`). Comment it in the definition.
- **Registry kind `releasable`** (`planning/tag_registry.md`, Conventions): the row notes carry the state list.
  `validate_country_history.py` errors on a `country_history` entry for such a tag, as for a formable.
  `validate_map.py` (`_check_country_creation`) lints every entry: a defined non-dynamic tag, land states only, none
  twice, no tag twice in the folder. It cannot tell whether a key points at the right land after a rename or redraw.
- **AI guard** (#12149, `02_empire_releasables.txt`): a release the computer must never make carries, besides
  `ai_will_do = { always = no }`, `possible = { OR = { NOT = { exists = scope:war_goal_holder } scope:war_goal_holder ?= { is_ai = no } } }`
  (vanilla's documented `scope:war_goal_holder` idiom, `00_releasable_countries.txt` header), so an AI cannot force the
  release by a war goal either. Unverified in game: that a player still sees the liberate war goal.
- **The Empire's entries** (#12149, `02_empire_releasables.txt`): `CRB` (`STATE_DRAKWALD_FOREST`, a duchy: tier
  `principality`) and `SYL` (its four states, a dead entry until Stirland loses them, as `KIS`). `SOL`'s entry waits on
  Chris (name and states). `VSY` has none on purpose: it appears only through the Sylvania story. A released country
  gets no `wh_imperial_elector`, so no vote. Talabheim and Nuln as city-states were considered and left out.
- **Bretonnia's entries** (#12202, `03_bretonnia_releasables.txt`): `MCO` (`STATE_MARCHES_OF_COURONNE`) and `CUI`
  (`STATE_GRAVE_OF_CUILEUX`), both `principality` with `social_hierarchy = bretonnian_estates`. A release by the King or a
  duke is turned into a Dukedom by script (`wh_bretonnia_release_as_dukedom`, from `on_country_released_as_own_subject` and
  `_overlord_subject`; vanilla's AUS crown-land hook is the shape), with `wh_bretonnian_duke` when held of the crown.
  Unverified until a release in game. Glanborielle waits on Chris.
- **Open, pilot owed** (not observed; do not state as fact): what an actual release gives the new country (laws,
  government type, ruler, technology, money, interest-group names); the subject pact and which units move; the
  war-goal path; which `on_country_released_*` hook fires; what overlapping lists do. `ai_will_do = { always = no }`
  stops the AI releasing it; the `liberate_country` strategy weights are a separate path.

Loc lives in `localization/english/countries_<region>_l_english.yml`, one file per script file, with
two keys per tag: the bare tag (display name) and `<TAG>_ADJ` (adjective).
