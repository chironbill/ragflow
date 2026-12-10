"""Create a disposable business tenant for a disposable Nexent validation runner."""
import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path

import httpx
from web_import import request


def login(c, email, password):
    c.cookies.clear()
    c.headers.pop("Authorization",None)
    payload=request(c,"POST","/user/signin",json={"email":email,"password":password})
    # The Web BFF moves the token into an HttpOnly, sometimes scoped, cookie.
    match=next((cookie.value for cookie in c.cookies.jar if
                cookie.name=="nexent_access_token" or cookie.name.startswith("nexent_access_token_")),None)
    if not match:
        for key in ("access_token","accessToken","token"):
            match=lookup_token(payload,key)
            if match:
                break
    if not match:
        raise RuntimeError("No session token in signin response")
    c.headers["Authorization"]="Bearer "+match.removeprefix("Bearer ")
    return match


def lookup_token(payload,key):
    if isinstance(payload,dict):
        if isinstance(payload.get(key),str):
            return payload[key]
        for child in payload.values():
            token=lookup_token(child,key)
            if token:
                return token
    return None


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--gateway",required=True)
    p.add_argument("--service-ip",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--capture",action="store_true")
    a=p.parse_args()
    if a.gateway not in {"http://127.0.0.1:3000","http://127.0.0.1:30000"}:
        p.error("Disposable seeding is limited to the local runner gateway.")
    email="recall-lens-"+secrets.token_hex(4)+"@example.com"
    password="RecallLens-"+secrets.token_hex(18)
    # CI masks ephemeral credentials for the lifetime of this isolated job.
    print("::add-mask::"+password,flush=True)
    with httpx.Client(base_url=a.gateway,timeout=30) as client:
        login(client,"suadmin@nexent.com",os.environ["RECALL_SU_PASSWORD"])
        tenant=request(client,"POST","/tenants",json={"tenant_name":"RecallLens","locale":"zh"})["data"]["tenant_id"]
        invite=request(client,"POST","/invitations",json={"tenant_id":tenant,"roles":["ADMIN"],"capacity":1})["data"]["invitation_code"]
        print("::add-mask::"+invite,flush=True)
        client.headers.pop("Authorization",None)
        request(client,"POST","/user/signup",json=dict(email=email,password=password,invite_code=invite,auto_login=False))
        session=login(client,email,password)
        environment={**os.environ,"RECALL_NEXENT_SESSION_TOKEN":session}
        root=Path(__file__).resolve().parent
        host="http://"+a.service_ip
        subprocess.run([sys.executable,str(root/"web_import.py"),"--base",a.gateway,
                        "--chat",host+":8100/v1","--embedding",host+":8101/v1/embeddings",
                        "--mcp",host+":8776/mcp","--publish"],env=environment,check=True)
        key=request(client,"POST","/api-keys/refresh",json={"email":email})["data"]["api_key"]
        print("::add-mask::"+key,flush=True)
        environment["RECALL_NEXENT_ACCESS_KEY"]=key
        subprocess.run([sys.executable,str(root/"web_accept.py"),"--base",a.gateway,"--out",str(a.out)],
                       env=environment,check=True)
        if a.capture:
            environment.update(RECALL_NEXENT_EMAIL=email,RECALL_NEXENT_PASSWORD=password)
            subprocess.run([sys.executable,str(root/"web_capture.py"),"--base",a.gateway,
                            "--evidence",str(a.out)],env=environment,check=True)


if __name__=="__main__":
    main()
