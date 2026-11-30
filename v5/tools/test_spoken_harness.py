"""Boundary tests for exact reference compilation and live speech handoff."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import json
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
