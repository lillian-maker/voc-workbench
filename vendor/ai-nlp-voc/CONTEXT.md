# VOC 项目领域词汇

本文只定义跨业务线都必须一致理解的领域词。运行状态、数字和生产证据仍以带日期的 current-state 文档与证据收据为准。

## Project line（项目线）

可以独立导航、验证和回滚的一组能力。每条项目线必须有明确入口、核心实现、配置、验证路径和副作用等级。

## Entrypoint（入口）

调用者进入一条项目线的稳定路径。可以是 console script、Python 脚本、SQL、配置合同或正式 workflow。`tmp/`、`drafts/`、`outputs/` 与 `system_data/` 不能作为 canonical 入口。

## Source lane（来源线）

把 Zendesk、Meltwater、Reddit、TikTok 等外部来源转换为可治理 VOC 输入的链路。来源线负责 schema、去重、来源身份、隐私和可追溯性，不负责直接批准生产写入。

## Labeling lane（打标线）

把已治理输入与固定字典合同转换为标签结果的链路。它包括候选选择、provider 调用、结果标准化、预算和质量门禁。

## Serving lane（消费线）

把已批准的标签事实提供给 PostgreSQL、物化视图、Superset dataset、chart 和 dashboard 的链路。

## Dictionary contract（字典合同）

一次打标或消费可以使用的标签闭集、版本、SHA-256、映射关系与发布状态。local、batch 和 production 字典身份必须分开陈述。

## Evidence lane（证据线）

保存输入指纹、执行政策、授权、运行结果、质量判定、回滚信息和证据等级的链路。证据文件不是运行入口，也不能因为位于 `tmp/` 就自动判定为可删除。

## Effect class（副作用等级）

入口可能产生的最大效果：

- `pure-local`：只读本地文件或只在内存计算。
- `local-artifact-write`：只写本地产物。
- `external-read`：读取数据库、远端文件或生产系统。
- `external-write`：写数据库、对象存储或远端元数据。
- `provider-call`：调用会产生外部结果或费用的模型 provider。
- `deployment`：改变运行中的服务、镜像、进程或基础设施。

后四类必须有精确授权；本地测试通过不能提升为远端或生产证据。

## Current-state source（当前状态事实源）

带捕获时间、证据等级和副作用声明的当前状态文档。历史报告、README 中的旧数字和 Graphify/Understand 分析快照不能自动覆盖它。

## Compatibility shim（兼容入口）

在脚本迁入可导入模块后，保留旧命令路径的薄入口。兼容入口只做参数转交，不复制领域实现。

## Artifact lifecycle（产物生命周期）

对文件的保存规则：

- `ephemeral`：缓存、临时下载、可再生成构建物。
- `evidence`：hash-bound 运行收据、授权、质量结果。
- `deliverable`：对用户或系统交付的报告、包、演示。
- `local-data`：大型原始或派生数据，默认不进入 Git。
- `archive`：已退出活跃入口但仍有唯一历史价值的资产。

只有 `ephemeral` 且具备重建方式、无活跃引用、无打开句柄、无唯一内容时，才进入可恢复清理。
