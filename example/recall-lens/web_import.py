"""Provision RecallLens resources through documented Nexent Web API routes."""
import argparse
import base64
import json
import os
import time
from pathlib import Path
from urllib.parse import quote, urlsplit
from zipfile import ZipFile

import httpx

ROOT=Path(__file__).resolve().parent
CHAT="qwen2.5-1.5b-q4km.gguf"
EMBED="bge-small-en-v1.5-q8_0.gguf"
KNOWLEDGE="召回镜监管证据"


def request(client, method, path, **kwargs):
    result=client.request(method,"/api"+path,**kwargs)
    result.raise_for_status()
    payload=result.json()
    if isinstance(payload,dict) and payload.get("status") in {"error","failed"}:
        raise RuntimeError(f"{method} {path} returned {payload['status']}")
    return payload


def lookup(payload, key, value):
    if isinstance(payload,dict):
        if payload.get(key)==value:
            return payload
        for child in payload.values():
            match=lookup(child,key,value)
            if match:
                return match
    if isinstance(payload,list):
        for item in payload:
            match=lookup(item,key,value)
            if match:
                return match
    return None


def ensure_model(client,name,kind,url):
    marker=lookup(request(client,"GET","/model/list"),"display_name",name)
    if marker is None:
        config=dict(model_name=name,display_name=name,model_type=kind,
                    model_factory="OpenAI-API-Compatible",base_url=url,api_key="local")
        if kind=="llm":
            config.update(context_window_tokens=16384,max_output_tokens=2048,timeout_seconds=180,temperature=0)
        request(client,"POST","/model/create",json=config)
        marker=lookup(request(client,"GET","/model/list"),"display_name",name)
    if not marker:
        raise RuntimeError(f"模型注册后未找到{name}")
    return int(marker.get("model_id") or marker["id"])


def ensure_knowledge(client, embedding_id):
    marker=lookup(request(client,"GET","/indices"),"display_name",KNOWLEDGE)
    if marker:
        index_name=marker["name"]
    else:
        created=request(client,"POST","/indices/"+quote(KNOWLEDGE,safe=""),json=dict(name=KNOWLEDGE,
            description="NHTSA召回申报版本与GovInfo法规出处",embedding_model_id=embedding_id))
        index_name=created["id"]
    kb_path="/indices/"+quote(index_name,safe="")
    doc=ROOT/"knowledge/召回证据索引.md"
    current=request(client,"GET",kb_path+"/files")
    if doc.name not in json.dumps(current,ensure_ascii=False):
        with doc.open("rb") as stream:
            upload=request(client,"POST","/file/upload",files={"file":(doc.name,stream,"text/markdown")},
                           data={"index_name":index_name,"destination":"minio","folder":"knowledge_base"})
        files=[{"path_or_url":path,"filename":filename,
                "file_id":next((r.get("file_id") for r in upload.get("file_records",[]) if r.get("object_name")==path),None)}
               for path,filename in zip(upload["uploaded_file_paths"],upload["uploaded_filenames"])]
        if not files:
            raise RuntimeError("上传后没有可索引的文件")
        request(client,"POST","/file/process",json=dict(index_name=index_name,files=files,destination="minio",
                                                       chunking_strategy="basic"))
    for _ in range(36):
        chunks=request(client,"POST",kb_path+"/chunks",params={"page":1,"page_size":30})
        if "25E051" in json.dumps(chunks,ensure_ascii=False):
            return index_name
        time.sleep(5)
    raise RuntimeError("知识库索引未在期限内返回预期公开证据")


def import_payload(mcp,index_name):
    with ZipFile(ROOT/"nexent/recall-lens-agent.zip") as bundle:
        data=json.loads(bundle.read("agent.json"))
        skills=[{"skill_name":Path(p).stem,"skill_zip_base64":base64.b64encode(bundle.read(p)).decode("ascii")}
                for p in bundle.namelist() if p.startswith("skills/") and p.endswith(".zip")]
    data["mcp_info"][0]["mcp_url"]=mcp
    agent=data["agent_info"][str(data["agent_id"])]
    agent["tools"].append({
        "class_name":"KnowledgeBaseSearchTool","name":"knowledge_base_search",
        "description":"Search the indexed public recall evidence for explanatory context.",
        "inputs":json.dumps({"query":{"type":"string","description":"Search query"},
                             "index_names":{"type":"array","description":"Knowledge bases","nullable":True}}),
        "output_type":"string","source":"local",
        "params":{"top_k":3,"index_names":[index_name],"search_mode":"hybrid",
                  "rerank":False,"rerank_model_name":""},
    })
    return {"agent_info":data,"skills":skills,"force_import":False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ("base","chat","embedding","mcp"):
        p.add_argument("--"+key,required=True)
    p.add_argument("--publish",action="store_true")
    a=p.parse_args()
    address=urlsplit(a.base)
    if address.scheme!="https" and not (address.scheme=="http" and address.hostname in {"127.0.0.1","localhost","::1"}):
        p.error("远程工作台需要HTTPS，本机可用回环HTTP")
    token=os.getenv("RECALL_NEXENT_SESSION_TOKEN","").removeprefix("Bearer ").strip()
    if not token:
        p.error("请在本机设置工作台业务租户管理员的RECALL_NEXENT_SESSION_TOKEN")
    with httpx.Client(base_url=a.base,headers={"Authorization":f"Bearer {token}"},
                      timeout=httpx.Timeout(180,connect=15)) as client:
        ensure_model(client,CHAT,"llm",a.chat)
        embed=ensure_model(client,EMBED,"embedding",a.embedding)
        print("工作台模型已配置",flush=True)
        existing=request(client,"GET","/mcp/list")
        if not lookup(existing,"name","recall-lens") and not lookup(existing,"mcp_server_name","recall-lens"):
            request(client,"POST","/mcp/add",json=dict(name="recall-lens",server_url=a.mcp,enabled=True))
        index_name=ensure_knowledge(client,embed)
        print("工作台知识索引已返回公开证据",flush=True)
        # Registering the MCP server is separate from scanning the tenant's callable tool catalog.
        request(client,"GET","/tool/scan_tool")
        catalog=request(client,"GET","/tool/list")
        payload=import_payload(a.mcp,index_name)
        tools=payload["agent_info"]["agent_info"]["731"]["tools"]
        for tool in tools:
            visible=next((entry for entry in catalog
                          if entry.get("source")==tool["source"]
                          and (tool["name"] in {entry.get("name"),entry.get("origin_name")})),None)
            if not visible:
                raise RuntimeError(f"工作台工具目录缺少{tool['class_name']}，请核对MCP状态和权限")
            if tool["source"]=="local" and isinstance(visible.get("params"),list):
                allowed={entry["name"] for entry in visible["params"]}
                if "index_names" not in allowed:
                    raise RuntimeError("当前工作台知识检索工具未公开知识库绑定参数")
                tool["params"]={k:v for k,v in tool["params"].items() if k in allowed}
        print("工作台已扫描并核对五个工具",flush=True)
        result=request(client,"POST","/agent/import",json=payload)
        agent_id=int(result["agent_id"])
        if a.publish:
            request(client,"POST",f"/agent/{agent_id}/publish",json={
                "version_name":"召回镜初赛验收","release_note":"NHTSA公开原件核验"})
        print("AGENT_ID",agent_id,flush=True)


if __name__=="__main__":
    main()
