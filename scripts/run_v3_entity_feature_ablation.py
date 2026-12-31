from __future__ import annotations

import json
import random
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.model.v3_features import FEATURE_NAMES
from src.model.v3_backtest import run

DATASET = BASE_DIR / "data" / "dataset" / "training_dataset_clean.json"
OUTPUT = BASE_DIR / "data" / "evaluation" / "v3_entity_feature_ablation.json"


def feature_groups() -> dict[str, set[str]]:
    names = set(FEATURE_NAMES)
    return {
        "jockey": {n for n in names if n.startswith("jockey_")},
        "trainer": {n for n in names if n.startswith("trainer_")},
        "horse_form": {n for n in names if n.startswith(("history_", "recent_"))}
        | {"days_since_last_run_norm", "experience_relative"},
        "course": {n for n in names if n.startswith("course_")} | {"course_top3_relative"},
        "distance": {n for n in names if n.startswith("distance_")}
        | {"distance_norm", "distance_valid", "distance_top3_relative"},
        "race_relative": {n for n in names if n.endswith("_relative")},
    }


def build_variants() -> dict[str, list[str]]:
    groups = feature_groups()
    removed = {
        "without_jockey": groups["jockey"],
        "without_trainer": groups["trainer"],
        "without_jockey_and_trainer": groups["jockey"] | groups["trainer"],
        "without_horse_form": groups["horse_form"],
        "without_course": groups["course"],
        "without_distance": groups["distance"],
        "without_race_relative": groups["race_relative"],
    }
    variants = {"full": list(FEATURE_NAMES)}
    for label, excluded in removed.items():
        selected = [name for name in FEATURE_NAMES if name not in excluded]
        if not selected:
            raise ValueError(f"{label} removes every feature")
        variants[label] = selected
    return variants


def paired_bootstrap_delta(values: list[float], seed: int = 29, iterations: int = 2000) -> dict:
    if not values:
        return {"mean_delta": None, "lower_95": None, "upper_95": None, "n": 0}
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(iterations))
    return {
        "mean_delta": round(sum(values) / n, 6),
        "lower_95": round(means[int(0.025 * iterations)], 6),
        "upper_95": round(means[int(0.975 * iterations) - 1], 6),
        "n": n,
    }


def paired_comparisons(reports: dict[str, dict]) -> dict:
    baseline = reports["full"]
    base_rows = {row["race_key"]: row for row in baseline["race_results"]}
    comparisons = {}
    for name, report in reports.items():
        if name == "full":
            continue
        rows = {row["race_key"]: row for row in report["race_results"]}
        if set(rows) != set(base_rows):
            missing = sorted(set(base_rows) - set(rows))[:5]
            extra = sorted(set(rows) - set(base_rows))[:5]
            raise ValueError(
                f"Unmatched evaluation races for {name}: "
                f"missing={missing}, extra={extra}"
            )
        keys = sorted(base_rows)
        comparisons[name] = {
            "matched_evaluation_races": len(keys),
            "delta_vs_full": {
                "winner_hit_at_1": paired_bootstrap_delta([
                    float(rows[k]["winner_hit_at_1"]) - float(base_rows[k]["winner_hit_at_1"])
                    for k in keys
                ]),
                "winner_hit_at_3": paired_bootstrap_delta([
                    float(rows[k]["winner_hit_at_3"]) - float(base_rows[k]["winner_hit_at_3"])
                    for k in keys
                ]),
                "top3_coverage_by_top3": paired_bootstrap_delta([
                    float(rows[k]["top3_coverage_by_top3"]) - float(base_rows[k]["top3_coverage_by_top3"])
                    for k in keys
                ]),
            },
        }
    return comparisons


def temporal_stability(reports: dict[str, dict], block_count: int = 4) -> dict:
    """Compare each ablation with the full model inside chronological time blocks."""
    baseline = reports["full"]
    base_rows = {row["race_key"]: row for row in baseline["race_results"]}
    keys = sorted(base_rows)
    if not keys or block_count < 1:
        return {"status": "insufficient_data", "blocks": []}
    blocks = []
    count = min(block_count, len(keys))
    for index in range(count):
        lo = (len(keys) * index) // count
        hi = (len(keys) * (index + 1)) // count
        block_keys = keys[lo:hi]
        block = {"block": index + 1, "races": len(block_keys),
                 "first_race_key": block_keys[0], "last_race_key": block_keys[-1],
                 "variants": {}}
        for name, report in reports.items():
            rows = {row["race_key"]: row for row in report["race_results"]}
            if set(rows) != set(base_rows):
                raise ValueError(f"Unmatched evaluation races for temporal stability: {name}")
            block["variants"][name] = {
                "winner_hit_rate_at_1": round(sum(float(rows[k]["winner_hit_at_1"]) for k in block_keys) / len(block_keys), 4),
                "winner_hit_rate_at_3": round(sum(float(rows[k]["winner_hit_at_3"]) for k in block_keys) / len(block_keys), 4),
                "top3_coverage_by_top3": round(sum(float(rows[k]["top3_coverage_by_top3"]) for k in block_keys) / len(block_keys), 4),
            }
        blocks.append(block)
    return {"status": "scored", "method": "contiguous_chronological_blocks_on_identical_race_keys",
            "block_count": len(blocks), "blocks": blocks}

def main() -> None:
    rows = json.loads(DATASET.read_text(encoding="utf-8"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Verified historical dataset is empty.")

    variants = build_variants()
    reports = {}
    for name, features in variants.items():
        print(
            f"Running chronological walk-forward variant: {name} "
            f"({len(features)} features)",
            flush=True,
        )
        reports[name] = run(
            rows,
            min_train_races=100,
            refit_every_days=365,
            max_train_rows=25000,
            epochs=20,
            max_eval_races=3000,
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
        }

    comparisons = paired_comparisons(reports)
    output = {
        "method": "paired_chronological_walk_forward_grouped_feature_ablation_v2",
        "dataset_rows": len(rows),
        "evaluation_window": "latest 3000 eligible walk-forward races per variant",
        "same_race_order_and_training_policy": True,
        "matched_race_keys_required": True,
        "paired_bootstrap_iterations": 2000,
        "production_artifacts_modified": False,
        "variants": summary,
        "paired_comparisons": comparisons,
        "temporal_stability": temporal_stability(reports, block_count=4),
        "interpretation_policy": (
            "Feature-group value is assessed by paired out-of-sample deltas on identical "
            "race keys. A confidence interval crossing zero is inconclusive. This is "
            "predictive research, not ROI or betting-edge evidence."
        ),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "summary": summary, "paired_comparisons": comparisons}, indent=2))


if __name__ == "__main__":
    main()
