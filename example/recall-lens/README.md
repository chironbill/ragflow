# 召回镜｜初赛技术附件

新电脑优先阅读[工作台使用说明](工作台使用说明.md)。Windows可用 `py -3.11 install.py tools` 创建本地环境，再运行 `py -3.11 demo.py check`。完整模型准备与Web复核分别见说明的SDK和工作台章节。

面向汽车及零部件制造业，核对美国NHTSA公开召回申报的历次归档、数量差异和法规出处。以25E051和24V935为验证范围。10份原件来自NHTSA与美国政府出版局GovInfo，文件地址见 `catalog.json`，逐份在线下载比对的结果见 `evidence/source-check.json`。

## 本机使用

在项目目录打开PowerShell。在已准备好环境的原工作区，可以直接运行以下命令。标准输出出现 `26/26 passed` 和 `LIVE MCP PASS` 后，再运行问答。

```powershell
python demo.py check
python demo.py ask '请核对25E051的各版数量、差值和出处。'
python demo.py accept
python demo.py view
```

复核台地址为 `http://127.0.0.1:8775`。用浏览器打开，输入 `25E051`，检查607、613、差值+6和各来源链接。输入 `24V935` 并选择截止日 `2024-12-20`，检查申报数量694304。点击“Nexent SDK问答轨迹”可以查看已通过的四组问答。新运行记录写入 `runs/`。按Ctrl+C结束查看器。

## 在新电脑准备环境

```powershell
py -3.11 -m venv .venv
& .venv/Scripts/python.exe -m pip install -r requirements.txt
py -3.11 -m venv .sdk
git clone https://github.com/ModelEngine-Group/nexent.git
git -C nexent checkout 42db9eeb6d7e5606e38db5efcec76ad4c349bdbc
& .sdk/Scripts/python.exe -m pip install -c sdk-constraints.txt ./nexent/sdk
& .sdk/Scripts/python.exe -m pip check
```

从[llama.cpp b13098](https://github.com/ggml-org/llama.cpp/releases/tag/b13098)下载Windows CPU版本，解压到 `runtime/llama/`。从[Qwen官方发布页](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/blob/main/qwen2.5-1.5b-instruct-q4_k_m.gguf)下载Q4_K_M权重，保存为 `runtime/qwen2.5-1.5b-q4km.gguf`。核对SHA-256为 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`。如已有文件，也可设置 `RECALL_LLAMA_SERVER`、`RECALL_MODEL` 为完整路径。运行 `& .venv/Scripts/python.exe demo.py accept`。模型文件约1.12GB，按官方来源单独准备。

原件重下载与OCR检查由 `check_sources.py`、`ocr_check.py` 执行。OCR需另装 `requirements-ocr.txt` 中的依赖，首次使用需要下载OCR模型。

## Nexent工作台部署

按[中文部署文档](https://modelengine-group.github.io/nexent/zh/quick-start/installation.html)用Docker Compose安装官方工作台，从官方源码执行 `bash deploy.sh docker`。已经在临时Linux运行器部署官方v2.9.1，并验证模型注册、真实知识库索引、Agent和三个Skills导入、MCP调用以及四条完整问答。Web原始轨迹和页面截图在 `evidence/workbench/`。临时实例随验证结束释放，独立部署按[工作台使用说明](工作台使用说明.md)执行。

1. 在业务服务宿主启动MCP，使工作台后端能访问它。若Docker Desktop经宿主访问，运行 `python mcp_server.py --host 0.0.0.0 --port 8776`，并在MCP仓库注册 `recall-lens`、`http://host.docker.internal:8776/mcp`。Linux Docker可用容器服务名或由管理员配置的宿主地址，按实际地址更新Agent配置。
2. 在“模型配置”登记可访问的OpenAI兼容对话端点。使用随附的小模型方案时，先启动llama.cpp，再用 `python model_bridge.py --port 8100` 提供受约束的端点。如从容器访问，按需要绑定宿主可达接口，且仅对部署网络开放。模型ID为 `qwen2.5-1.5b-q4km.gguf`。
3. 在“Agent仓库”导入 `nexent/recall-lens-agent.zip`。确认对话模型及4个MCP工具已绑定，3个技能均启用。可将 `knowledge/召回证据索引.md` 上传至工作台知识库供人工检索，业务判定使用MCP直连的同源索引。若启用工作台向量检索，在目标租户另配向量模型。
4. 用 `evidence/workbench/acceptance.json` 的4道题对照校验。随包同时留存官方Web页面截图和SDK真实轨迹，二者文件路径独立。

## 文件与来源

| 路径 | 用途 |
|---|---|
| `nexent/agent.json`、`nexent/recall-lens-agent.zip` | 官方导入格式与内嵌Skill包 |
| `skills/` | 召回取证、版本比较、标准对齐 |
| `data/raw/`、`knowledge/` | 原件、证据图页、异构索引、知识图谱和候选属性 |
| `mcp_server.py`、`engine.py`、`ontology.py` | 工具、同源回执与版本判定、可审计本体演进 |
| `accept_sdk.py`、`evidence/nexent/` | 官方SDK的四组逐题断言与原始轨迹 |
| `ragflow-mcp.json` | 对照RAGFlow上游 `example/mcp/parallel_search.json` 编写的接入示例 |

演示本体演进时运行 `python ontology.py list`。审核一项真实字段可运行 `python ontology.py review Model --reviewer 审核人`，撤销增加 `--revoke`。批准的候选参与下一次证据查询，撤销后停止投影，审核历史保存在 `state/schema.db`。两宗实案的验证覆盖证据一致性，尚无大样本业务效率测量。

开发基线使用[Nexent GitHub官方源码](https://github.com/ModelEngine-Group/nexent)，也核对了[GitCode官方镜像](https://gitcode.com/ModelEngine/nexent)的可访问性。工作台、MCP、Skills和导入流程参考[中文教程](https://modelengine-group.github.io/nexent/zh/user-guide/home-page.html)与[英文教程](https://modelengine-group.github.io/nexent/en/user-guide/home-page.html)。独立示例适配[RAGFlow](https://github.com/infiniflow/ragflow)的MCP配置。
