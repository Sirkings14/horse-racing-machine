import unittest

from scripts.audit_harness_france_yesterday import summarize_races


class HarnessFranceYesterdayAuditTests(unittest.TestCase):
    def test_aggregates_gait_runner_ids_times_and_race_completeness(self):
        races = [
            {
                "id": "race-1",
                "country": "FR",
                "date": "2026-12-24",
                "gait": "trot",
                "status": "result",
                "racecourse": {"id": "track-1", "name": "Hidden track name"},
                "every_runner": True,
                "sectionals": None,
                "field_quality": {
                    "runners": 2, "post": 2, "driver": 2,
                    "trainer": 2, "km_time": 1, "odds": 2, "prize": 1,
                },
                "runners": [
                    {
                        "number": 1,
                        "horse": {"id": "horse-1", "name": "Do not print"},
                        "driver": {"id": "driver-1"},
                        "trainer": {"id": "trainer-1"},
                        "km_time": "1:16.1",
                        "calls": None,
                        "last_quarter_s": None,
                        "finish_time_s": None,
                    },
                    {
                        "number": 2,
                        "horse": {"id": "horse-2"},
                        "driver": {"id": "driver-2"},
                        "trainer": {"id": "trainer-2"},
                        "km_time": None,
                        "calls": None,
                    },
                ],
            },
            {
                "id": "race-2",
                "country": "FR",
                "date": "2026-12-24",
                "gait": "pace",
                "status": "result",
                "racecourse": {"id": "track-2"},
                "every_runner": False,
                "sectionals": {"quarters_s": [30.1, 29.8]},
                "field_quality": {
                    "runners": 1, "post": 0, "driver": 1,
                    "trainer": 1, "km_time": 1, "odds": 0, "prize": 0,
                },
                "runners": [
                    {
                        "number": 3,
                        "horse": {"id": "horse-3"},
                        "driver": {"id": "driver-3"},
                        "trainer": {"id": "trainer-3"},
                        "km_time": "1:15.0",
                        "calls": [{"position": 2}],
                        "last_quarter_s": 29.8,
                    },
                ],
            },
        ]
        report = summarize_races(races, pages_read=1, pagination_complete=True, provider_total=2)

        self.assertEqual(report["races_returned"], 2)
        self.assertEqual(report["unique_race_ids"], 2)
        self.assertEqual(report["gaits"], {"pace": 1, "trot": 1})
        self.assertEqual(report["every_runner_true"], 1)
        self.assertEqual(report["every_runner_false"], 1)
        self.assertEqual(report["sectionals_present_races"], 1)
        self.assertEqual(report["runner_totals"]["runner_rows"], 3)
        self.assertEqual(report["runner_totals"]["horse_id_present_pct"], 100.0)
        self.assertEqual(report["runner_totals"]["km_time_present_pct"], 66.7)
        self.assertEqual(report["runner_totals"]["calls_present_pct"], 33.3)
        self.assertEqual(report["runner_totals"]["runner_odds_value_present_pct"], 0.0)
        self.assertEqual(report["runner_totals"]["market_odds_value_present_pct"], 0.0)
        self.assertEqual(report["field_quality_runner_level_pct"]["odds"], 66.7)
        self.assertEqual(report["field_quality_runner_level_pct"]["km_time"], 66.7)
        self.assertEqual(report["runner_count_mismatches_vs_field_quality"], 0)
        self.assertNotIn("Hidden track name", str(report))
        self.assertNotIn("Do not print", str(report))
        self.assertNotIn("horse-1", str(report))

    def test_records_missing_and_duplicate_race_ids_without_leaking_source_data(self):
        report = summarize_races(
            [{"id": "same", "runners": [{"number": 1, "horse": {"name": "private"}}]},
             {"id": "same", "runners": []},
             {"runners": []}],
            pages_read=1,
            pagination_complete=True,
            provider_total=3,
        )
        self.assertEqual(report["unique_race_ids"], 1)
        self.assertEqual(report["duplicate_or_missing_race_ids"], 2)
        self.assertNotIn("private", str(report))

    def test_empty_day_returns_valid_zero_denominators(self):
        report = summarize_races([], pages_read=1, pagination_complete=True, provider_total=0)
        self.assertEqual(report["races_returned"], 0)
        self.assertEqual(report["runner_totals"]["runner_rows"], 0)
        self.assertIsNone(report["runner_totals"]["km_time_present_pct"])
        self.assertIsNone(report["racecourse_id_coverage_pct"])

    def test_reports_incomplete_pagination(self):
        report = summarize_races(
            [{"id": "race-1", "runners": []}],
            pages_read=5,
            pagination_complete=False,
            provider_total=300,
        )
        self.assertFalse(report["pagination_complete"])
        self.assertEqual(report["provider_total_races"], 300)


if __name__ == "__main__":
    unittest.main()
