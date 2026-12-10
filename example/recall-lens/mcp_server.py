"""Serve the public-source retrieval and assessment tools to Nexent."""
import argparse
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from engine import candidates, cited_summary, collect, decide, fingerprint, index, shortlist

def search_recall(query: str) -> dict:
    """Resolve a campaign number or part/model name against the archived documents."""
    matches=shortlist(query)
    return {"matches":matches,"unique_campaign":matches[0]["campaign"] if len(matches)==1 else ""}

def fetch_evidence(campaign: str, as_of: str = "") -> dict:
    """Retrieve versioned evidence for a campaign, optionally on or before YYYY-MM-DD."""
    case=collect(campaign,as_of)
    return {"receipt":fingerprint(case),**case}

def compare_filings(campaign: str, receipt: str, as_of: str = "") -> dict:
    """Compare a fetched evidence snapshot. Pass the unmodified receipt and date."""
    case=collect(campaign,as_of)
    if fingerprint(case)!=receipt:
        return {"status":"请重新检索","reason":"回执与当前召回、截止日或审核状态不一致"}
    decision = decide(case)
    return {**decision, "summary": cited_summary(decision)}

def propose_alignment() -> dict:
    """Return campaign-to-regulation candidates for a human reviewer."""
    return {"candidates":candidates(index())}

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8776)
    parser.add_argument("--allowed-host",action="append",default=[])
    args=parser.parse_args()
    app=FastMCP("recall-lens",host=args.host,port=args.port,stateless_http=True,json_response=True,
                transport_security=TransportSecuritySettings(allowed_hosts=[
                    "127.0.0.1:*","localhost:*","host.docker.internal:*","recall-lens:*",*args.allowed_host]))
    for fn in (search_recall,fetch_evidence,compare_filings,propose_alignment):
        app.tool()(fn)
    app.run(transport="streamable-http")
