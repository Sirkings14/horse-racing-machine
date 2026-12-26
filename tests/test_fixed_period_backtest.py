import unittest

from src.model.fixed_period_backtest import partition_rows, run_fixed_period_backtest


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
