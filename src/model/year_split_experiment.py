from __future__ import annotations

"""Isolated, leakage-safe 2024-2025 training / post-2025 evaluation experiment.

This module never writes the production model registry or production model file.
It produces a research candidate and report for human review only.
"""

import json
from collections import defaultdict
from datetime import date

import numpy as np
from pathlib import Path
from typing import Any

from src.dataset.program_history import load_program_history
from src.model.calibration import (
    apply_sigmoid_calibrator,
    calibration_metrics,
    fit_sigmoid_calibrator,
)
from src.model.historical_profile import build_walk_forward_profiles
from src.model.v3_features import FEATURE_NAMES, build_v3_matrix
from src.model.v3_model import (
    V3LogisticModel,
    evaluation_labels_complete,
    known_binary_targets,
    normalize_race_probabilities,
)

BASE_DIR = Path(__file__).resolve().parents[2]
DATASET_FILE = BASE_DIR / "data/dataset/training_dataset_clean.json"
REPORT_FILE = BASE_DIR / "data/model/year_split_2024_2025_report.json"
CANDIDATE_FILE = BASE_DIR / "data/model/year_split_2024_2025_candidate.json"
TRAIN_YEARS = (2024, 2025)
EVALUATION_AFTER_YEAR = 2025
MIN_CALIBRATION_HISTORY_RACES = 100
MODEL_EPOCHS = 20


def _date(row: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(row.get("date") or "")[:10])
    except ValueError:
        return None


def split_rows_by_year(
    rows: list[dict[str, Any]],
    train_years: tuple[int, ...] = TRAIN_YEARS,
    evaluation_after_year: int = EVALUATION_AFTER_YEAR,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Split whole dated rows into a fixed historical train window and later holdout."""
    train: list[dict[str, Any]] = []
    evaluation: list[dict[str, Any]] = []
    excluded_undated = 0
    excluded_gap_years = 0
    for row in rows:
        d = _date(row)
        if d is None:
            excluded_undated += 1
        elif d.year in train_years:
            train.append(row)
        elif d.year > evaluation_after_year:
            evaluation.append(row)
        else:
            excluded_gap_years += 1
    train.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("race_key") or ""), int(r.get("horse_number") or 0)))
    evaluation.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("race_key") or ""), int(r.get("horse_number") or 0)))
    counts = {
        "training_rows": len(train),
        "evaluation_rows": len(evaluation),
        "excluded_undated_rows": excluded_undated,
        "excluded_gap_rows": excluded_gap_years,
        "training_races": len({str(r.get("race_key")) for r in train if r.get("race_key")}),
        "evaluation_races": len({str(r.get("race_key")) for r in evaluation if r.get("race_key")}),
    }
    return train, evaluation, counts


def _group_races(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        key = str(row.get("race_key") or "")
        if key:
            groups[key].append(row)
    return dict(groups)


def _race_relative_training_data(
    rows: list[dict[str, Any]], target_field: str
) -> tuple[np.ndarray, np.ndarray]:
    """Build supervised matrices race-by-race, matching live inference feature context."""
    feature_blocks = []
    label_blocks = []
    groups = _group_races(rows)
    for key in sorted(groups):
        race_rows = groups[key]
        matrix = build_v3_matrix(race_rows)
        indices, labels = known_binary_targets(race_rows, target_field)
        if indices:
            feature_blocks.append(matrix[indices])
            label_blocks.extend(labels)
    if not feature_blocks:
        raise ValueError(f"No known labels available for target {target_field}.")
    return np.vstack(feature_blocks), np.asarray(label_blocks, dtype=float)


def _fit_race_relative_model(rows: list[dict[str, Any]], target_field: str) -> V3LogisticModel:
    """Fit using per-race relative features, matching the live one-race inference path."""
    x, y = _race_relative_training_data(rows, target_field)
    positive = float(y.sum())
    negative = float(len(y) - positive)
    if positive <= 0 or negative <= 0:
        raise ValueError(f"Training data for {target_field} needs positive and negative labels.")
    mean = x.mean(axis=0)
    std = np.where(x.std(axis=0) < 1e-9, 1.0, x.std(axis=0))
    z = (x - mean) / std
    weights = np.where(y > 0.5, negative / positive, 1.0)
    intercept = float(np.log(positive / negative))
    coefficients = np.zeros(z.shape[1], dtype=float)
    for _ in range(MODEL_EPOCHS):
        probability = 1.0 / (1.0 + np.exp(-np.clip(intercept + z @ coefficients, -30.0, 30.0)))
        error = (probability - y) * weights
        intercept -= 0.03 * float(error.mean())
        coefficients -= 0.03 * ((z.T @ error) / len(y) + 1.5 * coefficients / len(y))
    return V3LogisticModel(
        list(FEATURE_NAMES), mean.tolist(), std.tolist(), intercept,
        coefficients.tolist(), negative / positive,
    )


def _fit_calibrators_from_2025_oof(
    profiled_rows: list[dict[str, Any]],
    train_rows: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Fit calibration only on 2025 predictions made by models trained strictly earlier."""
    all_groups = _group_races(profiled_rows)
    train_groups = _group_races(train_rows)
    date_by_key = {
        key: min(str(r.get("date") or "")[:10] for r in group)
        for key, group in all_groups.items()
    }
    train_dates = sorted({d for d in date_by_key.values() if d[:4] in {"2024", "2025"}})
    months = sorted({d[:7] for d in train_dates if d[:4] == "2025"})

    probabilities: dict[str, list[float]] = {"winner": [], "top3": []}
    labels: dict[str, list[int]] = {"winner": [], "top3": []}
    month_reports = []

    for month in months:
        month_keys = [
            key for key in train_groups
            if date_by_key.get(key, "")[:7] == month
        ]
        prior_keys = [
            key for key in train_groups
            if date_by_key.get(key, "") < month + "-01"
        ]
        prior_races = len(prior_keys)
        if prior_races < MIN_CALIBRATION_HISTORY_RACES or not month_keys:
            month_reports.append({"month": month, "status": "skipped_insufficient_prior_races", "prior_races": prior_races})
            continue

        prior_rows = [r for key in prior_keys for r in train_groups[key]]
        month_report = {"month": month, "status": "evaluated", "prior_races": prior_races, "races": len(month_keys)}
        for target_name, target_field in (("winner", "won"), ("top3", "top3")):
            model = _fit_race_relative_model(prior_rows, target_field=target_field)
            for key in month_keys:
                race_rows = all_groups[key]
                raw = model.predict_proba(race_rows)
                indices, known_labels = known_binary_targets(race_rows, target_field)
                probabilities[target_name].extend(float(raw[i]) for i in indices)
                labels[target_name].extend(known_labels)
        month_reports.append(month_report)

    calibrators: dict[str, dict[str, Any]] = {}
    calibration_report: dict[str, Any] = {"months": month_reports, "targets": {}}
    for target in ("winner", "top3"):
        target_labels = labels[target]
        if len(target_labels) < 30 or len(set(target_labels)) < 2:
            raise ValueError(
                f"Insufficient out-of-fold 2025 calibration labels for {target}: "
                f"{len(target_labels)} rows, classes={sorted(set(target_labels))}."
            )
        calibrator = fit_sigmoid_calibrator(probabilities[target], target_labels)
        if not calibrator.get("fitted"):
            raise ValueError(f"2025 out-of-fold calibrator did not fit for {target}.")
        calibrators[target] = calibrator
        calibrated = [
            apply_sigmoid_calibrator(p, calibrator)
            for p in probabilities[target]
        ]
        calibration_report["targets"][target] = {
            "oof_rows": len(target_labels),
            "positive_labels": sum(target_labels),
            "metrics": calibration_metrics(calibrated, target_labels),
            "calibrator": calibrator,
        }
    return calibrators, calibration_report


def _evaluate_holdout(
    evaluation_rows: list[dict[str, Any]],
    winner_model: Any,
    top3_model: Any,
) -> dict[str, Any]:
    groups = _group_races(evaluation_rows)
    top3_probabilities: list[float] = []
    top3_labels: list[int] = []
    predictions = []
    skipped_incomplete = 0
    winner_brier = []
    winner_uniform_brier = []

    for key, race_rows in sorted(groups.items(), key=lambda item: min(str(r.get("date") or "") for r in item[1])):
        race_rows = sorted(race_rows, key=lambda r: int(r.get("horse_number") or 9999))
        if not evaluation_labels_complete(race_rows, ("won", "top3")):
            skipped_incomplete += 1
            continue
        p_winner = normalize_race_probabilities(winner_model.predict_proba(race_rows))
        p_top3 = top3_model.predict_proba(race_rows)
        won = [int(float(r["won"])) for r in race_rows]
        top3 = [int(float(r["top3"])) for r in race_rows]
        if sum(won) != 1:
            skipped_incomplete += 1
            continue

        winner_order = sorted(range(len(race_rows)), key=lambda i: (-float(p_winner[i]), int(race_rows[i].get("horse_number") or 9999)))
        top3_order = sorted(range(len(race_rows)), key=lambda i: (-float(p_top3[i]), int(race_rows[i].get("horse_number") or 9999)))
        actual_top3 = {i for i, label in enumerate(top3) if label == 1}
        predicted_top3 = set(top3_order[:3])
        winner_brier.append(sum((float(p) - y) ** 2 for p, y in zip(p_winner, won)))
        uniform = 1.0 / len(race_rows)
        winner_uniform_brier.append(sum((uniform - y) ** 2 for y in won))
        top3_probabilities.extend(float(p) for p in p_top3)
        top3_labels.extend(top3)
        predictions.append({
            "race_key": key,
            "date": str(race_rows[0].get("date") or "")[:10],
            "winner_hit_at_1": won[winner_order[0]] == 1,
            "winner_hit_at_3": any(won[i] == 1 for i in winner_order[:3]),
            "top3_coverage_by_predicted_top3": len(actual_top3 & predicted_top3),
            "random_expected_top3_coverage": min(3.0, 3.0 * len(actual_top3) / max(len(race_rows), 1)),
        })

    n = len(predictions)
    if n == 0:
        raise ValueError("No complete, independently evaluable post-2025 races were available.")
    top3_calibration = calibration_metrics(top3_probabilities, top3_labels)
    prevalence = sum(top3_labels) / len(top3_labels)
    brier_baseline = prevalence * (1.0 - prevalence)
    mean_coverage = sum(p["top3_coverage_by_predicted_top3"] for p in predictions) / n
    random_coverage = sum(p["random_expected_top3_coverage"] for p in predictions) / n

    quarterly = defaultdict(list)
    for prediction in predictions:
        quarterly[prediction["date"][:7]].append(prediction)
    quarter_metrics = []
    for quarter_month in sorted(quarterly):
        chunk = quarterly[quarter_month]
        quarter_metrics.append({
            "month": quarter_month,
            "races": len(chunk),
            "winner_hit_rate_at_1": round(sum(x["winner_hit_at_1"] for x in chunk) / len(chunk), 4),
            "winner_hit_rate_at_3": round(sum(x["winner_hit_at_3"] for x in chunk) / len(chunk), 4),
            "top3_coverage": round(sum(x["top3_coverage_by_predicted_top3"] for x in chunk) / len(chunk), 4),
        })

    metrics = {
        "evaluated_races": n,
        "skipped_incomplete_or_ambiguous_races": skipped_incomplete,
        "winner_hit_rate_at_1": round(sum(p["winner_hit_at_1"] for p in predictions) / n, 4),
        "winner_hit_rate_at_3": round(sum(p["winner_hit_at_3"] for p in predictions) / n, 4),
        "average_actual_top3_covered_by_predicted_top3": round(mean_coverage, 4),
        "random_baseline_top3_coverage": round(random_coverage, 4),
        "coverage3_lift_vs_random": round(mean_coverage / random_coverage - 1.0, 4) if random_coverage else None,
        "top3_brier": top3_calibration["brier"],
        "top3_log_loss": top3_calibration["log_loss"],
        "top3_ece": top3_calibration["ece"],
        "top3_brier_constant_baseline": round(brier_baseline, 6),
        "winner_multiclass_brier": round(sum(winner_brier) / n, 6),
        "winner_uniform_brier_baseline": round(sum(winner_uniform_brier) / n, 6),
    }
    return {"metrics": metrics, "temporal_stability": quarter_metrics}


def run_experiment() -> dict[str, Any]:
    if not DATASET_FILE.exists():
        raise FileNotFoundError(f"Missing verified dataset: {DATASET_FILE}")
    source_rows = json.loads(DATASET_FILE.read_text(encoding="utf-8"))
    if not isinstance(source_rows, list) or not source_rows:
        raise ValueError("Verified historical dataset is empty.")

    dated = [r for r in source_rows if _date(r) is not None]
    if not dated:
        raise ValueError("The verified dataset contains no valid race dates.")
    latest_date = max(_date(r) for r in dated).isoformat()
    program_history = load_program_history(exclude_on_or_after=latest_date)
    # Program-only rows enrich prior-start/course/distance experience, but are
    # never supervised examples and must not inflate train/evaluation race counts.
    # The profiler processes all dates in order and isolates same-date races.
    profiled = build_walk_forward_profiles(program_history + dated)
    supervised_profiled = [r for r in profiled if not r.get("_program_only_history")]
    train_rows, evaluation_rows, split_counts = split_rows_by_year(supervised_profiled)
    train_year_counts = {str(y): sum(1 for r in train_rows if _date(r).year == y) for y in TRAIN_YEARS}
    eval_years = sorted({_date(r).year for r in evaluation_rows})
    if any(train_year_counts[str(y)] == 0 for y in TRAIN_YEARS):
        raise ValueError(f"Both 2024 and 2025 must contain training data; found {train_year_counts}.")
    if not evaluation_rows:
        raise ValueError("No post-2025 evaluation rows exist in the verified dataset.")

    train_groups = _group_races(train_rows)
    evaluation_groups = _group_races(evaluation_rows)
    if len(train_groups) < MIN_CALIBRATION_HISTORY_RACES:
        raise ValueError("Too few 2024-2025 training races.")
    calibrators, calibration_report = _fit_calibrators_from_2025_oof(profiled, train_rows)

    winner_model = _fit_race_relative_model(train_rows, target_field="won")
    top3_model = _fit_race_relative_model(train_rows, target_field="top3")
    winner_model.calibration = calibrators["winner"]
    top3_model.calibration = calibrators["top3"]

    evaluation = _evaluate_holdout(evaluation_rows, winner_model, top3_model)
    m = evaluation["metrics"]
    research_gate = {
        "minimum_100_holdout_races": m["evaluated_races"] >= 100,
        "winner_top3_at_least_25_percent": m["winner_hit_rate_at_3"] >= 0.25,
        "top3_coverage_lift_at_least_10_percent": (m["coverage3_lift_vs_random"] or -1) >= 0.10,
        "top3_brier_beats_constant_baseline": m["top3_brier"] is not None and m["top3_brier"] < m["top3_brier_constant_baseline"],
        "top3_ece_at_most_0_10": m["top3_ece"] is not None and m["top3_ece"] <= 0.10,
    }
    report = {
        "experiment": "fixed_year_split_2024_2025_train_post_2025_holdout",
        "training_years": list(TRAIN_YEARS),
        "evaluation_years": eval_years,
        "split_counts": split_counts,
        "training_rows_by_year": train_year_counts,
        "training_races": len(train_groups),
        "evaluation_candidate_races": len(evaluation_groups),
        "calibration": calibration_report,
        "evaluation": evaluation,
        "research_gate": research_gate,
        "research_gate_passed": all(research_gate.values()),
        "production_approved": False,
        "production_note": "Research-only candidate. No production model, registry, live prediction, or betting gate was changed.",
        "leakage_controls": {
            "fixed_year_boundary": "train only 2024-2025; evaluate only dates after 2025-12-31",
            "features": "walk-forward prior-only profiles; same-date races cannot teach one another; relative features are computed within each race in both fitting and inference",
            "calibration": "2025 out-of-fold predictions from models trained only on earlier dates",
            "post_race_features": "excluded by existing V3 feature builder and historical program-only rows",
            "incomplete_result_labels": "excluded from evaluation rather than guessed",
        },
    }
    candidate = {
        "model_version": "year-split-2024-2025-research-only",
        "training_years": list(TRAIN_YEARS),
        "evaluation_years": eval_years,
        "production_approved": False,
        "models": {"winner": winner_model.to_dict(), "top3": top3_model.to_dict()},
    }
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    CANDIDATE_FILE.write_text(json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def main() -> None:
    report = run_experiment()
    print(json.dumps({
        "experiment": report["experiment"],
        "training_years": report["training_years"],
        "evaluation_years": report["evaluation_years"],
        "training_races": report["training_races"],
        "evaluation": report["evaluation"]["metrics"],
        "research_gate": report["research_gate"],
        "production_approved": False,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
