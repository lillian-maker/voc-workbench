#!/usr/bin/env python3
"""
layered_spot_check.py — 分层横断 Spot Check 机制 (Phase 8 B-03)

按数据源 × 标签类别 16 维度抽样，Kimi 判官评估每个 tag 是否有文本支撑。

用法：
    python layered_spot_check.py --input <filtered.jsonl> --output <spot_check.json> [--dry-run]
"""

import argparse
import json
import os
import random
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

# 分层配置
SOURCE_QUOTAS = {
    "zendesk":           100,   # 质量最差，必做
    "trustpilot":         60,   # 多语言混入风险
    "amazon_momcozy":     60,   # 主力数据源
    "amazon_competitor":  60,   # 竞品语境
    "reddit":             20,   # UGC 特殊风格
}

# 标签类别分层比例
TAG_CATEGORY_RATIOS = {
    "GEN":   0.40,   # 通用标签，误打重灾区
    "AIPL":  0.30,   # 旅程标签，容易过度推断
    "SRV":   0.20,   # 服务类，相对客观
    "PERSONA": 0.10, # 画像标签，规则明确
}

def classify_tag(tag_id: str) -> str:
    """按 tag_id 前缀分类"""
    tid = str(tag_id).upper()
    if any(tid.startswith(p) for p in ["TAG_GEN", "TAG_BP_NEW", "TAG_CL_NEW", "TAG_SA_NEW", "TAG_MN_NEW", "TAG_FE_NEW", "TAG_SM_NEW"]):
        return "GEN"
    if any(tid.startswith(p) for p in ["TAG_A_", "TAG_I_", "TAG_P1_", "TAG_P2_", "TAG_L1_", "TAG_L2_", "TAG_L3_"]):
        return "AIPL"
    if any(tid.startswith(p) for p in ["TAG_SRV", "TAG_ZEN"]):
        return "SRV"
    if any(tid.startswith(p) for p in ["TAG_PERSONA", "TAG_WHO", "TAG_WHY", "TAG_P_"]):
        return "PERSONA"
    return "GEN"  # 默认归 GEN

def classify_source(data_source: str) -> str:
    """标准化数据源名"""
    src = str(data_source).lower()
    if "zendesk" in src:
        return "zendesk"
    if "trustpilot" in src:
        return "trustpilot"
    if "reddit" in src:
        return "reddit"
    if "momcozy" in src and "competitor" not in src:
        return "amazon_momcozy"
    if "amazon" in src or "amz" in src:
        return "amazon_competitor"
    return "other"

def extract_labels(record: dict) -> list[dict]:
    """从记录中提取标签列表"""
    labels = []
    # 支持多种字段格式
    for field in ["labels", "tags", "tag_ids", "voc_tags"]:
        val = record.get(field)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, dict):
                    labels.append(item)
                elif isinstance(item, str) and item.strip():
                    labels.append({"tag_id": item, "confidence": 1.0})
            break
        elif isinstance(val, str) and val.strip():
            for tid in val.split(","):
                tid = tid.strip()
                if tid:
                    labels.append({"tag_id": tid, "confidence": 1.0})
            break
    return labels

def stratified_sample(records: list, source: str, total_quota: int) -> list:
    """对单个数据源按标签类别分层抽样"""
    # 按标签类别分桶
    buckets = defaultdict(list)
    for rec in records:
        labels = extract_labels(rec)
        for lbl in labels:
            cat = classify_tag(lbl.get("tag_id",""))
            buckets[cat].append({"record": rec, "label": lbl, "category": cat})

    sampled = []
    for cat, ratio in TAG_CATEGORY_RATIOS.items():
        quota = max(1, int(total_quota * ratio))
        pool = buckets.get(cat, [])
        if pool:
            chosen = random.sample(pool, min(quota, len(pool)))
            sampled.extend(chosen)

    return sampled[:total_quota]


def call_kimi_judge(samples: list, api_key: str = None) -> list:
    """
    调用 Kimi 判官评估每个 tag 是否有原文支撑。
    dry-run 模式返回 mock 结果。
    """
    if not api_key:
        # dry-run: mock 结果
        results = []
        for s in samples:
            results.append({
                **s,
                "judge": "mock",
                "accepted": random.random() > 0.3,
                "reason": "mock evaluation - dry run mode"
            })
        return results

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key, base_url="https://api.moonshot.cn/v1")
    except ImportError:
        print("⚠️  openai package not installed, using mock mode", file=sys.stderr)
        return call_kimi_judge(samples, api_key=None)

    results = []
    batch_size = 10
    for i in range(0, len(samples), batch_size):
        batch = samples[i:i+batch_size]
        items_str = "\n".join([
            f"{j+1}. tag_id={b['label']['tag_id']} | tag_cn={b['label'].get('tag_cn','')} | text=\"{str(b['record'].get('text',''))[:200]}\""
            for j, b in enumerate(batch)
        ])
        prompt = f"""你是一名 NLP 标注质量审核专家。判断以下每个标签是否有原文支撑。

规则：
- accepted: 原文中有明确的证据支撑该标签的含义
- rejected: 原文中没有直接证据，是推断或幻觉

每行输出格式（严格JSON数组）：
[{{"idx":1,"accepted":true,"reason":"..."}}, ...]

待评估条目：
{items_str}

注意：只输出JSON数组，不要其他内容。"""

        try:
            resp = client.chat.completions.create(
                model="moonshot-v1-8k",
                messages=[{"role":"user","content":prompt}],
                temperature=0.1,
            )
            content = resp.choices[0].message.content.strip()
            judgments = json.loads(content)
            for j, b in enumerate(batch):
                jud = next((x for x in judgments if x.get("idx")==j+1), {})
                results.append({**b, "judge":"kimi", "accepted":jud.get("accepted",False), "reason":jud.get("reason","parse_error")})
        except Exception as e:
            for b in batch:
                results.append({**b, "judge":"kimi_error", "accepted":False, "reason":str(e)})
        time.sleep(0.5)

    return results


def main():
    parser = argparse.ArgumentParser(description="分层 Spot Check")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default="layered_spot_check_result.json")
    parser.add_argument("--report", default="layered_spot_check_report.md")
    parser.add_argument("--dry-run", action="store_true", help="不调 LLM，使用 mock 结果")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    random.seed(args.seed)
    api_key = None if args.dry_run else os.environ.get("MOONSHOT_API_KEY") or os.environ.get("KIMI_API_KEY")

    # 读取数据，按数据源分组
    print(f"读取数据: {args.input}")
    source_records = defaultdict(list)
    total = 0
    with open(args.input) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except:
                continue
            total += 1
            src = classify_source(rec.get("data_source","") or rec.get("source",""))
            if extract_labels(rec):  # 只取有标签的
                source_records[src].append(rec)

    print(f"总记录: {total:,} | 有标签记录: {sum(len(v) for v in source_records.values()):,}")
    for src, recs in source_records.items():
        print(f"  {src}: {len(recs):,}")

    # 分层抽样
    all_samples = []
    for src, quota in SOURCE_QUOTAS.items():
        recs = source_records.get(src, [])
        if not recs:
            print(f"  ⚠️  {src}: 无数据，跳过")
            continue
        samples = stratified_sample(recs, src, quota)
        for s in samples:
            s["source"] = src
        all_samples.extend(samples)
        print(f"  {src}: 抽样 {len(samples)} 条")

    print(f"\n总抽样: {len(all_samples)} 条，开始判官评估...")
    if args.dry_run:
        print("  [DRY-RUN 模式，使用 mock 结果]")

    # 判官评估
    results = call_kimi_judge(all_samples, api_key)

    # 统计
    matrix = defaultdict(lambda: {"accepted":0,"rejected":0,"total":0})
    for r in results:
        src = r.get("source","unknown")
        cat = r.get("category","GEN")
        key = f"{src}::{cat}"
        matrix[key]["total"] += 1
        if r.get("accepted"):
            matrix[key]["accepted"] += 1
        else:
            matrix[key]["rejected"] += 1

    # 保存结果
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w") as f:
        json.dump({"samples": results, "matrix": dict(matrix)}, f, ensure_ascii=False, indent=2)
    print(f"\n✅ 结果保存: {args.output}")

    # 生成 Markdown 报告
    lines = ["# 分层 Spot Check 报告\n", f"- 总抽样: {len(all_samples)} 条\n", f"- 判官: {'mock(dry-run)' if args.dry_run else 'Kimi'}\n\n"]
    lines.append("## 16 维度精度矩阵\n\n")
    lines.append("| 数据源 | 标签类别 | 样本 | 通过 | 拒绝 | Precision |\n")
    lines.append("|---|---|---:|---:|---:|---:|\n")

    source_totals = defaultdict(lambda: {"accepted":0,"total":0})
    for key, v in sorted(matrix.items()):
        src, cat = key.split("::")
        prec = v["accepted"]/max(v["total"],1)
        flag = "✅" if prec>=0.80 else ("⚠️" if prec>=0.70 else "🔴")
        lines.append(f"| {src} | {cat} | {v['total']} | {v['accepted']} | {v['rejected']} | {flag} {prec:.2f} |\n")
        source_totals[src]["accepted"] += v["accepted"]
        source_totals[src]["total"] += v["total"]

    lines.append("\n## 数据源汇总\n\n")
    lines.append("| 数据源 | 样本 | Precision | 阈值 | 判定 |\n")
    lines.append("|---|---:|---:|---|---|\n")
    thresholds = {"zendesk":0.75,"trustpilot":0.80,"amazon_momcozy":0.85,"amazon_competitor":0.85,"reddit":0.80}
    for src, v in sorted(source_totals.items()):
        prec = v["accepted"]/max(v["total"],1)
        thr = thresholds.get(src, 0.80)
        flag = "✅ PASS" if prec>=thr else "🔴 FAIL"
        lines.append(f"| {src} | {v['total']} | {prec:.3f} | ≥{thr} | {flag} |\n")

    with open(args.report, "w") as f:
        f.writelines(lines)
    print(f"✅ 报告保存: {args.report}")


if __name__ == "__main__":
    main()
