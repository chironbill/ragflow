"""Source-linked retrieval, temporal comparison and reviewed ontology links."""
from datetime import date
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import ontology

ROOT = Path(__file__).resolve().parent
INDEX = ROOT/"knowledge/index.json"
STATE = ROOT/"state/reviews.db"


def index():
    return json.loads(INDEX.read_text(encoding="utf8"))


def campaign_key(text):
    raw=re.sub(r"[-\s]","",text.upper().strip())
    if re.fullmatch(r"\d{2}[EV]\d{3}(?:000)?",raw):
        return raw[:6]
    raise ValueError("请输入NHTSA召回编号，例如25E051")


def source(snapshot, name, locator):
    meta=snapshot["assets"][name]
    return dict(asset_id="sha256:"+meta["sha256"],url=meta["url"],file=name,locator=locator)


def candidates(snapshot):
    """A filing citation corroborated by a published section is a proposed alignment."""
    result=[]
    for cid in sorted({r["campaign"] for r in snapshot["versions"]}):
        for code in sorted({s["section"] for s in snapshot["standards"]}):
            matching=[r for r in snapshot["versions"] if r["campaign"]==cid and r["type"]=="filed_report"
                      and any(ref["section"]==code for ref in r["refs"])]
            if matching:
                result.append(dict(campaign=cid,section=code,score=round(.75+.25*(len(matching)>1),2),
                                   evidence=[source(snapshot,r["source"],"PDF p."+str(next(x["page"] for x in r["refs"] if x["section"]==code))) for r in matching]))
    return result


def audit(cid, code, reviewer, accept, state=STATE):
    cid=campaign_key(cid)
    if not reviewer.strip() or not any(c["campaign"]==cid and c["section"]==code for c in candidates(index())):
        raise ValueError("需要当前有效候选和审核人")
    state.parent.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(state)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, campaign TEXT, section TEXT, reviewer TEXT, accepted INTEGER, at TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.execute("INSERT INTO audit(campaign,section,reviewer,accepted) VALUES (?,?,?,?)",
                   (cid,code,reviewer,int(accept)))


def review_history(cid,state):
    if not state.exists():
        return {}
    with closing(sqlite3.connect(state)) as db, db:
        return {code:dict(revision=rev,reviewer=who,accepted=bool(ok),at=when)
                for rev,code,who,ok,when in db.execute(
                    "SELECT id,section,reviewer,accepted,at FROM audit WHERE campaign=? ORDER BY id",(cid,))}


def collect(campaign,as_of="",state=STATE):
    cid=campaign_key(campaign)
    cutoff=date.fromisoformat(as_of).isoformat() if as_of else "9999-12-31"
    s=index()
    filings={edge[2] for edge in s["edges"] if edge[:2]==[cid,"has_filing"]}
    reports=[r for r in s["versions"] if r["source"] in filings and r["type"]=="filed_report" and r["date"]<=cutoff]
    reports.sort(key=lambda r:(r["date"],r["source"]))
    rows=[r for r in s["api_rows"] if r["campaign"]==cid]
    acknowledgment=[r for r in s["versions"] if r["source"] in filings and r["type"]=="acknowledgment"]
    if as_of:
        # API snapshot and undated index records cannot establish a historical population.
        rows,acknowledgment=[],[]
    history=review_history(cid,state)
    result=dict(campaign=cid,as_of=as_of,history=[dict(date=r["date"],population=r["population"],
                products=r["products"],first_page_png=r["image"],
                evidence=source(s,r["source"],"PDF p.1"),bbox=r["bbox"]) for r in reports],
                api=[dict(population=value,evidence=source(s,rows[0]["source"],"results rows "+",".join(str(r["row"]) for r in rows if r["population"]==value))) for value in dict.fromkeys(r["population"] for r in rows)],
                acknowledgments=[dict(population=r["population"],evidence=source(s,r["source"],"PDF p.1")) for r in acknowledgment],
                standards=[])
    projected=ontology.project_rows(rows,state.parent/"schema.db")
    if projected:
        result["reviewed_properties"]=projected
    if reports:
        latest=reports[-1]
        sections={e[2] for e in s["edges"] if e[:2]==[latest["source"],"cites"]}
        for code in sorted(sections):
            refs=[r for r in s["standards"] if r["section"]==code and r["edition"]<=latest["date"]]
            chosen=max(refs,key=lambda r:r["edition"],default=None)
            result["standards"].append(dict(section=code,review=history.get(code),edition=chosen and chosen["edition"],
                references=[dict(edition=r["edition"],evidence=source(s,r["source"],"49 CFR "+code))
                            for r in ([chosen] if chosen else [])]))
    return result


def fingerprint(case):
    return hashlib.sha256(json.dumps(case,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def decide(case):
    reports=case["history"]
    if not reports:
        return dict(status="证据不足",case=case)
    latest=reports[-1]
    if len([r for r in reports if r["date"]==latest["date"]])!=1:
        return dict(status="同日申报版本冲突",case=case)
    differences=[item["population"] for item in case["api"]+case["acknowledgments"]
                 if item["population"] != latest["population"]]
    return dict(status="需核对不同来源的统计口径" if differences else "按截止日期给出已归档申报记录",
                filed_population=latest["population"],difference_from_previous=(
                    latest["population"]-reports[-2]["population"] if len(reports)>1 else None),
                differing_populations=differences,case=case)


def cited_summary(decision):
    case = decision["case"]
    lines = [case["campaign"] + "｜" + decision["status"]]
    for row in case["history"]:
        ref = row["evidence"]
        lines.append(f'{row["date"]}申报数量{row["population"]}，见{ref["file"]}（{ref["locator"]}）。')
    delta = decision.get("difference_from_previous")
    if delta is not None:
        lines.append(f"相邻申报版本差值{delta:+d}。")
    elif len(case["history"]) == 1:
        lines.append("截止日内仅一份申报，无法计算版本差值。")
    for label, rows in [("确认函",case["acknowledgments"]),("API快照",case["api"])]:
        for row in rows:
            ref = row["evidence"]
            lines.append(f'{label}数量{row["population"]}，见{ref["file"]}（{ref["locator"]}）。')
    for item in case["standards"]:
        if item["edition"]:
            ref = item["references"][0]["evidence"]
            lines.append(f'报告所引规范对应49 CFR {item["section"]}，馆藏年度本{item["edition"]}，见{ref["file"]}。')
    return "\n".join(lines)


def shortlist(query):
    """Campaign keys outrank product-token overlap; unmatched queries abstain."""
    s=index()
    cleaned=query.upper().replace("-","")
    result=[]
    for cid in sorted({r["campaign"] for r in s["versions"]}):
        terms={p.upper() for r in s["versions"] if r["campaign"]==cid for p in r["products"]}
        terms.update(r["model"].upper() for r in s["api_rows"] if r["campaign"]==cid and r.get("model"))
        score=100*(cid in cleaned)+sum(t in query.upper() for t in terms)
        if score:
            result.append(dict(campaign=cid,score=score))
    return sorted(result,key=lambda row:(-row["score"],row["campaign"]))
