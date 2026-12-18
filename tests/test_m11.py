import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import harness
import storage
import test_workflow_and_harness as fixtures


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root, result = fixtures.TestWorkflowAndHarness()._bootstrap_research(self.base)
        self.rev = result["rev"]
        self.request = dict(role="summarizer", route="A")
        self.packet = harness.pack(self.base, "demo", **self.request)
        self.key = self.packet["suggested_task_id"]

    def task(self, status, **extra):
        return dict(op="task", status=status, task_id=self.key, input_digest=self.packet["input_digest"], **extra)

    def apply(self, *events):
        result = harness.execute(self.base, "demo", "apply", self.rev, list(events))
        self.rev = result["rev"]
        return result

    def cli(self, command, *args):
        with mock.patch.object(sys, "argv", ["harness", "--root", str(self.base), command, "demo", *args]):
            return harness.main()

    def start(self):
        self.apply(self.task("planned", request=self.request, attempt=1, context="worker", lease_seconds=30),
                   self.task("dispatched"), self.task("running"))

    def test_expiry(self):
        with mock.patch.object(harness, "stamp", return_value="2026-01-01T00:00:00+00:00"):
            self.start()
            with self.assertRaises(ValueError):
                self.apply(self.task("expired", reason="too early"))
            self.apply(dict(op="task_renew",task_id=self.key,input_digest=self.packet["input_digest"],lease_seconds=90))
        with mock.patch.object(harness, "stamp", return_value="2026-01-01T00:01:00+00:00"):
            self.assertFalse(self.cli("recover")["close"])
        with mock.patch.object(harness, "stamp", return_value="2026-01-01T00:01:30+00:00"):
            self.assertEqual(self.cli("plan")["resume"][self.key]["next_status"], "expired")
            self.assertFalse(self.cli("recover")["persisted"])
            with self.assertRaises(ValueError):
                self.cli("recover", "--at", str(self.rev-1))
            result = self.cli("recover","--at",str(self.rev))
            self.rev = result["rev"]
            self.assertEqual(result["closed"][0]["status"],"expired")
            self.assertEqual(result["retry"][0]["attempt"],2)
            self.assertFalse(self.cli("recover","--at",str(self.rev))["persisted"])
            self.key = result["retry"][0]["task_id"]
            self.apply(self.task("planned",request=self.request,attempt=2,context="new"))
            self.assertFalse(self.cli("retry-plan")["retry"])

    def test_stale(self):
        self.start()
        self.apply(dict(op="begin",routes={"A":"C01@1"}))
        self.assertEqual(self.cli("recover")["close"][0]["status"],"invalid")

    def test_cancel(self):
        self.start()
        self.apply(self.task("cancelled",reason="stop"))
        self.assertEqual(self.cli("tasks")["tasks"][0]["status"],"cancelled")
        self.assertFalse(self.cli("retry-plan")["retry"])
        self.assertTrue(self.cli("verify")["ok"])

    def test_receipt_survives(self):
        self.start()
        fixtures._write(self.root,"reviews/out.md","result")
        receipt = dict(context="worker", verdict="done", limitations=[], evidence_files=["reviews/out.md"], proposed_events=[])
        self.apply(self.task("returned",receipt=receipt))
        with mock.patch.object(harness,"stamp",return_value="2099-01-01T00:00:00+00:00"):
            self.assertEqual(self.cli("recover")["tasks"][0]["next_status"],"validated")
            self.assertFalse(self.cli("retry-plan")["retry"])
            self.apply(self.task("validated"))
            self.apply(self.task("committed"))
            self.assertTrue(self.cli("verify")["ok"])

    def snapshot(self):
        return {path.relative_to(self.root):path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

    def test_preview(self):
        before = self.snapshot()
        events = [dict(op="note", text="test"), dict(op="begin", routes={"A":"C01@1"})]
        out = harness.execute(self.base,"demo","apply",self.rev,events,dry_run=True,with_plan=True)
        self.assertEqual(out["validated_events"],2)
        self.assertEqual(out["rev"],self.rev)
        self.assertFalse(out["persisted"])
        self.assertEqual(before,self.snapshot())
        with self.assertRaises(ValueError) as error:
            harness.execute(self.base,"demo","apply",self.rev,events+[events[1]],dry_run=True)
        self.assertEqual(error.exception.event,3)
        self.assertEqual(before,self.snapshot())

    def test_reference_preview(self):
        import os
        harness.make(self.base,"preview")
        (self.base/"source.md").write_text("document")
        old=Path.cwd()
        try:
            os.chdir(self.base)
            result=harness.execute(self.base,"preview","apply",0,[dict(op="scope",domain="test",user="test")],
                                   references=["source.md"],dry_run=True)
        finally:
            os.chdir(old)
        self.assertEqual(result["validated_events"],2)
        self.assertFalse(list((self.base/"preview/sources").iterdir()))
        self.assertEqual(harness.execute(self.base,"preview","verify")["rev"],0)

    def test_cli_errors(self):
        import subprocess
        cmd=[sys.executable,"-B",harness.__file__,"--root",str(self.base),"apply","demo",
             "--at",str(self.rev),"--dry-run"]
        for payload, code in [('{"op":"note","text":"first"}\n\nbad','E_INPUT_JSONL'),
                              ('[{"op":"note","text":"first"},{"op":"withdraw","id":"S09@1","reason":"test"}]',
                               "E_EVIDENCE_DEPENDENCY")]:
            out=subprocess.run(cmd,input=payload.encode(),capture_output=True)
            self.assertEqual(out.returncode,2,out)
            data=json.loads(out.stderr)
            self.assertEqual(data["failed_event"],2)
            self.assertEqual(data["error"]["code"],code)
            self.assertFalse(data["persisted"])

    def test_rerun_preview(self):
        for name in ("script.py","in","out","x.md","review.md"):
            fixtures._write(self.root,name,name)
        exp=dict(script="script.py",input="in",output="out",seed="0",environment="fixture",tolerance=0)
        self.apply(dict(op="register",id="X01@1",deps=[],author="author",file="x.md",raw=["out"],
                        experiment=exp,reproduction=dict(file="review.md",context="rep",independent=True)))
        before=self.snapshot()
        with mock.patch.object(harness,"run_experiment",side_effect=AssertionError):
            out=harness.execute(self.base,"demo","apply",self.rev,[dict(op="rerun",id="X01@1")],
                                approved=[harness.digest(self.root/"script.py")],dry_run=True)
        self.assertTrue(out["deferred"][0]["approved"])
        self.assertFalse(out["complete"])
        self.assertEqual(before,self.snapshot())


    def test_superseded_and_late_receipt(self):
        self.start()
        self.apply(self.task("superseded", reason="replacement"))
        self.assertFalse(self.cli("retry-plan")["retry"])
        with self.assertRaises(ValueError):
            self.apply(self.task("returned", receipt={}))

    def test_no_expired_receipts_or_renewals(self):
        with mock.patch.object(harness,"stamp",return_value="2026-01-01T00:00:00+00:00"):
            self.start()
        with mock.patch.object(harness,"stamp",return_value="2026-01-01T00:05:00+00:00"):
            with self.assertRaises(ValueError):
                self.apply(dict(op="task_renew", task_id=self.key, input_digest=self.packet["input_digest"]))
            receipt=dict(context="worker",verdict="done",limitations=[],proposed_events=[],evidence_files=[])
            with self.assertRaisesRegex(ValueError,"过期"):
                self.apply(self.task("returned",receipt=receipt))

    def test_outline_diagnostic(self):
        from engine.state import check_outline
        sections=[dict(title="Introduction",pages=1.5,claims=["C01@1"],required=True,rules=["fallback"])]
        with self.assertRaises(ValueError) as error:
            check_outline(sections,dict(policy={}))
        self.assertEqual(error.exception.detail["code"],"E_OUTLINE_INVALID_PAGES")
        self.assertEqual(error.exception.detail["field"],"sections[0].pages")
        self.assertEqual(error.exception.detail["received"],1.5)

    def test_failed_and_retry(self):
        self.start()
        self.apply(self.task("failed",reason="interrupted"))
        retry=self.cli("retry-plan")["retry"]
        self.assertEqual(len(retry),1)
        self.assertEqual(retry[0]["attempt"],2)

    def test_rubric_consistency(self):
        import subprocess
        runner = Path(__file__).resolve().parents[1]/"evaluations/run.py"
        result = subprocess.run([sys.executable, "-B", str(runner)],capture_output=True,timeout=90)
        self.assertIn(result.returncode,(0,1),result.stderr)
        score = json.loads(result.stdout)
        self.assertEqual(score["total"],60)
        self.assertEqual(len(score["groups"]),8)
        self.assertEqual(score["false_clearance"],0)
        self.assertEqual(score["isolation_violations"],0)
        self.assertEqual(score["recovery_accuracy"],1)
        self.assertEqual(sum(g["correct"] for g in score["groups"].values()) + len(score["failed"]),60)
        self.assertEqual(score["false_alarm"]+score["false_clearance"], len(score["failed"]))
