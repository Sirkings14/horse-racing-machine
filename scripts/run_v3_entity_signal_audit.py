from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Sequence

import numpy as np

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.model.v3_features import FEATURE_NAMES, build_v3_matrix
from src.model.v3_model import fit_v3_model
from src.model.calibration import apply_sigmoid_calibrator

DATASET = BASE_DIR / "data" / "dataset" / "training_dataset_clean.json"
OUTPUT = BASE_DIR / "data" / "evaluation" / "v3_entity_signal_audit.json"
ENTITY_FEATURES = {
    "jockey": [n for n in FEATURE_NAMES if n.startswith("jockey_")],
    "trainer": [n for n in FEATURE_NAMES if n.startswith("trainer_")],
}


def _present(value: Any) -> bool:
    return value is not None and str(value).strip() not in {"", "0", "None", "null"}


def field_coverage(rows: Sequence[dict[str, Any]], keys: Sequence[str]) -> dict[str, Any]:
    values = [next((r.get(k) for k in keys if _present(r.get(k))), None) for r in rows]
    present = [str(v).strip().casefold() for v in values if _present(v)]
    return {
        "source_fields": list(keys),
        "rows": len(rows),
        "present_rows": len(present),
        "coverage": round(len(present) / len(rows), 6) if rows else None,
        "unique_normalized_identities": len(set(present)),
    }


def _predict_matrix(model, matrix: np.ndarray) -> np.ndarray:
    if not len(matrix):
        return np.empty(0, dtype=float)
    mean = np.asarray(model.mean, dtype=float)
    std = np.where(np.asarray(model.std, dtype=float) < 1e-9, 1.0, np.asarray(model.std, dtype=float))
    z = (matrix - mean) / std
    logits = np.clip(model.intercept + z @ np.asarray(model.coefficients, dtype=float), -30.0, 30.0)
    weighted = 1.0 / (1.0 + np.exp(-logits))
    denominator = model.positive_weight * (1.0 - weighted) + weighted
    raw = np.clip(weighted / np.maximum(denominator, 1e-12), 0.0, 1.0)
    return np.asarray([apply_sigmoid_calibrator(v, model.calibration) for v in raw], dtype=float)


def _binary_metrics(probabilities: np.ndarray, labels: np.ndarray) -> dict[str, float]:
    p = np.clip(probabilities, 1e-8, 1.0 - 1e-8)
    return {
        "brier": float(np.mean((p - labels) ** 2)),
        "log_loss": float(-np.mean(labels * np.log(p) + (1.0 - labels) * np.log(1.0 - p))),
    }


def _rank_coverage(probabilities: np.ndarray, labels: np.ndarray, slices: Sequence[tuple[int, int]]) -> float:
    scores = []
    for start, end in slices:
        local_p, local_y = probabilities[start:end], labels[start:end]
        if len(local_p) == 0:
            continue
        selected = np.argsort(-local_p)[:3]
        scores.append(float(np.sum(local_y[selected])))
    return float(np.mean(scores)) if scores else 0.0


def permutation_importance(
    model, matrix: np.ndarray, labels: np.ndarray,
    race_slices: Sequence[tuple[int, int]], feature_names: Sequence[str],
    repeats: int = 5, seed: int = 41,
) -> dict[str, Any]:
    baseline_p = _predict_matrix(model, matrix)
    baseline = _binary_metrics(baseline_p, labels)
    baseline["top3_coverage"] = _rank_coverage(baseline_p, labels, race_slices)
    rng = np.random.default_rng(seed)
    output = {}
    for name in feature_names:
        index = list(model.feature_names).index(name)
        deltas = []
        for _ in range(repeats):
            permuted = matrix.copy()
            permuted[:, index] = rng.permutation(permuted[:, index])
            p = _predict_matrix(model, permuted)
            metrics = _binary_metrics(p, labels)
            metrics["top3_coverage"] = _rank_coverage(p, labels, race_slices)
            deltas.append({key: metrics[key] - baseline[key] for key in baseline})
        output[name] = {
            key: round(float(np.mean([d[key] for d in deltas])), 8)
            for key in baseline
        }
    return {
        "baseline": {k: round(float(v), 8) for k, v in baseline.items()},
        "repeats": repeats,
        "seed": seed,
        "features": output,
        "interpretation": "Positive log_loss_delta and brier_delta mean the feature helped on this holdout; negative top3_coverage_delta means removing its information reduced ranking coverage.",
    }


def _race_groups(rows: Sequence[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        key = str(row.get("race_key") or "")
        if key:
            groups[key].append(row)
    return groups


def _feature_distribution(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {}
    # Deterministic capped sample keeps the audit memory-bounded.
    sample = list(rows)
    if len(sample) > 50000:
        step = len(sample) / 50000
        sample = [sample[int(i * step)] for i in range(50000)]
    matrix = build_v3_matrix(sample)
    result = {}
    for index, name in enumerate(FEATURE_NAMES):
        col = matrix[:, index]
        result[name] = {
            "nonzero_rate": round(float(np.mean(np.abs(col) > 1e-12)), 6),
            "unique_rounded_values": int(len(np.unique(np.round(col, 6)))),
            "std": round(float(np.std(col)), 8),
        }
    return result


def run(rows: Sequence[dict[str, Any]], max_train_rows: int = 25000,
        max_eval_races: int = 1000, epochs: int = 20, repeats: int = 5) -> dict[str, Any]:
    valid = [dict(r) for r in rows if r.get("race_key") and r.get("date")]
    groups = _race_groups(valid)
    ordered = sorted(groups, key=lambda k: (min(str(r.get("date"))[:10] for r in groups[k]), k))
    if len(ordered) < 120:
        raise ValueError("Entity signal audit requires at least 120 dated races.")
    split = max(100, int(len(ordered) * 0.8))
    train_keys, holdout_keys = ordered[:split], ordered[split:]
    train_groups = [groups[k] for k in train_keys]
    selected_train_groups: list[list[dict[str, Any]]] = []
    selected_train_rows = 0
    for group in reversed(train_groups):
        if selected_train_groups and selected_train_rows + len(group) > max_train_rows:
            break
        selected_train_groups.append(group)
        selected_train_rows += len(group)
    train = [row for group in reversed(selected_train_groups) for row in group]
    eval_keys = holdout_keys[-max_eval_races:]
    eval_groups = []
    for key in eval_keys:
        group = groups[key]
        if all(r.get("top3") in (0, 1, False, True) for r in group):
            eval_groups.append(group)
    if not train or not eval_groups:
        raise ValueError("Insufficient train or fully labelled holdout races for entity audit.")
    train = [r for r in train if r.get("top3") in (0, 1, False, True)]
    model = fit_v3_model(train, target_field="top3", epochs=epochs)
    eval_rows: list[dict[str, Any]] = []
    matrices: list[np.ndarray] = []
    labels: list[int] = []
    slices: list[tuple[int, int]] = []
    for group in eval_groups:
        matrix = build_v3_matrix(group, model.feature_names)
        start = len(eval_rows)
        eval_rows.extend(group)
        matrices.append(matrix)
        labels.extend(int(float(r["top3"])) for r in group)
        slices.append((start, start + len(group)))
    x_eval = np.concatenate(matrices, axis=0)
    y_eval = np.asarray(labels, dtype=float)
    importance = permutation_importance(
        model, x_eval, y_eval, slices, ENTITY_FEATURES["jockey"] + ENTITY_FEATURES["trainer"],
        repeats=repeats,
    )
    coefficients = {}
    for name in ENTITY_FEATURES["jockey"] + ENTITY_FEATURES["trainer"]:
        idx = model.feature_names.index(name)
        coefficients[name] = {
            "standardized_coefficient": round(float(model.coefficients[idx]), 8),
            "absolute_magnitude": round(abs(float(model.coefficients[idx])), 8),
        }
    entity_sources = {
        "jockey": field_coverage(valid, ("jockey", "driver")),
        "trainer": field_coverage(valid, ("trainer", "entraineur")),
    }
    # Fail closed: an all-zero audit is not evidence that entity signals do
    # not matter; it means the upstream source fields/features are missing.
    for entity, coverage in entity_sources.items():
        if coverage["present_rows"] == 0:
            raise ValueError(f"No {entity} identities reached the model dataset.")
    feature_distribution = _feature_distribution(valid)
    for entity, names in ENTITY_FEATURES.items():
        if not any(feature_distribution.get(name, {}).get("unique_rounded_values", 0) > 1 for name in names):
            raise ValueError(f"No varying {entity} features reached the model matrix.")
    return {
        "method": "chronological_holdout_entity_signal_audit",
        "dataset_rows": len(valid),
        "dataset_races": len(ordered),
        "train_races": len(train_keys),
        "train_rows": len(train),
        "holdout_races": len(eval_groups),
        "train_period": [min(str(r.get("date"))[:10] for r in groups[k]) for k in (train_keys[0], train_keys[-1])],
        "holdout_period": [min(str(r.get("date"))[:10] for r in groups[k]) for k in (eval_keys[0], eval_keys[-1])],
        "source_identity_coverage": entity_sources,
        "feature_distribution_sample": feature_distribution,
        "standardized_coefficients": coefficients,
        "permutation_importance": importance,
        "production_artifacts_modified": False,
        "betting_gate_modified": False,
        "caveats": [
            "Permutation importance is measured on a chronological holdout and is descriptive, not causal.",
            "Correlated features can share importance; one feature may appear unimportant when a correlated feature substitutes for it.",
            "This is a predictive signal audit, not ROI or market-edge evidence.",
        ],
    }


def main() -> None:
    rows = json.loads(DATASET.read_text(encoding="utf-8"))
    report = run(rows)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "output": str(OUTPUT),
        "train_races": report["train_races"],
        "holdout_races": report["holdout_races"],
        "source_identity_coverage": report["source_identity_coverage"],
        "permutation_importance": report["permutation_importance"],
    }, indent=2))


if __name__ == "__main__":
    main()
