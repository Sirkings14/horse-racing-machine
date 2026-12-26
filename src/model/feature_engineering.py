from __future__ import annotations

from typing import Any, Dict, Iterable, List, Sequence, Tuple

import numpy as np


FEATURE_NAMES = [
    "favorites_score",
    "form_score",
    "class_score",
    "progress_score",
    "regularity_score",
    "ranking_average_score",
    "ranking_presence_score",
    "distance_score",
    "field_size_score",
]


def safe_float(value: Any) -> float:
    try:
        if value is None or value == "":
            return 0.0
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def inverse_rank(value: Any, max_rank: float = 10.0) -> float:
    rank = safe_float(value)
    if rank <= 0:
        return 0.0
    return max(0.0, (max_rank + 1.0 - min(rank, max_rank)) / max_rank)


def row_to_features(row: Dict[str, Any]) -> List[float]:
    distance = safe_float(row.get("distance"))
    runners = safe_float(row.get("runners_count"))
    ranking_average = safe_float(row.get("ranking_average"))
    presence = safe_float(row.get("ranking_presence"))

    return [
        inverse_rank(row.get("favorites_rank")),
        inverse_rank(row.get("form_rank")),
        inverse_rank(row.get("class_rank")),
        inverse_rank(row.get("progress_rank")),
        inverse_rank(row.get("regularity_rank")),
        inverse_rank(ranking_average, max_rank=10.0),
        min(presence / 5.0, 1.0),
        min(distance / 3000.0, 2.0),
        min(runners / 20.0, 2.0),
    ]


def build_matrix(rows: Sequence[Dict[str, Any]], feature_names: Sequence[str] | None = None) -> np.ndarray:
    selected = list(FEATURE_NAMES if feature_names is None else feature_names)
    unknown = sorted(set(selected) - set(FEATURE_NAMES))
    if unknown:
        raise ValueError(f"Unsupported feature names: {unknown}")
    if len(selected) != len(set(selected)):
        raise ValueError("Feature names must be unique.")
    if not rows:
        return np.empty((0, len(selected)), dtype=float)
    indices = [FEATURE_NAMES.index(name) for name in selected]
    return np.asarray([[row_to_features(row)[index] for index in indices] for row in rows], dtype=float)


def standardize_fit(x: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    mean = x.mean(axis=0) if len(x) else np.zeros(x.shape[1], dtype=float)
    std = x.std(axis=0) if len(x) else np.ones(x.shape[1], dtype=float)
    std = np.where(std < 1e-9, 1.0, std)
    return (x - mean) / std, mean, std


def standardize_apply(x: np.ndarray, mean: np.ndarray, std: np.ndarray) -> np.ndarray:
    safe_std = np.where(std < 1e-9, 1.0, std)
    return (x - mean) / safe_std


def rows_by_race(rows: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        key = str(row.get("race_key") or "")
        if key:
            grouped.setdefault(key, []).append(row)
    return grouped
