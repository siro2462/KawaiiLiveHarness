"""Compile reference-derived speech moves without sending the reference wording."""
from copy import deepcopy
from typing import Any

from v5.memory_db.projection import content_hash

SCHEMA = "spoken-turn-v1"
MOVES = {
    "open": "口を開く声や短いつなぎ。場面に必要なときだけ残す。",
    "say": "聞き手がまだ知らない具体を自然に話す。",
    "recall": "思い出しながら口にする。確かさは記憶のとおり。",
    "guess": "暫定の見積もりや候補を、思い出しかけた声として出す。",
    "repair": "参照する直前の言葉の何を言い直すかが聞こえるように。",
    "react": "変化や反応を先に短く出す。伝わったら一拍を残す。",
    "address": "聞き手への問いや勧めを直接口にする。",
    "reflect": "何をどう感じたり考えたりしたかを話す。",
}
FACT_STATUSES = {"stated", "qualified", "provisional"}
STANDPOINTS = {"speaker", "reported", "unspecified"}
KNOWLEDGE_BASES = {
    "firsthand": "話者本人の体験・観察",
    "reported": "他の人から聞いたり読んだりした内容。本人が確かめた内容とは区別する",
    "inferred": "見聞きした材料から本人が考えたこと。確認済みの結論ではない",
}
DELIVERIES = ("reference", "plain", "experience-v1", "live-restart-v1",
              "turn-pivots-v1", "recall-v1", "composed-v1")
RECALL_STATES = {"resolved": "stated", "tentative": "qualified", "unresolved": "qualified"}
TURN_PIVOTS = {
    "replace_estimate": "先に口をついた概算が聞こえた直後に、思い出した概数へ切り替える。前後の値とそれぞれの確かさを残す。",
    "narrow_claim": "先に出た大づかみな言い方がどこまで当てはまるか、その場で範囲を狭める。後の言い方の留保を残す。",
    "embody": "先の感想を説明し直さず、そのとき体がどう動いたかを続く具体で口にする。感じた位置や程度を作らない。",
    "counter_expectation": "先の見込みや希望を聞こえる形で残す。それを難しくする予定や事情が思い当たったところで、次の言葉へ切り返す。期待も事情も確かさは記憶のまま。",
}
ORAL_CUES = {
    "reentry": "直前の話を受けて口を開く短い声を先に出す。言い出しが一度つっかえても残し、そのまま次の場面へ。",
    "search": "記憶を探すごく短い声が出てから、思い出せた具体を口にする。探している理由の説明は省く。",
    "restart": "反応が先に漏れて、何に反応したのか口にしかける。同じ箇所で、いま出た言いかけを具体的な言葉で言い直す。",
    "pickup": "直前に自分が実際に出した一拍のすぐ後ろから続ける。すでに出たつなぎや反応は繰り返さず、次の具体が口に出た形で話す。",
    "phrase-start": "前の話を受けて内容に入り、いまその場で選びかけた言葉を短く残す。話題が分かるところまで口にして、まだ言い切らない。",
    "phrase-revise": "直前に実際に口にした語句に反応し、今の言い方を直して続きを口にする。事実の修正か表現の修正かは渡された記憶の範囲で決める。",
}
FACT_FIELDS = {"text", "status", "qualifiers", "anchors", "provenance",
               "standpoint", "time", "foreground", "spoken_text", "knowledge_basis"}
BEAT_FIELDS = {"id", "move", "facts", "after", "split_before", "oral", "pivot", "recall"}
PLAN_FIELDS = {"schema", "id", "title", "previous", "boundaries", "facts", "beats", "provenance",
               "scene", "delivery", "event_delivery", "reactions"}
REACTION_FIELDS = {"move_id", "event_fact_id", "reaction_id", "time", "source_refs"}
REACTION_CONTENT_FIELDS = {"meaning", "qualifiers", "standpoint", "knowledge_basis"}


def _text(obj, name):
    if not isinstance(obj, str) or not obj.strip():
        raise ValueError(f"{name} needs nonempty text")
    return obj


def _texts(values, name):
    if not isinstance(values, list):
        raise ValueError(f"{name} needs a list")
    for value in values:
        _text(value, name)
    return values


def _validate_reactions(reactions, facts, beats):
    if not isinstance(reactions, list):
        raise ValueError("Expected a list of grounded reactions")
    if not reactions:
        return
    move_groups, first_group = {}, {}
    group = 0
    for beat in beats:
        if beat.get("split_before"):
            group += 1
        move_groups[beat["id"]] = (group, beat.get("facts", []))
        for fact_id in beat.get("facts", []):
            first_group.setdefault(fact_id, group)
    definitions = {}
    for row in reactions:
        if (not isinstance(row, dict) or not REACTION_FIELDS <= row.keys()
                or row.keys() - (REACTION_FIELDS | REACTION_CONTENT_FIELDS)):
            raise ValueError("Unknown or missing grounded reaction fields")
        move_id = _text(row["move_id"], "reaction move")
        event_id = _text(row["event_fact_id"], "reaction event")
        reaction_id = _text(row["reaction_id"], "reaction ID")
        if move_id not in move_groups or event_id not in move_groups[move_id][1]:
            raise ValueError("The reaction event must belong to its named move")
        if _text(row["time"], "reaction time") not in ("experience", "recall", "unknown"):
            raise ValueError("Unknown reaction time")
        if not _texts(row["source_refs"], "reaction source references"):
            raise ValueError("A reaction requires source references")
        if reaction_id in facts:
            if row.keys() & REACTION_CONTENT_FIELDS:
                raise ValueError("A required reaction fact already supplies its meaning and scope")
            if first_group[reaction_id] > move_groups[move_id][0]:
                raise ValueError("A reaction would reveal a future required fact")
        else:
            _text(row.get("meaning"), "optional reaction meaning")
            _texts(row.get("qualifiers", []), "reaction qualifiers")
            if "standpoint" in row and _text(row["standpoint"], "reaction standpoint") not in STANDPOINTS:
                raise ValueError("Unknown reaction standpoint")
            if "knowledge_basis" in row and _text(row["knowledge_basis"], "reaction basis") not in KNOWLEDGE_BASES:
                raise ValueError("Unknown reaction knowledge basis")
        definition = {k: row[k] for k in REACTION_CONTENT_FIELDS | {"time"} if k in row}
        if definitions.setdefault(reaction_id, definition) != definition:
            raise ValueError("A revisited reaction changed its meaning or scope")


def validate_plan(plan):
    if not isinstance(plan, dict) or set(plan) - PLAN_FIELDS or plan.get("schema") != SCHEMA:
        raise ValueError("Unknown speech plan schema or field")
    _text(plan.get("id"), "episode ID")
    _text(plan.get("title"), "title")
    if plan.get("delivery", "reference") not in DELIVERIES:
        raise ValueError("Unknown delivery policy")
    if plan.get("event_delivery", "context") not in ("context", "reply_first"):
        raise ValueError("Unknown event delivery policy")
    _texts(plan.get("previous", []), "previous")
    _texts(plan.get("boundaries", []), "boundaries")
    facts = plan.get("facts")
    if not isinstance(facts, dict) or not facts:
        raise ValueError("At least one grounded fact is required")
    for key, fact in facts.items():
        _text(key, "fact ID")
        if not isinstance(fact, dict) or set(fact) - FACT_FIELDS:
            raise ValueError(f"Unknown fact fields for {key}")
        _text(fact.get("text"), key)
        if _text(fact.get("status"), "certainty") not in FACT_STATUSES:
            raise ValueError(f"Unknown certainty for {key}")
        _texts(fact.get("qualifiers", []), "qualifiers")
        _texts(fact.get("anchors", []), "anchor alternatives")
        if _text(fact.get("standpoint", "unspecified"), "standpoint") not in STANDPOINTS:
            raise ValueError(f"Unknown standpoint for {key}")
        if "knowledge_basis" in fact and _text(fact["knowledge_basis"], "knowledge basis") not in KNOWLEDGE_BASES:
            raise ValueError(f"Unknown knowledge basis for {key}")
        for field in ("time", "foreground", "spoken_text"):
            if field in fact:
                _text(fact[field], field)

    beats = plan.get("beats")
    if not isinstance(beats, list) or not beats:
        raise ValueError("At least one speaking move is required")
    seen, covered, provisional = {}, set(), {}
    for beat in beats:
        if not isinstance(beat, dict) or set(beat) - BEAT_FIELDS:
            raise ValueError("Unknown speaking-move field")
        key = _text(beat.get("id"), "beat ID")
        move = _text(beat.get("move"), "move")
        if key in seen or move not in MOVES:
            raise ValueError(f"Duplicate beat or unknown move at {key}")
        if "oral" in beat and _text(beat["oral"], "oral cue") not in ORAL_CUES:
            raise ValueError(f"Unknown oral cue at {key}")
        ids = _texts(beat.get("facts", []), "beat facts")
        after, split = beat.get("after"), beat.get("split_before", False)
        if type(split) is not bool or (after is not None and (not isinstance(after, str) or after not in seen)):
            raise ValueError(f"Forward reference or invalid boundary at {key}")
        if split and after is None:
            raise ValueError(f"An actual-speech boundary requires a reference at {key}")
        if beat.get("oral") == "pickup" and not split:
            raise ValueError(f"A pickup requires an actual-speech boundary at {key}")
        if "pivot" in beat:
            if _text(beat["pivot"], "pivot") not in TURN_PIVOTS:
                raise ValueError(f"Unknown turn pivot at {key}")
            if after is None or not ids or not seen[after].get("facts"):
                raise ValueError(f"A turn pivot requires two grounded moves at {key}")
        if len(set(ids)) != len(ids) or not set(ids) <= set(facts):
            raise ValueError(f"Duplicate or unknown facts at {key}")
        if not ids and move != "open":
            raise ValueError(f"Move {key} must have grounding")
        if "recall" in beat:
            state = _text(beat["recall"], "recall state")
            if move != "recall" or (state != "search" and state not in RECALL_STATES):
                raise ValueError(f"Unknown recall state or move at {key}")
            if state != "search" and any(facts[f]["status"] != RECALL_STATES[state] for f in ids):
                raise ValueError(f"Recall outcome disagrees with the fact certainty at {key}")
        if move == "repair" and after is None:
            raise ValueError(f"Repair {key} needs the utterance to repair")
        for fact_id in ids:
            if facts[fact_id]["status"] == "provisional":
                if move != "guess" or fact_id in provisional:
                    raise ValueError("A provisional fact belongs to one guess")
                provisional[fact_id] = key
        seen[key] = beat
        covered.update(ids)
    if set(facts) != covered:
        raise ValueError("Grounded facts must be assigned to speaking moves")
    _validate_reactions(plan.get("reactions", []), facts, beats)
    for guess in provisional.values():
        repairs = [b for b in beats if b["move"] == "repair" and b.get("after") == guess]
        if not repairs or not any(
            facts[f]["status"] != "provisional" for b in repairs for f in b["facts"]
        ):
            raise ValueError("A provisional utterance must have a grounded correction")
    return plan


def request_groups(plan):
    validate_plan(plan)
    groups = [[]]
    for beat in plan["beats"]:
        if beat.get("split_before"):
            if beat["after"] not in {b["id"] for b in groups[-1]}:
                raise ValueError("Split must refer to the immediately preceding group")
            groups.append([])
        groups[-1].append(beat)
    for index, group in enumerate(groups):
        local_ids = {beat["id"] for beat in group}
        recall_moves = [beat for beat in group if "recall" in beat]
        if len(recall_moves) > 1:
            raise ValueError("Only one recall state can be active per turn")
        if recall_moves:
            beat = recall_moves[0]
            if beat["recall"] == "search":
                following = groups[index + 1][0] if index + 1 < len(groups) else {}
                if beat is not group[-1] or following.get("recall") not in RECALL_STATES or following["after"] != beat["id"]:
                    raise ValueError("A recall search needs an adjacent outcome")
                earlier_facts = {fact for prior in groups[:index + 1] for row in prior for fact in row.get("facts", [])}
                if earlier_facts.intersection(following["facts"]):
                    raise ValueError("A recall outcome fact is already available before the search")
            elif not beat.get("split_before") or groups[index - 1][-1].get("recall") != "search":
                raise ValueError("A recall outcome needs an immediately preceding search")
        if any("pivot" in beat and beat["after"] not in local_ids for beat in group):
            raise ValueError("A turn pivot needs both moves in the same utterance")
        if group[0].get("oral") == "phrase-revise" and group[-1].get("oral") == "phrase-start":
            raise ValueError("A turn cannot begin and revise two phrases")
        for beat in group:
            if beat.get("oral") == "phrase-start":
                next_group = groups[index + 1] if index + 1 < len(groups) else []
                if (beat is not group[-1] or not beat["facts"] or not next_group
                        or next_group[0].get("oral") != "phrase-revise"
                        or next_group[0]["after"] != beat["id"]):
                    raise ValueError("A phrase start needs grounding and an adjacent revision turn")
            elif beat.get("oral") == "phrase-revise":
                if (not beat.get("split_before") or groups[index - 1][-1].get("oral") != "phrase-start"
                        or beat["after"] != groups[index - 1][-1]["id"]):
                    raise ValueError("A phrase revision needs the immediately preceding phrase start")
    return groups


def compile_reference(memory, reference):
    """Check annotation spans, then project only the move types and grounded IDs."""
    if not isinstance(memory, dict) or "beats" in memory or not isinstance(reference, dict):
        raise ValueError("Expected a memory plan without beats")
    source = _text(reference.get("text"), "reference")
    spans = reference.get("spans")
    if not isinstance(spans, list) or not spans:
        raise ValueError("Expected ordered reference spans")
    if any(not isinstance(span, dict) or not isinstance(span.get("text"), str) or not span["text"] for span in spans):
        raise ValueError("Each reference span needs a nonempty string")
    if "".join(span["text"] for span in spans) != source:
        raise ValueError("Reference spans do not reproduce the source")
    beats = []
    for span in spans:
        if "move" in span:
            _text(span["text"], "speaking-move span")
            beats.append({key: deepcopy(value) for key, value in span.items() if key in BEAT_FIELDS})
    result = deepcopy(memory) | {"beats": beats}
    request_groups(result)
    return result


def from_surface(surface: dict[str, Any], episode_id: str):
    """Use the existing Memory DB Surface packet and keep epistemic qualifiers."""
    payload = surface.get("payload", {})
    if payload.get("contract") != "memory-db-surface-v1" or content_hash(payload) != surface.get("payload_sha256"):
        raise ValueError("The Memory DB Surface payload does not match its receipt")
    if payload.get("provenance", {}).get("world_scope") != "fictional":
        raise ValueError("This Surface adapter requires a fictional speaker memory")
    facts, beats, seen = {}, [], {}
    moves = {"REACT": "react", "APPRAISE": "reflect", "REPAIR": "recall", "EXPLORE": "reflect"}
    for index, row in enumerate(payload["operations"], 1):
        key = row["memory_id"]
        beat_id = f"op{index}"
        qualifiers = [str(row[x]) for x in ("original_epistemic", "execution_status", "certainty_text", "execution_text")
                      if row.get(x) not in (None, "")]
        fact = {"text": row["content"], "status": "qualified", "qualifiers": qualifiers}
        for field in ("standpoint", "knowledge_basis"):
            if field in row:
                fact[field] = row[field]
        if key in facts and facts[key] != fact:
            raise ValueError("A revisited memory atom changed")
        facts[key] = fact
        beat = {"id": beat_id, "move": moves.get(row["operation"], "say"), "facts": [key]}
        if row.get("anchor_id") in seen:
            beat["after"] = seen[row["anchor_id"]]
        beats.append(beat)
        seen[key] = beat_id
    plan = {
        "schema": SCHEMA, "id": episode_id, "title": payload["title"],
        "previous": [row["text"] for row in payload.get("history", [])],
        "boundaries": [str(x) for name in ("unknowns", "prohibitions") for x in payload.get(name, [])],
        "facts": facts, "beats": beats, "provenance": payload["provenance"],
        "scene": {"context": payload.get("context"), "theme": payload.get("central_theme")},
    }
    if "reactions" in payload:
        plan["reactions"] = deepcopy(payload["reactions"])
    request_groups(plan)
    return plan
