import unittest

from src.model.fixed_period_backtest import _segment_labels, partition_rows, run_fixed_period_backtest, summarize_holdout_segments


class FixedPeriodBacktestTests(unittest.TestCase):
    def test_training_and_evaluation_periods_are_strict_and_disjoint(self):
        rows = [
            {"race_key": "2023-12-31|TRACK|1", "horse_number": 1},
            {"race_key": "2024-01-01|TRACK|1", "horse_number": 1},
            {"race_key": "2025-12-31|TRACK|2", "horse_number": 2},
            {"race_key": "2026-01-01|TRACK|1", "horse_number": 1},
            {"race_key": "2026-12-26|TRACK|3", "horse_number": 3},
            {"race_key": "not-a-date|TRACK|4", "horse_number": 4},
        ]
        train, evaluation = partition_rows(rows)
        self.assertEqual(set(train), {"2024-01-01|TRACK|1", "2025-12-31|TRACK|2"})
        self.assertEqual(set(evaluation), {"2026-01-01|TRACK|1", "2026-12-26|TRACK|3"})
        self.assertFalse(set(train) & set(evaluation))

    def test_segment_labels_use_fields_present_in_model_feature_schema(self):
        rows = [
            {"horse_number": 1, "favorites_rank": 1, "form_rank": 2},
            {"horse_number": 2, "favorites_rank": 2, "form_rank": 1},
            {"horse_number": 3, "favorites_rank": 3, "form_rank": 3},
            {"horse_number": 4, "favorites_rank": 4, "form_rank": 4},
        ]
        labels = _segment_labels("2026-02-01|TRACK|1", rows)
        self.assertEqual(labels["favorites_form_agreement"], "high_2_or_3_shared")
        self.assertNotIn("race_type", labels)

    def test_segment_summary_compares_model_to_favorites_and_hides_small_samples(self):
        races = []
        for index in range(12):
            races.append({
                "winner_hit_at_3": index < 7,
                "top3_coverage_by_top3": 1.5,
                "segments": {"field_size": "medium_9_12", "distance": "middle_1401_2200m"},
                "baselines": {"favorites": {
                    "winner_hit_at_3": index < 8,
                    "top3_coverage_by_top3": 1.7,
                }},
            })
        races.append({
            "winner_hit_at_3": True,
            "top3_coverage_by_top3": 2.0,
            "segments": {"field_size": "small_<=8"},
            "baselines": {"favorites": {
                "winner_hit_at_3": True,
                "top3_coverage_by_top3": 2.0,
            }},
        })
        report = summarize_holdout_segments(races, min_races=10)
        scored = report["field_size"]["medium_9_12"]
        self.assertEqual(scored["status"], "scored")
        self.assertEqual(scored["races"], 12)
        self.assertEqual(scored["winner_hit_rate_at_3_delta_vs_favorites"], -0.0833)
        self.assertEqual(report["field_size"]["small_<=8"]["status"], "insufficient_segment_sample")

    def test_insufficient_fixed_period_data_fails_closed(self):
        rows = [
            {"race_key": "2025-01-01|TRACK|1", "horse_number": 1, "top3": 1, "won": 1},
            {"race_key": "2026-01-01|TRACK|1", "horse_number": 1, "top3": 1, "won": 1},
        ]
        report = run_fixed_period_backtest(rows)
        self.assertEqual(report["status"], "insufficient_data")
        self.assertIsNone(report["metrics"])
        self.assertTrue(report["leakage_checks"]["race_keys_disjoint"])


if __name__ == "__main__":
    unittest.main()
