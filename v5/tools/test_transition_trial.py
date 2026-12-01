from copy import deepcopy
import unittest

from v5.spoken_harness.transition_trial import continuation, first_request, validate_turn


class TrialTest(unittest.TestCase):
    def setUp(self):
        self.base = {
            "episode": "fixture", "turn": 1, "task": "Speak.", "move_ids": ["focus"],
            "spoken_before": ["Earlier, the patio was wet."], "scene": {"context": "Later"},
            "committed": [], "moves": [{"id": "focus", "function": "tell", "facts": ["seen"]}],
            "memory": {"seen": {"text": "After the rain, a frog appeared.", "status": "stated"}},
            "boundaries": ["Color unknown."], "anchor_checks": {"seen": ["frog"]},
            "reply_format": {"request_id": "copy", "text": "speak", "used_facts": "IDs"},
        }
        self.notes = {
            "known_background": {"seen": {
                "heard": "Earlier, the patio was wet.", "lead": "After the rain, ",
            }},
            "transition": {"before": "rain", "after": "frog", "time": "experience"},
            "short_focus": ["seen"],
            "cue": {"id": "rain", "source_fact": "seen", "text": "It rained.",
                    "match": ["rain"], "next": ["seen"], "recalled": "the patio was wet"},
        }

    def test_unannotated_arms_match_control(self):
        before = deepcopy(self.base)
        control = first_request(self.base, "current", {})
        for arm in ("a", "b", "c", "d"):
            self.assertEqual(first_request(self.base, arm, {}), control)
        self.assertEqual(self.base, before)

    def test_a_requires_exact_history_and_preserves_fact_identity(self):
        original = first_request(self.base, "current", self.notes)
        packet = first_request(self.base, "a", self.notes)
        self.assertEqual(packet["memory"]["seen"]["text"], "a frog appeared.")
        self.assertEqual(packet["memory"]["seen"]["status"], "stated")
        self.assertEqual(packet["moves"], original["moves"])
        self.assertEqual(packet["anchor_checks"], original["anchor_checks"])
        self.base["spoken_before"] = ["new topic"]
        self.assertEqual(first_request(self.base, "a", self.notes),
                         first_request(self.base, "current", self.notes))

    def test_b_retains_memory_and_c_projects_active_ids(self):
        self.base["memory"]["weather"] = {"text": "Rain.", "status": "stated"}
        self.base["moves"][0]["facts"].append("weather")
        b = first_request(self.base, "b", self.notes)
        c = first_request(self.base, "c", self.notes)
        self.assertEqual(b["memory"], self.base["memory"])
        self.assertEqual(b["experienced_change"], self.notes["transition"])
        self.assertEqual(set(c["memory"]), {"seen"})
        self.assertEqual(set(c["context_only"]), {"weather"})
        self.assertEqual(c["moves"][0]["facts"], ["seen"])

    def test_d_uses_actual_words_and_does_not_expose_future_fact_early(self):
        packet = first_request(self.base, "d", self.notes)
        self.assertEqual(set(packet["memory"]), {"rain"})
        self.assertIsNone(packet["scene"])
        self.assertEqual(packet["anchor_checks"], {})
        reply = {"request_id": packet["request_id"], "text": "It rained a bit.",
                 "used_facts": ["rain"]}
        next_packet = continuation(self.base, packet, reply, self.notes)
        self.assertEqual(next_packet["turn"], 2)
        self.assertEqual(next_packet["committed"][0]["text"], reply["text"])
        self.assertEqual(set(next_packet["memory"]), {"seen"})
        self.assertEqual(next_packet["recalled_context"], "the patio was wet")
        self.assertIsNone(continuation(self.base, packet, {**reply, "text": "A bit."}, self.notes))
        with self.assertRaises(ValueError):
            validate_turn({**packet, "task": "tampered"}, reply)
        with self.assertRaises(ValueError):
            continuation(self.base, packet, {**reply, "used_facts": ["seen"]}, self.notes)
