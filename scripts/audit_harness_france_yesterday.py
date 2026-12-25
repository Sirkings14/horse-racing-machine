#!/usr/bin/env python3
"""Audit one free-key day of French harness results without retaining raw data.

Reads /v1/results/yesterday?country=FR. Only aggregate counts are printed;
race, horse, driver and trainer names/IDs and raw response bodies are never
written to disk or emitted to the Actions log.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API_ROOT = "https://api.harnessracingapi.com/v1/results/yesterday"
PAGE_SIZE = 50
MAX_PAGES = 5


def _nonempty_object_id(value: Any) -> bool:
    return isinstance(value, dict) and isinstance(value.get("id"), str) and bool(value["id"].strip())


def _count_nonempty(values: list[Any]) -> int:
    return sum(value is not None and value != "" for value in values)


def summarize_races(races: list[dict[str, Any]], pages_read: int, pagination_complete: bool,
                    provider_total: int | None) -> dict[str, Any]:
    """Return aggregate-only evidence; never return source names or identifiers."""
    race_ids = [race.get("id") for race in races]
    unique_race_ids = {value for value in race_ids if isinstance(value, str) and value}
    gait_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    dates = sorted({str(race.get("date")) for race in races if race.get("date")})
    runner_rows: list[dict[str, Any]] = []
    field_quality_totals: Counter[str] = Counter()
    field_quality_races = 0
    every_runner_true = 0
    every_runner_false = 0
    every_runner_unknown = 0
    racecourse_ids_present = 0
    racecourse_ids_total = 0
    sectionals_present = 0
    race_runner_count_mismatches = 0

    for race in races:
        gait = race.get("gait")
        gait_counts[str(gait) if gait else "unknown"] += 1
        status = race.get("status")
        status_counts[str(status) if status else "unknown"] += 1

        if race.get("every_runner") is True:
            every_runner_true += 1
        elif race.get("every_runner") is False:
            every_runner_false += 1
        else:
            every_runner_unknown += 1

        if race.get("sectionals") not in (None, {}, []):
            sectionals_present += 1

        racecourse_ids_total += 1
        if _nonempty_object_id(race.get("racecourse")):
            racecourse_ids_present += 1

        runners = race.get("runners")
        if not isinstance(runners, list):
            runners = []
        runner_rows.extend(row for row in runners if isinstance(row, dict))

        quality = race.get("field_quality")
        if isinstance(quality, dict):
            field_quality_races += 1
            for key in ("runners", "post", "driver", "trainer", "km_time", "odds", "prize"):
                value = quality.get(key)
                if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                    field_quality_totals[key] += value
            expected = quality.get("runners")
            if isinstance(expected, int) and expected >= 0 and expected != len(runners):
                race_runner_count_mismatches += 1

    def pct(numerator: int, denominator: int) -> float | None:
        return round(100.0 * numerator / denominator, 1) if denominator > 0 else None

    total_runners = len(runner_rows)
    horse_ids = [row.get("horse", {}).get("id") if isinstance(row.get("horse"), dict) else None for row in runner_rows]
    driver_ids = [row.get("driver", {}).get("id") if isinstance(row.get("driver"), dict) else None for row in runner_rows]
    trainer_ids = [row.get("trainer", {}).get("id") if isinstance(row.get("trainer"), dict) else None for row in runner_rows]
    runner_numbers = [row.get("number") for row in runner_rows]
    km_times = [row.get("km_time") for row in runner_rows]
    calls = [row.get("calls") for row in runner_rows]
    last_quarter_values = [row.get("last_quarter_s") for row in runner_rows]
    finish_times = [row.get("finish_time_s") for row in runner_rows]
    odds_values = [row.get("odds") for row in runner_rows]
    market_odds_values = [
        row.get("market", {}).get("odds") if isinstance(row.get("market"), dict) else None
        for row in runner_rows
    ]
    places = [row.get("place") for row in runner_rows]

    return {
        "country": "FR",
        "source_endpoint": "/v1/results/yesterday?country=FR",
        "scope": "aggregate-only validation; raw race/runner data is not persisted",
        "race_dates": dates,
        "pages_read": pages_read,
        "pagination_complete": pagination_complete,
        "provider_total_races": provider_total,
        "races_returned": len(races),
        "unique_race_ids": len(unique_race_ids),
        "duplicate_or_missing_race_ids": len(races) - len(unique_race_ids),
        "gaits": dict(sorted(gait_counts.items())),
        "race_statuses": dict(sorted(status_counts.items())),
        "every_runner_true": every_runner_true,
        "every_runner_false": every_runner_false,
        "every_runner_unknown": every_runner_unknown,
        "racecourse_id_coverage_pct": pct(racecourse_ids_present, racecourse_ids_total),
        "sectionals_present_races": sectionals_present,
        "runner_totals": {
            "runner_rows": total_runners,
            "horse_id_present_pct": pct(_count_nonempty(horse_ids), total_runners),
            "driver_id_present_pct": pct(_count_nonempty(driver_ids), total_runners),
            "trainer_id_present_pct": pct(_count_nonempty(trainer_ids), total_runners),
            "runner_number_present_pct": pct(_count_nonempty(runner_numbers), total_runners),
            "km_time_present_pct": pct(_count_nonempty(km_times), total_runners),
            "calls_present_pct": pct(_count_nonempty(calls), total_runners),
            "last_quarter_s_present_pct": pct(_count_nonempty(last_quarter_values), total_runners),
            "finish_time_s_present_pct": pct(_count_nonempty(finish_times), total_runners),
            "place_present_pct": pct(_count_nonempty(places), total_runners),
            "runner_odds_value_present_pct": pct(_count_nonempty(odds_values), total_runners),
            "market_odds_value_present_pct": pct(_count_nonempty(market_odds_values), total_runners),
        },
        "field_quality_totals": dict(sorted(field_quality_totals.items())),
        "field_quality_runner_level_pct": {
            key: pct(field_quality_totals.get(key, 0), field_quality_totals.get("runners", 0))
            for key in ("post", "driver", "trainer", "km_time", "odds", "prize")
        },
        "races_with_field_quality": field_quality_races,
        "runner_count_mismatches_vs_field_quality": race_runner_count_mismatches,
        "free_plan_note": (
            "On the free key, runner odds, market.odds and pools values are null. "
            "field_quality.odds is a provider-side availability counter and may be non-zero; "
            "it is coverage metadata, not an odds value available to this workflow."
        ),
        "race_shape_note": (
            "A non-null calls or sectionals field is counted as a candidate field only; "
            "its meaning and France coverage still require schema/discipline validation."
        ),
    }


def fetch_yesterday(api_key: str) -> dict[str, Any]:
    races: list[dict[str, Any]] = []
    cursor: str | None = None
    provider_total: int | None = None
    pages_read = 0

    while pages_read < MAX_PAGES:
        params: dict[str, str | int] = {"country": "FR", "limit": PAGE_SIZE}
        if cursor:
            params["cursor"] = cursor
        url = f"{API_ROOT}?{urlencode(params)}"
        request = Request(
            url,
            headers={"X-API-Key": api_key, "Accept": "application/json"},
            method="GET",
        )
        try:
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            # Never print response headers, request objects or credentials.
            raise RuntimeError(f"Provider returned HTTP {exc.code}") from None
        except URLError as exc:
            raise RuntimeError(f"Provider connection failed: {exc.reason}") from None

        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Unexpected results response shape")
        page_rows = payload["data"]
        if any(not isinstance(row, dict) for row in page_rows):
            raise ValueError("Results page contains a non-object race row")
        races.extend(page_rows)
        pages_read += 1

        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
        if provider_total is None:
            total = meta.get("total")
            if isinstance(total, int) and not isinstance(total, bool) and total >= 0:
                provider_total = total
        next_cursor = meta.get("next_cursor")
        cursor = next_cursor if isinstance(next_cursor, str) and next_cursor else None
        if cursor is None:
            break

    return summarize_races(
        races=races,
        pages_read=pages_read,
        pagination_complete=(cursor is None),
        provider_total=provider_total,
    )


def main() -> int:
    api_key = os.environ.get("HARNESS_RACING_API_KEY", "").strip()
    if not api_key:
        print("Missing HARNESS_RACING_API_KEY Actions secret.", file=sys.stderr)
        return 2
    try:
        report = fetch_yesterday(api_key)
    except (TimeoutError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"French results sample audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if not report["pagination_complete"]:
        print(
            f"WARNING: reached the {MAX_PAGES}-page safety cap; the day is incomplete.",
            file=sys.stderr,
        )
        return 3
    if report["duplicate_or_missing_race_ids"] > 0:
        print("WARNING: race IDs are missing or duplicated.", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
