import unittest

from ml_research.policy import select_action


class MlResearchPolicyTests(unittest.TestCase):
    def test_filter_mode_only_keeps_aligned_baseline_signals(self):
        probabilities = [0.1, 0.2, 0.7]
        self.assertEqual(select_action("filter", probabilities, baseline_signal=1,
                                       min_confidence=0.6), 1)
        self.assertEqual(select_action("filter", probabilities, baseline_signal=-1,
                                       min_confidence=0.6), 0)
        self.assertEqual(select_action("filter", probabilities, baseline_signal=0,
                                       min_confidence=0.6), 0)

    def test_standalone_mode_emits_direction_only_above_frozen_threshold(self):
        self.assertEqual(select_action("standalone", [0.7, 0.2, 0.1], min_confidence=0.6), -1)
        self.assertEqual(select_action("standalone", [0.2, 0.2, 0.6], min_confidence=0.6), 1)
        self.assertEqual(select_action("standalone", [0.3, 0.5, 0.2], min_confidence=0.6), 0)

    def test_action_policy_rejects_invalid_probability_or_mode(self):
        with self.assertRaises(ValueError):
            select_action("filter", [0.5, 0.5], baseline_signal=1, min_confidence=0.6)
        with self.assertRaises(ValueError):
            select_action("optimizer", [0.2, 0.3, 0.5], min_confidence=0.6)


if __name__ == "__main__":
    unittest.main()
