#!/usr/bin/env python3
"""
sample_for_annotation.py — Ground Truth 人工标注抽样工具 (Phase 8 C-01)

分层抽样 300 条（zendesk 100 + trustpilot 100 + amazon 100），
输出 annotation_batch1.csv 供人工标注使用。

用法：
    python sample_for_annotation.py --input <filtered.jsonl> --output annotation_batch1.csv
"""

import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path


def classify_source(data_source: str) -> str:
    src = str(data_source).lower()
    if "zendesk" in src: return "zendesk"
    if "trustpilot" in src: return "trustpilot"
    if "amazon" in src or "amz" in src or "momcozy" in src: return "amazon"
    if "reddit" in src: return "reddit"
    return "other"


def main():
    parser = argparse.ArgumentParser(description="Ground Truth 标注抽样")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default="annotation_batch1.csv")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--quota-zendesk",    type=int, default=100)
    parser.add_argument("--quota-trustpilot", type=int, default=100)
    parser.add_argument("--quota-amazon",     type=int, default=100)
    args = parser.parse_args()

    random.seed(args.seed)
    quotas = {"zendesk": args.quota_zendesk, "trustpilot": args.quota_trustpilot, "amazon": args.quota_amazon}

    # 读取并分组（只取有标签、有文本的记录）
    buckets = defaultdict(list)
    total = 0
    with open(args.input) as f:
        for line in f:
            line = line.strip()
            if not line: continue
            try:
                rec = json.loads(line)
            except: continue
            total += 1
            text = str(rec.get("text","") or rec.get("review_text","")).strip()
            if len(text.split()) < 5: continue
            src = classify_source(rec.get("data_source","") or rec.get("source",""))
            if src in quotas:
                buckets[src].append(rec)

    print(f"总记录: {total:,}")
    for src, recs in buckets.items():
        print(f"  {src}: {len(recs):,} 有效记录")

    # 分层抽样
    sampled = []
    for src, quota in quotas.items():
        pool = buckets.get(src, [])
        chosen = random.sample(pool, min(quota, len(pool)))
        for rec in chosen:
            sampled.append({"source": src, "record": rec})
        print(f"  抽样 {src}: {len(chosen)} 条")

    # 输出 CSV
    fieldnames = [
        "batch", "source", "review_id", "text", "product_line", "data_source",
        "existing_labels",            # LLM 已打的标签（供参考）
        "human_labels",               # 标注者填写
        "annotator",                  # 标注者姓名
        "verify_date",                # 标注日期
        "human_verified",             # 固定填 TRUE
        "notes"                       # 备注/争议
    ]

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for item in sampled:
            rec = item["record"]
            # 提取现有标签
            labels_raw = rec.get("labels", rec.get("tags", []))
            if isinstance(labels_raw, list):
                existing = "; ".join([
                    str(lb.get("tag_id","") if isinstance(lb,dict) else lb)
                    for lb in labels_raw[:10]
                ])
            else:
                existing = str(labels_raw)[:200]

            text = str(rec.get("text","") or rec.get("review_text","")).strip()[:500]

            writer.writerow({
                "batch": "batch1",
                "source": item["source"],
                "review_id": rec.get("review_id", rec.get("id","")),
                "text": text,
                "product_line": rec.get("product_line",""),
                "data_source": rec.get("data_source", rec.get("source","")),
                "existing_labels": existing,
                "human_labels": "",       # 待标注者填写
                "annotator": "",
                "verify_date": "",
                "human_verified": "",     # 填写后改为 TRUE
                "notes": ""
            })

    print(f"\n✅ 已生成标注文件: {output_path} ({len(sampled)} 条)")
    print("\n📋 标注说明:")
    print("  1. 在 human_labels 列填写正确标签（用分号分隔，参考 existing_labels）")
    print("  2. 在 annotator 列填写标注者姓名")
    print("  3. 在 verify_date 列填写标注日期（YYYY-MM-DD）")
    print("  4. 确认无误后在 human_verified 列填写 TRUE")
    print("  5. 有争议的在 notes 列记录")


if __name__ == "__main__":
    main()
