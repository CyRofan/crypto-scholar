import unittest
import test_harness as f
import harness


class Isolation(f.Project):
    def test_copy(self):
        self.select()
        self.one_round()
        (self.root / "copy.md").write_bytes((self.root / "r1-A.draft.md").read_bytes())
        with self.assertRaises(ValueError):
            harness.pack(self.base, self.name, "lemma", target="copy.md")
        self.put("candidate.md")
        folder = self.base / "isolated"
        packet = harness.pack(
            self.base, self.name, "lemma", target="candidate.md", premises=["S01@1"], output=folder
        )
        self.assertEqual(set(packet["inputs"]), {"candidate.md", "source.md"})
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["candidate.md", "source.md"])
        exp = dict(script="run.py", input="in", output="out", seed="1", environment="py", tolerance=0)
        (self.root / "run.py").write_text("print(input())")
        for path in ("in", "out"):
            (self.root / path).write_text("42\n")
        self.commit(
            dict(
                op="register",
                id="X04@1",
                deps=[],
                file="x.md",
                raw=["out"],
                author="a",
                reproduction=f.report("b"),
                experiment=exp,
            )
        )
        args = self.base, self.name, "X04@1"
        with self.assertRaises(ValueError):
            harness.reproduce(*args, "bad")
        self.assertTrue(harness.reproduce(*args, harness.digest(self.root / "run.py"))["ok"])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite([Isolation("test_copy")])
