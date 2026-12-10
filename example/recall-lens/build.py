"""Extract public evidence from filed PDFs, JSON rows and CFR editions."""
from datetime import date
import hashlib
import json
import os
import tempfile
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import pymupdf
from ontology import propose

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "knowledge"
SOURCES = json.loads((ROOT/"catalog.json").read_text(encoding="utf8"))
CAMPAIGN = re.compile(r"^\d{2}[EV]\d{3}$")


def write_json(path, payload):
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=path.parent,delete=False) as stream:
        tmp=Path(stream.name)
        json.dump(payload,stream,ensure_ascii=False,indent=2)
        stream.write("\n")
    try:
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def section(path, code):
    tree = ET.parse(path)
    for sec in tree.iter("SECTION"):
        number = sec.findtext("SECTNO") or ""
        if code not in number:
            continue
        if number.replace("§","").strip() != code:
            continue
        title = " ".join(" ".join(sec.find("SUBJECT").itertext()).split())
        paras = [" ".join(" ".join(p.itertext()).split()) for p in sec.findall("P")]
        return {"section":code,"title":title,"paragraphs":paras}
    raise ValueError(f"{path.name}: section {code} missing")


def pdf_record(path):
    with pymupdf.open(path) as doc:
        first = " ".join(doc[0].get_text().split())
        found = re.search(r"(?:number of potentially involved|Potential Number of Units Affected)\s*:\s*([\d,]+)",first,re.I)
        if not found:
            raise ValueError(f"No population in {path.name}")
        raw_count = found.group(1)
        refs = []
        for page in doc:
            content = " ".join(page.get_text().split())
            for m in re.finditer(r"(?:FMVSS(?:1)?\s*:?\s*(?:number\s*)?)(\d{3})\b",content,re.I):
                refs.append({"section":"571."+m.group(1),"page":page.number+1})
        terms = set(re.findall(r"\bpart number\s*:?\s+([A-Z0-9][A-Z0-9-]{2,})\b", first, re.I))
        for model in re.findall(r"Vehicle \d+\s*:\s*\d{4}(?:-\d{4})?\s+\S+\s+(.+?)\s+Vehicle Type\s*:",first):
            terms.add(model)
        terms = sorted(terms)
        stamp = re.search(r"Submission Date\s*:\s*([A-Z]{3})\s+(\d{1,2}),\s*(\d{4})",first,re.I)
        if stamp:
            month = "jan feb mar apr may jun jul aug sep oct nov dec".split().index(stamp[1].lower())+1
            reported=date(int(stamp[3]),month,int(stamp[2])).isoformat()
            assert reported == path.stem.split("-",1)[1], path.name
        else:
            reported=None
        # A page rendering is a derived view of an unmodified source asset.
        (OUT/"pages").mkdir(exist_ok=True)
        page_png = f"pages/{path.stem}-p1.png"
        doc[0].get_pixmap(matrix=pymupdf.Matrix(1.55,1.55),alpha=False).save(OUT/page_png)
        box = doc[0].search_for(raw_count)[0]
        return dict(source=path.name, campaign=path.stem.partition("-")[0],
                    type="filed_report" if reported else "acknowledgment",
                    date=reported, population=int(raw_count.replace(",","")), refs=refs,
                    products=terms, page=1, bbox=list(box), image=page_png, pages=len(doc))


def build():
    OUT.mkdir(exist_ok=True)
    assets,versions,records,standards = {},[],[],[]
    for filename,url in sorted(SOURCES.items()):
        path=RAW/filename
        raw=path.read_bytes()
        assets[filename]=dict(url=url,sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
        if path.suffix==".pdf":
            versions.append(pdf_record(path))
        elif path.suffix==".json":
            for row_no,row in enumerate(json.loads(raw.decode("utf-8-sig"))["results"],1):
                cid=row["NHTSACampaignNumber"][:6]
                assert CAMPAIGN.fullmatch(cid),cid
                records.append(dict(source=filename,row=row_no,campaign=cid,
                                    population=row.get("PotentialNumberofUnitsAffected"),
                                    component=row.get("Component"),make=row.get("Make"),
                                    model=row.get("Model"),year=row.get("ModelYear")))
        elif path.suffix==".xml":
            codes=("573.6",) if "vol7" in filename else ("571.110","571.138")
            for code in codes:
                entry=section(path,code)
                standards.append(dict(entry,source=filename,edition=f"{filename[4:8]}-10-01"))
    graph=[]
    for r in versions:
        graph.append([r["campaign"],"has_filing",r["source"],"PDF p.1"])
        graph.append([r["source"],"states_population",r["population"],"PDF p.1"])
        for code in sorted({x["section"] for x in r["refs"]}):
            graph.append([r["source"],"cites",code,"PDF p."+str(next(x["page"] for x in r["refs"] if x["section"]==code))])
        for p in r["products"]:
            graph.append([r["source"],"names_product",p,"PDF p.1"])
    for s in standards:
        graph.append([s["section"],"has_edition",s["source"],s["edition"]])
    write_json(OUT/"index.json",dict(assets=assets,versions=versions,api_rows=records,standards=standards,edges=graph))
    write_json(OUT/"schema-candidates.json",propose())
    lines=["# 召回监管证据索引"]
    for r in versions:
        lines.append(f"\n## {r['campaign']} · {r['date'] or '监管确认函'}\n"
                     f"原件 {r['source']} 第1页记载数量 {r['population']}。规范编号："
                     + "、".join(sorted({i["section"] for i in r["refs"]}))
                     + f"。原件链接：{assets[r['source']]['url']}#page=1")
    for s in standards:
        lines.append(f"\n## 49 CFR §{s['section']}（{s['edition']}年度本）\n"
                     f"{s['title']}\n\n原件链接：{assets[s['source']]['url']}")
    (OUT/"召回证据索引.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    print(f"{len(assets)} assets, {len(versions)} PDFs, {len(records)} API rows, {len(graph)} edges")


if __name__=="__main__":
    build()
