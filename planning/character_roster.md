# Character roster (start date 2502 IC)

Hand-authored starting characters, one template per character in `common/character_templates/<region>.txt` and one `create_character` per template in `common/history/characters/<region>.txt`. Display names are in `localization/english/wh_characters_l_english.yml`. **Not loaded in-game**: nothing here is tested; Chris still has to check `logs/error.log`.

**Coverage:** 102 characters in `common/history/characters` (recounted by `create_character` at the merge of main into #12130, 2026-12-03; Hopfberg, below, is created in the formations history instead) across 74 tags (the Kislev court of #12084 adds five: 7 characters under KIS replace the 2 under KSV; #12455 adds Ulrika Magdova Straghov, an eighth; the other counts below were not recounted; #12082 retired `BOL DOL ROP TRO VOL`, five tags with no canon ruler, which cut the no-ruler count from 90 to 85) (the 58 of the original 140 start tags, plus the 16 High Elf realms and colonies added by #10456 (every `c:TAG` block in `00_start_setup.txt` except the placeholder owner `UNO`; the 140 and the 89 below predate the Ulthuan tags)). The other 82 tags have no authored ruler and fall back to the culture-based `default` template (82 recounted from the rows below after #12136: the rows reading "no canon ruler found" or "no ruler authored"; the 85 above predates #12136, which gave `MOO`, `MAR` and `LAU` rulers; `SYL`, `BRK` and `SCU` are left random by ruling). #12136 adds nine characters: Luitpold, Immanuel-Ferrand, Lotte, Agatha and Adalmann under `REI`, and one ruler each for `MOO` and `LAU`, two for `MAR`.

**Start date:** 2502 IC, from `mapgen/config/country_history/README.md`; no separate defines entry pins it.

## Research limits (read first)

- The environment's egress proxy blocked `whfb.lexicanum.com` and `warhammerfantasy.fandom.com`, so no wiki page could be opened. Names and titles come from web-search snippets plus Army Book / WFRP knowledge. The `Source:` comments name the page or book but the pages were **not read in full**.
- Confidence: **high** = a named holder of the title in tabletop canon, matched on at least two pointers; **medium** = one pointer, or title attested but 2502 holder is edition-dependent; **low** = one search snippet only, or edition conflict, or the ruler assignment is Claude's reading (flagged in the row's note).
- Every birth date is **inferred** from rough canon ages and is the least certain field. None comes from a canon birth year except where noted.
- Tag rows below show the lowest confidence of that tag's characters.

## Roster

| ESH | no canon ruler found | — | — | — | — |
| MDR | no canon ruler found | — | — | — | — |
| SAA | no canon ruler found | — | — | — | — |
| SCU | no ruler authored: left random (Chris, 2026-11-28: "random, we will return to them when we do the skaven deep dive"). Canon does name one: Thaumkrittle, Grey Seer and leader of Clan Scruten (C.L. Werner, Grey Seer ch.2, via the wiki; tenure undated for 2502) | — | — | Warhammer Fantasy Wiki "Thaumkrittle", "Clan Scruten" | — |
| SKB | no canon ruler found | — | — | — | — |
| SRY | no canon ruler found | — | — | — | — |
| TAG | Ruler | Heir | Others | Source | Confidence |
|---|---|---|---|---|---|
| AES | no canon ruler found | — | — | — | — |
| ANM | no canon ruler found | — | — | — | — |
| AQL | no canon ruler found | — | — | — | — |
| AQU | random duke "d'Aquitaine" (#12188; Armand's unnamed elder brother, KotG p.49) | Armand d'Aquitaine (born 2482, was ruler born 2450) | — | INVENTED duke (ruling 21; Total War names no Aquitaine lord); Armand: https://whfb.lexicanum.com/wiki/Aquitaine, WFRP2 Knights of the Grail p.49 | medium |
| ARG | Durthu | — | — | Warhammer Armies: Wood Elves (Durthu, Eldest of the Treemen) | medium |
| ART | Chilfroy d'Artois | — | — | WFRP2 Knights of the Grail p.52; named for c.2522, reign in 2502 dated by ruling 21 (#12188) | medium |
| AVE | Marius Leitdorf | — | — | Warhammer Armies: Empire (Elector Count Marius Leitdorf) | high |
| AVL | Alarielle the Radiant | — | — | Lexicanum "Alarielle"; Warhammer Armies: High Elves 8e pp.58-59 | high |
| AZL | Kazador Thunderhorn | — | — | https://whfb.lexicanum.com/wiki/Karak_Azul (King Kazador Thunderhorn, Donarkhun clan) | low |
| BAE | no canon ruler found | — | — | — | — |
| BAS | Bohemond de Bastonne | — | — | https://whfb.lexicanum.com/wiki/Bastonne (Duke Bohemond Beastslayer) | medium |
| BHA | no canon ruler found | — | — | — | — |
| BIL | no canon ruler found | — | — | — | — |
| BJO | no canon ruler found | — | — | — | — |
| BKA | Grom the Paunch | — | — | Warhammer Armies: Orcs & Goblins (Grom the Paunch of Misty Mountain) | high |
| BLV | no canon ruler found | — | — | — | — |
| BNR | Azhag the Slaughterer | — | — | Warhammer Armies: Orcs & Goblins (Azhag the Slaughterer) | high |
| BOR | Alberic de Bordeleaux | — | — | Warhammer Armies: Bretonnia | high |
| BPR | no canon ruler found | — | — | — | — |
| BRI | Theodoric de Brionne | — | — | https://whfb.lexicanum.com/wiki/Brionne (Duke Theodoric of Brionne); WFRP2 Knights of the Grail p.62; named for c.2522, reign in 2502 dated by ruling 21. Spelled Theodoric per ruling 18 (#12188) | medium |
| BRK | no canon ruler found: left random (Chris, 2026-11-28; an INVENTED Nurglite chieftain was the alternative) | — | — | — | — |
| BRN | no canon ruler found | — | — | — | — |
| BSB | Grumlok | — | Gazbag (general) | planning/tag_registry.md BSB row (Bloody Sunz, Grumlok & Gazbag) | low |
| BTO | no canon ruler found | — | — | — | — |
| BVR | Byrrnoth Grundadrakk | — | — | Warhammer Armies: Dwarfs (King Byrrnoth Grundadrakk of Barak Varr) | medium |
| CAL | Imrik | — | — | Lexicanum "Imrik", "Caledor"; Warhammer Armies: High Elves 6e pp.64-65 | high |
| CAR | Huebald de Carcassonne | — | — | https://whfb.lexicanum.com/wiki/Carcassone (Duke Huebald); WFRP2 Knights of the Grail; named for c.2522, reign in 2502 dated by ruling 21 (#12188) | medium |
| CDU | Jahuthryn Seagleam | — | — | Lexicanum "Citadel of Dusk"; WFRP 4e High Elf Players Guide (gender unverified) | medium |
| CHR | Thalorien Stormwatch (INVENTED) | — | — | invented; canon names no ruler of Chrace | — |
| CNT | no canon ruler found | — | — | — | — |
| COT | Dalloran | — | Tyrion (general) | Lexicanum "Dalloran"; WFRP 4e Sea Wardens of Cothique pp.23-26; Lexicanum "Tyrion" (placement under Cothique is ours) | medium |
| COU | Louen Leoncoeur (born 2465, a disclosed liberty: canon c.2410) | Isabeau (Louen's daughter; age INVENTED) | Morgiana le Fay (IG leader, immortal), Amalric of Gaudaron (IG leader, armed forces), Earl Adalbert of the March (IG leader, landowners) | Warhammer Armies: Bretonnia (Fay Enchantress Morgiana le Fay); Warhammer Armies: Bretonnia (King Louen Leoncoeur); #12188: Isabeau: Lexicanum "Louen Leoncoeur" (B5 p.67; The Court Beneath); Amalric: Warhammer Armies: Bretonnia 6th ed., White Dwarf 310; Adalbert: WFRP2 Knights of the Grail pp.67-70 (all via the wiki, not read first-hand) | medium |
| CRB | no canon ruler found | — | — | — | — |
| CRM | Skarsnik | — | — | Warhammer Armies: Orcs & Goblins (Skarsnik, Warlord of the Eight Peaks) | high |
| DLO | no canon ruler found | — | — | — | — |
| DON | no canon ruler found | — | — | — | — |
| DRZ | no canon ruler found | — | — | — | — |
| DUN | no canon ruler found | — | — | — | — |
| EKR | no canon ruler found | — | — | — | — |
| ELL | Aelindra Goldenwing (INVENTED) | — | — | invented; canon names no ruler of Ellyrion | — |
| ERE | no canon ruler found | — | — | — | — |
| ESC | Blas Elcano | — | — | WFRP Lustria p.211 (the Comandante of Santa Magritta; personal name from the #10182 scoping pass) | medium |
| ESS | no canon ruler found | — | — | — | — |
| EYB | Malron Eyebiter | — | — | Total War: Warhammer III (Grandfather Malron Eyebiter) | medium |
| FDW | Mirithel Seaguard (INVENTED) | — | — | invented; canon names no ruler of the Fortress of Dawn | — |
| GAS | no canon ruler found | — | — | — | — |
| GCL | Torinubar | — | — | Lexicanum "Gates of Calith"; Warhammer Armies: Skaven 7e pp.29,31 | medium |
| GDO | no canon ruler found | — | — | — | — |
| GIS | Hagen de Gisoreux | — | — | WFRP2 Knights of the Grail; Storm of Magic; named for c.2522, reign in 2502 dated by ruling 21 (#12188) | medium |
| GOR | no canon ruler found | — | — | — | — |
| GRA | no canon ruler found | — | — | — | — |
| GRW | no canon ruler found | — | — | — | — |
| GUN | no canon ruler found | — | — | — | — |
| HAS | no canon ruler found | — | — | — | — |
| HEX | Mazdamundi | — | — | Warhammer Armies: Lizardmen (Lord Mazdamundi, Slann Mage-Priest of Hexoatl) | high |
| HKN | no canon ruler found | — | — | — | — |
| HOC | Aldebrand Ludenhof | — | — | https://warhammerfantasy.fandom.com/wiki/Aldebrand_Ludenhof | high |
| ICL | Gorbad Ironclaw | — | — | Warhammer Armies: Orcs & Goblins (Gorbad Ironclaw) | high |
| IRN | Ghark Ironskin | — | — | Total War: Warhammer III (Ghark Ironskin, Ironskin tribe) | medium |
| ITZ | Xltloc | — | — | Warhammer Armies: Lizardmen (Lord Xltloc of Itza; Chris, 2026-11-06: not Kroak) | medium |
| KAD | Ungrim Ironfist | — | — | Warhammer Armies: Dwarfs (Ungrim Ironfist, Slayer King of Karak Kadrin) | high |
| KAK | Thorgrim Grudgebearer | — | — | Warhammer Armies: Dwarfs (High King Thorgrim Grudgebearer) | high |
| KAS | no canon ruler found | — | — | — | — |
| KEP | Belegar Ironhammer | — | — | Warhammer Armies: Dwarfs (Belegar Ironhammer, True King of Karak Eight Peaks) | high |
| KHI | Alrik Ranulfsson | — | — | https://whfb.lexicanum.com/wiki/Karak_Hirn (King Alrik Ranulfsson) | medium |
| KHM | Settra the Imperishable | — | Khatep (IG leader) | Warhammer Armies: Tomb Kings (Grand Hierophant Khatep); Warhammer Armies: Tomb Kings (Settra the Imperishable) | medium |
| KIS | Boris Bokha | Katarin Bokha | Ivan Petrovich Straghov (general), Ulrika Magdova Straghov (general), Pitr Sergeyev (general), Tordimir Lubovasyn (general, IG leader), Alexei Kovovich (IG leader), Bianca Ostovich (IG leader) | Warhammer Fantasy Wiki "Boris Bokha" (Realm of the Ice Queen pp.18-21; Warhammer Armies: Kislev pp.4, 14); "Katarin Bokha" (RotIQ p.20); "Ulrika Magdova Straghov" (Ivan Petrovich Straghov and Ulrika herself; Daemonslayer ch.9-10, Dragonslayer ch.1-2, Beastslayer ch.4, Vampireslayer ch.3, 7; "Vampire Timeline": Vampire Counts 8th ed. p.23); Pitr Sergeyev (WFB 8th ed. p.458, via the #12084 Approach); "Gryphon Legion" (Tordimir Lubovasyn; RotIQ p.26); "Alexei Kovovich" (The Ambassador ch.2); "Bianca Ostovich" (WFRP 2nd ed. Career Compendium p.22). Pages read in the local wiki scrape; footnotes are the wiki's, not first-hand | low |
| KIZ | Kazran | — | — | https://whfb.lexicanum.com/wiki/Karak_Izor (King Kazran) | low |
| KNO | Brokk Ironpick | — | — | https://whfb.lexicanum.com/wiki/Karak_Norn (King Brokk Ironpick the Grim) | low |
| KOR | no canon ruler found | — | — | — | — |
| KRD | no canon ruler found | — | — | — | — |
| KRV | no canon ruler found | — | — | — | — |
| KVE | no canon ruler found | — | — | — | — |
| KVN | no canon ruler found | — | — | — | — |
| KZF | no canon ruler found | — | — | — | — |
| LAH | Neferata | — | — | Warhammer Armies: Vampire Counts (Neferata, Queen of Mysteries) | high |
| LAN | Taubert de L'Anguille | — | — | WFRP2 Knights of the Grail p.45; named for c.2522, reign in 2502 dated by ruling 21 (#12188) | medium |
| LAU | Queen Marrisith | — | — | Warhammer Fantasy Wiki "Marrisith" (WFRP4 Archives of the Empire I pp.77, 80, 81, written for 2512); Lexicanum "Laurelorn Forest": "the current Queen, Marrisith", citing Archives of the Empire Vol I, "Laurelorn Forest", pp.72-86 (checked 2026-11-28, #12136) | medium |
| LOT | Finubar the Seafarer | — | Korhil Lionmane (general), Aislinn (admiral) | Lexicanum "Finubar", "Korhil", "Aislinn"; Warhammer Armies: High Elves 4e p.27, 7e pp.50,70, 8e pp.28-31 | high |
| LUC | no canon ruler found | — | — | — | — |
| LYB | Khalida Neferher | — | — | Warhammer Armies: Tomb Kings (Queen Khalida of Lybaras) | medium |
| LYO | Adalhard de Lyonesse | — | — | https://warhammerfantasy.fandom.com/wiki/Lyonesse (Duke Adalhard); WFRP2 Knights of the Grail; named for c.2522, reign in 2502 dated by ruling 21 (#12188) | medium |
| MAG | no canon ruler found | — | — | — | — |
| MAH | no canon ruler found | — | — | — | — |
| MAR | Luitpold van Raemerswijk (Staadtholder) | — | Jaan van de Kuypers (IG leader, industrialists: the Merchant Houses) | Warhammer Fantasy Wiki "Luitpold van Rasmerswijk" and "House van Raemerswijk", "Jaan van de Kuypers" (WFRP1 Marienburg: Sold Down the River pp.26, 30-32, 68, all written for 2512; the Staadtholder is chosen yearly from the Ten, MSDtR pp.26-29, so a 2502 tenure is an assumption) | medium |
| MAW | Skrag the Slaughterer | — | — | Total War: Warhammer III (Skrag the Slaughterer, Prophet of the Great Maw) | medium |
| MGL | no canon ruler found | — | — | — | — |
| MID | Boris Todbringer | — | Emil Valgeir (IG leader) | Warhammer Armies: Empire / Storm of Chaos (Ar-Ulric of Middenheim); https://whfb.lexicanum.com/wiki/Elector_Count_of_Middenland | low |
| MIR | no canon ruler found | — | — | — | — |
| MNF | Folcard de Montfort | — | — | WFRP2 Knights of the Grail p.79; named for c.2522, reign in 2502 dated by ruling 21 (#12188) | medium |
| MON | no canon ruler found | — | — | — | — |
| MOO | Hisme Stoutheart (Elder of the Moot) | — | — | Warhammer Fantasy Wiki "Hisme Stoutheart" (Warhammer Armies: The Empire 6th ed. pp.4, 56; 7th ed. p.22, the Halfling Rebellion of 2502; 8th ed. p.13; WFRP2 Sigmar's Heirs pp.24, 59-61; The Prince of Altdorf) | medium |
| MOR | no canon ruler found | — | — | — | — |
| MOU | the Red Duke, "El Syf" (immortal; general) | — | — | C.L. Werner, The Red Duke; Circle of Blood; Vampire Counts 7th ed.; placement TW (wh_dlc05_vmp_red_duke), a disclosed liberty: canon has him at large in the Forest of Chalons (#12188) | medium |
| MZN | Astragoth Ironhand | — | Zhatan the Black (general) | Chaos Dwarfs lore (Astragoth Ironhand, High Priest of Hashut); Chaos Dwarfs lore (Zhatan the Black, commander of the Tower of Zharr) | low |
| NGY | Alith Anar | — | — | Lexicanum "Alith Anar"; Warhammer Armies: High Elves 5e pp.81-82 | medium |
| NGZ | no ruler character: Nagash is out of scope (#10215) | — | — | — | — |
| NLD | Theoderic Gausser | — | — | https://whfb.lexicanum.com/wiki/Elector_Count_of_Nordland | medium |
| NUM | no canon ruler found | — | — | — | — |
| OKP | no canon ruler found | — | — | — | — |
| ORT | no canon ruler found | — | — | — | — |
| OSM | Wolfram Hertwig | — | — | Warhammer Fantasy Roleplay 4th ed., Enemy in Shadows Companion (Elector Count of Ostermark, 2512) | low |
| OST | Valmir von Raukov | — | — | https://whfb.lexicanum.com/wiki/Elector_Count_of_Ostland (ruler from 2502 IC) | high |
| PAR | random duke "d'Parravon" (#12188; Cassyon's unnamed father, KotG p.86) | Cassyon d'Parravon (born 2500) | — | INVENTED duke (ruling 21; Total War names no Parravon lord); Cassyon: WFRP2 Knights of the Grail p.86 | medium |
| PAV | no canon ruler found | — | — | — | — |
| PRA | no canon ruler found | — | — | — | — |
| QUA | no canon ruler found | — | — | — | — |
| QUE | Tancred II d'Quenelles | — | — | Warhammer Armies: Bretonnia | high |
| RAA | no canon ruler found | — | — | — | — |
| RAS | no canon ruler found | — | — | — | — |
| RDV | Snagla Grobspit | — | — | planning/tag_registry.md RDV row (Redvenom, Snagla Grobspit) | medium |
| RED | Grimgor Ironhide | — | — | Warhammer Armies: Orcs & Goblins (Grimgor Ironhide) | high |
| REI | Karl-Franz Holswig-Schliestein | Prince Luitpold Holswig-Schliestein (Crown Prince) | Volkmar the Grim (IG leader), Balthasar Gelt (IG leader), Kurt Helborg (general), Ludwig Schwarzhelm (general), Immanuel-Ferrand Holswig-Schliestein (IG leader, landowners), Lotte Hochsvoll (IG leader, industrialists), Agatha von Böhrn (IG leader, petty bourgeoisie), Adalmann von Hopfberg (admiral of the First Fleet; created by the military-history generator, not in characters history) | Warhammer Armies: Empire (Emperor's Champion Ludwig Schwarzhelm); Warhammer Armies: Empire (Grand Theogonist Volkmar the Grim); Warhammer Armies: Empire (Reiksmarshal Kurt Helborg); Warhammer Armies: Empire (Supreme Patriarch Balthasar Gelt); https://whfb.lexicanum.com/wiki/Karl-Franz (crowned 2502 IC); #12136 (all written for 2512 unless noted): Luitpold: The Prince of Altdorf (Total War tie-in, set 2502) and WFRP4 Altdorf: Crown of the Empire p.18, Empire in Ruins p.5; Immanuel-Ferrand: WFRP4 Empire in Ruins p.12; Lotte Hochsvoll: WFRP4 Altdorf: Crown of the Empire p.20; Agatha von Böhrn: WFRP2 Sigmar's Heirs p.24, WFRP4 Core pp.55, 277-278; Adalmann von Hopfberg: WFRP4 Core p.277, WFRP2 Shades of Empire p.77 (all via the wiki, not read first-hand) | high for the Emperor, medium for the court |
| REM | no canon ruler found | — | — | — | — |
| RFG | Gorfang Rotgut | — | — | planning/tag_registry.md RFG row (Red Fangs, Gorfang Rotgut) | medium |
| SAP | Teclis | — | — | Lexicanum "Teclis", "Tower of Hoeth" (ruling Saphery is our reading) | medium |
| SAR | no canon ruler found | — | — | — | — |
| SKA | Wulfrik the Wanderer | — | — | Warhammer Armies: Warriors of Chaos (8th ed.), "Wulfrik the Wanderer" | low |
| SKG | Adella of the Thousand Mouths | — | — | WFRP Lustria (Adella of the Thousand Mouths, ruler of Skeggi; from the #10182 scoping pass) | medium |
| SKZ | Ugrok Craktoof | — | — | INVENTED; kept by Chris (#12182 ruling 20) | low |
| SLV | no canon ruler found | — | — | — | — |
| SNA | no canon ruler found | — | — | — | — |
| SOR | no canon ruler found | — | — | — | — |
| SOT | Naestra | — | Arahan (IG leader) | Warhammer Armies: Wood Elves (Sisters of Twilight) | medium |
| SRT | no canon ruler found | — | — | — | — |
| STI | Alberich Haupt-Anderssen | — | — | https://whfb.lexicanum.com/wiki/Alberich_Haupt-Anderssen | high |
| SYL | no ruler authored: left random (Chris, 2026-11-28, as for BRK and SCU; #12146). Canon names no 2502 Count; the mortal von Carsteins claim the name (dossier 3d) | — | — | — | — |
| TAL | Helmut Feuerbach | — | — | https://whfb.lexicanum.com/wiki/Helmut_Feuerbach | medium |
| TEH | Ingmir | — | — | Lexicanum "Tor Elithis"; High Elf Players Guide p.31 (rule is our reading) | low |
| TEL | Amon | — | — | Lexicanum "Tor Elasor"; High Elf Players Guide pp.30-31 | medium |
| THG | no canon ruler found | — | — | — | — |
| TIR | Eldyra | — | — | Lexicanum "Eldyra"; Warhammer Armies: High Elves 8e pp.30-31 (rule is our reading) | low |
| TLS | Orion | — | — | Warhammer Armies: Wood Elves (Orion, King in the Woods) | high |
| TLX | Adohi-Tehga | — | — | Warhammer Armies: Lizardmen (Lord Adohi-Tehga of Tlaxtlan); Lexicanum | medium |
| TOB | no canon ruler found | — | — | — | — |
| TOS | Althyria | — | — | Lexicanum "Tower of Stars"; High Elf Players Guide p.31 (gender unverified) | medium |
| TRA | no canon ruler found | — | — | — | — |
| TRG | no canon ruler found | — | — | — | — |
| UNG | no canon ruler found | — | — | — | — |
| URS | Beorg Bearstruck | — | — | Warhammer Armies: Warriors of Chaos / Marauders | medium |
| UVE | no canon ruler found | — | — | — | — |
| UZK | no canon ruler found | — | — | — | — |
| VAR | no canon ruler found | — | — | — | — |
| VCO | Luthor Harkon | — | — | Warhammer Armies: Vampire Counts / WFB 8e (Luthor Harkon; captured 2471 IC, active by 2524) | medium |
| VER | no canon ruler found | — | — | — | — |
| VLG | no canon ruler found | — | — | — | — |
| VMP | Heinrich Kemmler | — | — | Warhammer Armies: Vampire Counts (Heinrich Kemmler, the Lichemaster) | high |
| VSY | none at start: Vlad von Carstein's template kept, not created since #12146 (VSY owns nothing; Sylvania is `SYL`'s) | — | — | Lexicanum "Vlad von Carstein" / "Von Carstein". NON-CANON placement at 2502 (Chris, #10450): Vlad died at Altdorf in 2051 and returns only in 2524 (End Times). Mannfred's template is held for #7820 | low |
| WIS | Emmanuelle von Liebwitz | — | — | Lexicanum "Elector Countess of Wissenland" / Warhammer Fantasy Roleplay (Emmanuelle von Liebwitz, Countess of Nuln) | low |
| WYD | no canon ruler found | — | — | — | — |
| XLA | Huinitenuchli | — | — | Warhammer Armies: Lizardmen (Lord Huinitenuchli of Xlanhuapec); Lexicanum | medium |
| YVR | Eltharion the Grim | — | — | Lexicanum "Eltharion"; Warhammer Armies: High Elves 4e pp.76-81 | high |
| ZHU | Barundin Stoneheart | — | Burlok Damminson (IG leader) | Warhammer Armies: Dwarfs (Burlok Damminson, Engineers Guild); Warhammer Chronicles / novel Grudgebearer (King Barundin Stoneheart of Zhufbar) | low |
| ZND | no canon ruler found | — | — | — | — |

## No canon ruler found (79 tags)

Left to the `default` template and procedural generation. No placeholder was authored.

- **other** (58): AES AQL BAE BHA BIL BJO BLV BPR BRK BRN BTO CNT CRB DLO DON DUN ERE ESS GAS GDO GOR GRA HAS HKN KAS KOR KRD KRV KVE LUC MAG MAH MAR MIR MON MOO MOR NUM ORT PAV PRA QUA RAA RAS REM SAR SNA SOR SRT THG TOB TRA UNG UVE UZK VAR VER ZND
- **Wood Elf realm** (7): ANM GRW LAU MGL OKP TRG WYD
- **ruined/abandoned Dwarf hold** (7): DRZ EKR GUN KVN KZF SLV VLG
- **Skaven clan** (6): ESH MDR SAA SKB SCU SRY
- **Nagash's cult** (1): NGZ (canon has Nagash's husk, or in the End Times no Nagash, in 2502; his cult rules, #10215)

Most of these are tribes, city-states, ducal or oblast seats and ruins that tabletop canon never names a 2502 ruler for. Marienburg (Directorate of Burgomeisters), Remas (triumvirate) and the Moot (council of Elders) have collective rule with no single named head.

## Total War names

Total War: Warhammer is used only where `planning/tag_registry.md` folds it in. Marked `Total War` in the template comment: Bloody Sunz (Grumlok, Gazbag), Ironskin (Ghark Ironskin), Eyebiter (Malron Eyebiter), Disciples of the Maw (Skrag the Slaughterer). The Chaos Dwarf entries (Astragoth Ironhand, Zhatan the Black) are **not** covered by that rule; they are in the Old World / Chaos Dwarf lore too, but rated low for that reason. Chris to decide whether to keep them.

## Substituted traits, ideologies and religions

The mod's trait and ideology lists are vanilla's industrial-era set. Substitutions, so nothing was invented:

- No Chaos, necromantic, engineering-lore or Slayer traits: Wulfrik, Beorg, Kemmler, Astragoth and the Slayer King use plain `brave`/`wrathful`/`ruthless`/`erudite` plus commander skills where a general.
- `imperious`, `reserved` and `cruel` are barred from the agitator role (not agitator-only) in `common/character_traits/personality_traits.txt`; the Empire and Lustria characters who wanted them use `arrogant`, `cautious` or `ruthless`, while the Ulthuan characters (#10456) use `reserved` (Althyria) and `cruel` (Aislinn) directly.
- Ruler-commander skills (`pillager`, `*_commander`, `traditionalist_commander`, `stalwart_defender`) need the general role, so those characters carry both `ruler = yes` and `role = general`.
- No Chaos or undead ideology: Kemmler is `ideology_nihilist`; the vampires and Tomb Kings are `ideology_authoritarian` / `ideology_royalist`.
- Dwarf grudge-lore, Elf and Tomb King kingship have no matching ideology; all use `ideology_traditionalist` or `ideology_royalist`.
- No character overrides its culture's default religion. Hochlander and Talabeclander characters therefore follow `cult_of_taal_and_rhya`, per the mod's culture files. Kemmler is `cult_of_nagash` through his stand-in culture.
- Culture stand-ins: Kemmler uses `sylvanian_vampire` (peoples.md disclosed stand-in); Durthu, a Treeman, uses `wood_elf`.

## Canon that cannot be represented

- **Lifespans.** Age handling is not tuned for long-lived races, so birth dates were shortened to a prime-of-life age: Dwarfs (Thorgrim, Ungrim, Belegar, Barundin, Byrrnoth, Alrik, Brokk, Kazador, Kazran, Burlok) have canon ages of one to several centuries, shown as roughly 60 to 90. Gelt (centuries), Kemmler and Astragoth are shortened the same way. Undead, Elves and the Treeman (Vlad, Neferata, Settra, Khatep, Khalida, Kemmler, Orion, Durthu, Naestra, Arahan, every High Elf character (#10456), the Slann Mazdamundi, Xltloc, Huinitenuchli and Adohi-Tehga, the vampire Harkon, and from #12188 Morgiana le Fay and the Red Duke) are also set `set_character_immortal = yes`. **Decision for Chris:** whether Dwarfs should be immortal too, since age-based death would end their reigns far earlier than canon.
- **Heirs.** Katarin Bokha, Prince Luitpold (`REI`, #12136) and, from #12188, Isabeau (`COU`), Armand (`AQU`) and Cassyon (`PAR`) are heirs. Luitpold: the Total War tie-in *The Prince of Altdorf* (set 2502) gives Karl Franz a young son, WFRP4 a legitimised son of Maria-Luise von Walfen who is heir before 2505 (Wolfgang Holswig-Abenauer is Crown Prince only 2505-2512, so he is left out); his birth year 2492 is INVENTED. The crown itself passes by election (#12140), the heir inherits Reikland.
- **Bretonnia court (#12188).** Louen's birth 2465 is a disclosed liberty (ruling 27; canon c.2410, or c.2430 by "over seventy" in 2500). Seven dukes (Theodoric, Huebald, Adalhard, Chilfroy, Hagen, Folcard, Taubert) are named only by WFRP2 Knights of the Grail, written for c.2522, so their reigns in 2502 are dated by ruling 21, not by canon. Aquitaine and Parravon have random dukes of the house (no `historical`, traits or ideology; first name from the culture), with Armand and the infant Cassyon as heirs. The Red Duke rules Mousillon as Total War places him (canon has him at large); canon gives him no personal name, so he shows the crusade name "El Syf", is immortal and has an empty last name, so the engine draws no random one (the Mazdamundi fix). Morgiana is immortal (B6 p.77). No consort: the game has no slot. No Bretonnian general beyond Louen and the Red Duke, and no admiral (#12195).
- **Kislev court (#12084, Chris 2026-11-27).** KSV was retired (#12082): all seven Kislev characters sit under `KIS` (templates `KIS_*`, loc `WHCHAR_KIS_*`). Canon gives no birth year for any of them, so every birth year is INVENTED: Boris Bokha 2460 (57 in 2517, when canon has him die; the old template said 2455), Katarin Bokha 2493 (inferred from "four years old in 2497"; the old template said 2490), Ivan Petrovich Straghov 2450, Pitr Sergeyev 2475, Tordimir Lubovasyn 2465, Alexei Kovovich 2462, Bianca Ostovich 2470. Four of the seven are attested only later (Sergeyev 2515, Lubovasyn c.2522, Kovovich 2521, Ostovich c.2522) and appear as people who existed, never with their Storm of Chaos stories. Katarin's Ice Witch power is post-2517 canon and is not represented; #12089 owns any trait for it. Ulrika Magdova Straghov was left out here as possibly undead in 2502; #12455 (2026-12-02) adds her as a general from the start: canon has her mortal until Adolphus Krieger turns her c.2505 (inferred from Vampire Counts 8th ed. p.23), born 2484 (INVENTED, 18 at start), and her vampire life is never scripted.
- **Admirals.** One: Adalmann von Hopfberg, Sea Lord of the First Fleet (`REI`, #12136; WFRP4 Core p.277: senile and committed to the Great Hospice of Frederheim about 2500, the fleet running itself, so the `senile` trait is the canon state; birth 2430 INVENTED). He is created by `mapgen/generate_military_history.py` inside `REI`'s formations block (`names.REI.commanders` in `mapgen/config/military_history/formations.json`) and moved into the fleet with `transfer_to_formation`, so he has no entry in characters history. No other tag has a named canon admiral.
- **Canon skipped (no matching tag or not alive at 2502):** Luthor Huss, Valten, Josef Bugman, Gotrek, Arkhan the Black, Mannfred von Carstein (template held for #7820, his return arc; canon return 2505 IC), Drazhoath the Ashen (Black Fortress is not a tag), Crusher Zogoth (Broken Tooth; dead before 2502), Greasus Goldtooth (no `GGT` start tag), Merovech of Mousillon (2502 holder unclear), Ariel and Alarielle (no matching tag), Morvai (End Times only), Caradryan (takes no worldly orders), ULT (formable only, no characters). Invented rulers (no canon name): Thalorien Stormwatch (CHR), Aelindra Goldenwing (ELL), Mirithel Seaguard (FDW).
- **Mallobaude (#13361).** A general in Mousillon from the start (`MOU_mallobaude_template`, created in `common/history/characters/03_brettonia.txt`): INVENTED, Chris's design of 2026-12-10, since canon has him questing then. From 2517 (Bretonnia 6th ed. p.39) he overthrows whoever rules Mousillon and takes its throne as Duke (Wood Elves 8th ed. p.33). Birth 2477 INVENTED; his faith is the INVENTED `the_shattered_grail`; human for life, with no vampirism (Chris, 2026-12-10); the rumour that he is Louen's bastard stays rumour.
- **Conflict flagged:** Zhufbar's king is Barundin Stoneheart in the novel *Grudgebearer* and Morgrim Ironforge in WFRP 4th ed.; Barundin was used. Talabecland's Helmut Feuerbach is shown at game start as the army-book Elector; the earlier note that Lexicanum has him go missing late in 2512 is not supported by the sources read (#12136): WFRP4 has him Elector only from 2512 (Empire in Flames Companion), WFRP2 *Terror in Talabheim* p.49 (written for about 2522) has coup rumours, and nothing read has him missing.

## Seats another canon line fills differently (#12136)

The mod keeps the army-book Electors and the court Chris kept (2026-11-28); each kept seat has a WFRP4 line that differs, recorded here so a later pass does not take it for a mistake.

| Seat | Kept | Another canon line |
|---|---|---|
| Grand Theogonist, `REI` IG leader (devout) | Volkmar the Grim (army books, *The Prince of Altdorf* 2502) | WFRP4 *Empire in Ruins*: Yorri XV holds the seat until 2512 (left out) |
| Supreme Patriarch, `REI` IG leader (intelligentsia) | Balthasar Gelt | WFRP4: Thyrus Gormann until about 2512 (left out) |
| `MID` Ar-Ulric, IG leader (devout) | Emil Valgeir | WFRP4: Ar-Ulric is Jarrick until 2512 |
| `NLD`, `HOC`, `OSM` Electors | Theoderic Gausser, Aldebrand Ludenhof, Wolfram Hertwig (army books, *The Prince of Altdorf*) | WFRP4: Nordland, Hochland and Ostermark have no vote until 2512; Ostermark is a league under Maximilian Dachs |
| `OST` Elector | Valmir von Raukov | *The Prince of Altdorf*: a von Koenigswald impostor; *Drachenfels*: Maximilian to 2505 |
| `TAL` Elector | Helmut Feuerbach | WFRP4: Elector only from 2512; before him Gustav von Krieglitz, about twelve years old |
| `STI` Elector | Alberich Haupt-Anderssen | WFRP4: about five years old in 2502 |
| `AVE` Elector | Marius Leitdorf | WFRP2 *Sigmar's Heirs*, WFRP4: Ludmilla von Alptraum until his coup |
| `WIS` Elector | Emmanuelle von Liebwitz | *Forges of Nuln* p.9: her father Konstantin until 2503 |
| `REI` council | the three WFRP4 council members added (Immanuel-Ferrand, Lotte, Agatha) beside the army-book Volkmar and Gelt | WFRP4 says the Council of State is "unchanged since 2502": the court is mixed, each person marked by source. Left out for want of a free engine role: Yorri XV, Thyrus Gormann, Ullana Velten, Talene Feuerbach |
| `MAR` | the Staadtholder of 2512 | the office is chosen yearly from the Ten, so a 2502 tenure is an assumption |
| `LAU` | Queen Marrisith (2512 frame) | no other ruler is named |

## Cross-cutting notes for Chris

- Politicians are marked IG leaders with `set_as_interest_group_leader = yes` in `on_created`. That only works if the named interest group exists in the country at start; check any that do not.
- Vanilla keeps one `country_<tag>.txt` per country; this task asked for region files named like the country definitions, so that layout is used.
- State keys: the 89 renamed states now exist in `map_data/state_regions/` (main `0c544e9`), so every character carries a valid `home_region`.
- First and last names are loc keys (`WHCHAR_<TAG>_<slug>_first/_last`), so no entry touches `cultures_names_l_english.yml` or collides with vanilla names.
- `last_name` is omitted for characters with no attested surname (Skarsnik, Orion, Khatep and similar); the `default` template's `last_name = culture` may fill one in. Check in game.

## Check in `logs/error.log`

After loading with the mod, look for new lines naming `common/character_templates/*`, `common/history/characters/*` or `wh_characters_l_english.yml`:

- unknown trait, ideology, interest group, role or culture key;
- `home_region` or `create_character` errors (a first-start check that every `c:TAG ?=` resolves);
- `set_as_interest_group_leader` failing because the interest group does not exist in that country;
- a trait refused for a role (for example commander skills on ruler-only characters);
- missing loc for any `WHCHAR_*` key.
