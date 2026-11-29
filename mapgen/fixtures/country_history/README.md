# Fixture: starting-country data linter

Synthetic miniature of the game data `mapgen/validate_country_history.py` reads (4 law groups, 9 laws, 4 IGs, 4 techs, two starting-technology presets named like the real ones, 10 government types, 16 country definitions on real culture ids, one scripted effect per `effect_native_conscription_N` the fixture knows (3 and 10)) plus `data/starting_tech_extras.json` plus a fixture tag registry and four region files:

| File | Exercises |
|---|---|
| `data/00_test.json` | The valid path: baseline, a `profile` with an election, tag overrides with `justify`, a good extra (`starting_tech_extras.json`), a decentralized owner with a valid `native_conscription` (FXP, #10182), the "government trigger not evaluable without a country definition" warning (FXC), and a tag-gated government type (FXW, #12083), and two start companies on FXA, one dated and one with `established: null` (#12148; types in `game/common/company_types/00_test.txt`) |
| `data/01_bad.json` | Every tag-level error class: unknown ids, several laws in a group, locked laws (by preset tech and by `unlocking_laws`), disallowed pairs, wrong government type, extras that are unknown, lack a prerequisite or are keyed on a formable, formable/unregistered/wrong-region/missing tags, malformed elections, `justify` bookkeeping, and `native_conscription` out of range (FXS), with no matching scripted effect (FXT), on a non-decentralized owner (FXR) or missing on a decentralized one (FXQ), and every `companies` error (#12148): an unknown type, an unowned home state, a date after the start or malformed, a type listed twice, an entry missing a key (FXH), an empty list (FXI) |
| `data/02_bad_baseline.json` | Baseline errors: missing law group, stray removed tech fields (`unknown field`), empty `ruling_igs`, missing `why`, `companies` on a baseline (tag-level only) |
| `data/03_dupe_key.json` | A duplicate JSON key |
| `data/profiles.json` | A full shared profile (`republic`) and an incomplete one (the full-package error) |
| `data/dormant/` | A file that is not even valid JSON and must be ignored |
| `ownership.json` | A miniature `state_ownership.json` (owners, one split state, a placeholder state): the owners-only gate and the owned-state count |
| `game/common/history/diplomacy/00_subjects.txt` | One protectorate (subject status for `is_subject_type`) |

`expected/report.txt` is the committed golden validator report (byte-for-byte, `-text` in `.gitattributes`). `run_fixture.py --check` fails if the report drifts, if the run is not deterministic, if any error class in `COUNTRY_HISTORY_NEEDLES` stops being reported, or if `00_test.json` is rejected. After an intentional linter change: `python mapgen/run_fixture.py --update-country-history`, then review the diff.

The government type is computed (first `common/government_types` entry that passes), and `run_fixture.py` asserts the picks from `--dump-resolved`: FXA `gov_kingdom` (shadows `gov_absolute_kingdom`), FXB `gov_free_city` (owned-state count), FXE `gov_protected` (subject status), FXM `gov_tribal`, FXN `gov_scripted`, FXP `gov_kingdom`, FXW `gov_fx_gated` (a tag gate, #12083: `exists = c:X` is true when X owns land, `c:X ?= this` when the evaluated tag is X, and a false `exists` for a non-owner under `NOT`; every other tag's pick is unchanged, so FXA still reads `gov_kingdom`), FXC undecidable and FXO matching nothing (an error).
