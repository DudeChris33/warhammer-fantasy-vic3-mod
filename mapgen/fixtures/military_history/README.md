# Military history fixture (#12074)

Synthetic start for `generate_military_history.run_fixture_check`, run by `_selfcheck_military_history` in `mapgen/run_fixture.py --check`. `game/` mimics the mod's tree, `config/formations.json` the live config at small numbers, `expected/` the golden output (rewrite with `python mapgen/generate_military_history.py --update-fixture` after an intended change, and read the diff).

| Tag | Setup | What it pins |
|---|---|---|
| `AAA` | faction `strong` (weight 2), every tech (`line_infantry`, `standing_army`, `artillery`, `drydocks`); capital `STATE_DELTA`; owns DELTA and BETA (`region_west`) and EPSILON (`region_east`) | sizes by pops x weight (12 of 20); the last unlocked type of each group wins (`line_infantry`, `cuirassiers`, `cannon_artillery`); its 1-battalion share in `region_east` folds into the capital's region; 12 battalions split into two armies of 6 at `max_formation_battalions` 8; capital ships with `drydocks` |
| `BBB` | faction `plain`, `standing_army` only; owns ALPHA (with its port hub) and the non-hub slice of split GAMMA | irregular infantry and hussars; the artillery share goes to infantry; not in `navies`, so no fleet despite its port |
| `CCC` | faction `plain`, but an unevaluable effect leaves its techs **unresolved**; owns GAMMA's slice with the port hub | fails closed: irregular infantry only; its fleet sits in GAMMA's region (it owns the hub province) and has no capital ships |
| `DDD` | `decentralized`, owns ZETA | fields nothing; its `navies` row warns and is ignored |
| `UNO` | owns ETA | fields nothing |

`03_empty.txt` holds only DDD's and UNO's states, so its output is header-only. `water_strategic_regions.txt` names `STATE_ALPHA` on purpose: it must be skipped, or the state would sit in two regions. The `ZZZ` row in `config/` is a tag that does not exist (warning only).

The check also asserts the hard errors (a faction with no row, a mix not summing to 100, a row with no `source`, a listed navy left without a port hub, the recruitment cap, a screen ship type that needs a tech) and that `check_texts` catches hand-broken output (a tech-locked unit type, a state the tag does not own, an unknown region, a wrong total, unbalanced braces).
