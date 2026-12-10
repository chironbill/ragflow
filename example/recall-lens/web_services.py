"""Start the MCP, model bridge and embedding server alongside Nexent Docker."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
import subprocess
import sys
import time

from demo import ROOT, WORK, BIN, free_port, locate, service
from model_bridge import serve

CHAT="qwen2.5-1.5b-q4km.gguf"
EMBED="bge-small-en-v1.5-q8_0.gguf"


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bind",default="127.0.0.1",
                   help="use a Docker-host-reachable interface when serving a local Compose stack")
    p.add_argument("--mcp-port",type=int,default=8776)
    p.add_argument("--chat-port",type=int,default=8100)
    p.add_argument("--embed-port",type=int,default=8101)
    p.add_argument("--allowed-host",action="append",default=[],
                   help="additional MCP HTTP hostname and port pattern")
    a=p.parse_args()
    sdk_python=locate("RECALL_PYTHON",[ROOT/".venv"/BIN,WORK/"venv"/BIN],sys.executable)
    exe=locate("RECALL_LLAMA_SERVER",[ROOT/"runtime/llama/llama-server.exe",
        WORK/"rebuild/llama/llama-server.exe"],shutil.which("llama-server"))
    chat=locate("RECALL_MODEL",[ROOT/"runtime"/CHAT,WORK/"rebuild"/CHAT])
    embed=locate("RECALL_EMBED_MODEL",[ROOT/"runtime"/EMBED])
    port=free_port()
    with ExitStack() as stack:
        common=[exe,"--threads","4","--parallel","1"]
        mcp=[sdk_python,"mcp_server.py","--host",a.bind,"--port",str(a.mcp_port)]
        for host in a.allowed_host:
            mcp.extend(["--allowed-host",host])
        children=[
            stack.enter_context(service(mcp,a.mcp_port)),
            stack.enter_context(service([*common,"--model",chat,"--alias",CHAT,"--host","127.0.0.1",
                "--port",str(port),"--ctx-size","16384","--jinja"],port,"health")),
            stack.enter_context(service([*common,"--model",embed,"--alias",EMBED,"--host",a.bind,
                "--port",str(a.embed_port),"--ctx-size","512","--embedding","--pooling","cls",
                "--batch-size","512","--ubatch-size","512"],a.embed_port,"health")),
        ]
        bridge=serve(f"http://127.0.0.1:{port}/v1",a.bind,a.chat_port)
        stack.callback(bridge.server_close)
        bridge.timeout=1
        print(f"MCP http://{a.bind}:{a.mcp_port}/mcp",flush=True)
        print(f"CHAT http://{a.bind}:{a.chat_port}/v1   {CHAT}",flush=True)
        print(f"EMBED http://{a.bind}:{a.embed_port}/v1/embeddings   {EMBED}   dim=384",flush=True)
        while all(child.poll() is None for child in children):
            bridge.handle_request()
        raise RuntimeError("有服务退出，请检查其终端日志。")


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
