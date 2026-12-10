"""Compile the bounded read-only workflow for a small llama.cpp model."""
import json
import re
from datetime import date


def action_for(question):
    normalized = question.upper()
    ids = {a+b for a,b in re.findall(r"(?<![A-Z0-9])(\d{2}[EV])-?(\d{3})(?:000)?(?!\d)",normalized)}
    dates = set(re.findall(r"\d{4}-\d{2}-\d{2}",question))
    if len(ids)>1 or len(dates)>1:
        raise ValueError("请每次指定一个召回编号和一个截止日，可分别复核。")
    cutoff = date.fromisoformat(next(iter(dates))).isoformat() if dates else ""
    lines = ["import json"]
    if ids:
        lines.append("campaign = "+repr(next(iter(ids))))
    else:
        lines.extend(["match = json.loads(search_recall(query="+repr(question)+"))",
                      "campaign = match['unique_campaign']"])
    lines.extend(["as_of = "+repr(cutoff),
                  "e = json.loads(fetch_evidence(campaign=campaign, as_of=as_of))",
                  "d = json.loads(compare_filings(campaign=campaign, receipt=e['receipt'], as_of=as_of))"])
    if any(word in question for word in ("法规","标准","条款","规范")):
        lines.extend(["links = json.loads(propose_alignment())",
                      "refs = [p['section'] for p in links['candidates'] if p['campaign'] == campaign]",
                      "summary = d['summary'] + '\\n待审核的候选条款：' + '、'.join(refs)"])
    else:
        lines.append("summary = d['summary']")
    if not ids:
        boundary=lines.index("as_of = "+repr(cutoff))
        lines=lines[:boundary]+["if campaign:"]+["    "+line for line in lines[boundary:]]+[
            "else:", "    summary = '请核对编号，唯一匹配证据不足。'"]
    lines.append("print('RL_RESULT=' + json.dumps(summary, ensure_ascii=False))")
    return "<code>\n"+"\n".join(lines)+"\n</code>"


def grammar_for(question):
    # GBNF constrains only the tool-call program. The program contains no archived facts.
    return "root ::= " + json.dumps(action_for(question),ensure_ascii=False)
