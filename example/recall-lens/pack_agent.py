"""Bundle the Nexent agent configuration and its independent Skill ZIPs."""
import argparse
import io
import json
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent


def pack(output, mcp_url=None):
    original=ROOT/"nexent/agent.json"
    data=original.read_bytes()
    if mcp_url:
        parsed=urlsplit(mcp_url)
        if parsed.scheme not in {"http","https"} or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
            raise ValueError("MCP地址应为不含凭据和查询参数的HTTP(S)端点")
        config=json.loads(data)
        config["mcp_info"][0]["mcp_url"]=mcp_url
        data=json.dumps(config,ensure_ascii=False,indent=2).encode("utf8")
    output.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("agent.json",data)
        for skill in sorted((ROOT/"skills").glob("*/SKILL.md")):
            buffer=io.BytesIO()
            with zipfile.ZipFile(buffer,"w",zipfile.ZIP_DEFLATED) as archive:
                archive.write(skill,"SKILL.md")
            bundle.writestr(f"skills/{skill.parent.name}.zip",buffer.getvalue())


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mcp-url")
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    path=args.out or ROOT/"nexent"/("recall-lens-agent-custom.zip" if args.mcp_url else "recall-lens-agent.zip")
    pack(path,args.mcp_url)
    print(path)
