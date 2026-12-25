# Race-Shape Tracking Data: Acquisition and Integration Plan

**Status:** blocked pending a lawful, usable sample  
**Audit date:** 2026-12-25  
**Related implementation:** `src/model/race_shape_readiness.py`  
**Current gate:** `blocked_no_direct_pace_evidence`

## 1. Why this work is required

The latest V3 evidence workflow audited 1,948,407 historical training horse records and 24,431 structured-program horse records. It found zero records with explicit evidence for each of:

- running style;
- early speed;
- sectional times;
- in-running positions; and
- speed figures.

The current historical dataset is useful for form and result modelling, but it cannot support a measured race-shape model. Finishing positions and narrative comments must not be relabelled as sectional or in-running measurements.

## 2. Candidate source: McLloyd / France Galop

McLloyd publicly describes a tracking-data service for France Galop flat and jumps races:

- 36 French racecourses are listed as covered;
- historical tracking is advertised from January 2021, with 20,000+ races;
- Full tracking is described as 10 Hz with 35+ indicators, including speed, acceleration, GPS position, ranking, gaps, distance and stride indicators;
- Sectional tracking is described in 100 m or 200 m segments, including average speed, section time, rank at segment end, gap to leader, places gained/lost and actual distance;
- delivery options include live JSON, post-race JSON files and historical access.

Official product pages:
- https://shop.mclloyd.com/donnees-brutes-api/
- https://mclloyd.com/horse-racing-data/

France Galop has also publicly described sectional timing reports and tracking reports for selected flat-racing meetings:
- https://www.france-galop.com/fr/content/les-chronos-partiels-en-un-clic
- https://www.france-galop.com/fr/content/les-chronos-partiels-du-mardi-33-chantilly

### Scope limitation

The documented McLloyd / France Galop partnership covers **flat and jumps (galop)**. It is not evidence of coverage for French harness/trot races. Any imported records must carry their discipline and source coverage; galop data must never be used as if it were trot data.

### Commercial and licence caution

McLloyd's published terms state that access beyond any trial requires a subscription, with a six-month minimum commitment unless otherwise agreed. The terms page lists historical prices dated 1 January 2021, including €500/month for historical Sectional database consultation and €1,000/month for Full database consultation; these are dated reference prices, **not a verified current quote**. Historical database consultation is described as read-only with no download in those offers.

The terms also describe personal/private use restrictions, prohibit redistribution, and require prior express written permission for certain research extracts. They state that an operator making French-race betting available must already be under contract with PMU. The exact proposed private research and model use must be confirmed in writing with McLloyd before any subscription, extraction or integration.

No paid plan is approved by this document. Obtain a current written quote, sample file, complete schema/units, coverage list, permitted-use confirmation and cancellation terms first.

## 3. Low-cost acquisition order

1. **Inspect official public France Galop tracking reports** where accessible without bypassing access controls. Start with a small, manually verified sample from covered flat/jumps meetings.
2. **Request a sample and current terms from McLloyd** only if public reports do not provide a sufficiently structured and reusable sample. Ask specifically about a short trial, sample JSON, historical export rights, research/model-training rights, price, six-month commitment and whether a private non-commercial project is permitted.
3. **Keep trot coverage as a separate research track.** Do not assume the France Galop source fills the trot gap. Identify a lawful trot-specific source and verify its actual sectional/in-running fields before building an adapter.
4. Do not scrape authenticated interfaces, evade access controls, reuse another account, or commit licensed raw tracking files to this public repository.


## 3A. Trot-specific candidate: turf.bzh chronos API

A current third-party API documentation page advertises a separate dataset for French harness and mounted trot. This is a better discipline match for the trot side of this project than the France Galop / McLloyd archive, but it is **not** a sectional-position feed.

Documented claims and limits:

- Per-runner trot results are available from **2025-02-01**.
- The documentation reports 400,388 starters across 34,948 races as of 2026-11-30.
- The `chronos` endpoints provide realized kilometre reduction, total elapsed time, race distance, runner's start distance, handicap/back-distance (`recul_m`), shoeing, blinkers, finish place and incident.
- The provider explicitly says disqualified, stopped and non-runner horses may have no time/reduction and are identified by an incident field.
- The documentation lists course/day/horse-history endpoints and CSV output.
- These are post-race realized performance fields. The docs do **not** establish intermediate sectional times or positions in the pack. Do not count them as sectional/in-running evidence in the race-shape readiness gate.

Documentation:
- https://www.turf.bzh/api-docs.php
- https://www.turf.bzh/api-licence.php

### Potential research value

If a lawful sample becomes available, these fields could support a separate **trot performance-history** challenger: time/reduction trends, distance and handicap-adjusted performance, equipment changes, and incident-aware form. Every feature for a target race must be calculated only from races completed before that target race's off time. Missing times for disqualified/stopped/non-runners must remain missing and must not be treated as slow performances.

This can improve the horse-form evidence without pretending to solve in-running race shape.

### Access and licence status

The provider's API licence page currently says new licence sales are temporarily suspended. It advertises a seven-day sample without an account or API key; the paid API licence is listed at €49.90 once and requires an active Premium subscription from €14.90/month. These are the page's current displayed terms, not a purchase recommendation.

The same page says API keys are personal, usage is private and non-commercial, and raw data may not be shared or redistributed; it says aggregated results may be published. Confirm the current terms before use. Do not place keys, raw exports or licensed data in this public GitHub repository.

**Current decision:** record turf.bzh as a candidate for trot post-race performance enrichment only. Do not claim it supplies pace-section ranks, and do not build a production connector until access is available and the sample, schema, usage rights and retention terms have been checked.


## 3B. Trot-specific candidate: Harness Racing API

The provider's current documentation describes a multi-country trot/pace API with France listed from 1981. It exposes stable provider IDs for horses, drivers and trainers, race distance/start method/gait, runner status, kilometre time and (on paid plans, where held) final win odds. Its Archive plan is described as providing the historical archive and final prices where available.

Relevant documentation:
- https://harnessracingapi.com/
- https://harnessracingapi.com/documentation
- https://harnessracingapi.com/documentation/archive-results
- https://harnessracingapi.com/documentation/race-runners
- https://harnessracingapi.com/documentation/coverage
- https://harnessracingapi.com/pricing
- https://harnessracingapi.com/terms

### Important France-specific coverage limitations

The published runner-field documentation reports, across the stated French history, approximately:
- official place: 57% of runners;
- kilometre time: 41%;
- final win odds: 53%;
- starting post: 12% (France from 2005);
- start distance: 11% (France from 2012);
- shoes: 14% (France from 2023).

These are historical coverage figures, not guaranteed coverage for each recent season. The API's `/v1/coverage?country=FR` endpoint is explicitly designed to report field coverage season by season. We must inspect 2024, 2025 and 2026 individually before deciding whether the archive is useful.

### Not a French in-running tracking source

The API schema includes a race-level `sectionals` field, but its documented coverage is for the United States, Canada and selected Australian jurisdictions, with split-time text for Finland. Runner-level `calls` (in-running positions and gaps) are documented for Australia, Canada and the United States. The published field coverage does not establish those fields for France. Do not treat French kilometre times or finish order as in-running sectionals.

### Pricing and permitted use

The provider's pricing page currently displays these euro prices:

| Plan | Monthly | Relevant access |
|---|---:|---|
| Free key | €0 | Yesterday's results only; 100 calls/day; actual odds values are empty |
| Live | €43.99 | Today's cards/results, last 30 days and pre-off prices |
| Archive | €70.99 | Full historical archive and final win prices where held |
| Complete | €106.99 | Live + Archive, including historical and available pre-off prices |
| Analyst | €160.99 | Complete plus 29 statistics endpoints |

The provider says France history starts in 1981. For a **2024–2025 historical training + 2026 holdout using final prices**, Archive is the relevant lower-cost tier. Complete is needed if we decide to use historical pre-off price observations too. Archive does not include pre-off price history; Live only covers the recent 30 days. Prices are those displayed on the provider's page when checked on 2026-12-25 and may change.

The provider's terms were last updated 2026-12-24. They explicitly allow users on any plan, including the free key, to store data they retrieve and train their own models on it. They prohibit reselling, bulk redistribution or republishing the raw data, rebuilding the provider's database, or using the data to build a competing product. Keep the API key private and never commit raw licensed provider data to this public repository. The permission for this project's intended use appears consistent with private model research; confirm directly with the provider before turning it into a public or commercial racing-data product.

### Integration decision

A **free-key coverage audit** is the next low-risk check: the documented coverage endpoint is available on the free key, so inspect the 2024–2026 France field rates before considering an Archive subscription. The coverage audit must not download the full archive, expose credentials, or change model/staking gates.

If coverage is adequate, the API may be evaluated as a trot form/market enrichment source. It still does not close the French in-running race-shape gap. Only use time, odds, IDs and other fields after checking each field's season-level coverage and matching provider IDs to the repository's race/runner identities without ambiguous joins.


## 3C. Live coverage audit results (2026-12-25)

The free-key coverage-only workflow completed successfully on 25 December 2026:

- GitHub Actions run: https://github.com/Sirkings14/horse-racing-machine/actions/runs/51852715145
- Run ID: `51852715145`
- France coverage endpoint: `/v1/coverage?country=FR`
- The run returned all three requested seasons: 2024, 2025 and 2026.

### Provider-reported coverage

| Measure | 2024 | 2025 | 2026 (year to date) |
|---|---:|---:|---:|
| Meetings held | 1,512 | 1,504 | 1,478 |
| Races held in archive | 11,227 | 11,190 | 10,991 |
| Races expected | 11,631 | 11,556 | Not final |
| Results held | 11,168 | 11,162 | 10,923 |
| Partial result cards | 17 | 7 | 8 |
| Starters | 79,170 | 78,056 | 75,195 |
| Starters without km time | 2,634 | 2,640 | 3,189 |
| `fields_pct.km_time` | 53.2% | 52.5% | 51.2% |
| `fields_pct.odds` (final win price) | 61.7% | 60.8% | 59.8% |
| `pre_off_prices_pct` (races/results) | 39.2% | 36.9% | 40.5% |

### Derived denominator-specific measures

The coverage documentation defines `starters_no_km` as actual starters without a kilometre time, while `fields_pct.km_time` is a separate percentage of runner records. Keep the two measures separate.

From the reported starter counts:

| Measure | 2024 | 2025 | 2026 (year to date) |
|---|---:|---:|---:|
| Starters with km time | 76,536 | 75,416 | 72,006 |
| Starter-only km-time availability | 96.7% | 96.6% | 95.8% |
| Races held / races expected | 96.5% | 96.8% | Not final |
| Complete result cards / results | 99.85% | 99.94% | 99.93% |

These figures make the French trot history promising for realized kilometre-time form modelling. They do not prove that every historical race has every runner, complete odds or clean identifiers. The archive must still be sampled and runner/race joins validated before training.

The price opportunity is more limited: final odds are present on about 60% of runner records, while races with a price before the off account for about 37–41% of results. The historical odds guide says French races since 2014 mostly have one pre-off price from about 30 minutes before the off, plus the final price; this is not a dense, continuous market tape. Use only race/runner records with verified timestamps and a complete comparable field for market benchmarking.

The published runner schema says French `calls` (in-running positions and gaps) are not held, and the API does not establish French sectional splits. Therefore, this source can support **trot form and partial market evidence**, but does not remove the existing race-shape evidence block.

### Access limitation

The successful run used the free key only for coverage metadata. The provider's current documentation says the free key does not return historical final odds, while archive history beyond the recent period requires a paid Archive, Complete or Analyst plan. Pre-off odds history is a separate plan feature; Archive alone does not provide odds-history reads. No paid plan has been selected or approved.


## 3D. Free-key sample validation path

The provider's free key can read all French races from the previous racecourse-local day via `GET /v1/results/yesterday?country=FR`, with up to 50 races per page and cursor pagination. Each race can include stable provider race/racecourse/meeting identifiers, gait, date, off time, `every_runner`, `field_quality`, and runner rows with horse/driver/trainer IDs, place, status and kilometre time.

The free key explicitly returns runner `odds`, `market.odds` and `pools` values as null, so it cannot build a market benchmark. However, the race-level `field_quality.odds` counter is availability metadata and can be non-zero even when the plan hides the actual price values. Keep that provider-side coverage counter separate from odds values returned to the free key. Race-level `sectionals` examples are documented for other jurisdictions; the France sample must be checked rather than assumed to contain them.

### Repository implementation

- `scripts/audit_harness_france_yesterday.py` fetches only the previous racecourse-local day for France.
- It follows the provider cursor for at most five pages (maximum 250 race rows) to keep within the 100-call daily free-key limit and stop safely if pagination remains incomplete.
- It prints aggregate-only metrics: race counts by gait/status, whole-field flags, runner ID/time completeness, field-quality totals, sectionals/calls presence and race/runner count consistency.
- It does not print race/horse/driver/trainer names or IDs, write raw records to disk, commit vendor data, or emit API credentials.
- `.github/workflows/harness_france_yesterday_audit.yml` runs the local tests and the aggregate audit. It uses only the existing `HARNESS_RACING_API_KEY` Actions secret.


### First verified France sample (racecourse-local day 2026-12-24)

The first automatic sample audit ran successfully after PR #100 merged:

- Actions run: https://github.com/Sirkings14/horse-racing-machine/actions/runs/51854195206
- 9 result races returned in one page; pagination was complete.
- All 9 race IDs were unique and present; all 9 had `every_runner=true`.
- Gaits: 6 trot and 3 mounted trot (`monte`).
- 123 runner rows; 100% had horse IDs, driver IDs, trainer IDs and runner numbers.
- 89/123 runner rows carried a kilometre time (72.4% for this particular day).
- 61.8% of runner rows had an official place; statuses must still be retained for non-finishers and other no-place cases.
- No runner had a non-null `calls` field; no race had non-null `sectionals`.
- Actual runner `odds` value coverage and `market.odds` value coverage were both 0% on the free key.
- Race-level and runner-row counts matched in all 9 races.

The sample's `field_quality.odds` counter reported 122 of 123 runners (99.2%) as having a provider-side final-price record. This is **not** a free-key odds feed: actual runner `odds` and `market.odds` remain hidden/null on the free plan. The audit now reports the provider-side availability counter separately from visible odds values.

This one-day smoke test is enough to validate stable provider IDs and the structure of the French result payload. It does not establish multi-year matching, sectional data or profitability.

The sample is a schema/quality smoke test, not a historical training dataset. One day cannot validate 2024–2025 historical coverage or economic performance. Do not use this sample to claim a predictive or betting edge.


## 3E. Research-only adapter for historical trot form

The repository now includes `src/model/harness_trot_performance.py` and synthetic regression tests.

### What it does

- Accepts already-fetched Harness Racing API result objects; it does not call the provider or write vendor records.
- Parses the provider's `m:ss.t` kilometre time into seconds per kilometre.
- Joins an API race to the existing historical participant rows only on exact date, normalized racecourse, race number and distance.
- Then requires the complete set of runner numbers to match exactly. It rejects ambiguous race identities, incomplete fields, duplicate runner numbers and runner-set mismatches.
- Carries the provider's stable horse, driver and trainer IDs into the in-memory joined records. It does not use horse names as join keys.
- Keeps `trot`, `monte` and `pace` as separate gait cohorts.
- Builds a small set of prior-performance features from earlier same-horse, same-gait starts within 200 metres of the target distance: prior timed-start count, latest time, median and best time over the last five eligible starts.

### Leakage policy

The feature builder uses only races on a **strictly earlier calendar date** than the target race. It deliberately excludes all same-day races, even where an off-time is available, to avoid uncertain sequencing and accidental same-day leakage. Only prior starts with status `finished` and a valid kilometre time contribute to the time statistics. Disqualified, pulled-up, fell, scratched and declared statuses remain distinct; they are not silently converted into slow times.

### Offline archive importer

The provider documents a year-at-a-time NDJSON.GZ archive export for a country. The repository now includes `scripts/build_harness_trot_private_features.py`, which reads legally obtained `.ndjson.gz` or JSON exports from disk; it makes no API calls and uses no key.

After obtaining a permitted Archive export for France, the intended local command is:

```bash
python scripts/build_harness_trot_private_features.py --archive-files /path/to/france-2024.ndjson.gz /path/to/france-2025.ndjson.gz /path/to/france-2026.ndjson.gz
```

The script reads the existing `data/dataset/training_dataset_clean.json`. If that file is not present in the local checkout, build it first with `python scripts/build_historical_dataset.py`.

The script writes only to `data/private_vendor/harness_trot/`, which is now in `.gitignore`. It produces compressed joined runner history, a separate prior-time feature file and an aggregate join report. It does not copy the original archive export into the output directory.

Final win odds, when present in the Archive response, are preserved in a dedicated `provider_final_win_odds_decimal` field and counted in the coverage report. They are **not** included in the prior-performance feature builder; they will be reserved for a separate market benchmark, never fed into the horse's pre-race prediction for the same race. Archive has final prices where held; historical pre-off prices are a Complete/Analyst feature.

### What it does not do

- It does not write a training dataset, train a model, change V3/V4/V5, or modify the economic/NO BET gates.
- It does not claim that kilometre times are sectional splits or in-running positions.
- It does not fuzzy-match tracks or match horses by name. Unmatched/ambiguous records are rejected rather than guessed.
- It is not yet validated against a multi-year authentic Archive export. The free-key one-day smoke test cannot establish that.

### Next validation gate

When a permitted historical export is available in a private working environment, run the adapter and inspect:
1. joined race rate by season, track and gait;
2. exact runner-number set agreement and unmatched/ambiguous rates;
3. km-time coverage after joins and malformed-time rate;
4. horse/driver/trainer stable-ID reuse across starts;
5. chronology and no same-day look-ahead.

Only after those checks pass should a separate 2024–2025 training / 2026 evaluation challenger be built. Keep the existing model and market baseline as comparators, and require calibrated out-of-sample improvements before promotion.


## 3F. turf.bzh seven-day free sample: timestamped market data

The current turf.bzh API documentation provides a public seven-day sample ZIP, free to download without an account or API key:

- Sample dates: **30 November–6 December 2026**.
- 415 races across all disciplines; the trot-only chronos file contains trot results.
- 4,841 runners/partants.
- 89,647 timestamped win-odds observations.
- The ZIP includes daily `partants`, `resultats`, `rapports`, `chronos`, `fil_direct`, and `cotes_historique` JSON/CSV files, plus `schema.json`, `manifest.json` and checksums.
- Published ZIP SHA-256: `feabff065c764d4cda18845ee2f3877c94076c1f8fae13b0308de689268d131a`.

Official documentation and download:
- https://www.turf.bzh/api-docs.php (section “Échantillon gratuit”)
- ZIP download link shown on that page: https://www.turf.bzh/api-modeles.php?dl=echantillon
- Terms: https://www.turf.bzh/cgv.php (Article 18, Licence API)

### What makes this sample useful

The odds history is materially richer than the Harness Racing API free-key sample: it contains a timestamp for each Simple Gagnant quote and distinguishes:
- `masse`: `point_de_vente` versus `en_ligne`;
- `operateur`: PMU retail, PMU Play and ZEturf;
- `finale`: the provider's final-price marker.

The collection began on 25 November 2026 for the three operators. The provider says its sample collector's cadence varies by time to off: roughly 30–35 minutes when more than two hours out, about 15 minutes between two hours and 30 minutes, then 5–10 minutes to the start. Earlier notes about “every five minutes” must not be interpreted as a uniform interval. The full historical odds series starts only on 27 July 2026 and cannot be reconstructed before then.

The separate `chronos` dataset is for trot, one row per runner, with realized kilometre reduction (`reduction_s`), total time (`temps_s`), race distance, runner's start distance, handicap/back-distance, shoeing, blinkers, finish place and incident. These are **post-race results**, not intermediate sectional times or in-running pack positions. The source therefore offers a stronger market-movement sample and useful trot performance history, but it still does not unlock the race-shape gate.

### Licence and use boundary

The sample page specifies personal evaluation only and prohibits commercial use or redistribution. The current CGV (26 November 2026), Article 18.3–18.4, says API access is private/non-commercial; raw data may be downloaded, retained and used for personal analysis, tests and training one's own models; aggregate results may be published only when they do not reproduce or permit reconstruction of the underlying data. The vendor states that no commercial API licence is offered. The one-time API licence sale is currently suspended and requires an active Premium subscription. Do not use this source for a commercial service, share the raw ZIP, share keys, commit raw files or publish reconstructable horse/runner/odds rows.

### Repository audit tool

The repository now includes `scripts/audit_turf_bzh_sample.py`. It:
- reads the user-downloaded ZIP in place and validates its ZIP integrity and published SHA-256;
- reads the three **combined root CSVs** (`partants.csv`, `chronos.csv`, `cotes_historique.csv`) that the official sample ZIP documents as all seven days concatenated; if a combined root file is absent, it fails rather than silently auditing only the first daily folder;
- joins each row on date + course code + hippodrome + runner number, because the provider warns that an `R1C1` code may be reused by another meeting on the same date;
- checks trot reduction/time coverage, odds timestamps, operator/mass splits, exact declared-field snapshot completeness and read intervals;
- compares quote timestamps with scheduled off times only where that time is actually present; otherwise it labels pre-off status unknown;
- emits aggregate counts and column headers only, never horse/driver names or identifiers;
- writes the report solely to `data/private_vendor/turf_bzh/sample_audit_report.json`, which is covered by the existing git-ignore rule.

Run locally from the repository root after downloading the ZIP from the official documentation page:

```bash
python scripts/audit_turf_bzh_sample.py --sample-zip "$env:USERPROFILE\Downloads\turf-bzh-sample.zip"
```

No ZIP, raw data, API key or extracted file belongs in GitHub. Share only the aggregate report if we need to review it together.

### Evaluation decision

Treat the 7-day sample as a **market-data and ingestion proof-of-concept**, not a profitability test. It can test whether quote streams are complete, correctly time-stamped, comparable across PMU retail/PMU Play/ZEturf, and linkable to the declared runners. The sample is too short to support a robust market-edge claim. If the parser passes, use the documented personal-use boundaries and the available historical data to define a chronological, private evaluation; keep a separate untouched holdout and do not promote from the sample itself.

## 4. Required intake contract before model use

A source sample is not ready for modelling until it supplies, or can be lawfully mapped to, all of the following:

- stable race identity: date, course, meeting/race number and discipline;
- stable runner identity: official runner number and a verified link to the declared runner;
- segment identity: segment distance or timestamp, with documented units and direction;
- measured sectional time and/or speed;
- position/rank at the segment and, where available, gap to leader;
- source name, source record ID, retrieval time and licence/usage reference;
- explicit missingness and coverage indicators.

The public McLloyd page shows a partial example with fields such as `NumP`, `Dcle`, `SectionalDistance`, `VmoySection`, `Vmax`, `PosC` and `RankSection`. This is not a complete schema. Do not write a production parser against field names or units until the vendor supplies the full documentation and an authentic sample.

## 5. Integration and validation gates

Once a permitted sample is available:

1. Preserve the original source file outside Git; record a checksum and source metadata.
2. Build a parser that maps only documented fields and units into a canonical internal representation.
3. Reject ambiguous race/runner joins. Never join on horse name alone where an official runner number and race identity are available.
4. Validate unique runner/segment keys, monotonic segment ordering, plausible units, complete-field consistency and source coverage.
5. Keep galop flat, galop jumps and trot as separate cohorts unless a later study demonstrates valid cross-discipline transfer.
6. Add parser fixtures using synthetic examples and at least one vendor-approved sample with identifying details removed where permitted.
7. Re-run the readiness audit. Only measured, correctly joined sectional and in-running evidence counts.
8. Train chronologically (for example, 2024–2025) and evaluate on later unseen races (for example, 2026). Compare against both the existing model and market baseline on the same eligible races.
9. Report calibration, sample size, coverage by track/distance/discipline, and failure cases. Do not promote on top-hit rate alone.
10. Keep the economic/price evidence gate and NO BET guard unchanged until independently verified pre-race prices, settlement and out-of-sample economic validation are sufficient.

## 6. Exit criteria

Race-shape modelling may begin only when the readiness audit reports adequate direct evidence for both sectional times and in-running positions in a clearly defined cohort. A small proof-of-concept sample can validate the parser, but it cannot justify production promotion or a betting edge.

**Decision today:** do not train a pace model from the current results/program dataset. First obtain a lawful, schema-documented, discipline-matched tracking sample.
