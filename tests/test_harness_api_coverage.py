import unittest

from scripts.check_harness_api_coverage import summarize_coverage


class HarnessCoverageSummaryTests(unittest.TestCase):
    def test_selects_only_france_2024_to_2026_and_computes_clear_denominators(self):
        payload = {
            "data": [
                {
                    "code": "SE",
                    "seasons": [{"season": 2025, "fields_pct": {"km_time": 99}}],
                },
                {
                    "code": "FR",
                    "seasons": [
                        {"season": 2023, "fields_pct": {"km_time": 20}},
                        {
                            "season": 2025,
                            "to_date": False,
                            "meetings": 100,
                            "races": 1200,
                            "races_expected": 1300,
                            "results": 1190,
                            "partial_cards": 10,
                            "starters": 14000,
                            "starters_no_km": 3000,
                            "starters_no_time_taken": 20,
                            "fields_pct": {"km_time": 78.5, "odds": 53.0},
                            "pre_off_prices_pct": 0.0,
                        },
                        {
                            "season": 2026,
                            "to_date": True,
                            "races": 400,
                            "results": 390,
                            "starters": 80,
                            "starters_no_km": 4,
                            "partial_cards": 0,
                            "fields_pct": {"km_time": 82.0},
                            "pre_off_prices_pct": 0.0,
                        },
                    ],
                },
            ]
        }
        report = summarize_coverage(payload)
        self.assertEqual(report["country"], "FR")
        self.assertEqual(report["seasons_returned"], [2025, 2026])

        season_2025 = report["season_coverage"][0]
        self.assertEqual(season_2025["fields_pct"]["km_time"], 78.5)
        self.assertEqual(season_2025["fields_pct"]["odds"], 53.0)
        self.assertEqual(season_2025["totals"]["starters_no_time_taken"], 20)
        self.assertEqual(
            season_2025["derived_metrics_pct"]["starters_with_km_time"], 78.6
        )
        self.assertEqual(
            season_2025["derived_metrics_pct"]["races_held_vs_expected"], 92.3
        )
        self.assertEqual(
            season_2025["derived_metrics_pct"]["complete_result_cards"], 99.2
        )

        season_2026 = report["season_coverage"][1]
        self.assertTrue(season_2026["to_date"])
        self.assertEqual(
            season_2026["derived_metrics_pct"]["starters_with_km_time"], 95.0
        )
        self.assertIsNone(season_2026["derived_metrics_pct"]["races_held_vs_expected"])

    def test_rejects_missing_country(self):
        with self.assertRaisesRegex(ValueError, "country FR"):
            summarize_coverage({"data": [{"code": "SE", "seasons": []}]})

    def test_rejects_malformed_data(self):
        with self.assertRaisesRegex(ValueError, "data list"):
            summarize_coverage({"data": None})

    def test_rejects_missing_season_list(self):
        with self.assertRaisesRegex(ValueError, "seasons list"):
            summarize_coverage({"data": [{"code": "FR"}]})

    def test_does_not_divide_by_zero_or_accept_inconsistent_starter_counts(self):
        payload = {
            "data": [
                {
                    "code": "FR",
                    "seasons": [{
                        "season": 2024,
                        "starters": 10,
                        "starters_no_km": 11,
                        "races": 0,
                        "races_expected": 0,
                        "results": 0,
                        "partial_cards": 0,
                    }],
                }
            ]
        }
        metrics = summarize_coverage(payload)["season_coverage"][0]["derived_metrics_pct"]
        self.assertIsNone(metrics["starters_with_km_time"])
        self.assertIsNone(metrics["races_held_vs_expected"])
        self.assertIsNone(metrics["complete_result_cards"])


if __name__ == "__main__":
    unittest.main()
