# Religion rebuild notes

Input for the mod-wide religion rebuild (Chris, 2026-11-28: religion is redone later; per-people stopgaps stay small). One section per people, written when that people's epic scoped its faith. No religion-rebuild item exists yet; when one is filed, it should cite this file.

Source keys and tags follow the Bretonnia lore dossier (workspace doc `bretonnia-lore-dossier`). Book citations are wiki footnotes read through the local wiki dump and Lexicanum, not first-hand reads.

## Bretonnia (#12184, 2026-12-04)

### What canon says

**The Lady of the Lake is the nobles' faith, and she has no priests.**
- Served by Grail Knights, Grail Damsels and Prophetesses, ruled by the Fay Enchantress, who crowns and can depose the King (AB6 p.12, p.77; KotG). canon.
- Hermit Knights (aged Grail Knights) keep the Grail Chapels and relics. canon.
- Sisters of the Lady (knights' daughters and sisters) are lay recluses at Abbeys of the Grail who heal and bless (AB5). canon.
- Grail Monks run small monasteries, march with the men-at-arms and educate freemen for a fee (TOW Arcane Journal; the fee is wiki only).
- Peasants follow Grail Knights as Grail Pilgrims and Battle Pilgrims and carry the Reliquae; commoners treat Grail Knights as living saints (AB6 p.51; KotG p.95). canon.
- Gifted girls are taken by the Fay and come back as Damsels; of the boys "nothing is ever heard again" (AB6 p.47). canon.
- The Lady is Lileath (End Times reveal): out of scope, never scripted. Before it, the Wood Elves call her Corrigyn (WE 8th p.23).

**The peasants pray to Shallya first.**
- Shallya is "the most important deity for most peasants"; lay members wear yellow, not white, by sumptuary law (KotG p.40). canon.
- The cult's world High Temple and its Matriarch (Lisegund) are at Couronne, on a healing spring; every national temple owes it fealty (ToS pp.23, 52-55). canon.
- Shallyans have little political influence (ToS p.23). canon.
- Couronnais claim Shallya's chalice is the Lady's Grail (WFRP4 Core pp.79, 210). canon.

**The other gods.**
- Rhya: peasants favour her over Taal; every village has a shrine (AotE III pp.50-74). canon.
- Taal: hunters and woodsmen, strong in Quenelles; WFRP4 lists the Cult of Taal beside the Lady as a state religion (DSLF p.85). La Maisontaal Abbey in the Grey Mountains is Taal's. canon.
- Manann: a peasant cult, except among the coastal nobility of L'Anguille and Bordeleaux, where Duke Alberic is openly devoted (KotG p.58). A cruel version is worshipped in Mousillon's docks (BotD). canon.
- Morr, Myrmidia: little reverence or influence (ToS pp.35, 40-45). canon.
- Verena, Ranald: persecuted (ToS pp.46-47, 72). canon.
- Ulric, Sigmar: next to nothing. wiki.
- No Bretonnian source read has an "Old Faith".

**Conflicts.**
- Morr: "little reverence" (ToS p.35) against "especially strong", with royal patronage (wiki, uncited). ToS wins.
- Myrmidia: "little influence" (ToS) against "growing substantially" among peasant soldiers (wiki, uncited). ToS wins.
- Taal: second state cult (DSLF p.85) against Rhya over Taal (AotE III). Both canon; a joint Taal-and-Rhya faith fits both.

### What the mod models today

- One faith, `the_lady` ("Lady of the Lake"), `heritage_old_world_pantheon`, in `common/religions/00_religions.txt`. Every `bretonnian` pop takes it as the culture default (`common/cultures/brettonian_humans.txt`).
- No split between laity and clergy, and none between nobles and peasants.
- The Empire's stopgap (#12133) adds `cult_of_taal_and_rhya`, `cult_of_manann` and `cult_of_esmeralda`; Bretonnians use none of them.
- Limit of the stopgap tool: `religion_splits` in `mapgen/config/pop_history/state_overrides.json` move a percent of a culture's people in a tag. They cannot split by pop type, so "nobles Lady, peasants Shallya" cannot be modelled; the unsplit remainder keeps the default faith.

### What the rebuild should cover

- The Lady as a noble faith with no priesthood: her clergy are knights and damsels, not clerks.
- Shallya as the peasants' first faith, with her world seat at Couronne.
- Rhya and Taal for villages and Quenelles; Manann on the coasts of L'Anguille and Bordeleaux.
- Persecution of Ranald and Verena.
- A faith that depends on the pop's estate, which needs more than `religion_splits`.

### Ruling 23 (the stopgap)

Chris, 2026-12-04: "Nothing until the rebuild". No stopgap faith: every Bretonnian stays on `the_lady` until the rebuild, and the Manann sub-option for L'Anguille and Bordeleaux falls with it. The stopgap that was costed and declined, for the rebuild to weigh: a `cult_of_shallya` on `heritage_old_world_pantheon`, given by tag-keyed `religion_splits` on culture `bretonnian` (COU 60%, QUE 40%, BOR and LAN 35%, the other dukedoms 50%, MOU none; all INVENTED), about 22.1M of 47.3M Bretonnians.
