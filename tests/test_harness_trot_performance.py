import unittest

from src.model.harness_trot_performance import (
    build_prior_km_time_features,
    join_harness_races,
    parse_km_time_seconds,
)


def history_row(date, race_key, number, *, track="PARIS VINCENNES", race_number=1, distance=2700):
    return {
        "race_key": race_key,
        "date": date,
        "track": track,
        "race_number": race_number,
        "distance": distance,
        "horse_number": number,
        "horse_name": "Historical horse label",
    }


def api_race(date="2024-01-03", race_id="api-race-3", *, distance=2700, runners=None):
    if runners is None:
        runners = [
            {
                "number": 1,
                "horse": {"id": "horse-stable-1", "name": "Provider display name"},
                "driver": {"id": "driver-stable-1", "name": "Driver display name"},
                "trainer": {"id": "trainer-stable-1"},
                "km_time": "1:13.6",
                "odds": 2.8,
                "place": 1,
                "status": "finished",
                "start_distance_m": 2700,
                "shoes": {"front": False, "back": False},
                "sulky": "standard",
                "gear_changed": False,
                "galloped": False,
            },
            {
                "number": 2,
                "horse": {"id": "horse-stable-2"},
                "driver": {"id": "driver-stable-2"},
                "trainer": {"id": "trainer-stable-2"},
                "km_time": None,
                "place": 2,
                "status": "finished",
            },
        ]
    return {
        "id": race_id,
        "country": "FR",
        "date": date,
        "off": f"{date}T15:00:00Z",
        "number": 1,
        "distance_m": distance,
        "gait": "trot",
        "status": "result",
        "racecourse": {"id": "stable-track-1", "name": "PARIS VINCENNES"},
        "every_runner": True,
        "runners": runners,
    }


class HarnessTrotPerformanceAdapterTests(unittest.TestCase):
    def test_parses_kilometre_time_to_seconds_per_km(self):
        self.assertEqual(parse_km_time_seconds("1:13.6"), 73.6)
        self.assertEqual(parse_km_time_seconds("2:00.0"), 120.0)
        self.assertIsNone(parse_km_time_seconds(None))
        self.assertIsNone(parse_km_time_seconds("1:73.6"))
        self.assertIsNone(parse_km_time_seconds("73.6"))

    def test_joins_only_on_race_identity_and_exact_full_runner_number_set(self):
        historical = [
            history_row("2024-01-03", "historical-race-3", 1),
            history_row("2024-01-03", "historical-race-3", 2),
        ]
        joined, report = join_harness_races([api_race()], historical)

        self.assertEqual(report["joined_races"], 1)
        self.assertEqual(report["joined_runner_rows"], 2)
        self.assertEqual(report["joined_runner_rows_with_km_time"], 1)
        self.assertEqual(report["joined_runner_rows_with_final_odds"], 1)
        self.assertEqual({row["provider_horse_id"] for row in joined}, {
            "horse-stable-1", "horse-stable-2"
        })
        first = next(row for row in joined if row["horse_number"] == 1)
        self.assertEqual(first["provider_km_time_seconds_per_km"], 73.6)
        self.assertEqual(first["provider_final_win_odds_decimal"], 2.8)
        self.assertEqual(first["provider_driver_id"], "driver-stable-1")
        self.assertEqual(first["provider_trainer_id"], "trainer-stable-1")
        self.assertNotIn("Provider display name", str(first))
        self.assertNotIn("Driver display name", str(first))

    def test_refuses_runner_number_set_mismatch(self):
        historical = [
            history_row("2024-01-03", "historical-race-3", 1),
            history_row("2024-01-03", "historical-race-3", 2),
        ]
        changed_runners = api_race(runners=[
            {"number": 1, "horse": {"id": "horse-stable-1"}, "status": "finished"},
            {"number": 3, "horse": {"id": "horse-stable-3"}, "status": "finished"},
        ])
        joined, report = join_harness_races([changed_runners], historical)
        self.assertEqual(joined, [])
        self.assertEqual(report["runner_number_set_mismatches"], 1)
        self.assertEqual(report["joined_races"], 0)

    def test_refuses_ambiguous_historical_race_identity(self):
        historical = [
            history_row("2024-01-03", "historical-race-A", 1),
            history_row("2024-01-03", "historical-race-A", 2),
            history_row("2024-01-03", "historical-race-B", 1),
            history_row("2024-01-03", "historical-race-B", 2),
        ]
        joined, report = join_harness_races([api_race()], historical)
        self.assertEqual(joined, [])
        self.assertEqual(report["ambiguous_races"], 1)

    def test_refuses_partial_field_and_duplicate_runner_numbers(self):
        historical = [
            history_row("2024-01-03", "historical-race-3", 1),
            history_row("2024-01-03", "historical-race-3", 2),
        ]
        partial = api_race()
        partial["every_runner"] = False
        joined, report = join_harness_races([partial], historical)
        self.assertEqual(joined, [])
        self.assertEqual(report["skipped"]["incomplete_field"], 1)

        duplicate = api_race(runners=[
            {"number": 1, "horse": {"id": "horse-a"}, "status": "finished"},
            {"number": 1, "horse": {"id": "horse-b"}, "status": "finished"},
        ])
        joined, report = join_harness_races([duplicate], historical)
        self.assertEqual(joined, [])
        self.assertEqual(report["skipped"]["duplicate_runner_number"], 1)

    def test_prior_time_features_exclude_same_day_future_and_other_gaits(self):
        base = {
            "provider_horse_id": "horse-stable-1",
            "provider_gait": "trot",
            "distance": 2700,
            "provider_status": "finished",
        }
        rows = [
            {
                **base, "race_key": "r1", "horse_number": 1,
                "date": "2024-01-01", "provider_km_time_seconds_per_km": 74.0,
            },
            {
                **base, "race_key": "r2", "horse_number": 1,
                "date": "2024-01-02", "provider_km_time_seconds_per_km": 73.0,
            },
            {
                **base, "race_key": "r3", "horse_number": 1,
                "date": "2024-01-03", "provider_km_time_seconds_per_km": 71.0,
            },
            {
                **base, "race_key": "r4-monte", "horse_number": 1,
                "date": "2024-01-02", "provider_gait": "monte",
                "provider_km_time_seconds_per_km": 60.0,
            },
            {
                **base, "race_key": "r5-far-distance", "horse_number": 1,
                "date": "2024-01-02", "distance": 3100,
                "provider_km_time_seconds_per_km": 70.0,
            },
        ]
        features = build_prior_km_time_features(rows)
        target = next(item for item in features if item["race_key"] == "r3")
        self.assertEqual(target["prior_same_gait_distance_starts"], 2)
        self.assertEqual(target["prior_timed_starts_last_lookback"], 2)
        self.assertEqual(target["prior_km_time_latest_seconds_per_km"], 73.0)
        self.assertEqual(target["prior_km_time_median_last_lookback"], 73.5)
        self.assertEqual(target["prior_km_time_best_last_lookback"], 73.0)
        self.assertIn("strictly_earlier_calendar_date", target["history_cutoff_policy"])


if __name__ == "__main__":
    unittest.main()
