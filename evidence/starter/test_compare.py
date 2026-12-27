"""Offline integrity checks for the reviewed development replay."""
import json
import unittest

from compare import HERE, commands, portable


class Comparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((HERE / "comparison.json").read_text())
        cls.states = cls.data["states"]
        cls.reference = json.loads((HERE / "raw.json").read_text())

    def test_complete_replay(self):
        self.assertEqual(self.states.keys(), self.reference.keys())
        for phase, state in self.states.items():
            self.assertEqual({k: state[k] for k in self.reference[phase]}, self.reference[phase])
            self.assertEqual(set(state["comparisons"]), {"project", *state["files"]})
            for scope, probes in state["comparisons"].items():
                with self.subTest(phase=phase, scope=scope):
                    expected = {"dmypy", *dict(commands())}
                    if scope != "project":
                        expected.add("mypy")
                    self.assertEqual(set(probes), expected)
                    for result in probes.values():
                        self.assertEqual(set(result), {"exit", "stdout", "stderr"})
                        self.assertIn(result["exit"], (0, 1))

    def test_warm_checks(self):
        original = self.states["original"]
        self.assertEqual(set(self.data["daemons"]), {"broken", "api_broken"})
        for sessions in self.data["daemons"].values():
            self.assertEqual(sessions.keys(), original["comparisons"].keys())
            for scope, session in sessions.items():
                self.assertEqual(session["start"]["exit"], 0)
                self.assertEqual(session["stop"]["exit"], 0)
                self.assertEqual(session["prime"], original["comparisons"][scope]["dmypy"])
        for state in self.states.values():
            for scope, probes in state["comparisons"].items():
                cold = state["mypy"] if scope == "project" else probes["mypy"]
                self.assertEqual(probes["dmypy"], cold)

    def test_differences(self):
        for phase, state in self.states.items():
            project = state["comparisons"]["project"]
            sites = {
                "broken": ["tests/test_main.py:7:24"],
                "api_broken": ["src/add_number/main.py:20:26", "tests/test_main.py:7:24"],
            }.get(phase, [])
            for name in ("ty", "pyright", "basedpyright", "pyrefly-default"):
                with self.subTest(phase=phase, name=name):
                    for site in sites:
                        self.assertIn(site, project[name]["stdout"])
                    self.assertEqual(project[name]["exit"], int(bool(sites) or name == "basedpyright"))
            self.assertEqual(project["basedpyright"]["stdout"].count(" - warning:"), 8)
            self.assertIn("0 errors", project["pyrefly"]["stderr"])
            self.assertIn("preset `basic`", project["pyrefly"]["stderr"])
            test = state["comparisons"]["tests/test_main.py"]
            self.assertIn("[import-not-found]", test["mypy"]["stdout"])
            self.assertEqual(state["individual"]["tests/test_main.py"]["exit"], 3)

    def test_restores(self):
        for repair, edit in [("repaired", "broken"), ("api_repaired", "api_broken")]:
            restored = json.dumps(self.states[repair]).replace(self.data["work"] + "/" + edit,
                                                             self.data["work"] + "/broken")
            self.assertEqual(json.loads(restored), self.states["original"])

    def test_path_normalization_keeps_warnings(self):
        sample = {"work": "/tmp/a", "stderr": "warning in /tmp/a/file"}
        moved = {"work": "/tmp/b", "stderr": "warning in /tmp/b/file"}
        self.assertEqual(portable(sample), portable(moved))
        moved["stderr"] = ""
        self.assertNotEqual(portable(sample), portable(moved))


if __name__ == "__main__":
    unittest.main()
