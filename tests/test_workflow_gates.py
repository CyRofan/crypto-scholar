import test_harness as fixtures
from harness import plan


class Gates(fixtures.Project):
    def test_gate(self):
        self.select()
        self.one_round()
        self.sources()
        self.commit(self.claim())
        write = dict(op="write", claims=["C01@1"], file="v.md", target="test")
        g = dict(op="subgoal", id="G01", title="proof", status="open")
        for status in ("open", "blocked"):
            self.commit(dict(g, status=status))
            self.assertFalse(plan(self.base, self.name)["research_gate"]["allowed"])
            self.reject(dict(op="note", text="rollback"), write)
        self.reject(dict(g, required=False, exclusion="x", limitation="x"))
        self.commit(
            dict(g, id="G02", status="verified", evidence="L03@2"),
            dict(g, status="superseded", replacement="G02"),
        )
        self.reject(dict(g, id="G02", status="superseded", replacement="G01"))
        self.assertTrue(plan(self.base, self.name)["research_gate"]["allowed"])


def load_tests(loader, tests, pattern):
    import unittest

    return unittest.TestSuite([Gates("test_gate")])
