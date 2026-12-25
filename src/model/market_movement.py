from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.model.market_evidence import normalize_snapshot, load_ledger

BASE_DIR = Path(__file__).resolve().parents[2]
OUTPUT_FILE = BASE_DIR / "data" / "evaluation" / "market_movement_report.json"


def _timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _finite_positive(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 1.0 else None


def _normalized_shares(odds: dict[int, float]) -> dict[int, float] | None:
    implied = {number: 1.0 / price for number, price in odds.items()}
    total = sum(implied.values())
    if not math.isfinite(total) or total <= 0:
        return None
    return {number: value / total for number, value in implied.items()}


def _snapshot_identity(snapshot: dict[str, Any]) -> tuple[Any, ...]:
    return (
        snapshot.get("race_key"),
        snapshot.get("source"),
        snapshot.get("source_type"),
        snapshot.get("market_type"),
        snapshot.get("captured_at"),
    )


def build_market_movement_report(
    raw_snapshots: list[dict[str, Any]],
) -> dict[str, Any]:
    """Describe observed pre-race price movement without producing betting signals.

    Race comparisons require at least two valid snapshots with the same source
    and exactly the same runner-number set. This avoids treating field changes
    or scratches as ordinary price movement.
    """
    valid: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    rejected = Counter()

    for raw in raw_snapshots:
        if not isinstance(raw, dict):
            rejected["invalid_record"] += 1
            continue
        snapshot = normalize_snapshot(raw)
        if snapshot is None:
            rejected["invalid_or_unverified_snapshot"] += 1
            continue
        identity = _snapshot_identity(snapshot)
        if identity in seen:
            rejected["duplicate_snapshot"] += 1
            continue
        seen.add(identity)

        odds: dict[int, float] = {}
        for raw_number, raw_price in (snapshot.get("odds") or {}).items():
            try:
                number = int(raw_number)
            except (TypeError, ValueError, OverflowError):
                continue
            price = _finite_positive(raw_price)
            if number > 0 and price is not None:
                odds[number] = price
        if not odds:
            rejected["empty_price_field"] += 1
            continue
        captured = _timestamp(snapshot.get("captured_at"))
        off_at = _timestamp(snapshot.get("race_off_at"))
        if captured is None or off_at is None or captured >= off_at:
            rejected["not_pre_race"] += 1
            continue
        snapshot = dict(snapshot)
        snapshot["odds"] = odds
        valid.append(snapshot)

    by_race: dict[str, list[dict[str, Any]]] = {}
    for snapshot in valid:
        by_race.setdefault(str(snapshot["race_key"]), []).append(snapshot)

    race_reports: list[dict[str, Any]] = []
    excluded = Counter()
    all_runner_movements: list[dict[str, Any]] = []

    for race_key, rows in sorted(by_race.items()):
        rows.sort(key=lambda row: (str(row["captured_at"]), str(row["source"])))
        # Keep one observation per timestamp/source tuple after canonical validation.
        unique_rows = []
        seen_times = set()
        for row in rows:
            key = (row["source"], row["source_type"], row["market_type"], row["captured_at"])
            if key not in seen_times:
                seen_times.add(key)
                unique_rows.append(row)
        rows = unique_rows

        if len(rows) < 2:
            excluded["fewer_than_two_snapshots"] += 1
            continue
        source_keys = {
            (row["source"], row["source_type"], row["market_type"])
            for row in rows
        }
        if len(source_keys) != 1:
            excluded["mixed_sources_or_markets"] += 1
            continue
        runner_sets = [set(row["odds"]) for row in rows]
        if any(numbers != runner_sets[0] for numbers in runner_sets[1:]):
            excluded["runner_field_changed"] += 1
            continue

        shares_by_snapshot = [_normalized_shares(row["odds"]) for row in rows]
        if any(shares is None for shares in shares_by_snapshot):
            excluded["invalid_market_normalization"] += 1
            continue

        first = rows[0]
        last = rows[-1]
        first_shares = shares_by_snapshot[0]
        last_shares = shares_by_snapshot[-1]
        movements = []
        for number in sorted(runner_sets[0]):
            opening = first["odds"][number]
            latest = last["odds"][number]
            opening_share = first_shares[number]
            latest_share = last_shares[number]
            movement = {
                "horse_number": number,
                "opening_decimal_odds": round(opening, 4),
                "latest_decimal_odds": round(latest, 4),
                "decimal_odds_change_pct": round((latest / opening - 1.0) * 100.0, 4),
                "opening_normalized_market_share": round(opening_share, 8),
                "latest_normalized_market_share": round(latest_share, 8),
                "market_share_change_percentage_points": round((latest_share - opening_share) * 100.0, 4),
                "opening_market_rank": sorted(first_shares, key=lambda n: (-first_shares[n], n)).index(number) + 1,
                "latest_market_rank": sorted(last_shares, key=lambda n: (-last_shares[n], n)).index(number) + 1,
            }
            movements.append(movement)
            all_runner_movements.append({
                "race_key": race_key,
                "horse_number": number,
                "market_share_change": latest_share - opening_share,
            })

        favorite_sequence = [
            min(shares, key=lambda number: (-shares[number], number))
            for shares in shares_by_snapshot
        ]
        favorite_changes = sum(
            previous != current
            for previous, current in zip(favorite_sequence, favorite_sequence[1:])
        )
        largest = max(movements, key=lambda row: abs(row["market_share_change_percentage_points"]))
        race_reports.append({
            "race_key": race_key,
            "source": first["source"],
            "source_type": first["source_type"],
            "market_type": first["market_type"],
            "race_off_at": first["race_off_at"],
            "snapshot_count": len(rows),
            "runner_count": len(runner_sets[0]),
            "first_snapshot_at": first["captured_at"],
            "last_snapshot_at": last["captured_at"],
            "minutes_between_first_and_last_snapshot": round(
                (_timestamp(last["captured_at"]) - _timestamp(first["captured_at"])).total_seconds() / 60.0, 2
            ),
            "favorite_sequence": favorite_sequence,
            "favorite_changes": favorite_changes,
            "largest_absolute_market_share_move": {
                "horse_number": largest["horse_number"],
                "change_percentage_points": largest["market_share_change_percentage_points"],
            },
            "runner_movements": movements,
        })

    movers = sorted(
        all_runner_movements,
        key=lambda row: (-abs(row["market_share_change"]), row["race_key"], row["horse_number"]),
    )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "descriptive_only",
        "input_snapshot_count": len(raw_snapshots),
        "valid_unique_snapshot_count": len(valid),
        "races_with_comparable_movement": len(race_reports),
        "races_excluded": dict(sorted(excluded.items())),
        "snapshots_rejected": dict(sorted(rejected.items())),
        "movement_method": (
            "Opening-to-latest observed pre-race decimal odds and margin-normalized "
            "implied market shares; only same-source snapshots with identical runner "
            "number sets are compared."
        ),
        "largest_observed_runner_moves": movers[:25],
        "races": race_reports,
        "research_policy": {
            "research_only": True,
            "real_money_authorized": False,
            "betting_recommendations_generated": False,
            "market_share_is_not_true_probability": True,
            "price_movement_is_not_proof_of_informed_money": True,
            "no_bet_policy_changed": False,
        },
    }


def main() -> dict[str, Any]:
    report = build_market_movement_report(load_ledger())
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Comparable races with observed market movement: {report['races_with_comparable_movement']}")
    print(f"Market movement status: {report['status']}")
    return report


if __name__ == "__main__":
    main()
