"""Research-only adapter for French harness historical performance records.

This module accepts already-fetched Harness Racing API result objects. It does
not make network requests or write vendor data. Race and runner joins are
fail-closed: date, normalized racecourse, race number, distance and the complete
set of runner numbers must all agree. Horse names are never used for joining.
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from statistics import median
from typing import Any, Iterable

from src.matching.race_matcher import normalize_track

_KM_TIME_RE = re.compile(r"^(?P<minutes>\d{1,2}):(?P<seconds>\d{2}(?:\.\d+)?)$")


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed <= 0:
        return None
    if isinstance(value, float) and value != parsed:
        return None
    return parsed


def parse_km_time_seconds(value: Any) -> float | None:
    """Convert the provider's m:ss.t kilometre time to seconds per kilometre."""
    if not isinstance(value, str):
        return None
    match = _KM_TIME_RE.fullmatch(value.strip())
    if not match:
        return None
    minutes = int(match.group("minutes"))
    seconds = float(match.group("seconds"))
    if not math.isfinite(seconds) or seconds >= 60:
        return None
    total = minutes * 60.0 + seconds
    return round(total, 3) if total > 0 else None


def _provider_id(value: Any) -> str | None:
    if not isinstance(value, dict):
        return None
    identifier = value.get("id")
    return identifier.strip() if isinstance(identifier, str) and identifier.strip() else None


def _decimal_odds(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        odds = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return round(odds, 6) if math.isfinite(odds) and odds > 0 else None


def _race_identity(date: Any, track: Any, race_number: Any, distance: Any) -> tuple[str, str, int, int] | None:
    race_date = str(date or "").strip()[:10]
    normalized_track = normalize_track(track)
    number = _positive_int(race_number)
    metres = _positive_int(distance)
    if not race_date or not normalized_track or number is None or metres is None:
        return None
    return race_date, normalized_track, number, metres


def _adapt_race(race: Any) -> tuple[dict[str, Any] | None, str | None]:
    if not isinstance(race, dict):
        return None, "malformed_race"
    if race.get("country") != "FR":
        return None, "not_france"
    if race.get("status") != "result":
        return None, "not_a_result"
    if race.get("every_runner") is not True:
        return None, "incomplete_field"

    racecourse = race.get("racecourse")
    identity = _race_identity(
        race.get("date"),
        racecourse.get("name") if isinstance(racecourse, dict) else None,
        race.get("number"),
        race.get("distance_m"),
    )
    race_id = race.get("id")
    racecourse_id = _provider_id(racecourse)
    gait = str(race.get("gait") or "").strip().lower()
    runners = race.get("runners")
    if not isinstance(race_id, str) or not race_id.strip():
        return None, "missing_provider_race_id"
    if identity is None or racecourse_id is None:
        return None, "incomplete_race_identity"
    if gait not in {"trot", "monte", "pace"}:
        return None, "unsupported_or_missing_gait"
    if not isinstance(runners, list) or not runners:
        return None, "missing_runners"

    adapted_runners = []
    numbers: set[int] = set()
    for runner in runners:
        if not isinstance(runner, dict):
            return None, "malformed_runner"
        number = _positive_int(runner.get("number"))
        horse_id = _provider_id(runner.get("horse"))
        if number is None or horse_id is None:
            return None, "missing_runner_or_horse_identity"
        if number in numbers:
            return None, "duplicate_runner_number"
        numbers.add(number)

        status = str(runner.get("status") or "").strip().lower()
        if not status:
            return None, "missing_runner_status"
        place = _positive_int(runner.get("place"))
        start_distance = _positive_int(runner.get("start_distance_m"))
        shoes = runner.get("shoes") if isinstance(runner.get("shoes"), dict) else {}
        km_raw = runner.get("km_time")
        km_time = parse_km_time_seconds(km_raw)
        malformed_km = km_raw not in (None, "") and km_time is None

        adapted_runners.append({
            "number": number,
            "horse_id": horse_id,
            "driver_id": _provider_id(runner.get("driver")),
            "trainer_id": _provider_id(runner.get("trainer")),
            "km_time_seconds_per_km": km_time,
            "km_time_malformed": malformed_km,
            "final_win_odds_decimal": _decimal_odds(runner.get("odds")),
            "place": place,
            "status": status,
            "start_distance_m": start_distance,
            "shoes_front": shoes.get("front") if isinstance(shoes.get("front"), bool) else None,
            "shoes_back": shoes.get("back") if isinstance(shoes.get("back"), bool) else None,
            "sulky": runner.get("sulky") if isinstance(runner.get("sulky"), str) else None,
            "gear_changed": runner.get("gear_changed") if isinstance(runner.get("gear_changed"), bool) else None,
            "galloped": runner.get("galloped") if isinstance(runner.get("galloped"), bool) else None,
        })

    return {
        "identity": identity,
        "provider_race_id": race_id.strip(),
        "provider_racecourse_id": racecourse_id,
        "gait": gait,
        "off_utc": race.get("off") if isinstance(race.get("off"), str) else None,
        "runners": adapted_runners,
    }, None


def _historical_identity_index(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str, int, int], dict[str, dict[int, dict[str, Any]]]]:
    index: dict[tuple[str, str, int, int], dict[str, dict[int, dict[str, Any]]]] = defaultdict(dict)
    for row in rows:
        if not isinstance(row, dict):
            continue
        identity = _race_identity(
            row.get("date"), row.get("track"), row.get("race_number"), row.get("distance")
        )
        race_key = str(row.get("race_key") or "").strip()
        number = _positive_int(row.get("horse_number"))
        if identity is None or not race_key or number is None:
            continue
        runners = index[identity].setdefault(race_key, {})
        if number in runners:
            # A duplicate historical runner number makes this race unusable.
            runners[number] = {}
        else:
            runners[number] = row
    return index


def join_harness_races(
    api_races: Iterable[dict[str, Any]],
    historical_rows: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Join complete France API races to existing rows using strict race/runner keys."""
    history_index = _historical_identity_index(historical_rows)
    joined: list[dict[str, Any]] = []
    counters: Counter[str] = Counter()
    gait_counts: Counter[str] = Counter()

    for race in api_races:
        counters["races_seen"] += 1
        adapted, reason = _adapt_race(race)
        if adapted is None:
            counters[f"skipped_{reason}"] += 1
            continue
        counters["eligible_complete_result_races"] += 1
        identity = adapted["identity"]
        candidates = history_index.get(identity, {})
        if not candidates:
            counters["unmatched_races"] += 1
            continue
        if len(candidates) != 1:
            counters["ambiguous_races"] += 1
            continue

        race_key, historical_runners = next(iter(candidates.items()))
        if any(not value for value in historical_runners.values()):
            counters["invalid_historical_runner_roster"] += 1
            continue

        api_numbers = {runner["number"] for runner in adapted["runners"]}
        historical_numbers = set(historical_runners)
        if api_numbers != historical_numbers:
            counters["runner_number_set_mismatches"] += 1
            continue

        for runner in adapted["runners"]:
            base = historical_runners[runner["number"]]
            merged = dict(base)
            merged.update({
                "provider_source": "harness_racing_api",
                "provider_race_id": adapted["provider_race_id"],
                "provider_racecourse_id": adapted["provider_racecourse_id"],
                "provider_gait": adapted["gait"],
                "provider_off_utc": adapted["off_utc"],
                "provider_horse_id": runner["horse_id"],
                "provider_driver_id": runner["driver_id"],
                "provider_trainer_id": runner["trainer_id"],
                "provider_km_time_seconds_per_km": runner["km_time_seconds_per_km"],
                "provider_km_time_malformed": runner["km_time_malformed"],
                "provider_final_win_odds_decimal": runner["final_win_odds_decimal"],
                "provider_place": runner["place"],
                "provider_status": runner["status"],
                "provider_start_distance_m": runner["start_distance_m"],
                "provider_shoes_front": runner["shoes_front"],
                "provider_shoes_back": runner["shoes_back"],
                "provider_sulky": runner["sulky"],
                "provider_gear_changed": runner["gear_changed"],
                "provider_galloped": runner["galloped"],
            })
            joined.append(merged)
            gait_counts[adapted["gait"]] += 1
            counters["joined_runner_rows"] += 1
            if runner["km_time_seconds_per_km"] is not None:
                counters["joined_runner_rows_with_km_time"] += 1
            if runner["km_time_malformed"]:
                counters["malformed_km_time_values"] += 1
            if runner["final_win_odds_decimal"] is not None:
                counters["joined_runner_rows_with_final_odds"] += 1
        counters["joined_races"] += 1

    report = {
        "method": "strict_date_track_race_distance_and_full_runner_number_join",
        "provider": "harness_racing_api",
        "races_seen": counters["races_seen"],
        "eligible_complete_result_races": counters["eligible_complete_result_races"],
        "joined_races": counters["joined_races"],
        "unmatched_races": counters["unmatched_races"],
        "ambiguous_races": counters["ambiguous_races"],
        "runner_number_set_mismatches": counters["runner_number_set_mismatches"],
        "invalid_historical_runner_roster": counters["invalid_historical_runner_roster"],
        "joined_runner_rows": counters["joined_runner_rows"],
        "joined_runner_rows_with_km_time": counters["joined_runner_rows_with_km_time"],
        "joined_runner_rows_with_final_odds": counters["joined_runner_rows_with_final_odds"],
        "malformed_km_time_values": counters["malformed_km_time_values"],
        "gait_runner_rows": dict(sorted(gait_counts.items())),
        "skipped": {
            key.removeprefix("skipped_"): value
            for key, value in sorted(counters.items())
            if key.startswith("skipped_")
        },
    }
    return joined, report


def build_prior_km_time_features(
    joined_rows: Iterable[dict[str, Any]],
    *,
    lookback: int = 5,
    max_distance_delta_m: int = 200,
) -> list[dict[str, Any]]:
    """Compute strictly pre-race km-time features; same-day races are excluded."""
    if lookback <= 0 or max_distance_delta_m < 0:
        raise ValueError("lookback must be positive and max_distance_delta_m non-negative")

    rows = [row for row in joined_rows if isinstance(row, dict)]
    by_horse: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        horse_id = str(row.get("provider_horse_id") or "").strip()
        if horse_id:
            by_horse[horse_id].append(row)

    output = []
    for target in rows:
        horse_id = str(target.get("provider_horse_id") or "").strip()
        target_date = str(target.get("date") or "")[:10]
        target_gait = str(target.get("provider_gait") or "").strip().lower()
        target_distance = _positive_int(target.get("distance"))
        if not horse_id or not target_date or not target_gait or target_distance is None:
            continue

        prior_starts = []
        for past in by_horse.get(horse_id, []):
            past_date = str(past.get("date") or "")[:10]
            past_distance = _positive_int(past.get("distance"))
            if (
                past_date
                and past_date < target_date
                and str(past.get("provider_gait") or "").strip().lower() == target_gait
                and past_distance is not None
                and abs(past_distance - target_distance) <= max_distance_delta_m
                and str(past.get("provider_status") or "").lower() not in {"scratched", "declared"}
            ):
                prior_starts.append(past)
        prior_starts.sort(
            key=lambda row: (str(row.get("date") or "")[:10], str(row.get("provider_off_utc") or "")),
            reverse=True,
        )
        prior_timed = [
            float(row["provider_km_time_seconds_per_km"])
            for row in prior_starts
            if (
                row.get("provider_status") == "finished"
                and isinstance(row.get("provider_km_time_seconds_per_km"), (int, float))
                and math.isfinite(float(row["provider_km_time_seconds_per_km"]))
            )
        ][:lookback]

        output.append({
            "race_key": target.get("race_key"),
            "horse_number": target.get("horse_number"),
            "provider_horse_id": horse_id,
            "prior_same_gait_distance_starts": len(prior_starts),
            "prior_timed_starts_last_lookback": len(prior_timed),
            "prior_km_time_latest_seconds_per_km": prior_timed[0] if prior_timed else None,
            "prior_km_time_median_last_lookback": round(median(prior_timed), 3) if prior_timed else None,
            "prior_km_time_best_last_lookback": min(prior_timed) if prior_timed else None,
            "history_cutoff_policy": "strictly_earlier_calendar_date_same_gait_within_distance_band",
        })

    return output
