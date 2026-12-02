"""Replay a speech stop rule without consulting tokens beyond the stop."""


def first_sentence_with(ids, decode, phrase):
    """Return the earliest prefix with the phrase and a complete sentence ending."""
    if not phrase:
        raise ValueError("A spoken phrase is required")
    for end in range(1, len(ids) + 1):
        spoken = decode(ids[:end]).rstrip()
        if phrase in spoken and spoken.endswith(("。", "！", "？", "!", "?")):
            return ids[:end], True
    return ids[:], False
