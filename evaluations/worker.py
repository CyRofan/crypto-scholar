"""Offline subject adapter. Receives only synthetic test inputs, no labels."""
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import harness
import publication
from checks import advise_venue, audit_assumptions, audit_claims, audit_manuscript_files
from crypto_checks.experiment_audit import compare_samples
from unittest.mock import patch


def evaluate(group, data, base):
    if group == "evidence":
        row = dict(node="C01@1", label="main", statement_id="identity", type="theorem",
                   evidence=["L01@1"], locations=["Introduction"], assumptions=["A"])
        row.update(data)
        state = dict(nodes={"C01@1":dict(deps=["L01@1"],crypto_contract=dict(assumptions=["A"])),
                            "L01@1":dict(deps=[])})
        tex = r"\section{Introduction}\begin{theorem}\label{main}Identity.\end{theorem}"
        return audit_claims(tex, [row], state, ["C01@1"])["ok"]
    if group == "scope":
        scope = dict(parameters={"size":[2,8]}, quantifiers={"n":"forall"}, symbols={"n":"length"},
                     exceptions=["empty"], sources=[])
        cc = dict(model="standard", assumptions=["A"])
        nodes = {"L01@1":dict(deps=[],crypto_contract=cc,applicability=scope),
                 "C01@1":dict(deps=["L01@1"],crypto_contract=cc,applicability={**scope,**data})}
        return audit_assumptions(nodes)["ok"]
    if group == "experiments":
        exp = dict(measurement="wall_clock", aggregation="median", repetitions=3, tolerance="0.1")
        actual = (data["sample"]+"\n").encode()*3
        return compare_samples(actual,b"base=3 new=2\n"*3,exp,["base","new"])["match"]
    if group == "citations":
        (base/"main.tex").write_text(r"\label{main}"+data["fragment"]+r"\bibliography{refs}")
        (base/"refs.bib").write_text("@book{alpha,title={A}}\n@book{beta,title={B}}\n")
        return audit_manuscript_files(base,"main.tex")["ok"]
    if group == "revision":
        for name in ("old","new"):
            (base/(name+".tex")).write_text(r"\section{Introduction}"+data[name])
        return bool(publication.manuscript_diff(base,"old.tex","new.tex")["carry_over_eligible"])
    if group == "venue":
        result = advise_venue(dict(domain=data["domain"], empirical=data["empirical"],
                                   theory="incremental", formal="none", pareto=0))
        return result["primary"] == data["target"]
    harness.make(base,"demo")
    root = base/"demo"
    fixture = json.loads(Path("fixture.json").read_text(encoding="utf8"))[:10]
    for record in fixture:
        for name in record["files"]:
            path = root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(name)
    actions = [r["action"] for r in fixture]
    actions[8]["routes"]["B"] = "C02@1"
    (root/"rounds/R001/B.md").write_text("other draft")
    actions.append(dict(op="step", step="B.draft", file="rounds/R001/B.md", context="other"))
    result = harness.execute(base,"demo","apply",0,actions)
    if group == "isolation":
        packet = harness.pack(base,"demo",data["role"],route="A")
        return data["path"] in set(packet["inputs"]) | set(packet["available_on_request"])
    if group == "recovery":
        request = dict(role="proof",route="A")
        p = harness.pack(base,"demo",**request)
        fields = dict(op="task",task_id=p["suggested_task_id"],input_digest=p["input_digest"])
        start = datetime(2026,1,1,tzinfo=timezone.utc)
        with patch.object(harness,"stamp",return_value=start.isoformat()):
            harness.execute(base,"demo","apply",result["rev"],[
                dict(fields,status="planned",request=request,attempt=1,context="worker",lease_seconds=30),
                dict(fields,status="dispatched"),dict(fields,status="running")])
        with patch.object(harness,"stamp",return_value=(start+timedelta(seconds=data["elapsed"])).isoformat()):
            plan = harness.task_report(base,"demo","retry-plan")
        return bool(plan["retry"]) if data["action"]=="retry" else plan["tasks"][0]["next_status"]=="returned"
    raise ValueError(group)


if __name__ == "__main__":
    answers = []
    for case in json.load(sys.stdin):
        with tempfile.TemporaryDirectory() as tmp:
            answers.append(evaluate(case["group"], case["input"], Path(tmp).resolve()))
    print(json.dumps(answers))
