import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.learning.result_truth import build_program_runner_index, validate_arrival


class ResultTruthTests(unittest.TestCase):
    def setUp(self):
        self.index = {
            "2026-09-22|AUTEUIL|4": {
                "horse_numbers": {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16},
                "runners_count": 16,
                "source_file": "program.json",
            }
        }

    def test_rejects_non_runner_numbers(self):
        result = validate_arrival(
            "2026-09-22|AUTEUIL|4",
            [1, 4, 3, 700, 64, 5],
            self.index,
        )
        self.assertFalse(result["accepted_for_learning"])
        self.assertIn("arrival_contains_non_runner_numbers", result["reason"])

    def test_accepts_valid_top_three(self):
        result = validate_arrival(
            "2026-09-22|AUTEUIL|4",
            [1, 4, 3, 5, 6],
            self.index,
        )
        self.assertTrue(result["accepted_for_learning"])

    def test_rejects_duplicate_positions(self):
        result = validate_arrival(
            "2026-09-22|AUTEUIL|4",
            [1, 4, 4],
            self.index,
        )
        self.assertFalse(result["accepted_for_learning"])
        self.assertIn("duplicate_arrival_numbers", result["reason"])


    def test_builds_roster_from_validated_live_program(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            historical_programs = root / 'historical'
            live_programs = root / 'live'
            historical_programs.mkdir()
            live_programs.mkdir()
            (live_programs / 'race.json').write_text(json.dumps({
                'document_type': 'program',
                'validation_status': 'validated',
                'date': '2026-10-12',
                'race': {'track': 'MARSEILLE-BORELY', 'race_number': 4},
                'horses': [{'number': number} for number in range(1, 17)],
            }), encoding='utf-8')
            with patch('src.learning.result_truth.PROGRAMS_DIR', historical_programs), \
                 patch('src.learning.result_truth.LIVE_PROGRAMS_DIR', live_programs), \
                 patch('src.learning.result_truth.HISTORICAL_ROSTERS_FILE', root / 'missing.json'):
                index = build_program_runner_index()

        meta = index['2026-10-12|MARSEILLE BORELY|4']
        self.assertFalse(meta['conflict'])
        self.assertEqual(meta['source_type'], 'live_structured_program')
        self.assertEqual(meta['horse_numbers'], set(range(1, 17)))
        self.assertTrue(validate_arrival(
            '2026-10-12|MARSEILLE BORELY|4', [2, 7, 12], index
        )['accepted_for_learning'])

    def test_ignores_unvalidated_live_program(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            historical_programs = root / 'historical'
            live_programs = root / 'live'
            historical_programs.mkdir()
            live_programs.mkdir()
            (live_programs / 'race.json').write_text(json.dumps({
                'document_type': 'program',
                'validation_status': 'needs_review',
                'date': '2026-10-12',
                'race': {'track': 'MARSEILLE-BORELY', 'race_number': 4},
                'horses': [{'number': number} for number in range(1, 17)],
            }), encoding='utf-8')
            with patch('src.learning.result_truth.PROGRAMS_DIR', historical_programs), \
                 patch('src.learning.result_truth.LIVE_PROGRAMS_DIR', live_programs), \
                 patch('src.learning.result_truth.HISTORICAL_ROSTERS_FILE', root / 'missing.json'):
                index = build_program_runner_index()

        self.assertNotIn('2026-10-12|MARSEILLE BORELY|4', index)

if __name__ == "__main__":
    unittest.main()
