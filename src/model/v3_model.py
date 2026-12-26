from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Sequence
import numpy as np
from src.model.v3_features import FEATURE_NAMES, build_v3_matrix
from src.model.calibration import apply_sigmoid_calibrator


def v3_ranking_score(raw_winner_probability: float, top3_probability: float, top5_probability: float, disagreement_penalty: float = 0.15) -> tuple[float, float]:
    """Preserve the ranking ensemble's original scale using raw classifier outputs.

    Race-normalized winner probabilities are for coherent reporting and
    probability evaluation; they must not replace this raw winner score inside
    the established mixed-target ranking formula.
    """
    values = np.asarray([raw_winner_probability, top3_probability, top5_probability], dtype=float)
    if not np.all(np.isfinite(values)) or np.any(values < 0.0) or np.any(values > 1.0):
        raise ValueError("Ranking inputs must be finite values in [0, 1].")
    if not np.isfinite(disagreement_penalty) or disagreement_penalty < 0.0:
        raise ValueError("Disagreement penalty must be finite and non-negative.")
    disagreement = float(np.std(values))
    raw_score = 0.25 * float(values[0]) + 0.50 * float(values[1]) + 0.25 * float(values[2])
    return max(0.0, raw_score - disagreement_penalty * disagreement), disagreement


def normalize_race_probabilities(probabilities: Sequence[float]) -> np.ndarray:
    """Turn independent per-runner win estimates into a single-winner distribution."""
    values = np.asarray(probabilities, dtype=float)
    if values.ndim != 1:
        raise ValueError("Race probabilities must be a one-dimensional sequence.")
    if values.size == 0:
        raise ValueError("Cannot normalize an empty race field.")
    if not np.all(np.isfinite(values)) or np.any(values < 0.0) or np.any(values > 1.0):
        raise ValueError("Per-runner win estimates must be finite values in [0, 1].")
    total = float(np.sum(values))
    if not np.isfinite(total) or total <= 0.0:
        raise ValueError("Cannot normalize a race with zero or invalid win-probability mass.")
    return values / total


@dataclass
class V3LogisticModel:
    feature_names: list[str]
    mean: list[float]
    std: list[float]
    intercept: float
    coefficients: list[float]
    positive_weight: float
    calibration: dict | None = None

    def predict_proba(self, rows: Sequence[dict[str, Any]]) -> np.ndarray:
        x = build_v3_matrix(rows, self.feature_names)
        if len(x) == 0:
            return np.empty(0, dtype=float)
        # Align matrix columns to this artifact's feature_names so an older
        # production model (e.g. 36 features) still works after the feature
        # vector is extended for challenger training.
        from src.model.v3_features import FEATURE_NAMES as CURRENT_FEATURE_NAMES
        if list(self.feature_names) != list(CURRENT_FEATURE_NAMES):
            index = {name: i for i, name in enumerate(CURRENT_FEATURE_NAMES)}
            cols = []
            for name in self.feature_names:
                if name in index:
                    cols.append(x[:, index[name]])
                else:
                    cols.append(np.zeros(len(x), dtype=float))
            x = np.column_stack(cols) if cols else np.zeros((len(x), 0), dtype=float)
        mean = np.asarray(self.mean, dtype=float)
        std = np.where(np.asarray(self.std, dtype=float) < 1e-9, 1.0, np.asarray(self.std, dtype=float))
        z = (x - mean) / std
        logits = np.clip(self.intercept + z @ np.asarray(self.coefficients, dtype=float), -30.0, 30.0)
        weighted = 1.0 / (1.0 + np.exp(-logits))
        denominator = self.positive_weight * (1.0 - weighted) + weighted
        raw = np.clip(weighted / np.maximum(denominator, 1e-12), 0.0, 1.0)
        return np.asarray([apply_sigmoid_calibrator(v, self.calibration) for v in raw], dtype=float)

    def to_dict(self) -> dict[str, Any]:
        return {"model_type":"v3_evidence_logistic","feature_names":self.feature_names,"mean":self.mean,"std":self.std,"intercept":self.intercept,"coefficients":self.coefficients,"positive_weight":self.positive_weight,"calibration":self.calibration}

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "V3LogisticModel":
        return cls(list(payload["feature_names"]), list(payload["mean"]), list(payload["std"]), float(payload["intercept"]), list(payload["coefficients"]), float(payload.get("positive_weight",1.0)),payload.get("calibration"))

def known_binary_targets(rows: Sequence[dict[str, Any]], target_field: str) -> tuple[list[int], list[int]]:
    """Return indices and labels only for explicitly observed binary targets."""
    indices: list[int] = []
    labels: list[int] = []
    for index, row in enumerate(rows):
        value = row.get(target_field)
        if isinstance(value, bool):
            label = int(value)
        else:
            try:
                numeric = float(value)
            except (TypeError, ValueError, OverflowError):
                continue
            if not np.isfinite(numeric) or numeric not in (0.0, 1.0):
                continue
            label = int(numeric)
        indices.append(index)
        labels.append(label)
    return indices, labels


def evaluation_labels_complete(rows: Sequence[dict[str, Any]], required_targets: Sequence[str] = ("won", "top3")) -> bool:
    """True only if every runner has every binary target required for scoring."""
    if not rows:
        return False
    return all(len(known_binary_targets(rows, target)[0]) == len(rows) for target in required_targets)


def fit_v3_model(rows: Sequence[dict[str, Any]], target_field: str="top3", epochs: int=900, learning_rate: float=0.03, l2: float=1.5, feature_names: Sequence[str] | None = None) -> V3LogisticModel:
    if not rows: raise ValueError("Cannot train V3 on empty rows.")
    selected_features = list(FEATURE_NAMES if feature_names is None else feature_names)
    x_all=build_v3_matrix(rows, selected_features)
    known_indices, known_labels = known_binary_targets(rows, target_field)
    if not known_indices:
        raise ValueError(f"No known binary labels available for target {target_field}.")
    x=x_all[known_indices]
    y=np.asarray(known_labels,dtype=float)
    positive=float(y.sum()); negative=float(len(y)-positive)
    if positive<=0 or negative<=0: raise ValueError("V3 training data needs positive and negative examples.")
    mean=x.mean(axis=0); std=np.where(x.std(axis=0)<1e-9,1.0,x.std(axis=0)); z=(x-mean)/std
    weights=np.where(y>0.5,negative/positive,1.0)
    intercept=float(np.log(positive/negative)); coefficients=np.zeros(z.shape[1],dtype=float)
    for _ in range(epochs):
        p=1.0/(1.0+np.exp(-np.clip(intercept+z@coefficients,-30.0,30.0)))
        error=(p-y)*weights
        intercept-=learning_rate*float(error.mean())
        coefficients-=learning_rate*((z.T@error)/len(y)+l2*coefficients/len(y))
    return V3LogisticModel(selected_features,mean.tolist(),std.tolist(),intercept,coefficients.tolist(),negative/positive)
