# voc_labeling_service — VOC 自动打标 REST API 服务

## 一句话定位

提供**租户隔离的异步 VOC 打标控制面**，接收评论输入、调用 LLM provider（DeepSeek/Kimi）、返回结构化标签结果，支持生产级的并发、幂等、审计和质量门禁。

## 模块职责

| 模块 | 职责 |
|---|---|
| `api/` | FastAPI 路由（dictionaries/health/inputs/jobs/results/reviews）|
| `contracts/` | Pydantic 输入输出合同、字典版本、错误类型 |
| `ingest/` | 输入接收与准入 |
| `jobs/` | 异步 Job 模型、幂等队列、PostgreSQL 持久化 |
| `worker/` | 消费 Job 队列、调用 provider、写结果 |
| `quality/` | 打标结果质量评估与门禁 |
| `security/` | 审计日志 |
| `ops/` | 运维工具（预检、授权、任务 12i 专项）|
| `runtime/` | 服务启动/组合/配置（api_main / worker_main）|
| `spu_vsi/` | SPU 维度情感指数（SPU-VSI）评分模块 |
| `result_store.py` | 结果存储接口 |
| `release_registry.py` | 字典版本注册表 |
| `ports.py` | 外部依赖端口定义 |

## 启动方式

```bash
# API 服务
voc-labeling-api

# Worker（消费打标队列）
voc-labeling-worker
```

## 关键配置

运行时配置见 `deploy/voc-labeling-service/config/runtime-config.tencent-evaluation.json`
字典版本见 `deploy/voc-labeling-service/config/dictionary-release.json`

## 相关文档

- 完整 API 设计：`docs/superpowers/plans/2026-07-13-voc-labeling-rest-api/`
- 部署运行手册：`docs/superpowers/plans/2026-07-13-voc-labeling-rest-api/11-concurrent-api-solution-and-runbook.md`
- SPU-VSI 评分报告：`docs/reports/spu-vsi-v1/`
