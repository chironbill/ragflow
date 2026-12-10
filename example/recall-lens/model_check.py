"""Check a real OpenAI-compatible model, an actual MCP call and a grounded answer."""
from pathlib import Path
import argparse
import asyncio
import json
from openai import AsyncOpenAI
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from engine import ROOT

async def check(base,mcp):
    client=AsyncOpenAI(base_url=base,api_key="local-dev",timeout=180)
    model=(await client.models.list()).data[0].id
    async with streamablehttp_client(mcp) as (r,w,_):
        async with ClientSession(r,w) as session:
            await session.initialize()
            fetch=await session.call_tool("fetch_evidence",{"campaign":"25E051"})
            frame=json.loads(fetch.content[0].text)
            compare=await session.call_tool("compare_filings",{"campaign":"25E051","receipt":frame["receipt"]})
            result=json.loads(compare.content[0].text)
    facts={"latest_report":result["filed_population"],"last_report":frame["history"][-2]["population"],"api":frame["api"][0]["population"],
           "difference":result["difference_from_previous"]}
    answer=await client.chat.completions.create(model=model,temperature=0,max_tokens=280,
        messages=[{"role":"system","content":"Answer in Chinese in two short sentences. Repeat the numbers exactly. /no_think"},
                  {"role":"user","content":f"Summarize these verified NHTSA facts. Cite 25E051. {facts} /no_think"}])
    message=answer.choices[0].message.content or ""
    assert "613" in message and "607" in message and "579" in message, message
    specs=[{"type":"function","function":{"name":"search_recall","description":"Find recall by query",
            "parameters":{"type":"object","properties":{"query":{"type":"string"}},"required":["query"]}}}]
    response=await client.chat.completions.create(model=model,temperature=0,max_tokens=160,
        messages=[{"role":"user","content":"Call search_recall with query '25E051'. /no_think"}],
        tools=specs,tool_choice={"type":"function","function":{"name":"search_recall"}})
    calls=response.choices[0].message.tool_calls or []
    assert calls and calls[0].function.name=="search_recall", response
    assert "25E051" in calls[0].function.arguments,calls[0]
    async with streamablehttp_client(mcp) as (r,w,_):
        async with ClientSession(r,w) as session:
            await session.initialize()
            hit=await session.call_tool(calls[0].function.name,json.loads(calls[0].function.arguments))
            assert not hit.isError and json.loads(hit.content[0].text)["unique_campaign"]=="25E051"
    report=dict(model=model,endpoint=base,answer=message,facts=facts,
                tool_calls=[c.model_dump() for c in calls],search_result=json.loads(hit.content[0].text),
                scope="local model and MCP integration")
    (ROOT/"evidence").mkdir(exist_ok=True)
    (ROOT/"evidence/model-check.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("LOCAL MODEL PASS",model)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--base",default="http://127.0.0.1:8099/v1")
    parser.add_argument("--mcp",default="http://127.0.0.1:8776/mcp")
    opt=parser.parse_args()
    asyncio.run(check(opt.base,opt.mcp))
