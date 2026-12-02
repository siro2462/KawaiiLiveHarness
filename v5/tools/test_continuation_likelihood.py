import unittest

from v5.spoken_harness.continuation_likelihood import candidate_tokens, paired_contrast


class ContinuationLikelihoodTest(unittest.TestCase):
    def test_exact_suffix_and_invalid_boundary(self):
        self.assertEqual(candidate_tokens(list, "".join, "prefix.", " next"), (list("prefix."), list(" next")))
        with self.assertRaises(ValueError):
            candidate_tokens(lambda text: [text], "".join, "prefix", " continuation")
        with self.assertRaises(ValueError):
            candidate_tokens(list, lambda ids: "".join(ids).strip(), "a", " ")

    def test_odds_move_without_a_flip(self):
        result = paired_contrast({"A": (-2, -6), "B": (-3, -5), "unknown": (-3, -4)})
        self.assertEqual(result["log_odds"], {"A": 4, "B": 2, "unknown": 1})
        self.assertEqual(result["shift"], 2)
        self.assertFalse(result["expected_flip"])

    def test_expected_flip_requires_both_directions(self):
        self.assertTrue(paired_contrast({"A": (-2, -5), "B": (-6, -2)})["expected_flip"])
        self.assertFalse(paired_contrast({"A": (-3, -3), "B": (-6, -2)})["expected_flip"])
