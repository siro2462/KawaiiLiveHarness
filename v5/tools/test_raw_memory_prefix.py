import unittest

from v5.spoken_harness.raw_memory_prefix import with_memory


class RawMemoryPrefixTest(unittest.TestCase):
    def test_all_modes_preserve_original_speech(self):
        speech = "  そう、ね。\n"
        self.assertEqual(with_memory(speech, "raw"), speech)
        choices = (
            ("keywords", ["a", "b"], "a／b"),
            ("structured", {"point": "あ"}, '{"point":"あ"}'),
            ("memo", "a and b.", "a and b."),
        )
        for mode, data, note in choices:
            self.assertEqual(with_memory(speech, mode, data),
                             "【関連記憶】\n" + note + "\n\n【直前の発話】\n" + speech)

    def test_rejects_missing_or_mismatched_memory(self):
        for mode, data in (("raw", "extra"), ("keywords", []), ("structured", ""), ("memo", " ")):
            with self.assertRaises(ValueError):
                with_memory("prefix", mode, data)

    def test_near_memory_keeps_both_verbatim_speech_ranges(self):
        earlier, tail = "First sentence。", " Last words\n"
        speech = earlier + tail
        short = with_memory(tail, "memo", "A detail.")
        self.assertEqual(with_memory(speech, "memo", "A detail.", after=len(earlier)),
                         earlier + "\n\n" + short)
        for offset in (-1, len(speech), True):
            with self.assertRaises(ValueError):
                with_memory(speech, "memo", "A detail.", after=offset)
