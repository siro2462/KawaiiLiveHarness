from copy import deepcopy
import unittest

from v5.spoken_harness.experience_projection import project_input


class ExperienceProjectionTest(unittest.TestCase):
    def test_only_the_assigned_factor_changes(self):
        base = project_input({
            "task": "Tell.", "spoken_before": ["Looking up."],
            "memory": {"sight": {"text": "The sky lit up.", "status": "stated", "time": "then"}},
            "moves": [{"facts": ["sight"]}], "boundaries": ["Cause unknown."],
            "reply_format": {"text": "spoken text"}, "anchor_checks": {},
        })
        original = deepcopy(base)
        fragments = {"sight": {"perception": {"after": "bright sky", "change": "sudden"}}}
        b = project_input(base, fragments=fragments)
        c = project_input(base, task="Share what you saw.")
        d = project_input(base, fragments=fragments, task="Share what you saw.")
        self.assertEqual(project_input(base), base)
        self.assertEqual({k for k in base if base[k] != b[k]}, {"memory", "request_id"})
        self.assertEqual({k for k in base if base[k] != c[k]}, {"task", "request_id"})
        self.assertEqual(d["memory"], b["memory"])
        self.assertEqual(d["task"], c["task"])
        self.assertEqual(b["memory"]["sight"]["time"], "then")
        self.assertNotIn("text", b["memory"]["sight"])
        self.assertEqual(base, original)

    def test_projection_checks_coverage_and_values(self):
        base = {"task": "Tell.", "memory": {"sight": {"text": "The sky lit up."}}}
        for invalid in ({}, {"unrelated": {"seeing": "sky"}}, {"sight": {"seeing": []}}):
            with self.assertRaises(ValueError):
                project_input(base, fragments=invalid)
