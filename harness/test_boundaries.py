"""Negative controls for both policy and compiler extraction."""
import shutil
import tempfile
import unittest
from pathlib import Path

from boundaries import ALLOWED, ROOT, verify, verify_policy


class BoundaryTests(unittest.TestCase):
    def test_unused_cycle(self):
        with self.assertRaisesRegex(ValueError, "cyclic"):
            verify_policy(ALLOWED | {"diagnostics": {"model"}})

    def test_indirect_feature_dependency(self):
        with self.assertRaisesRegex(ValueError, "statements -> expressions -> bindings"):
            verify_policy({"statements": ALLOWED["statements"], **ALLOWED, "expressions": {"bindings"}})


class CompilerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.checker = shutil.copytree(ROOT / "checker", Path(temp.name) / "checker")

    def reject(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            verify(self.checker, ROOT / ".tools" / "blood")

    def test_unknown_source(self):
        (self.checker / "extra.blood").write_text("namespace checker\n")
        self.reject("extra.blood")

    def test_moved_api(self):
        support = self.checker / "support.blood"
        main = self.checker / "main.blood"
        header, helper = support.read_text().split("fn require")
        support.write_text(header)
        main.write_text(main.read_text() + "\nfn require" + helper)
        self.reject("require must be defined in support")

    def test_resolved_references(self):
        path = self.checker / "declarations.blood"
        with path.open("a") as out:
            out.write("""
struct Reverse { project: Project }
fn probe(l: Line, m: Module) -> bool {
    stdlib_module(l.peek()) && letter(65) && m.external("x", "y").is_empty()
}
""")
        with self.assertRaises(ValueError) as caught:
            verify(self.checker, ROOT / ".tools" / "blood")
        for expected in ("Project (forbidden direction)", "stdlib_module (forbidden direction)",
                         "Module.external (forbidden direction)", "letter (not in file API)"):
            self.assertIn(expected, str(caught.exception))


if __name__ == "__main__":
    unittest.main()
