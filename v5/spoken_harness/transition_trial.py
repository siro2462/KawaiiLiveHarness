"""Opt-in packet projections for testing four spoken-memory designs."""

from copy import deepcopy
from hashlib import sha256

from .session import _json, _validate_reply


ARMS = ("current", "a", "b", "c", "d")


def _hash(packet):
    packet.pop("request_id", None)
    packet["request_id"] = sha256(_json(packet).encode("utf-8")).hexdigest()
    return packet


def _material(packet, facts, ids):
    packet["memory"] = {key: deepcopy(facts[key]) for key in ids}
    packet["anchor_checks"] = {
        key: alternatives for key, alternatives in packet["anchor_checks"].items()
        if key in ids
    }
    packet["moves"][0]["facts"] = list(ids)


def _fragment(base, note):
    key = note["id"]
    source = base["memory"][note["source_fact"]]
    if key in base["memory"] or not note["text"].strip():
        raise ValueError("Expected a distinct nonempty fragment")
    return key, {**source, "text": note["text"]}


def first_request(base, arm, notes):
    if arm not in ARMS:
        raise ValueError(f"Unknown arm {arm}")
    packet = deepcopy(base)
    if arm == "a":
        for key, edit in notes.get("known_background", {}).items():
            if edit["heard"] in base["spoken_before"]:
                original = packet["memory"][key]["text"]
                if not original.startswith(edit["lead"]) or not edit["lead"]:
                    raise ValueError("Background prefix does not match stored memory")
                remainder = original[len(edit["lead"]):]
                if not remainder.strip():
                    raise ValueError("Active fact lost all its content")
                packet["memory"][key]["text"] = remainder
    elif arm == "b" and "transition" in notes:
        packet["experienced_change"] = deepcopy(notes["transition"])
        packet["task"] += (
            "二つの状態が同じ場面にあるとき、その変わり目が一息で伝わるように続けて。"
            "経緯を付け足さず、体験時と回想時を混同しない。"
        )
    elif arm == "c" and "short_focus" in notes:
        ids = notes["short_focus"]
        _material(packet, base["memory"], ids)
        packet["context_only"] = {
            key: deepcopy(fact) for key, fact in base["memory"].items() if key not in ids
        }
        packet["task"] += (
            "今回声に出すのは今の反応・知覚・判断の短い一声だけ。"
            "context_onlyは場面の理解に使う。声が自然に切れたらそこで終える。"
        )
    elif arm == "d" and "cue" in notes:
        key, fact = _fragment(base, notes["cue"])
        _material(packet, {key: fact}, [key])
        packet["scene"] = None
        packet["moves"][0]["function"] = "今、口に出しかけた体験のところまでを短く話す。"
        packet["task"] += "この一声では、渡された範囲まで口に出す。続きは次の生成で扱う。"
    return _hash(packet)


def continuation(base, first, reply, notes):
    validate_turn(first, reply)
    cue = notes.get("cue")
    if cue is None or cue["id"] not in reply["used_facts"]:
        return None
    if not any(term and term in reply["text"] for term in cue["match"]):
        return None
    packet = deepcopy(base)
    if "recalled" in cue:
        text = cue["recalled"]
        if not any(text in part for part in base["spoken_before"]):
            raise ValueError("Recalled context must be grounded in the preceding speech")
        packet["recalled_context"] = text
    facts = dict(base["memory"])
    ids = cue["next"]
    if "remainder" in cue:
        key, fact = _fragment(base, cue["remainder"])
        facts[key] = fact
        ids = [key if item == cue["remainder"]["source_fact"] else item for item in ids]
    _material(packet, facts, ids)
    packet["scene"] = None
    packet["turn"] += 1
    packet["committed"] = [*first["committed"], {"text": reply["text"], "moves": first["move_ids"]}]
    packet["moves"][0]["function"] = "今の実際の言葉から続ける。"
    packet["task"] += "committedの末尾は実際に声に出した内容。そこから一息で続けて。"
    return _hash(packet)


def validate_turn(packet, reply):
    """Use the existing admission contract for experimental requests too."""
    if _hash(deepcopy(packet)) != packet:
        raise ValueError("Request was modified after hashing")
    _validate_reply(packet, reply)
