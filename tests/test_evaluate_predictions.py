import unittest

from src.learning.evaluate_predictions import evaluate


class EvaluatePredictionsTests(unittest.TestCase):
    def test_v5_market_opportunity_uses_ranked_model_candidates(self):
        prediction = {
            'mode': 'v5_market_opportunity_layer',
            'race_key': '2026-10-12|MARSEILLE-BORELY|4',
            'ranked_horses': [
                {'horse_number': 12},
                {'horse_number': 1},
                {'horse_number': 2},
                {'horse_number': 5},
                {'horse_number': 13},
            ],
            'recommended_numbers': [],
            'top3_numbers': [],
            'predicted_finish_order': [],
            'order_engine_top5': [],
            'confidence': 'low',
            'model_agreement': 'low',
            'live_decision': 'NO_BET',
        }
        result = {
            'arrival': [2, 7, 12],
            'winner': 2,
            'truth_validation': {'accepted_for_learning': True},
        }

        evaluated = evaluate(prediction, result)

        self.assertEqual(evaluated['prediction']['model_candidates'], [12, 1, 2, 5, 13])
        self.assertEqual(evaluated['prediction']['top3_numbers'], [12, 1, 2])
        self.assertTrue(evaluated['metrics']['winner_in_top3'])
        self.assertEqual(evaluated['prediction']['live_decision'], 'NO_BET')


if __name__ == '__main__':
    unittest.main()