"""增量打标（Phase 1.3 - Step 2）

对 v3.3 未覆盖的数据（Momcozy + 未匹配记录）使用关键词匹配进行增量打标。
加载 V3.0 标签字典（409 标签），执行关键词匹配 + 否定词检测。
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Any, Iterable, Iterator, Optional

import pandas as pd


RESEARCH_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TAG_DICTIONARY_PATH = (
    RESEARCH_ROOT / "03-数据资产/原种子标签/SGCS_标签字典_VOC标签大宽表V3.0_v1.xlsx"
)
DEFAULT_OUTPUT_DIR = RESEARCH_ROOT / "04-输出结果/unified_labeling"
DEFAULT_HIGH_QUALITY_PATH = DEFAULT_OUTPUT_DIR / "phase1_2_high_quality_voc.jsonl"
DEFAULT_UNMATCHED_PATH = DEFAULT_OUTPUT_DIR / "phase1_3_unmatched_samples.jsonl"
DEFAULT_TRANSCRIBED_PATH = DEFAULT_OUTPUT_DIR / "phase1_3_v33_transcribed.jsonl"
DEFAULT_INCREMENTAL_OUTPUT_PATH = DEFAULT_OUTPUT_DIR / "phase1_3_incremental_labeled.jsonl"
DEFAULT_MERGED_OUTPUT_PATH = DEFAULT_OUTPUT_DIR / "phase1_3_all_sources_labeled.jsonl"
DEFAULT_AUDIT_PATH = DEFAULT_OUTPUT_DIR / "phase1_3_audit.json"
WRITE_BLOCKED_EXIT_CODE = 3


@dataclass
class JsonlReadStats:
    rows_seen: int = 0
    rows_loaded: int = 0
    parse_errors: int = 0
    skipped_non_object: int = 0
    skipped_blank: int = 0


@dataclass
class IncrementalLabelStats:
    total_labeled: int = 0
    zero_tag: int = 0
    tag_counts: Counter[str] = field(default_factory=Counter)


# ── 标签加载 ──────────────────────────────────────────────────────

def parse_keywords(keyword_str: str) -> list[str]:
    """解析关键词字符串（逗号/换行分隔）"""
    if pd.isna(keyword_str) or not str(keyword_str).strip():
        return []
    result = []
    for part in re.split(r"[,;\n]", str(keyword_str)):
        kw = part.strip().lower()
        if kw and len(kw) >= 2:
            result.append(kw)
    return result


def load_tag_dictionary(path: Path = DEFAULT_TAG_DICTIONARY_PATH) -> list[dict]:
    """从 V3.0 Excel 加载全部标签"""
    sheets = {
        "01_通用标签主表": "general",
        "02_吸奶器": "breast_pump",
        "03_内衣服饰": "innerwear",
        "04_家居家纺": "home_textile",
        "05_母婴综合护理": "baby_care",
        "06_喂养电器": "feeding_appliance",
        "07_智能母婴电器": "smart_baby",
    }

    all_tags = []
    for sheet_name, sheet_key in sheets.items():
        df = pd.read_excel(path, sheet_name=sheet_name)
        for _, row in df.iterrows():
            tag_id = str(row.get("标签ID", "")).strip()
            if not tag_id:
                continue

            tag_en = str(row.get("VOC标签（英文）", "")).strip()
            tag_cn = str(row.get("VOC标签（中文）", "")).strip()
            aipl = str(row.get("AIPL节点", "")).strip()
            sentiment = str(row.get("情感极性", "")).strip().lower()

            kws = parse_keywords(row.get("英文关键词/典型表达", ""))
            consumer_kws = parse_keywords(row.get("消费者习惯关键词/原话短语", ""))

            # 适用品线/品类
            lines = parse_keywords(row.get("适用产品品线", ""))
            categories = parse_keywords(row.get("适用产品品类", ""))

            all_tags.append(
                {
                    "tag_id": tag_id,
                    "tag_en": tag_en,
                    "tag_cn": tag_cn,
                    "aipl_node": aipl,
                    "sentiment_preset": sentiment if sentiment in ["positive", "negative", "neutral"] else "neutral",
                    "keywords": kws,
                    "consumer_keywords": consumer_kws,
                    "all_keywords": kws + consumer_kws,
                    "applicable_lines": lines,
                    "applicable_categories": categories,
                    "sheet": sheet_key,
                }
            )

    print(f"  加载标签: {len(all_tags)} 个")
    return all_tags


# ── 关键词匹配引擎 ────────────────────────────────────────────────

NEGATION_WORDS = {
    "not", "no", "never", "none", "nobody", "nothing",
    "n't", "dont", "doesnt", "didnt", "wouldnt", "couldnt",
    "shouldnt", "wont", "cant", "isnt", "arent", "wasnt",
    "werent", "hasnt", "havent", "hadnt",
}


def _precompile_patterns(tags: list[dict]) -> dict[str, list[tuple[str, Optional[re.Pattern]]]]:
    """预编译所有标签关键词的正则表达式（大幅提升速度）"""
    compiled = {}
    for tag in tags:
        patterns = []
        for kw in tag["all_keywords"]:
            kw_lower = kw.lower()
            if len(kw_lower) >= 4:
                patterns.append((kw_lower, re.compile(r"\b" + re.escape(kw_lower) + r"\b")))
            else:
                patterns.append((kw_lower, None))
        compiled[tag["tag_id"]] = patterns
    return compiled


def _check_negation_fast(text_lower: str, keyword: str, window: int = 15) -> bool:
    """快速否定词检测"""
    idx = text_lower.find(keyword.lower())
    if idx < 0:
        return False
    prefix = text_lower[max(0, idx - window) : idx]
    return any(neg in prefix for neg in NEGATION_WORDS)


def match_tags(text: str, tags: list[dict], compiled_patterns: Optional[dict] = None) -> list[dict]:
    """对单条文本匹配所有标签（支持预编译模式）"""
    text_lower = text.lower()
    matches = []

    for tag in tags:
        patterns = compiled_patterns.get(tag["tag_id"], []) if compiled_patterns else []
        if not patterns:
            # 回退：动态编译
            patterns = []
            for kw in tag["all_keywords"]:
                kw_lower = kw.lower()
                if len(kw_lower) >= 4:
                    patterns.append((kw_lower, re.compile(r"\b" + re.escape(kw_lower) + r"\b")))
                else:
                    patterns.append((kw_lower, None))

        matched = False
        match_kw = ""

        for kw_lower, pattern in patterns:
            if pattern is None:
                if kw_lower in text_lower:
                    if not _check_negation_fast(text_lower, kw_lower):
                        matched = True
                        match_kw = kw_lower
                        break
            else:
                if pattern.search(text_lower):
                    if not _check_negation_fast(text_lower, kw_lower):
                        matched = True
                        match_kw = kw_lower
                        break

        if matched:
            confidence = min(0.3 + len(match_kw) * 0.05, 0.9)
            matches.append(
                {
                    "tag_id": tag["tag_id"],
                    "tag_en": tag["tag_en"],
                    "tag_cn": tag["tag_cn"],
                    "aipl_node": tag["aipl_node"],
                    "sentiment_preset": tag["sentiment_preset"],
                    "sentiment_calibrated": 1.0 if tag["sentiment_preset"] == "positive" else (-1.0 if tag["sentiment_preset"] == "negative" else 0.0),
                    "confidence": round(confidence, 2),
                }
            )

    return matches


# ── 辅助推断 ──────────────────────────────────────────────────────

def derive_aipl_stage(labels: list[dict]) -> str:
    """从标签推断主 AIPL 阶段"""
    if not labels:
        return ""
    nodes = [l["aipl_node"] for l in labels if l["aipl_node"]]
    if not nodes:
        return ""
    # 取频率最高的节点
    counter = Counter(nodes)
    return counter.most_common(1)[0][0]


def derive_sentiment(labels: list[dict], rating: Optional[float]) -> tuple[float, str]:
    """推断情感极性和校准方式"""
    if not labels:
        if rating is not None:
            if rating >= 4:
                return 1.0, "rating_derived"
            elif rating <= 2:
                return -1.0, "rating_derived"
            else:
                return 0.0, "rating_derived"
        return 0.0, "unknown"

    # 基于标签预设情感
    pos = sum(1 for l in labels if l["sentiment_preset"] == "positive")
    neg = sum(1 for l in labels if l["sentiment_preset"] == "negative")

    if pos > neg:
        return 1.0, "preset"
    elif neg > pos:
        return -1.0, "preset"
    else:
        return 0.0, "preset"


def derive_proxy_nps(labels: list[dict], sentiment: float, rating: Optional[float]) -> str:
    """推断 Proxy NPS"""
    if rating is not None:
        if rating >= 4:
            return "promoter"
        elif rating <= 2:
            return "detractor"
        else:
            return "passive"

    # 基于情感
    if sentiment >= 0.5:
        return "promoter"
    elif sentiment <= -0.5:
        return "detractor"
    return "passive"


def derive_persona(text: str, labels: list[dict], sentiment: float) -> str:
    """推断用户画像"""
    text_lower = text.lower()

    # 简单规则推断
    tag_ens = [l["tag_en"] for l in labels]

    if any(t in tag_ens for t in ["price_concern", "discount_hunting", "value_for_money"]):
        return "value_driven"
    if any(t in tag_ens for t in ["community_recommendation", "social_proof", "influencer_driven"]):
        return "community_driven"
    if any(t in tag_ens for t in ["quality_focus", "detailed_review", "comparison_shopping"]):
        return "quality_explorer"
    if any(t in tag_ens for t in ["gift_purchase", "first_time_buyer", "brand_loyal"]):
        return "systematic_planner"

    # 基于文本特征
    if "recommend" in text_lower or "suggest" in text_lower:
        if len(text) > 200:
            return "quality_explorer"
    if "price" in text_lower or "cheap" in text_lower or "expensive" in text_lower:
        return "value_driven"
    if "compare" in text_lower or "versus" in text_lower or "vs" in text_lower:
        return "quality_explorer"

    return "unclassified"


def detect_brands(text: str) -> tuple[list[str], bool]:
    """检测品牌提及"""
    text_lower = text.lower()

    brand_keywords = {
        "momcozy": ["momcozy"],
        "elvie": ["elvie"],
        "medela": ["medela"],
        "spectra": ["spectra"],
        "willow": ["willow"],
        "lansinoh": ["lansinoh"],
        "haakaa": ["haakaa"],
        "philips avent": ["philips avent", "avent"],
        "dr brown's": ["dr brown"],
        "tommee tippee": ["tommee tippee"],
    }

    mentions = []
    for brand, kws in brand_keywords.items():
        if any(kw in text_lower for kw in kws):
            mentions.append(brand)

    comparison = any(w in text_lower for w in ["compared to", "versus", "vs", "better than", "worse than", "switch from", "other brand"])

    return mentions, comparison


# ── 主流程 ────────────────────────────────────────────────────────

def stream_jsonl(path: Path, stats: JsonlReadStats | None = None, *, skip_bad_json: bool = True) -> Iterator[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            stripped = line.strip()
            if stats:
                stats.rows_seen += 1
            if not stripped:
                if stats:
                    stats.skipped_blank += 1
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError as exc:
                if stats:
                    stats.parse_errors += 1
                if not skip_bad_json:
                    raise ValueError(f"Malformed JSONL at {path}:{line_no}") from exc
                print(f"  跳过坏 JSONL 行: {path}:{line_no}", file=sys.stderr)
                continue
            if not isinstance(record, dict):
                if stats:
                    stats.skipped_non_object += 1
                if not skip_bad_json:
                    raise ValueError(f"Non-object JSONL row at {path}:{line_no}")
                print(f"  跳过非对象 JSONL 行: {path}:{line_no}", file=sys.stderr)
                continue
            if stats:
                stats.rows_loaded += 1
            yield record


def load_incremental_candidates(
    hq_path: Path,
    unmatched_path: Path,
    *,
    skip_bad_json: bool = True,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    momcozy_records: list[dict[str, Any]] = []
    unmatched_records: list[dict[str, Any]] = []
    hq_stats = JsonlReadStats()
    unmatched_stats = JsonlReadStats()

    for rec in stream_jsonl(hq_path, hq_stats, skip_bad_json=skip_bad_json):
        if rec.get("data_source") == "momcozy":
            momcozy_records.append(rec)

    if unmatched_path.exists():
        unmatched_records.extend(stream_jsonl(unmatched_path, unmatched_stats, skip_bad_json=skip_bad_json))

    input_stats = {
        "momcozy": len(momcozy_records),
        "unmatched": len(unmatched_records),
        "total_to_label": len(momcozy_records) + len(unmatched_records),
        "jsonl": {
            str(hq_path): hq_stats.__dict__,
            str(unmatched_path): unmatched_stats.__dict__,
        },
    }
    return momcozy_records + unmatched_records, input_stats


def build_incremental_record(rec: dict[str, Any], labels: list[dict[str, Any]]) -> dict[str, Any]:
    text = str(rec.get("text", ""))
    sentiment, sentiment_calib = derive_sentiment(labels, rec.get("rating"))
    proxy_nps = derive_proxy_nps(labels, sentiment, rec.get("rating"))
    persona = derive_persona(text, labels, sentiment)
    aipl_stage = derive_aipl_stage(labels)
    brand_mentions, brand_comparison = detect_brands(text)

    return {
        "review_id": rec["review_id"],
        "text": text,
        "source_type": rec.get("source_type"),
        "platform": rec.get("platform"),
        "spu_code": rec.get("spu_code"),
        "asin": rec.get("asin"),
        "product_line": rec.get("product_line"),
        "category": rec.get("category"),
        "rating": rec.get("rating"),
        "language": rec.get("language", "en"),
        "data_source": rec["data_source"],
        "_quality_score": rec.get("_quality_score"),
        "labels": labels,
        "n_tags": len(labels),
        "aipl_stage": aipl_stage,
        "persona_derived": persona,
        "sentiment_polarity": sentiment,
        "sentiment_calibration": sentiment_calib,
        "proxy_nps": proxy_nps,
        "brand_mentions": brand_mentions,
        "brand_comparison": brand_comparison,
        "label_source": "incremental_keyword",
    }


def write_incremental_labels(
    records: Iterable[dict[str, Any]],
    tags: list[dict[str, Any]],
    output_path: Path,
    *,
    compiled_patterns: dict[str, list[tuple[str, Optional[re.Pattern]]]] | None = None,
    progress_interval: int = 5000,
) -> IncrementalLabelStats:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    compiled = compiled_patterns or _precompile_patterns(tags)
    stats = IncrementalLabelStats()

    with output_path.open("w", encoding="utf-8") as f:
        for i, rec in enumerate(records, 1):
            if progress_interval > 0 and i % progress_interval == 0:
                print(f"  进度: {i:,}")

            labels = match_tags(str(rec.get("text", "")), tags, compiled)
            if not labels:
                stats.zero_tag += 1
            else:
                for label in labels:
                    stats.tag_counts[label["tag_id"]] += 1

            out = build_incremental_record(rec, labels)
            f.write(json.dumps(out, ensure_ascii=False) + "\n")
            stats.total_labeled += 1

    return stats


def _count_record_for_audit(
    record: dict[str, Any],
    *,
    label_source_counts: Counter[str],
    source_stats: defaultdict[str, dict[str, int]],
    tag_hit_distribution: Counter[int],
) -> None:
    label_source_counts[str(record.get("label_source") or "unknown")] += 1
    n_tags = int(record.get("n_tags") or 0)
    data_source = str(record.get("data_source") or "unknown")
    source_stats[data_source]["total"] += 1
    if n_tags > 0:
        source_stats[data_source]["with_tags"] += 1
    else:
        source_stats[data_source]["zero"] += 1
    tag_hit_distribution[n_tags] += 1


def merge_labeled_outputs(
    transcribed_path: Path,
    incremental_path: Path,
    merged_path: Path,
    *,
    skip_bad_json: bool = True,
) -> dict[str, Any]:
    merged_path.parent.mkdir(parents=True, exist_ok=True)
    label_source_counts: Counter[str] = Counter()
    source_stats: defaultdict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "with_tags": 0, "zero": 0})
    tag_hit_distribution: Counter[int] = Counter()
    read_stats: dict[str, dict[str, int]] = {}

    with merged_path.open("w", encoding="utf-8") as out_f:
        for input_path in [transcribed_path, incremental_path]:
            stats = JsonlReadStats()
            for record in stream_jsonl(input_path, stats, skip_bad_json=skip_bad_json):
                _count_record_for_audit(
                    record,
                    label_source_counts=label_source_counts,
                    source_stats=source_stats,
                    tag_hit_distribution=tag_hit_distribution,
                )
                out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
            read_stats[str(input_path)] = stats.__dict__

    total_labeled = sum(label_source_counts.values())
    total_zero = sum(s["zero"] for s in source_stats.values())
    total_with_tags = total_labeled - total_zero
    return {
        "phase": "1.3",
        "description": "萃取引擎打标（v3.3 转录 + 增量关键词匹配）",
        "total_labeled": total_labeled,
        "v3.3_transcribed": label_source_counts.get("v3.3_transcribed", 0),
        "incremental_keyword": label_source_counts.get("incremental_keyword", 0),
        "zero_tag_count": total_zero,
        "zero_tag_rate": round(total_zero / max(total_labeled, 1) * 100, 1),
        "coverage_rate": round(total_with_tags / max(total_labeled, 1) * 100, 1),
        "source_breakdown": {
            ds: {
                "total": s["total"],
                "with_tags": s["with_tags"],
                "zero": s["zero"],
                "coverage": round(s["with_tags"] / s["total"] * 100, 1) if s["total"] > 0 else 0,
            }
            for ds, s in source_stats.items()
        },
        "tag_hit_distribution": {str(k): v for k, v in sorted(tag_hit_distribution.items())},
        "jsonl": read_stats,
        "output_path": str(merged_path),
    }


def write_audit(audit: dict[str, Any], audit_path: Path) -> None:
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    with audit_path.open("w", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)


def process_incremental_labeling(
    *,
    tag_dictionary_path: Path = DEFAULT_TAG_DICTIONARY_PATH,
    hq_path: Path = DEFAULT_HIGH_QUALITY_PATH,
    unmatched_path: Path = DEFAULT_UNMATCHED_PATH,
    transcribed_path: Path = DEFAULT_TRANSCRIBED_PATH,
    incremental_output_path: Path = DEFAULT_INCREMENTAL_OUTPUT_PATH,
    merged_output_path: Path = DEFAULT_MERGED_OUTPUT_PATH,
    audit_path: Path = DEFAULT_AUDIT_PATH,
    write: bool = False,
    skip_bad_json: bool = True,
) -> dict[str, Any] | None:
    print("=" * 70)
    print("Phase 1.3 Step 2: 增量打标（关键词匹配）")
    print("=" * 70)

    if not write:
        print("  write-gated: pass write=True or CLI --write to create outputs", file=sys.stderr)
        return None

    # 1. 加载标签字典
    print("\n--- 加载标签字典 ---")
    tags = load_tag_dictionary(tag_dictionary_path)

    # 2. 加载待打标记录
    print("\n--- 加载待打标记录 ---")
    to_label, input_stats = load_incremental_candidates(hq_path, unmatched_path, skip_bad_json=skip_bad_json)
    print(f"  Momcozy: {input_stats['momcozy']:,}")
    print(f"  未匹配: {input_stats['unmatched']:,}")
    print(f"  总计待打标: {len(to_label):,}")

    # 3. 预编译正则并执行打标
    print("\n--- 预编译正则表达式 ---")
    compiled = _precompile_patterns(tags)
    print(f"  预编译完成: {len(compiled)} 个标签")

    print("\n--- 增量打标 ---")
    label_stats = write_incremental_labels(to_label, tags, incremental_output_path, compiled_patterns=compiled)
    print("\n  增量打标完成:")
    print(f"  总记录: {label_stats.total_labeled:,}")
    print(f"  零标签: {label_stats.zero_tag:,} ({label_stats.zero_tag/max(label_stats.total_labeled, 1)*100:.1f}%)")
    print(
        f"  有标签: {label_stats.total_labeled - label_stats.zero_tag:,} "
        f"({(label_stats.total_labeled-label_stats.zero_tag)/max(label_stats.total_labeled, 1)*100:.1f}%)"
    )
    print(f"  命中标签种类: {len(label_stats.tag_counts)} / {len(tags)}")

    # 标签频率 Top 20
    print(f"\n  高频标签 Top 20:")
    for tag_id, cnt in label_stats.tag_counts.most_common(20):
        tag_info = next((t for t in tags if t["tag_id"] == tag_id), None)
        tag_name = tag_info["tag_en"] if tag_info else "?"
        print(f"    {tag_id} ({tag_name}): {cnt:,}")

    print(f"\n  输出: {incremental_output_path}")

    # 5. 合并 v3.3 转录 + 增量打标（流式合并）
    print(f"\n--- 合并全部打标结果 ---")
    audit = merge_labeled_outputs(
        transcribed_path,
        incremental_output_path,
        merged_output_path,
        skip_bad_json=skip_bad_json,
    )
    audit["input_stats"] = input_stats
    audit["incremental_tag_hit_counts"] = dict(label_stats.tag_counts)
    write_audit(audit, audit_path)
    print(f"  合并输出: {merged_output_path} ({audit['total_labeled']:,} 条)")
    print(f"  审计: {audit_path}")

    print("\n" + "=" * 70)
    print("Phase 1.3 完成")
    print("=" * 70)
    return audit


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 1.3 incremental keyword labeling")
    parser.add_argument("--tag-dictionary", type=Path, default=DEFAULT_TAG_DICTIONARY_PATH)
    parser.add_argument("--hq-input", type=Path, default=DEFAULT_HIGH_QUALITY_PATH)
    parser.add_argument("--unmatched-input", type=Path, default=DEFAULT_UNMATCHED_PATH)
    parser.add_argument("--transcribed-input", type=Path, default=DEFAULT_TRANSCRIBED_PATH)
    parser.add_argument("--incremental-output", type=Path, default=DEFAULT_INCREMENTAL_OUTPUT_PATH)
    parser.add_argument("--merged-output", type=Path, default=DEFAULT_MERGED_OUTPUT_PATH)
    parser.add_argument("--audit-output", type=Path, default=DEFAULT_AUDIT_PATH)
    parser.add_argument("--write", action="store_true", help="write incremental, merged, and audit outputs")
    parser.add_argument("--fail-on-bad-json", action="store_true", help="stop instead of skipping malformed JSONL rows")
    args = parser.parse_args(argv)

    if not args.write:
        print("write-gated: pass --write to create Phase 1.3 outputs", file=sys.stderr)
        return WRITE_BLOCKED_EXIT_CODE

    process_incremental_labeling(
        tag_dictionary_path=args.tag_dictionary,
        hq_path=args.hq_input,
        unmatched_path=args.unmatched_input,
        transcribed_path=args.transcribed_input,
        incremental_output_path=args.incremental_output,
        merged_output_path=args.merged_output,
        audit_path=args.audit_output,
        write=True,
        skip_bad_json=not args.fail_on_bad_json,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
