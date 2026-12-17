"""Exercise optional literature inputs without touching the user's project."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ReferenceInputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name).resolve()
        self.folder = self.cwd / "参考文献"
        self.folder.mkdir()
        self.scope = dict(op="scope", domain="门限签名", focus="降低通信量",
                          constraints="安全模型不变", user="参考这些文献降低通信量")
        self.cli("init", "demo")

    def cli(self, *args, data=None, code=0):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools/harness.py"), "--root", "runs", *args],
            cwd=self.cwd, input=json.dumps(data), capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        return json.loads(result.stderr if code == 2 else result.stdout)

    def test_multiple_inputs_and_replay(self):
        pdf = self.folder / "a.PDF"
        pdf.write_bytes(b"%PDF-1.4\nfixture")
        (self.folder / "b.tex").write_text("test", encoding="utf-8")
        (self.folder / "skip.exe").touch()
        (self.folder / "subfolder").mkdir()
        (self.cwd / "duplicate.pdf").write_bytes(pdf.read_bytes())
        (self.cwd / "extra.txt").write_text("extra", encoding="utf-8")
        args = ("--reference", "参考文献", "--reference", "duplicate.pdf", "--reference", "extra.txt")
        result = self.cli("apply", "demo", "--at", "0", "--plan", *args, data=self.scope)
        ids = ["S01@1", "S02@1", "S03@1"]
        self.assertEqual(result["references"], ids)
        self.assertEqual(result["rev"], 4)
        self.assertEqual(result["stage"], "discover_topics")
        self.assertEqual(result["skipped"], ["skip.exe", "subfolder"])
        self.assertEqual(self.cli("apply", "demo", "--at", "4", *args, data=self.scope)["rev"], 5)
        pdf.unlink()
        self.assertTrue(self.cli("verify", "demo")["ok"])
        pack = self.cli("pack", "demo", "--role", "scout")
        self.assertEqual(pack["scope"]["focus"], self.scope["focus"])
        self.assertEqual(set(pack["scope"]["references"]), set(ids))
        self.assertEqual(set(pack["scope"]["references"].values()), set(pack["allowed_files"]))
        self.assertNotIn(str(self.cwd), str(pack))
        self.cli("apply", "demo", "--at", "5",
                 data=dict(op="withdraw", id=ids[0], reason="勘误"))
        updated = self.cli("pack", "demo", "--role", "scout")
        self.assertEqual(updated["scope"]["withdrawn_references"], ids[:1])
        self.assertNotIn(ids[0], updated["scope"]["references"])
        self.cli("apply", "demo", "--at", "6", data=dict(self.scope, references=ids), code=2)
        self.cli("apply", "demo", "--at", "6", "--reference", "duplicate.pdf",
                 data=self.scope, code=2)
        self.cli("apply", "demo", "--at", "6", data=dict(self.scope, references=ids[1:]))
        path = self.cwd / "runs/demo" / pack["scope"]["references"][ids[1]]
        path.write_text("changed", encoding="utf-8")
        self.assertFalse(self.cli("verify", "demo", code=1)["ok"])

    def test_documented_input_and_frozen_copy(self):
        (self.cwd / "references").mkdir()
        (self.cwd / "attachments").mkdir()
        (self.cwd / "references/paper.md").write_text("test", encoding="utf-8")
        (self.cwd / "attachments/extra.pdf").write_bytes(b"%PDF-1.4\nfixture")
        (self.cwd / "scope.json").write_text(json.dumps(self.scope), encoding="utf-8")
        result = self.cli("apply", "demo", "--at", "0", "--plan", "--reference",
                          "references/", "--reference", "attachments/extra.pdf",
                          "--input", "scope.json")
        self.assertEqual(result["rev"], 3)
        self.assertEqual(result["references"], ["S01@1", "S02@1"])
        self.assertTrue(self.cli("verify", "demo")["ok"])
        self.assertEqual(self.cli("status", "demo")["scope"]["references"], result["references"])

    def test_reject_invalid_inputs_before_registration(self):
        (self.folder / "a.txt").write_text("one", encoding="utf-8")
        (self.folder / "bad.pdf").write_text("invalid", encoding="utf-8")
        (self.cwd / "link").symlink_to(self.folder, target_is_directory=True)
        (self.cwd / "empty").mkdir()
        for path in ("参考文献", "link", "link/a.txt", "../outside", "empty", "."):
            self.cli("apply", "demo", "--at", "0", "--reference", path, data=self.scope, code=2)
        for data in (dict(op="note", text="test"), dict(self.scope, references=["S01@1"]),
                     [self.scope, self.scope]):
            self.cli("apply", "demo", "--at", "0", "--reference", "参考文献/a.txt",
                     data=data, code=2)
        self.assertEqual(self.cli("verify", "demo")["rev"], 0)
        self.assertFalse(list((self.cwd / "runs/demo/sources").iterdir()))
