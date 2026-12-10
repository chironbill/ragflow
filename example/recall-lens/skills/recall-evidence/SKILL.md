---
name: recall-evidence
description: 召回取证。用于官方召回报告、版本数量与法规证据的核验。
allowed-tools: [search_recall, fetch_evidence]
tags: [recall, evidence]
---

# 召回取证

先识别NHTSA召回编号或零件关键词。编号存疑调用search_recall；只有一个明确匹配时采用。调用fetch_evidence并传截止日（如有），保存工具返回的receipt。不能将API数量冒充特定日期的申报记录。
