"""A bounded SQLite handoff for exact, accepted speech with auditable requests."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from urllib.parse import quote

from .plan import MOVES, request_groups

RULES = (
    "配信中の話す言葉だけ。下の運びを、一人がいま思い出しながらしゃべるひと続きの声にする。"
    "必要な具体を残して、読点の前の言いかけや言い直しもその箇所で残していい。"
    "話す前に理由を全部説明しない。迷いのない箇所はそのまま進む。聞き手がすでに聞いた文を繰り返さない。"
    "記憶の確かさや時点を保ち、本文中にIDや注釈を読まず、続きが伝わったらそこで切る。"
)
PLAIN_RULES = "配信で、知っていることを自然な口語で話す。事実と確かさを保って話す言葉だけを出す。"
SCHEMA = """
CREATE TABLE state (id INTEGER PRIMARY KEY CHECK (id=1), plan TEXT NOT NULL);
CREATE TABLE turns (
  seq INTEGER PRIMARY KEY, request TEXT NOT NULL, reply TEXT NOT NULL
);
CREATE TABLE rejected (
  seq INTEGER NOT NULL, request_id TEXT NOT NULL, reason TEXT NOT NULL, reply TEXT NOT NULL
);
"""


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


@contextmanager
def _connect(path, mode):
    """Open existing state or an exclusively reserved new file."""
    path = Path(path).resolve()
    uri = "file:" + quote(path.as_posix(), safe="/:") + "?mode=" + mode
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
        yield db


def init(path, plan):
    request_groups(plan)
    payload = _json(plan)
    with Path(path).open("xb"):
        pass
    with _connect(path, "rw") as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO state VALUES (1, ?)", (payload,))
        db.commit()


def _state(db):
    stored = db.execute("SELECT plan FROM state WHERE id=1").fetchone()
    if stored is None:
        raise ValueError("Speech session has no frozen plan")
    plan = json.loads(stored[0])
    turns = [(json.loads(q), json.loads(a)) for q, a in db.execute("SELECT request, reply FROM turns ORDER BY seq")]
    groups = request_groups(plan)
    for index, (saved, answer) in enumerate(turns):
        expected = _make_request(plan, groups, turns[:index])
        if saved != expected:
            raise ValueError("Committed request does not match the frozen utterance history")
        _validate_reply(expected, answer)
    return plan, groups, turns


def _make_request(plan, groups, turns):
    seq = len(turns)
    if seq >= len(groups):
        return None
    beat_ids = [b["id"] for b in groups[seq]]
    material = {}
    moves = []
    for beat in groups[seq]:
        move = {"id": beat["id"], "function": MOVES[beat["move"]], "facts": beat.get("facts", [])}
        if beat.get("after") is not None:
            move["respond_to_move"] = beat["after"]
        moves.append(move)
        for key in move["facts"]:
            data = plan["facts"][key]
            material[key] = {k: data[k] for k in ("text", "status", "qualifiers") if k in data}
    committed = [{"text": a["text"], "moves": p["move_ids"]}
                 for p, a in turns]
    uses_moves = plan.get("delivery", "reference") == "reference"
    packet = {
        "episode": plan["id"], "turn": seq + 1, "move_ids": beat_ids,
        "task": RULES if uses_moves else PLAIN_RULES, "spoken_before": plan.get("previous", []), "committed": committed,
        "scene": plan.get("scene"),
        "moves": moves if uses_moves else [], "memory": material, "boundaries": plan.get("boundaries", []),
        "reply_format": {
            "request_id": "copy the request_id", "text": "spoken text only",
            "used_facts": "JSON array with every memory ID actually expressed; do not declare omissions",
        },
    }
    # The hash includes admission constraints as well as the generation payload.
    packet["anchor_checks"] = {key: plan["facts"][key]["anchors"]
                               for key in material if plan["facts"][key].get("anchors")}
    packet["request_id"] = sha256(_json(packet).encode("utf-8")).hexdigest()
    return packet


def _validate_reply(packet, reply):
    if not packet or not isinstance(reply, dict) or set(reply) != {"request_id", "text", "used_facts"}:
        raise ValueError("Expected request_id, text and used_facts for the next turn")
    if reply["request_id"] != packet["request_id"]:
        raise ValueError("Reply belongs to another request")
    text = reply["text"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Speech is empty")
    ids = reply["used_facts"]
    if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
        raise ValueError("used_facts needs a list of IDs")
    if len(ids) != len(set(ids)) or set(ids) != set(packet["memory"]):
        raise ValueError("Declared facts differ from the requested grounded material")
    for key, alternatives in packet["anchor_checks"].items():
        if not any(word in text for word in alternatives):
            raise ValueError(f"No lexical anchor for {key}")
    prior = packet["spoken_before"] + [row["text"] for row in packet["committed"]]
    if any(text.strip() == spoken.strip() for spoken in prior):
        raise ValueError("Only already-spoken text was returned")


def request(path):
    with _connect(path, "ro") as db:
        db.execute("BEGIN")
        plan, groups, turns = _state(db)
        return _make_request(plan, groups, turns)


def submit(path, reply):
    with _connect(path, "rw") as db:
        db.execute("BEGIN IMMEDIATE")
        plan, groups, turns = _state(db)
        packet = _make_request(plan, groups, turns)
        if packet is None:
            raise ValueError("Session is already complete")
        try:
            _validate_reply(packet, reply)
        except ValueError as error:
            db.execute("INSERT INTO rejected VALUES (?,?,?,?)",
                       (packet["turn"], packet["request_id"], str(error), _json(reply)))
            db.commit()
            raise
        db.execute("INSERT INTO turns VALUES (?,?,?)",
                   (packet["turn"], _json(packet), _json(reply)))
        db.commit()
        return {"committed": packet["turn"], "remaining": len(groups) - packet["turn"],
                "semantic_review": "pending"}


def result(path):
    with _connect(path, "ro") as db:
        db.execute("BEGIN")
        plan, groups, turns = _state(db)
        rejected = db.execute("SELECT COUNT(*) FROM rejected").fetchone()[0]
        return {
            "episode": plan["id"], "title": plan["title"], "previous": plan.get("previous", []),
            "complete": len(turns) == len(groups), "expected_turns": len(groups),
            "body": "\n".join(a["text"] for _, a in turns),
            "turns": [{"request": p, "reply": a} for p, a in turns],
            "rejected_replies": rejected, "semantic_review": "pending",
        }
