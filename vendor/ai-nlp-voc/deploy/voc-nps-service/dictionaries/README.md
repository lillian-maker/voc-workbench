# dictionaries/ — 构建管道运行时副本

此目录保留 5 个 dim CSV 的运行时副本，供 `build_voc_api_playbooks.py`、
`run_voc_v651_unified_offline_candidate_gate.py`、`FakeGatePaths.default()` 等
脚本和测试直接引用。

**权威来源**（版本管理、SHA256 和来源记录）为：

```
system_data/main_dim/output/dictionaries/dim_tag_v6.5_final.csv
system_data/main_dim/output/dictionaries/dim_persona_v1.csv
system_data/main_dim/output/dictionaries/dim_voc_sentiment_v1.csv
system_data/dim_data/brand/dim_brand.csv
system_data/dim_data/product/dim_spu_enriched.csv
```

固定 SHA256 见 `scripts/build_voc_api_playbooks.py`。此目录只允许上述 5 个
CSV；构建器会拒绝并在同步模式移除不在白名单中的遗留 CSV。
