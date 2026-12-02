"""Compare fixed continuations under matched changes in a raw prompt."""

from math import fsum


def candidate_tokens(encode, decode, prompt, continuation):
    """Require the candidate to extend the exact tokenized prompt."""
    prefix = list(encode(prompt))
    joined = list(encode(prompt + continuation))
    if not prefix or len(joined) <= len(prefix) or joined[:len(prefix)] != prefix:
        raise ValueError("Candidate does not preserve the prompt token boundary")
    if decode(joined) != decode(prefix) + continuation:
        raise ValueError("Candidate text changes at the prompt boundary")
    return prefix, joined[len(prefix):]


def paired_contrast(scores):
    """Report the odds movement and whether the preference actually flips."""
    differences = {
        label: fsum((values[0], -values[1]))
        for label, values in scores.items()
    }
    prior, reversed_value = differences["A"], differences["B"]
    return {
        "log_odds": differences,
        "shift": fsum((prior, -reversed_value)),
        "expected_flip": prior > 0 > reversed_value,
    }
