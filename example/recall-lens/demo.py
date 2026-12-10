"""Start the submission with local dependencies, or the prepared author's workspace."""
import argparse
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

ROOT=Path(__file__).resolve().parent
WORK=ROOT.parent/".work"
BIN="Scripts/python.exe" if os.name=="nt" else "bin/python"
LOCAL=build_opener(ProxyHandler({}))


def locate(variable, paths, fallback=None):
    configured=os.environ.get(variable)
    if configured:
        paths=[Path(configured)]
    for path in paths:
        if path.is_file():
            return str(path.resolve())
    if not configured and fallback:
        return fallback
    raise SystemExit(f"缺少{variable}。请按README准备文件并设置此环境变量。")


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        return sock.getsockname()[1]


def wait_ready(port,child,health=None):
    deadline=time.monotonic()+100
    while time.monotonic()<deadline and child.poll() is None:
        try:
            if health:
                with LOCAL.open(f"http://127.0.0.1:{port}/{health}",timeout=2) as res:
                    return res.read()
            else:
                with socket.create_connection(("127.0.0.1",port),timeout=.5):
                    return
        except OSError:
            time.sleep(.2)
    raise RuntimeError(f"服务启动失败，端口{port}。请检查终端错误以及端口是否被占用。")


@contextmanager
def service(command,port,health=None):
    child=subprocess.Popen(command,cwd=ROOT)
    try:
        wait_ready(port,child,health)
        yield child
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["check","view","ask","accept"])
    parser.add_argument("question",nargs="?",default="25E051各版申报数量和差值是多少？")
    parser.add_argument("--model-url",help="使用已运行的本机llama.cpp端点")
    parser.add_argument("--model-name",default="qwen2.5-1.5b-q4km.gguf")
    parser.add_argument("--out",type=Path,help="指定问答轨迹文件或验收输出目录")
    args=parser.parse_args()
    os.environ["PYTHONUTF8"]="1"
    os.environ["PYTHONIOENCODING"]="utf-8"
    for key in ("NO_PROXY","no_proxy"):
        os.environ[key]=",".join(filter(None,[os.environ.get(key),"localhost","127.0.0.1"]))
    py=locate("RECALL_PYTHON",[ROOT/".venv"/BIN,WORK/"venv"/BIN],sys.executable)
    if args.mode=="view":
        print("本地复核台 http://127.0.0.1:8775 ，按Ctrl+C结束。",flush=True)
        subprocess.run([py,"app.py","--port","8775"],cwd=ROOT,check=True)
        return
    with ExitStack() as owner:
        port=free_port()
        owner.enter_context(service([py,"mcp_server.py","--port",str(port)],port))
        mcp=f"http://127.0.0.1:{port}/mcp"
        if args.mode=="check":
            for command in (["build.py"],["evaluate_cases.py"],["verify.py","--mcp",mcp]):
                subprocess.run([py,*command],cwd=ROOT,check=True)
            return
        sdk=locate("RECALL_SDK_PYTHON",[ROOT/".sdk"/BIN,WORK/"rebuild/sdk-venv2"/BIN])
        model_url=args.model_url
        if not model_url:
            exe=locate("RECALL_LLAMA_SERVER",[ROOT/"runtime/llama/llama-server.exe",WORK/"rebuild/llama/llama-server.exe"],shutil.which("llama-server"))
            model=locate("RECALL_MODEL",[ROOT/"runtime/qwen2.5-1.5b-q4km.gguf",WORK/"rebuild/qwen2.5-1.5b-q4km.gguf"])
            model_port=free_port()
            owner.enter_context(service([exe,"-m",model,"--alias",args.model_name,"--host","127.0.0.1",
                "--port",str(model_port),"-c","16384","-np","1","-t","8","--jinja"],model_port,"health"))
            model_url=f"http://127.0.0.1:{model_port}/v1"
        common=["--model-url",model_url,"--model-name",args.model_name,"--mcp-url",mcp]
        out=(args.out or ROOT/"runs"/("acceptance" if args.mode=="accept" else "latest.jsonl")).resolve()
        if args.mode=="accept":
            command=[sdk,"accept_sdk.py",*common,"--out",str(out)]
        else:
            command=[sdk,"nexent_runner.py",*common,"--query",args.question,"--out",str(out)]
        subprocess.run(command,cwd=ROOT,check=True)
        print("结果已保存",out)


if __name__=="__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
