import unittest

import torch
from transformers import RepetitionPenaltyLogitsProcessor, TemperatureLogitsWarper, TopKLogitsWarper, TopPLogitsWarper

from v5.spoken_harness.memory_contrastive import sampling_scores


class MemoryContrastiveTest(unittest.TestCase):
    def test_zero_matches_the_current_sampling_processors(self):
        logits = torch.tensor([[0.3, 1.5, 2.7, -2.5]])
        ids = torch.tensor([[2, 1, 1]])
        expected = logits.clone()
        for processor in (RepetitionPenaltyLogitsProcessor(1.08), TemperatureLogitsWarper(0.8),
                          TopKLogitsWarper(3), TopPLogitsWarper(0.9)):
            expected = processor(ids, expected)
        actual = sampling_scores(logits, None, 0, ids, penalty=1.08, temperature=0.8, top_k=3, top_p=0.9)
        torch.testing.assert_close(actual, expected)
        torch.testing.assert_close(logits, torch.tensor([[0.3, 1.5, 2.7, -2.5]]))

    def test_difference_moves_scores_inside_the_original_support(self):
        logits = torch.tensor([[3., 2., 1.]])
        unknown = torch.tensor([[2., 4., -100.]])
        ids = torch.tensor([[0]])
        actual = sampling_scores(logits, unknown, 0.5, ids, penalty=1.0, temperature=1.0, top_k=2, top_p=1.0)
        torch.testing.assert_close(actual, torch.tensor([[3.5, 1.0, -float("inf")]]))

    def test_rejects_mismatched_vocabularies(self):
        with self.assertRaises(ValueError):
            sampling_scores(torch.ones(1, 3), torch.ones(1, 2), 1, torch.tensor([[1]]),
                            penalty=1.0, temperature=1.0, top_k=2, top_p=1.0)
