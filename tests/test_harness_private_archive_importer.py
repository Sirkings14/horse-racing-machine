import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.build_harness_trot_private_features as importer


def api_race():
    return {
        "id": "hr_race_1",
        "country": "FR",
        "date": "2024-01-03",
        "number": 1,
        "distance_m": 2700,
        "gait": "trot",
        "status": "result",
        "every_runner": True,
        "racecourse": {"id": "track-id", "name": "PARIS VINCENNES"},
        "runners": [
            {
                "number": 1,
                "horse": {"id": "horse-1"},
                "driver": {"id": "driver-1"},
                "trainer": {"id": "trainer-1"},
                "km_time": "1:13.6",
                "odds": 3.4,
                "place": 1,
                "status": "finished",
            },
            {
                "number": 2,
                "horse": {"id": "horse-2"},
                "driver": {"id": "driver-2"},
                "trainer": {"id": "trainer-2"},
                "km_time": None,
                "place": 2,
                "status": "finished",
            },
        ],
    }


class HarnessPrivateArchiveImporterTests(unittest.TestCase):
    def test_reads_ndjson_gzip_records_and_json_envelopes(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "archive.ndjson.gz"
            race = api_race()
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write(json.dumps(race) + "\n")
                handle.write(json.dumps({"data": [race]}) + "\n")

            rows = list(importer.iter_archive_records([path]))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["id"], "hr_race_1")
            self.assertEqual(rows[1]["country"], "FR")

    def test_reads_pretty_json_export_documents(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "archive.json"
            path.write_text(
                json.dumps({"data": [api_race()]}, indent=2),
                encoding="utf-8",
            )
            rows = list(importer.iter_archive_records([path]))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["id"], "hr_race_1")

    def test_duplicate_race_ids_are_counted_and_not_silently_reused(self):
        rows, duplicates = importer._unique_provider_races([
            api_race(),
            api_race(),
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(duplicates, 1)

    def test_builds_outputs_only_under_private_ignored_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            private_dir = root / "data" / "private_vendor" / "harness_trot"
            archive_path = root / "archive.ndjson.gz"
            historical_path = root / "historical.json"
            with gzip.open(archive_path, "wt", encoding="utf-8") as handle:
                handle.write(json.dumps(api_race()) + "\n")
            historical = [
                {
                    "race_key": "hist-race-1",
                    "date": "2024-01-03",
                    "track": "PARIS VINCENNES",
                    "race_number": 1,
                    "distance": 2700,
                    "horse_number": 1,
                    "horse_name": "Historical horse one",
                },
                {
                    "race_key": "hist-race-1",
                    "date": "2024-01-03",
                    "track": "PARIS VINCENNES",
                    "race_number": 1,
                    "distance": 2700,
                    "horse_number": 2,
                    "horse_name": "Historical horse two",
                },
            ]
            historical_path.write_text(json.dumps(historical), encoding="utf-8")

            with patch.object(importer, "PRIVATE_OUTPUT_DIR", private_dir):
                report = importer.build_private_features(
                    [str(archive_path)],
                    historical_dataset=historical_path,
                    output_dir=private_dir,
                )

            self.assertEqual(report["status"], "local_research_tables_built")
            self.assertEqual(report["join"]["joined_races"], 1)
            self.assertEqual(report["joined_runner_rows"], 2)
            self.assertEqual(report["joined_runner_rows_with_km_time"], 1)
            self.assertEqual(report["joined_runner_rows_with_final_odds"], 1)
            self.assertEqual(report["joined_runner_final_odds_coverage_pct"], 50.0)
            self.assertTrue((private_dir / "join_report.json").is_file())
            self.assertTrue((private_dir / "joined_runner_history.jsonl.gz").is_file())
            self.assertTrue((private_dir / "prior_km_time_features.jsonl.gz").is_file())
            self.assertFalse((private_dir / archive_path.name).exists())
            self.assertFalse(report["raw_provider_archive_copied"])
            with gzip.open(private_dir / "joined_runner_history.jsonl.gz", "rt", encoding="utf-8") as handle:
                first = json.loads(next(handle))
            self.assertEqual(first["provider_horse_id"], "horse-1")
            self.assertEqual(first["provider_final_win_odds_decimal"], 3.4)

    def test_rejects_output_outside_private_vendor_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            private_dir = root / "data" / "private_vendor" / "harness_trot"
            historical_path = root / "historical.json"
            historical_path.write_text("[]", encoding="utf-8")
            with patch.object(importer, "PRIVATE_OUTPUT_DIR", private_dir):
                with self.assertRaisesRegex(ValueError, "fixed to the git-ignored"):
                    importer.build_private_features(
                        [],
                        historical_dataset=historical_path,
                        output_dir=root / "public-output",
                    )


if __name__ == "__main__":
    unittest.main()
