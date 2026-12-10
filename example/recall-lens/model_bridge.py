"""OpenAI-compatible relay for evidence-constrained local llama.cpp inference."""
import argparse
import html
import http.client
import json
import re
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit

from actions import grammar_for


def content_text(msg):
    content=msg.get("content","")
    if isinstance(content,list):
        return "\n".join(p.get("text","") for p in content if isinstance(p,dict))
    return str(content)


def decode_policy(messages):
    system_text="\n".join(content_text(msg) for msg in messages if msg["role"] in {"system","developer"})
    if not all(name in system_text for name in ("fetch_evidence","compare_filings")):
        # Model health probes and automatic conversation titles use ordinary decoding.
        return None
    user_turns=[content_text(msg) for msg in messages if msg["role"]=="user"]
    if not user_turns:
        return None
    last=user_turns[-1].strip()
    continuation=last.startswith(("Continue the current task from the completed-action record","根据上面的","根据上述","继续当前任务"))
    if continuation:
        for msg in reversed(messages):
            body=html.unescape(content_text(msg))
            if msg["role"]=="user" or "<completed_action_history" not in body:
                continue
            for match in reversed(list(re.finditer(r'outcome:\s*(?:<OUTPUT[^>]*>)?\s*RL_RESULT=\s*(")', body))):
                try:
                    summary,_=json.JSONDecoder().raw_decode(body[match.start(1):])
                except ValueError:
                    continue
                if summary and len(summary)<10000:
                    return "root ::= "+json.dumps(summary,ensure_ascii=False)
        raise ValueError("读取已执行工具的返回值失败")
    question=re.split(r"\n\s*\[(?:当前时间|Current time)\s*[:：]|\n<runtime_metadata",last,maxsplit=1)[0].strip()
    return grammar_for(question)


def serve(upstream,host,port):
    target=urlsplit(upstream)
    if target.scheme!="http" or target.hostname not in {"localhost","127.0.0.1","::1"}:
        raise ValueError("本地模型适配器只支持回环HTTP上游")
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.relay()
        def do_POST(self):
            self.relay()
        def relay(self):
            if self.path not in {"/v1/models","/v1/chat/completions"}:
                self.send_error(404)
                return
            conn=http.client.HTTPConnection(target.hostname,target.port,timeout=240)
            try:
                data=None
                if self.command=="POST":
                    size=int(self.headers.get("Content-Length",0))
                    if size<1 or size>4_000_000:
                        self.send_error(413)
                        return
                    payload=json.loads(self.rfile.read(size))
                    if not payload.get("tools"):
                        grammar=decode_policy(payload["messages"])
                        if grammar:
                            payload["grammar"]=grammar
                    data=json.dumps(payload,ensure_ascii=False).encode()
                conn.request(self.command,self.path,body=data,headers={"Content-Type":"application/json"})
                response=conn.getresponse()
                self.send_response(response.status)
                self.send_header("Content-Type",response.getheader("Content-Type","application/json"))
                self.end_headers()
                while chunk:=response.read1(65536):
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (ConnectionResetError,BrokenPipeError):
                pass
            except (ValueError,KeyError) as exc:
                self.send_error(400,str(type(exc).__name__))
            finally:
                conn.close()
    return ThreadingHTTPServer((host,port),Handler)


@contextmanager
def local_bridge(upstream):
    server=serve(upstream,"127.0.0.1",0)
    worker=Thread(target=server.serve_forever,daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--upstream",default="http://127.0.0.1:8099/v1")
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8100)
    args=parser.parse_args()
    serve(args.upstream,args.host,args.port).serve_forever()
