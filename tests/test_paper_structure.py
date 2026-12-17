import unittest
import test_harness  # noqa: F401 - initializes the tools import path
from workflow import check_outline


class Structure(unittest.TestCase):
    def test_outline(self):
        v = dict(policy=dict(pages=12, sections=[], rules={"length": 1}), claims=["C"])
        p = dict(title="Introduction", claims=["C"], pages=12, required=True, rules=["length"])
        check_outline([p], v)
        for bad in (dict(title="Why?"), dict(pages=13), dict(required=False)):
            with self.assertRaises(ValueError):
                check_outline([dict(p, **bad)], v)

    def test_unknown_and_required(self):
        import tempfile
        from pathlib import Path
        from publication import structure

        policy = dict(sections=[], **{"class": "article"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / "main.tex"
            path.write_text(r"\documentclass{article}\section{Introduction}\section\unknown")
            self.assertFalse(structure(root, path.name, policy)["ok"])
            path.write_text(r"\documentclass{article}\section*{Ethics}\input{intro}")
            (root / "intro.tex").write_text(r"\section{Introduction}")
            outline = dict(sections=[dict(title="Proof", required=True)])
            self.assertTrue(structure(root, path.name, policy)["ok"])
            self.assertFalse(structure(root, path.name, policy, outline=outline)["ok"])
