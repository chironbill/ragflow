"""Assertions tied to published case facts and real transport calls."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from engine import audit, candidates, collect, decide, fingerprint, index, ROOT, shortlist

def local():
    s=index()
    for name,item in s["assets"].items():
        assert hashlib.sha256((ROOT/"data"/"raw"/name).read_bytes()).hexdigest()==item["sha256"],name
    case=decide(collect("25E051"))
    assert case["filed_population"]==613 and case["difference_from_previous"]==6
    assert case["differing_populations"]==[579,607]
    assert decide(collect("25E051","2025-09-04"))["filed_population"]==607
    assert decide(collect("24V935","2024-12-20"))["filed_population"]==694304
    assert decide(collect("24V935"))["filed_population"]==696281
    assert decide(collect("24V935","2024-12-01"))["status"]=="证据不足"
    assert decide(collect("22V999"))["status"]=="证据不足"
    assert shortlist("NTE028A")[0]["campaign"]=="25E051"
    assert len(candidates(s))==2
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/"audit.db"
        before=collect("25E051",state=path)
        audit("25E051","571.110","verification",True,path)
        after=collect("25E051",state=path)
        assert after["standards"][0]["review"]["accepted"]
        assert fingerprint(before)!=fingerprint(after)
        audit("25E051","571.110","verification",False,path)
        assert not collect("25E051",state=path)["standards"][0]["review"]["accepted"]
    print("LOCAL EVIDENCE PASS",len(s["assets"]),len(s["edges"]))

async def mcp(url):
    evidence=ROOT/"evidence"
    evidence.mkdir(exist_ok=True)
    async with streamablehttp_client(url) as (r,w,_):
        async with ClientSession(r,w) as c:
            initialize=await c.initialize()
            tools=await c.list_tools()
            assert {tool.name for tool in tools.tools}=={"search_recall","fetch_evidence","compare_filings","propose_alignment"}
            async def invoke(name, args):
                result=await c.call_tool(name,args)
                assert not result.isError,result
                return [json.loads(p.text) for p in result.content]
            hits=await invoke("search_recall",{"query":"NTE028A"})
            first=(await invoke("fetch_evidence",{"campaign":"25E051"}))[0]
            result=(await invoke("compare_filings",{"campaign":"25E051","receipt":first["receipt"]}))[0]
            stale=(await invoke("compare_filings",{"campaign":"25E051","receipt":"wrong"}))[0]
            align=await invoke("propose_alignment",{})
            assert result["filed_population"]==613 and stale["status"]=="请重新检索"
            assert hits[0]["unique_campaign"]=="25E051" and len(align[0]["candidates"])==2
            (evidence/"mcp-http.json").write_text(json.dumps(dict(
                protocol=initialize.protocolVersion,tools=[tool.name for tool in tools.tools],
                hits=hits,fetch=first,result=result,stale=stale,alignment=align
            ),ensure_ascii=False,indent=2),encoding="utf8")
            print("LIVE MCP PASS",initialize.protocolVersion)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--mcp")
    args=p.parse_args()
    local()
    if args.mcp:
        asyncio.run(mcp(args.mcp))
