#!/usr/bin/env python3
"""Read the French season-level field coverage from Harness Racing API.

Requires HARNESS_RACING_API_KEY. The key is sent only in the X-API-Key
header and is never printed or written to disk.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API_URL = "https://api.harnessracingapi.com/v1/coverage?country=FR"
TARGET_SEASONS = (2024, 2025, 2026)


def summarize_coverage(payload: dict[str, Any]) -> dict[str, Any]:
    """Keep only the French 2024-2026 coverage fields needed for triage."""
    countries = payload.get("data")
    if not isinstance(countries, list):
        raise ValueError("Coverage response has no data list")

    france = next(
        (item for item in countries if isinstance(item, dict) and item.get("code") == "FR"),
        None,
    )
    if france is None:
        raise ValueError("Coverage response did not contain country FR")

    seasons = france.get("seasons")
    if not isinstance(seasons, list):
        raise ValueError("French coverage response has no seasons list")

    selected = []
    for item in seasons:
        if not isinstance(item, dict) or item.get("season") not in TARGET_SEASONS:
            continue
        totals = {
            key: item.get(key)
            for key in (
                "meetings", "races", "races_expected", "results",
                "partial_cards", "starters", "starters_no_km",
            )
        }
        selected.append({
            "season": item.get("season"),
            "to_date": item.get("to_date"),
            "totals": totals,
            "fields_pct": item.get("fields_pct") or {},
            "pre_off_prices_pct": item.get("pre_off_prices_pct"),
        })

    selected.sort(key=lambda row: row["season"])
    return {
        "country": "FR",
        "source": "Harness Racing API /v1/coverage",
        "seasons_requested": list(TARGET_SEASONS),
        "seasons_returned": [row["season"] for row in selected],
        "season_coverage": selected,
        "scope_note": (
            "Coverage percentages describe provider-held fields, not proof of "
            "complete race-shape data. The published schema does not establish "
            "French in-running calls or sectionals."
        ),
    }


def fetch_coverage(api_key: str) -> dict[str, Any]:
    request = Request(
        API_URL,
        headers={"X-API-Key": api_key, "Accept": "application/json"},
        method="GET",
    )
    with urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"Coverage API returned HTTP {response.status}")
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Coverage API returned an unexpected JSON shape")
    return summarize_coverage(payload)


def main() -> int:
    api_key = os.environ.get("HARNESS_RACING_API_KEY", "").strip()
    if not api_key:
        print(
            "Missing HARNESS_RACING_API_KEY. Add your own free API key as a "
            "GitHub Actions repository secret, then run the manual workflow.",
            file=sys.stderr,
        )
        return 2
    try:
        report = fetch_coverage(api_key)
    except (HTTPError, URLError, TimeoutError, ValueError, RuntimeError) as exc:
        # Do not print request headers or credentials.
        print(f"Coverage audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
