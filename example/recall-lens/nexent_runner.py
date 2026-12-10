"""Run the recall-lens agent on the official Nexent SDK runtime.

This entry point loads the exported agent.json, the three SKILL.md files and
the local MCP server, then executes a single turn through
`nexent.core.agents.orchestration.entry.agent_run`.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import threading
from pathlib import Path
from contextlib import nullcontext
from model_bridge import local_bridge
from importlib.resources import files
import yaml

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
os.environ["no_proxy"] = "127.0.0.1,localhost"

from nexent.core.agents.contracts.config import AgentConfig, ModelConfig, ToolConfig
from nexent.core.agents.contracts.context import ContextItemInput
from nexent.core.agents.contracts.run import AgentRunInfo
from nexent.core.agents.orchestration.entry import agent_run
from nexent.core.utils.observer import MessageObserver

ROOT = Path(__file__).resolve().parent
SKILLS = ROOT / "skills"


def load_skills():
    parts = []
    for path in sorted(SKILLS.glob("*/SKILL.md")):
        text = path.read_text(encoding="utf8")
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", text, re.S)
        meta, body = (m.group(1), m.group(2)) if m else ("", text)
        name = re.search(r"^name:\s*(.+)$", meta, re.M)
        parts.append(ContextItemInput(id="skill:"+path.parent.name, type="skill",
            content={"name":name.group(1).strip() if name else path.parent.name,
                     "description":body.strip()}, source=(path.relative_to(ROOT).as_posix(),),
            priority=40, metadata={"render_group":"skills","language":"zh","authority":"agent"}))
    return parts


def build_tool_configs():
    data = json.loads((ROOT / "nexent" / "agent.json").read_text(encoding="utf8"))
    tools = data["agent_info"]["731"]["tools"]
    configs = []
    for tool in tools:
        configs.append(ToolConfig(
            class_name=tool["name"],
            name=tool["name"],
            description=tool.get("description", ""),
            inputs=tool.get("inputs", "{}"),
            output_type=tool.get("output_type", "string"),
            params=tool.get("params", {}),
            source=tool.get("source", "mcp"),
            usage=tool.get("usage", "recall-lens"),
            origin_name=tool.get("origin_name", tool["name"]),
        ))
    return configs


def build_run_info(query, model_url, model_name, mcp_url, constrained=True):
    data = json.loads((ROOT / "nexent" / "agent.json").read_text(encoding="utf8"))
    info = data["agent_info"]["731"]
    skills = load_skills()
    instructions = info["prompt"] + "\n" + "\n".join(s.content["description"] for s in skills)
    templates = yaml.safe_load(files("smolagents.prompts").joinpath("code_agent.yaml").read_text(encoding="utf8"))
    templates["system_prompt"] = (
        "你是证据复核助手。用户给出编号时立即调用工具。在 <code> 和 </code> 之间输出可运行的Python。"
        "必须执行工具才能知道结果，不能从记忆作答。\n" + instructions +
        "\n代码示例（用用户的编号和截止日替换变量）：\n<code>\nimport json\n"
        "campaign = '编号'\nas_of = ''\n"
        "evidence = json.loads(fetch_evidence(campaign=campaign, as_of=as_of))\n"
        "decision = json.loads(compare_filings(campaign=campaign, as_of=as_of, receipt=evidence['receipt']))\n"
        "print(decision['summary'])\n</code>\n有真实工具结果后，按其中的summary回答。"
    )
    agent_config = AgentConfig(
        name=info["name"].replace("-", "_"),
        display_name=info["display_name"],
        description=info["description"],
        tools=build_tool_configs(),
        max_steps=info["max_steps"],
        requested_output_tokens=info["requested_output_tokens"],
        model_name="main_model",
        instructions=instructions,
        prompt_templates=templates,
        context_items=skills,
        provide_run_summary=True,
    )
    model_config = ModelConfig(
        cite_name="main_model",
        model_name=model_name,
        url=model_url,
        api_key="local",
        temperature=0,
        timeout_seconds=180,
        max_output_tokens=2048,
        context_window_tokens=16384,
    )
    return AgentRunInfo(
        query=query,
        model_config_list=[model_config],
        observer=MessageObserver(lang="zh"),
        agent_config=agent_config,
        mcp_host=[mcp_url],
        stop_event=threading.Event(),
        mcp_tool_timeout_seconds=180.0,
        mcp_request_timeout_seconds=60.0,
    )


async def run(query, model_url, model_name, mcp_url, trace_path, constrained=True):
    info = build_run_info(query, model_url, model_name, mcp_url, constrained)
    rows = [{"type": "question", "text": query, "runtime":"Nexent SDK agent_run",
             "model": model_name, "model_url":model_url, "mcp_url":mcp_url,
             "decoding":"llama.cpp constrained action" if constrained else "free",
             "skills":[s.content["name"] for s in info.agent_config.context_items]}]
    answer = ""
    with local_bridge(model_url) if constrained else nullcontext(model_url) as address:
        info.model_config_list[0].url=address
        async for chunk in agent_run(info):
            if not chunk:
                continue
            event = json.loads(chunk) if isinstance(chunk, str) else chunk
            rows.append(event)
            if event.get("type") == "final_answer":
                if event.get("answer_phase") == "complete":
                    answer = event.get("accepted_answer") or event.get("content") or answer
                else:
                    answer += event.get("content", "")
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf8")
    if any(r.get("type") == "error" for r in rows) or not answer.strip():
        raise RuntimeError(f"Nexent运行未成功，见{trace_path}")
    if not any("tool" in r.get("type","") or r.get("tool_name") for r in rows):
        raise RuntimeError(f"没有实际工具执行记录，不能验收。见{trace_path}")
    return answer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", required=True)
    ap.add_argument("--model-url", default="http://127.0.0.1:8099/v1")
    ap.add_argument("--model-name", default="qwen2.5-1.5b-q4km.gguf")
    ap.add_argument("--mcp-url", default="http://127.0.0.1:8776/mcp")
    ap.add_argument("--out", default=str(ROOT / "evidence" / "nexent" / "trace.jsonl"))
    ap.add_argument("--free-decoding",action="store_true",help="Use ordinary model decoding instead of llama.cpp GBNF")
    args = ap.parse_args()
    answer = asyncio.run(run(args.query, args.model_url, args.model_name, args.mcp_url, Path(args.out), not args.free_decoding))
    print("\n=== 最终答复 ===\n" + answer)


if __name__ == "__main__":
    main()
