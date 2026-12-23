"""Canonical Dataset Registry (D01-D34) eliminating doc/code numbering drift.

Explicitly distinguishes:
- Dataset IDs (`D01`..`D34`, anchored to PRD v1.0) vs. Backlog task IDs (e.g., task D13/D15/D16).
- Legacy upload/adapter alias codes preserved for backward compatibility while pointing to their
  canonical PRD dataset IDs and real consumer modules.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class DatasetSpec:
    dataset_code: str
    name_cn: str
    category: str  # public_collection | seller_authorized | csv_transition | internal_pipeline | ai_visibility
    owner_system: str  # DIH | workbench_connector | seller_upload | ad_growth | workbench_n10
    consumer_module: str
    status: str  # implemented | csv_fallback | pending_dih | not_collected_in_test | snapshot_degraded
    legacy_aliases: Tuple[str, ...] = ()
    notes: str = ""


DATASET_REGISTRY: Tuple[DatasetSpec, ...] = (
    DatasetSpec(
        dataset_code="D01",
        name_cn="Amazon 公开商品评论与商品属性",
        category="public_collection",
        owner_system="DIH",
        consumer_module="backend/connectors/onboarding.py",
        status="pending_dih",
        notes="工作台消费链（collection_jobs + /collections/ingest）已实现；待 DIH 四态表与单 ASIN 实测回执。",
    ),
    DatasetSpec(
        dataset_code="D02",
        name_cn="Walmart 公开商品评论",
        category="public_collection",
        owner_system="DIH",
        consumer_module="backend/connectors/onboarding.py",
        status="pending_dih",
        notes="首次使用页已支持 /ip/ 链接解析；真实采集待 DIH 对接；店铺订单可走 CSV 补充。",
    ),
    DatasetSpec(
        dataset_code="D03",
        name_cn="Shopify 公开商品页与评论",
        category="public_collection",
        owner_system="DIH",
        consumer_module="backend/connectors/adapters.py",
        status="pending_dih",
        notes="独立站 Judge.me 评论适配器已在 adapters.py 实现；公开采集待 DIH 四态表确认。",
    ),
    DatasetSpec(
        dataset_code="D06",
        name_cn="Reddit 公开社区讨论（5 个端点）",
        category="public_collection",
        owner_system="DIH",
        consumer_module="backend/connectors/onboarding.py",
        status="pending_dih",
        notes="DIH 侧已确认 4 tikhub + 1 apify 共 5 个端点；待测试环境开放与实测回执。",
    ),
    DatasetSpec(
        dataset_code="D08",
        name_cn="Amazon 商品页公开买家问答（Q&A）",
        category="public_collection",
        owner_system="DIH",
        consumer_module="backend/connectors/onboarding.py",
        status="not_collected_in_test",
        notes="【已确认】DIH 商品详情端点未证实返回 Q&A；测试期竞品页 Q&A 不采，仅用自家客服工单（D18）与购前评论做问答缺口。",
    ),
    DatasetSpec(
        dataset_code="D09",
        name_cn="店铺订单汇总（非个人信息）",
        category="csv_transition",
        owner_system="seller_upload",
        consumer_module="backend/connectors/workspace_connections.py",
        status="csv_fallback",
        notes="已通过 Amazon CSV 脱敏上传与 Shopify 只读适配器支持；Amazon SP-API 自动同步待 B3。",
    ),
    DatasetSpec(
        dataset_code="D10",
        name_cn="FBA/FBM 退货明细与退货原因",
        category="csv_transition",
        owner_system="seller_upload",
        consumer_module="backend/connectors/workspace_connections.py",
        status="csv_fallback",
        notes="已通过 Amazon CSV 脱敏上传与 Shopify 退货适配器支持；自动同步待 B3。",
    ),
    DatasetSpec(
        dataset_code="D11",
        name_cn="独立站商品评论（Judge.me 等）",
        category="seller_authorized",
        owner_system="workbench_connector",
        consumer_module="backend/connectors/adapters.py",
        status="implemented",
        notes="ShopifyAdapter.ingest_judgeme_reviews 已实现并做入库脱敏。",
    ),
    DatasetSpec(
        dataset_code="D13",
        name_cn="站内广告搜索词与投放效果（AD-Growth / Amazon Ads）",
        category="internal_pipeline",
        owner_system="ad_growth",
        consumer_module="backend/connectors/amazon_ads.py",
        status="snapshot_degraded",
        notes="【已确认】AD-Growth 现状非多租户按日管线；测试期接受字段差距表 + 一次性单店脱敏快照，长期走 CSV 或独立立项。",
    ),
    DatasetSpec(
        dataset_code="D16",
        name_cn="Amazon 卖家反馈（Seller Feedback）",
        category="csv_transition",
        owner_system="seller_upload",
        consumer_module="backend/connectors/workspace_connections.py",
        status="csv_fallback",
        notes="AmazonCsvTransitionAdapter 已支持卖家反馈 CSV 上传（注意：D16 数据集为卖家反馈，勿与看板任务编号 D16 混淆）。",
    ),
    DatasetSpec(
        dataset_code="D17",
        name_cn="Amazon 买家消息（Buyer-Seller Messaging）",
        category="seller_authorized",
        owner_system="workbench_connector",
        consumer_module="backend/connectors/b4_service.py",
        status="implemented",
        notes="已实现租户隔离邮件中继与 eDesk Open API v2 只读连接器（免 SP-API 审批）。",
    ),
    DatasetSpec(
        dataset_code="D18",
        name_cn="自家客服工单（Zendesk / eDesk）",
        category="seller_authorized",
        owner_system="workbench_connector",
        consumer_module="backend/connectors/adapters.py",
        status="implemented",
        legacy_aliases=("zendesk_after_sales_d13",),
        notes="覆盖自家售前问答与售后客诉（旧 adapters.py 中售后工单曾标为 D13，现统一规范归属 D18）。",
    ),
    DatasetSpec(
        dataset_code="D26",
        name_cn="品牌广告搜索词与归因汇总",
        category="internal_pipeline",
        owner_system="ad_growth",
        consumer_module="backend/connectors/amazon_ads.py",
        status="snapshot_degraded",
        notes="同 D13，测试期以单店脱敏快照/CSV 验证；Amazon Ads OAuth 适配器（Reporting v3）代码已就绪。",
    ),
    DatasetSpec(
        dataset_code="D34",
        name_cn="AI 搜索可见性原始回答与引用 URL（N10）",
        category="ai_visibility",
        owner_system="workbench_n10",
        consumer_module="backend/analytics/applications.py",
        status="pending_dih",
        notes="30 问 × 4 平台 × 3 次统计与报告⑧已实现；待测试期接入聚合账号或离线批次导入。",
    ),
)

_BY_CODE: Dict[str, DatasetSpec] = {spec.dataset_code: spec for spec in DATASET_REGISTRY}


def get_dataset(code: str) -> Optional[DatasetSpec]:
    return _BY_CODE.get(str(code or "").strip().upper())


def list_datasets() -> List[Dict[str, object]]:
    return [
        {
            "dataset_code": s.dataset_code,
            "name_cn": s.name_cn,
            "category": s.category,
            "owner_system": s.owner_system,
            "consumer_module": s.consumer_module,
            "status": s.status,
            "legacy_aliases": list(s.legacy_aliases),
            "notes": s.notes,
        }
        for s in DATASET_REGISTRY
    ]


_PUBLIC_DATASET_SLUGS: Dict[str, str] = {
    "D01": "amazon_public_reviews",
    "D02": "walmart_public_reviews",
    "D03": "shopify_public_reviews",
    "D06": "reddit_social_discussions",
    "D08": "amazon_public_qa",
    "D09": "store_orders_summary",
    "D10": "store_returns_detail",
    "D11": "shopify_store_reviews",
    "D13": "store_ads_search_terms",
    "D16": "amazon_seller_feedback",
    "D17": "amazon_buyer_messages",
    "D18": "support_tickets_and_qa",
    "D26": "brand_ads_search_terms",
    "D34": "ai_search_visibility",
}

_PUBLIC_OWNER_CN: Dict[str, str] = {
    "DIH": "公开数据采集",
    "workbench_connector": "平台只读连接器",
    "seller_upload": "商家 CSV 上传",
    "ad_growth": "广告数据同步",
    "workbench_n10": "AI 搜索监测",
}

_PUBLIC_STATUS_CN: Dict[str, str] = {
    "implemented": "已支持",
    "csv_fallback": "支持 CSV 导入",
    "pending_dih": "公开采集接入中",
    "not_collected_in_test": "暂不采集",
    "snapshot_degraded": "支持报表导入",
}

_PUBLIC_DESCRIPTION_CN: Dict[str, str] = {
    "D01": "添加监测商品后自动采集本品与竞品的公开商品评论与商品属性。",
    "D02": "支持链接解析与商品建档，公开评论采集通道接入中。",
    "D03": "支持独立站商品评论脱敏同步。",
    "D06": "采集站外社区公开讨论，无需店铺授权。",
    "D08": "当前优先基于自家客服售前咨询识别高频购买顾虑。",
    "D09": "支持后台导出订单汇总 CSV 脱敏上传或通过独立站只读同步。",
    "D10": "支持后台导出退货原因 CSV 脱敏上传或通过独立站只读同步。",
    "D11": "支持独立站评论只读同步并在入库前自动脱敏。",
    "D13": "支持广告搜索词报表导入，对照评论痛点识别转化预期差。",
    "D16": "支持卖家反馈 CSV 脱敏上传与分析。",
    "D17": "支持专属邮件转发中继与客服工具只读同步，不保存买家联系信息。",
    "D18": "覆盖自家售前咨询与售后客服工单，入库前自动脱敏。",
    "D26": "支持品牌广告搜索词报表导入与转化分析。",
    "D34": "配置主流 AI 平台固定提问跑测后监测品牌提及与引用位次。",
}


def list_public_datasets() -> List[Dict[str, object]]:
    """Seller-facing dataset catalog with zero internal codes (D01-D34, DIH, module paths)."""
    return [
        {
            "dataset_key": _PUBLIC_DATASET_SLUGS.get(s.dataset_code, s.category),
            "name_cn": s.name_cn.replace("（5 个端点）", "").replace("（AD-Growth / Amazon Ads）", "").replace("（N10）", ""),
            "category": s.category,
            "owner_label_cn": _PUBLIC_OWNER_CN.get(s.owner_system, "工作台数据接入"),
            "status": s.status,
            "status_cn": _PUBLIC_STATUS_CN.get(s.status, "接入中"),
            "description_cn": _PUBLIC_DESCRIPTION_CN.get(s.dataset_code, s.name_cn),
        }
        for s in DATASET_REGISTRY
    ]
