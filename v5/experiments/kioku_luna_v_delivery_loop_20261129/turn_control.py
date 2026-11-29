"""Project grounded event facts into the next speech turn.

The caller owns retrieval and evidence validation. Facts are forwarded literally.
The trace records the unique event selected and why the other facts were routed.
"""
from collections import defaultdict

ROLES = {"pivot", "anchor", "context"}


def route_turn(facts, spoken_atom_ids):
    """Return new material, already shared context, and a diagnostic trace."""
    seen = set(spoken_atom_ids)
    ids = {fact["id"] for fact in facts}
    if len(ids) != len(facts) or not seen <= ids:
        raise ValueError("Fact identifiers or history do not match the memory")
    bins = defaultdict(list)
    trace = {}
    for fact in facts:
        role = fact["role"]
        text = fact["text"]
        if role not in ROLES or not isinstance(text, str) or not text.strip():
            raise ValueError("Each fact needs a supported role and nonempty text")
        bucket = "already_spoken" if fact["id"] in seen else role
        bins[bucket].append(text)
        trace[fact["id"]] = bucket
    if len(bins["pivot"]) != 1:
        raise ValueError("A turn needs exactly one unspoken pivot")
    packet = {
        "まず口にすること": bins["pivot"][0],
        "次の一言に必要な具体": bins["anchor"],
    }
    context = bins["already_spoken"] + bins["context"]
    if context:
        packet["ここまでの前提"] = context
    return packet, trace


def extract_undelivered_draft(draft, previous_utterances):
    """Drop only verbatim leading repetitions with a sentence or whitespace boundary."""
    remaining = draft
    removed = []
    for utterance in reversed(previous_utterances):
        if utterance and remaining.startswith(utterance):
            tail = remaining[len(utterance):]
            if tail.strip() and (utterance.endswith(("。", "！", "？", "!", "?")) or tail[0].isspace()):
                remaining = tail.lstrip()
                removed.append(utterance)
    return remaining, removed
