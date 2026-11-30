"""Boundary tests for exact reference compilation and live speech handoff."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from pathlib import Path
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from v5.memory_db import MemoryDB
from v5.memory_db.projection import project_episode
from v5.memory_db.selector_adapter import select_episode
from v5.memory_db.surface import render_surface
from v5.memory_db.tests.test_memory_db import fixture
from v5.spoken_harness import session
from v5.spoken_harness.plan import compile_reference, from_surface, request_groups
from v5.spoken_harness.report import render_comparison


def memory():
    return {"schema": "spoken-turn-v1", "id": "test", "title": "場所を思い出す",
            "previous": ["駅の近くに行ったんだよね。"],
            "boundaries": ["はっきりした場所は不明"],
            "facts": {"guess": {"text": "入口の前かと思った", "status": "provisional", "anchors": ["入口"]},
                      "repair": {"text": "裏口の可能性がある", "status": "qualified", "anchors": ["裏口"]}}}


def source(split=True):
    return {"text": "原文の言いかけ？\n原文の訂正だ。", "spans": [
        {"text": "原文の言いかけ？", "id": "g", "move": "guess", "facts": ["guess"]},
        {"text": "\n"},
        {"text": "原文の訂正だ。", "id": "r", "move": "repair", "facts": ["repair"],
         "after": "g", "split_before": split},
    ]}


def reply(packet, text, used):
    return {"request_id": packet["request_id"], "text": text, "used_facts": used}


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "履歴 & 声.sqlite"

    def test_verbatim_plan_and_unspoken_future(self):
        plan = compile_reference(memory(), source())
        self.assertNotIn("原文の", json.dumps(plan, ensure_ascii=False))
        session.init(self.db, plan)
        one = session.request(self.db)
        self.assertEqual(set(one["memory"]), {"guess"})
        part = "え、入口の……だったかな。"
        session.submit(self.db, reply(one, part, ["guess"]))
        two = session.request(self.db)
        self.assertEqual(two["committed"][0]["text"], part)
        self.assertEqual(two["moves"][0]["respond_to_move"], "g")
        self.assertEqual(set(two["memory"]), {"repair"})
        continued = "いや、裏口だったかも。"
        session.submit(self.db, reply(two, continued, ["repair"]))
        self.assertIsNone(session.request(self.db))
        out = session.result(self.db)
        self.assertEqual(out["body"], part + "\n" + continued)
        self.assertEqual(out["semantic_review"], "pending")

    def test_reference_mismatch_ungrounded_repair_and_unknown_move(self):
        ref = source()
        ref["spans"][1]["text"] = " "
        with self.assertRaisesRegex(ValueError, "reproduce"):
            compile_reference(memory(), ref)
        plan = compile_reference(memory(), source())
        plan["beats"][1].pop("after")
        with self.assertRaises(ValueError):
            request_groups(plan)
        plan = compile_reference(memory(), source())
        plan["beats"][0]["move"] = "say"
        with self.assertRaisesRegex(ValueError, "provisional"):
            request_groups(plan)

    def test_experience_metadata_does_not_change_legacy_requests(self):
        baseline = memory()
        annotated = deepcopy(baseline)
        annotated["facts"]["guess"].update({
            "standpoint": "speaker", "time": "その日の夕方", "foreground": "入口かと思った瞬間",
        })
        annotated["facts"]["repair"]["standpoint"] = "reported"
        for delivery in ("plain", "reference"):
            one = self.dir / (delivery + "_old.sqlite")
            two = self.dir / (delivery + "_new.sqlite")
            session.init(one, compile_reference(baseline | {"delivery": delivery}, source()))
            session.init(two, compile_reference(annotated | {"delivery": delivery}, source()))
            self.assertEqual(session.request(one), session.request(two))

        plan = compile_reference(annotated | {"delivery": "experience-v1"}, source())
        session.init(self.db, plan)
        one = session.request(self.db)
        self.assertEqual(one["memory"]["guess"]["perspective"], session.ACTOR_NOTES["speaker"])
        self.assertEqual(one["memory"]["guess"]["time"], "その日の夕方")
        self.assertEqual(one["memory"]["guess"]["put_in_the_first_beat"], "入口かと思った瞬間")
        part = "え、入口だったかな。"
        session.submit(self.db, reply(one, part, ["guess"]))
        two = session.request(self.db)
        self.assertEqual(two["committed"], [{"text": part, "moves": ["g"]}])
        self.assertEqual(two["memory"]["repair"]["perspective"], session.ACTOR_NOTES["reported"])
        self.assertEqual(set(two["memory"]), {"repair"})

    def test_oral_cue_stays_with_its_move_and_preserves_actual_history(self):
        annotated = source()
        annotated["spans"][-1]["oral"] = "restart"
        plain = compile_reference(memory() | {"delivery": "experience-v1"}, annotated)
        live = compile_reference(memory() | {"delivery": "live-restart-v1"}, annotated)
        control = self.dir / "without oral.sqlite"
        session.init(control, plain)
        session.init(self.db, live)
        first = session.request(self.db)
        self.assertEqual(first, session.request(control))
        emitted = "え、入口の、あー。"
        session.submit(self.db, reply(first, emitted, ["guess"]))
        session.submit(control, reply(first, emitted, ["guess"]))
        second = session.request(self.db)
        self.assertEqual(second["moves"][0]["id"], "r")
        self.assertIn("oral_cue", second["moves"][0])
        self.assertNotIn("oral_cue", session.request(control)["moves"][0])
        self.assertEqual(second["committed"][0]["text"], emitted)
        self.assertEqual(second["memory"], session.request(control)["memory"])

    def test_fact_free_onset_and_pickup_use_actual_committed_words(self):
        plan = {"schema": "spoken-turn-v1", "id": "test", "title": "変化に気づく",
                "delivery": "live-restart-v1", "previous": ["電気消えてたよね。"],
                "facts": {"light": {"text": "明るくなった", "status": "stated"}},
                "beats": [{"id": "start", "move": "open", "oral": "reentry", "facts": []},
                          {"id": "light", "move": "react", "oral": "pickup", "after": "start",
                           "split_before": True, "facts": ["light"]}]}
        session.init(self.db, plan)
        first = session.request(self.db)
        self.assertEqual(first["memory"], {})
        self.assertIn("この回は口を開く短い一拍だけで止める", first["task"])
        part = "あ、そうそう……"
        session.submit(self.db, reply(first, part, []))
        second = session.request(self.db)
        self.assertEqual(second["committed"], [{"text": part, "moves": ["start"]}])
        self.assertEqual(set(second["memory"]), {"light"})
        self.assertIn("oral_cue", second["moves"][0])
        plan["beats"][1].pop("split_before")
        with self.assertRaisesRegex(ValueError, "pickup requires"):
            request_groups(plan)

    def test_wording_revises_an_exact_durable_tail_and_joins_the_sentence(self):
        annotated = source()
        annotated["spans"][0]["oral"] = "phrase-start"
        annotated["spans"][-1]["oral"] = "phrase-revise"
        plan = compile_reference(memory() | {"delivery": "live-restart-v1"}, annotated)
        session.init(self.db, plan)
        opening = session.request(self.db)
        self.assertEqual(opening["wording"], {"phase": "start"})
        prefix = "あ、場所は、入口の前……"
        start = reply(opening, prefix, ["guess"])
        for invalid in (start, start | {"wording": "入口"}, start | {"wording": "……"}):
            with self.assertRaises(ValueError):
                session.submit(self.db, invalid)
        session.submit(self.db, start | {"wording": "入口の前……"})
        with self.assertRaisesRegex(ValueError, "whole utterance"):
            session.record_event(self.db, {"id": "input", "kind": "chat", "provenance": "simulated",
                                           "text": "どこ？", "after_request_id": opening["request_id"]})
        continuation = session.request(self.db)
        self.assertEqual(continuation["wording"], {"phase": "revise", "spoken_tail": "入口の前……"})
        self.assertEqual(continuation["committed"], [{"text": prefix, "moves": ["g"]}])
        self.assertEqual(set(continuation["memory"]), {"repair"})
        ending = "いや、裏口だったかも。"
        end = reply(continuation, ending, ["repair"])
        for invalid in (end | {"wording": "裏の出口"}, end | {"wording": "入口の前……"}):
            with self.assertRaises(ValueError):
                session.submit(self.db, invalid)
        session.submit(self.db, end | {"wording": "裏口だったかも"})
        self.assertEqual(session.result(self.db)["body"], prefix + ending)
        item = {"title": "対照", "reference": {"text": "出典"},
                "versions": [{"label": "発話", "session": self.db.name}]}
        out = self.dir / "wording.html"
        self.assertEqual(render_comparison({"scenes": [item]}, self.dir, out)["speech_blocks_verified"], 4)
        rendered = out.read_text(encoding="utf-8")
        self.assertIn(f'data-speech="1:1:1">{prefix}</div><div class="speech joined"', rendered)
        self.assertIn(f'data-speech="1:1:2">{ending}</div></div>', rendered)

    def test_wording_turn_pair_requires_an_adjacent_grounded_start(self):
        annotated = source()
        annotated["spans"][0]["oral"] = "phrase-start"
        with self.assertRaisesRegex(ValueError, "adjacent revision"):
            compile_reference(memory(), annotated)
        annotated["spans"][-1]["oral"] = "phrase-revise"
        annotated["spans"][0].pop("oral")
        with self.assertRaisesRegex(ValueError, "preceding phrase start"):
            compile_reference(memory(), annotated)
        annotated["spans"][0]["oral"] = "phrase-start"
        annotated["spans"][-1]["split_before"] = False
        with self.assertRaisesRegex(ValueError, "adjacent revision"):
            compile_reference(memory(), annotated)

    def test_turn_pivot_adds_a_relationship_without_changing_the_facts(self):
        annotated = source(split=False)
        annotated["spans"][-1]["pivot"] = "narrow_claim"
        plan = compile_reference(memory() | {"delivery": "turn-pivots-v1"}, annotated)
        session.init(self.db, plan)
        treatment = session.request(self.db)
        control_db = self.dir / "pivot control.sqlite"
        session.init(control_db, plan | {"delivery": "experience-v1"})
        control = session.request(control_db)
        self.assertEqual(treatment["turn_pivots"], [{
            "from_move": "g", "to_move": "r",
            "from_facts": ["guess"], "to_facts": ["repair"],
            "change": "先に出た大づかみな言い方がどこまで当てはまるか、その場で範囲を狭める。後の言い方の留保を残す。",
        }])
        self.assertEqual(
            {k: v for k, v in treatment.items() if k not in {"turn_pivots", "task", "request_id"}},
            {k: v for k, v in control.items() if k not in {"task", "request_id"}},
        )
        self.assertNotIn("原文の", json.dumps(treatment, ensure_ascii=False))
        session.submit(self.db, reply(treatment, "え、入口……っていうか、裏口かも。", ["guess", "repair"]))
        self.assertTrue(session.result(self.db)["complete"])

    def test_turn_pivot_references_two_grounded_moves_in_one_group(self):
        annotated = source(split=True)
        annotated["spans"][-1]["pivot"] = "narrow_claim"
        with self.assertRaisesRegex(ValueError, "same utterance"):
            compile_reference(memory(), annotated)
        annotated["spans"][-1]["split_before"] = False
        annotated["spans"][-1]["pivot"] = "invent"
        with self.assertRaisesRegex(ValueError, "Unknown turn pivot"):
            compile_reference(memory(), annotated)

        missed = compile_reference(memory(), source(split=False))
        missed["beats"].insert(0, {"id": "open", "move": "open", "facts": []})
        missed["beats"][1].update(after="open", pivot="embody")
        with self.assertRaisesRegex(ValueError, "two grounded moves"):
            request_groups(missed)

    def test_turn_pivots_preserve_original_memory_and_project_spoken_content(self):
        original = memory()
        original["facts"]["guess"]["spoken_text"] = "場所の候補は入口の前"
        plan = compile_reference(original | {"delivery": "turn-pivots-v1"}, source(split=False))
        session.init(self.db, plan)
        request = session.request(self.db)
        self.assertEqual(plan["facts"]["guess"]["text"], "入口の前かと思った")
        self.assertEqual(request["memory"]["guess"]["text"], "場所の候補は入口の前")
        self.assertEqual(request["memory"]["guess"]["status"], "provisional")
        self.assertEqual(request["anchor_checks"]["guess"], ["入口"])
        comparison = self.dir / "unchanged.sqlite"
        session.init(comparison, plan | {"delivery": "experience-v1"})
        previous = session.request(comparison)
        self.assertEqual(previous["memory"]["guess"]["text"], "入口の前かと思った")
        self.assertEqual(previous["memory"]["repair"], request["memory"]["repair"])
        self.assertEqual(previous["moves"], request["moves"])
        plan["facts"]["guess"]["spoken_text"] = ""
        with self.assertRaisesRegex(ValueError, "spoken_text"):
            request_groups(plan)

    def test_two_local_pivots_follow_an_identical_quiet_turn(self):
        plan = compile_reference(memory(), source(split=False))
        plan["facts"]["intro"] = {"text": "先週のこと", "status": "stated"}
        plan["facts"]["wish"] = {"text": "早く帰りたい", "status": "stated"}
        plan["facts"]["delay"] = {"text": "待ち合わせがある", "status": "stated"}
        plan["beats"][0].update(after="intro", split_before=True)
        plan["beats"][1]["pivot"] = "narrow_claim"
        plan["beats"].insert(0, {"id": "intro", "move": "say", "facts": ["intro"]})
        plan["beats"].extend([
            {"id": "wish", "move": "reflect", "facts": ["wish"]},
            {"id": "delay", "move": "reflect", "facts": ["delay"], "after": "wish",
             "pivot": "counter_expectation"},
        ])
        control = self.dir / "matched control.sqlite"
        session.init(self.db, plan | {"delivery": "turn-pivots-v1"})
        session.init(control, plan | {"delivery": "experience-v1"})
        first = session.request(self.db)
        self.assertEqual(first, session.request(control))
        self.assertEqual(set(first["memory"]), {"intro"})
        first_reply = reply(first, "先週の話なんだけど。", ["intro"])
        session.submit(self.db, first_reply)
        session.submit(control, first_reply)
        candidate = session.request(self.db)
        base = session.request(control)
        self.assertEqual(candidate["committed"], base["committed"])
        self.assertEqual(candidate["memory"], base["memory"])
        self.assertEqual([(row["from_move"], row["to_move"]) for row in candidate["turn_pivots"]],
                         [("g", "r"), ("wish", "delay")])
        self.assertNotIn("turn_pivots", base)

    def test_history_audit_keeps_verbatim_reply_and_reports_only_exact_leading_overlap(self):
        plan = compile_reference(memory(), source())
        prior = plan["previous"][-1]
        session.init(self.db, plan)
        one = session.request(self.db)
        first = prior + " 入口だったかな。"
        session.submit(self.db, reply(one, first, ["guess"]))
        two = session.request(self.db)
        second = first + " 裏口だったかも。"
        session.submit(self.db, reply(two, second, ["repair"]))
        audit = session.audit_history(self.db)
        self.assertEqual(audit["exact_leading_overlaps"], [
            {"turn": 1, "source": "spoken_before", "source_index": 0, "overlap_chars": len(prior),
             "linked_move_ids": []},
            {"turn": 2, "source": "committed", "source_index": 0, "overlap_chars": len(first),
             "linked_move_ids": ["r"]},
        ])
        self.assertEqual(session.result(self.db)["turns"][1]["reply"]["text"], second)
        quiet = self.dir / "quiet replay.sqlite"
        session.init(quiet, plan | {"previous": ["入口"]})
        first_packet = session.request(quiet)
        session.submit(quiet, reply(first_packet, "入口だったかな。", ["guess"]))
        no_overlap = session.audit_history(quiet)
        self.assertEqual(no_overlap["exact_leading_overlaps"], [])
        self.assertFalse(no_overlap["complete"])

    def test_live_event_follows_actual_speech_and_invalidates_the_old_pending_request(self):
        plan = compile_reference(memory() | {"event_delivery": "reply_first"}, source())
        session.init(self.db, plan)
        first = session.request(self.db)
        event = {"id": "example", "kind": "chat", "provenance": "simulated",
                 "text": "入口のこと？", "after_request_id": first["request_id"]}
        with self.assertRaisesRegex(ValueError, "latest committed"):
            session.record_event(self.db, event)
        self.assertNotIn("live_event", first)
        session.submit(self.db, reply(first, "え、入口の前だったかな。", ["guess"]))
        pending = session.request(self.db)
        with self.assertRaisesRegex(ValueError, "latest committed"):
            session.record_event(self.db, event | {"after_request_id": "not the previous request"})
        self.assertEqual(session.record_event(self.db, event),
                         {"turn": 2, "event_id": "example", "already_recorded": False})
        self.assertTrue(session.record_event(self.db, event)["already_recorded"])
        with self.assertRaisesRegex(ValueError, "already in use"):
            session.record_event(self.db, event | {"text": "別の入力"})
        with self.assertRaisesRegex(ValueError, "already attached"):
            session.record_event(self.db, event | {"id": "another"})
        after = session.request(self.db)
        self.assertEqual(after["live_event"], event)
        self.assertIn(session.EVENT_FIRST_RULES, after["task"])
        self.assertEqual(after["committed"], pending["committed"])
        self.assertEqual(after["memory"], pending["memory"])
        with self.assertRaisesRegex(ValueError, "another request"):
            session.submit(self.db, reply(pending, "いや、裏口だったかも。", ["repair"]))
        self.assertEqual(session.request(self.db), after)
        session.submit(self.db, reply(after, "あ、裏口のほうだったかも。", ["repair"]))
        self.assertTrue(session.record_event(self.db, event)["already_recorded"])
        self.assertEqual(session.result(self.db)["turns"][-1]["request"], after)
        self.assertEqual(session.result(self.db)["rejected_replies"], 1)
        self.assertIsNone(session.request(self.db))
        scene = {"title": "比較", "reference": {"text": "参考"},
                 "versions": [{"label": "発話", "session": self.db.name}]}
        html = self.dir / "event.html"
        self.assertEqual(render_comparison({"scenes": [scene]}, self.dir, html),
                         {"scenes": 1, "speech_blocks_verified": 4, "input_blocks_verified": 1})
        content = html.read_text(encoding="utf-8")
        self.assertLess(content.index("模擬コメント"), content.index("あ、裏口のほうだったかも。"))
        self.assertIn("入口のこと？", content)

    def test_context_event_is_optional_and_can_extend_a_legacy_database(self):
        plan = compile_reference(memory(), source())
        session.init(self.db, plan)
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DROP TABLE live_events")
        previous = session.request(self.db)
        session.submit(self.db, reply(previous, "入口だったかな。", ["guess"]))
        event = {"id": "display", "kind": "observation", "provenance": "observed",
                 "text": "案内の表示が変わった。", "after_request_id": previous["request_id"]}
        with self.assertRaisesRegex(ValueError, "Unknown live event kind"):
            session.record_event(self.db, event | {"kind": "unknown"})
        session.record_event(self.db, event)
        packet = session.request(self.db)
        self.assertEqual(packet["live_event"], event)
        self.assertIn(session.EVENT_CONTEXT_RULES, packet["task"])
        self.assertNotIn(session.EVENT_FIRST_RULES, packet["task"])
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("UPDATE live_events SET event_id = 'different'")
        with self.assertRaisesRegex(ValueError, "differs from its receipt"):
            session.request(self.db)

    def test_recall_exposes_outcome_only_after_the_committed_clue(self):
        plan = {"schema": "spoken-turn-v1", "id": "recall", "title": "名前を思い出す",
                "delivery": "recall-v1", "facts": {
                    "clue": {"text": "駅のそばにあった店", "status": "stated"},
                    "name": {"text": "店の名前は山茶花屋だったかもしれない", "spoken_text": "候補：山茶花屋",
                             "status": "qualified", "anchors": ["山茶花屋"]}},
                "beats": [{"id": "s", "move": "recall", "facts": ["clue"], "recall": "search"},
                          {"id": "a", "move": "recall", "facts": ["name"], "recall": "tentative",
                           "after": "s", "split_before": True}]}
        session.init(self.db, plan)
        first = session.request(self.db)
        self.assertEqual(first["recall"], {"state": "search", "move_id": "s"})
        self.assertNotIn("山茶花屋", json.dumps(first, ensure_ascii=False))
        emitted = "駅のそばにあってさ、あの……名前なんだっけ。"
        session.submit(self.db, reply(first, emitted, ["clue"]))
        second = session.request(self.db)
        self.assertEqual(second["recall"], {"state": "tentative", "move_id": "a", "respond_to_move": "s"})
        self.assertEqual(second["committed"][0]["text"], emitted)
        self.assertEqual(second["memory"]["name"]["status"], "qualified")
        self.assertEqual(second["memory"]["name"]["text"], "候補：山茶花屋")
        session.submit(self.db, reply(second, "あ、山茶花屋だった気がする。", ["name"]))
        self.assertTrue(session.result(self.db)["complete"])

        plan["beats"][0]["facts"].append("name")
        with self.assertRaisesRegex(ValueError, "already available"):
            request_groups(plan)
        plan["beats"][0]["facts"].remove("name")
        plan["beats"][1]["recall"] = "resolved"
        with self.assertRaisesRegex(ValueError, "fact certainty"):
            request_groups(plan)
        plan["facts"]["name"]["status"] = "stated"
        plan["beats"][1].pop("split_before")
        with self.assertRaisesRegex(ValueError, "Only one recall state"):
            request_groups(plan)

    def test_recall_policy_is_neutral_without_a_search(self):
        base = compile_reference(memory(), source())
        session.init(self.db, base | {"delivery": "recall-v1"})
        other = self.dir / "quiet.sqlite"
        session.init(other, base | {"delivery": "experience-v1"})
        self.assertEqual(session.request(self.db), session.request(other))

    def test_composed_session_keeps_the_undirected_start_and_uses_both_local_moves(self):
        plan = {"schema": "spoken-turn-v1", "id": "together", "title": "店の話",
                "facts": {
                    "intro": {"text": "外を歩いた", "status": "stated"},
                    "clue": {"text": "坂の途中で見た店", "status": "stated"},
                    "name": {"text": "風待ち屋", "status": "stated"},
                    "expect": {"text": "休みだと思った", "status": "qualified"},
                    "finding": {"text": "閉まっていたのは別の入口だった", "status": "stated"},
                },
                "beats": [
                    {"id": "intro", "move": "say", "facts": ["intro"]},
                    {"id": "seek", "move": "recall", "facts": ["clue"], "recall": "search",
                     "after": "intro", "split_before": True},
                    {"id": "found", "move": "recall", "facts": ["name"], "recall": "resolved",
                     "after": "seek", "split_before": True},
                    {"id": "expect", "move": "reflect", "facts": ["expect"]},
                    {"id": "finding", "move": "say", "facts": ["finding"],
                     "after": "expect", "pivot": "counter_expectation"},
                ]}
        control = self.dir / "plain experience.sqlite"
        session.init(control, plan | {"delivery": "experience-v1"})
        session.init(self.db, plan | {"delivery": "composed-v1"})
        intro = session.request(self.db)
        self.assertEqual(intro, session.request(control))
        session.submit(self.db, reply(intro, "外を歩いてきた。", ["intro"]))
        search = session.request(self.db)
        self.assertNotIn("風待ち屋", json.dumps(search, ensure_ascii=False))
        self.assertEqual(search["recall"]["state"], "search")
        self.assertNotIn("turn_pivots", search)
        actual = "坂の途中の店、あの……どこだっけ。"
        session.submit(self.db, reply(search, actual, ["clue"]))
        event = {"id": "hint", "kind": "chat", "provenance": "simulated",
                 "after_request_id": search["request_id"], "text": "風待ち屋？"}
        session.record_event(self.db, event)
        following = session.request(self.db)
        self.assertEqual(following["committed"][-1]["text"], actual)
        self.assertEqual(following["live_event"], event)
        self.assertEqual(following["recall"]["state"], "resolved")
        self.assertEqual(following["turn_pivots"][0]["to_facts"], ["finding"])
        session.submit(self.db, reply(following, "あ、風待ち屋ね。休みかと思ったけど、閉まってたのは別の入口。",
                                       ["name", "expect", "finding"]))
        final = session.result(self.db)
        self.assertTrue(final["complete"])
        self.assertEqual(final["turns"][-1]["request"], following)

    def test_knowledge_basis_is_per_fact_and_independent_of_stance_and_certainty(self):
        fixture_memory = memory() | {"delivery": "experience-v1"}
        fixture_memory["facts"]["repair"].update(standpoint="speaker", knowledge_basis="reported")
        plan = compile_reference(fixture_memory, source())
        session.init(self.db, plan)
        baseline = self.dir / "without basis.sqlite"
        fixture_memory["facts"]["repair"].pop("knowledge_basis")
        session.init(baseline, compile_reference(fixture_memory, source()))
        first = session.request(self.db)
        self.assertEqual(first, session.request(baseline))
        after_guess = reply(first, "入口だったかな。", ["guess"])
        session.submit(self.db, after_guess)
        session.submit(baseline, after_guess)
        with_basis, without_basis = session.request(self.db), session.request(baseline)
        marked = with_basis["memory"]["repair"]
        self.assertEqual(marked["knowledge_source"], "他の人から聞いたり読んだりした内容。本人が確かめた内容とは区別する")
        self.assertEqual(marked["status"], "qualified")
        self.assertEqual(marked["perspective"], session.ACTOR_NOTES["speaker"])
        self.assertEqual(with_basis["task"], without_basis["task"])
        self.assertEqual({k:v for k,v in marked.items() if k != "knowledge_source"},
                         without_basis["memory"]["repair"])
        session.submit(self.db, reply(with_basis, "裏口かもって聞いたんだよね。", ["repair"]))
        self.assertTrue(session.result(self.db)["complete"])
        plan["facts"]["repair"]["knowledge_basis"] = "verified"
        with self.assertRaisesRegex(ValueError, "Unknown knowledge basis"):
            request_groups(plan)

    def test_invalid_standpoint_time_and_oral_cue(self):
        for field, value in (("standpoint", "narrator"), ("time", " "), ("foreground", [])):
            candidate = memory()
            candidate["facts"]["guess"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                compile_reference(candidate, source())
        annotated = source()
        annotated["spans"][0]["oral"] = "insert_random_filler"
        with self.assertRaisesRegex(ValueError, "Unknown oral cue"):
            compile_reference(memory(), annotated)

    def test_rejections_do_not_advance_and_existing_db_is_kept(self):
        plan = compile_reference(memory(), source())
        session.init(self.db, plan)
        first = session.request(self.db)
        for bad in (
            reply(first, "入口", []),
            reply(first, "建物の前", ["guess"]),
            reply(first, "入口", ["guess"]) | {"request_id": "elsewhere"},
        ):
            with self.assertRaises(ValueError):
                session.submit(self.db, bad)
        self.assertEqual(first, session.request(self.db))
        self.assertEqual(session.result(self.db)["rejected_replies"], 3)
        with self.assertRaises(FileExistsError):
            session.init(self.db, plan)
        self.assertEqual(first, session.request(self.db))

    def test_same_submit_cannot_commit_twice(self):
        session.init(self.db, compile_reference(memory(), source()))
        row = reply(session.request(self.db), "入口のところかな。", ["guess"])
        def submit_one():
            try:
                session.submit(self.db, row)
            except ValueError:
                return False
            return True
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(lambda _: submit_one(), range(2))), [False, True])
        self.assertEqual(len(session.result(self.db)["turns"]), 1)

    def test_local_worker_through_cli_and_html_readback(self):
        plan = compile_reference(memory(), source(split=False))
        session.init(self.db, plan)
        worker = self.dir / "worker.py"
        worker.write_text(
            "import json,sys\np=json.load(sys.stdin)\n"
            "print(json.dumps(dict(request_id=p['request_id'],text='入口？ いや、裏口かも。',used_facts=list(p['memory']))))",
            encoding="utf-8",
        )
        command = [sys.executable, "-X", "utf8", "-B", "-m", "v5.spoken_harness",
                   "advance", "--timeout", "10", str(self.db), "--", sys.executable, "-X", "utf8", str(worker)]
        run = subprocess.run(command, capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(run.stdout)["remaining"], 0)
        raw = "え、<駅> & ベンチ"
        item = {"title": "対照", "reference": {"text": raw, "spans": [{"class": "N", "text": raw}]},
                "versions": [{"label": "候補", "session": self.db.name,
                              "spans": [[{"class": "T", "text": session.result(self.db)["body"]}]]}]}
        report = self.dir / "voice.html"
        self.assertEqual(render_comparison({"scenes": [item]}, self.dir, report)["speech_blocks_verified"], 3)
        self.assertIn("&lt;駅&gt; &amp;", report.read_text(encoding="utf-8"))
        item["reference"]["spans"][0]["text"] = "changed"
        with self.assertRaisesRegex(ValueError, "reconstruct"):
            render_comparison({"scenes": [item]}, self.dir, self.dir / "bad.html")
        self.assertFalse((self.dir / "bad.html").exists())

    def test_existing_memorydb_pipeline_preserves_selected_facts(self):
        with MemoryDB(self.dir / "memory.sqlite") as db:
            item = db.import_document(fixture(), "test", "fictional")
            db.review_revision(item["revision_id"], "accepted", "test", "reviewed", item["content_sha256"])
            snap = db.create_snapshot("test")
        sample = project_episode(snap, item["revision_id"])
        chosen = select_episode(sample)
        delivered = render_surface(sample, chosen, [{"text": "前はどうだったっけ。"}])
        plan = from_surface(delivered, "existing")
        self.assertEqual([b["facts"][0] for b in plan["beats"]], [s["memory_id"] for s in chosen["steps"]])
        self.assertEqual({k: v["text"] for k, v in plan["facts"].items()},
                         {s["memory_id"]: s["content"] for s in chosen["steps"]})
        self.assertIn("再訪を実行済みにしない", plan["boundaries"])
        changed = deepcopy(delivered)
        changed["payload"]["operations"][0]["content"] = "飾られた事実"
        with self.assertRaisesRegex(ValueError, "receipt"):
            from_surface(changed, "existing")
