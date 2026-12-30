"""Check live pilot results without rewriting the historical score."""

import json
import unittest

from common import ROOT
from score import score


class Pilot(unittest.TestCase):
    def test_live_results(self):
        baseline = json.loads((ROOT.parent / "score.json").read_text())
        live = score(ROOT.parent / "check", "3778c234")
        gains = {"testAssignmentInvariantNoteForList", "testPartialTypeComments",
                 "testEmptyYieldInAnyTypedFunction", "testMethodSignatureAsComment"}
        self.assertEqual(live.pop("exact"), baseline.pop("exact") + len(gains))
        current, original = live.pop("cases"), baseline.pop("cases")
        self.assertEqual(live, baseline)  # Includes every control and the gate.
        for old, new in zip(original, current, strict=True):
            name = old["name"]
            with self.subTest(name=name):
                self.assertEqual(new["name"], name)
                if name in gains:
                    self.assertFalse(old["exact"])
                    self.assertTrue(new["exact"])  # Both frozen modes, including streams and exit.
                    gains.remove(name)
                elif name == "testWritesCacheErrors":
                    # The diagnostics match, but cache writes remain unverified.
                    self.assertTrue(new["fixture"]["match"])
                    self.assertTrue(new["cli"]["match"])
                    self.assertTrue(new["cache_unverified"])
                    self.assertFalse(new["exact"])
                else:
                    self.assertEqual(new, old)
        self.assertFalse(gains)


if __name__ == "__main__":
    unittest.main()
