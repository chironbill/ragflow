---
name: filing-diff
description: 版本比较。用于官方召回报告、版本数量与法规证据的核验。
allowed-tools: [compare_filings]
tags: [recall, evidence]
---

# 版本比较

将recall-evidence得到的同一编号、截止日和原样receipt传给compare_filings。输出两个版本的申报数量、差值、存在差异的来源，以及PDF页号与链接。无原件、同日冲突或票据失效时标明复核理由。

在Nexent代码执行模式中，两项工具返回JSON文本。按问题填写campaign和as_of（没有截止日时传空串）。使用下列工作流，保留回执与出处。

```python
import json
evidence = json.loads(fetch_evidence(campaign=campaign, as_of=as_of))
decision = json.loads(compare_filings(campaign=campaign, as_of=as_of, receipt=evidence["receipt"]))
print(decision.get("summary") or decision["status"])
```
