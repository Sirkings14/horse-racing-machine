"""Aggregate paired model-versus-market evidence without making betting claims.

Only settled comparisons with complete priced fields and verified results enter
probability-score aggregates. This report is research-only and never authorizes
real-money betting or changes the live NO_BET policy.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parents[2]
INPUT_FILE = BASE_DIR / "data" / "evaluation" / "live_market_comparison.json"
OUTPUT_FILE = BASE_DIR / "data" / "evaluation" / "market_edge_benchmark.json"
MIN_SETTLED_FULL_FIELD_RACES = 200


def _valid_score(value: Any) -> float | None:
    try:
        score = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return score if math.isfinite(score) and score >= 0.0 else None


def build_benchmark(report: dict[str, Any]) -> dict[str, Any]:
    comparisons = report.get("comparisons")
    if not isinstance(comparisons, list):
        comparisons = []

    settled = 0
    model_better = 0
    ties = 0
    model_brier_total = 0.0
    market_brier_total = 0.0
    model_top3_wins = 0
    market_top3_wins = 0
    top3_denominator = 0

    for comparison in comparisons:
        if not isinstance(comparison, dict):
            continue
        settlement = comparison.get("settlement_metrics")
        if not isinstance(settlement, dict):
            continue
        if settlement.get("result_verified") is not True or settlement.get("accepted_for_learning") is not True:
            continue
        if settlement.get("full_field_probability_metrics_available") is not True:
            continue

        model_score = _valid_score(settlement.get("model_multiclass_brier_score"))
        market_score = _valid_score(settlement.get("market_multiclass_brier_score"))
        if model_score is None or market_score is None:
            continue

        settled += 1
        model_brier_total += model_score
        market_brier_total += market_score
        if model_score < market_score:
            model_better += 1
        elif model_score == market_score:
            ties += 1

        model_top3 = settlement.get("winner_in_model_top3")
        market_top3 = settlement.get("winner_in_market_top3")
        if isinstance(model_top3, bool) and isinstance(market_top3, bool):
            model_top3_wins += int(model_top3)
            market_top3_wins += int(market_top3)
            top3_denominator += 1

    mean_model = model_brier_total / settled if settled else None
    mean_market = market_brier_total / settled if settled else None
    relative_brier_improvement = (
        (mean_market - mean_model) / mean_market
        if mean_model is not None and mean_market is not None and mean_market > 0
        else None
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "research_evidence_accumulating" if settled else "awaiting_complete_settled_comparisons",
        "settled_full_field_races": settled,
        "paired_probability_scores": {
            "model_mean_multiclass_brier": round(mean_model, 8) if mean_model is not None else None,
            "market_mean_multiclass_brier": round(mean_market, 8) if mean_market is not None else None,
            "relative_brier_improvement_vs_market": round(relative_brier_improvement, 8) if relative_brier_improvement is not None else None,
            "races_model_brier_better": model_better,
            "races_tied": ties,
            "races_market_brier_better": settled - model_better - ties,
        },
        "winner_top3_comparison": {
            "races_with_both_top3_flags": top3_denominator,
            "model_winner_top3_rate": round(model_top3_wins / top3_denominator, 6) if top3_denominator else None,
            "market_winner_top3_rate": round(market_top3_wins / top3_denominator, 6) if top3_denominator else None,
        },
        "research_gate": {
            "minimum_sample_reached": settled >= MIN_SETTLED_FULL_FIELD_RACES,
            "model_mean_brier_beats_market": (
                mean_model < mean_market if mean_model is not None and mean_market is not None else False
            ),
            "production_approved": False,
        },
        "policy": {
            "research_only": True,
            "real_money_authorized": False,
            "roi_claim_permitted": False,
            "no_bet_policy_unchanged": True,
            "requires_verified_result_and_complete_priced_field": True,
            "brier_advantage_is_not_profitability_evidence": True,
        },
    }


def main() -> dict[str, Any]:
    try:
        source = json.loads(INPUT_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        source = {}
    benchmark = build_benchmark(source if isinstance(source, dict) else {})
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(benchmark, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    print(json.dumps(benchmark, indent=2, ensure_ascii=False))
    return benchmark


if __name__ == "__main__":
    main()
