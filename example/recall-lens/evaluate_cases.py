"""Deterministic acceptance cases for the recall-lens engine.

Each case asserts a rule-level expectation so the submission can quote a
reproducible pass count instead of a subjective impression.
"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import ontology

from engine import audit, candidates, collect, decide, fingerprint, index, shortlist

OUT = Path(__file__).resolve().parent / "evidence" / "evaluation.json"


def run():
    results = []

    def check(name, got, want):
        ok = got == want
        results.append({"case": name, "got": got, "want": want, "pass": ok})

    d = decide(collect("25E051", ""))
    check("25E051全量_最新申报", d.get("filed_population"), 613)
    check("25E051全量_版本差值", d.get("difference_from_previous"), 6)
    check("25E051全量_状态", d["status"], "需核对不同来源的统计口径")
    check("25E051全量_口径差异", d.get("differing_populations"), [579, 607])

    d = decide(collect("25E051", "2025-09-04"))
    check("25E051截止0904_只含当日之前", d.get("filed_population"), 607)
    check("25E051截止0904_无并行来源", d["case"]["api"], [])

    check("25E051截止0902_证据不足", decide(collect("25E051", "2025-09-02"))["status"], "证据不足")

    d = decide(collect("24V935", ""))
    check("24V935全量_最新申报", d.get("filed_population"), 696281)
    check("24V935全量_版本差值", d.get("difference_from_previous"), 1977)
    check("24V935截止1220_取早期版本", decide(collect("24V935", "2024-12-20")).get("filed_population"), 694304)
    check("24V935截止1216_证据不足", decide(collect("24V935", "2024-12-16"))["status"], "证据不足")

    check("检索_编号精确命中", shortlist("25E051")[0]["campaign"], "25E051")
    check("检索_零件名命中", shortlist("NTE028A")[0]["campaign"], "25E051")
    check("检索_车型命中", shortlist("Cybertruck")[0]["campaign"], "24V935")
    check("检索_未命中不猜测", shortlist("不存在的零件"), [])

    align = {(c["campaign"], c["section"]) for c in candidates(index())}
    check("本体候选_数量", len(align), 2)
    check("本体候选_25E051", ("25E051", "571.110") in align, True)

    case = collect("25E051", "")
    good = fingerprint(case)
    check("回执_同快照稳定", fingerprint(collect("25E051", "")) == good, True)
    check("回执_换截止日失效", fingerprint(collect("25E051", "2025-09-04")) == good, False)

    with TemporaryDirectory() as temp:
        db = Path(temp)/"review.db"
        try:
            audit("25E051", "571.110", "", True, db)
            check("审核_空审核人拒绝", "未抛错", "抛出异常")
        except ValueError:
            check("审核_空审核人拒绝", "抛出异常", "抛出异常")
        db = Path(temp)/"schema.db"
        first = ontology.snapshot(db)
        prop = next(p for p in first["candidate_properties"] if p["field"] == "Model")
        check("本体归纳_真实独立原件数",prop["assets"],2)
        check("本体归纳_未审核不激活", first["active_properties"], [])
        ontology.review("Model","acceptance-test",True,db)
        check("本体演进_批准后生效",ontology.snapshot(db)["active_properties"][0]["field"],"Model")
        check("本体演进_生效字段挂到真实证据行",
              collect("25E051",state=Path(temp)/"campaign.db")["reviewed_properties"][0]["locator"],"results[0].Model")
        ontology.review("Model","acceptance-test",False,db)
        revised = ontology.snapshot(db)
        check("本体演进_撤销后失效",revised["active_properties"],[])
        check("本体演进_两次审核可追溯",len(revised["history"]),2)

    passed = sum(1 for r in results if r["pass"])
    report = {"total": len(results), "passed": passed, "cases": results}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    rep = run()
    for r in rep["cases"]:
        print(("PASS" if r["pass"] else "FAIL"), r["case"], "->", r["got"])
    print(f'\n{rep["passed"]}/{rep["total"]} passed')
    raise SystemExit(rep["total"] != rep["passed"])
