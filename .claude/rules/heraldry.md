---
paths:
  - "common/coat_of_arms/**/*"
  - "common/flag_definitions/**/*"
  - "common/named_colors/**/*"
  - "common/power_bloc_coa_pieces/**/*"
  - "gfx/coat_of_arms/**/*"
---

# Heraldry (`coat_of_arms`, `flag_definitions`)

**Read when:** you are editing a coat of arms, a flag definition, the colour palette (`common/named_colors/`), or emblem textures. **Covers:** the COA and flag-definition schema, the greenskin, wood-elf, ogre and High Elf house styles, and power bloc arms. Loads automatically when you open a matching file with the Read tool — a starting point, not a boundary: read any other guide that would help, and read a neighbour whenever your work touches its area.

**Related guides:**
- [peoples.md](peoples.md) — tags, region-file order, culture colours
- [interface.md](interface.md) — emblem textures under `gfx/`
- [scripting.md](scripting.md) — general script rules and `docs/*.log`

## `common/coat_of_arms/` + `common/flag_definitions/` schema

Neither database is documented in `docs/*.log`; the vanilla install is the sole
authority for both — confirm every `texture`/`pattern`/`color` reference and
colour-slot count against real vanilla usage before writing a block, the same
discipline every shipped COA file follows. Both folders are listed in `.metadata/metadata.json`'s `replace_paths`, so
vanilla's own files for them do not load at all — a tag with no entry in this
mod's own files gets no coat of arms and no flag.

- **`common/coat_of_arms/coat_of_arms/<region>.txt`** — one block per country tag,
  keyed on the tag, in the same order as that region's
  `common/country_definitions/` file:
  ```
  TAG = {
  	pattern = "<pattern_file>.tga|.dds"
  	color1 = "<name>"
  	color2 = "<name>"

  	colored_emblem = {
  		texture = "<ce_file>.dds"
  		color1 = "<name>"
  		color2 = "<name>"
  		[color3 = "<name>"]
  		instance = { position = { x y } scale = { x y } [rotation = N] }
  	}
  }
  ```
  A `pattern` takes `color1`+`color2`, plus `color3` where the pattern's blue
  channel carries a third colour (vanilla sets `color3` on 288 pattern blocks;
  `pattern_border_triangles` and `pattern_border_double` are such patterns —
  read the texture's channels when no usage exists). A `colored_emblem`'s colour-slot count
  (2 or 3) is emblem-specific and must be confirmed from a real vanilla (or
  vendored) usage — never guessed; where only a partial usage is found, the
  unconfirmed slot is set defensively to the same tone as slot 1 (the
  convention `AVE` established). A `colored_emblem` block may repeat
  (layering charges) and a single `colored_emblem` may carry multiple `instance =`
  blocks (repeating the same charge at different placements/scales — negative
  `x` in `scale` mirrors the charge horizontally). Every block needs a comment
  recording its canon-confidence bucket (canon-firm / soft / disclosed
  invention / disclosed substitution) and, for a reused or vendored texture, the
  disclosure format in the two conventions below.
- **`common/flag_definitions/<region>.txt`** — required alongside every COA file:
  this mod's own `00_flag_definitions.txt` DEFAULT block is unconditional at
  `priority = 0`, which masks every bespoke COA unless a higher-priority,
  tag-named `flag_definition` block exists. One block per tag, `priority = 100`,
  `trigger = { always = yes }` (confirmed valid in `docs/triggers.log`) — see any
  shipped `common/flag_definitions/<region>.txt` for the exact shape.

Both files are required together — a COA with no matching `flag_definition`
entry parses cleanly but never renders in-game.

## Colour palette

`common/named_colors` is listed in `replace_paths`. `00_coa_colors.txt` is the port of vanilla's palette; `01_wh_coa_colors.txt` holds the mod-native tinctures (`colors = { name = hsv360 { h s v } }`, e.g. `morrslieb_green`, `ice_blue`, `orc_green`). Append a new tincture to `01_wh_coa_colors.txt` only when a region's heraldry needs a colour the ported palette doesn't cover, with a comment naming the item and region that needed it. Every `color1`/`color2`/`color3` name in a COA block must exist in one of the two files.

## Greenskin house style (Badlands/Orcs & Goblins)

Established for `common/coat_of_arms/coat_of_arms/06_badlands.txt` and binding on
every later greenskin-tag COA file (Dark Lands hobgoblins etc.) so the whole
faction reads as one visual family distinct from the "civilised" human/dwarf/elf
tag files:

1. One charge, two max; oversized, off-centre/skewed — never a centred, evenly-
   scaled single charge.
2. Two-colour fields max. No quartering, gironny, checker, orle, laurel, wreath,
   or crown framing.
3. Closed palette: `black`, `black_light`, `orc_green`, `goblin_moss`,
   `green_dark`, `bone`, `gore_red`, `red_dark`, `dirty_iron`, `grey`,
   `yellow_dark`, `saffron`, `morrslieb_green`.
4. No "civilised" charges (cross, crown, laurel, wreath, fleur, lion/eagle-as-
   full-beast). A claw or a boar-as-secondary-mark is fine; a rampant eagle is
   not.
5. Banned — real-world extremist association: `ce_wolfsangel*`,
   `ce_triskel_wolfsangel`, `ce_odal_square`, `ce_rune_algiz`/`hagal`/`tiwaz`,
   `ce_balkenkreuz`, `ce_iron_cross`, `ce_arrow_cross`,
   `ce_three_arrows_square`, `ce_cross_hlinka`, `ce_cross_fatherland_front`,
   `ce_parteiadler`, `ce_reichsadler`, `ce_eagle_fascist_stylized`,
   `ce_eagle_italy_fascist`, `ce_lightning_bolt_nacista`, `ce_labrys_petain`,
   `ce_labrys_ppf`, `ce_falange`, `ce_falanga`, `ce_vlajka_emblem`,
   `ce_moors_head`.
6. Banned — real-world ethnographic/sacred art of a living culture (distinct
   from the separate "loreful fit beats real-world-adjacency avoidance"
   directive elsewhere in the epic, which is about not dodging a generic
   real-world-resembling charge for a good canon/name fit — not about
   respecting a specific living culture's sacred imagery): `ce_masai_shield`,
   `ce_nguni_shield*`, `ce_shield_african`, `ce_bull_head_african`,
   `ce_kanaga`, `ce_kanaka`, `ce_wiphala`, `ce_hiawathas_belt`,
   `ce_native_american_pattern_diamond`, `ce_thunderbird`, `ce_totem_kanak`,
   `ce_comanche_sun`, `ce_hand_dreaming`, `te_lakota_medicine_wheel`,
   `te_buffalo_painted_skull`.
7. Provenance convention for any Realms of Exether asset: copy the `.dds` into
   this mod's own `gfx/coat_of_arms/colored_emblems/` (plain git, no LFS),
   comment above the using block:
   `# emblem: Realms of Exether (gfx/coat_of_arms/colored_emblems/<file>.dds), reuse grant`
8. Emblem-reuse disclosure convention: when reusing a texture another shipped
   sibling used, add a one-line comment naming the sibling tag/file and the
   distinguishing recolour.
9. Reserved-devices list so nothing duplicates across later siblings (Dark
   Lands hobgoblins etc.): eye (RED), crooked moon (CRM), fang-pair (RFG),
   horned beast-skull (BNR), toothed border concept (BTO).
10. Shared family cue for the three "Broken" tribes (BKA/BTO/BRN): each carries
    a deliberately skewed or chipped charge.

## Placeholder-tag heraldry

A placeholder tag — a deliberately generic stand-in such as the retired `XS*` Skaven
clans (see [peoples.md](peoples.md)) — wears the house style of the culture it
actually carries, not of the people it stands in for. Give each placeholder
**one** distinct charge (no two placeholders share a texture) and **no
iconography of the people it stands in for**. The block comment says it is a
placeholder and that the device is a disclosed invention. When the real people
get their own tags, those tags get their own heraldry; the placeholder's arms
are not migrated. The `XS*` arms were drawn in greenskin house style with no rat device and were not
migrated: the six real Skaven clans that replaced them (#10199) each wear their own distinct charge, and
rat iconography is allowed for them (a clan symbol a vanilla texture cannot draw is a disclosed substitution).
`UNO`
(Unclaimed Lands, `98_unclaimed.txt`) follows the same rule: goblin stand-in, so
greenskin house style, with an open hand (`ce_hand`) as its one charge.

## Wood-elf and ogre house styles

Established by #6373 for the `wood_elf` and `ogre` tags; binding on later tags of either people.

- **Wood elves (Asrai).** An autumn/forest palette (`green_dark`, `brown`, `red_dark`, `orange`,
  `saffron`, `golden`, `yellow_dark`, with `pearl`/`bone_white` as light fields; `SOT`'s twilight
  `purple` is the one recorded exception) and one nature or
  hunt charge per realm: trees, leaves, forest beasts, the hunter's arrowhead or falcon. No crowns,
  crosses or fleurs: the Asrai realms are not feudal kingdoms. A charge with a non-wood-elf detail
  (the unicorn's collar and chain) sets that slot to the body's tone.
- **Ogres.** Two tinctures per coat (one field colour, one charge colour), or three when the
  charge sits on a gut-plate disc (`MAW`, `THG`; Chris's picks, 2026-11-29), and a motif from the
  tribes' own culture: the gut-plate (a plain disc), the Great Maw (a toothed jaw, `ce_top_spikes`
  twice, one flipped), or a gut-cannon. A tribe tied to a named landmark may bear that instead
  (`EYB`: the Sentinels as two standing stones; Chris's pick, 2026-11-29). Never an eye (RED's
  reserved device) and never a lightning bolt (too close to the banned `ce_lightning_bolt_nacista`).

## High Elf (Asur) house style

Established by #9411 for `common/coat_of_arms/coat_of_arms/17_ulthuan.txt` (bespoke arms, replacing
#8444's placeholders); binding on later `high_elf` tags.

1. **Canon first.** The ten kingdoms follow their shields and banners in *Uniforms & Heraldry of the High
   Elves* (Lexicanum: `Emblems_of_the_High_Elf_Kingdoms_UHHE.JPG` and each kingdom's banner image), in
   their canon tinctures: Eataine's black phoenix before a sunrise, Caledor's red dragon on a gold disc,
   Saphery's crescent and star, Nagarythe's raven and moon, Tiranoc's eagle and sun over green, Chrace's
   white lion on red and white, Avelorn's green, Yvresse's hawk and spire in mist, Ellyrion's white horse,
   Cothique's sea-beast on sea-green. Fields and charges may take any palette tincture the canon arms
   need. The one recorded deviation is Eataine's rays, golden for canon red (Chris, 2026-11-19: red-and-white
   rays read as a real-world naval ensign). Citadel of Dusk and Fortress of Dawn follow their roundels on
   `sources/originals/High_Elf_Outposts.JPG`; the other colonies have no canon arms and get a disclosed
   invention.
2. **One distinct primary charge per tag.** No two Asur tags share a primary-charge texture. Secondary
   charges (disc, rays, waves, stars, bars) may recur, with a disclosure. The one exception: ULT carries
   Eataine's phoenix (`ce_bird_glt`) as a secondary inside Asuryan's pyramid, because Asuryan's canon
   symbol includes it.
3. **No colony family cue.** The canon colony arms carry none, and a gold thin border is already the
   Lizardmen temple-city cue.
4. **The Tower of Stars (`TOS`) never takes the Tower of the Sun roundel** on `High_Elf_Outposts.JPG`:
   that is a different, untagged outpost.
5. **Bans**: no lightning bolt (the ogre rule above), no eye (the greenskin reserved device; Isha's
   weeping eye included), no 8-point star (reads as the Chaos star, as in the Lizardmen rule), nothing
   from rules 5-6 of the greenskin list above.
6. **Only textures with a usage line.** Every texture's slot count is cited to a real vanilla or Realms of
   Exether usage; a texture with none (e.g. RoE's `ce_vermilion_bird`, `ce_arch`, `ce_lighthouse`,
   `ce_flag_sunbeams_low`) is not used. Where no texture draws a canon device, compose one from such
   textures (Yvresse's spire: `ce_solid` shaft and `ce_spearhead` point) or substitute and disclose it.

## Lizardmen house style

Established by #10186 for `common/coat_of_arms/coat_of_arms/19_lustria.txt`; binding on later Lizardmen tags (any of the four species cultures `slann skink saurus kroxigor`, #8465; e.g. Southlands Zlatlan).

1. **Fields** come from the green-teal family, one tincture per tag: the palette tincture nearest the tag's `state_ownership_legend.json` colour (`green_light`, `green`, `green_dark`, `teal`, `blue_light`, plus the mod-native `lustrian_jade` and `lustrian_turquoise` in `01_wh_coa_colors.txt`; vanilla's `pink` is really a cyan and is not used).
2. **Family cue**: every temple-city and the `LUS` formable carries a `ce_border_thin.dds` frame in `golden` (1 slot, slot 2 = slot 1). It encodes no start status (arms outlive the start date and canon disagrees with the roster in places). The holdings `LZA`-`LZE` have no frame.
3. **Charges**: one per tag, `golden` (or `pearl` for pale, ghost and moon devices), drawn at scale 0.6 or more; no two Lizardmen tags share a texture except the composed pyramids.
4. **Bans**: no AoS Seraphon iconography (constellations, Starhost); no 8-point star (reads as the Chaos star) and no eye (the greenskin reserved device); the greenskin rule 5-6 bans apply; no living-culture sacred art, real national emblem, letter or place-named national pattern (for example `ce_leftraru`, `ce_sun_peru`, `ce_armillary_sphere`, `ce_delta`, `pattern_border_triangles_morocco`, `ce_clouds_china_*`).
5. **Stepped pyramid**: vanilla has none. Compose it from four `instance`s of `ce_solid.dds` (3 slots) as literal-size bars: widths about 0.56, 0.42, 0.28, 0.14, each 0.12 tall, centres at y 0.74, 0.62, 0.50, 0.38. Each block discloses it as a composition.
6. **Colonies** difference the homeland's arms: the parent charge in the upper half of a `pattern_horizontal_split_01` field over `green_dark`.

## Power bloc coats of arms

Established by #6574. A power bloc's arms are rolled by the engine from vanilla's random
bloc template, which this mod ports in part across three blanked folders:

- `common/coat_of_arms/template_lists/` — `coa_templates.txt` (`power_bloc = { 3000 =
  template_power_bloc_1 }`), `color_lists.txt` (`power_bloc_colors`),
  `colored_emblem_lists.txt` (`power_bloc_shield`, `power_bloc_center`) and
  `textured_emblem_lists.txt` (`power_bloc_top`, `power_bloc_side`, `power_bloc_frame`).
  Only the power-bloc lists are ported; vanilla's other random lists (`all`, `anarchy`,
  `chartered_company`, `normal_colors`, …) are a separate gap. One more list sits in
  `color_lists.txt`, verbatim: `country_color_list`, which the define
  `COUNTRY_COLOR_LIST_NAME` names for the map colour of a country created in play, such as
  a revolution (#12329).
- `common/coat_of_arms/coat_of_arms/03_random_power_bloc.txt` — `template_power_bloc_1`,
  verbatim.
- `common/power_bloc_coa_pieces/` — the catalogue the bloc customization screen offers.

The engine side lives in vanilla `common/defines/00_graphics.txt` `NPowerBlocCoa`, which this
mod does not override: `COLOR_LIST_NAME` must name a list in `color_lists.txt` (a missing one
renders every bloc solid magenta), and `PIECE_LAYERS_ORDER` plus the `*_SCALE`/`*_POSITION`
values must match the template's layer order, scales and positions. Change one side, change
both.

**One curated texture set.** The random lists and the pieces catalogue carry the same
curated set; the catalogue additionally offers `pb_frame_04` and vanilla's blank "none"
pieces `pb_center_11`, `pb_top_06`, `pb_side_06`. All textures are vanilla's own `pb_*.dds`,
reused in place. Curation is by exclusion from vanilla, and the rule is **global**: it
applies to every `pb_*` twin of a `ce_*` charge, not only to greenskin tags, and it binds any
later addition to either file. Keep only setting-neutral charges; exclude:

- fascist, extremist and communist symbols (the `pb_` twins of house-style rule 5's list,
  runes, `pb_walknut`, `pb_kolovrat`, hammer-and-sickle pieces);
- living-culture sacred art (the `pb_` twins of rule 6's list, the triskel family);
- real-world national and state emblems and place-named charges (`pb_eagle_*`, `pb_bear`,
  `pb_maple_leaf*`, national suns, southern crosses, …);
- colonial or classical figure scenes and out-of-setting fauna (`pb_center_01`/`02`/`09`,
  `pb_top_03` elephant);
- real-world scripts and letters (`pb_omega`, `pb_sigma`, `pb_delta`, `pb_infinity`), the
  pentagram, and anything religious or ideological (every vanilla `special_selection` pool).

A doubtful charge is dropped and recorded in the file's header comment rather than kept
(`pb_star_05_ring` reads as a red-star roundel). No `special_selection` ships today; bespoke
per-realm bloc arms can be added later as `special_selection` entries in the `power_bloc`
list keyed on this mod's own tags (vanilla's `c:GBR`-style blocks are the model), each with a
fixed template beside `template_power_bloc_1`.
