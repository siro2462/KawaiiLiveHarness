import hashlib
import json

from v5.memory_db import ValidationError
from v5.memory_db.projection import content_hash, project_episode
from v5.memory_db.reactions import project_reactions
from v5.memory_db.selector_adapter import select_episode
from v5.memory_db.surface import render_surface
from v5.memory_db.tests.test_memory_db import DBCase, fixture


class ReactionSurfaceChecks(DBCase):
    def sample(self, doc, world="fictional"):
        row = self.add(doc, world=world)
        return project_episode(self.db.create_snapshot("zip", mode="validation"), row["revision_id"])

    def test_opt_in_shares_required_atom_and_preserves_receipt_without_cues(self):
        doc = fixture()
        doc["記憶"]["反応"][0].update(reaction_time="experience", standpoint="speaker",
                                knowledge_basis="firsthand")
        sample = self.sample(doc)
        plan = select_episode(sample)
        old = render_surface(sample, plan)
        receipt = render_surface(sample, plan, include_reactions=True)
        payload = receipt["payload"]
        self.assertNotIn("reactions", old["payload"])
        self.assertEqual(receipt["payload_sha256"], content_hash(payload))
        self.assertNotEqual(receipt["payload_sha256"], old["payload_sha256"])
        cues = {c["reaction_id"].split(":")[-1]: c for c in payload["reactions"]}
        self.assertEqual(set(cues), {"R1", "T1"})
        self.assertEqual(cues["T1"]["time"], "unknown")
        cue = cues["R1"]
        self.assertEqual(cue["time"], "experience")
        self.assertNotIn("meaning", cue)
        event_op = payload["operations"][int(cue["move_id"][2:]) - 1]
        self.assertEqual(event_op["memory_id"], cue["event_fact_id"])
        required = next(op for op in payload["operations"] if op["memory_id"] == cue["reaction_id"])
        self.assertEqual(required["knowledge_basis"], "firsthand")
        self.assertEqual(required["standpoint"], "speaker")
        self.assertEqual([op["memory_id"] for op in payload["operations"]],
                         [op["memory_id"] for op in old["payload"]["operations"]])
        self.assertNotIn("あーっ", json.dumps(cue, ensure_ascii=False))
        sample["edges"] = [e for e in sample["edges"] if e["relation"] not in ("reaction", "appraisal")]
        self.assertEqual(render_surface(sample, plan, include_reactions=True), old)

    def test_optional_only_keeps_meaning_and_scope_separate_from_required_steps(self):
        doc = fixture()
        for category in ("望み・期待", "考え・評価", "疑問・推測", "その後・今後"):
            doc["記憶"][category] = []
        doc["記憶"]["反応"] = [
            {"ID": f"R{i}", "内容": f"{i}回目は特に悔しかった。", "対応ID": ["F1"],
             "reaction_time": "recall", "knowledge_basis": "inferred", "確かさ": "本人の評価"}
            for i in range(4)]
        sample = self.sample(doc)
        plan = select_episode(sample, max_same_kind=1)
        data = render_surface(sample, plan, include_reactions=True)["payload"]
        deferred = {row["memory_id"] for row in plan["deferred_nodes"]}
        self.assertTrue(deferred)
        for cue in data["reactions"]:
            if cue["reaction_id"] in deferred:
                self.assertIn("特に悔しかった", cue["meaning"])
                self.assertEqual(cue["time"], "recall")
                self.assertEqual(cue["knowledge_basis"], "inferred")
                self.assertIn("本人の評価", cue["qualifiers"])
        self.assertTrue(deferred.issubset(cue["reaction_id"] for cue in data["reactions"]))
        self.assertTrue(deferred.isdisjoint(op["memory_id"] for op in data["operations"]))

    def test_original_evidence_requires_exact_revision_and_locator(self):
        doc = fixture()
        body = "輪を投げた。悔しかった。"
        sha = hashlib.sha256(body.encode()).hexdigest()
        doc["元DB"] = {"episode": body, "episode_sha256": sha}
        doc["参考"] = {"抜粋": "別の人の台詞"}
        doc["記憶"]["反応"][0].update(由来="元記憶", 原文根拠=["悔しかった。"])
        sample = self.sample(doc)
        event = next(n for n in sample["nodes"] if n["local_id"] == "F1")
        op = [{"memory_id": event["id"]}]
        cue = next(c for c in project_reactions(sample, op) if c["reaction_id"].endswith(":R1"))
        self.assertTrue(any(f"@{sha}#chars=6:12" in ref for ref in cue["source_refs"]))
        self.assertTrue(any("#/記憶/出来事/0" in ref for ref in cue["source_refs"]))
        self.assertTrue(any("#/記憶/反応/0" in ref for ref in cue["source_refs"]))
        self.assertFalse(any("style_reference" in ref for ref in cue["source_refs"]))
        reaction = next(n for n in sample["nodes"] if n["local_id"] == "R1")
        reaction["evidence"][0]["source_id"] = "another-revision"
        self.assertFalse(any(c["reaction_id"] == reaction["id"] for c in project_reactions(sample, op)))

    def test_future_context_and_foreign_revision_link_cannot_supply_cue(self):
        doc = fixture()
        doc["記憶"]["出来事"].append({"ID": "F2", "内容": "もう一度輪を投げた。"})
        doc["記憶"]["関係"] = [{"起点ID": "F2", "終点ID": "R1", "関係": "requires_context"}]
        sample = self.sample(doc)
        ids = {n["local_id"]: n["id"] for n in sample["nodes"]}
        for edge in sample["edges"]:
            if edge["relation"] == "appraisal":
                edge["revision_id"] = "other-revision"
        self.assertEqual(project_reactions(sample, [{"memory_id": ids["F1"]}]), [])
        sample["provenance"]["world_scope"] = "reference"
        self.assertEqual(project_reactions(sample, [{"memory_id": ids["F2"]}, {"memory_id": ids["F1"]}]), [])

    def test_reaction_time_rejects_unrecognized_input(self):
        doc = fixture()
        doc["記憶"]["反応"][0]["reaction_time"] = "timeless"
        with self.assertRaisesRegex(ValidationError, "reaction_time"):
            self.add(doc)
