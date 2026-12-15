---
paths:
  - "src/voc_labeling_service/**"
  - "src/voc_nps_service/**"
  - "src/voc_dictionary/**"
  - "src/prompt_enhancer/**"
  - "tests/test_voc_*"
  - "migrations/**"
---

# 服务与契约边界（触碰 src/ 或 migrations/ 时加载）

## 角色边界
- **contracts-agent**：只改 `src/*/contracts/**`、`src/*/ports.py`。不改实现。
- **service-agent**：只改本域实现，**不改契约**。发现契约不足 → 登记，不改。

## 契约变更的铁律
**契约变更必须先行且独立于实现。** 原因不是洁癖，是可验证性：
契约和实现一起改时，没有任何一个时刻能让测试告诉你哪个错了——
要么同时通过（说明不了任何事），要么同时失败（不知道怪谁）。

正确顺序：改契约 → 跑契约测试确认接口自洽 → 冻结 → 再改实现。

## 不可自行改动的身份守卫
- `ACCEPTED_RELEASE_IDS` 及任何计数断言
- release 的 digest / SHA 声明
- `VOC_LABELING_RUNTIME_FACTORY` 的绑定关系

改这些属于 🔴，必须走 `DECISIONS_PENDING.md`。

## 已知的两个静默陷阱
1. **配置双副本漂移**：`configs/` 与 `deploy/*/config/` 是两份，后者会被镜像进 playbook。改一份不改另一份会静默改变部署行为。
2. **双 digest 隐患**：仓库副本与线上声明的 digest 可能不同而 tags 内容逐字节相同。若从仓库副本重建，会**静默改掉客户端 pin 的 digest**。

## 数据库与队列
- PostgreSQL lease + `SKIP LOCKED` 保证同一 delivery 只被一个实例领取——不要引入第二套并发机制。
- 迁移只增不改：已有 migration 文件不可编辑，只能新增。
