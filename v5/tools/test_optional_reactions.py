"""Check optional, source-backed cues across frozen plans and committed turns."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from v5.memory_db.projection import content_hash
from v5.spoken_harness import session
from v5.spoken_harness.plan import compile_reference, from_surface, request_groups
from v5.tools.test_spoken_harness import memory, reply, source


def candidate(move="g", event="guess", reaction="wish"):
    return {"move_id": move, "event_fact_id": event, "reaction_id": reaction,
            "time": "experience", "source_refs": ["fixture:episode#L1-L2"],
            "meaning": "入りたいと思ったらしい", "qualifiers": ["本人から聞いた話"],
            "standpoint": "reported", "knowledge_basis": "reported"}


class OptionalReactionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)

    def test_old_requests_replay_with_the_same_id(self):
        for name, extension in (("old", {}), ("empty", {"reactions": []})):
            path = self.dir / name
            session.init(path, compile_reference(memory() | extension, source()))
            packet = session.request(path)
            self.assertEqual(packet["request_id"],
                             "5345b0790bbb71c592e785850042b42a824d67a98bcb1e368622d9d9b53aa73f")
            self.assertNotIn("optional_reaction", packet)
            self.assertNotIn("reaction_span", packet["reply_format"])
            session.submit(path, reply(packet, "あ、入口かな。", ["guess"]))
            self.assertEqual(session.result(path)["turns"][0]["request"], packet)

    def test_optional_only_cue_is_local_scoped_and_kept_out_of_required_memory(self):
        path = self.dir / "local"
        row = candidate("r", "repair")
        session.init(path, compile_reference(memory() | {"reactions": [row]}, source()))
        first = session.request(path)
        self.assertNotIn("optional_reaction", first)
        self.assertNotIn(row["meaning"], json.dumps(first, ensure_ascii=False))
        session.submit(path, reply(first, "入口かも。", ["guess"]))
        packet = session.request(path)
        cue = packet["optional_reaction"]
        self.assertEqual((cue["reaction_id"], cue["event_fact_id"], cue["move_id"], cue["time"]),
                         ("wish", "repair", "r", "experience"))
        self.assertEqual(cue["meaning"], row["meaning"])
        self.assertEqual(cue["qualifiers"], row["qualifiers"])
        self.assertEqual(cue["perspective"], session.ACTOR_NOTES["reported"])
        self.assertEqual(cue["knowledge_source"], session.KNOWLEDGE_BASES["reported"])
        self.assertEqual(list(packet["memory"]), ["repair"])
        self.assertNotIn(row["source_refs"][0], json.dumps(packet, ensure_ascii=False))

    def test_retry_then_commit_omission_or_exact_span_without_reoffer(self):
        for name, span in (("omitted", None), ("reported_used", "入りたかったらしい")):
            with self.subTest(name=name):
                path = self.dir / name
                rows = [candidate(), candidate("r", "repair")]
                session.init(path, compile_reference(memory() | {"reactions": rows}, source()))
                first = session.request(path)
                body = "入口かな。" if span is None else "入口かな。入りたかったらしい。"
                answer = reply(first, body, ["guess"])
                bad_replies = [answer, answer | {"reaction_span": "本文にない"},
                               answer | {"reaction_span": "。"}, answer | {"reaction_span": 12},
                               answer | {"reaction_span": None, "used_facts": []},
                               answer | {"reaction_span": None, "used_facts": ["guess", "wish"]}]
                for bad in bad_replies:
                    with self.assertRaises(ValueError):
                        session.submit(path, bad)
                self.assertEqual(session.request(path), first)
                self.assertEqual(session.result(path)["reaction_history"], [])
                session.submit(path, answer | {"reaction_span": span})
                following = session.request(path)
                self.assertNotIn("optional_reaction", following)
                self.assertNotIn("reaction_span", following["reply_format"])
                self.assertEqual(following["committed"][0]["text"], body)
                session.submit(path, reply(following, "裏口かも。", ["repair"]))
                result = session.result(path)
                self.assertEqual(result["reaction_history"], [
                    {"turn": 1, "reaction_id": "wish", "move_id": "g", "span": span, "outcome": name}])
                self.assertEqual(result["semantic_review"], "pending")
                self.assertEqual(result["rejected_replies"], len(bad_replies))

    def test_required_reaction_keeps_its_fact_scope_and_is_suppressed_after_use(self):
        required = {"move_id": "g", "event_fact_id": "guess", "reaction_id": "guess",
                    "time": "unknown", "source_refs": ["fixture:episode#L1"]}
        plan = memory()
        plan["facts"]["guess"].update(standpoint="speaker", knowledge_basis="inferred",
                                      qualifiers=["候補"], time="そのとき")
        plan["reactions"] = [required, candidate(), required | {"move_id": "r", "event_fact_id": "repair"}]
        path = self.dir / "shared"
        session.init(path, compile_reference(plan, source()))
        first = session.request(path)
        cue = first["optional_reaction"]
        self.assertEqual(cue["reaction_id"], "guess")
        self.assertEqual(cue["meaning"], first["memory"]["guess"]["text"])
        self.assertEqual(cue["qualifiers"], ["候補"])
        self.assertEqual(cue["status"], "provisional")
        self.assertEqual(cue["knowledge_source"], session.KNOWLEDGE_BASES["inferred"])
        self.assertEqual(cue["fact_time"], "そのとき")
        session.submit(path, reply(first, "入口の前かな。", ["guess"]) | {"reaction_span": None})
        self.assertNotIn("optional_reaction", session.request(path))

        # An earlier required fact can also have been expressed without a cue.
        path = self.dir / "already_spoken"
        plan["reactions"] = [plan["reactions"][-1]]
        session.init(path, compile_reference(plan, source()))
        first = session.request(path)
        self.assertNotIn("optional_reaction", first)
        session.submit(path, reply(first, "入口かな。", ["guess"]))
        self.assertNotIn("optional_reaction", session.request(path))

    def test_invalid_links_missing_sources_scope_and_future_required_material(self):
        for change in ({"move_id": "missing"}, {"event_fact_id": "repair"}, {"time": "always"},
                       {"source_refs": []}, {"source_refs": [" "]}, {"meaning": " "},
                       {"standpoint": "unseen"}, {"knowledge_basis": "rumored"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                compile_reference(memory() | {"reactions": [candidate() | change]}, source())
        row = {"move_id": "g", "event_fact_id": "guess", "reaction_id": "repair",
               "time": "recall", "source_refs": ["fixture:episode#L2"]}
        with self.assertRaisesRegex(ValueError, "future"):
            compile_reference(memory() | {"reactions": [row]}, source())
        plan = compile_reference(memory() | {"reactions": [row]}, source(split=False))
        self.assertEqual(len(request_groups(plan)), 1)
        with self.assertRaisesRegex(ValueError, "already supplies"):
            compile_reference(memory() | {"reactions": [row | {"meaning": "上書き"}]}, source(split=False))

    def test_surface_carries_only_receipted_reactions(self):
        row = candidate("op1", "entrance", "wish")
        payload = {"contract": "memory-db-surface-v1", "title": "入口",
                   "provenance": {"world_scope": "fictional"}, "reactions": [row],
                   "operations": [{"memory_id": "entrance", "content": "入口の前だった",
                                   "operation": "ANCHOR", "knowledge_basis": "firsthand",
                                   "standpoint": "speaker"}]}
        surface = {"payload": payload, "payload_sha256": content_hash(payload)}
        plan = from_surface(surface, "surface")
        self.assertEqual(plan["reactions"], [row])
        self.assertEqual(plan["facts"]["entrance"]["knowledge_basis"], "firsthand")
        changed = deepcopy(surface)
        changed["payload"]["reactions"][0]["time"] = "recall"
        with self.assertRaisesRegex(ValueError, "receipt"):
            from_surface(changed, "surface")


if __name__ == "__main__":
    unittest.main()
