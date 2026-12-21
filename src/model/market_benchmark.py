from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[2]
INPUT_FILE = BASE_DIR / "data" / "evaluation" / "live_market_comparison.json"
OUTPUT_FILE = BASE_DIR / "data" / "evaluation" / "market_benchmark_report.json"
MIN_RACES_FOR_REVIEW = 200
CALIBRATION_BINS = 10
EDGE_BUCKETS = 5


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def _reliability(probability_rows: list[tuple[float, int]]) -> dict[str, Any]:
    bins: list[list[tuple[float, int]]] = [[] for _ in range(CALIBRATION_BINS)]
    for probability, outcome in probability_rows:
        if 0.0 <= probability <= 1.0:
            index = min(int(probability * CALIBRATION_BINS), CALIBRATION_BINS - 1)
            bins[index].append((probability, outcome))

    total = sum(len(bucket) for bucket in bins)
    ece = 0.0
    output = []
    for index, bucket in enumerate(bins):
        if not bucket:
            continue
        mean_probability = sum(item[0] for item in bucket) / len(bucket)
        observed_rate = sum(item[1] for item in bucket) / len(bucket)
        ece += len(bucket) / total * abs(mean_probability - observed_rate)
        output.append({
            "bin": index,
            "lower_bound": index / CALIBRATION_BINS,
            "upper_bound": (index + 1) / CALIBRATION_BINS,
            "runner_count": len(bucket),
            "mean_predicted_probability": round(mean_probability, 6),
            "observed_win_rate": round(observed_rate, 6),
        })
    return {"ece": round(ece, 6) if total else None, "runner_count": total, "bins": output}


def _edge_buckets(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(rows, key=lambda row: (row["edge"], row["race_key"], row["horse_number"]))
    output = []
    for bucket_index in range(EDGE_BUCKETS):
        start = bucket_index * len(ordered) // EDGE_BUCKETS
        end = (bucket_index + 1) * len(ordered) // EDGE_BUCKETS
        bucket = ordered[start:end]
        if not bucket:
            continue
        output.append({
            "bucket": bucket_index + 1,
            "runner_count": len(bucket),
            "mean_model_minus_market_probability": round(sum(row["edge"] for row in bucket) / len(bucket), 6),
            "mean_model_probability": round(sum(row["model_probability"] for row in bucket) / len(bucket), 6),
            "mean_market_probability": round(sum(row["market_probability"] for row in bucket) / len(bucket), 6),
            "observed_win_rate": round(sum(row["won"] for row in bucket) / len(bucket), 6),
            "wins": sum(row["won"] for row in bucket),
        })
    return output


def build_market_benchmark(
    comparisons: list[dict[str, Any]],
    min_races: int = MIN_RACES_FOR_REVIEW,
) -> dict[str, Any]:
    """Compare model and market once per race, using only verified complete fields."""
    latest_by_race: dict[str, dict[str, Any]] = {}
    for comparison in comparisons:
        if not isinstance(comparison, dict):
            continue
        race_key = str(comparison.get("race_key") or "")
        settlement = comparison.get("settlement_metrics")
        if not race_key or not isinstance(settlement, dict):
            continue
        if settlement.get("result_verified") is not True:
            continue
        if settlement.get("full_field_probability_metrics_available") is not True:
            continue
        model_brier = _number(settlement.get("model_multiclass_brier_score"))
        market_brier = _number(settlement.get("market_multiclass_brier_score"))
        if model_brier is None or market_brier is None:
            continue
        captured = str(comparison.get("snapshot_captured_at") or "")
        previous = latest_by_race.get(race_key)
        if previous is None or captured > str(previous.get("snapshot_captured_at") or ""):
            latest_by_race[race_key] = comparison

    runner_rows: list[dict[str, Any]] = []
    model_reliability_rows: list[tuple[float, int]] = []
    market_reliability_rows: list[tuple[float, int]] = []
    race_rows = []
    invalid_races = 0

    for race_key, comparison in sorted(latest_by_race.items()):
        settlement = comparison["settlement_metrics"]
        runners = comparison.get("runner_comparison")
        if not isinstance(runners, list) or not runners:
            invalid_races += 1
            continue
        winner = settlement.get("winner_number")
        try:
            winner = int(winner)
        except (TypeError, ValueError, OverflowError):
            invalid_races += 1
            continue

        numbers = set()
        clean_rows = []
        for runner in runners:
            if not isinstance(runner, dict):
                continue
            try:
                horse_number = int(runner.get("horse_number"))
            except (TypeError, ValueError, OverflowError):
                continue
            model_probability = _number(runner.get("model_probability_winner"))
            market_probability = _number(runner.get("normalized_market_share"))
            if (
                horse_number <= 0 or horse_number in numbers
                or model_probability is None or market_probability is None
                or not 0.0 <= model_probability <= 1.0
                or not 0.0 <= market_probability <= 1.0
            ):
                clean_rows = []
                break
            numbers.add(horse_number)
            clean_rows.append({
                "race_key": race_key,
                "horse_number": horse_number,
                "model_probability": model_probability,
                "market_probability": market_probability,
                "edge": model_probability - market_probability,
                "won": int(horse_number == winner),
            })

        declared = (comparison.get("race") or {}).get("runners_count")
        try:
            declared = int(declared)
        except (TypeError, ValueError, OverflowError):
            declared = 0
        model_sum = sum(row["model_probability"] for row in clean_rows)
        market_sum = sum(row["market_probability"] for row in clean_rows)
        if (
            not clean_rows or declared <= 0 or len(clean_rows) != declared
            or winner not in numbers
            or abs(model_sum - 1.0) > 0.02
            or abs(market_sum - 1.0) > 1e-6
        ):
            invalid_races += 1
            continue

        runner_rows.extend(clean_rows)
        model_reliability_rows.extend((row["model_probability"], row["won"]) for row in clean_rows)
        market_reliability_rows.extend((row["market_probability"], row["won"]) for row in clean_rows)
        race_rows.append({
            "race_key": race_key,
            "model_brier": float(settlement["model_multiclass_brier_score"]),
            "market_brier": float(settlement["market_multiclass_brier_score"]),
            "model_winner_top3": settlement.get("winner_in_model_top3") is True,
            "market_winner_top3": settlement.get("winner_in_market_top3") is True,
            "model_winner_top5": settlement.get("winner_in_model_top5") is True,
            "market_winner_top5": settlement.get("winner_in_market_top5") is True,
        })

    race_count = len(race_rows)
    model_brier_mean = (
        sum(row["model_brier"] for row in race_rows) / race_count if race_count else None
    )
    market_brier_mean = (
        sum(row["market_brier"] for row in race_rows) / race_count if race_count else None
    )

    def rate(field: str) -> float | None:
        return (
            sum(bool(row[field]) for row in race_rows) / race_count
            if race_count else None
        )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "descriptive_only" if race_count < min_races else "minimum_sample_reached",
        "unique_complete_field_races": race_count,
        "minimum_races_for_review": min_races,
        "invalid_or_incomplete_races_excluded": invalid_races,
        "multiple_snapshots_policy": "latest eligible pre-race snapshot per unique race",
        "metrics": {
            "model_multiclass_brier_mean": round(model_brier_mean, 6) if model_brier_mean is not None else None,
            "market_multiclass_brier_mean": round(market_brier_mean, 6) if market_brier_mean is not None else None,
            "model_minus_market_brier": round(model_brier_mean - market_brier_mean, 6) if model_brier_mean is not None and market_brier_mean is not None else None,
            "model_winner_top3_rate": round(rate("model_winner_top3"), 6) if race_count else None,
            "market_winner_top3_rate": round(rate("market_winner_top3"), 6) if race_count else None,
            "model_winner_top5_rate": round(rate("model_winner_top5"), 6) if race_count else None,
            "market_winner_top5_rate": round(rate("market_winner_top5"), 6) if race_count else None,
        },
        "calibration": {
            "model": _reliability(model_reliability_rows),
            "market": _reliability(market_reliability_rows),
            "interpretation": "Runner-level reliability is descriptive; races, not runners, are the independent sampling units.",
        },
        "model_minus_market_edge_buckets": _edge_buckets(runner_rows),
        "research_policy": {
            "research_only": True,
            "real_money_authorized": False,
            "model_promotion_authorized": False,
            "roi_claim_permitted": False,
            "no_bet_policy_changed": False,
            "minimum_sample_is_not_a_profitability_certificate": True,
            "edge_buckets_are_exploratory_not_a_betting_rule": True,
        },
        "conclusion": (
            "Insufficient unique complete-field races for model review."
            if race_count < min_races
            else "Minimum descriptive sample reached; chronological holdout and economic validation are still required."
        ),
    }


def main() -> dict[str, Any]:
    try:
        source = json.loads(INPUT_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        source = {}
    comparisons = source.get("comparisons", []) if isinstance(source, dict) else []
    report = build_market_benchmark(comparisons)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Unique complete-field races: {report['unique_complete_field_races']}")
    print(f"Market benchmark status: {report['status']}")
    return report


if __name__ == "__main__":
    main()
