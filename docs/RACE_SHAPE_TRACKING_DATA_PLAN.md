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
