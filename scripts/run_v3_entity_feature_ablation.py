from __future__ import annotations

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.model.v3_features import FEATURE_NAMES
from src.model.v3_backtest import run

DATASET = BASE_DIR / "data" / "dataset" / "training_dataset_clean.json"
OUTPUT = BASE_DIR / "data" / "evaluation" / "v3_entity_feature_ablation.json"


def _without(names: set[str]) -> list[str]:
    selected = [name for name in FEATURE_NAMES if name not in names]
    if not selected:
        raise ValueError("An ablation cannot remove every feature.")
    return selected


def main() -> None:
    rows = json.loads(DATASET.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Verified historical dataset is empty.")

    jockey = {name for name in FEATURE_NAMES if name.startswith("jockey_")}
    trainer = {name for name in FEATURE_NAMES if name.startswith("trainer_")}
    horse_history = {
        name for name in FEATURE_NAMES
        if name.startswith(("history_", "course_", "distance_", "recent_"))
        or name in {"days_since_last_run_norm", "experience_relative"}
    }

    variants = {
        "full": list(FEATURE_NAMES),
        "without_jockey": _without(jockey),
        "without_trainer": _without(trainer),
        "without_jockey_and_trainer": _without(jockey | trainer),
        "without_horse_history": _without(horse_history),
    }

    reports = {}
    for name, features in variants.items():
        print(f"Running chronological walk-forward variant: {name} ({len(features)} features)", flush=True)
        reports[name] = run(
            rows,
            min_train_races=100,
            refit_every_days=365,
            max_train_rows=25000,
            epochs=20,
            max_eval_races=1000,
            feature_names=features,
        )

    metric_keys = (
        "winner_hit_rate_at_1",
        "winner_hit_rate_at_3",
        "average_actual_top3_covered_by_predicted_top3",
        "average_actual_top3_covered_by_predicted_top5",
        "brier_top3",
        "log_loss_top3",
        "ece_top3",
        "coverage3_lift_vs_random",
    )
    summary = {}
    for name, report in reports.items():
        metrics = report["metrics"]
        summary[name] = {
            "evaluated_races": report["evaluated_races"],
            "feature_count": len(variants[name]),
            "metrics": {key: metrics.get(key) for key in metric_keys},
            "confidence_intervals": report.get("confidence_intervals", {}),
        }

    baseline = summary["full"]["metrics"]
    comparisons = {}
    for name, result in summary.items():
        if name == "full":
            continue
        comparisons[name] = {
            key: (
                round(float(result["metrics"][key]) - float(baseline[key]), 6)
                if result["metrics"].get(key) is not None and baseline.get(key) is not None
                else None
            )
            for key in metric_keys
        }

    output = {
        "method": "paired_chronological_walk_forward_feature_ablation",
        "dataset_rows": len(rows),
        "evaluation_window": "latest 1000 eligible walk-forward races per variant",
        "same_race_order_and_training_policy": True,
        "production_artifacts_modified": False,
        "variants": summary,
        "delta_vs_full_model": comparisons,
        "interpretation_policy": (
            "A feature group is useful only if its removal consistently worsens "
            "out-of-sample ranking and probability metrics on the same race window. "
            "This experiment is predictive research, not ROI or betting-edge evidence."
        ),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "summary": summary, "delta_vs_full_model": comparisons}, indent=2))


if __name__ == "__main__":
    main()
