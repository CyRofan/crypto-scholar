import tempfile
import unittest
from pathlib import Path
import test_harness  # noqa: F401 - initializes the tools import path
import library


class Index(unittest.TestCase):
    def test_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "library"
            v = dict(
                aliases=["doi:10.1/abc", "eprint:2000/1"],
                version="1",
                public=True,
                url="https://example.org",
                accessed="2026-01-01",
                locations=["p1"],
                sha256="a" * 64,
                available=True,
            )
            with self.assertRaises(ValueError):
                library.index(path, dict(v, public=False))
            self.assertFalse(path.exists())
            first = library.index(path, v)
            new = dict(v, aliases=["https://doi.org/10.1/ABC"], sha256="b" * 64)
            with self.assertRaises(ValueError):
                library.index(path, new)
            second = library.index(path, dict(new, version="2"))
            self.assertEqual(first["work"], second["work"])
            self.assertEqual(second["recheck"], ["1"])

    def test_edges_cache_and_impact(self):
        import test_harness as f
        import harness

        p = f.Project()
        p.setUp()
        self.addCleanup(p.doCleanups)
        p.select()
        p.sources()
        lib = p.base / "index"
        src = p.root / "source.md"
        row = dict(
            aliases=["doi:example"],
            version="v1",
            public=True,
            url="https://example.org",
            accessed="2026-01-01",
            locations=["p3"],
            sha256=harness.digest(src),
            available=True,
        )
        library.index(lib, row)
        library.index(lib, dict(row, version="v2", sha256="b" * 64))
        library.index(lib, dict(row, aliases=["other"], citations=["doi:example"]))
        info = library.lookup(lib, "example")
        self.assertEqual(info["cited_by"], [dict(work="other", version="v1")])
        self.assertIn("L03@2", harness.library_impact(p.base, p.name, info, "v2")["affected"])
        with self.assertRaises(ValueError):
            library.cache(lib, "example", "v1", src, False)
        self.assertFalse((lib / "versions").exists())
        library.cache(lib, "example", "v1", src, True)
        self.assertEqual((lib / "versions" / row["sha256"]).read_bytes(), src.read_bytes())

    def test_public_anchors(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            item = dict(
                aliases=["doi:10.1/a"],
                public=True,
                available=True,
                accessed="2026-01-01",
                url="https://example.org",
                locations=["p3"],
                version="v1",
                sha256="a" * 64,
            )
            library.index(root, item)
            loc = dict(kind="theorem", page="3", label="Theorem 1", locator="proof")
            library.index(root, dict(item, anchors=[loc], locations=["p7"]))
            data = library.lookup(root, "10.1/a")["versions"][0]
            self.assertEqual(data["locations"], ["p3", "p7"])
            self.assertEqual(data["anchors"], [loc])
            with self.assertRaises(ValueError):
                library.index(root, dict(item, anchors=[dict(loc, kind="private")]))
