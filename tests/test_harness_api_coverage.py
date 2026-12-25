import unittest

from scripts.check_harness_api_coverage import summarize_coverage


class HarnessCoverageSummaryTests(unittest.TestCase):
    def test_selects_only_france_2024_to_2026(self):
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
                            "races": 1200,
                            "results": 1190,
                            "starters": 14000,
                            "starters_no_km": 3000,
                            "fields_pct": {"km_time": 78.5, "odds": 53.0},
                            "pre_off_prices_pct": 0.0,
                        },
                        {
                            "season": 2026,
                            "to_date": True,
                            "races": 400,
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
        self.assertEqual(report["season_coverage"][0]["fields_pct"]["km_time"], 78.5)
        self.assertEqual(report["season_coverage"][0]["fields_pct"]["odds"], 53.0)
        self.assertEqual(report["season_coverage"][1]["to_date"], True)

    def test_rejects_missing_country(self):
        with self.assertRaisesRegex(ValueError, "country FR"):
            summarize_coverage({"data": [{"code": "SE", "seasons": []}]})

    def test_rejects_malformed_data(self):
        with self.assertRaisesRegex(ValueError, "data list"):
            summarize_coverage({"data": None})

    def test_rejects_missing_season_list(self):
        with self.assertRaisesRegex(ValueError, "seasons list"):
            summarize_coverage({"data": [{"code": "FR"}]})


if __name__ == "__main__":
    unittest.main()
