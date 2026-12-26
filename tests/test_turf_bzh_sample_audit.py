import csv
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import scripts.audit_turf_bzh_sample as audit


class TurfBzhSampleAuditTests(unittest.TestCase):
    def _write_csv(self, headers, rows):
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=headers, delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
        return output.getvalue()

    def _make_sample_zip(self, path, odds_runner_numbers=(1, 2, 3), odds_include_track=True,
                         partants_track="VINCENNES", chrono_track="VINCENNES"):
        partants = self._write_csv(
            ["date", "code_course", "hippodrome", "numero", "cheval", "heure_depart"],
            [
                {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": partants_track, "numero": "1",
                 "cheval": "PRIVATE HORSE ONE", "heure_depart": "14:00:00"},
                {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": partants_track, "numero": "2",
                 "cheval": "PRIVATE HORSE TWO", "heure_depart": "14:00:00"},
                {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": partants_track, "numero": "3",
                 "cheval": "PRIVATE HORSE THREE", "heure_depart": "14:00:00"},
            ],
        )
        chronos = self._write_csv(
            ["date", "code_course", "hippodrome", "discipline", "numero",
             "cheval", "driver", "place", "incident", "reduction_s", "temps_s",
             "distance_course", "distance_depart", "recul_m", "ferrure", "oeilleres"],
            [
                {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": chrono_track,
                 "discipline": "attele", "numero": "1", "cheval": "PRIVATE HORSE ONE",
                 "driver": "PRIVATE DRIVER", "place": "1", "incident": "",
                 "reduction_s": "73.8", "temps_s": "199.31", "distance_course": "2700",
                 "distance_depart": "2700", "recul_m": "0", "ferrure": "D4", "oeilleres": ""},
                {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": chrono_track,
                 "discipline": "attele", "numero": "2", "cheval": "PRIVATE HORSE TWO",
                 "driver": "PRIVATE DRIVER 2", "place": "", "incident": "DISQUALIFIE",
                 "reduction_s": "", "temps_s": "", "distance_course": "2700",
                 "distance_depart": "2700", "recul_m": "0", "ferrure": "DA", "oeilleres": ""},
            ],
        )
        odds_headers = ["date", "code_course", "hippodrome", "numero", "cheval", "heure",
                        "cote", "cote_reference", "masse", "operateur", "finale"]
        odds_rows = [
            {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "VINCENNES",
             "numero": str(n), "cheval": f"PRIVATE HORSE {n}", "heure": "13:30:00",
             "cote": str(2.0 + n), "cote_reference": "4.0",
             "masse": "point_de_vente", "operateur": "pmu_pdv", "finale": "0"}
            for n in odds_runner_numbers
        ] + [
            {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "VINCENNES",
             "numero": str(n), "cheval": f"PRIVATE HORSE {n}", "heure": "14:05:00",
             "cote": str(1.5 + n), "cote_reference": "4.0",
             "masse": "en_ligne", "operateur": "pmu_play", "finale": "1"}
            for n in odds_runner_numbers
        ]
        if not odds_include_track:
            odds_headers.remove("hippodrome")
            for odds_row in odds_rows:
                odds_row.pop("hippodrome")
        odds = self._write_csv(odds_headers, odds_rows)
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("partants.csv", partants)
            zf.writestr("chronos.csv", chronos)
            zf.writestr("cotes_historique.csv", odds)
            zf.writestr("2026-11-30/partants.json", "[]")
            zf.writestr("schema.json", "{}")
            zf.writestr("manifest.json", "{}")

    def test_aggregates_trot_chronos_and_odds_without_emitting_horse_names(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample = root / "sample.zip"
            private_output = root / "private" / "turf_bzh"
            self._make_sample_zip(sample)

            with patch.object(audit, "PRIVATE_OUTPUT_DIR", private_output):
                report = audit.audit_sample_zip(
                    sample, output_dir=private_output, verify_sha256=False
                )

            self.assertEqual(report["zip_integrity"], "passed")
            self.assertEqual(report["partants"]["rows"], 3)
            self.assertEqual(report["partants"]["unique_races"], 1)
            self.assertEqual(report["trot_chronos"]["rows"], 2)
            self.assertEqual(report["trot_chronos"]["km_reduction_present_rows"], 1)
            self.assertEqual(report["trot_chronos"]["incident_counts"], {"DISQUALIFIE": 1})
            self.assertEqual(report["trot_chronos"]["runner_key_match_to_partants_pct"], 100.0)
            self.assertEqual(report["timestamped_odds"]["rows"], 6)
            self.assertEqual(report["timestamped_odds"]["unique_snapshots"], 2)
            self.assertEqual(report["timestamped_odds"]["complete_declared_field_snapshots"], 2)
            self.assertEqual(report["timestamped_odds"]["pre_off_snapshots_when_off_time_available"], 1)
            self.assertEqual(report["timestamped_odds"]["post_off_snapshots_when_off_time_available"], 1)
            self.assertEqual(report["timestamped_odds"]["runner_key_match_to_partants_pct"], 100.0)

            saved = (private_output / "sample_audit_report.json").read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE HORSE", saved)
            self.assertNotIn("PRIVATE DRIVER", saved)
            self.assertFalse((private_output / "sample.zip").exists())

    def test_official_combined_odds_csv_without_track_column_resolves_unique_venue(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample = root / "sample-no-track.zip"
            private_output = root / "private" / "turf_bzh"
            self._make_sample_zip(sample, odds_include_track=False, partants_track="PARIS-VINCENNES", chrono_track="VINCENNES")

            with patch.object(audit, "PRIVATE_OUTPUT_DIR", private_output):
                report = audit.audit_sample_zip(
                    sample, output_dir=private_output, verify_sha256=False
                )

            self.assertTrue(report["schema_check"]["odds_identity_time_price_fields_present"])
            self.assertFalse(report["odds_track_resolution"]["track_column_present_in_combined_odds_csv"])
            self.assertEqual(report["odds_track_resolution"]["rows_with_resolved_track"], 6)
            self.assertEqual(report["odds_track_resolution"]["rows_with_unresolved_track"], 0)
            self.assertEqual(report["timestamped_odds"]["unique_snapshots"], 2)
            self.assertEqual(report["timestamped_odds"]["complete_declared_field_snapshots"], 2)
            self.assertEqual(report["timestamped_odds"]["pre_off_snapshots_when_off_time_available"], 1)
            self.assertEqual(report["timestamped_odds"]["post_off_snapshots_when_off_time_available"], 1)
            self.assertEqual(report["timestamped_odds"]["runner_key_match_to_partants_pct"], 100.0)
            self.assertEqual(report["trot_chronos_track_resolution"]["rows_with_resolved_track"], 2)
            self.assertEqual(report["trot_chronos"]["runner_key_match_to_partants_pct"], 100.0)

    def test_same_race_code_at_two_hippodromes_is_kept_separate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample = root / "two-meetings.zip"
            private_output = root / "private" / "turf_bzh"

            partants = self._write_csv(
                ["date", "code_course", "hippodrome", "numero", "heure_depart"],
                [
                    {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "VINCENNES",
                     "numero": str(n), "heure_depart": "14:00:00"}
                    for n in (1, 2, 3)
                ] + [
                    {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "DEAUVILLE",
                     "numero": str(n), "heure_depart": "15:00:00"}
                    for n in (1, 2, 3, 4)
                ],
            )
            chronos = self._write_csv(
                ["date", "code_course", "hippodrome", "discipline", "numero",
                 "reduction_s", "temps_s", "incident"],
                [
                    {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "VINCENNES",
                     "discipline": "attele", "numero": "1", "reduction_s": "73.8",
                     "temps_s": "199.31", "incident": ""},
                    {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "DEAUVILLE",
                     "discipline": "attele", "numero": "1", "reduction_s": "74.1",
                     "temps_s": "200.07", "incident": ""},
                ],
            )
            odds = self._write_csv(
                ["date", "code_course", "hippodrome", "numero", "heure", "cote",
                 "operateur", "masse", "finale"],
                [
                    {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "VINCENNES",
                     "numero": str(n), "heure": "13:30:00", "cote": str(2 + n),
                     "operateur": "pmu_pdv", "masse": "point_de_vente", "finale": "0"}
                    for n in (1, 2, 3)
                ] + [
                    {"date": "2026-11-30", "code_course": "R1C1", "hippodrome": "DEAUVILLE",
                     "numero": str(n), "heure": "13:30:00", "cote": str(3 + n),
                     "operateur": "pmu_pdv", "masse": "point_de_vente", "finale": "0"}
                    for n in (1, 2, 3, 4)
                ],
            )
            with zipfile.ZipFile(sample, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("partants.csv", partants)
                zf.writestr("chronos.csv", chronos)
                zf.writestr("cotes_historique.csv", odds)
                zf.writestr("2026-11-30/partants.json", "[]")

            with patch.object(audit, "PRIVATE_OUTPUT_DIR", private_output):
                report = audit.audit_sample_zip(
                    sample, output_dir=private_output, verify_sha256=False
                )

            self.assertEqual(report["partants"]["unique_races"], 2)
            self.assertEqual(report["timestamped_odds"]["unique_snapshots"], 2)
            self.assertEqual(
                report["timestamped_odds"]["complete_declared_field_snapshots"], 2
            )
            self.assertEqual(
                report["timestamped_odds"]["runner_key_match_to_partants_pct"], 100.0
            )
            self.assertEqual(
                report["trot_chronos"]["runner_key_match_to_partants_pct"], 100.0
            )

    def test_only_uses_combined_root_csv_not_a_single_day_fallback(self):
        self.assertEqual(
            audit._select_csv_member(
                ["2026-11-30/partants.csv", "partants.csv"], "partants.csv"
            ),
            "partants.csv",
        )
        self.assertIsNone(
            audit._select_csv_member(["2026-11-30/partants.csv"], "partants.csv")
        )

    def test_snapshot_with_wrong_runner_number_set_is_not_full_field(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample = root / "sample.zip"
            private_output = root / "private" / "turf_bzh"
            # Same count as the declared field, but runner 4 replaces runner 3.
            self._make_sample_zip(sample, odds_runner_numbers=(1, 2, 4))

            with patch.object(audit, "PRIVATE_OUTPUT_DIR", private_output):
                report = audit.audit_sample_zip(
                    sample, output_dir=private_output, verify_sha256=False
                )

            self.assertEqual(report["timestamped_odds"]["unique_snapshots"], 2)
            self.assertEqual(
                report["timestamped_odds"]["complete_declared_field_snapshots"], 0
            )
            self.assertEqual(
                report["timestamped_odds"]["runner_key_match_to_partants_pct"], 66.7
            )

    def test_rejects_a_changed_zip_checksum_by_default(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample = root / "sample.zip"
            self._make_sample_zip(sample)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                audit.audit_sample_zip(sample, output_dir=root / "private")

    def test_rejects_output_outside_ignored_private_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sample = root / "sample.zip"
            self._make_sample_zip(sample)
            private_output = root / "private" / "turf_bzh"
            with patch.object(audit, "PRIVATE_OUTPUT_DIR", private_output):
                with self.assertRaisesRegex(ValueError, "git-ignored"):
                    audit.audit_sample_zip(
                        sample,
                        output_dir=root / "public-output",
                        verify_sha256=False,
                    )

    def test_utc_timestamps_are_normalized_to_paris_local_time(self):
        utc_value = audit._parse_local_datetime(
            "2026-11-30T13:00:00Z", "2026-11-30"
        )
        paris_value = audit._parse_local_datetime(
            "14:00:00", "2026-11-30"
        )
        self.assertEqual(utc_value, paris_value)

    def test_parse_headers_handles_accented_and_punctuated_names(self):
        columns = audit._resolve_columns(["Date", "Code course", "Hippodrome", "N°", "Heure relevé", "Cote"])
        self.assertEqual(columns["date"], "Date")
        self.assertEqual(columns["course"], "Code course")
        self.assertEqual(columns["track"], "Hippodrome")
        self.assertEqual(columns["runner"], "N°")
        self.assertEqual(columns["timestamp"], "Heure relevé")
        self.assertEqual(columns["odds"], "Cote")


if __name__ == "__main__":
    unittest.main()
