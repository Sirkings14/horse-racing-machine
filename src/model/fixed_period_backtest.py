from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from src.model.backtest import (
    baseline_rank,
    binary_calibration_metrics,
    evaluate_race,
    rank_rows,
)
from src.model.feature_engineering import FEATURE_NAMES
from src.model.logistic_model import fit_top3_model, known_binary_targets

BASE_DIR = Path(__file__).resolve().parents[2]
DATASET_FILE = BASE_DIR / "data" / "dataset" / "training_dataset_clean.json"
OUTPUT_FILE = BASE_DIR / "data" / "model" / "fixed_2024_2025_train_2026_eval_report.json"
TRAIN_START = date(2024, 1, 1)
TRAIN_END = date(2025, 12, 31)
EVAL_START = date(2026, 1, 1)
MIN_TRAIN_RACES = 20


def _race_date(race_key: str) -> date | None:
    try:
        return date.fromisoformat(race_key.split("|", 1)[0])
    except (ValueError, IndexError):
        return None


def partition_rows(rows: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    """Create a strict fixed-period split; no evaluation race can enter training."""
    train: dict[str, list[dict[str, Any]]] = defaultdict(list)
    evaluation: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        race_key = str(row.get("race_key") or "")
        race_day = _race_date(race_key)
        if race_day is None:
            continue
        if TRAIN_START <= race_day <= TRAIN_END:
            train[race_key].append(row)
        elif race_day >= EVAL_START:
            evaluation[race_key].append(row)
    return dict(train), dict(evaluation)



def _segment_labels(race_key: str, race_rows: list[dict[str, Any]]) -> dict[str, str]:
    """Build coarse, pre-race segment labels without using outcome fields."""
    first = race_rows[0] if race_rows else {}
    try:
        distance = float(first.get("distance") or 0)
    except (TypeError, ValueError):
        distance = 0.0
    if distance <= 0:
        distance_band = "unknown"
    elif distance <= 1400:
        distance_band = "sprint_<=1400m"
    elif distance <= 2200:
        distance_band = "middle_1401_2200m"
    elif distance <= 3000:
        distance_band = "long_2201_3000m"
    else:
        distance_band = "staying_>3000m"

    field_size = len(race_rows)
    if field_size <= 8:
        field_band = "small_<=8"
    elif field_size <= 12:
        field_band = "medium_9_12"
    else:
        field_band = "large_>12"

    def top_three(field: str) -> set[int]:
        ranked: list[tuple[int, int]] = []
        for row in race_rows:
            try:
                rank = int(row.get(field))
                horse_number = int(row.get("horse_number"))
            except (TypeError, ValueError):
                continue
            if rank > 0:
                ranked.append((rank, horse_number))
        ranked.sort()
        return {horse_number for _, horse_number in ranked[:3]}

    favorite_top_three = top_three("favorites_rank")
    form_top_three = top_three("form_rank")
    if len(favorite_top_three) < 3 or len(form_top_three) < 3:
        agreement_band = "unknown"
    else:
        overlap = len(favorite_top_three & form_top_three)
        agreement_band = "high_2_or_3_shared" if overlap >= 2 else (
            "partial_1_shared" if overlap == 1 else "none_shared"
        )

    return {
        "field_size": field_band,
        "distance": distance_band,
        "favorites_form_agreement": agreement_band,
    }


def summarize_holdout_segments(race_results: list[dict[str, Any]], min_races: int = 10) -> dict[str, Any]:
    """Paired model-vs-favorite diagnostics; small segments are explicitly withheld."""
    grouped: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for result in race_results:
        for dimension, label in (result.get("segments") or {}).items():
            grouped[dimension][label].append(result)

    summary: dict[str, Any] = {}
    for dimension, labels in grouped.items():
        summary[dimension] = {}
        for label, races in sorted(labels.items()):
            if len(races) < min_races:
                summary[dimension][label] = {
                    "status": "insufficient_segment_sample",
                    "races": len(races),
                    "minimum_races": min_races,
                }
                continue
            model_top3 = sum(bool(r["winner_hit_at_3"]) for r in races) / len(races)
            favorite_top3 = sum(bool(r["baselines"]["favorites"]["winner_hit_at_3"]) for r in races) / len(races)
            model_coverage = sum(float(r["top3_coverage_by_top3"]) for r in races) / len(races)
            favorite_coverage = sum(float(r["baselines"]["favorites"]["top3_coverage_by_top3"]) for r in races) / len(races)
            summary[dimension][label] = {
                "status": "scored",
                "races": len(races),
                "model_winner_hit_rate_at_3": round(model_top3, 4),
                "favorites_winner_hit_rate_at_3": round(favorite_top3, 4),
                "winner_hit_rate_at_3_delta_vs_favorites": round(model_top3 - favorite_top3, 4),
                "model_top3_coverage": round(model_coverage, 4),
                "favorites_top3_coverage": round(favorite_coverage, 4),
                "top3_coverage_delta_vs_favorites": round(model_coverage - favorite_coverage, 4),
            }
    return summary



def _score_model_on_holdout(
    model: Any,
    eligible_eval: list[tuple[str, list[dict[str, Any]]]],
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """Score a model on the exact same complete holdout races."""
    probabilities_all: list[float] = []
    labels_all: list[int] = []
    results: list[dict[str, Any]] = []
    for race_key, race_rows in eligible_eval:
        ranked = rank_rows(race_rows, model.predict_proba(race_rows))
        result = evaluate_race(ranked)
        results.append({
            "race_key": race_key,
            "winner_hit_at_1": int(result["winner_hit_at_1"]),
            "winner_hit_at_3": int(result["winner_hit_at_3"]),
            "top3_coverage_by_top3": float(result["top3_coverage_by_top3"]),
            "top3_coverage_by_top5": float(result["top3_coverage_by_top5"]),
        })
        probabilities_all.extend(float(row["predicted_probability"]) for row in ranked)
        labels_all.extend(int(row["top3"]) for row in ranked)
    count = len(results)
    calibration = binary_calibration_metrics(probabilities_all, labels_all)
    metrics = {
        "winner_hit_rate_at_1": round(sum(r["winner_hit_at_1"] for r in results) / count, 4),
        "winner_hit_rate_at_3": round(sum(r["winner_hit_at_3"] for r in results) / count, 4),
        "average_actual_top3_covered_by_predicted_top3": round(
            sum(r["top3_coverage_by_top3"] for r in results) / count, 4
        ),
        "average_actual_top3_covered_by_predicted_top5": round(
            sum(r["top3_coverage_by_top5"] for r in results) / count, 4
        ),
        "brier_score_top3": calibration["brier_score"],
        "log_loss_top3": calibration["log_loss"],
        "expected_calibration_error_top3": calibration["ece"],
    }
    return metrics, results


def run_fixed_period_backtest(rows: list[dict[str, Any]]) -> dict[str, Any]:
    train_groups, eval_groups = partition_rows(rows)
    train_rows = [row for group in train_groups.values() for row in group]
    known_train_indices, known_train_labels = known_binary_targets(train_rows, "top3")
    train_dates = sorted(_race_date(key) for key in train_groups if _race_date(key))
    eval_dates = sorted(_race_date(key) for key in eval_groups if _race_date(key))

    eligible_eval: list[tuple[str, list[dict[str, Any]]]] = []
    excluded_incomplete = 0
    for race_key in sorted(eval_groups):
        race_rows = eval_groups[race_key]
        _, labels = known_binary_targets(race_rows, "top3")
        winners = sum(1 for row in race_rows if row.get("won") in (1, True, 1.0, "1"))
        if len(labels) != len(race_rows) or winners != 1:
            excluded_incomplete += 1
            continue
        eligible_eval.append((race_key, race_rows))

    report: dict[str, Any] = {
        "method": "fixed_2024_2025_train_2026_onward_holdout",
        "train_period": {"start": TRAIN_START.isoformat(), "end": TRAIN_END.isoformat()},
        "evaluation_period": {"start": EVAL_START.isoformat(), "end": None},
        "training_races": len(train_groups),
        "training_rows": len(train_rows),
        "training_rows_with_known_top3_labels": len(known_train_indices),
        "training_positive_top3_labels": sum(known_train_labels),
        "evaluation_races_available": len(eval_groups),
        "evaluation_races_scored": len(eligible_eval),
        "evaluation_races_excluded_incomplete_labels": excluded_incomplete,
        "training_date_range": [train_dates[0].isoformat(), train_dates[-1].isoformat()] if train_dates else None,
        "evaluation_date_range": [eval_dates[0].isoformat(), eval_dates[-1].isoformat()] if eval_dates else None,
        "leakage_checks": {
            "training_max_date_at_or_before_2025_12_31": bool(train_dates) and max(train_dates) <= TRAIN_END,
            "evaluation_min_date_on_or_after_2026_01_01": bool(eval_dates) and min(eval_dates) >= EVAL_START,
            "race_keys_disjoint": not (set(train_groups) & set(eval_groups)),
        },
        "status": "insufficient_data",
        "metrics": None,
        "baseline_metrics": None,
    }

    if (
        len(train_groups) < MIN_TRAIN_RACES
        or len(known_train_indices) == 0
        or len(eligible_eval) == 0
        or not all(report["leakage_checks"].values())
    ):
        report["reason"] = "Need at least 20 training races in 2024-2025 and complete, later evaluation races; otherwise this split is not scored."
        return report

    try:
        model = fit_top3_model(train_rows)
    except ValueError as exc:
        report["reason"] = f"Training refused: {exc}"
        return report

    model_predictions: list[dict[str, Any]] = []
    model_probabilities: list[float] = []
    calibration_labels: list[int] = []
    baseline_totals = {
        name: {"winner_hit_at_1": 0, "winner_hit_at_3": 0, "top3_coverage_by_top3": 0, "top3_coverage_by_top5": 0}
        for name in ("favorites", "form")
    }

    for race_key, race_rows in eligible_eval:
        probabilities = model.predict_proba(race_rows)
        ranked = rank_rows(race_rows, probabilities)
        result = evaluate_race(ranked)
        result["race_key"] = race_key
        result["segments"] = _segment_labels(race_key, race_rows)
        result["baselines"] = {}
        model_predictions.append(result)
        model_probabilities.extend(float(row["predicted_probability"]) for row in ranked)
        calibration_labels.extend(int(row["top3"]) for row in ranked)

        for field, name in (("favorites_rank", "favorites"), ("form_rank", "form")):
            baseline_result = evaluate_race(baseline_rank(race_rows, field))
            baseline_totals[name]["winner_hit_at_1"] += int(baseline_result["winner_hit_at_1"])
            baseline_totals[name]["winner_hit_at_3"] += int(baseline_result["winner_hit_at_3"])
            baseline_totals[name]["top3_coverage_by_top3"] += baseline_result["top3_coverage_by_top3"]
            baseline_totals[name]["top3_coverage_by_top5"] += baseline_result["top3_coverage_by_top5"]
            model_predictions[-1]["baselines"][name] = {
                "winner_hit_at_1": baseline_result["winner_hit_at_1"],
                "winner_hit_at_3": baseline_result["winner_hit_at_3"],
                "top3_coverage_by_top3": baseline_result["top3_coverage_by_top3"],
                "top3_coverage_by_top5": baseline_result["top3_coverage_by_top5"],
            }

    count = len(model_predictions)
    coverage3 = sum(item["top3_coverage_by_top3"] for item in model_predictions)
    coverage5 = sum(item["top3_coverage_by_top5"] for item in model_predictions)
    winner1 = sum(item["winner_hit_at_1"] for item in model_predictions)
    winner3 = sum(item["winner_hit_at_3"] for item in model_predictions)
    calibration = binary_calibration_metrics(model_probabilities, calibration_labels)

    report["status"] = "scored"
    report["metrics"] = {
        "winner_hit_rate_at_1": round(winner1 / count, 4),
        "winner_hit_rate_at_3": round(winner3 / count, 4),
        "average_actual_top3_covered_by_predicted_top3": round(coverage3 / count, 4),
        "average_actual_top3_covered_by_predicted_top5": round(coverage5 / count, 4),
        "brier_score_top3": calibration["brier_score"],
        "log_loss_top3": calibration["log_loss"],
        "expected_calibration_error_top3": calibration["ece"],
    }
    report["baseline_metrics"] = {
        name: {key: round(value / count, 4) for key, value in totals.items()}
        for name, totals in baseline_totals.items()
    }
    report["calibration"] = calibration

    # Paired feature ablation: same 2024-2025 training period, same eligible
    # 2026+ holdout races, and identical labels. Only favorites_score is removed.
    independent_features = [name for name in FEATURE_NAMES if name != "favorites_score"]
    without_favorites_model = fit_top3_model(train_rows, feature_names=independent_features)
    without_favorites_metrics, without_favorites_results = _score_model_on_holdout(
        without_favorites_model, eligible_eval
    )
    ablation_metric_keys = (
        "winner_hit_rate_at_1",
        "winner_hit_rate_at_3",
        "average_actual_top3_covered_by_predicted_top3",
        "average_actual_top3_covered_by_predicted_top5",
        "brier_score_top3",
        "log_loss_top3",
        "expected_calibration_error_top3",
    )
    report["feature_ablation"] = {
        "status": "scored",
        "training_period": "2024-01-01_to_2025-12-31",
        "evaluation_period": "2026-01-01_onward",
        "holdout_races": len(eligible_eval),
        "removed_features": ["favorites_score"],
        "all_features": report["metrics"],
        "without_market_favorites_feature": without_favorites_metrics,
        "delta_without_market_favorites_minus_all_features": {
            key: round(without_favorites_metrics[key] - report["metrics"][key], 4)
            for key in ablation_metric_keys
        },
        "favorites_rank_baseline": report["baseline_metrics"]["favorites"],
        "paired_race_keys_match": [r["race_key"] for r in model_predictions]
            == [r["race_key"] for r in without_favorites_results],
        "interpretation": (
            "Research-only ablation. Positive ranking-metric deltas favour the no-favorites model; "
            "negative Brier/log-loss/ECE deltas favour it. This measures incremental predictive "
            "contribution, not betting profitability or market edge."
        ),
    }
    report["segment_diagnostics"] = summarize_holdout_segments(model_predictions)
    report["segment_minimum_races"] = 10
    report["race_results"] = model_predictions
    report["interpretation"] = (
        "Research-only fixed holdout. Model is trained exclusively on 2024-2025 rows and evaluated on 2026 onward. "
        "This does not establish market edge or profitability; market prices and payouts require separate verified evidence."
    )
    return report


def main() -> None:
    rows = json.loads(DATASET_FILE.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("Clean training dataset must be a JSON list.")
    report = run_fixed_period_backtest(rows)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Fixed-period backtest status: {report['status']}")
    print(f"2024-2025 training races: {report['training_races']}")
    print(f"2026+ evaluation races scored: {report['evaluation_races_scored']}")
    if report["metrics"]:
        for key, value in report["metrics"].items():
            print(f"{key}: {value}")
        print("Baseline comparison:")
        for baseline_name, baseline_metrics in report["baseline_metrics"].items():
            print(f"  {baseline_name}:")
            for key, value in baseline_metrics.items():
                print(f"    {key}: {value}")
        print(f"Leakage checks: {report['leakage_checks']}")
    else:
        print(f"Reason: {report.get('reason')}")
        print(f"Leakage checks: {report['leakage_checks']}")
    print(f"Saved report: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
