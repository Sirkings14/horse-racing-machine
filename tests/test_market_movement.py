import unittest

from src.model.market_movement import build_market_movement_report


def snapshot(captured_at, odds=None, **overrides):
    row = {
        "race_key": "2026-10-12|AUTEUIL|1",
        "captured_at": captured_at,
        "price_timestamp": captured_at,
        "race_off_at": "2026-10-12T10:15:00+00:00",
        "source": "example-market",
        "source_type": "bookmaker_win",
        "market_type": "winner",
        "source_url": "https://example.com/race/1",
        "odds": odds or {"1": 4.0, "2": 5.0, "3": 10.0},
    }
    row.update(overrides)
    return row


class MarketMovementTests(unittest.TestCase):
    def test_tracks_opening_to_latest_prices_and_market_share(self):
        report = build_market_movement_report([
            snapshot("2026-10-12T09:00:00+00:00", {"1": 4.0, "2": 5.0, "3": 10.0}),
            snapshot("2026-10-12T09:30:00+00:00", {"1": 3.0, "2": 6.0, "3": 12.0}),
        ])

        self.assertEqual(report["races_with_comparable_movement"], 1)
        race = report["races"][0]
        self.assertEqual(race["snapshot_count"], 2)
        self.assertEqual(race["favorite_sequence"], [1, 1])
        horse_one = next(row for row in race["runner_movements"] if row["horse_number"] == 1)
        self.assertEqual(horse_one["opening_decimal_odds"], 4.0)
        self.assertEqual(horse_one["latest_decimal_odds"], 3.0)
        self.assertGreater(horse_one["market_share_change_percentage_points"], 0)
        self.assertTrue(report["research_policy"]["research_only"])
        self.assertFalse(report["research_policy"]["real_money_authorized"])
        self.assertFalse(report["research_policy"]["betting_recommendations_generated"])

    def test_rejects_post_off_snapshots(self):
        report = build_market_movement_report([
            snapshot("2026-10-12T09:00:00+00:00"),
            snapshot("2026-10-12T10:16:00+00:00", race_off_at="2026-10-12T10:15:00+00:00"),
        ])
        self.assertEqual(report["races_with_comparable_movement"], 0)
        self.assertEqual(report["snapshots_rejected"]["invalid_or_unverified_snapshot"], 1)

    def test_excludes_races_when_runner_field_changes(self):
        report = build_market_movement_report([
            snapshot("2026-10-12T09:00:00+00:00"),
            snapshot("2026-10-12T09:30:00+00:00", {"1": 4.0, "2": 5.0}),
        ])
        self.assertEqual(report["races_with_comparable_movement"], 0)
        self.assertEqual(report["races_excluded"]["runner_field_changed"], 1)

    def test_requires_two_distinct_snapshots(self):
        one = snapshot("2026-10-12T09:00:00+00:00")
        report = build_market_movement_report([one, dict(one)])
        self.assertEqual(report["races_with_comparable_movement"], 0)
        self.assertEqual(report["races_excluded"]["fewer_than_two_snapshots"], 1)

    def test_does_not_mix_sources(self):
        report = build_market_movement_report([
            snapshot("2026-10-12T09:00:00+00:00"),
            snapshot("2026-10-12T09:30:00+00:00", source="another-market"),
        ])
        self.assertEqual(report["races_with_comparable_movement"], 0)
        self.assertEqual(report["races_excluded"]["mixed_sources_or_markets"], 1)


if __name__ == "__main__":
    unittest.main()
