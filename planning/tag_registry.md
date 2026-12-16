# Warhammer Fantasy — Worldwide Country-Tag Registry

**Single source of truth for country-tag uniqueness across the whole mod.** Not loaded by the
Victoria 3 engine — a grep-able authority every tag-authoring task checks *before* adding a code.
Filed by epic #3414 (child #3415).

> **Assembled region-by-region with per-region approval (Chris).** Codes were allocated *globally* in
> a whole-world draft (see `planning/.cache/tag_registry.draft.md`); regions are appended here only
> once approved. Approved codes are frozen (append-only) — later regions add new unique codes, never
> rename a shipped one. The honest-canon draft opened at 161; the final roster is **193 tags** — the
> Old World stayed at honest tabletop depth, while several distant regions (Badlands, Ogres, Cathay,
> Lustria) were expanded using Total War: Warhammer as an approved name source, and Ind/Khuresh/Nippon
> were deferred as too canon-thin to fill without inventing.

### Regions approved (Phase B walk)

- [x] 00 Norsca (14)
- [x] 01 Kislev (10)
- [x] 02 Empire (24)
- [x] 03 Bretonnia (25)
- [x] 04 Karaz Ankor (29)
- [x] 05 Southern Realms (29)
- [x] 06 Badlands (11)
- [x] 07 Nehekhara (11)
- [x] 10 Dark Lands (7)
- [x] 08 Araby (10)
- [x] 09 Southlands (8)
- [x] 11 Ogre Kingdoms (12)
- [x] 12 Eastern Steppes (4)
- [x] 13 Cathay (11)
- [~] 14 Ind — **DEFERRED** (0 tags; no canon supply in tabletop or Total War — Chris, 2026-08-30)
- [~] 15 Khuresh — **DEFERRED** (0 tags; near-zero canon, no Total War faction — Chris, 2026-08-30)
- [~] 16 Nippon — **DEFERRED** (0 tags; only medium-confidence secondary-source names, no Total War faction — Chris, 2026-08-30)
- [x] 17 Ulthuan (17)
- [x] 18 Naggaroth (7)
- [x] 19 Lustria (30)

**Total: 268 tags** (15 formables, 228 starts, 4 releasables, 21 reserved; recounted from the roster rows in #12149, UNO included) — all 20 regions resolved (17 with tags; Ind, Khuresh,
Nippon deferred with 0), plus the `98_unclaimed` placeholder owner `UNO` (#6391). Content is **honest, well-attested Warhammer
Fantasy Battle canon** — Total War video-game inventions excluded unless explicitly folded into
Warhammer: The Old World (2023+) and confirmed by Chris.

- **No vanilla collision possible:** this total conversion **empties vanilla
  `common/country_definitions/`** (827 base-game tags), so no base-game tag loads at runtime. This is
  load-bearing — several codes here coincide with real vanilla tags and would be redefinition
  collisions if vanilla defs still loaded. Only this registry's own uniqueness matters.
- **Machine-verified within this file:** every code is exactly 3 uppercase ASCII letters, all are
  unique (zero collisions), roster⇔index parity holds, and every Old-World primary culture referenced
  exists in `common/cultures/*.txt` (#3404) — including `marienburger` and `sylvanian_vampire`,
  authored under the culture epic #3404 (the culture originally drafted as bare `vampire` was renamed
  to `sylvanian_vampire` to leave room for other future Old World vampire bloodlines).
- **Forward-referenced cultures pending authoring in epic #3404** (design decisions approved by Chris
  2026-08-30; culture *files* authored in the culture epic, so these ids are intentionally not yet live
  and are excluded from the culture-exists check):
  - `sartosan` — a melting-pot Tilean-pirate culture for Sartosa (modeled on vanilla's Maltese).
  - `lahmian_vampire` — the Lahmian vampire bloodline (Neferata's) for the tomb-city of Lahmia.
  - `savage_orc` — the Savage Orc subculture (Southlands heartland); see region 09.
  - `dark_lands_orc`, `badlands_orc`, `cathayan_orc`, `lustrian_orc` — orc subcultures, defined in `common/cultures/greenskin.txt` beside `mountain_orc` (the former `orc`); not yet assigned to any tag or state.
  - `strigoi`, `blood_dragon`, `necrarch` — vampire bloodlines, defined in `common/cultures/vampire.txt` beside `lahmian_vampire`; not yet assigned to any tag or state (`STR` still uses `sylvanian_vampire` as a stand-in).

## Conventions

- **3 uppercase ASCII letters**, mnemonic per polity (Vic3 vanilla convention: `GBR`, `FRA`).
- **Formable = the iconic national code; start fragments = polity codes.** `EMP` is the formable
  *The Empire*; `REI` (Reikland) etc. are the start tags that form it.
- **One row per tag**, columns: `TAG | region file | polity | kind (formable/start/releasable/reserved) | primary culture
  | placeholder capital | notes`. `reserved` (#9032) means the code is taken and frozen but no polity
  exists at 2502: no `country_history` entry (`dormant/` included) and no legend colour; the validator
  does not load it.
- **The placeholder-capital column is a human-readable seat note, not the authority.** The real
  `capital = STATE_*` of every tag is in `common/country_definitions/` (convention in
  `.claude/rules/peoples.md`); where the two differ, the definition wins.
- **Files mirror the culture epic** (#3404), same region numbers, stems matching the shipped culture
  filenames verbatim (including `03_brettonia`).
- **Old World rows** (00–07, 10) carry a real primary-culture id from `common/cultures/*.txt`. A
  deepened minor realm with no bespoke culture takes its region's dominant existing culture id (never
  invent, never `PLACEHOLDER` for Old World). **Distant rows** (08, 09, 11–19) carry the literal token
  `PLACEHOLDER` until a future epic authors those cultures.
- **`XS*` = retired Skaven placeholders** (board #6373, 2026-10-01; retired by #10199, 2026-11-05).
  `XSA`–`XSD` and `XSG`–`XSL` (no `XSE`/`XSF`) were generic stand-ins for unnamed Skaven clans. They are now
  `reserved` rows: the codes are frozen and never reused or renamed, their definitions, arms, flags, loc and
  per-tag configs are gone. Six real clans replaced seven of them: `MDR` Moulder (XSD), `SRY` Skryre (XSG),
  `SAA` Skaar (XSJ+XSK), `SKB` Skab (XSI), `SCU` Scruten (XSB), `ESH` Eshin (XSA). `XSL` (Cripple Peak) became
  unowned (Cripple Peak is `NGZ` since #10215) and `XSC` (the Volgen slice) went to `TAL`; `XSH` held nothing. **Every Skaven tag is a clan** (Chris,
  2026-11-04): no city or Council polity. A clan whose state has no `skaven` homeland gets a Skaven share through
  `mapgen/config/pop_history/state_overrides.json` `add` rows (#9026, 50% by default, pending Chris's
  confirmation), not through `state_homelands.json`.
- **`releasable`** (#12082) is a kind for a tag that is defined, owns nothing at the start and has an entry in
  `common/country_creation/`, so a player can release it from the country holding its land (convention in
  `.claude/rules/peoples.md`). Like a formable it needs no `country_history` entry: `validate_country_history.py`
  errors on one (`dormant/` included is not read). Today `PRA`, `UNG`, `ERE`, `CRB` (#12149), `MCO` and `CUI` (#12202); `KIS` and `SYL` stay `start` (they own land and
  also have a release entry). `SOL`'s entry waits on Chris. `VSY` has none on purpose (it appears through the Sylvania
  story). Talabheim and Nuln as city-states were considered and left out (#12149).
- **Six Kislev tags retired** (#12082, 2026-11-28). When #12081 unified Kislev as `KIS`, the six tags
  `KSV`, `TRO`, `BOL`, `VOL`, `DOL` and `ROP` were left owning nothing and were retired. They are now `reserved`
  rows: the codes are frozen and never reused or renamed, and their definitions, arms, flags, loc and per-tag
  configs are gone. `PRA`, `UNG` and `ERE` are kept for release.
- **#6373 additions take the painted legend colour.** Tags defined for the start-ownership map take
  their colour exactly from `mapgen/config/state_ownership_legend.json`, not from their culture.
- **Wood elves (Asrai) have no region file of their own** (board #6373, 2026-10-01). Their realms
  carry the `wood_elf` culture (#6379) and are filed by the geography of their states, like any
  other tag: Athel Loren's five realms and the Oak of Prophecy (`ANM`, `ARG`, `TLS`, `TRG`, `WYD`,
  `OKP`) in `03_brettonia`, `GRW` and `LAU` in `02_empire`, `MGL` in `05_southern_realms`, `SOT` in
  `00_norsca`. All are `unrecognized`/`principality`. `GRW` (Gryphon Wood) and `MGL` (Miramar Glade)
  carry provisional names that Chris will redo; the codes stay frozen.
- **Ogre rows carry `ogre`.** The `ogre` culture now exists (#6379), so every 11 Ogre Kingdoms row
  takes it in place of `PLACEHOLDER`. Likewise every 17 Ulthuan row carries `high_elf` (#8463,
  #8444). The other distant regions keep `PLACEHOLDER`.
- **`UNO` = Unclaimed Lands, the decentralized placeholder owner** (board #6391, Chris 2026-10-02).
  It owns every state the start map gives no nation — the drawn Old World's `unowned` wilderness and
  every out-of-scope `placeholder` state — and is **generator-mapped, never painted** (no legend entry;
  `generate_state_history.py` maps those owner tokens to `c:UNO`). `decentralized`/`principality`,
  `goblin` as a disclosed one-culture stand-in (it does not describe the elves, lizardmen, Nippon or
  other peoples of the land it holds), no capital, and **no homelands** in its states (#6374). Filed in
  its own `98_unclaimed` files. Frozen like any shipped code: it is never renamed into a real polity.

## How to use

Before allocating a new tag, check whether the code is taken — **use an anchored grep, not a bare
substring search** (bare `grep EMP` also matches all-caps region headers like `### 02 EMPIRE`, and
`grep AND` false-positives on `BADLANDS`). Either grep the one-per-line index, or anchor to a row:

    grep -xE '<CODE>' planning/tag_registry.md        # against the one-code-per-line Code index
    grep -E '^\| <CODE> \|' planning/tag_registry.md  # against a roster row

A hit means the code is taken. When you add a tag, add its roster row **and** its index line, keeping
both sorted. Never reuse a shipped tag — tags are referenced by history, diplomacy, formables, events
and loc, and are painful to rename later.

## Code index (flat, ONE CODE PER LINE, sorted — the safe grep target; keep in sync with the roster)

```
AES
AGF
AHK
AMZ
ANM
ANT
AQL
AQU
ARB
ARG
ART
AVE
AVL
AXL
AZL
BAE
BAS
BCB
BEL
BGZ
BHA
BHZ
BIL
BJO
BKA
BLV
BNR
BOL
BOR
BPR
BRC
BRE
BRG
BRI
BRK
BRN
BSB
BTO
BVR
CAL
CAR
CDU
CHQ
CHR
CHU
CLK
CNT
COP
COT
COU
CRB
CRM
CTH
CUI
CXC
DGF
DLO
DOL
DON
DRZ
DUN
EKR
ELK
ELL
EMP
ERE
ESC
ESH
ESS
EST
EYB
FDW
FSM
FUC
FUH
FYR
GAS
GBS
GCL
GDO
GGT
GHR
GIS
GLG
GOR
GRA
GRW
GUN
HAR
HAS
HEX
HGF
HGK
HHZ
HKN
HOC
HUA
HUN
ICL
IRN
ITZ
KAD
KAG
KAK
KAS
KAZ
KEP
KHI
KHM
KHN
KIS
KIZ
KKR
KNO
KON
KOR
KRD
KRV
KSV
KUL
KUN
KUR
KVE
KVN
KZF
LAH
LAN
LAU
LOT
LSK
LUC
LUS
LYB
LYO
LZA
LZB
LZC
LZD
LZE
MAG
MAH
MAR
MAW
MCO
MDR
MGL
MID
MIR
MKY
MNF
MON
MOO
MOR
MOU
MTK
MZN
NAG
NEH
NGA
NGD
NGY
NGZ
NLD
NUM
OKP
ORG
ORT
OSM
OST
OYX
PAH
PAR
PAV
PON
PRA
PST
QTZ
QUA
QUE
RAA
RAS
RDV
RED
REI
REM
RFG
ROP
RSK
SAA
SAP
SAR
SCU
SHW
SHY
SKA
SKB
SKG
SKT
SKZ
SLV
SNA
SNK
SOL
SOM
SOR
SOT
SPZ
SRT
SRY
STI
SYL
TAL
TEH
TEL
THG
TIL
TIR
TLA
TLC
TLN
TLS
TLX
TOB
TON
TOS
TPK
TRA
TRC
TRG
TRO
ULT
UNG
UNO
URS
USR
UVE
UZK
VAR
VCO
VEM
VER
VLG
VMP
VOL
VSY
WEI
WIS
WSK
WWG
WYD
XAH
XHO
XLA
XSA
XSB
XSC
XSD
XSG
XSH
XSI
XSJ
XSK
XSL
YVR
ZHA
ZHU
ZLA
ZND
```

## Deferred check (owned by epic #3414)

Whether the engine **hard-requires exactly 3 chars** or merely tolerates longer tags. Strong evidence
it is 3: all 827 vanilla tags are exactly 3 characters. The roster is drafted at 3 chars regardless.
(Colors, `country_type`/`tier` and real `capital = <state>` ids are separate decisions on the
epic, not tag-uniqueness concerns; capitals are now set in `common/country_definitions/` 00-07 and
10 per `.claude/rules/peoples.md`, with 11 still pending.)

## Roster

### 00 NORSCA (norscan, goblin, wood_elf) — 14 tags; no formable

7 core High Tribes are solid canon; Hastlings + Kvelligs are medium-confidence High Tribes. Seed's
Skjaelings/Sortsvinar were originally dropped as unverified (Chris's call, approved 2026-08-30), but
a later lore audit (2026-09-04) turned up a solid primary-source cite for Sortsvinaer — see below.
NSC unifier tag dropped on manual audit — the High Tribes keep their own identity even after mass
conquest; a unification journal entry may represent this later instead of a formable country. All
tribes are `grand_principality` tier, `unrecognized` type (raiding tribes under a jarl, not part of
any order the civilised south recognises); a future country type may be added to represent tribal
societies more precisely. **Exception:** the three lesser tribes added below (SNA/SOR/URS) are
`principality` tier, not `grand_principality` — smaller gatherings than the seven High Tribes and
Hastlings/Kvelligs, still `unrecognized` (Chris, 2026-09-04).

**Three lesser tribes added** on a lore-audit pass (2026-09-04, Chris): *Warhammer: The Old World*
Rulebook (pg. 82-83/224) names Snaegr, Sortsvinaer and Ursfjordings as the Norse's three known
"lesser tribes" — smaller gatherings bound by familial/martial/religious ties rather than the
seven great High Tribes. This directly re-supports Sortsvinaer, previously dropped as unverified.
Ursfjordings' hold of Ursfjord (Goromadny Mountains) is also home to Beorg Bearstruck's "Bearmen of
Urslo" mercenary warband — a sub-group of the tribe, not a separate tag. Other lore-audited
candidates (Fjaergard, Tribe of the Crow, Tribe of the Mighty Serpent — all solidly sourced) were
not added this pass; Iron Wolves was rejected as now culturally Kurgan, not Norscan (Eastern
Steppes material instead), and Skeggi was added to 19 Lustria instead of here (see that region).

**#6373 (2026-10-01):** SNA, SOR and URS now have country definitions. The ownership-review tag `GMD`
("Goromadny") duplicated URS for the same coast and was merged into it — URS took GMD's painted colour;
`GMD` never became a code. `MDR` Clan Moulder (Hell Pit; replaced the placeholder `XSD`, see *Conventions*) is filed here by
the geography of its states. Spelling corrected to the map's "Goromadny" (was "Goromandy").
`SOT` Sisters of Twilight, the twin sisters' wood-elf realm, is filed here by the geography of its
state (the Forest of Sighs, in Norsca's state file); see the wood-elves convention (#6373 phase B).

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| SAR | `00_norsca` | Sarls | start | `norscan` | Sarl Encampment (Bay of Blades) | Wolf of the Sea |
| AES | `00_norsca` | Aeslings | start | `norscan` | Kraken Coast (non-canon) | Slaanesh-leaning tribe |
| BAE | `00_norsca` | Baersonlings | start | `norscan` | Strovengaard (non-canon) | reavers, on speaking terms w/ humanity |
| BJO | `00_norsca` | Bjornlings | start | `norscan` | Bjornling's Gathering | traders/fishers/sailors |
| SKA | `00_norsca` | Skaelings | start | `norscan` | Naglfari Coast (non-canon) | Khorne-leaning |
| GRA | `00_norsca` | Graelings | start | `norscan` | Graeling Moot (Norsveg Plain) | Tzeentch-leaning sea raiders |
| VAR | `00_norsca` | Varg | start | `norscan` | Varg Camp | northern Chaos-touched tribe |
| HAS | `00_norsca` | Hastlings | start | `norscan` | Trollheim Mountains (non-canon) | High Tribe near the Chaos Wastes |
| KVE | `00_norsca` | Kvelligs | start | `norscan` | Taldursfjord (non-canon) | High Tribe near the Chaos Wastes |
| SNA | `00_norsca` | Snaegr | start | `norscan` | Hall of Snaegr (Ulfwrenar Mountains) | `principality`/`unrecognized`; lesser tribe (*WH: The Old World* Rulebook) |
| SOR | `00_norsca` | Sortsvinaer | start | `norscan` | Sortsvinaer (Helspire Coast) | `principality`/`unrecognized`; lesser tribe (*WH: The Old World* Rulebook); re-supports the seed name dropped in the original draft |
| URS | `00_norsca` | Ursfjordings | start | `norscan` | Ursfjord (Frozen Coast) | `principality`/`unrecognized`; lesser tribe, Goromadny Mtns; home hold of Beorg Bearstruck's Bearmen of Urslo warband; absorbed review tag GMD (#6373) |
| MDR | `00_norsca` | Clan Moulder | start | `skaven` | Hell Pit (Hell Pit Depths) | Skaven clan; the Hell Pit is Moulder's stronghold (canon-firm; Uniforms & Heraldry of the Skaven p. 14); `principality`/`unrecognized` (#10199) |
| XSD | `00_norsca` | Skaven Clan D (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by MDR (#10199); never reuse |
| SOT | `00_norsca` | Sisters of Twilight | start | `wood_elf` | Forest of Sighs (West Helspire Mountains, SOT slice) | `principality`/`unrecognized`; Naestra and Arahan's wood-elf realm; filed by state geography (#6373) |

### 01 KISLEV (gospodar, ungol) — 11 tags; KIS starts as the one Tzardom

Ruling of 2026-11-25 (Chris, Kislev epic #12073): Kislev starts as one Tzardom, `KIS`, carrying both
founding cultures and owning 17 states (#12081). `ERE`, `PRA` and `UNG` own nothing at start and are kept
as releasable tags (#12082, in-game checked 2026-12-03); `KSV`, `TRO`, `BOL`, `VOL`, `DOL` and `ROP` are
retired. `TRC`, a decentralized Ungol holding, owns the three north-western marches (#12209). Tiers below
are those in `common/country_definitions/01_kislev.txt`. History: the nine-start-tag split, approved
2026-08-30, is superseded.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| KIS | `01_kislev` | Kislev (Tzardom) | start | `gospodar`, `ungol` | Kislev (The Dobryrion) | `kingdom`, recognized. United Kislev — both founding peoples; owns 17 states at start (Chris, 2026-11-28, #12081), `ERE`, `PRA` and `UNG` own nothing and are kept for release (kind `releasable`); the six other tags are retired (#12082) |
| KSV | `01_kislev` | Kislev | reserved | `gospodar` | — | retired (#12082), never reuse |
| ERE | `01_kislev` | Erengrad | releasable | `gospodar`, `ungol` | Erengrad | `principality`, recognized. Western port city, gospodar-founded amid Ungol lands; release list `STATE_ERENGRAD` |
| PRA | `01_kislev` | Praag | releasable | `ungol`, `gospodar` | Praag | `grand_principality`, recognized. Northern frontier city, Ungol-led once seceded (#12082); release list `STATE_EASTERN_OBLAST`, `STATE_THE_TAIGA` |
| UNG | `01_kislev` | Ungol Horse-Tribes | releasable | `ungol` | Ungol Steppes (non-canon) | `principality`, unrecognized. Nomadic steppe Ungols; release list `STATE_UNGOL_STEPPES`, `STATE_FORT_STRAGHOV`, `STATE_NORTH_LYNSK` |
| TRC | `01_kislev` | Ungols of the Troll Country | start | `ungol` | Troll Country (non-canon) | `principality`, decentralized. Ungol holding of the three north-western marches (Troll Country, Sturen Ridge, Chamon Dharek); Kislev claims all three (#12209). |
| TRO | `01_kislev` | Troll Country | reserved | `ungol` | — | retired (#12082), never reuse |
| BOL | `01_kislev` | Bolgasgrad | reserved | `gospodar` | — | retired (#12082), never reuse |
| VOL | `01_kislev` | Volksgrad | reserved | `gospodar` | — | retired (#12082), never reuse |
| DOL | `01_kislev` | Dolgan | reserved | `ungol` | — | retired (#12082), never reuse |
| ROP | `01_kislev` | Roppsmenn | reserved | `ungol` | — | retired (#12082), never reuse |

### 02 EMPIRE (per province culture, wood_elf) — 24 tags; EMP formable; VEM retired

10 Electoral provinces + Solland + The Moot + Sylvania + Marienburg (the seceded Wasteland). Sylvania
split into a human tag (`SYL`) and a Vampire tag (`VSY`, von Carstein) per Chris. Marienburg (`MAR`)
gets its own bespoke culture. Big density lever untaken: WFRP baronies/free-towns (Bergsburg,
Ubersreik, Bögenhafen…) could push this to 28–38, but they are RPG settlements, not well-attested
startable realms — held at honest depth. (Approved 2026-08-30.)

**`EMP` United Empire** carries all 12 human province cultures as its primary-culture set:
reiklander, middenlander, nordlander, hochlander, ostlander, ostermarker, talabeclander, stirlander,
averlander, wissenlander, sollander, sylvanian (human). **Excludes** halfling (the Moot),
sylvanian_vampire, and marienburger (Marienburg seceded — reintegration is a future journal event).

**`VEM` The Von Carstein Empire** is retired (#12132, Chris 2026-11-28): the second formable, where VSY
conquered the whole Empire, is gone with its definition, formation rule, arms, flag and loc. The code is frozen
and never reused. Reikland, Middenland and Wissenland are `grand_principality`; the other
seven Electors, Marienburg and Solland are `principality` (Chris, 2026-09-04); Sylvania (human) is `principality`, Stirland's protectorate at the start
(#12146, Chris 2026-11-28); Sylvania (Vampire) is `kingdom` (Chris, 2026-09-04); the Moot is `principality`
and `unrecognized` (not a recognized Electorate).

**`BRK` Brass Keep** — registry-only for now (manual audit, 2026-09-03), like the Eastern Steppes
Chaos tags: a Nurgle-held fortress in the Middle Mountains (Hochland/Middenland/Ostland border),
captured in the Great War against Chaos (2302 IC per *Warhammer: The Old World*/Lexicanum) and
never retaken; the Empire contains rather than besieges it via "the Picket." Defined by #6373
(2026-10-01, Chris) with **`norscan` as a disclosed stand-in culture** for its Chaos-worshipping
garrison. A Chaos-marauder culture now exists as `kurgan` (#8468, for the steppe and Wastes marauders), but
`BRK`'s garrison stays `norscan` by decision (Chris, 2026-10-18); `unrecognized`/`principality`.

**#6373 additions (2026-10-01):** `CRB` Carroburg, the Middenland free city on the Reik
(`recognized`/`city_state`), and the retired Skaven placeholders `XSA`, `XSB`, `XSC` (see *Conventions*; `ESH` and `SCU` replace two of them).
Phase B added two wood-elf realms filed here by the geography of their states: `GRW` Gryphon Wood
(provisional name) and `LAU` Laurelorn (see the wood-elves convention).

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| EMP | `02_empire` | The Empire | formable | `reiklander`, `middenlander`, `nordlander`, `hochlander`, `ostlander`, `ostermarker`, `talabeclander`, `stirlander`, `averlander`, `wissenlander`, `sollander`, `sylvanian` | Altdorf | Karl Franz unifies the Electorates; excl. halfling / sylvanian_vampire / marienburger |
| REI | `02_empire` | Reikland | start | `reiklander` | Altdorf |  |
| MID | `02_empire` | Middenland | start | `middenlander` | Middenheim |  |
| NLD | `02_empire` | Nordland | start | `nordlander` | Salzenmund |  |
| HOC | `02_empire` | Hochland | start | `hochlander` | Hergig |  |
| OST | `02_empire` | Ostland | start | `ostlander` | Wolfenburg |  |
| OSM | `02_empire` | Ostermark | start | `ostermarker` | Bechafen |  |
| TAL | `02_empire` | Talabecland | start | `talabeclander` | Talabheim |  |
| STI | `02_empire` | Stirland | start | `stirlander` | Wurtbad |  |
| AVE | `02_empire` | Averland | start | `averlander` | Averheim |  |
| WIS | `02_empire` | Wissenland | start | `wissenlander` | Nuln |  |
| SOL | `02_empire` | Solland | start | `sollander` | Sudenburg | destroyed province claimant; owns nothing. Its release entry (name Sudenland or Solland, and which states) waits on Chris (#12149 table rows 1 and 2), so the kind stays `start` for now |
| MOO | `02_empire` | The Moot | start | `halfling` | Eicheschatten | halfling homeland |
| SYL | `02_empire` | Sylvania (human) | start | `sylvanian` | Drakenhof | the mortal County of Sylvania; owns West and East Sylvania, Drakenhof and Auld Ryding as Stirland's `protectorate` (#12146, Chris 2026-11-28); ruler random; also has a release entry (list `STATE_DRAKENHOF`, `STATE_EAST_SYLVANIA`, `STATE_WEST_SYLVANIA`, `STATE_AULD_RYDING`) so it can return if annexed, as `KIS` (#12149); stays `start` |
| VSY | `02_empire` | House von Carstein | start | `sylvanian_vampire` | Drakenhof | von Carstein vampires; owns nothing at start since #12146 (Sylvania is `SYL`'s), entry in `dormant/`; Vlad not created |
| VEM | `02_empire` | The Von Carstein Empire | reserved | `sylvanian_vampire` | — | retired (#12132), never reuse |
| MAR | `02_empire` | Marienburg (the Wasteland) | start | `marienburger` | Marienburg | seceded province Westerland; mercantile city-state |
| BRK | `02_empire` | Brass Keep | start | `norscan` | Brass Keep | Nurgle-held fortress, Middle Mountains; captured 2302 IC, never retaken; contained by the Empire's "the Picket"; `norscan` is a disclosed stand-in culture (#6373) |
| CRB | `02_empire` | Carroburg | releasable | `middenlander` | Carroburg | `recognized`/`principality`: the Duchy of Carroburg, von Bildhofens (WFRP4), no longer a free city (#12149; first a Middenland free city, #6373); release list `STATE_DRAKWALD_FOREST`, from Middenland |
| ESH | `02_empire` | Clan Eshin | start | `skaven` | — (owns nothing at start; Mordheim slice returned to OSM, 2026-11-09) | Skaven clan; assassins near Mordheim (soft); `principality`/`unrecognized` (#10199). Owns no land so no HQ port-travel error; entry in `dormant/` |
| XSA | `02_empire` | Skaven Clan A (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by ESH (#10199); never reuse |
| SCU | `02_empire` | Clan Scruten | start | `skaven` | — (owns nothing at start; Drakwald slice returned to MID, #12132) | Skaven clan; Under-Middenheim enclave (canon-firm), Drakwald placement inferred; `principality`/`unrecognized` (#10199). Owns nothing at start; dormant (Chris, 2026-12-03: until under-cities and warbands can be represented), entry in `dormant/` |
| XSB | `02_empire` | Skaven Clan B (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by SCU (#10199); never reuse |
| XSC | `02_empire` | Skaven Clan C (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by nothing: land to TAL (Volgen) (#10199); never reuse |
| GRW | `02_empire` | Gryphon Wood | start | `wood_elf` | Gryphon Wood | `principality`/`unrecognized`; wood-elf enclave; name provisional, Chris to redo (#6373) |
| LAU | `02_empire` | Laurelorn | start | `wood_elf` | Laurelorn | `principality`/`unrecognized`; elven enclave of the Laurelorn Forest (#6373) |

### 03 BRETTONIA (bretonnian, mousillon, wood_elf) — 25 tags; BRE formable

The 14 dukedoms are confirmed complete canon — no 15th, and Mousillon is one of the 14 (the cursed
dukedom; canon leaves it without a duke since 2300, and the mod starts it lawless under its petty lords,
a monarchy only after Mallobaude's coup, Chris 2026-12-10, #13372). At honest ceiling (no density lever). BRE formable is `bretonnian` only —
Mousillon's cursed culture is excluded, parallel to EMP excluding the vampire culture. (Approved
2026-08-30.)

**`MOR` Massif Orcal** added on manual audit (2026-09-03) — not a dukedom, a remnant Orc & Goblin
holdout in the Bretonnian heartland above the Forest of Chalons, never fully cleared when the
kingdom was founded. Lives here rather than in `06_badlands` because `common/country_definitions/`
files are organized by geography, not culture (see that region's entry); its `mountain_orc`/`goblin`
culture ids are a cross-file reference to `common/cultures/greenskin.txt`, the mod's only
Greenskin cultures. Named by location rather than tribe — a flagged exception to this mod's
tribal-society naming convention — because canon names no tribe or warlord for it. Total War gives
the Massif to Grom the Paunch's Broken Axe (TW), which this mod already ships as `BKA`, so that name
is not free; a fan site's "Evil Sunz Tribe" claim was rejected as unreliable (no GW or wiki source;
it duplicates a 40K Ork klan name). The name stays (ruling 19, #12182).

**`SKZ` Skullsmasherz** moved here from `06_badlands` on manual audit (2026-09-03) — Total War's
orc tribe (TW: `wh_main_grn_skullsmasherz`), holding the Pale Sisters in Bretonnia's north-east from
Garban Hold, the canon orc warren (WFRP2 *Knights of the Grail* p79). No source names a warlord for
it; its ruler Ugrok Craktoof is INVENTED and kept by Chris (ruling 20, #12182). Reclassified as
Bretonnian geography (the border range itself, not Badlands territory beyond it), same
geography-not-culture filing principle as `MOR` above; `mountain_orc` culture id is a cross-file reference
to `common/cultures/greenskin.txt`.

**Athel Loren (#6373 phase B, 2026-10-01).** The wood-elf realms of Athel Loren — `ANM` Anmyr, `ARG`
Argwylon, `TLS` Talsyn, `TRG` Torgovann, `WYD` Wydrioth — and the `OKP` Oak of Prophecy glade are filed
here by the geography of their states (Athel Loren sits in Bretonnia's state file); the wood elves have
no region file of their own (see *Conventions*). All carry `wood_elf` and are
`unrecognized`/`principality`. Names approved by Chris (2026-10-01).

**Releasable realms (#12202).** Two realms a player can release, each `releasable` with a canon name and INVENTED arms and
adjective (Chris, 2026-12-04, question 1895 rows 1 and 3; `common/country_creation/03_bretonnia_releasables.txt`): `MCO` the
Marches of Couronne (Earl Adalbert's march, "not a dukedom, may eventually become one", *Knights of the Grail* pp29, 70)
and `CUI` Cuileux (the dukedom lost to the Orcs in 930, *Knights of the Grail* pp14-16). Released by the King or a duke,
either lands as a Dukedom. Glanborielle (`GLB`, code free, not taken) waits on Chris now that #12185 named its state.
Names that follow the owner: the Grave of Cuileux reads "Cuileux" under `CUI`, and a Scorpion Coast state "Bregonne"
under a Bretonnian owner (`wh_assign_bretonnia_state_names`).

**Errantry realms (#12696).** A realm the King founds from an Errantry War's spoils is a dynamic country
(`create_dynamic_country`, the engine's `D00`-`D99` slots, shared with revolutions and releases), not a tag of
this registry. It carries `wh_errantry_realm`, is named "Errantry Domain" with its overlord's name in front
(`common/dynamic_country_names/03_wh_bretonnia_dynamic_names.txt`) and is held as an Errantry Fief.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| BRE | `03_brettonia` | Bretonnia | formable | `bretonnian` | Couronne | the King unites the dukedoms (excl. Mousillon); crown holder only, after the One Kingdom journal (#12201) |
| COU | `03_brettonia` | Couronne | start | `bretonnian` | Couronne |  |
| LYO | `03_brettonia` | Lyonesse | start | `bretonnian` | Lyonesse |  |
| ART | `03_brettonia` | Artois | start | `bretonnian` | Artois |  |
| GIS | `03_brettonia` | Gisoreux | start | `bretonnian` | Gisoreux | spelling corrected from seed |
| MNF | `03_brettonia` | Montfort | start | `bretonnian` | Montfort |  |
| BAS | `03_brettonia` | Bastonne | start | `bretonnian` | Bastonne | birthplace of Gilles le Breton |
| AQU | `03_brettonia` | Aquitaine | start | `bretonnian` | Aquitaine |  |
| QUE | `03_brettonia` | Quenelles | start | `bretonnian` | Quenelles |  |
| CAR | `03_brettonia` | Carcassonne | start | `bretonnian` | Carcassonne |  |
| BRI | `03_brettonia` | Brionne | start | `bretonnian` | Brionne |  |
| BOR | `03_brettonia` | Bordeleaux | start | `bretonnian` | Bordeleaux |  |
| LAN | `03_brettonia` | L'Anguille | start | `bretonnian` | L'Anguille |  |
| PAR | `03_brettonia` | Parravon | start | `bretonnian` | Parravon |  |
| MCO | `03_brettonia` | Marches of Couronne | releasable | `bretonnian` | Marches of Couronne | `recognized`/`principality`; canon name, INVENTED realm, arms and adjective (#12202); release list `STATE_MARCHES_OF_COURONNE`, from Couronne; lands as a Dukedom |
| CUI | `03_brettonia` | Cuileux | releasable | `bretonnian` | Grave of Cuileux | `recognized`/`principality`; the dukedom lost in 930, canon name, INVENTED realm, arms and adjective (#12202); release list `STATE_GRAVE_OF_CUILEUX`, from Quenelles; lands as a Dukedom |
| MOU | `03_brettonia` | Mousillon | start | `mousillon` | Mousillon | the cursed dukedom, lawless under its petty lords until Mallobaude's coup (#12182, #13372); holds Castle Mousillon |
| MBG | `03_brettonia` | The Black Grail | start | `mousillon` | Mousillon | Mallobaude's rebel realm (#13361): owns nothing at the start and has no `country_history` entry; created only by `wh_mallobaude_rebels` on three Mousillon provinces when Mousillon refuses his claim, annexed back by Mousillon when the civil war ends. INVENTED realm; arms a yellow serpent on black (B6 p.13) |
| MOR | `03_brettonia` | Massif Orcal | start | `mountain_orc`, `goblin` | Massif Orcal | remnant Greenskin holdout, Bretonnian heartland; named by location, no tribe in canon (TW's Broken Axe is `BKA`; ruling 19, #12182) |
| SKZ | `03_brettonia` | Skullsmasherz | start | `mountain_orc` | Pale Sisters (Garban Hold) | TW tribe in the Pale Sisters; ruler Ugrok Craktoof INVENTED, kept (ruling 20, #12182) |
| ANM | `03_brettonia` | Anmyr | start | `wood_elf` | Anmyr | `principality`/`unrecognized`; realm of Athel Loren (#6373) |
| ARG | `03_brettonia` | Argwylon | start | `wood_elf` | Argwylon | `principality`/`unrecognized`; realm of Athel Loren (Durthu's, TW:W) (#6373) |
| TLS | `03_brettonia` | Talsyn | start | `wood_elf` | Talsyn | `principality`/`unrecognized`; realm of Athel Loren (Orion's, TW:W) (#6373) |
| TRG | `03_brettonia` | Torgovann | start | `wood_elf` | Torgovann | `principality`/`unrecognized`; realm of Athel Loren (#6373) |
| WYD | `03_brettonia` | Wydrioth | start | `wood_elf` | Wydrioth | `principality`/`unrecognized`; realm of Athel Loren (#6373) |
| OKP | `03_brettonia` | Oak of Prophecy | start | `wood_elf` | Oak of Prophecy | `principality`/`unrecognized`; wood-elf glade beyond Athel Loren's eaves (#6373) |
| ALN | `03_brettonia` | Athel Loren | formable | `wood_elf` | Waterfall Palace | `kingdom`/`unrecognized`; the five realms united; explicit 13-state list (not culture states: `wood_elf` is also homeland elsewhere) |

### 04 KARAZ ANKOR (dawi, dawi_grey, dawi_norse, dawi_ancestral, sylvanian_vampire, necrarch, goblin) — 29 tags; KAZ formable

10 active holds + Karak Angazbar (seed "Karak Azgaraz" corrected) + 7 ruined/fallen holds (all
sourced). **Ruined holds keep a dwarf tag even though they are occupied at game start** — they are
releasable "reclaim" realms (per Chris). Their current greenskin/Skaven occupiers are *separate* tags:
the greenskin occupiers (Red Eye Mountain, Black Crag, etc.) are added in 06 Badlands; Skaven have no
region yet (under-empire, a future epic). KAZ (the reunited Everlasting Realm) carries **all four**
dwarf cultures. (Approved 2026-08-30.)

**`dawi_badlands` renamed to `dawi_ancestral`** on manual audit (2026-09-03), reframed by age
rather than by which region they currently occupy. Per Dwarf founding-migration lore (Total
War/Fandom, consistent with tabletop): the Dawi founded their FIRST holds in the deep south (Karak
Zorn's kin — Karak Azul, Karak Eight Peaks, Karak Angazbar, Ekrund, Karak Drazh) and only
afterward pushed north into the World's Edge heartland (`dawi`, Karaz-a-Karak) where the High
King's throne and the greatest numbers ended up — then further north still, generations later, to
found the Norse holds (`dawi_norse`). So the real seniority order is `dawi_ancestral` (eldest) →
`dawi` (dominant but younger) → `dawi_norse` (youngest, most isolated). `dawi_ancestral`'s flavor
now centers on ancestor-pride and eldest-blood alongside its very real siege history, rather than
being defined by "the Badlands" — the hostile region its enemies, not its own people, gave the
name to. `dawi_grey` (Grey Mountains/Vaults, the trading holds) sits outside this age axis — a
lateral, not generational, distinction — and was left unchanged. See
`common/cultures/dwarven.txt` for the full writeup.

**All sixteen non-formable holds recognized** (manual audit, 2026-09-03) — every dwarf tag in this
region is now `country_type = recognized` (previously only KAZ and KAK were; every other hold was
`unrecognized`). KAZ's formation gate simplified back to a bare `is_country_type = recognized`,
matching EMP/BRE, now that the old mixed-type OR-pair workaround is no longer needed.

**#6373 additions (2026-10-01)** — tags painted on the start-ownership map. Four holds, all
`recognized`/`principality`: `KIZ` Karak Izor (the Copper Mountain), `KZF` Karak Ziflin (above Axe Bite
Pass), and the Norse dwarf holds `KOR` Kraka Ornsmotek and `KRV` Kraka Ravnsvake (filed here on the
`KRD` precedent although their states sit in Norsca's state file). **`VMP` is Heinrich Kemmler the
Lichemaster** (Chris, 2026-10-01) — a human necromancer turned lich, not a vampire; "Kemmler's Host" is
a disclosed name choice (canon names no realm for him), and `sylvanian_vampire` is a disclosed stand-in
culture (the only one with undead heritage and the `cult_of_nagash` religion; it does not describe a
non-vampire, non-Sylvanian following). `unrecognized`/`principality`, filed here by the geography of
Eastern Irranas. Plus the retired Skaven placeholders `XSH`–`XSL` (see *Conventions*; `SAA` and `SKB` replace some of them).
**`NGZ` Nagashizzar (#10215, Chris 2026-11-18)** holds Cripple Peak: Nagash's cult and undead garrison, `necrarch` as a disclosed stand-in culture, `unrecognized`/`principality`, theocracy, no ruler character (row below).

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| KAZ | `04_karaz_ankor` | Karaz Ankor | formable | `dawi`, `dawi_grey`, `dawi_norse`, `dawi_ancestral` | Karaz-a-Karak | the Everlasting Realm reunited (all dwarf cultures) |
| KAK | `04_karaz_ankor` | Karaz-a-Karak | start | `dawi` | Karaz-a-Karak | the High King's hold (Everpeak) |
| ZHU | `04_karaz_ankor` | Zhufbar | start | `dawi` | Zhufbar |  |
| KAD | `04_karaz_ankor` | Karak Kadrin | start | `dawi` | Karak Kadrin | Slayer Keep |
| AZL | `04_karaz_ankor` | Karak Azul | start | `dawi_ancestral` | Karak Azul | southern hold |
| KEP | `04_karaz_ankor` | Karak Eight Peaks | start | `dawi_ancestral` | Karak Eight Peaks | contested / reclamation |
| BVR | `04_karaz_ankor` | Barak Varr | start | `dawi` | Barak Varr | the sea-hold |
| KNO | `04_karaz_ankor` | Karak Norn | start | `dawi_grey` | Karak Norn | Grey Mountains |
| KHI | `04_karaz_ankor` | Karak Hirn | start | `dawi_grey` | Karak Hirn | Vaults / Grey Mountains |
| KRD | `04_karaz_ankor` | Kraka Drak | start | `dawi_norse` | Kraka Drak | Norse dwarf hold |
| KAG | `04_karaz_ankor` | Karak Angazbar | start | `dawi_ancestral` | Karak Angazbar | Black Mountains ("Irongate"); seed name corrected |
| KUN | `04_karaz_ankor` | Karak Ungor | start | `dawi` | Karak Ungor | ruined (occupier "Red Eye Mountain" is a separate 06 tag) |
| KVN | `04_karaz_ankor` | Karak Varn | start | `dawi` | Karak Varn | ruined, flooded (Skaven/Night Goblin occupier separate) |
| EKR | `04_karaz_ankor` | Ekrund | start | `dawi_ancestral` | Ekrund | ruined, Black Gulf mines (Orc occupier separate) |
| GUN | `04_karaz_ankor` | Mount Gunbad | start | `dawi` | Mount Gunbad | ruined, brightstone mines (Night Goblin occupier separate) |
| DRZ | `04_karaz_ankor` | Karak Drazh | start | `dawi_ancestral` | Karak Drazh / Black Crag (West Death Pass) | ruined -469 IC (Orc occupier "Black Crag" is a separate 06 tag) |
| KIZ | `04_karaz_ankor` | Karak Izor | start | `dawi` | Karak Izor | the Copper Mountain (#6373) |
| KZF | `04_karaz_ankor` | Karak Ziflin | start | `dawi_grey` | Karak Ziflin | Grey Mountains, above Axe Bite Pass (#6373) |
| KOR | `04_karaz_ankor` | Kraka Ornsmotek | start | `dawi_norse` | Kraka Ornsmotek | Norse dwarf hold; state in Norsca, filed here on the KRD precedent (#6373) |
| KRV | `04_karaz_ankor` | Kraka Ravnsvake | start | `dawi_norse` | Kraka Ravnsvake | Norse dwarf hold; state in Norsca, filed here on the KRD precedent (#6373) |
| VMP | `04_karaz_ankor` | Kemmler's Host | start | `sylvanian_vampire` | Eastern Irranas (non-canon) | Heinrich Kemmler the Lichemaster (human lich); `unrecognized`; name and culture are disclosed stand-ins (#6373) |
| LHX | `04_karaz_ankor` | Lahmian Exiles | start | `lahmian_vampire` | New Lahmia | Lahmian vampire exiles in STATE_NEW_LAHMIA; `unrecognized`; new tag distinct from `LAH` (Chris, 2026-10-03) |
| NGZ | `04_karaz_ankor` | Nagashizzar | start | `necrarch` | Cripple Peak (Nagashizzar) | Nagash's cult and undead garrison at Nagashizzar (#10215): the disciples of Nagash are the only living things in the fortress in the 2502 present (*Warhammer Armies: Undead* 4e, Undead Gazetteer pp. 6-10); Nagash slew Clan Rikek c. 100 IC (*Warhammer Armies: Skaven* 4e pp. 13-15, Timeline p. 22). Continuity conflict disclosed: the End Times (*Warhammer: Nagash*, 2014, pp. 122-123) has Nagash dead until 2524 IC; either way his cult holds it, so no ruler character. `necrarch` is a disclosed stand-in: W'soran's Necrarchs left in -1150 IC (*Vampire Counts* 8e p. 22) and it does not describe the human disciples or mindless undead; `principality`/`unrecognized`, `law_theocracy` |
| XSH | `04_karaz_ankor` | Skaven Clan F (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by nothing: held nothing (#10199); never reuse |
| SKB | `04_karaz_ankor` | Clan Skab | start | `skaven` | — (owns nothing at start; Kreutzhofen slice returned to WIS, 2026-11-09) | Skaven clan; hidden under Nuln (canon-firm); `principality`/`unrecognized` (#10199). Owns no land so no HQ port-travel error; entry in `dormant/` |
| XSI | `04_karaz_ankor` | Skaven Clan G (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by SKB (#10199); never reuse |
| SAA | `04_karaz_ankor` | Clan Skaar | start | `skaven` | Dark Maiden Pass (non-canon) | Skaven clan; Apuccini mine stronghold (canon-firm), Dark Maiden Pass inferred; holds the Apuccini slice too; `principality`/`unrecognized` (#10199) |
| XSJ | `04_karaz_ankor` | Skaven Clan H (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by SAA (#10199); never reuse |
| XSK | `04_karaz_ankor` | Skaven Clan I (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by SAA (#10199); never reuse |
| XSL | `04_karaz_ankor` | Skaven Clan J (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by nothing: unowned (Cripple Peak, Nagash) (#10199); Cripple Peak is NGZ since #10215; never reuse |
| VLG | `04_karaz_ankor` | Karak Vlag | start | `dawi` | Karak Vlag | ruined, far north, destroyed by Chaos |
| SLV | `04_karaz_ankor` | Mount Silverspear | start | `dawi` | Mount Silverspear | ruined mine, Silver Road |

### 05 SOUTHERN REALMS (tilean, estalian, sartosan, border_princer, gospodar, ungol, sylvanian_vampire, goblin, wood_elf) — 29 tags; TIL/EST/USR formables

8 Tilean city-states + 3 Estalian kingdoms + one Border Princes tag. Tilea/Estalia held at their
well-known city-states (approved as-is by Chris — the deep Tilean/Estalian/Border-Prince supply lever
left untaken). **Sartosa (`SRT`) gets its own bespoke `sartosan` culture** — a melting-pot Tilean-
pirate people modeled on vanilla's Maltese (culture authored by #3419; the Total War "vampire-pirate
Sartosa" is not tabletop canon, so Sartosa stays a human pirate haven). **One Border Princes tag
(`BPR`)** — its canonical decentralization is intended to be represented by a government/law variant, a
later `common/` authoring task (out of scope for this docs-only registry). TIL (united Tilea) carries
both `tilean` and `sartosan`. (Approved 2026-08-30.)

**`USR` United Southern Realms** added on manual audit (2026-09-04, Chris) — a third, region-wide
formable above TIL/EST, `empire` tier, `recognized`, carrying all four regional cultures
(`tilean`, `sartosan`, `estalian`, `border_princer`) so any of the region's peoples can lead the
unification. Same pass: BIL and MAG raised to `grand_principality`, CNT set to `principality`
(previously all three were `kingdom`, level with EST's own formable); BPR changed from
`decentralized`/`principality` to `recognized`/`kingdom`.

**Border Princes belt deepened — 11 named realms added** (2026-09-06, Chris) from
`sources/originals/old_world_z10.png`, which Chris approved as the name source for this
expansion — the registry's original single `BPR` tag deliberately left the Border-Prince
supply lever untaken, and this takes it. Each individually-shielded realm on that map is a
startable principality. Cultures are matched to heraldry, not forced uniform: eight ordinary
Border Princes carry `border_princer` (`recognized`/`principality` — a step below BPR's
belt-wide `kingdom`); `UVE` Uvetovsk carries the Kislevite `gospodar`/`ungol` (white-bear
heraldry, the canonical Kislevite-founded border state); `HKN` Harkon and `PON` Pontenne carry
`sylvanian_vampire` (`unrecognized`, parallel to `VSY` — blood-chalice heraldry). The three
outlier cultures are cross-file references (to `kislevite_humans.txt` and `vampire.txt`), the
same geography-not-culture filing `MOR`/`SKZ` use. No new formable — these are start fragments
under the existing `USR`/`TIL` unifiers.

**Donalba (`DON`) added** (2026-09-06, Chris) — an eighth `tilean`-culture city-state, read off the
same z10 map on a follow-up pass over the Tilean roster: the eastern Tilean frontier city on the
Lissa Road below Aegis Castle (gold-sun-on-purple arms). It was the only shielded Tilean realm the
map showed that wasn't already tagged — the map's other Tilean shields all matched existing tags
(the green Trantine-Hills shield is Trantio's own arms, `TRA`, not a separate realm). Its purple
color is deliberately off the Tilean ochre/terracotta/sea-green family, matching its own heraldry
(as `SRT` is off-palette). Two kite shields on the Black Peninsula (near Tor Anrok
and Monte Castello) were left untagged — High Elf colonies (Chris, 2026-09-06), not Tilean
city-states. The #8444 colonies pass (region 17) tagged only the six outposts that are drawn as
their own states; these two stay **deferred**, because they sit inside states other tags own
(`STATE_MYRMIDIA_S_COAST`, `GDO`; `STATE_MONTE_CASTELLO`, `DON`) and a tag for them would need a
border change.

**`MGL` Miramar Glade** (#6373 phase B, 2026-10-01) — a wood-elf glade in the Miramar Hills, filed
here by the geography of its state; the name is provisional (Chris will redo it). See the wood-elves
convention.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| USR | `05_southern_realms` | United Southern Realms | formable | `tilean`, `sartosan`, `estalian`, `border_princer` | — | region-wide unification above TIL/EST |
| TIL | `05_southern_realms` | Tilea | formable | `tilean`, `sartosan` | Miragliano | the city-states unite (incl. Sartosa) |
| MIR | `05_southern_realms` | Miragliano | start | `tilean` | Miragliano |  |
| LUC | `05_southern_realms` | Luccini | start | `tilean` | Luccini |  |
| REM | `05_southern_realms` | Remas | start | `tilean` | Remas |  |
| TOB | `05_southern_realms` | Tobaro | start | `tilean` | Tobaro |  |
| TRA | `05_southern_realms` | Trantio | start | `tilean` | Trantio |  |
| PAV | `05_southern_realms` | Pavona | start | `tilean` | Pavona |  |
| VER | `05_southern_realms` | Verezzo | start | `tilean` | Verezzo |  |
| DON | `05_southern_realms` | Donalba | start | `tilean` | Donalba | Tilean frontier city-state on the Lissa Road, below Aegis Castle (z10 map) |
| SRT | `05_southern_realms` | Sartosa | start | `sartosan` | Sartosa | pirate haven; melting-pot culture |
| EST | `05_southern_realms` | Estalia | formable | `estalian` | Magritta | the kingdoms unite |
| BIL | `05_southern_realms` | Bilbali | start | `estalian` | Bilbali |  |
| MAG | `05_southern_realms` | Magritta | start | `estalian` | Magritta |  |
| CNT | `05_southern_realms` | Cantonia | start | `estalian` | Western Estalian Coast (non-canon) | minor Estalian kingdom |
| BPR | `05_southern_realms` | Border Princes | start | `border_princer` | Kharnos Forest (non-canon) | loose principalities; decentralization → a later law/government-type variant |
| ORT | `05_southern_realms` | Ortegeta | start | `border_princer` | Ortegeta | castled realm above Ghoulstone Keep (z10 map) |
| GAS | `05_southern_realms` | Gastonne | start | `border_princer` | Gastonne | griffon-banner realm on the Tara Dante |
| GDO | `05_southern_realms` | Gordorno | start | `border_princer` | Gordorno (Aquilena, AQL-held) | fleur-de-lis realm by the Citadel of Gazul |
| MON | `05_southern_realms` | Monteaux | start | `border_princer` | Monteaux (Gastonne, GAS-held) | towered realm on the Black Gulf coast |
| AQL | `05_southern_realms` | Aquilena | start | `border_princer` | Aquilena | serpent realm on the River Orco |
| DUN | `05_southern_realms` | Dunkelmund | start | `border_princer` | Dunkelmund (Varenka Hills, BVR-held) | double-eagle realm near High Spear |
| ESS | `05_southern_realms` | Esselhafen | start | `border_princer` | Esselhafen | chevron-banner realm on the River Stecnek |
| RAA | `05_southern_realms` | Raachwald | start | `border_princer` | Raachwald | serpent-and-diamond realm by Reavers Keep |
| UVE | `05_southern_realms` | Uvetovsk | start | `gospodar` | Uvetovsk | Kislevite-founded bear realm, Old Silk Road; cross-file culture ref; `ungol` dropped and a 5% Gospodar minority added (#12093, Chris 2026-12-01) |
| HKN | `05_southern_realms` | Harkon | start | `sylvanian_vampire` | — (Harkon has no hub; owns nothing) | `unrecognized`; undead chalice realm, Forest of Gloom; cross-file culture ref |
| PON | `05_southern_realms` | Pontenne | start | `sylvanian_vampire` | — (Pontenne has no hub; owns nothing) | `unrecognized`; undead chalice realm by the Chateau de Morsuil; cross-file culture ref |
| SRY | `05_southern_realms` | Clan Skryre | start | `skaven` | Blighted Marshes | Skaven clan; Skryre holds Skavenblight in the model (canon-firm presence; sole ownership is the adaptation); C1 capital; `principality`/`unrecognized` (#10199) |
| XSG | `05_southern_realms` | Skaven Clan E (placeholder) | reserved | `skaven` | — | retired Skaven placeholder, superseded by SRY (#10199); never reuse |
| MGL | `05_southern_realms` | Miramar Glade | start | `wood_elf` | — (owns nothing at start; Nuja slice returned to CNT, Chris 2026-12-15) | `principality`/`unrecognized`; wood-elf glade, Miramar Hills; name provisional, Chris to redo (#6373). Owns nothing at start; entry in `dormant/` |

### 06 BADLANDS (orc, goblin) — 11 tags; no formable

Greenskin tribes/strongholds of the Badlands / World's Edge. **Chris approved Total War: Warhammer as a
name source for this region** (in addition to tabletop), so names blend both. Deduplicated so no polity
is double-tagged by tribe *and* stronghold (Red Fangs = Black Crag; Ironclaw = Iron Rock; Crooked Moon =
Karak Eight Peaks; Grimgor's Red Eye = ex-Karak Ungor). **No WAAAGH! formable** (Chris dropped it).
Savage Orcs are handled in 09 Southlands (their canon heartland) with a new `savage_orc` culture — see
that region. (Approved 2026-08-30.)

**`common/country_definitions/` files are organized by geography, not by culture (Chris,
2026-09-03):** a tag's script entry lives in the file for the region it's physically located in,
even if its culture is defined elsewhere. Two Greenskin tags physically on/inside Bretonnia are
defined in `03_brettonia.txt` instead of here — Massif Orcal (`MOR`, the Bretonnian *heartland*
above the Forest of Chalons) from the start, and Skullsmasherz (`SKZ`, the Pale Sisters in
Bretonnia's north-east) moved there on a later manual audit the same day, once Chris confirmed
the border range itself reads as Bretonnian rather than Badlands geography — see that region's
entry for both tags' full writeup. Both still use `mountain_orc`/`goblin` culture ids from
`common/cultures/greenskin.txt` (a cross-file culture reference; those are the mod's only
Greenskin cultures).

**Naming convention (Chris, 2026-09-03):** tribal societies — Norsca, Greenskins (this region and
Bretonnia's `MOR`/`SKZ`), Ogre Kingdoms — are named by tribe, not by location/stronghold; Skaven
(no region yet) will likewise be named by clan, not location, once authored. Audited against this
on 2026-09-03: Norsca and Ogre Kingdoms were already fully tribe-named; this region's own roster
was already tribe-named (`MOR`, the one location-named exception, lives in Bretonnia's file
instead).

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| RED | `06_badlands` | Red Eye | start | `mountain_orc` | Red Eye | Grimgor Ironhide's 'Ardboyz; ex-Karak Ungor |
| CRM | `06_badlands` | Crooked Moon | start | `goblin` | Karak Eight Peaks | Skarsnik's Night Goblins; Karak Eight Peaks |
| BKA | `06_badlands` | Broken Axe | start | `goblin` | Misty Mountain (Sour Crags) | Grom the Paunch (Goblin); Misty Mountain |
| RFG | `06_badlands` | Red Fangs | start | `mountain_orc` | Black Crag | Gorfang Rotgut; holds Black Crag (ex-Karak Drazh) |
| ICL | `06_badlands` | Ironclaw | start | `mountain_orc` | Iron Rock | Gorbad Ironclaw; holds Iron Rock (N. Badlands) |
| BSB | `06_badlands` | Bloody Sunz | start | `mountain_orc` | Blightwater (non-canon) | Grumlok & Gazbag; Badlands orc tribe |
| BNR | `06_badlands` | Bonerattlaz | start | `mountain_orc` | Northern World's Edge (non-canon) | Azhag the Slaughterer; N. World's Edge |
| BTO | `06_badlands` | Broken Tooth | start | `mountain_orc` | The Cauldron (non-canon) | absorbed by Gorbad's Ironclaws before 1707 IC, and Gorbad built the Iron Rock (Wikipedia summary of the O&G army books); no source places the tribe in 2502; disclosed revival, owner under review in #9038; ruler "Crusher Zogoth" unsourced |
| BRN | `06_badlands` | Broken Nose | start | `goblin` | Novalone Pass (non-canon) | Goblin tribe of the Vaults |
| BLV | `06_badlands` | Black Venom | start | `goblin` | — (owns nothing at start; West Middenland slice returned to MID, #12132) | Forest Goblin tribe, S. of Black Fire Pass. Owns nothing at start; dormant (Chris, 2026-12-03: until under-cities and warbands can be represented), entry in `dormant/` |
| RDV | `06_badlands` | Redvenom | start | `goblin` | Marshes of Madness (non-canon) | Snagla Grobspit's Forest Goblins |
| STR | `06_badlands` | Strigoi Remnants | start | `sylvanian_vampire` | Old Strygos | Strigoi remnant in STATE_OLD_STRYGOS; `unrecognized`; culture is a disclosed stand-in, no Strigoi culture authored (Chris, 2026-10-03) |

**Density reserve (not yet allocated — add later if Chris wants a denser Badlands).** Confirmed TW:W
Greenskins faction names, race/location wiki-unstated (would be representative orc/goblin tribes):
Bloody Spearz · Scabby Eye · Necksnappers · Deff Grindaz · Drippin Fangs · Dimmed Sunz · Moon Howlerz ·
Da Mad Howlerz · Creeping Death · Red Cloud · Blue Vipers · Teef Snatchaz · Da Cage Breakaz · Broken
Chainz (14 available). "Dark Land Orcs" belongs to 10 Dark Lands; Karak Varn's Skaven occupiers await a
future under-empire epic (no region yet).

### 07 NEHEKHARA (nehekharan, lahmian_vampire) — 11 tags; NEH formable

The tomb-cities of the Tomb Kings. **Lahmia (`LAH`) carries a bespoke `lahmian_vampire` culture** —
Neferata's bloodline, the cradle of vampires (culture authored by #3419). All other cities are
`nehekharan` (the ancient Tomb Kings civilization). NEH (Settra reunites the Land of the Dead) is
`nehekharan` only — the Lahmian vampires are Settra's enemies, not part of his realm. **Nagashizzar is
`NGZ`**, filed in `04_karaz_ankor` by the geography of Cripple Peak (#10215; it was first reserved for a Skaven
clan, but Nagash destroyed the Skaven there c. 100 IC). (Approved 2026-08-30; revised 2026-11-18.)

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| NEH | `07_nehekhara` | Nehekhara | formable | `nehekharan` | Khemri | Settra reunites the Land of the Dead |
| KHM | `07_nehekhara` | Khemri | start | `nehekharan` | Khemri | Settra's city (the capital) |
| ZND | `07_nehekhara` | Zandri | start | `nehekharan` | Zandri |  |
| NUM | `07_nehekhara` | Numas | start | `nehekharan` | Numas |  |
| LAH | `07_nehekhara` | Lahmia | start | `lahmian_vampire` | Lahmia | cradle of vampires (Neferata) |
| LYB | `07_nehekhara` | Lybaras | start | `nehekharan` | Lybaras | Queen Khalida |
| RAS | `07_nehekhara` | Rasetra | start | `nehekharan` | Rasetra |  |
| MAH | `07_nehekhara` | Mahrak | start | `nehekharan` | Mahrak | City of the Dead |
| QUA | `07_nehekhara` | Quatar | start | `nehekharan` | Quatar | City of the Springs of the Dead |
| BHA | `07_nehekhara` | Bhagar | start | `nehekharan` | Bhagar | the Dune-Sea oasis |
| KAS | `07_nehekhara` | Ka-Sabar | start | `nehekharan` | Ka-Sabar | City of Bronze |

### 10 DARK LANDS (dawi_zharr, hobgoblin, orc) — 7 tags; ZHA + KHN formables

The Chaos Dwarfs (Dawi Zharr) and their hobgoblin vassals. Canon-thin beyond Zharr-Naggrund; held at 6
(Chris approved as-is). Two formables — Chaos Dwarfs and hobgoblins are distinct peoples with separate
unifiers. (Approved 2026-08-30. Closes the Old World tranche.) **`DLO` Dark Land Orcs** (a TW:W
Greenskins faction, reserved here at approval) was added by #6373 (2026-10-01) once the painted
start map gave it states: `mountain_orc` culture, `unrecognized`/`principality`.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| ZHA | `10_dark_lands` | Dawi Zharr Empire | formable | `dawi_zharr` | Zharr-Naggrund | the Chaos Dwarf empire |
| MZN | `10_dark_lands` | Mingol Zharr-Naggrund | start | `dawi_zharr` | Zharr-Naggrund | the Tower of Zharr (capital) |
| GOR | `10_dark_lands` | Gorgoth | start | `dawi_zharr` | Gorgoth | Chaos Dwarf hold |
| UZK | `10_dark_lands` | Uzkulak | start | `dawi_zharr` | Uzkulak | Port of Zharr |
| KHN | `10_dark_lands` | Great Khanate | formable | `hobgoblin` | — | Hobgobla-Khan unites the hobgoblins |
| HGK | `10_dark_lands` | Hobgobla-Khan | start | `hobgoblin` | — | the great hobgoblin realm |
| DLO | `10_dark_lands` | Dark Land Orcs | start | `mountain_orc` | Causeway of Zharr (non-canon) | greenskin tribes of the Dark Lands; TW:W faction (#6373) |

### 08 ARABY (PLACEHOLDER + bretonnian crusaders) — 10 tags; ARB formable

Arabyan city-states (culture `PLACEHOLDER` until a future epic) + two **Bretonnian crusader** holdings
from the Great Crusade Against Araby (both `bretonnian`, sourced tabletop canon). Both crusader colonies
historically *fell* (Fyrus to an Arabyan uprising; Antoch, reserved and unsourced, is not a 2502 polity), so they are reclaim /
crusader-revival starts. Fyrus itself is kept as a releasable **Arabyan** tag; the Knights of Origo
(the order that once held it) are a separate Bretonnian tag. (Approved 2026-08-30.)

Culture update (#8473): the Arabyan culture now exists as `arabyan`; the tag rows below stay `PLACEHOLDER` and are retargeted when the tags are authored.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| ARB | `08_araby` | Sultanate of Araby | formable | `PLACEHOLDER` | Al-Haikk | the sultanates unite |
| AHK | `08_araby` | Al-Haikk | start | `PLACEHOLDER` | Al-Haikk | the Golden City (Jaffar's capital) |
| COP | `08_araby` | Copher | start | `PLACEHOLDER` | Copher | spice-port; crusader landing site |
| LSK | `08_araby` | Lashiek | start | `PLACEHOLDER` | Lashiek | City of Corsairs; besieged in the Crusades |
| MTK | `08_araby` | Martek | start | `PLACEHOLDER` | Martek | desert city |
| BEL | `08_araby` | Bel-Aliad | start | `PLACEHOLDER` | Bel-Aliad | ruined "City of Dust" (revive/ruin start) |
| ELK | `08_araby` | El-Kalabad | start | `PLACEHOLDER` | El-Kalabad | desert city |
| FYR | `08_araby` | Fyrus | start | `PLACEHOLDER` | Fyrus | Arabyan island (releasable; once held by the Knights of Origo) |
| ORG | `08_araby` | Knights of Origo | start | `bretonnian` | Fyrus | Bretonnian crusader order (Holy Order of Saint Origo) |
| ANT | `08_araby` | Antoch | reserved | `bretonnian` | Antoch | no source found for Antoch (searched 2026-10-23); "Crusader City" and "razed by Lizardmen" unverified; no 2502 polity |

### 09 SOUTHLANDS (PLACEHOLDER + savage_orc) — 8 tags; no formable

The Southlands are canon-thin for *human/native* realms (Zlatlan is the one named Lizardmen temple-city
here; the western coast has only unnamed Arabyan colonies). The real supply is the **Savage Orcs**,
whose canon heartland is the Southlands jungles — they get the new `savage_orc` culture (**pending
#3404**). No "Southlands" reserve formable (Chris — too vague to be worth one right now). The bulk of
Lizardmen live in Lustria (19). (Approved 2026-08-30.)

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| ZLA | `09_southlands` | Zlatlan | start | `PLACEHOLDER` | Zlatlan | Lizardmen temple-city (Southlands) |
| TPK | `09_southlands` | Top-knotz | start | `savage_orc` | — | Savage Orcs, Black Gulf coast — **culture pending #3404** |
| BHZ | `09_southlands` | Bloody Handz | start | `savage_orc` | — | Wurrzag da Great Green Prophet (Dragonback foothills) |
| BCB | `09_southlands` | Boneclubs | start | `savage_orc` | — | Savage Orc jungle tribe |
| SNK | `09_southlands` | Snakeskinz | start | `savage_orc` | — | Savage Orc jungle tribe (Boneclubs' rivals) |
| HHZ | `09_southlands` | Headhuntaz | start | `savage_orc` | — | nomadic Savage Orcs |
| WWG | `09_southlands` | Waaagh-Waaagh | start | `savage_orc` | — | "the greatest" Savage Orc tribe, Southlands |
| WSK | `09_southlands` | White Skullz | start | `savage_orc` | — | Savage Orcs who raid Araby |

### 11 OGRE KINGDOMS (ogre) — 12 tags; no formable

Ogre tribes of the Mountains of Mourn. Names blend tabletop + Total War: Warhammer (Chris approved TW as
a source here, as with the greenskins). **No formable** (Chris dropped OGR). Ogres are semi-nomadic with
**no named capital** in canon (the Great Maw crater is the spiritual center) — placeholder capitals stay
blank. (Approved 2026-08-30.)

**#6373 phase B (2026-10-01):** every row now carries the `ogre` culture (#6379). `IRN`, `MAW`, `EYB`
and `THG` own states on the painted start map and are defined in `11_ogre_kingdoms`
(`unrecognized`/`principality`). They deliberately follow this region column, not the geography of
their states (IRN's sits in Karaz Ankor's state file, the other three in the Dark Lands'), as `KRD`
and the Norse dwarf holds do in `04_karaz_ankor`. The other eight rows stay loc-only until given
states.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| GGT | `11_ogre_kingdoms` | Goldtooth | start | `ogre` | — | Greasus Goldtooth (Overtyrant) |
| IRN | `11_ogre_kingdoms` | Ironskin | start | `ogre` | — | Ghark Ironskin |
| GLG | `11_ogre_kingdoms` | Golgfag's Maneaters | start | `ogre` | — | Golgfag Maneater (mercenaries) |
| MAW | `11_ogre_kingdoms` | Disciples of the Maw | start | `ogre` | — | Skrag the Slaughterer |
| BGZ | `11_ogre_kingdoms` | Blood Guzzlers | start | `ogre` | — | Bul Mallet-hands; Vale of Webs |
| EYB | `11_ogre_kingdoms` | Eyebiter | start | `ogre` | — | Malron Eyebiter |
| RSK | `11_ogre_kingdoms` | Rock Skulls | start | `ogre` | — | break boulders with their heads |
| CXC | `11_ogre_kingdoms` | Crossed Clubs | start | `ogre` | — | roaming braggart Maneaters |
| AGF | `11_ogre_kingdoms` | Angry Fist | start | `ogre` | — | most "advanced" tribe; assailed Karak Azorn |
| THG | `11_ogre_kingdoms` | Thunderguts | start | `ogre` | — | named tribe |
| FSM | `11_ogre_kingdoms` | Feastmaster | start | `ogre` | — | TW:W minor faction |
| SOM | `11_ogre_kingdoms` | Sons of the Mountain | start | `ogre` | — | TW:W minor faction |

**Density reserve (not yet allocated).** Confirmed TW:W Ogre Kingdoms faction names for a denser roster:
Bloodmaw · Fleshgreeders · Fulg · Lazarghs · Loose Tooth · Mountaineaters · Ogre Rebels · Sabreskin ·
Treehammers · Flamegullets · Sharktooth · Stoneshatter · The Famished · Rock Clubs (14 available).

### 12 EASTERN STEPPES (PLACEHOLDER) — 4 tags; no formable

The Chaos marauder confederations of the far eastern steppes (north/east of the Worlds Edge). Held at
the 4 confederations (Chris) — the many named Hung/Kurgan sub-tribes (Yin, Chi-An, Mung, Aghols…) are
generic marauder flavor and left as a reserve. **No formable** (no canon united-steppes polity). Their
loose confederation status is intended to be represented by a government/law variant (as with the
Border Princes) — a later `common/` authoring task, out of scope here. (Approved 2026-08-30.)

Culture update (#8468): the marauder culture now exists as `kurgan` (covering Kurgan, Hung, Kul, Tong and the Wastes); the tag rows below stay `PLACEHOLDER` and are retargeted when the tags are authored.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| KUR | `12_eastern_steppes` | Kurgan | start | `PLACEHOLDER` | — | Chaos marauder confederation; decentralization → a later law/government-type variant |
| HUN | `12_eastern_steppes` | Hung | start | `PLACEHOLDER` | — | eastern Chaos marauder confederation |
| KUL | `12_eastern_steppes` | Kul | start | `PLACEHOLDER` | — | Kul tribe of the Kurgan steppes (Old World Almanack – The Marauder Tribes, warhammer-community.com, 2025-11-18); not Asavar Kul's host, which was destroyed at Kislev in 2302 IC |
| TON | `12_eastern_steppes` | Tong | start | `PLACEHOLDER` | — | steppe tribe |

### 13 CATHAY (PLACEHOLDER) — 11 tags; CTH formable

Grand Cathay, sourced from Total War: Warhammer 3 / Warhammer: The Old World (2023+) — old tabletop had
no named Cathayan provinces (Chris approved the newer canon layer). The five Dragon-regent provinces +
the Imperial core are the divided starts; **CTH** (note: not `CAT`) is the reunified-empire formable.
Non-canon names dropped (Xicoatl = a Lizardmen site; "Turtle City" = the Turtle Gate; Longshan/Baxil/
Bei-Sang = unsourced). All PLACEHOLDER culture. (Approved 2026-08-30.)

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| CTH | `13_cathay` | Grand Cathay | formable | `PLACEHOLDER` | Wei-jin | the Celestial Empire reunified under the Dragon Emperor |
| WEI | `13_cathay` | Imperial Provinces (Wei-jin) | start | `PLACEHOLDER` | Wei-jin | the Dragon Emperor & Moon Empress; the Celestial City |
| NGA | `13_cathay` | Northern Provinces (Nan-Gau) | start | `PLACEHOLDER` | Nan-Gau | Miao Ying the Storm-Dragon; commands the Great Bastion |
| SHY | `13_cathay` | Western Provinces (Shang-Yang) | start | `PLACEHOLDER` | Shang-Yang | Zhao Ming the Iron-Dragon; Ivory Road |
| SHW | `13_cathay` | Central Provinces (Shang Wu) | start | `PLACEHOLDER` | Shang Wu | Yuan Bo the Jade-Dragon; Administrator of the Realm |
| FUC | `13_cathay` | Eastern Provinces (Fu-Chow) | start | `PLACEHOLDER` | Fu-Chow | Yin-Yin the Sea-Dragon; greatest port |
| FUH | `13_cathay` | Southern Provinces (Fu-Hung) | start | `PLACEHOLDER` | Fu-Hung | Li Dao the Fire-Dragon; "the Chanting City" |
| GBS | `13_cathay` | The Great Bastion | start | `PLACEHOLDER` | — | the Great Wall garrison (Dragon/Snake/Turtle Gates) |
| MKY | `13_cathay` | Mountains of Heaven | start | `PLACEHOLDER` | — | the Monkey King (autonomous usurper) |
| SKT | `13_cathay` | The Sky-Titans | start | `PLACEHOLDER` | — | ancient allied giants gifted gunpowder |
| DGF | `13_cathay` | The Grand Dragon Fleet | start | `PLACEHOLDER` | Fu-Chow | Cathay's imperial navy (the Jade Fleet) |

> **Regions 14 Ind, 15 Khuresh, 16 Nippon — DEFERRED (0 tags).** Ind and Khuresh have no named realms in
> either tabletop or Total War; Nippon has only medium-confidence secondary-source names. All three are
> left for a future epic rather than padded with invented or low-confidence tags. (Chris, 2026-08-30.)

### 17 ULTHUAN (high_elf) — 17 tags; ULT formable

The Ten Kingdoms of Ulthuan — confirmed complete canon (high confidence). ULT is the Phoenix King
reuniting them. Nagarythe is kept as a normal High Elf kingdom (Shadow Warriors era, post-Sundering).
(Approved 2026-08-30.) Every row carries `high_elf` (Asur), authored in #8463.

**High Elf colonies** (#8444, Chris 2026-10-18) — six outposts named on
`sources/originals/High_Elf_Outposts.JPG` (Chris's source; `mapgen/SOURCES.md`), one tag per outpost,
each drawn as its own state(s). Filed here, not by the geography of their states (09 Southlands,
15 Khuresh, 19 Lustria), under the own-region exception (`.claude/rules/peoples.md`). All are
`colonial`/`principality`, Lothern's colonies at start. The map's "Tower of Stars" is the
`STATE_TOWER_OF_THE_STARS` outpost. Not tagged: the Tower of the Sun (its island is out-of-scope
placeholder land) and the two Black Peninsula outposts (see 05 Southern Realms).

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| ULT | `17_ulthuan` | Ulthuan | formable | `high_elf` | Lothern | the Phoenix King's realm united |
| LOT | `17_ulthuan` | Eataine | start | `high_elf` | Lothern | realm of the Sea Lords; the capital |
| CAL | `17_ulthuan` | Caledor | start | `high_elf` | Tor Caled | dragon princes |
| SAP | `17_ulthuan` | Saphery | start | `high_elf` | Saphery | land of mages |
| NGY | `17_ulthuan` | Nagarythe | start | `high_elf` | — | the Shadowlands (Shadow Warriors) |
| TIR | `17_ulthuan` | Tiranoc | start | `high_elf` | Tor Anroc | the drowned kingdom / charioteers |
| CHR | `17_ulthuan` | Chrace | start | `high_elf` | Tor Achare | home of the White Lions |
| AVL | `17_ulthuan` | Avelorn | start | `high_elf` | — | the Everqueen's realm |
| YVR | `17_ulthuan` | Yvresse | start | `high_elf` | Tor Yvresse | the misty realm |
| ELL | `17_ulthuan` | Ellyrion | start | `high_elf` | Tor Elyr | horse-country |
| COT | `17_ulthuan` | Cothique | start | `high_elf` | — | eastern coastal realm |
| CDU | `17_ulthuan` | Citadel of Dusk | start | `colonial_high_elf`, `high_elf` | Citadel of Dusk | `principality`/`colonial`; High Elf outpost off southern Lustria, Lothern's colony; named on `High_Elf_Outposts.JPG` (#8444) |
| FDW | `17_ulthuan` | Fortress of Dawn | start | `colonial_high_elf`, `high_elf` | Fortress of Dawn | `principality`/`colonial`; High Elf outpost off the southern Southlands, Lothern's colony; named on `High_Elf_Outposts.JPG` (#8444) |
| TEL | `17_ulthuan` | Tor Elasor | start | `colonial_high_elf`, `high_elf` | Tor Elasor | `principality`/`colonial`; High Elf outpost in the southern ocean east of the Southlands, Lothern's colony; named on `High_Elf_Outposts.JPG` (#8444) |
| TOS | `17_ulthuan` | Tower of the Stars | start | `colonial_high_elf`, `high_elf` | Tower of the Stars | `principality`/`colonial`; High Elf outpost and its archipelago east of the Southlands, Lothern's colony; named on `High_Elf_Outposts.JPG` ("Tower of Stars", #8444) |
| GCL | `17_ulthuan` | Gates of Calith | start | `colonial_high_elf`, `high_elf` | Gates of Calith | `principality`/`colonial`; High Elf outpost on the southern cape of Khuresh, Lothern's colony; named on `High_Elf_Outposts.JPG` (#8444) |
| TEH | `17_ulthuan` | Tor Elithis | start | `colonial_high_elf`, `high_elf` | Tor Elithis | `principality`/`colonial`; High Elf outpost on the Lost Isles of Elithis, Lothern's colony; named on `High_Elf_Outposts.JPG` (#8444) |

### 18 NAGGAROTH (Dark Elves, PLACEHOLDER) — 7 tags; NAG formable

The six Black Cities of Naggaroth + NAG formable (Malekith unites Naggaroth under the Witch King). All
PLACEHOLDER culture (Dark Elf cultures are a future epic). **Open question — Athel Toralien & elven
colonies:** Athel Toralien was dropped here; it and the other Sundering-era/Old-World elf colonies stay
deferred, as do all Dark Elf colonies. The High Elf colonies pass (#8444) tagged only the six drawn
outposts, filed under 17 Ulthuan (`CDU`, `FDW`, `TEL`, `TOS`, `GCL`, `TEH`); the Tower of the Sun,
Tor Anrok and Monte Castello stay untagged. (Approved 2026-08-30.)

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| NAG | `18_naggaroth` | Naggaroth | formable | `PLACEHOLDER` | Naggarond | the Witch King's realm united |
| NGD | `18_naggaroth` | Naggarond | start | `PLACEHOLDER` | Naggarond | the Tower of Cold (Malekith's capital) |
| HAR | `18_naggaroth` | Har Ganeth | start | `PLACEHOLDER` | Har Ganeth | City of Executioners (cult of Khaine) |
| GHR | `18_naggaroth` | Ghrond | start | `PLACEHOLDER` | Ghrond | the North Tower (Morathi's Dark Convent) |
| CLK | `18_naggaroth` | Clar Karond | start | `PLACEHOLDER` | Clar Karond | Tower of Doom (Black Ark shipyards) |
| KKR | `18_naggaroth` | Karond Kar | start | `PLACEHOLDER` | Karond Kar | Slaver's Gate / Tower of Despair |
| HGF | `18_naggaroth` | Hag Graef | start | `PLACEHOLDER` | Hag Graef | the Dark Crag (second city) |

### 19 LUSTRIA (Lizardmen, PLACEHOLDER + norscan, dawi_sotek, bregonnais) — 32 tags; LUS formable

The temple-cities of the Lizardmen, at max density (Chris approved TW:W as a name source, as with the
greenskins/Cathay). LUS is the Slann reuniting the Old Ones' dominion. All Lizardmen rows are
**Lustrian** — Southlands Lizardmen (Zlatlan; the TW factions Kroq-Gar/Tiktaq'to) are excluded from
this file per Chris and live in 09 Southlands. Sourced corrections: "Spektotl"→Spektazuma; "Zaqua"
unverified (dropped); Tlanxla and "Tlanxa" are one city (TLN), Tlax is separate (TLA). Sentinels of
Xeti and 8 lower-detail cities held as reserve. All Lizardmen rows PLACEHOLDER culture. (Approved
2026-08-30.)

**`SKG` Skeggi** added on a lore-audit pass (2026-09-04, Chris) — the Norscan colony in Lustria
founded 888 IC by Losteriksson, son of the Bjornling explorer Erik the Lost (WFRP4e *Sea of Claws* p.59), who named it for his daughter, the first child
born there (White Dwarf 309, "The Norse of Lustria"). Unlike the Lizardmen rows, it takes the real
`norscan` culture (already authored, #3404) rather than `PLACEHOLDER` — the same precedent as 08
Araby's Bretonnian crusader tags (`ORG`/`ANT`) carrying a real culture inside an otherwise-placeholder
region. `principality` tier, `unrecognized` type (a colony, not a recognized Lustrian power) —
matches the tier/type given to Norsca's own new lesser-tribe tags the same pass (Chris, 2026-09-04).

**Start roster at 2502 (#10177, accepted by Chris 2026-11-04; Lexicanum research pass 2026-11-05).** Rows now cite
Lexicanum pages and the books they name (5e, 6e, 8e Lizardmen books, WFRP *Lustria*, WD 306/309, Town Cryer 15);
Lexicanum is a secondary source, so a claim is "read there", not "checked in the book". **Corrections from that
pass:** Hexoatl is the far-north city on the Isthmus of Pahuax, Pahuax lies south of it and Skeggi is near it, so
the first draft's south-east siting was wrong; Chaqua is plague-ruined and moves from living to dormant; Chupayotl
is a drowned city and moves from dormant to reserved; Xhotl is the City of *Destiny* and its Kroq-Gar note is
sourced after all; "Eternal City" (Oyxl) is a 5e epithet, not TW; the Vampire Coast has existed since 876 IC and
the Amazons live on an island off Tlaxtlan; Nuevo Luccini (Tilean) and Santa Magritta (Estalian) are named
settlements, only the Bretonnian colony is `invented`. **Living Lizardmen starts:** `HEX` (regional power, about 6
states), `ITZ`, `XLA`, `TLX`, `PAH`, plus `SKG`. **Dormant** (code has a `dormant/` entry, releasable): `XAH`,
`QTZ`, `CHQ`, `HUA`, `OYX`, `XHO`, `AXL`, `SPZ`, `TLA`; kind stays `start` as for the fallen Dwarf holds. `HUA`
and `AXL` have sources that say they were refounded: Chris to decide whether they stand. **Reserved** (code frozen,
no polity): `TLN`, `KON`, `CHU`; their `dormant/19_lustria.json` entries are removed by the definitions child
(#10181), not here. **New presences:** Clan Pestilens `PST` (Chris: definite; canon has them expelled about 100
IC and a 2489 IC return beaten, the End Times return is out of scope), the Vampire Coast `VCO`, Amazons `AMZ`,
colonies `TLC`/`ESC`/`BRC`. **Out:** Sartosan settlements (Lexicanum's Sartosa page never mentions Lustria) and
Dark Elves (raiders, no holding). **Unclaimed jungle:** the rest, about 24 states, goes to five decentralized
Lizardmen holdings `LZA`-`LZE`, not to `UNO` (Chris), so colonization tension and native uprisings stay per
region; the Vic3 expert's reading of that mechanic is inferred, about 70% confident, and worth one in-game test.
Citadel of Dusk siting stays open against #8444 (Lexicanum: an outpost on Lustria's southern peak). **Still
unverified:** Spektazuma (no Lexicanum page), Harkon's 2471 IC imprisonment and his status at 2502, the exact coast
of Xlanhuapec and Tlaxtlan, and the Bretonnian colony.

**Definitions and ownership (#10181, 2026-11-06).** 28 tags are defined in `common/country_definitions/19_lustria.txt`; `TLN KON CHU` stay reserved. `HUA` and `AXL` stay dormant (loremaster ruling 2026-11-05); Huatl's land is held by `XLA` for its refounding. `SSD` is added (Chris, 2026-11-06). Cities that share a hub state share it as capital: Quetza and Chaqua sit in Itza's state. `LZA`-`LZE` are decentralized, take `law_chiefdom` and get no buildings. `AMZ` and the new names are in `localization/`.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| LUS | `19_lustria` | Lustria | formable | `slann skink saurus kroxigor` | Itza | the Old Ones' dominion united |
| SKG | `19_lustria` | Skeggi | start | `norscan` | Biting Bogs | `principality`/`unrecognized`; Norscan colony, founded 888 IC by Losteriksson of the Bjornlings, the oldest human settlement in Lustria; Lexicanum has the humans' settlements on the isthmus near Hexoatl all destroyed save Skeggi, so it sits in the north, on a wet coast (WD 309; Lexicanum 2026-11-05) Painted (#10181): Biting Bogs. |
| ITZ | `19_lustria` | Itza | start | `slann skink saurus kroxigor` | Itza | the First City, oldest temple-city, home of Lord Kroak, never lost to an attacker; Spine of Sotek mountains to its west (6e map west of the range, 7e/8e maps further east: Lexicanum *Conflicting Sources*); about 4 states, `principality` (#10177; Lexicanum 2026-11-05) Painted (#10181): 4 states. |
| HEX | `19_lustria` | Hexoatl | start | `slann skink saurus kroxigor` | Floating Pyramid (non-canon: Hexoatl is off the drawn map) | City of the Sun (Mazdamundi); the most northern temple-city, on the Isthmus of Pahuax, first line of defence against Dark Elves from the north and the most martial city; the regional power, about 6 states at the north end of Lustria, `kingdom`/recognized (#10177; 8e Lizardmen book, Lustria pp. 21-27, via Lexicanum 2026-11-05) Painted (#10181): 3 states, the isthmus (Floating Pyramid, Creeping Jungle, Spektazuma); Chris: a peninsular power, not a Lustria-wide one. |
| XLA | `19_lustria` | Xlanhuapec | start | `slann skink saurus kroxigor` | Xlanhuapec | City of Mists, the second temple-city founded, hidden by a protective mist; about 3 states; Lexicanum gives no coast, so the siting is a proposal for #10181 (#10177; 8e *Temple Cities* via Lexicanum 2026-11-05) Painted (#10181): 4 states incl. Huatl's land, held for its refounding (loremaster 2026-11-05). |
| TLX | `19_lustria` | Tlaxtlan | start | `slann skink saurus kroxigor` | Tlaxtlan | City of the Moon, fourth city founded (Third Spawning, with Quetza and Zlatlan); about 3 states, coastal (the Amazon island lies off its coast, Lexicanum *Amazons*), exact coast unsourced (#10177; Lexicanum 2026-11-05) Painted (#10181): 3 states. |
| CHQ | `19_lustria` | Chaqua | start | `slann skink saurus kroxigor` | Itza (Chaqua's hub) | **dormant** (#10177, moved from living by the Lexicanum pass): Chaqua the Defiled, City of Gold; plague-ruined, sealed tainted pyramids, too dangerous for Lizardmen to dwell, guarded by serpents; Spawning Pools to its south were fouled by Clan Pestilens (5e *Lustria* p. 11 and WFRP *Lustria*, via Lexicanum 2026-11-05) |
| PAH | `19_lustria` | Pahuax | start | `slann skink saurus kroxigor` | Pahuax | City of Ash, on the Isthmus of Pahuax south of Hexoatl; lost and refounded six times, pyramids intact, an Altdorf expedition in 2519 IC was driven off by Lizardmen; once the only spawning place of Chameleon Skinks; weak, about 2 small isthmus states (#10177; 8e via Lexicanum 2026-11-05) Painted (#10181): 2 states (Pahuax, Obsidian Face). |
| XAH | `19_lustria` | Xahutec | start | `slann skink saurus kroxigor` | Xahutec | **dormant** (#10177); City of Echoes, first city to fall to Daemons (-5000 IC), vacated but its perimeter strongly guarded, Daemon legions march out when the Chaos Moon rises from 2519 IC (8e *Chronicles of the Lizardmen* p. 26 via Lexicanum 2026-11-05) |
| QTZ | `19_lustria` | Quetza | start | `slann skink saurus kroxigor` | Itza (Quetza's hub) | **dormant** (#10177); Quetza the Defiled, a diseased ruin; Clan Pestilens held it from -1399 IC and was expelled from Lustria about 100 IC, a 2489 IC return was beaten (5e/6e/8e via Lexicanum 2026-11-05). The Pestilens presence at the start is the separate tag `PST`, in by Chris's call |
| HUA | `19_lustria` | Huatl | start | `slann skink saurus kroxigor` | Huatl | **dormant** (#10177); on the east coast near the Vampire Coast; sources conflict, to be decided by Chris: refounded and occupied by Lord Vo'Kel (8e *A Legacy in Ruins* p. 24; WFRP *Lustria* p. 97) versus listed ruined (WFRP *Lustria* p. 64). "City of Reawakening" is not on Lexicanum: unverified, treat as TW |
| OYX | `19_lustria` | Oyxl | start | `slann skink saurus kroxigor` | Oyxl | **dormant** (#10177); the Eternal City (a 5e epithet, *A Legacy in Ruins* p. 24, not TW-derived), destroyed by Daemons, overlooks the Culchan Plains at Lustria's southern tip; Xltloc lured Harkon to its ruins (Lexicanum 2026-11-05) |
| XHO | `19_lustria` | Xhotl | start | `slann skink saurus kroxigor` | Xhotl | **dormant** (#10177); City of Destiny (not Fate), ruined, in central Lustria between Itza and the Spine of Sotek, guarding the Chasm of the Condor; Scar-Leader Kroq-Gar is the "Last Defender of Xhotl", so the Kroq-Gar note is sourced and restored (Lexicanum 2026-11-05) |
| AXL | `19_lustria` | Axlotl | start | `slann skink saurus kroxigor` | Axlotl | **dormant** (#10177); the Star City, destroyed by Harkon's zombies in 1351 IC; on the Vampire Coast, north of the River Lambada delta; rebuilt, reconsecrated and guarded by Chameleon Skinks per one source, to be decided by Chris (Lexicanum 2026-11-05) |
| CHU | `19_lustria` | Chupayotl | reserved | `PLACEHOLDER` | Chupayotl | the Sunken City: an underwater city in south-eastern Lustria, lost to the sea in 3984 IC and now held by an aquatic race, so no refounding; code frozen, no polity (#10177, moved from dormant by the Lexicanum pass; Lexicanum 2026-11-05) |
| KON | `19_lustria` | Konquata | reserved | `PLACEHOLDER` | Konquata | Lizardmen tag, not present at the 2502 start: Konquata, the Place of Resistance, is in Albion's Lost Valley, building begins 2520 IC (Warhammer Armies: Lizardmen 6e, *Time Line of Lustria* p. 9; *Warhammer Chronicles* 2003). Albion is out-of-scope placeholder land; code frozen, no polity (#10177) |
| TLN | `19_lustria` | Tlanxla | reserved | `PLACEHOLDER` | Tlanxla | City of the Sky; ruined by Daemons, nested over by Ripperdactyls and Terradons; no refounding, code frozen, no polity (#10177; 5e/6e/7e via Lexicanum 2026-11-05) |
| SPZ | `19_lustria` | Spektazuma | start | `slann skink saurus kroxigor` | Spektazuma | **dormant** (#10177); City of Lenses (ruined); **not found on Lexicanum** (no page, 2026-11-05), source unverified |
| TLA | `19_lustria` | Tlax | start | `slann skink saurus kroxigor` | Tlax | **dormant** (#10177); City of Ghosts, in the east about 50 km from the Tarantula Coast, haunted ruins the Slann revisit each decade for a ritual (Lexicanum 2026-11-05) |
| PST | `19_lustria` | Clan Pestilens | start | `skaven` | Oyxl | starts in Oyxl (#10449; Chris's "Oxyl" read as the city Oyxl; Lexicanum has Oxyotl spawned in Pahuax, flagged for Chris), one state; plague-cult Skaven; a real clan tag, not an `XS*` rename; `principality`/`unrecognized` (#10177, Chris: definite in; 8e Lizardmen book recalled) Painted (#10181): Gwakmol Crater, Tower of Lightning; repainted #10449: those two go to LZB and ITZ, PST holds Oyxl. |
| VCO | `19_lustria` | Vampire Coast | start | `vampire_coast` | Vampire Coast | Luthor Harkon's coast, about 2 states on the east coast between Cape Ruin and the Qurvesa; established since 876 IC (WFRP *Lustria* pp. 64-68; 5e *Lustria* p. 13; WD 306), capital New Bechafen with an Imperial District; Harkon's 2471 IC capture is reported by one source and needs a check; in by Chris's call, now lore-supported; vampire-group culture stand-in until #10179; `principality`/`unrecognized` Painted (#10181): Vampire Coast, Pox Marsh. |
| AMZ | `19_lustria` | Amazons | start | `amazon` | Dragon Isles | the Amazon Sisterhood, about 2 states; Lexicanum puts most of them on an island off Tlaxtlan's coast (6e-era Amazon list, 8e map p. 25); culture is #10179's; `principality`/`unrecognized` Painted (#10181): Dragon Isles, Blood Hall. |
| TLC | `19_lustria` | Nuevo Luccini | start | `tilean` | Cactus Coast | about 1 state; Nuevo Luccini, a Tilean pirate port on the Cactus Coast (Town Cryer 15, *Lustria: Cities of Gold* p. 17, via Lexicanum 2026-11-05), a named settlement so not `invented`; `principality`/`unrecognized` Painted (#10181): Cactus Coast. |
| ESC | `19_lustria` | Santa Magritta | start | `estalian` | Volcanic Islands | about 1 state; Santa Magritta, an Estalian settlement on Columbo's Island with a large harbour (Town Cryer 15, p. 17, via Lexicanum 2026-11-05); `principality`/`unrecognized` Painted (#10181): the unowned slice of the Volcanic Islands (LOT keeps 7 provinces); Columbo's Island not placed by #10178. |
| BRC | `19_lustria` | Bretonnian Colony | start | `bretonnian` | Forgotten Isles | about 1 state; Bretonnian New World outpost, `invented` tier: Lexicanum names no Bretonnian settlement, only Prince Rodrik's 1847 IC raid (Chris, #10177); `principality`/`unrecognized` Painted (#10181): Forgotten Isles. |
| BRG | `19_lustria` | Bregonne | start | `bregonnais` | Scorpion Coast | `principality`/`colonial`, a colony of `COU` (#12202); the canon Bretonnian colony of Baron Marcel of Parravon, founded 2510 (White Dwarf 204 p37; WFRP4 *Lustria* p47), at the start by Chris's call (2026-12-04, question 1897: "only a few provinces along the scorpion coast, similar to vanilla's sierra lione"); its culture `bregonnais` is new and INVENTED. Painted (#12202): the six northern-cape provinces of the Scorpion Coast, port included; `LZA` keeps the rest. Not `BRC` (retired 2026-11-19, an invented colony on the Forgotten Isles) |
| SSD | `19_lustria` | Spine of Sotek Dwarfs | start | `dawi_sotek` | Mine of the Bearded Skulls | Total War minor faction (Hugrim Redaxe; TW wiki: a Creative Assembly creation), tier 3. Tabletop has only the Mine of the Bearded Skulls (WFRP4e *Lustria* p. 33, a possible lost Dwarf mine) and an unlaunched Barak Varr expedition. Kept at Chris's call (2026-11-06) as an exception to the 13-holds rule; `principality`/`unrecognized`; Painted (#10181): Mine of the Bearded Skulls |
| LZA | `19_lustria` | Skinks of the Northern Coasts | start | `slann skink saurus kroxigor` | Scorpion Coast | decentralized Lizardmen holdings, about 5 states of the empty jungle; `decentralized`/`principality`; regional split and names set by #10178/#10181; never renamed into a polity (#10177, Chris: jungle goes to decentralized Lizardmen) `decentralized`; 7 states (north coasts and north-east). |
| LZB | `19_lustria` | Skinks of the Malliente Swamps | start | `slann skink saurus kroxigor` | Hualotal | as `LZA` `decentralized`; 6 states (west and the western islands). |
| LZC | `19_lustria` | Skinks of the Spine of Sotek | start | `slann skink saurus kroxigor` | Dust Gate | as `LZA` `decentralized`; 5 states (Spine of Sotek, south). |
| LZD | `19_lustria` | Skinks of the Culchan Plains | start | `slann skink saurus kroxigor` | Culchan Plains | as `LZA` `decentralized`; 5 states (south-east). |
| LZE | `19_lustria` | Skinks of the Lambada | start | `slann skink saurus kroxigor` | Northern Mangrove Coast | as `LZA` `decentralized`; 4 states (east and the Lambada). |

### 98 UNCLAIMED (goblin stand-in) — 1 tag; no formable

Not a region and not a nation: the placeholder owner of land nobody holds at the start date (see
*Conventions*, board #6391, Chris 2026-10-02). Generator-mapped from the `unowned` and `placeholder`
owner tokens of `mapgen/derived/state_ownership.json`, never painted.

| TAG | Region file | Polity | Kind | Primary culture | Placeholder capital | Notes |
|-----|-------------|--------|------|-----------------|---------------------|-------|
| UNO | `98_unclaimed` | Unclaimed Lands (placeholder) | start | `goblin` | — | `decentralized`/`principality`; owns every unowned and out-of-scope state; `goblin` is a disclosed stand-in that does not describe the peoples of the land; no capital, no homelands; never renamed into a real polity (#6391) |
