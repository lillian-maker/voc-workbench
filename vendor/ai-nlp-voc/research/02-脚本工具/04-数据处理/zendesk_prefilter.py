#!/usr/bin/env python3
"""
zendesk_prefilter.py — Zendesk 空内容前置过滤 (Phase 8 B-01)

过滤规则：
1. "Conversation with Web User" 开头的空内容记录
2. 文本 < 5 个有效词
3. 非英文（> 50% 非 ASCII 字符）

用法：
    python zendesk_prefilter.py --input <input.jsonl> --output <output.jsonl> [--stats-only]
"""

import argparse
import json
import re
import sys
from pathlib import Path


def is_labelable(record: dict) -> tuple[bool, str]:
    """
    判断记录是否可打标。
    返回 (True/False, 过滤原因)
    """
    text = str(record.get("text", "") or record.get("review_text", "") or "").strip()

    # 规则1：空内容或纯会话头
    if re.match(r"^Conversation with Web User", text, re.IGNORECASE):
        return False, "empty_web_user_header"

    # 规则2：文本太短（< 5 个有效词）
    words = [w for w in text.split() if len(w) > 1]
    if len(words) < 5:
        return False, "too_short"

    # 规则3：非英文（超过 50% 非 ASCII 字符）
    if len(text) > 0:
        non_ascii = sum(1 for c in text if ord(c) > 127)
        if non_ascii / len(text) > 0.5:
            return False, "non_english"

    # 规则4：纯数字/符号（无语义）
    if re.match(r"^[\d\s\W]+$", text):
        return False, "no_semantic_content"

    return True, ""


def main():
    parser = argparse.ArgumentParser(description="Zendesk 空内容前置过滤")
    parser.add_argument("--input", required=True, help="输入 JSONL 文件")
    parser.add_argument("--output", help="输出 JSONL 文件（过滤后）")
    parser.add_argument("--stats-only", action="store_true", help="仅输出统计，不写文件")
    parser.add_argument("--source-filter", default="zendesk", help="只过滤指定数据源（默认 zendesk）")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"ERROR: 输入文件不存在: {input_path}", file=sys.stderr)
        sys.exit(1)

    stats = {
        "total": 0,
        "target_source": 0,
        "passed": 0,
        "filtered": 0,
        "filter_reasons": {}
    }

    output_lines = []

    with open(input_path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            stats["total"] += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue

            data_source = str(record.get("data_source", "") or record.get("source", "")).lower()

            # 非目标数据源直接通过
            if args.source_filter and args.source_filter.lower() not in data_source:
                output_lines.append(line)
                stats["passed"] += 1
                continue

            stats["target_source"] += 1
            ok, reason = is_labelable(record)
            if ok:
                output_lines.append(line)
                stats["passed"] += 1
            else:
                stats["filtered"] += 1
                stats["filter_reasons"][reason] = stats["filter_reasons"].get(reason, 0) + 1

    # 统计输出
    filter_rate = stats["filtered"] / max(stats["target_source"], 1) * 100
    print(f"\n{'='*50}")
    print(f"Zendesk 前置过滤统计")
    print(f"{'='*50}")
    print(f"总记录数:          {stats['total']:>8,}")
    print(f"目标数据源记录:    {stats['target_source']:>8,}")
    print(f"通过过滤:          {stats['passed']:>8,}")
    print(f"被过滤:            {stats['filtered']:>8,}")
    print(f"过滤率:            {filter_rate:>7.1f}%")
    print(f"\n过滤原因分布:")
    for reason, count in sorted(stats["filter_reasons"].items(), key=lambda x: -x[1]):
        pct = count / max(stats["target_source"], 1) * 100
        print(f"  {reason:<30} {count:>6,} ({pct:.1f}%)")

    # 合理性判断
    if 20 <= filter_rate <= 60:
        print(f"\n✅ 过滤率 {filter_rate:.1f}% 在合理区间（20-60%）")
    elif filter_rate < 20:
        print(f"\n⚠️  过滤率 {filter_rate:.1f}% 偏低，可能未覆盖所有空内容模式")
    else:
        print(f"\n⚠️  过滤率 {filter_rate:.1f}% 偏高，检查规则是否过于严格")

    if not args.stats_only and args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w") as f:
            f.write("\n".join(output_lines))
            if output_lines:
                f.write("\n")
        print(f"\n✅ 已写入: {output_path} ({len(output_lines):,} 条)")


if __name__ == "__main__":
    main()
