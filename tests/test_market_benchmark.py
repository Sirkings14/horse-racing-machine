import unittest

from src.model.market_benchmark import build_market_benchmark


def comparison(race_key, captured, winner=1, model_order=(1, 2, 3), market_order=(2, 1, 3)):
    model_probabilities = {number: probability for number, probability in zip(model_order, (0.6, 0.3, 0.1))}
    market_probabilities = {number: probability for number, probability in zip(market_order, (0.5, 0.3, 0.2))}
    runners = []
    for number in (1, 2, 3):
        runners.append({
            "horse_number": number,
            "model_probability_winner": model_probabilities[number],
            "normalized_market_share": market_probabilities[number],
        })
    model_rank = {number: index for index, number in enumerate(model_order, start=1)}
    market_rank = {number: index for index, number in enumerate(market_order, start=1)}
    return {
        "race_key": race_key,
        "snapshot_captured_at": captured,
        "race": {"runners_count": 3},
        "runner_comparison": runners,
        "settlement_metrics": {
            "result_verified": True,
            "full_field_probability_metrics_available": True,
            "model_multiclass_brier_score": 0.3,
            "market_multiclass_brier_score": 0.4,
            "winner_number": winner,
            "winner_in_model_top3": model_rank[winner] <= 3,
            "winner_in_market_top3": market_rank[winner] <= 3,
            "winner_in_model_top5": True,
            "winner_in_market_top5": True,
        },
    }


class MarketBenchmarkTests(unittest.TestCase):
    def test_deduplicates_multiple_snapshots_and_uses_latest(self):
        old = comparison("race-a", "2026-10-01T09:00:00+00:00")
        new = comparison("race-a", "2026-10-01T10:00:00+00:00", winner=2)
        report = build_market_benchmark([old, new], min_races=2)
        self.assertEqual(report["unique_complete_field_races"], 1)
        self.assertEqual(report["status"], "descriptive_only")

    def test_excludes_partial_or_unverified_settlements(self):
        partial = comparison("race-a", "2026-10-01T10:00:00+00:00")
        partial["settlement_metrics"]["full_field_probability_metrics_available"] = False
        unverified = comparison("race-b", "2026-10-02T10:00:00+00:00")
        unverified["settlement_metrics"]["result_verified"] = False
        report = build_market_benchmark([partial, unverified], min_races=1)
        self.assertEqual(report["unique_complete_field_races"], 0)

    def test_reports_paired_scores_calibration_and_edge_buckets(self):
        rows = [
            comparison(f"race-{index}", f"2026-10-{index + 1:02d}T10:00:00+00:00")
            for index in range(3)
        ]
        report = build_market_benchmark(rows, min_races=3)
        self.assertEqual(report["unique_complete_field_races"], 3)
        self.assertEqual(report["status"], "minimum_sample_reached")
        self.assertAlmostEqual(report["metrics"]["model_minus_market_brier"], -0.1)
        self.assertIsNotNone(report["calibration"]["model"]["ece"])
        self.assertTrue(report["model_minus_market_edge_buckets"])
        self.assertFalse(report["research_policy"]["real_money_authorized"])
        self.assertFalse(report["research_policy"]["model_promotion_authorized"])


if __name__ == "__main__":
    unittest.main()
