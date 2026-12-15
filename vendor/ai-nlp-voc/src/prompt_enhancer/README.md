# prompt_enhancer — LLM Prompt 增强器

## 一句话定位

为 VOC 打标的 LLM 调用动态构建高质量 Prompt，负责从标签字典中选取高 ROI 字段、按质量分层加载、管理 token 预算。

## 模块职责

| 文件 | 职责 |
|---|---|
| `field_selector.py` | 从字典中选择最相关字段（ROI 排序）|
| `prompt_formatter.py` | 将选中字段格式化为 LLM system prompt |
| `tiered_loader.py` | 按质量等级（P0/P1/P2）分层加载候选标签 |
| `token_budget_manager.py` | 控制 prompt token 上限，防止截断 |

## 在整体链路中的位置

```
标签字典 → prompt_enhancer → LLM（DeepSeek/Kimi）→ 结构化标签输出
```

## 相关文档

- 打标工作流：`docs/workflows/workflow-voc-auto-labeling-governance-stable.md`
- 标签字典：`system_data/main_dim/output/dictionaries/dim_tag_v6.3_final_v2.csv`
