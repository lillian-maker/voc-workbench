"""Phase B — Entity Router + Candidate Pool Engine

将 voc_labeled 的结构化字段（brand_id / category / product_line / spu_id）
转化为标签候选池约束，解决"泛化标签过度集中"和"SPU 标签低使用"问题。

路由规则：
  1. 无品牌/品类/SPU → 只能打 L0（通用体验/服务/情感/风险）
  2. 有品牌无产品实体 → L0 + brand tag
  3. 有品类或 product_line → L1/L2 品线候选池
  4. 有 SPU 或 ASIN → L2-SPU 候选池必须优先
  5. 有明确配件/故障模式 → L1/L2 具体故障，不可只返回泛化标签

用法：
  from entity_router import EntityRouter
  router = EntityRouter(dim_tag_path, dim_spu_path, dim_brand_path)
  candidate_pool = router.route(voc_record)  # 返回 ≤100 个候选 tag_id

注意：
  - 候选池上限 100，防止 LLM 认知过载
  - L2-SPU 标签有 SPU 证据时必须优先于 L0 泛化标签
  - Source 信息参与路由（Meltwater 文本不能用 SPU 级标签）
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

# ── 实体层级枚举 ─────────────────────────────────────────────────
# 层级从低到高：evidence_strength 递增
ENTITY_LEVEL_NONE = 0          # 无实体证据
ENTITY_LEVEL_BRAND = 1         # 仅品牌
ENTITY_LEVEL_CATEGORY = 2      # 品类或 product_line
ENTITY_LEVEL_SPU = 3           # SPU 或可桥接 ASIN
ENTITY_LEVEL_FINE_GRAINED = 4  # 配件/部件/具体故障模式


@dataclass
class EntityEvidence:
    """单条 VOC 的实体识别结果"""
    has_brand: bool = False
    has_category: bool = False
    has_product_line: bool = False
    has_spu: bool = False
    has_asin: bool = False
    brand_ids: list[str] = field(default_factory=list)
    category_names: list[str] = field(default_factory=list)
    product_line_names: list[str] = field(default_factory=list)
    spu_ids: list[str] = field(default_factory=list)
    asin_list: list[str] = field(default_factory=list)
    # 最高可达的标签层级
    max_level: int = ENTITY_LEVEL_NONE


@dataclass
class CandidatePool:
    """路由后的候选标签池"""
    tag_ids: list[str]
    level: int
    route_source: str  # "entity" | "source_fallback" | "generic_only"
    pool_size: int
    evidence: EntityEvidence


class EntityRouter:
    """从 voc_labeled 的结构化字段路由到标签候选池。

    Attributes:
        dim_tag: {tag_id: {name_cn, dept_owner, aipl_node, tag_scope, ...}}
        spu_to_tags: {spu_id: [tag_id, ...]}  (SPU → L2-SPU 标签)
        pl_to_tags: {product_line: [tag_id, ...]}  (品线 → L1/L2 标签)
        l0_tags: [tag_id, ...]  通用标签池
        brand_tags: [tag_id, ...]  品牌标签池
    """

    MAX_CANDIDATE_POOL = 100

    def __init__(
        self,
        dim_tag_csv: Path | str,
        spu_tag_mapping: Optional[Path | str] = None,
    ):
        import csv
        self.dim_tag: dict[str, dict] = {}
        self.spu_to_tags: dict[str, list[str]] = {}
        self.pl_to_tags: dict[str, list[str]] = {}
        self.l0_tags: list[str] = []
        self.brand_tags: list[str] = []

        # 加载标签字典
        with open(str(dim_tag_csv), encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                tid = (row.get('tag_id') or '').strip()
                if not tid:
                    continue
                scope = (row.get('tag_scope') or row.get('标签范围') or '').strip()
                self.dim_tag[tid] = {
                    'name_cn': row.get('name_cn', ''),
                    'dept_owner': row.get('dept_owner', ''),
                    'aipl_node': row.get('aipl_node', ''),
                    'tag_scope': scope,
                }

                # 分类到各候选池
                if tid.startswith('BRAND_') or 'brand' in tid.lower():
                    self.brand_tags.append(tid)
                elif scope in ('generic', '通用') or tid.startswith('TAG_GEN_') or tid.startswith('TAG_DEF_'):
                    self.l0_tags.append(tid)
                elif scope in ('pl', '品线', 'product_line'):
                    pl = row.get('product_line', '') or row.get('品线', '')
                    if pl:
                        self.pl_to_tags.setdefault(pl, []).append(tid)
                # SPU-specific tags have spu_id field
                spu = row.get('spu_id', '') or row.get('SPU_ID', '')
                if spu and spu.strip():
                    for s in spu.split(','):
                        s = s.strip()
                        if s:
                            self.spu_to_tags.setdefault(s, []).append(tid)

        # Ensure L0 tags are not empty: fallback to any tag not in other pools
        if not self.l0_tags:
            all_assigned = set()
            for tags in self.spu_to_tags.values():
                all_assigned.update(tags)
            for tags in self.pl_to_tags.values():
                all_assigned.update(tags)
            self.l0_tags = [t for t in self.dim_tag if t not in all_assigned and not t.startswith('BRAND_')]

        # Validate: ensure non-empty tag pools
        assert len(self.dim_tag) > 0, f"EntityRouter: dim_tag is empty — check CSV at {dim_tag_csv}"
        assert self.l0_tags, "EntityRouter: No L0 (generic) tags found — check tag_scope column in CSV"
        assert self.brand_tags, "EntityRouter: No brand tags found — check BRAND_ prefix in CSV"

    def extract_entity_evidence(self, record: dict[str, Any]) -> EntityEvidence:
        """从单条 voc_labeled 记录中提取实体证据。"""
        ev = EntityEvidence()

        # Source check: Meltwater/社媒短文本不能使用 SPU 级路由
        source = (record.get('source_name') or record.get('data_source') or '').lower()
        is_short_form = source in ('meltwater', 'instagram', 'facebook')

        # brand_id
        brand_id = record.get('brand_id', '') or ''
        if brand_id and brand_id.strip():
            ev.has_brand = True
            ev.brand_ids = [brand_id.strip()]

        # category
        category = record.get('category', '') or record.get('product_category', '') or ''
        if category and category.strip():
            ev.has_category = True
            ev.category_names = [c.strip() for c in category.split(',') if c.strip()]

        # product_line
        pl = record.get('product_line', '') or ''
        if pl and pl.strip():
            ev.has_product_line = True
            ev.product_line_names = [p.strip() for p in pl.split(',') if p.strip()]

        # spu_id
        spu_id = record.get('spu_id', '') or ''
        if spu_id and spu_id.strip() and not is_short_form:
            ev.has_spu = True
            ev.spu_ids = [s.strip() for s in spu_id.split(',') if s.strip()]

        # asin
        asin = record.get('asin', '') or ''
        if asin and asin.strip() and not is_short_form:
            ev.has_asin = True
            ev.asin_list = [a.strip() for a in asin.split(',') if a.strip()]

        # Determine max level (short-form sources capped at BRAND)
        if is_short_form:
            ev.max_level = ENTITY_LEVEL_BRAND if ev.has_brand else ENTITY_LEVEL_NONE
        elif ev.has_spu or ev.has_asin:
            ev.max_level = ENTITY_LEVEL_SPU
        elif ev.has_category or ev.has_product_line:
            ev.max_level = ENTITY_LEVEL_CATEGORY
        elif ev.has_brand:
            ev.max_level = ENTITY_LEVEL_BRAND
        else:
            ev.max_level = ENTITY_LEVEL_NONE

        return ev

    def generate_candidate_pool(self, evidence: EntityEvidence) -> CandidatePool:
        """根据实体证据生成候选标签池。"""
        tag_ids: list[str] = []

        # Level 3+: SPU-specific tags first
        if evidence.max_level >= ENTITY_LEVEL_SPU:
            for spu in evidence.spu_ids:
                spu_tags = self.spu_to_tags.get(spu, [])
                tag_ids.extend(spu_tags)
            # Also include product_line tags
            for pl in evidence.product_line_names:
                pl_tags = self.pl_to_tags.get(pl, [])
                tag_ids.extend(pl_tags)

        # Level 2: Category/Product line tags
        if evidence.max_level >= ENTITY_LEVEL_CATEGORY:
            for pl in evidence.product_line_names:
                pl_tags = self.pl_to_tags.get(pl, [])
                for t in pl_tags:
                    if t not in tag_ids:
                        tag_ids.append(t)

        # Level 1: Brand tags
        if evidence.max_level >= ENTITY_LEVEL_BRAND:
            tag_ids.extend(self.brand_tags[:20])  # Cap brand tags to avoid bloat

        # Always include L0 fallback (limited subset)
        l0_cap = min(len(self.l0_tags), 40)
        for t in self.l0_tags[:l0_cap]:
            if t not in tag_ids:
                tag_ids.append(t)

        # Deduplicate and cap
        seen = set()
        unique_tags = []
        for t in tag_ids:
            if t not in seen:
                seen.add(t)
                unique_tags.append(t)
        unique_tags = unique_tags[:self.MAX_CANDIDATE_POOL]

        route_source = (
            "entity" if evidence.max_level >= ENTITY_LEVEL_CATEGORY
            else "brand" if evidence.max_level >= ENTITY_LEVEL_BRAND
            else "generic_only"
        )

        return CandidatePool(
            tag_ids=unique_tags,
            level=evidence.max_level,
            route_source=route_source,
            pool_size=len(unique_tags),
            evidence=evidence,
        )

    def route(self, record: dict[str, Any]) -> CandidatePool:
        """主入口：从 voc 记录路由到候选池。"""
        evidence = self.extract_entity_evidence(record)
        return self.generate_candidate_pool(evidence)


# ── Self-test ────────────────────────────────────────────────────

def _default_manifest_path(project_root: Path) -> Path:
    candidates = [
        project_root / "configs/tag-dictionaries/production-dim-tag-v6-manifest-stable-20260601.csv",
        project_root / "configs/tag-dictionaries/production-dim-tag-v6-manifest-20260609-complete.csv",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[-1]

def _test():
    _this_dir = Path(__file__).resolve().parent.parent.parent.parent
    manifest_path = _default_manifest_path(_this_dir)
    router = EntityRouter(str(manifest_path))
    assert len(router.dim_tag) >= 3100, f"Expected >=3100 tags, got {len(router.dim_tag)}"

    # Test 1: Record with SPU evidence → should get SPU tags
    rec_spu = {"spu_id": "SPU-M5-PUMP", "product_line": "吸奶器", "brand_id": "Momcozy", "source_name": "amazon"}
    pool = router.route(rec_spu)
    assert pool.level >= 2, f"Expected level>=2, got {pool.level}"
    assert pool.route_source != "generic_only", f"Expected entity route, got {pool.route_source}"
    assert pool.pool_size > 0

    # Test 2: Record with no entity evidence → generic only
    rec_none = {"source_name": "meltwater"}
    pool2 = router.route(rec_none)
    assert pool2.route_source == "generic_only"

    # Test 3: Meltwater with SPU → should cap at BRAND only
    rec_meltwater = {"spu_id": "SPU-M5-PUMP", "source_name": "meltwater"}
    pool3 = router.route(rec_meltwater)
    assert pool3.level <= 1, f"Meltwater should cap at brand, got level {pool3.level}"

    # Test 4: Pool cap at 100
    assert pool.pool_size <= 100, f"Pool size {pool.pool_size} exceeds cap"

    print("✅ EntityRouter self-test passed")


if __name__ == "__main__":
    _test()
