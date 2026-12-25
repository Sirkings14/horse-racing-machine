import unittest

from src.model.race_shape_readiness import audit_records, build_report


class RaceShapeReadinessTests(unittest.TestCase):
    def test_required_tactical_fields_with_sufficient_coverage_are_ready(self):
        rows = [{"horse": f"H{i}", "sectional_times": [35.1, 34.8], "in_running_positions": [4, 2]} for i in range(100)]
        report = build_report(rows, [])
        self.assertTrue(report["race_shape_evidence_ready"])
        self.assertEqual(report["status"], "ready_for_research")

    def test_narrative_and_finish_position_are_not_pace_evidence(self):
        report = build_report([{"horse": "A", "description": "likes to lead", "finish_position": 1}], [])
        self.assertFalse(report["race_shape_evidence_ready"])
        self.assertEqual(report["status"], "blocked_no_direct_pace_evidence")

    def test_null_fields_do_not_count_as_evidence(self):
        result = audit_records([{"sectional_times": None, "positions_intermediaires": []}], "fixture")
        self.assertEqual(result["groups"]["sectional_times"]["records_with_evidence"], 0)
        self.assertEqual(result["groups"]["in_running_positions"]["records_with_evidence"], 0)

    def test_partial_evidence_is_not_declared_ready(self):
        report = build_report([{"early_speed": 82.5, "running_style": "front_runner"}], [])
        self.assertFalse(report["race_shape_evidence_ready"])
        self.assertEqual(report["status"], "partial_direct_pace_evidence")


if __name__ == "__main__":
    unittest.main()
