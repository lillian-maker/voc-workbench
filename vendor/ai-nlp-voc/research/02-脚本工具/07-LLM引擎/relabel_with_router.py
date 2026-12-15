"""Phase B — Candidate-pool-aware re-labeling pipeline.

Integrates EntityRouter + llm_labeler_chunked to re-label VOC records with
entity-routed candidate pools instead of the full 3,000+ tag closed set.

Key change from v6.2:
  OLD: LLM receives ALL 602+ tags in system prompt → LLM defaults to L0 generic
  NEW: EntityRouter generates ≤100 candidate tags per record → LLM selects
        from a focused pool → L2-SPU tags prioritized when entity evidence exists

Usage:
  python research/02-脚本工具/07-LLM引擎/relabel_with_router.py \
    --source amazon --sample-size 1000 --output tmp/outputs/relabel_amazon_sample.jsonl

  # Full run:
  python research/02-脚本工具/07-LLM引擎/relabel_with_router.py \
    --source amazon --full --output tmp/outputs/relabel_amazon_full.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import psycopg2
import psycopg2.extras

_SCRIPT_DIR = Path(__file__).resolve().parent.parent.parent.parent
_sys = str(_SCRIPT_DIR / "research" / "02-脚本工具" / "07-LLM引擎")
_evo = str(_SCRIPT_DIR / "research" / "02-脚本工具" / "01-标签进化")
for p in (_sys, _evo):
    if p not in sys.path:
        sys.path.insert(0, p)

from entity_router import EntityRouter, CandidatePool
from tag_dict_loader import get_all_tag_ids


@dataclass
class RelabelStats:
    total: int = 0
    success: int = 0
    errors: int = 0
    pool_size_dist: Counter = field(default_factory=Counter)
    tag_depth_dist: Counter = field(default_factory=Counter)  # L0/L1/L2/L2-SPU count per record
    new_l2_spu_hits: int = 0
    elapsed_s: float = 0.0


def default_manifest_path(project_root: Path) -> Path:
    candidates = [
        project_root / "configs" / "tag-dictionaries" / "production-dim-tag-v6-manifest-stable-20260601.csv",
        project_root / "configs" / "tag-dictionaries" / "production-dim-tag-v6-manifest-20260609-complete.csv",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[-1]


def build_pool_prompt(record: dict, pool: CandidatePool, dict_defs: dict[str, str]) -> str:
    """Build a minimal LLM prompt with ONLY the candidate pool tags."""
    text = (record.get('voc_text') or record.get('text') or '')[:800]

    tag_lines = []
    for i, tid in enumerate(pool.tag_ids[:50]):  # safety cap at 50 for prompt
        tag_short = dict_defs.get(tid, tid)
        tag_lines.append(f"  {i+1}. {tid}: {tag_short[:80]}")

    return f"""Analyze this VOC text and select the most relevant tags from the candidate pool.

REVIEW: "{text}"

CANDIDATE TAGS (select ≤3, ordered by relevance):
{chr(10).join(tag_lines)}

Output JSON:
{{"labels": [{{"tag_id": "TAG_ID", "confidence": 0.0-1.0, "evidence": "brief quote from review"}}], "overall_sentiment": "positive|neutral|negative"}}"""


async def relabel_batch(
    client,
    records: list[dict],
    router: EntityRouter,
    dict_defs: dict[str, str],
    stats: RelabelStats,
) -> list[dict]:
    """Re-label a batch of records with candidate-pool-constrained LLM.

    Each record is processed individually — semaphore control is handled
    by the LLM client's built-in per-vendor semaphore, not a batch-level lock.
    """
    results = []
    for record in records:
            try:
                # Step 1: Route to candidate pool
                r = {
                    'source_name': record.get('source_name', ''),
                    'brand_id': record.get('brand_id', ''),
                    'spu_id': record.get('spu_id', ''),
                    'product_line': record.get('product_line', ''),
                    'category': record.get('category', ''),
                }
                pool = router.route(r)
                stats.pool_size_dist[pool.pool_size] += 1

                # Step 2: Build prompt with ONLY candidate pool tags
                prompt = build_pool_prompt(record, pool, dict_defs)

                # Step 3: LLM call
                resp = await client.chat_async(
                    vendor="deepseek",
                    messages=[
                        {"role": "system", "content": "You are a precise VOC tag classifier. Only use tags from the provided candidate pool. Be strict: prefer specific tags over generic ones."},
                        {"role": "user", "content": prompt},
                    ],
                    response_format={"type": "json_object"},
                    max_tokens=400,
                    temperature=0.1,
                )

                if resp.content:
                    parsed = json.loads(resp.content)
                    labels = parsed.get('labels', [])
                    # Count L2-SPU hits
                    for lbl in labels:
                        tid = lbl.get('tag_id', '')
                        if tid and ('SPU' in tid or any(tid.startswith(p) for p in ('L2-',))):
                            stats.new_l2_spu_hits += 1
                    # Tag depth distribution
                    depth = len(labels)
                    stats.tag_depth_dist[depth] += 1

                    record['labels'] = labels
                    record['overall_sentiment'] = parsed.get('overall_sentiment', 'neutral')
                    record['_relabel_pool_size'] = pool.pool_size
                    record['_relabel_route_level'] = pool.level
                    record['_relabel_route_source'] = pool.route_source
                    stats.success += 1
                else:
                    stats.errors += 1

                results.append(record)
                stats.total += 1

            except Exception as e:
                stats.errors += 1
                stats.total += 1
                record['_relabel_error'] = str(e)[:200]
                results.append(record)

    return results


async def run_pipeline(
    source_filter: str | None,
    sample_size: int | None,
    output_path: Path,
    manifest_path: Path,
    concurrency: int = 20,
):
    from llm_client import LLMClient

    # Load router
    router = EntityRouter(str(manifest_path))

    # Build tag definitions for prompt
    dict_defs = {}
    for tid, info in router.dim_tag.items():
        dict_defs[tid] = info.get('name_cn', tid)

    # Connect to DB — credentials from environment, never hardcoded
    import os as _os
    _pg_host = _os.environ.get("VOC_BI_PG_HOST", "voc_bi_pg")
    _pg_port = int(_os.environ.get("VOC_BI_PG_PORT", "5432"))
    _pg_user = _os.environ.get("VOC_BI_PG_USER", "voc_bi")
    _pg_pass = _os.environ.get("VOC_BI_PG_PASSWORD", "")
    _pg_db = _os.environ.get("VOC_BI_PG_DB", "voc_bi")
    if not _pg_pass:
        raise RuntimeError("VOC_BI_PG_PASSWORD environment variable is required")
    conn = psycopg2.connect(
        host=_pg_host, port=_pg_port, dbname=_pg_db,
        user=_pg_user, password=_pg_pass,
        connect_timeout=10
    )
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # Fetch records — use parameterized query to prevent SQL injection
    _sql = ("SELECT voc_id, voc_text, source_name, brand_id, spu_id, product_line, category, "
            "voc_tags, dominant_sentiment FROM voc_labeled")
    _params = []
    if source_filter:
        _sql += " WHERE source_name = %s"
        _params.append(source_filter)
    if sample_size:
        _sql += " ORDER BY RANDOM() LIMIT %s"
        _params.append(sample_size)
    cur.execute(_sql, _params)

    records = [dict(row) for row in cur.fetchall()]
    cur.close()
    conn.close()

    print(f"Loaded {len(records)} records")
    if source_filter:
        spu_pct = sum(1 for r in records if r.get('spu_id', '').strip()) / max(len(records), 1) * 100
        brand_pct = sum(1 for r in records if r.get('brand_id', '').strip()) / max(len(records), 1) * 100
        print(f"  spu_id coverage: {spu_pct:.1f}%")
        print(f"  brand_id coverage: {brand_pct:.1f}%")

    # Initialize LLM client
    client = LLMClient()

    stats = RelabelStats()
    # Concurrency is managed by LLMClient's per-vendor semaphore — no local semaphore needed
    chunk_size = 50

    t0 = time.time()
    results = []

    for i in range(0, len(records), chunk_size):
        batch = records[i:i + chunk_size]
        batch_results = await relabel_batch(client, batch, router, dict_defs, stats)
        results.extend(batch_results)

        if (i + chunk_size) % 500 == 0:
            elapsed = time.time() - t0
            rate = stats.total / max(elapsed, 1)
            print(f"  [{stats.total}/{len(records)}] success={stats.success} errors={stats.errors} "
                  f"L2-SPU={stats.new_l2_spu_hits} pool_avg={sum(k*v for k,v in stats.pool_size_dist.items())/max(stats.total,1):.0f} "
                  f"rate={rate:.0f}/s")

    stats.elapsed_s = time.time() - t0

    # Write output
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'w', encoding='utf-8') as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')

    # Report
    pool_avg = sum(k * v for k, v in stats.pool_size_dist.items()) / max(stats.total, 1)
    print(f"\n{'='*60}")
    print(f"RELABEL COMPLETE")
    print(f"  Total: {stats.total}")
    print(f"  Success: {stats.success} ({stats.success/max(stats.total,1)*100:.1f}%)")
    print(f"  Errors: {stats.errors}")
    print(f"  L2-SPU tags assigned: {stats.new_l2_spu_hits}")
    print(f"  Avg candidate pool size: {pool_avg:.1f}")
    print(f"  Elapsed: {stats.elapsed_s:.0f}s")
    print(f"  Output: {output_path}")
    print(f"{'='*60}")

    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Candidate-pool-aware VOC re-labeling")
    ap.add_argument("--source", help="Filter by source_name (e.g. amazon, zendesk_erp)")
    ap.add_argument("--sample-size", type=int, default=1000, help="Sample size (omit --full)")
    ap.add_argument("--full", action="store_true", help="Process all matching records")
    ap.add_argument("--output", type=Path, required=True, help="Output JSONL path")
    ap.add_argument("--manifest", type=Path, help="Manifest CSV path")
    ap.add_argument("--concurrency", type=int, default=20)
    args = ap.parse_args(argv)

    project_root = Path(__file__).resolve().parent.parent.parent.parent
    manifest = args.manifest or default_manifest_path(project_root)
    if not manifest.exists():
        print(f"ERROR: manifest not found: {manifest}")
        return 1

    sample = None if args.full else args.sample_size
    asyncio.run(run_pipeline(args.source, sample, args.output, manifest, args.concurrency))
    return 0


if __name__ == "__main__":
    sys.exit(main())
