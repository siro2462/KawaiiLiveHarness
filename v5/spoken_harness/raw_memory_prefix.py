"""Place selected memories alongside unchanged speech for raw completion."""

import json


def with_memory(speech, mode, material=None, *, after=0):
    if not isinstance(speech, str) or not speech.strip():
        raise ValueError("A nonempty verbatim speech prefix is required")
    if type(after) is not int or not 0 <= after < len(speech) or not speech[after:].strip():
        raise ValueError("Memory must precede a nonempty speech suffix")
    if mode == "raw" and material is None and after == 0:
        return speech
    if mode == "keywords" and isinstance(material, list) and material and all(
        isinstance(term, str) and term.strip() for term in material
    ):
        body = "／".join(material)
    elif mode == "structured" and isinstance(material, dict) and material:
        body = json.dumps(material, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    elif mode == "memo" and isinstance(material, str) and material.strip():
        body = material
    else:
        raise ValueError("Memory representation does not match the selected mode")
    earlier = speech[:after] + "\n\n" if after else ""
    return f"{earlier}【関連記憶】\n{body}\n\n【直前の発話】\n{speech[after:]}"
