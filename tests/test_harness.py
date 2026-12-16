"""Offline protocol regression tests. Synthetic evidence never enters runs/."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import harness
from checks import FINAL, LAYERS, REFEREES, bound, novelty, rank


def findings():
    return {
        "scope": "两路检索与版本复查后，剩余贡献为较弱假设下的新界",
        "paths": [
            {
                "kind": "transform",
                "source": "S01@1",
                "locator": "v2 定理 3",
                "mapping": "原定理需要比候选更强的前提",
                "result": "blocked",
                "gap": "未保证输入满足完美正确性",
            }
        ],
    }


def topic(key="T01@1", **kwargs):
    item = {
        "id": key,
        "title": "虚构候选",
        "scores": [4, 4, 3, 5, 3, 4],
        "novelty": "clear",
        "risk": False,
        "test": "代入",
        "stop": "已覆盖",
        "file": "topic.md",
    }
    if kwargs.get("novelty", "clear") == "clear":
        item.update(findings())
    return {**item, **kwargs}


def report(label):
    return {"context": label, "file": label + ".md", "independent": True}


def audit():
    return {
        **findings(),
        "claim": "C01@1",
        "decision": "clear",
        "file": "audit.md",
        "sources": ["S01@1"],
        "layers": {k: "合成案例 " + k for k in LAYERS},
    }


def step(label, rid=1):
    who = f"r{rid}-{label}"
    a = {"op": "step", "step": label, "context": who, "file": who + ".md"}
    if not label.endswith(".draft"):
        a.update({"independent": True, "pass": True})
    return a


class Checks(unittest.TestCase):
    def test_scores_v10(self):
        items = rank(
            [
                topic(),
                topic("T02@1", scores=[5] * 6, novelty="covered"),
                topic(
                    "T03@1",
                    scores=[3, 5, 2, 3, 3, 2],
                    risk=True,
                    novelty="unknown",
                    doubt="未知条件",
                ),
                topic("T04@1", scores=[4, 2, 5, 5, 4, 5]),
            ]
        )
        self.assertEqual(
            [(t["id"], t["score"]) for t in items if not t["excluded"]],
            [("T01@1", 77), ("T03@1", 62)],
        )
        self.assertEqual(
            sum(not t["excluded"] for t in rank([topic(f"T{i}@1", risk=i > 5) for i in range(9)])),
            4,
        )
        with self.assertRaises(ValueError):
            rank([topic(scores=[True] * 6)])

    def test_bound_v03(self):
        data = {
            "chain": [
                {"from": "a", "to": "b", "scale": 3, "terms": {"e": 1}},
                {"from": "b", "to": "c", "scale": 1, "terms": {"d": 1}},
            ],
            "goal": {"c": 3, "e": 1},
        }
        self.assertEqual(bound(data)["deficit"], {"d": "3"})
        data["goal"]["d"] = 3
        self.assertTrue(bound(data)["implied_by_coefficients"])
        data["chain"][1]["scale"] = "1/9"
        self.assertEqual(bound(data)["derived"]["c"], "1/3")
        data["chain"][1]["from"] = "b(t+1)"
        with self.assertRaises(ValueError):
            bound(data)

    def test_novelty(self):
        for value in ("unknown", "covered", "partial", "clear"):
            data = dict(audit(), decision=value)
            path = data["paths"][0]
            if value == "covered":
                path.update(result="full")
                del path["gap"]
            elif value == "partial":
                path.update(result="part")
            self.assertEqual(novelty(data)["eligible"], value == "clear")
        with self.assertRaises(ValueError):
            novelty(dict(audit(), layers={}))

    def test_path_decisions(self):
        old = audit()
        del old["paths"]
        self.assertFalse(novelty(old)["eligible"])
        self.assertTrue(novelty(old, replay=True)["eligible"])
        for result in ("full", "open", "part"):
            data = audit()
            path = data["paths"][0]
            path["result"] = result
            if result == "full":
                del path["gap"]
            with self.assertRaises(ValueError):
                novelty(data)
            with self.assertRaises(ValueError):
                rank([topic(paths=[path])])
        with self.assertRaises(ValueError):
            novelty(dict(audit(), sources=["S02@1"]))
        with self.assertRaises(ValueError):
            novelty(dict(audit(), paths=[]))
        with self.assertRaises(ValueError):
            novelty(dict(audit(), decision="covered"))
        old = topic()
        del old["scope"]
        with self.assertRaises(ValueError):
            rank([old], for_offer=True)

    def test_missing_tail_term(self):
        data = dict(audit(), decision="covered")
        path = data["paths"][0]
        del path["gap"]
        path.update(
            result="full",
            kind="specialization",
            bound={
                "chain": [{"from": "a", "to": "b", "scale": 1, "terms": {"delta": 1, "eps_m": 14}}],
                "goal": {"b": 1, "eps_m": 14},
            },
        )
        with self.assertRaisesRegex(ValueError, "delta"):
            novelty(data)
        path["bound"]["goal"]["delta"] = 1
        self.assertFalse(novelty(data)["eligible"])


class Project(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.name = "演练"
        self.root = self.base / self.name
        self.rev = harness.make(self.base, self.name)["rev"]

    def read(self, mode="status"):
        return harness.execute(self.base, self.name, mode)

    def put(self, path):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        if not file.exists():
            file.write_text(("%PDF-1.4\n" if path.endswith(".pdf") else "") + "合成 " + path)

    def commit(self, *actions):
        def prepare(obj):
            if isinstance(obj, list):
                for item in obj:
                    prepare(item)
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in ("file", "source", "pdf"):
                        self.put(v)
                    elif k == "raw":
                        for path in v:
                            self.put(path)
                    else:
                        prepare(v)

        prepare(list(actions))
        result = harness.execute(self.base, self.name, "apply", self.rev, list(actions))
        self.rev = result["rev"]
        return result

    def reject(self, *actions):
        before = (self.root / harness.JOURNAL).read_bytes()
        with self.assertRaises(ValueError):
            self.commit(*actions)
        self.assertEqual((self.root / harness.JOURNAL).read_bytes(), before)

    def select(self):
        self.commit({"op": "offer", "topics": [topic()]})
        self.commit(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "选择 T01",
                "commitment": "紧致性",
                "target": "模拟目标",
            }
        )

    def one_round(self, rid=1, progress=True, passed=True):
        actions = [{"op": "begin", "routes": {"A": f"C0{rid}@1"}}]
        if rid > 2:
            actions[0].update(diagnosis="同一障碍", test="新测试")
        actions += [step(label, rid) for label in ("A.draft", "A.proof", "A.adversary", "cross")]
        actions[-1]["pass"] = passed
        actions.append({"op": "close", "file": f"summary{rid}.md", "progress": progress})
        return self.commit(*actions)

    def claim(self):
        return {
            "op": "register",
            "id": "C01@1",
            "file": "r1-A.draft.md",
            "deps": ["L03@2"],
            "round": "R001",
            "route": "A",
            "novelty": audit(),
            "performance": False,
        }

    def sources(self):
        self.commit(
            {
                "op": "register",
                "id": "S01@1",
                "deps": [],
                "file": "source.md",
                "location": "定理 1",
            },
            {
                "op": "register",
                "id": "L03@2",
                "deps": ["S01@1"],
                "file": "lemma.md",
                "author": "first",
                "verification": report("second"),
            },
        )

    def writing(self):
        self.select()
        self.one_round()
        self.sources()
        self.commit(
            self.claim(), {"op": "write", "claims": ["C01@1"], "file": "cfp.md", "target": "模拟"}
        )

    def manuscript(self, version):
        self.commit(
            {
                "op": "manuscript",
                "id": f"M01@{version}",
                "author": "writer",
                "pdf": f"v{version}.pdf",
                "source": f"v{version}.tex",
            }
        )

    def test_selection_and_atomicity(self):
        self.reject({"op": "begin", "routes": {"A": "C01@1"}})
        self.reject(
            {"op": "offer", "topics": [topic()]},
            {
                "op": "select",
                "topic": "T02@1",
                "user": "未推荐",
                "commitment": "目标",
                "target": "临时",
            },
        )
        self.select()
        self.reject({"op": "begin", "routes": {"A": "C01@1", "B": "C02@1", "C": "C03@1"}})
        self.reject({"op": "new-batch", "user": "继续"})
        self.reject({"op": "begin", "routes": {"A": "C01@1"}}, step("A.proof"))

    def test_legacy_offer_replays_but_cannot_be_reselected(self):
        item = topic()
        del item["scope"], item["paths"]
        action = {"op": "offer", "topics": [item]}
        self.reject(action)
        file = self.root / harness.JOURNAL
        log = json.loads(file.read_text())
        event = {
            "rev": 1,
            "action": action,
            "files": {"topic.md": harness.evidence(self.root, "topic.md")},
            "prev": log["tip"],
            "time": harness.stamp(),
        }
        log.update(events=[event], tip=harness.checksum(event))
        file.write_text(harness.encode(log))
        self.rev = 1
        harness.execute(self.base, self.name, "sync", at=1)
        result = self.read("verify")
        self.assertTrue(result["ok"])
        self.assertEqual(result["legacy_coverage"], ["T01@1"])
        self.reject(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "选旧题",
                "commitment": "目标",
                "target": "期刊",
            }
        )
        self.commit({"op": "offer", "topics": [topic("T01@2", file="new.md")]})
        self.assertNotIn("legacy_coverage", self.read())

    def test_frozen_offer_and_rank_round_trip(self):
        items = rank([topic(), topic("T02@1", novelty="covered", file="covered.md")])
        for item in items:
            item.update(score=99, excluded="")
        self.commit({"op": "offer", "topics": items})
        topics = self.read()["state"]["topics"]
        self.assertEqual(topics[0]["score"], 77)
        self.assertTrue(topics[1]["excluded"])
        self.commit({"op": "offer", "topics": [topic()]})
        changed = {"title": "改题", "file": "changed.md"}
        self.reject({"op": "offer", "topics": [topic(**changed)]})
        self.commit({"op": "offer", "topics": [topic("T01@2", **changed)]})
        self.reject(
            {
                "op": "select",
                "topic": "T01@1",
                "user": "旧选题",
                "commitment": "目标",
                "target": "期刊",
            }
        )

    def test_risk_reselection_cannot_reset_doubt(self):
        offer = {"op": "offer", "topics": [topic(novelty="unknown", risk=True, doubt="未读附录")]}
        pick = {
            "op": "select",
            "topic": "T01@1",
            "user": "选原题",
            "commitment": "同题",
            "target": "模拟",
            "question": "Q01",
        }
        self.commit(offer, pick)
        self.one_round()
        self.commit({"op": "reselect", "reason": "核心疑点"}, offer, pick)
        self.assertEqual(self.read()["phase"], "暂停")
        self.reject({"op": "resume"})

    def test_recover_v06(self):
        self.select()
        for rid in (1, 2, 3):
            self.one_round(rid)
        self.commit({"op": "new-batch", "user": "继续"})
        self.one_round(4)
        self.commit(
            {"op": "issue", "id": "Q01", "detail": "缺原文"},
            {"op": "begin", "routes": {"A": "C05@1", "B": "C06@1"}},
            step("A.draft", 5),
            step("A.proof", 5),
            step("B.draft", 5),
            {"op": "note", "text": "保留 L03。D02 已排除"},
            {"op": "pause", "reason": "换端"},
        )
        self.assertEqual(self.read()["remaining"], 1)
        self.commit({"op": "resume"})
        self.reject(step("A.proof", 5))
        self.assertIn("B.proof", self.read()["next"])
        self.commit(
            step("B.proof", 5),
            step("A.adversary", 5),
            step("B.adversary", 5),
            step("cross", 5),
            {"op": "close", "progress": True, "file": "report5.md"},
        )
        self.assertEqual(self.read()["phase"], "暂停")
        self.reject({"op": "resume"})
        self.reject({"op": "begin", "routes": {"A": "C07@1"}})
        self.commit({"op": "resolve", "id": "Q01", "file": "answer.md"}, {"op": "resume"})
        self.assertEqual(self.read()["remaining"], 1)
        self.assertEqual(self.read()["total"], 5)
        self.assertEqual(self.read()["state"]["questions"]["Q01"]["round"], "R005")

    def test_three_rounds_and_stall(self):
        self.select()
        self.one_round(1, False)
        self.one_round(2, False)
        self.reject({"op": "begin", "routes": {"A": "C03@1"}})
        self.one_round(3)
        self.reject({"op": "begin", "routes": {"A": "C04@1"}})
        self.commit({"op": "new-batch", "user": "继续"})
        self.assertEqual(self.read()["remaining"], 3)

    def test_rejected_cross_or_abort(self):
        self.select()
        self.sources()
        self.one_round(passed=False)
        self.reject(self.claim())
        self.commit(
            {"op": "begin", "routes": {"A": "C02@1"}},
            {"op": "abort", "reason": "路线无效", "file": "abort.md"},
        )
        self.reject(dict(self.claim(), round="R002"))
        self.assertEqual(self.read()["remaining"], 1)

    def test_claim_gates(self):
        self.select()
        self.sources()
        self.one_round()
        self.reject(dict(self.claim(), novelty=dict(audit(), decision="unknown")))
        self.reject(dict(self.claim(), novelty=dict(audit(), claim="C02@1")))
        self.reject(dict(self.claim(), performance=True))
        self.reject(dict(self.claim(), file="another.md"))
        self.reject(dict(self.claim(), deps=["L03@1"]))
        self.commit(
            {
                "op": "register",
                "id": "X01@1",
                "deps": [],
                "author": "experimenter",
                "file": "measurement.md",
                "reproduction": report("rerun"),
                "raw": ["raw.csv"],
            }
        )
        self.commit(dict(self.claim(), performance=True, deps=["X01@1"]))

    def test_review_and_withdraw_v07_v08(self):
        self.writing()
        self.manuscript(1)
        finish = {
            "op": "finish",
            "id": "M01@1",
            "checks": dict.fromkeys(FINAL, True),
            "report": report("audit-context"),
        }
        self.reject(finish)
        for role in REFEREES:
            rev = {
                "op": "review",
                "role": role,
                "id": "M01@1",
                "cleared": True,
                "report": report(role),
            }
            self.reject(dict(rev, report=report("writer")))
            if role != REFEREES[0]:
                self.reject(dict(rev, report=report(REFEREES[0])))
            self.commit(rev)
        self.reject(dict(finish, checks=dict(finish["checks"], disclosure=False)))
        self.commit(finish)
        self.assertEqual(self.read()["phase"], "待作者审核")
        self.commit({"op": "withdraw", "id": "S01@1", "reason": "勘误"})
        result = self.read()
        self.assertEqual(result["phase"], "研究")
        nodes = result["state"]["nodes"]
        for key in ("S01@1", "L03@2", "C01@1", "M01@1"):
            self.assertIn("withdrawn", nodes[key])
        self.reject({"op": "write", "claims": ["C01@1"], "file": "cfp.md", "target": "模拟"})

    def test_revisions(self):
        self.writing()
        for version in (1, 2):
            self.manuscript(version)
            revision = {
                "op": "review",
                "id": f"M01@{version}",
                "role": "fit",
                "report": report("fit"),
                "cleared": False,
            }
            if version == 1:
                self.commit(revision)
            else:
                self.reject(revision)
            self.commit({"op": "revise", "reason": "措辞"})
        self.manuscript(3)
        self.reject({"op": "revise", "reason": "又改"})
        self.reject(
            {"op": "review", "role": "fit", "id": "M01@1", "cleared": True, "report": report("fit")}
        )

    def test_corruption_sync_and_hash(self):
        self.select()
        view = self.root / harness.VIEW
        view.write_text("用户笔记")
        self.assertFalse(self.read("verify")["ok"])
        self.reject({"op": "note", "text": "新交接"})
        harness.execute(self.base, self.name, "sync", at=self.rev)
        self.assertEqual(next(self.root.glob("STATE-backup-*")).read_text(), "用户笔记")
        self.assertTrue(self.read("verify")["ok"])
        (self.root / "topic.md").write_text("意外变更")
        self.assertFalse(self.read("verify")["ok"])
        self.reject({"op": "note", "text": "错误推进"})
        file = self.root / harness.JOURNAL
        journal = json.loads(file.read_text())
        journal["events"][-1]["action"]["user"] = "意外更改"
        file.write_text(json.dumps(journal))
        with self.assertRaises(ValueError):
            self.read()

    def test_paths_and_conflicts(self):
        with self.assertRaises(FileExistsError):
            harness.make(self.base, self.name)
        with self.assertRaises(ValueError):
            harness.make(self.base, "../oops")
        (self.root / "topic.md").symlink_to(self.root / "STATE.md")
        self.reject({"op": "offer", "topics": [topic()]})
        with self.assertRaises(ValueError):
            harness.execute(self.base, self.name, "apply", 99, [{"op": "note", "text": "旧"}])
        with self.assertRaises(ValueError):
            harness.evidence(self.root, "../external")
        self.assertEqual(self.read()["rev"], 0)

    def test_command_line(self):
        def run(*args, data=""):
            return subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(ROOT / "tools/harness.py"),
                    "--root",
                    str(self.base),
                    *args,
                ],
                input=data,
                check=False,
                text=True,
                capture_output=True,
            )

        self.assertEqual(json.loads(run("list").stdout)["projects"], [self.name])
        self.assertEqual(
            run("apply", self.name, "--at", "0", data='{"op":"pause","op":"end"}').returncode, 2
        )
        self.assertEqual(
            run("apply", self.name, "--at", "0", data='{"op":"note","text":"进度"}').returncode, 0
        )
        self.assertEqual(json.loads(run("verify", self.name).stdout)["rev"], 1)

    def test_two_writers_and_read_only_checks(self):
        cmd = [
            sys.executable,
            "-B",
            str(ROOT / "tools/harness.py"),
            "--root",
            str(self.base),
            "apply",
            self.name,
            "--at",
            "0",
        ]
        workers = [
            subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        for i, worker in enumerate(workers):
            worker.stdin.write(json.dumps({"op": "note", "text": str(i)}))
            worker.stdin.close()
            worker.stdin = None
        outputs = [worker.communicate(timeout=20) for worker in workers]
        self.assertEqual(sorted(worker.returncode for worker in workers), [0, 2], outputs)

        def snapshot():
            return {
                p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.iterdir()
                if p.is_file()
            }

        before = snapshot()
        self.assertEqual(self.read()["rev"], 1)
        self.assertTrue(self.read("verify")["ok"])
        self.assertEqual(before, snapshot())


if __name__ == "__main__":
    unittest.main()
