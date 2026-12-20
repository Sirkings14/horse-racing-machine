from src.model.market_edge_benchmark import build_benchmark


def _settlement(model=0.7, market=0.9, model_top3=True, market_top3=False):
    return {
        "result_verified": True,
        "accepted_for_learning": True,
        "full_field_probability_metrics_available": True,
        "model_multiclass_brier_score": model,
        "market_multiclass_brier_score": market,
        "winner_in_model_top3": model_top3,
        "winner_in_market_top3": market_top3,
    }


def test_aggregates_only_verified_complete_field_settlements():
    report = {
        "comparisons": [
            {"settlement_metrics": _settlement()},
            {"settlement_metrics": _settlement(model=1.0, market=0.8)},
            {"settlement_metrics": {**_settlement(), "result_verified": False}},
            {"settlement_metrics": {**_settlement(), "full_field_probability_metrics_available": False}},
        ]
    }
    result = build_benchmark(report)
    assert result["settled_full_field_races"] == 2
    assert result["paired_probability_scores"]["model_mean_multiclass_brier"] == 0.85
    assert result["paired_probability_scores"]["market_mean_multiclass_brier"] == 0.85
    assert result["paired_probability_scores"]["races_model_brier_better"] == 1
    assert result["paired_probability_scores"]["races_market_brier_better"] == 1
    assert result["research_gate"]["production_approved"] is False
    assert result["policy"]["roi_claim_permitted"] is False


def test_empty_report_fails_closed_without_fabricating_metrics():
    result = build_benchmark({})
    assert result["settled_full_field_races"] == 0
    assert result["paired_probability_scores"]["model_mean_multiclass_brier"] is None
    assert result["winner_top3_comparison"]["model_winner_top3_rate"] is None
    assert result["research_gate"]["minimum_sample_reached"] is False
