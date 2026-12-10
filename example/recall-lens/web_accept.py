"""Verify a published RecallLens Agent through the official Nexent Web gateway."""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx

ROOT=Path(__file__).resolve().parent
BASELINE=ROOT/"evidence/nexent/acceptance.json"


def sse(lines):
    data=[]
    for line in lines:
        if not line:
            if data:
                raw="\n".join(data)
                if raw!="[DONE]":
                    yield json.loads(raw)
                data=[]
        elif line.startswith("data:"):
            data.append(line[5:].lstrip(" "))
    if data and data!=["[DONE]"]:
        yield json.loads("\n".join(data))


def locate_conversation(client,question):
    recent=client.get("/api/nb/v1/conversations")
    recent.raise_for_status()
    rows=recent.json().get("data") or []
    if not isinstance(rows,list):
        return None
    ordered=sorted(rows,key=lambda row:row.get("last_activity_time") or row.get("update_time") or 0,reverse=True)
    for item in ordered[:10]:
        cid=item.get("conversation_id")
        if not cid:
            continue
        detail=client.get(f"/api/nb/v1/conversations/{quote(str(cid),safe='')}")
        detail.raise_for_status()
        history=(detail.json().get("data") or {}).get("history") or []
        if any(entry.get("role")=="user" and entry.get("content")==question for entry in history):
            return str(cid)
    return None


def run_case(client, agent, fixture, path):
    request={"agent_name":agent,"query":fixture["question"],"final_answer_mode":"complete"}
    with client.stream("POST","/api/nb/v1/chat/run",json=request,
                       headers={"Accept":"text/event-stream"}) as response:
        response.raise_for_status()
        conversation_id=response.headers.get("X-Conversation-Id")
        rows=list(sse(response.iter_lines()))
    path.write_text("\n".join(json.dumps(r,ensure_ascii=False) for r in rows)+"\n",encoding="utf8")
    if any(r.get("type") in {"error","agent_error"} for r in rows):
        raise RuntimeError(f"{fixture['case']}出现工作台错误，见{path}")
    completed=[r.get("accepted_answer") or r.get("content") for r in rows
               if r.get("type")=="final_answer" and r.get("answer_phase")!="delta"]
    answer=next((value for value in reversed(completed) if isinstance(value,str) and value.strip()),"")
    tools=[r["tool_name"] for r in rows if r.get("type")=="tool" and r.get("tool_name")]
    required=fixture["tools"]
    # The platform can emit repeated calls; keep first appearances for workflow comparison.
    distinct=list(dict.fromkeys(t for t in tools if t in required))
    if distinct!=required:
        raise ValueError(f"{fixture['case']}工具次序不一致，预期{required}，实际{tools}，见{path}")
    reference=" ".join(fixture["answer"].split())
    actual=" ".join(answer.split())
    if reference!=actual:
        raise ValueError(f"{fixture['case']}完整答复和已核验原件结论不一致，见{path}")
    if not conversation_id:
        conversation_id=next((str(r["conversation_id"]) for r in rows if r.get("conversation_id")),None)
    if not conversation_id:
        conversation_id=locate_conversation(client,fixture["question"])
    return {"case":fixture["case"],"question":fixture["question"],"tools":tools,
            "trace":path.name,"answer":answer,"conversation_id":conversation_id}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base",required=True,help="Nexent Web base URL, for example http://127.0.0.1:3000")
    p.add_argument("--agent",default="recall_lens")
    p.add_argument("--knowledge",default="召回镜监管证据",help="expected visible knowledge-base name")
    p.add_argument("--out",type=Path,default=ROOT/"runs/workbench")
    options=p.parse_args()
    address=urlsplit(options.base)
    if (address.scheme!="https" and not (address.scheme=="http" and address.hostname in {"127.0.0.1","localhost","::1"})) or address.username:
        p.error("远程工作台使用HTTPS；本机可使用回环HTTP。")
    key=os.environ.get("RECALL_NEXENT_ACCESS_KEY")
    if not key:
        p.error("请在本机通过环境变量RECALL_NEXENT_ACCESS_KEY提供北向访问密钥。")
    options.out.mkdir(parents=True,exist_ok=True)
    summary=options.out/"acceptance.json"
    summary.unlink(missing_ok=True)
    fixtures=json.loads(BASELINE.read_text(encoding="utf8"))["cases"]
    agent=quote(options.agent,safe="")
    with httpx.Client(base_url=options.base,headers={"Authorization":f"Bearer {key}"},
                      timeout=httpx.Timeout(300,connect=15),follow_redirects=False) as client:
        metadata=client.get(f"/api/nb/v1/agents/{agent}")
        metadata.raise_for_status()
        kb=client.get(f"/api/nb/v1/agents/{agent}/knowledge-bases")
        kb.raise_for_status()
        if options.knowledge not in json.dumps(kb.json(),ensure_ascii=False):
            raise ValueError("工作台未返回预期的Agent知识库关联")
        passed=[]
        for fixture in fixtures:
            result=run_case(client,options.agent,fixture,options.out/(fixture["case"]+".jsonl"))
            passed.append(result)
            print("WEB PASS",fixture["case"],flush=True)
    result={"scope":"Official Nexent Web northbound gateway","checked_utc":datetime.now(timezone.utc).isoformat(),
            "agent":options.agent,"knowledge_base":options.knowledge,"passed":len(passed),"cases":passed}
    summary.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
