import unittest

from src.model.market_edge_benchmark import build_benchmark


def settlement(model=0.7, market=0.9, model_top3=True, market_top3=False):
    return {
        "result_verified": True,
        "accepted_for_learning": True,
        "full_field_probability_metrics_available": True,
        "model_multiclass_brier_score": model,
        "market_multiclass_brier_score": market,
        "winner_in_model_top3": model_top3,
        "winner_in_market_top3": market_top3,
    }


class MarketEdgeBenchmarkTests(unittest.TestCase):
    def test_aggregates_only_verified_complete_field_settlements(self):
        report = {
            "comparisons": [
                {"settlement_metrics": settlement()},
                {"settlement_metrics": settlement(model=1.0, market=0.8)},
                {"settlement_metrics": {**settlement(), "result_verified": False}},
                {"settlement_metrics": {**settlement(), "full_field_probability_metrics_available": False}},
            ]
        }
        result = build_benchmark(report)
        self.assertEqual(result["settled_full_field_races"], 2)
        self.assertEqual(result["paired_probability_scores"]["model_mean_multiclass_brier"], 0.85)
        self.assertEqual(result["paired_probability_scores"]["market_mean_multiclass_brier"], 0.85)
        self.assertEqual(result["paired_probability_scores"]["races_model_brier_better"], 1)
        self.assertEqual(result["paired_probability_scores"]["races_market_brier_better"], 1)
        self.assertFalse(result["research_gate"]["production_approved"])
        self.assertFalse(result["policy"]["roi_claim_permitted"])

    def test_empty_report_fails_closed_without_fabricating_metrics(self):
        result = build_benchmark({})
        self.assertEqual(result["settled_full_field_races"], 0)
        self.assertIsNone(result["paired_probability_scores"]["model_mean_multiclass_brier"])
        self.assertIsNone(result["winner_top3_comparison"]["model_winner_top3_rate"])
        self.assertFalse(result["research_gate"]["minimum_sample_reached"])


if __name__ == "__main__":
    unittest.main()
