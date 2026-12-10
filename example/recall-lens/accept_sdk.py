"""Test Nexent observer events and complete answers against the archived sources."""
import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from engine import ROOT, cited_summary, collect, decide, fingerprint, index, candidates
from nexent_runner import run


CASES=[
    ("versions","请核对25E051的各版数量、差值和出处。","25E051","","",["fetch_evidence","compare_filings"]),
    ("cutoff","截至2024-12-20，24V935的申报数量是多少？","24V935","2024-12-20","",["fetch_evidence","compare_filings"]),
    ("alignment","请核对零件NTE028A的申报数量和引用的法规。","25E051","","alignment",["search_recall","fetch_evidence","compare_filings","propose_alignment"]),
    ("missing","请查询没有对应记录的零件XYZ999999。","","","missing",["search_recall"]),
]


async def main(args):
    folder=Path(args.out)
    folder.mkdir(parents=True,exist_ok=True)
    passed=[]
    for label,query,cid,as_of,kind,expected_tools in CASES:
        path=folder/(label+".jsonl")
        answer=await run(query,args.model_url,args.model_name,args.mcp_url,path)
        rows=[json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        calls=[r for r in rows if r.get("type")=="tool" and r.get("tool_name")]
        actual=[r["tool_name"] for r in calls]
        assert actual==expected_tools,(label,actual,expected_tools)
        if cid:
            case=collect(cid,as_of)
            payload=next(r["tool_arguments"] for r in calls if r["tool_name"]=="compare_filings")
            assert (payload["receipt"],payload["campaign"],payload["as_of"])==(fingerprint(case),cid,as_of)
            expected=cited_summary(decide(case))
            if kind=="alignment":
                expected+="\n待审核的候选条款："+"、".join(p["section"] for p in candidates(index()) if p["campaign"]==cid)
        else:
            expected="请核对编号，唯一匹配证据不足。"
        assert answer.strip()==expected,(label,answer,expected)
        passed.append(dict(case=label,question=query,tools=actual,answer=answer,trace=path.name))
        print("SDK PASS",label,actual,flush=True)
    (folder/"acceptance.json").write_text(json.dumps(dict(
        completed_utc=datetime.now(timezone.utc).isoformat(),nexent_commit="42db9eeb6d7e5606e38db5efcec76ad4c349bdbc",
        model=args.model_name,scope="official Nexent SDK agent_run with constrained local llama.cpp decoding",
        passed=len(passed),cases=passed),ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--model-url",default="http://127.0.0.1:8099/v1")
    p.add_argument("--model-name",default="qwen2.5-1.5b-q4km.gguf")
    p.add_argument("--mcp-url",default="http://127.0.0.1:8776/mcp")
    p.add_argument("--out",default=str(ROOT/"evidence/nexent"))
    asyncio.run(main(p.parse_args()))
