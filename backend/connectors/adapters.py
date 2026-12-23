"""Platform Adapters, Approval-Period CSV Uploaders, Seller CSV Uploaders, and N2 Upgrade Calculator.

Provides:
- VoiceRecord: unified normalized voice schema across Shopify, Zendesk, Amazon CSV, and Seller uploads.
- ShopifyAdapter: minimal read-only OAuth URL builder + order/return/Judge.me review normalizers.
- ZendeskAdapter: global OAuth URL builder (`read`) + ticket & pre-purchase Q&A (D18) normalizer.
- AmazonCsvTransitionAdapter: approval-period redacted CSV ingestion for Amazon D09/D10/D16
  with required-column validation, row-level errors, and buyer PII column stripping.
- SellerUploadAdapter: CSV validator & normalizer for Batch Table (D27), Survey NPS (D14),
  Capability Tags (D23), and Cost Table (D24).
- N2UpgradeCalculator: N2 Authorization-Upgrade preview ("接入该平台预计可补齐 X 项结论缺口")
  and actual before/after upgrade diff based on newly unlocked D-code data sources.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
from urllib.parse import urlencode


@dataclass(frozen=True)
class VoiceRecord:
    """Unified normalized VOC voice record."""

    voice_id: str
    tenant_id: str
    source_code: str
    platform: str
    record_type: str
    external_id: str
    text: str
    created_at: str
    sku: Optional[str] = None
    rating: Optional[float] = None
    is_pre_purchase_qa: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CsvRowError:
    """Row-level CSV validation diagnostic."""

    row_number: int
    column: str
    error_code: str
    message: str


@dataclass(frozen=True)
class CsvImportResult:
    """Structured result from CSV validation & normalization."""

    dataset_code: str
    valid_records: Tuple[Any, ...]
    row_errors: Tuple[CsvRowError, ...] = field(default_factory=tuple)
    stripped_pii_columns: Tuple[str, ...] = field(default_factory=tuple)
    missing_required_columns: Tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_valid_schema(self) -> bool:
        return len(self.missing_required_columns) == 0


class ShopifyAdapter:
    """Shopify OAuth & payload normalization adapter."""

    MINIMAL_SCOPES: Tuple[str, ...] = (
        "read_orders",
        "read_returns",
        "read_fulfillments",
    )
    _SHOP_DOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]*\.myshopify\.com$")

    @classmethod
    def build_oauth_url(
        cls,
        shop_domain: str,
        client_id: str,
        redirect_uri: str,
        state: str,
    ) -> str:
        normalized = shop_domain.strip().lower()
        if not cls._SHOP_DOMAIN_RE.match(normalized):
            raise ValueError(f"Invalid Shopify domain: {shop_domain!r}")
        params = urlencode(
            {
                "client_id": client_id,
                "scope": ",".join(cls.MINIMAL_SCOPES),
                "redirect_uri": redirect_uri,
                "state": state,
            }
        )
        return f"https://{normalized}/admin/oauth/authorize?{params}"

    @staticmethod
    def normalize_order(tenant_id: str, raw_order: Mapping[str, Any]) -> VoiceRecord:
        ext_id = str(raw_order["id"])
        line_items = raw_order.get("line_items") or []
        sku = str(line_items[0].get("sku")) if line_items and line_items[0].get("sku") else None
        note = str(raw_order.get("note") or "").strip()
        cancel_reason = str(raw_order.get("cancel_reason") or "").strip()
        text = note or (f"Order cancelled: {cancel_reason}" if cancel_reason else "Shopify order record")
        return VoiceRecord(
            voice_id=f"shopify:order:{ext_id}",
            tenant_id=tenant_id,
            source_code="D09",
            platform="shopify",
            record_type="order",
            external_id=ext_id,
            sku=sku,
            text=text,
            rating=None,
            created_at=str(raw_order.get("created_at") or ""),
            is_pre_purchase_qa=False,
            metadata={
                "financial_status": raw_order.get("financial_status"),
                "fulfillment_status": raw_order.get("fulfillment_status"),
                "total_price": raw_order.get("total_price"),
                "currency": raw_order.get("currency"),
            },
        )

    @staticmethod
    def normalize_return(tenant_id: str, raw_return: Mapping[str, Any]) -> VoiceRecord:
        ext_id = str(raw_return["id"])
        reason = str(raw_return.get("return_reason") or "").strip()
        note = str(raw_return.get("return_reason_note") or "").strip()
        text = " - ".join(part for part in (reason, note) if part) or "Shopify return"
        return VoiceRecord(
            voice_id=f"shopify:return:{ext_id}",
            tenant_id=tenant_id,
            source_code="D10",
            platform="shopify",
            record_type="return",
            external_id=ext_id,
            sku=str(raw_return["sku"]) if raw_return.get("sku") else None,
            text=text,
            rating=None,
            created_at=str(raw_return.get("created_at") or ""),
            is_pre_purchase_qa=False,
            metadata={
                "order_id": raw_return.get("order_id"),
                "status": raw_return.get("status"),
                "return_reason": reason,
            },
        )

    @staticmethod
    def normalize_judgeme_review(tenant_id: str, raw_review: Mapping[str, Any]) -> VoiceRecord:
        ext_id = str(raw_review["id"])
        title = str(raw_review.get("title") or "").strip()
        body = str(raw_review.get("body") or "").strip()
        text = " ".join(part for part in (title, body) if part)
        rating_raw = raw_review.get("rating")
        rating = float(rating_raw) if rating_raw is not None else None
        return VoiceRecord(
            voice_id=f"shopify:judgeme:{ext_id}",
            tenant_id=tenant_id,
            source_code="D11",
            platform="shopify",
            record_type="review",
            external_id=ext_id,
            sku=str(raw_review["product_external_id"]) if raw_review.get("product_external_id") else None,
            text=text,
            rating=rating,
            created_at=str(raw_review.get("created_at") or ""),
            is_pre_purchase_qa=False,
            metadata={
                "verified": raw_review.get("verified"),
                "source_app": "judge.me",
            },
        )


class ZendeskAdapter:
    """Zendesk global OAuth & support ticket / pre-purchase Q&A (D18) adapter."""

    MINIMAL_SCOPES: Tuple[str, ...] = ("read",)
    _PRE_PURCHASE_TAGS = frozenset({"pre_purchase", "pre-purchase", "pre_sales", "presales", "qa", "d18"})
    _SUBDOMAIN_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

    @classmethod
    def build_oauth_url(
        cls,
        subdomain: str,
        client_id: str,
        redirect_uri: str,
        state: str,
    ) -> str:
        sub = subdomain.strip().lower()
        if not cls._SUBDOMAIN_RE.match(sub):
            raise ValueError(f"Invalid Zendesk subdomain: {subdomain!r}")
        params = urlencode(
            {
                "response_type": "code",
                "redirect_uri": redirect_uri,
                "client_id": client_id,
                "scope": " ".join(cls.MINIMAL_SCOPES),
                "state": state,
            }
        )
        return f"https://{sub}.zendesk.com/oauth/authorizations/new?{params}"

    @classmethod
    def normalize_ticket(cls, tenant_id: str, raw_ticket: Mapping[str, Any]) -> VoiceRecord:
        ext_id = str(raw_ticket["id"])
        tags = {str(t).strip().lower() for t in (raw_ticket.get("tags") or [])}
        explicit_flag = raw_ticket.get("is_pre_purchase_qa")
        if explicit_flag is not None:
            is_pre_purchase = bool(explicit_flag)
        else:
            is_pre_purchase = bool(tags & cls._PRE_PURCHASE_TAGS)

        subject = str(raw_ticket.get("subject") or "").strip()
        description = str(raw_ticket.get("description") or "").strip()
        text = " — ".join(part for part in (subject, description) if part)

        source_code = "D18" if is_pre_purchase else "D13"
        record_type = "pre_purchase_qa" if is_pre_purchase else "support_ticket"

        return VoiceRecord(
            voice_id=f"zendesk:{record_type}:{ext_id}",
            tenant_id=tenant_id,
            source_code=source_code,
            platform="zendesk",
            record_type=record_type,
            external_id=ext_id,
            sku=str(raw_ticket["sku"]) if raw_ticket.get("sku") else None,
            text=text,
            rating=None,
            created_at=str(raw_ticket.get("created_at") or ""),
            is_pre_purchase_qa=is_pre_purchase,
            metadata={
                "status": raw_ticket.get("status"),
                "priority": raw_ticket.get("priority"),
                "tags": sorted(tags),
                "channel": raw_ticket.get("via", {}).get("channel") if isinstance(raw_ticket.get("via"), Mapping) else None,
            },
        )


class AmazonCsvTransitionAdapter:
    """Approval-period redacted CSV upload channel for Amazon Orders/Returns/Feedback (D09/D10/D16).

    Validates required columns, emits row-level errors, and strictly strips buyer PII
    columns before producing normalized VoiceRecord objects.
    """

    REQUIRED_COLUMNS: Dict[str, Tuple[str, ...]] = {
        "D09": ("amazon-order-id", "purchase-date", "sku", "order-status"),
        "D10": ("order-id", "return-date", "sku", "reason"),
        "D16": ("order-id", "date", "rating", "comments"),
    }

    PII_COLUMNS: frozenset = frozenset(
        {
            "buyer-email",
            "buyer-name",
            "buyer-phone-number",
            "recipient-name",
            "ship-address-1",
            "ship-address-2",
            "ship-address-3",
            "ship-postal-code",
            "buyer_email",
            "buyer_name",
            "buyer_phone",
            "customer_name",
            "customer_email",
            "customer_phone",
            "rater-email",
            "email",
            "phone",
            "address",
        }
    )

    @classmethod
    def _is_pii_column(cls, col_name: str) -> bool:
        norm = col_name.strip().lower()
        if norm in cls.PII_COLUMNS:
            return True
        for marker in ("email", "phone", "address", "recipient", "buyer-name", "buyer_name"):
            if marker in norm:
                return True
        return False

    @classmethod
    def parse_csv(
        cls,
        tenant_id: str,
        dataset_code: str,
        csv_text: str,
    ) -> CsvImportResult:
        code = dataset_code.strip().upper()
        if code not in cls.REQUIRED_COLUMNS:
            raise ValueError(f"Unsupported Amazon CSV dataset_code: {dataset_code!r}")

        reader = csv.DictReader(io.StringIO(csv_text))
        raw_headers = [h.strip() for h in (reader.fieldnames or []) if h is not None]
        header_set = {h.lower() for h in raw_headers}

        required = cls.REQUIRED_COLUMNS[code]
        missing = tuple(col for col in required if col not in header_set)
        stripped_pii = tuple(sorted(h for h in raw_headers if cls._is_pii_column(h)))

        if missing:
            return CsvImportResult(
                dataset_code=code,
                valid_records=(),
                row_errors=(),
                stripped_pii_columns=stripped_pii,
                missing_required_columns=missing,
            )

        valid_records: List[VoiceRecord] = []
        row_errors: List[CsvRowError] = []

        for row_idx, raw_row in enumerate(reader, start=2):
            # Normalize keys & strip PII columns immediately
            clean_row: Dict[str, str] = {}
            for k, v in raw_row.items():
                if k is None:
                    continue
                k_norm = k.strip().lower()
                if cls._is_pii_column(k_norm):
                    continue
                clean_row[k_norm] = (v or "").strip()

            # Required field presence check
            missing_vals = [col for col in required if not clean_row.get(col)]
            if missing_vals:
                for col in missing_vals:
                    row_errors.append(
                        CsvRowError(
                            row_number=row_idx,
                            column=col,
                            error_code="REQUIRED_FIELD_EMPTY",
                            message=f"Missing required value for column '{col}'",
                        )
                    )
                continue

            if code == "D09":
                ext_id = clean_row["amazon-order-id"]
                record = VoiceRecord(
                    voice_id=f"amazon_csv:d09:{ext_id}",
                    tenant_id=tenant_id,
                    source_code="D09",
                    platform="amazon_csv",
                    record_type="order",
                    external_id=ext_id,
                    sku=clean_row["sku"],
                    text=f"Amazon order {ext_id} status={clean_row['order-status']}",
                    rating=None,
                    created_at=clean_row["purchase-date"],
                    metadata={k: v for k, v in clean_row.items() if k not in {"amazon-order-id", "purchase-date", "sku"}},
                )
                valid_records.append(record)

            elif code == "D10":
                ext_id = clean_row["order-id"]
                customer_comments = clean_row.get("customer-comments", "")
                reason = clean_row["reason"]
                text = f"{reason}: {customer_comments}" if customer_comments else reason
                record = VoiceRecord(
                    voice_id=f"amazon_csv:d10:{ext_id}:{row_idx}",
                    tenant_id=tenant_id,
                    source_code="D10",
                    platform="amazon_csv",
                    record_type="return",
                    external_id=ext_id,
                    sku=clean_row["sku"],
                    text=text,
                    rating=None,
                    created_at=clean_row["return-date"],
                    metadata={k: v for k, v in clean_row.items() if k not in {"order-id", "return-date", "sku"}},
                )
                valid_records.append(record)

            elif code == "D16":
                ext_id = clean_row["order-id"]
                try:
                    rating_val = float(clean_row["rating"])
                    if not (1.0 <= rating_val <= 5.0):
                        raise ValueError("Rating out of 1..5 range")
                except ValueError:
                    row_errors.append(
                        CsvRowError(
                            row_number=row_idx,
                            column="rating",
                            error_code="INVALID_RATING",
                            message=f"Feedback rating must be between 1 and 5, got {clean_row['rating']!r}",
                        )
                    )
                    continue

                record = VoiceRecord(
                    voice_id=f"amazon_csv:d16:{ext_id}",
                    tenant_id=tenant_id,
                    source_code="D16",
                    platform="amazon_csv",
                    record_type="feedback",
                    external_id=ext_id,
                    sku=clean_row.get("sku") or None,
                    text=clean_row["comments"],
                    rating=rating_val,
                    created_at=clean_row["date"],
                    metadata={k: v for k, v in clean_row.items() if k not in {"order-id", "date", "rating", "comments"}},
                )
                valid_records.append(record)

        return CsvImportResult(
            dataset_code=code,
            valid_records=tuple(valid_records),
            row_errors=tuple(row_errors),
            stripped_pii_columns=stripped_pii,
            missing_required_columns=(),
        )


class SellerUploadAdapter:
    """Validates and normalizes seller-uploaded CSV tables:
    - D27: Batch Table (production batches)
    - D14: Survey NPS
    - D23: Capability Tags
    - D24: Cost Table
    - FULFILLMENT: Logistics & Fulfillment Anomalies
    - D13: Advertising Search Terms
    - LISTING_PACK: Listing Selling Points & Claims
    - D34: AI Search Visibility Samples
    """

    REQUIRED_COLUMNS: Dict[str, Tuple[str, ...]] = {
        "D27": ("batch_id", "sku", "production_date", "factory_name", "quantity"),
        "D14": ("response_id", "sku", "nps_score", "comment", "submitted_at"),
        "D23": ("sku", "capability_tag", "category"),
        "D24": ("sku", "unit_cost", "currency", "effective_date"),
        "FULFILLMENT": ("event_id", "sku", "country_code", "carrier", "issue_type", "occurred_at"),
        "D13": ("search_term", "sku", "impressions", "clicks", "spend", "orders"),
        "LISTING_PACK": ("sku", "country_code", "selling_point", "claim_text"),
        "D34": ("platform", "question", "brand_mentioned", "rank_position", "sampled_at"),
    }

    @classmethod
    def parse_csv(
        cls,
        tenant_id: str,
        dataset_code: str,
        csv_text: str,
    ) -> CsvImportResult:
        code = dataset_code.strip().upper()
        if code not in cls.REQUIRED_COLUMNS:
            raise ValueError(f"Unsupported Seller CSV dataset_code: {dataset_code!r}")

        reader = csv.DictReader(io.StringIO(csv_text))
        raw_headers = [h.strip().lower() for h in (reader.fieldnames or []) if h is not None]
        header_set = set(raw_headers)

        required = cls.REQUIRED_COLUMNS[code]
        missing = tuple(col for col in required if col not in header_set)
        if missing:
            return CsvImportResult(
                dataset_code=code,
                valid_records=(),
                row_errors=(),
                missing_required_columns=missing,
            )

        valid_records: List[Any] = []
        row_errors: List[CsvRowError] = []

        for row_idx, raw_row in enumerate(reader, start=2):
            row = {k.strip().lower(): (v or "").strip() for k, v in raw_row.items() if k is not None}
            missing_vals = [col for col in required if not row.get(col)]
            if missing_vals:
                for col in missing_vals:
                    row_errors.append(
                        CsvRowError(
                            row_number=row_idx,
                            column=col,
                            error_code="REQUIRED_FIELD_EMPTY",
                            message=f"Missing required value for '{col}'",
                        )
                    )
                continue

            if code == "D27":
                try:
                    qty = int(row["quantity"])
                    if qty <= 0:
                        raise ValueError("quantity must be > 0")
                except ValueError:
                    row_errors.append(
                        CsvRowError(row_idx, "quantity", "INVALID_INTEGER", f"Invalid quantity: {row['quantity']!r}")
                    )
                    continue
                valid_records.append(
                    {
                        "tenant_id": tenant_id,
                        "source_code": "D27",
                        "batch_id": row["batch_id"],
                        "sku": row["sku"],
                        "production_date": row["production_date"],
                        "factory_name": row["factory_name"],
                        "quantity": qty,
                        "defect_rate": float(row["defect_rate"]) if row.get("defect_rate") else None,
                    }
                )

            elif code == "D14":
                try:
                    nps = int(row["nps_score"])
                    if not (0 <= nps <= 10):
                        raise ValueError("nps_score must be 0..10")
                except ValueError:
                    row_errors.append(
                        CsvRowError(row_idx, "nps_score", "INVALID_NPS", f"NPS score must be integer 0..10, got {row['nps_score']!r}")
                    )
                    continue
                segment = "promoter" if nps >= 9 else ("passive" if nps >= 7 else "detractor")
                valid_records.append(
                    VoiceRecord(
                        voice_id=f"seller:d14:{row['response_id']}",
                        tenant_id=tenant_id,
                        source_code="D14",
                        platform="seller_upload",
                        record_type="nps_survey",
                        external_id=row["response_id"],
                        sku=row["sku"],
                        text=row["comment"],
                        rating=float(nps),
                        created_at=row["submitted_at"],
                        metadata={"nps_score": nps, "nps_segment": segment},
                    )
                )

            elif code == "D23":
                valid_records.append(
                    {
                        "tenant_id": tenant_id,
                        "source_code": "D23",
                        "sku": row["sku"],
                        "capability_tag": row["capability_tag"],
                        "category": row["category"],
                        "spec_value": row.get("spec_value") or None,
                    }
                )

            elif code == "D24":
                try:
                    unit_cost = float(row["unit_cost"])
                    if unit_cost < 0:
                        raise ValueError("unit_cost must be >= 0")
                except ValueError:
                    row_errors.append(
                        CsvRowError(row_idx, "unit_cost", "INVALID_COST", f"Invalid unit_cost: {row['unit_cost']!r}")
                    )
                    continue
                valid_records.append(
                    {
                        "tenant_id": tenant_id,
                        "source_code": "D24",
                        "sku": row["sku"],
                        "unit_cost": unit_cost,
                        "currency": row["currency"].upper(),
                        "effective_date": row["effective_date"],
                        "return_handling_cost": float(row["return_handling_cost"]) if row.get("return_handling_cost") else 0.0,
                        "warranty_cost": float(row["warranty_cost"]) if row.get("warranty_cost") else 0.0,
                    }
                )

            elif code == "FULFILLMENT":
                valid_records.append(
                    {
                        "tenant_id": tenant_id,
                        "source_code": "FULFILLMENT",
                        "event_id": row["event_id"],
                        "sku": row["sku"],
                        "country_code": row["country_code"].upper(),
                        "carrier": row["carrier"],
                        "issue_type": row["issue_type"],
                        "occurred_at": row["occurred_at"],
                        "notes": row.get("notes") or "",
                    }
                )

            elif code == "D13":
                try:
                    impr = int(row["impressions"])
                    clicks = int(row["clicks"])
                    spend = float(row["spend"])
                    orders = int(row["orders"])
                    if impr < 0 or clicks < 0 or spend < 0 or orders < 0:
                        raise ValueError("negative ad metric")
                except ValueError:
                    row_errors.append(
                        CsvRowError(row_idx, "spend", "INVALID_COST", "广告指标必须为非负数值")
                    )
                    continue
                valid_records.append(
                    {
                        "tenant_id": tenant_id,
                        "source_code": "D13",
                        "search_term": row["search_term"],
                        "sku": row["sku"],
                        "impressions": impr,
                        "clicks": clicks,
                        "spend": spend,
                        "orders": orders,
                        "sales": float(row["sales"]) if row.get("sales") else 0.0,
                    }
                )

            elif code == "LISTING_PACK":
                valid_records.append(
                    {
                        "tenant_id": tenant_id,
                        "source_code": "LISTING_PACK",
                        "sku": row["sku"],
                        "country_code": row["country_code"].upper(),
                        "selling_point": row["selling_point"],
                        "claim_text": row["claim_text"],
                    }
                )

            elif code == "D34":
                mentioned = row["brand_mentioned"].lower() in ("1", "true", "yes", "是")
                try:
                    rank_pos = int(row["rank_position"]) if row["rank_position"] not in ("0", "-", "") else 0
                except ValueError:
                    rank_pos = 0
                valid_records.append(
                    {
                        "tenant_id": tenant_id,
                        "source_code": "D34",
                        "platform": row["platform"],
                        "question": row["question"],
                        "brand_mentioned": mentioned,
                        "rank_position": rank_pos,
                        "sampled_at": row["sampled_at"],
                    }
                )

        return CsvImportResult(
            dataset_code=code,
            valid_records=tuple(valid_records),
            row_errors=tuple(row_errors),
            missing_required_columns=(),
        )


@dataclass(frozen=True)
class ConclusionRequirement:
    """Analytical conclusion item and the D-code data sources required to unlock it."""

    conclusion_id: str
    title_cn: str
    required_sources: Tuple[str, ...]


@dataclass(frozen=True)
class N2UpgradePreview:
    """Preview of N2 Authorization-Upgrade gap closure before connecting a platform."""

    platform: str
    newly_unlocked_sources: Tuple[str, ...]
    unlocked_conclusions: Tuple[str, ...]
    gap_closure_count: int
    summary_cn: str


@dataclass(frozen=True)
class N2UpgradeDiff:
    """Actual before/after upgrade diff once new D-code sources are authorized."""

    newly_added_sources: Tuple[str, ...]
    before_unlocked: Tuple[str, ...]
    after_unlocked: Tuple[str, ...]
    newly_unlocked_conclusions: Tuple[str, ...]
    remaining_gaps: Tuple[str, ...]
    gap_closure_count: int
    coverage_before: float
    coverage_after: float


class N2UpgradeCalculator:
    """Computes N2 Authorization-Upgrade preview and actual before/after diff."""

    PLATFORM_SOURCES: Dict[str, Tuple[str, ...]] = {
        "shopify": ("D09", "D10", "D11"),
        "zendesk": ("D13", "D18"),
        "amazon_sp_api": ("D09", "D10", "D16"),
        "amazon_csv": ("D09", "D10", "D16"),
        "seller_upload": ("D14", "D23", "D24", "D27"),
    }

    DEFAULT_CONCLUSIONS: Tuple[ConclusionRequirement, ...] = (
        ConclusionRequirement("CONC-01", "退货率与退货原因归因分析", ("D09", "D10")),
        ConclusionRequirement("CONC-02", "独立站商品评论情感与主题归因", ("D11",)),
        ConclusionRequirement("CONC-03", "售后工单高频痛点与响应效率诊断", ("D13",)),
        ConclusionRequirement("CONC-04", "售前咨询与转化阻碍分析 (Q&A)", ("D18",)),
        ConclusionRequirement("CONC-05", "卖家反馈与履约体验监控", ("D16",)),
        ConclusionRequirement("CONC-06", "NPS 净推荐值与忠实度分群", ("D14",)),
        ConclusionRequirement("CONC-07", "生产批次质量异常溯源", ("D10", "D27")),
        ConclusionRequirement("CONC-08", "退换货与售后财务损失核算", ("D10", "D24")),
        ConclusionRequirement("CONC-09", "卖点能力标签与用户预期落差评估", ("D11", "D23")),
        ConclusionRequirement("CONC-10", "全链路售前-售后体验闭环诊断", ("D13", "D18", "D10")),
    )

    def __init__(
        self,
        conclusions: Optional[Sequence[ConclusionRequirement]] = None,
        platform_sources: Optional[Mapping[str, Sequence[str]]] = None,
    ) -> None:
        self._conclusions = tuple(conclusions) if conclusions is not None else self.DEFAULT_CONCLUSIONS
        if platform_sources is not None:
            self._platform_sources = {k.lower(): tuple(s.upper() for s in v) for k, v in platform_sources.items()}
        else:
            self._platform_sources = dict(self.PLATFORM_SOURCES)

    def _unlocked_for(self, sources: Set[str]) -> Tuple[str, ...]:
        unlocked = [
            c.conclusion_id
            for c in self._conclusions
            if all(req in sources for req in c.required_sources)
        ]
        return tuple(unlocked)

    def preview_platform_upgrade(
        self,
        current_sources: Iterable[str],
        platform: str,
    ) -> N2UpgradePreview:
        plat = platform.strip().lower()
        if plat not in self._platform_sources:
            raise ValueError(f"Unsupported platform for N2 upgrade preview: {platform!r}")

        before_set = {s.strip().upper() for s in current_sources}
        plat_sources = set(self._platform_sources[plat])
        after_set = before_set | plat_sources

        before_unlocked = set(self._unlocked_for(before_set))
        after_unlocked = self._unlocked_for(after_set)
        newly_unlocked = tuple(cid for cid in after_unlocked if cid not in before_unlocked)
        newly_added_sources = tuple(sorted(plat_sources - before_set))
        count = len(newly_unlocked)

        return N2UpgradePreview(
            platform=plat,
            newly_unlocked_sources=newly_added_sources,
            unlocked_conclusions=newly_unlocked,
            gap_closure_count=count,
            summary_cn=f"接入该平台预计可补齐 {count} 项结论缺口",
        )

    def compute_upgrade_diff(
        self,
        before_sources: Iterable[str],
        after_sources: Iterable[str],
    ) -> N2UpgradeDiff:
        before_set = {s.strip().upper() for s in before_sources}
        after_set = {s.strip().upper() for s in after_sources}

        before_unlocked = self._unlocked_for(before_set)
        after_unlocked = self._unlocked_for(after_set)
        before_unlocked_set = set(before_unlocked)
        after_unlocked_set = set(after_unlocked)

        newly_unlocked = tuple(cid for cid in after_unlocked if cid not in before_unlocked_set)
        remaining_gaps = tuple(
            c.conclusion_id for c in self._conclusions if c.conclusion_id not in after_unlocked_set
        )
        total = len(self._conclusions) or 1

        return N2UpgradeDiff(
            newly_added_sources=tuple(sorted(after_set - before_set)),
            before_unlocked=before_unlocked,
            after_unlocked=after_unlocked,
            newly_unlocked_conclusions=newly_unlocked,
            remaining_gaps=remaining_gaps,
            gap_closure_count=len(newly_unlocked),
            coverage_before=len(before_unlocked) / total,
            coverage_after=len(after_unlocked) / total,
        )
