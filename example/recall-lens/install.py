"""Prepare an unpacked submission using Python 3.11 and upstream downloads."""
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import venv
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parent
VERSION="42db9eeb6d7e5606e38db5efcec76ad4c349bdbc"
MODEL="qwen2.5-1.5b-instruct-q4_k_m.gguf"
ASSETS={
    "llama.zip":("https://github.com/ggml-org/llama.cpp/releases/download/b13098/llama-b13098-bin-win-cpu-x64.zip",
                 "edb9bea2c1365f09508dbe6e1090e31c20ba4c3af64540494da4bef56b120283"),
    "qwen2.5-1.5b-q4km.gguf":("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/"+MODEL,
                "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"),
    "bge-small-en-v1.5-q8_0.gguf":(
        "https://huggingface.co/CompendiumLabs/bge-small-en-v1.5-gguf/resolve/main/bge-small-en-v1.5-q8_0.gguf",
        "ec38e8da142596baa913124ae50550de284b6916bf59577ef2f0cb9660c2f514"),
}


def sha256(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def asset(folder,name):
    dest=folder/name
    url,digest=ASSETS[name]
    if dest.is_file() and sha256(dest)==digest:
        print("已核验",name,flush=True)
        return dest
    tmp=dest.with_suffix(dest.suffix+".part")
    after=tmp.stat().st_size if tmp.exists() else 0
    request=Request(url,headers={"User-Agent":"RecallLens/1.1",**({"Range":f"bytes={after}-"} if after else {})})
    print("下载并校验",name,flush=True)
    with urlopen(request,timeout=120) as response:
        append=after and response.status==206 and response.headers.get("Content-Range","").startswith(f"bytes {after}-")
        with tmp.open("ab" if append else "wb") as f:
            shutil.copyfileobj(response,f,1024*1024)
    if sha256(tmp)!=digest:
        tmp.unlink()
        raise RuntimeError(f"{name}哈希不符，请重新运行下载。")
    tmp.replace(dest)
    return dest


def ensure_env(name,dependencies):
    directory=ROOT/name
    exe=directory/("Scripts/python.exe" if os.name=="nt" else "bin/python")
    if not exe.is_file():
        venv.EnvBuilder(with_pip=True).create(directory)
    subprocess.run([str(exe),"-m","pip","install","--timeout","75","--retries","5",*dependencies],cwd=ROOT,check=True)
    subprocess.run([str(exe),"-m","pip","check"],cwd=ROOT,check=True)
    return exe


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["tools","sdk","models","web"])
    args=parser.parse_args()
    if args.mode in {"tools","web","sdk"}:
        if sys.version_info[:2]!=(3,11):
            parser.error("请用Python 3.11运行，例如py -3.11 install.py tools。")
        tools=ensure_env(".venv",["-r","requirements.txt"])
        subprocess.run([str(tools),"verify.py"],cwd=ROOT,check=True)
    if args.mode=="sdk":
        wheel=ROOT/"vendor/nexent-0.1.2-py3-none-any.whl"
        source=f"nexent @ https://github.com/ModelEngine-Group/nexent/archive/{VERSION}.zip#subdirectory=sdk"
        if wheel.is_file():
            if sha256(wheel)!="f03138057c13bc76554efd06e3ae237812e6ad083b033c080d5f4b53689cf4f7":
                raise RuntimeError("Nexent SDK安装包未通过SHA-256校验")
            source=str(wheel)
        ensure_env(".sdk",["-c","sdk-constraints.txt",source])
    if args.mode in {"models","web","sdk"}:
        rt=ROOT/"runtime"
        rt.mkdir(exist_ok=True)
        if os.name=="nt" and platform.machine().lower() in {"amd64","x86_64"}:
            binary=asset(rt,"llama.zip")
            with ZipFile(binary) as archive:
                archive.extractall(rt/"llama")
        elif not shutil.which("llama-server") and not os.getenv("RECALL_LLAMA_SERVER"):
            print("请安装当前系统的llama-server到PATH，或配置RECALL_LLAMA_SERVER。",flush=True)
        asset(rt,"qwen2.5-1.5b-q4km.gguf")
        if args.mode=="web":
            asset(rt,"bge-small-en-v1.5-q8_0.gguf")


if __name__=="__main__":
    main()
