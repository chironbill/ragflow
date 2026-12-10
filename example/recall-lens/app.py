"""Dark-theme local evidence viewer, for independent verification."""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
from engine import collect, decide, ROOT
import json

def link(evidence):
    url=escape(evidence["url"]+"#page=1" if evidence["file"].endswith(".pdf") else evidence["url"],quote=True)
    return f'<a href="/source/{quote(evidence["file"])}">{escape(evidence["file"])} · {escape(evidence["locator"])}</a>（<a href="{url}">官网</a>）'

def page(cid,cutoff):
    try:
        result=decide(collect(cid,cutoff))
        case=result["case"]
        history="".join(f'<tr><td>{r["date"]}</td><td>{r["population"]:,}</td><td>{link(r["evidence"])}<br><a href="/{quote(r["first_page_png"])}">查看原件图页</a></td></tr>' for r in case["history"])
        values="".join(f'<li>{escape(str(r["population"]))} · {link(r["evidence"])}</li>' for r in case["api"]+case["acknowledgments"])
        norms="".join(f'<li>49 CFR {escape(s["section"])} · 馆藏年度本 {escape(s["edition"] or "待核查")} · {link(r["evidence"])}</li>' for s in case["standards"] for r in s["references"])
        paragraphs=f'<h2>{escape(result["status"])}</h2><p>归档最新申报数量：{result.get("filed_population","—")}　版本差值：{"—" if result.get("difference_from_previous") is None else result["difference_from_previous"]}</p><table><tr><th>申报日</th><th>数量</th><th>出处</th></tr>{history}</table><ul>{values}</ul>'
        if norms:
            paragraphs+=f"<h2>法规出处</h2><ul>{norms}</ul>"
    except ValueError as err:
        paragraphs=f"<p>{escape(str(err))}</p>"
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>召回镜</title><style>
body{{background:#111416;color:#ebefef;font:17px 'Microsoft YaHei',sans-serif}}main{{max-width:920px;margin:28px auto}}a{{color:#a2e5da}}small,th{{color:#accac7}}input,button{{color:inherit;background:#222b2f;border:1px solid #607a7d;padding:9px;font:inherit}}table{{width:100%;border-collapse:collapse}}th,td{{padding:12px;border-bottom:1px solid #435453;text-align:left}}li{{margin:.55em 0}}
</style><main><small>NHTSA真实归档 · 本地证据复核台</small><h1>召回镜</h1><form><label>召回编号 <input name="campaign" value="{escape(cid,quote=True)}"></label> <label>截止日 <input type="date" name="date" value="{escape(cutoff,quote=True)}"></label> <button>核对版本</button></form>{paragraphs}<p><a href="/runs?case=versions">查看Nexent SDK问答轨迹</a></p></main>"""


def run_page(label):
    report=json.loads((ROOT/"evidence/nexent/acceptance.json").read_text(encoding="utf8"))
    cases={c["case"]:c for c in report["cases"]}
    case=cases.get(label) or next(iter(cases.values()))
    rows=[json.loads(s) for s in (ROOT/"evidence/nexent"/case["trace"]).read_text(encoding="utf8").splitlines()]
    answer=next(r["accepted_answer"] for r in reversed(rows) if r.get("answer_phase")=="complete")
    tools=" → ".join(escape(r["tool_name"]) for r in rows if r.get("type")=="tool" and r.get("tool_name"))
    nav=" · ".join(f'<a href="/runs?case={key}">{name}</a>' for key,name in [
        ("versions","版本比对"),("cutoff","截止日"),("alignment","条款匹配"),("missing","无匹配")])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>Nexent SDK问答记录</title>
<style>body{{background:#101214;color:#eee;font:19px/1.55 'Microsoft YaHei',sans-serif}}main{{max-width:960px;margin:28px auto}}h1{{font-size:30px;margin:12px 0}}p{{margin:8px 0}}a{{color:#ddd}}small{{color:#ccc}}pre{{font:inherit;white-space:pre-wrap;border-top:1px solid #666;padding-top:14px}}code{{font-size:16px}}</style>
<main><small>召回镜／本地轨迹查看器</small><h1>Nexent SDK问答记录</h1><nav>{nav}</nav><p>问题　{escape(case["question"])}</p>
<p>工具　<code>{tools}</code></p><pre>{escape(answer)}</pre><small>模型　{escape(report["model"])}　｜　原始记录　{escape(case["trace"])}</small></main>"""

class Viewer(BaseHTTPRequestHandler):
    def do_GET(self):
        url=urlsplit(self.path)
        if url.path=="/":
            args=parse_qs(url.query)
            data=page(args.get("campaign",["25E051"])[0][:50],args.get("date",[""])[0][:10]).encode()
            mime="text/html; charset=utf-8"
        elif url.path=="/runs" and (ROOT/"evidence/nexent/acceptance.json").exists():
            data=run_page(parse_qs(url.query).get("case",["versions"])[0]).encode()
            mime="text/html; charset=utf-8"
        else:
            pages=ROOT/"knowledge/pages"
            choices={"/pages/"+p.name:p for p in pages.glob("*.png")}
            choices.update({"/source/"+p.name:p for p in (ROOT/"data/raw").iterdir() if p.is_file()})
            if url.path not in choices:
                self.send_error(404)
                return
            data=choices[url.path].read_bytes()
            mime={".png":"image/png",".pdf":"application/pdf",".json":"application/json",".xml":"application/xml"}[choices[url.path].suffix]
        self.send_response(200)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8775)
    args=parser.parse_args()
    print(f"http://127.0.0.1:{args.port}",flush=True)
    ThreadingHTTPServer(("127.0.0.1",args.port),Viewer).serve_forever()
