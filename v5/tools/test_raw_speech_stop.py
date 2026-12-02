import unittest

from v5.spoken_harness.raw_speech_stop import first_sentence_with


class RawSpeechStopTest(unittest.TestCase):
    def test_stops_at_a_sentence_without_consuming_later_tokens(self):
        pieces = ["Hey。", "thick", " paw。\n", "new fact。"]
        decoded = []

        def decode(ids):
            decoded.append(len(ids))
            return "".join(ids)

        self.assertEqual(first_sentence_with(pieces, decode, "thick"), (pieces[:3], True))
        self.assertEqual(decoded, [1, 2, 3])

    def test_reports_unfinished_or_missing_phrase(self):
        for pieces in (["start。", " target"], ["start。", " done！"]):
            self.assertEqual(first_sentence_with(pieces, "".join, "target"), (pieces, False))
