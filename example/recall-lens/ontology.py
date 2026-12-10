"""Induce candidate data properties from public API rows and version reviewed decisions."""
import argparse
import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "state/schema.db"


def file_digest(data):
    return hashlib.sha256(data).hexdigest()


def propose():
    grouped = defaultdict(list)
    catalog = json.loads((ROOT / "catalog.json").read_text(encoding="utf8"))
    for name in sorted(catalog):
        if not name.endswith(".json"):
            continue
        data = (ROOT / "data/raw" / name).read_bytes()
        asset_id = file_digest(data)
        for row_no, row in enumerate(json.loads(data)["results"], 1):
            for field, value in row.items():
                if value is None or value == "":
                    continue
                kind = {str:"string",int:"integer",bool:"boolean",float:"number"}.get(type(value))
                if kind:
                    grouped[field].append((name,asset_id,row_no,kind))
    proposals = []
    for field, examples in sorted(grouped.items()):
        types = sorted({r[3] for r in examples})
        files = sorted({r[0] for r in examples})
        evidence = [dict(file=r[0],sha256=r[1],locator=f"results[{r[2]-1}].{field}")
                    for r in [next(item for item in examples if item[0] == name) for name in files]]
        # Identical ranges keep prior approval after adding rows; a range change needs a new decision.
        signature = json.dumps(["RecallApiRow", field, types], ensure_ascii=False)
        proposals.append(dict(field=field,domain="RecallApiRow",range=types,
            id=file_digest(signature.encode()),rows=len(examples),assets=len(files),evidence=evidence))
    return proposals


def review(field, reviewer, accept, state=STATE):
    if not reviewer.strip():
        raise ValueError("请输入审核人")
    prop = next((p for p in propose() if p["field"] == field), None)
    if not prop:
        raise ValueError("源数据未产生此字段候选")
    state.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(state)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS schema_review (revision INTEGER PRIMARY KEY, signature TEXT, actor TEXT, approved INTEGER, evidence TEXT, recorded TEXT DEFAULT CURRENT_TIMESTAMP)")
        db.execute("INSERT INTO schema_review(signature,actor,approved,evidence) VALUES(?,?,?,?)",
                   (prop["id"],reviewer,int(accept),json.dumps(prop["evidence"])))


def snapshot(state=STATE):
    revisions = []
    if state.is_file():
        with closing(sqlite3.connect(state)) as db:
            rows=db.execute("SELECT revision,signature,actor,approved,recorded FROM schema_review ORDER BY revision")
            revisions=[dict(revision=r[0],signature=r[1],actor=r[2],approved=bool(r[3]),utc=r[4]) for r in rows]
    latest = {r["signature"]:r for r in revisions}
    props=propose()
    for prop in props:
        prop["review"] = latest.get(prop["id"])
    active = [p for p in props if p["review"] and p["review"]["approved"]]
    return dict(base_classes=["Campaign","Filing","RecallApiRow","RegulationEdition","Product"],
                candidate_properties=props,active_properties=active,history=revisions)


def project_rows(raw_rows,state=STATE):
    if not state.exists():
        return []
    active=snapshot(state)["active_properties"]
    documents={}
    edges=[]
    for row in raw_rows:
        filename=row["source"]
        if filename not in documents:
            documents[filename]=json.loads((ROOT/"data/raw"/filename).read_bytes())["results"]
        source_row=documents[filename][row["row"]-1]
        for prop in active:
            value=source_row.get(prop["field"])
            if value is not None and value!="":
                edges.append(dict(property=prop["field"],value=value,file=filename,
                    locator=f'results[{row["row"]-1}].{prop["field"]}',schema_revision=prop["review"]["revision"]))
    return edges


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="command",required=True)
    subs.add_parser("list")
    decision=subs.add_parser("review")
    decision.add_argument("field")
    decision.add_argument("--reviewer",required=True)
    decision.add_argument("--revoke",action="store_true")
    options=parser.parse_args()
    if options.command=="review":
        review(options.field,options.reviewer,not options.revoke)
    print(json.dumps(snapshot(),ensure_ascii=False,indent=2))
