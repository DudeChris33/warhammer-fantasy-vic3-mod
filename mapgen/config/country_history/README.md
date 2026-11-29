# Starting-country data (`mapgen/config/country_history/`)

Hand-authored input for `common/history/countries/`. **Two generators read this folder**: `generate_pop_history.py` (each tag's slavery law gates `slaves` pops) and `generate_country_history.py`, which since #6638 phase B emits each owner's whole resolved package in place of `effect_starting_politics_traditional`: every law group as `activate_law` (sorted by group), the ruling IGs, institutions, `next_election`, `set_tax_level` and `add_taxed_goods` (phase A) and, for decentralized tags, `effect_native_conscription_<N>` (#10182). Both read through `mapgen/worldgen/country_config.py`. Only `suggested_ig_names` (a note) and `tariffs` (no tag sets one) are not emitted; `UNO`, which has no entry, keeps the politics effect. The files describe what each start tag looks like in **2502 IC** in this mod's Victoria 3 mechanics. `python mapgen/validate_country_history.py` is the gate; `python mapgen/run_fixture.py --check` regression-tests the validator against `mapgen/fixtures/country_history/`.

- One file per region, `NN_<stem>.json`, the same `NN_<stem>` as `common/country_definitions/` and the region files in `planning/tag_registry.md` (11 files today; a region whose tags own no land is not here, it is in `dormant/`).
- One entry per tag of that region that **owns land at the start** (`mapgen/derived/state_ownership.json`, split-state slices count; `UNO` has none): 156 today. The validator gate covers owners only: an owner with no entry is an error, and so is an entry for a tag that owns nothing ("owns no state at start; move to dormant/"). Formables are out of scope and rejected.
- `dormant/NN_<stem>.json` keeps the entries of start tags that own nothing yet (77 after #9038 moved the five fallen holds here, same shape, a `_note` header). **Nothing reads `dormant/`**: the entries are not validated and may be stale. When a tag gains land, move its entry back into the region file (and the region's baseline with it if the region file is gone), then validate.
- `profiles.json` holds the packages shared by whole peoples (wood elf, Skaven, vampire, greenskin, ...), defined once and usable from any region.
- Every non-default choice carries a `source` and a one-line `why`. Sources are `canon: …` (Games Workshop or licensed tabletop print: WFB army books, White Dwarf, Forge World, WFRP; WH: The Old World only for facts not tied to a date or still true in 2502, since it is set before 2302 IC), `TW:…` (Total War) where tabletop is silent, `non-tabletop: <work> (<kind>)` for everything else (fan wikis such as `non-tabletop: Lexicanum (fan wiki)`, fan mods, other licensed games), `derived` (follows mechanically from other fields) or `inferred`. A string with several sources gives each clause its own prefix, separated by `; `. The tag registry is never a source: a row that only restates `tag_registry.md` is `inferred (tag_registry.md: …)`. A relabel that removes a tag's only `canon:`/`TW:` backing lowers its `confidence` one step. Anything the mod cannot express is listed under *Mechanics gaps*, never authored around.

## Starting technology

This folder holds **no** technology. A tag's starting tech is what `generate_country_history.py` emits: the preset of its first culture (`CULTURE_TECH` in `mapgen/worldgen/country_history.py`, with the per-tag `TAG_TECH` exceptions) from `common/scripted_effects/00_starting_inventions.txt`, plus its row in `mapgen/config/starting_tech_extras.json`. The validator imports those helpers and checks every law's `unlocking_technologies` against that coverage, so the linter and the generator cannot disagree (#8459). A tag with no country definition warns (`tech not evaluable`) and its laws are not lock-checked until a definition lands. If a law is locked, swap it for the nearest allowed law (with a `why`) or add the tech to `starting_tech_extras.json`; never put tech in these files.

## File shape

```jsonc
{
  "region": "02_empire",              // = file stem
  "baseline": { … },                  // the region default, every tag without a profile inherits it
  "tags": {
    "REI": {
      "profile": "name",              // optional: a shared profile from profiles.json, used INSTEAD of the baseline
      "confidence": "high",           // high | medium | low  (low = baseline left for lack of canon)
      "note": "free text",            // optional
      "tax_level": "high",            // any baseline field: only what differs
      "laws": { "lawgroup_economic_system": "law_interventionism" },   // per-group override
      "justify": {                    // one entry per overridden field / law group
        "tax_level": { "source": "canon: …", "why": "one line" },
        "laws.lawgroup_economic_system": { "source": "…", "why": "…" }
      }
    }
  }
}
```

**Baseline / profile / tag fields**

| Field | Meaning (generator emits) |
|---|---|
| `laws` | **all 24** unlinked law groups, plus each **linked** group (a `common/law_groups` entry with `linked_social_hierarchy`) whose hierarchy the tag's country definition names (`social_hierarchy =`), and no other linked group (#8465: `lawgroup_lizardmen_caste` for the 20 Lizardmen tags under `lizardmen_caste_system`; `law_lizardmen_caste_enforced` in the `temple_city` and `ruined_temple_city` profiles and the `19_lustria` baseline) → `activate_law = law_type:<law>`, sorted by group; overrides merge per group. Presets (`effect_starting_politics_*`) are not used, so nothing fills a group silently. **Navy rule**: a tag with no coastal state (no wholly owned state with a `naval_exit_id`, no port hub province in a split one) gets no `lawgroup_navy_model` line, because the group's `enable` needs `is_coastal`; the data keeps the group anyway. **Trade fallback** (#9256): `law_mercantilism` or `law_free_trade` on a tag whose techs lack `international_trade` is emitted as `law_isolationism` in place |
| `ruling_igs` | 1–3 distinct ids → `ig:<ig> ?= { add_ruling_interest_group = yes }` (data order, emitted since #6638 phase B) |
| `tax_level` | `very_low … very_high` → `set_tax_level` (emitted since #6638 phase A) |
| `taxed_goods` | good ids (no `g:`) → `add_taxed_goods = g:<good>` (emitted since #6638 phase A; each good must be produced in the tag's own market, `python mapgen/validate_taxed_goods.py`) |
| `tariffs` | optional `[{goods, kind: import\|export, level}]` → `set_<kind>_tariff_level` (**not emitted yet**: no tag sets one) |
| `institutions` | `{institution_id: 0–5}` → `set_institution_investment_level = { institution = <id> level = <n> }`, levels above 0 only, sorted by id (emitted since #6638 phase B) |
| `next_election` | `YYYY.M.D` ≥ 2502.1.1 → `set_next_election_date` (emitted since #6638 phase B); **present iff a voting-franchise law is active** (`null` in a tag removes an inherited date). Starting electoral confidence is set per tag in `common/scripted_effects/00_victoria_on_actions_effects.txt` (#9039); a new franchise tag without a branch there falls back to the freedom index |
| `suggested_ig_names` | `{ig: "Setting name"}` — **note only**, no loc is authored here |
| `native_conscription` | integer 1–12 → `effect_native_conscription_<N> = yes` (#10182). **Decentralized tags only, and required for them**: the effect only acts on a decentralized country (it is how vanilla's `PAT` gets its levy, `_10`), and the generator emits no `set_tax_level`/`add_taxed_goods` for such a tag (vanilla's decentralized countries have no economy). The validator rejects a level that is out of range or has no `effect_native_conscription_N` in `common/scripted_effects`, one on a non-decentralized owner, and none on a decentralized owner. Optional in a profile; needs a `justify` row at tag level like any other field |
| `companies` | **tag-level only** (an error on a baseline or profile; #12148): a non-empty list of `{"type": <company type>, "state": "STATE_<NAME>", "established": "YYYY.M.D" \| null}`, data order → last in the block, per entry `add_company = company_type:<type>` and `company:<type> = { set_company_establishment_date = <d> set_company_state_region = s:<STATE> }` (vanilla `pru - prussia.txt`; no date line when `established` is null). The validator rejects a type not in `common/company_types`, a type listed twice, a `state` the tag does not own or hold a slice of at the start, a date that is malformed or after 2502.1.1, and an entry without exactly those three keys. Needs a `justify` row. A building the company owns at the start is a `companies` map on a `building_history/state_overrides.json` row ([its README](../building_history/README.md)) |
| `source`, `why` | required on the baseline and on every profile |

**Profiles are shared full packages.** A region whose tags fall into two or three genuinely different packages (a tribal confederation inside feudal Kislev, greenskin holdouts inside Bretonnia, vampire lords inside the Southern Realms) would otherwise repeat 20 law overrides per tag. A profile in `profiles.json` is a **full** package: all 24 unlinked law groups (a linked group too where its people's hierarchy needs it; a profile or baseline may carry one or not, and the tag check decides) and every baseline field (`ruling_igs`, `tax_level`, `taxed_goods`, `institutions`, plus `next_election`/`tariffs`/`suggested_ig_names` where used) and **one** `source`/`why` for the whole bundle. A tag that names a profile resolves `profile <- its own overrides` and **skips its region baseline**, so the same people resolve the same way in every region (a partial profile layered over each region's baseline drifted: wood elves taxed wine in some regions and liquor in others). Tag-level overrides on top of a profile still need their own `justify` entries, and may not repeat the profile's value. `mapgen/worldgen/country_config.py` is the one resolver; the validator and both generators read through it.

**The government type is computed, not written.** The validator evaluates `common/government_types` in file order and takes the first entry whose `possible` passes (the engine's rule, inferred from `.claude/rules/scripting.md`). The inputs are the laws, the country definition's tier and type, the ruling IGs, the subject type (the `create_diplomatic_pact` blocks in `common/history/diplomacy`: REI holds Imperial Electors (`type = wh_elector`, #12134), COU Dukedoms (`type = wh_dukedom`, #12181), LOT protectorates and colonies) and the owned-state count (`any_scope_state = { count <= N }`, as `gov_free_city` uses). Tag gates resolve too: `exists = c:X`, `c:X ?= this`, and the start crown (`global_var:N ?= this`, true for the tag `common/history/global` seats through a scripted effect that sets N to `this`, #12135). An undecidable entry before the pick (a ruler- or market-dependent trigger) is a warning; no entry passing is an error. `python mapgen/validate_country_history.py --dump-resolved <path>` writes every owner's resolved package and computed type as sorted JSON, which is how a restructure is proved to change nothing.

## Mapping conventions

- **Electoral aristocracies** (the Moot's Elder) → `law_landed_voting`; **hereditary Elector Counts and Tilean merchant princes** → `law_oligarchy` (no provincial election; the Emperor's election is gap #2); **merchant republics** (Marienburg, and Remas and Verezzo on non-tabletop sources) → `law_wealth_voting`; **absolute rulers** (Tzar, Sultan, Witch King, Dragon Emperor, Tyrants, Warbosses) → `law_autocracy`; **council-of-nobles rule** → `law_oligarchy`. Priest-rule (Chaos Dwarf Sorcerer-Prophets, Slann, the Everqueen, Khainite Har Ganeth, the Knights of Origo) → `law_theocracy`.
- **Kislevite peasantry** (armed, self-governing stanitsas under atamans, no serfs; #12081) → `law_free_stanitsas`, the mod's own land-reform law (a variant of `law_tenant_farmers`) that also lets the country found Stanitsas; the Tzar of the united realm (`KIS`) is `law_autocracy`.
- **Knights, Slayers, Saurus and Executioners** → `law_warrior_caste`; **state troops** → `law_national_militia`; **mercenary and standing regiments** → `law_professional_army`; **raised dead** → `law_peasant_levies`.
- **Tribes** (Norse, Ungol, Kurgan, greenskin) take `law_chiefdom`: #9037 widened it, and `law_elder_council`'s visibility, from decentralized countries to `wh_country_is_tribal_realm` (`unrecognized` and a tribal culture, `common/scripted_triggers/02_wh_tribal_triggers.txt`). Greenskins read as `gov_greenskin_warband` (Warboss), the others as `gov_chiefdom` (Chieftain). `generate_country_history.py` emits the law with the rest of the package. Vampire, Skaven, wood elf and ogre tags keep monarchy.
- **Fallen Dwarf holds**: Karak Eight Peaks, still contested, takes `overrun_hold` (garrison and priests). The holds the registry calls ruined take `exiled_hold` (clan thanes and ancestor cult, clan levies as `law_peasant_levies`, `law_no_schools`); this extends the raised-dead mapping because every Dwarf clan musters its warriors and exiles have no regiments.
- **Lizardmen castes**: since the species split (#8465, decided in #10188) the Lizardmen are four cultures (`slann`, `skink`, `saurus`, `kroxigor`), their work pinned by pop-type qualifications ([peoples.md](../../../.claude/rules/peoples.md)), and no law carries a caste; Saurus rule is `law_warrior_caste`, Skink and Slann rule is `law_theocracy` with `ig_devout`. The decentralized holdings (`LZA`–`LZE`) are the region baseline: temple-city laws with `law_chiefdom` and `law_no_schools`, plus `native_conscription` 10; the temple-cities, `PAH` and the other peoples of the region take profiles.
- **Species with no gendered social structure** (greenskins, Ogres, Lizardmen) take the group default `law_no_womens_rights` as filler; Dwarfs, Elves and humans take `law_women_own_property` unless canon says otherwise. `rights_of_women`, `welfare`, `childrens_rights`, `labor_rights` and `free_speech` are otherwise the only choices the lower tiers can reach, so they are rarely a canon claim.
- `taxed_goods` (liquor, wine, tea, coffee, meat…) and institution levels are flavour picks marked `inferred` through the baseline `source`; they carry no canon claim.
- Where a tag's starting tech cannot reach a law, the data uses the nearest reachable law and says so in `why` (or, for a few canon cases, the tag gets an extra in `starting_tech_extras.json`).

## Validator

```
python mapgen/validate_country_history.py                 # all regions
python mapgen/validate_country_history.py 02_empire.json  # one
python mapgen/validate_country_history.py --dump-resolved scratchpad/x.json   # resolved packages + computed government type
python mapgen/validate_country_history.py --vanilla "<Victoria 3>/game"   # read goods/institutions from vanilla
python mapgen/run_fixture.py --check                       # includes the validator fixture
```

Hard errors (exit 1): unknown law, law group, interest group, tech, good, institution or tax/tariff level; a law under the wrong group, several laws in one group, or a missing group (a linked group is required exactly when the tag's definition names its hierarchy, and an error on any other tag); a law whose unlock (`unlocking_technologies` or `unlocking_laws`) is not covered; an extra in `starting_tech_extras.json` that is an unknown tech, lacks its prerequisite or is keyed on a formable; chosen laws where one `disallowing_laws` the other; a tag not in the registry, in another region or a formable; an owner with no entry or an entry for a tag that owns nothing; a profile that is not a full package; a non-zero institution level that no chosen law grants (`institution =` on the law); laws for which no government type matches; missing/stale/redundant `justify` entries or a missing `confidence`; a malformed or inconsistent `next_election`; a `companies` error (table above). Output is sorted and deterministic.

Modelling assumptions (verify in game when the history files load):

- The presets list every tech they grant (no `add_era_researched`; `load_preset_techs` ignores it), so the validator and the generator see the same techs.
- A law is unlocked when **any** of its `unlocking_technologies` is covered **or any** `unlocking_laws` is active.
- `country_has_voting_franchise` = one of `law_landed_voting`, `law_wealth_voting`, `law_census_voting`, `law_universal_suffrage`.
- Subject status comes from `common/history/diplomacy` (`is_subject_type = subject_type_<pact type>`); other tags are not subjects. Tags have no regency and no runtime variables; `ruler ?= { … }` triggers are unresolvable, and `overlord`/`top_overlord` scopes are undecidable for a subject.
- Government tier and country type come from `common/country_definitions/`. Every owner has a definition, so the type is always decidable for the real data; a tag without one (a dormant entry revived early) warns instead of failing.
- Goods and institutions are vanilla's (`common/goods`, `common/institutions` are not in `replace_paths`). The vanilla install was not reachable while authoring, so the validator carries a bundled list (Victoria 3 1.13, cross-checked against ids the mod's laws and `docs/*.log` mention) and uses `--vanilla` or the game root when those folders exist.

## Mechanics gaps

Warhammer concepts the mod's laws, IGs and techs cannot express (reported, not authored):

1. **Tribal governance.** *Resolved (#9037):* `law_chiefdom` and `law_elder_council` are visible to tribal realms through `wh_country_is_tribal_realm`; tribal tags start under Chiefdom (greenskins as a Warband).
2. **Electoral college.** No law for an Emperor chosen by Electors.
3. **Undead and vampiric rule.** Eternal rulers, raised legions, undead labour: approximated by autocracy and `peasant_levies`/`professional_army`; the vampire realms add `serfdom` and `debt_slavery` over their living blood-stock. The Tomb Kings have no living subjects and take `law_slavery_banned`, because the mod cannot express undead labour.
4. **Chaos worship and cult schisms.** No law or IG for a Ruinous Power; approximated by `ig_devout` in the ruling bloc.
5. **Confederation of warbands** (Border Princes, Eastern Steppes, greenskin Waaagh!) — the registry already asks for a law/government variant.
6. **Merchant-house republics** with no head of state (Marienburg, Tilea) fit parliamentary/presidential republic + wealth voting only loosely; no "Doge" or council-of-ten.
7. **Magic institutions** (Colleges of Magic, Saphery's White Tower, Lizardmen Slann, Chaos Dwarf Daemonsmiths): no IG or tech; `ig_intelligentsia`/`ig_devout` stand in.
8. **Guilds as political bodies** (Dwarf Engineers' and Runesmiths' Guilds): `ig_industrialists`/`ig_devout` stand in.
9. **Castes** (Lizardmen Saurus/Skink/Kroxigor, Chaos Dwarf Overseers, Cathay's mandarins) beyond `law_warrior_caste`. The Lizardmen are split into four species cultures (#8465) whose professions are pinned by pop-type qualifications, not by a caste law; soldiers, laborers and slaves are not pinned yet.
10. **Slave-raiding economies** (Druchii, Chaos Dwarfs, Norse) are one law group (`slavery`); no raid-driven income model.
11. **Technology by branch.** One preset per people cannot express Elves (high society, low industry), Ogres (gunpowder, no bureaucracy) or Cathay (rockets, closed borders): `starting_tech_extras.json` patches a few cases. Human Sylvania and the Moot no longer start behind the Empire, because they have no preset of their own (they take the Empire preset by culture).
12. **Colonial administration.** The Lustrian colonies (`TLC`, `ESC`, #10182) take `law_frontier_colonization` so they can colonize the neighbouring decentralized holdings (`law_no_colonial_affairs` blocks it); the law unlocks on the `colonization` tech, which neither the Southern nor the Brettonia preset grants, so their `starting_tech_extras.json` rows add it and `generate_country_history.py` emits the law with the rest of the package (`MAG` and `MAR` already carried it in data). The High Elf colonies (`CDU`, `FDW`, `TEL`, `TOS`, `GCL`, `TEH`, #8444) are `colonial` subjects of Lothern but do not take `law_colonial_administration`: their data (profile `asur_colony` in `17_ulthuan.json`) runs them as `gov_principality`, not as `gov_colonial_administration`/`gov_crown_colony`, and since #6638 phase B the game gets exactly that package. Moving them to colonial administration is a data change, still open.

`ANT` is `reserved` in the registry (#9032): no 2502 polity, no entry. `KON` (Konquata, building begins 2520 IC in Albion) stays a dormant, releasable Lizardmen tag; it has no country definition yet, so nothing can release it in game.
