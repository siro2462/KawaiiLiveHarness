"""Apply a memory contrast within the ordinary sampling support."""

from math import isfinite

from transformers import RepetitionPenaltyLogitsProcessor, TopKLogitsWarper, TopPLogitsWarper


def sampling_scores(memory, unknown, strength, input_ids, *, penalty, temperature, top_k, top_p):
    if not isfinite(strength) or strength < 0:
        raise ValueError("The contrast strength must be finite and nonnegative")
    adjust = RepetitionPenaltyLogitsProcessor(penalty)
    keep = TopKLogitsWarper(top_k)
    nucleus = TopPLogitsWarper(top_p)
    baseline = keep(input_ids, adjust(input_ids, memory.float().clone()) / temperature)
    if strength == 0:
        return nucleus(input_ids, baseline)
    if unknown is None or unknown.shape != memory.shape:
        raise ValueError("Both conditions must score the same vocabulary")
    import torch

    corrected = memory.float() + strength * (memory.float() - unknown.float())
    scores = adjust(input_ids, corrected) / temperature
    return nucleus(input_ids, scores.masked_fill(~torch.isfinite(baseline), float("-inf")))
