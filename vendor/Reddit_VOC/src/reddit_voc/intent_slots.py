"""Intent-slot parsing for the Feishu answer path (Wave 1 T5').

The query service only accepts explicit UTC half-open windows and exact entity
ids. This module owns the layer above it: natural-language slot vocabulary and
the Asia/Shanghai calendar boundaries users actually mean by "本周" or "昨天".

Design rules:

* pure and deterministic — the caller injects ``now``, there is no clock, no
  network and no LLM in this path;
* slots the release-pinned index cannot execute yet (brand, community,
  sentiment, severity) are reported in ``unsupported_slots`` rather than
  silently dropped;
* entity resolution reuses the governed ledger via ``query_service`` helpers so
  a family/SPU maps to exactly the same ids the answer path uses.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any
from zoneinfo import ZoneInfo

from . import brands
from .query_service import (
    _ledger_family_categories,
    _ledger_spu_entries,
    _load_ledger,
    _resolve_category,
    _resolve_entity,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")

# Canonical reporting order, so the tuple is stable across calls.
UNSUPPORTED_ORDER = ("brand", "community", "sentiment", "severity")

# Topics present in the release-pinned index. Terms are matched with the same
# boundary rules the query service uses: Chinese by substring, ASCII by word
# boundary.
TOPIC_TERMS: dict[str, tuple[str, ...]] = {
    "troubleshooting": (
        "troubleshooting",
        "troubleshoot",
        "故障",
        "报错",
        "排查",
        "漏水",
        "不工作",
        "坏掉",
    ),
    "customer_service": ("customer service", "客服", "售后", "退货", "退款"),
    "product_evaluation": ("product evaluation", "评测", "测评", "使用体验"),
    "purchase_decision": ("purchase decision", "值得买", "选购", "购买建议"),
    "competitor_comparison": ("competitor comparison", "对比", "比较", "versus", "vs"),
    "insurance": ("insurance", "保险"),
    "work_scenario": ("work scenario", "工作场景", "上班"),
}

NEGATIVE_TERMS = (
    "差评",
    "负面",
    "抱怨",
    "吐槽",
    "不满",
    "噪音",
    "negative",
    "complaint",
    "complaints",
)
POSITIVE_TERMS = ("好评", "正面", "满意", "positive", "praise")

HIGH_SEVERITY_TERMS = ("严重", "紧急", "高危", "致命", "urgent", "critical", "severe")

# Ordered most-specific first: 「上周」/「本月」 must win over any broader term.
WINDOW_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("today", re.compile(r"今天|今日|\btoday\b", re.IGNORECASE)),
    ("yesterday", re.compile(r"昨天|昨日|\byesterday\b", re.IGNORECASE)),
    (
        "last_week",
        re.compile(r"上周|上星期|上个星期|\blast week\b", re.IGNORECASE),
    ),
    (
        "this_week",
        re.compile(r"本周|这周|这星期|本星期|\bthis week\b", re.IGNORECASE),
    ),
    ("this_month", re.compile(r"本月|这个月|\bthis month\b", re.IGNORECASE)),
    (
        "last_7_days",
        re.compile(r"(?:近|最近|过去)\s*7\s*天|\blast (?:7|seven) days?\b", re.IGNORECASE),
    ),
    (
        "last_30_days",
        re.compile(
            r"(?:近|最近|过去)\s*30\s*天|\blast (?:30|thirty) days?\b", re.IGNORECASE
        ),
    ),
)

COMMUNITY_PATTERN = re.compile(r"(?<![A-Za-z0-9_])r/([A-Za-z0-9_]{2,64})")


@dataclass(frozen=True)
class IntentSlots:
    """Slots extracted from one user message.

    ``window_start_utc``/``window_end_utc`` are ``None`` together. ``window``
    returns the tuple form the query service accepts, or ``None``.
    """

    intent: str  # entity_query | topic_query | general
    brand_ids: tuple[str, ...] = ()
    competitor_brand_ids: tuple[str, ...] = ()
    spu_id: str | None = None
    family_id: str | None = None
    category_id: str | None = None
    topic: str | None = None
    window_start_utc: str | None = None
    window_end_utc: str | None = None
    community: str | None = None
    sentiment: str | None = None
    severity: str | None = None
    unsupported_slots: tuple[str, ...] = ()

    @property
    def window(self) -> tuple[str, str] | None:
        if self.window_start_utc is None or self.window_end_utc is None:
            return None
        return (self.window_start_utc, self.window_end_utc)


@dataclass(frozen=True)
class QueryPlan:
    """Which query the router should run, with only executable filters."""

    kind: str  # entity_query | topic_query | general
    query: str
    kwargs: dict[str, Any] = field(default_factory=dict)
    unsupported_slots: tuple[str, ...] = ()


def _contains(haystack: str, needle: str) -> bool:
    if any("一" <= ch <= "鿿" for ch in needle):
        return needle in haystack
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", haystack))


def _match_topic(text: str) -> str | None:
    lowered = text.lower()
    best: tuple[int, int, str] | None = None
    for order, (topic, terms) in enumerate(TOPIC_TERMS.items()):
        for term in terms:
            if _contains(lowered, term.lower()):
                candidate = (len(term), -order, topic)
                if best is None or candidate > best:
                    best = candidate
    return best[2] if best else None


def _match_sentiment(text: str) -> str | None:
    lowered = text.lower()
    negative = any(_contains(lowered, term) for term in NEGATIVE_TERMS)
    positive = any(_contains(lowered, term) for term in POSITIVE_TERMS)
    if negative and positive:
        return "mixed"
    if negative:
        return "negative"
    if positive:
        return "positive"
    return None


def _match_severity(text: str) -> str | None:
    lowered = text.lower()
    if any(_contains(lowered, term) for term in HIGH_SEVERITY_TERMS):
        return "high"
    return None


def _match_community(text: str) -> str | None:
    match = COMMUNITY_PATTERN.search(text)
    return match.group(1) if match else None


def _midnight_utc(day: date) -> tuple[datetime, datetime]:
    """Local midnight of ``day`` as aware datetimes in Shanghai."""
    start = datetime(day.year, day.month, day.day, tzinfo=SHANGHAI)
    end = datetime(day.year, day.month, day.day, tzinfo=SHANGHAI) + timedelta(days=1)
    return start, end


def _window_bounds(kind: str, now: datetime) -> tuple[datetime, datetime]:
    local_now = now.astimezone(SHANGHAI)
    today = local_now.date()
    if kind == "today":
        return _midnight_utc(today)
    if kind == "yesterday":
        return _midnight_utc(today - timedelta(days=1))
    if kind == "this_week":
        monday = today - timedelta(days=today.weekday())
        start, _ = _midnight_utc(monday)
        end, _ = _midnight_utc(monday + timedelta(days=7))
        return start, end
    if kind == "last_week":
        monday = today - timedelta(days=today.weekday() + 7)
        start, _ = _midnight_utc(monday)
        end, _ = _midnight_utc(monday + timedelta(days=7))
        return start, end
    if kind == "this_month":
        first = today.replace(day=1)
        start, _ = _midnight_utc(first)
        next_month = (first + timedelta(days=32)).replace(day=1)
        end, _ = _midnight_utc(next_month)
        return start, end
    if kind == "last_7_days":
        return now - timedelta(days=7), now
    if kind == "last_30_days":
        return now - timedelta(days=30), now
    raise ValueError(f"unknown window kind: {kind}")


def _to_utc_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _match_window(text: str, now: datetime) -> tuple[str, str] | None:
    for kind, pattern in WINDOW_PATTERNS:
        if pattern.search(text):
            start, end = _window_bounds(kind, now)
            return (_to_utc_z(start), _to_utc_z(end))
    return None


def parse_intent_slots(
    text: str, *, now: datetime, ledger_path: str | None = None
) -> IntentSlots:
    """Extract executable and unsupported slots from one message.

    ``now`` must be timezone-aware; a naive datetime is rejected because every
    calendar boundary below is defined in Asia/Shanghai.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be a timezone-aware datetime")

    found_brands = brands.find_brands(text)
    subject_ids = brands.subject_brand_ids()
    competitor_ids = brands.competitor_brand_ids()
    brand_ids = tuple(sorted(brand for brand in found_brands if brand in subject_ids))
    competitor_brand_ids = tuple(
        sorted(brand for brand in found_brands if brand in competitor_ids)
    )

    ledger = _load_ledger(ledger_path)
    spu_id, family_id = _resolve_entity(text)
    if spu_id:
        entry = _ledger_spu_entries(ledger).get(spu_id.upper())
        if entry:
            family_id = entry.get("family_id") or family_id

    category_id: str | None = None
    if family_id:
        category_id = _ledger_family_categories(ledger).get(family_id)
    if category_id is None:
        category_id = _resolve_category(text, ledger)

    topic = _match_topic(text)
    window = _match_window(text, now)
    community = _match_community(text)
    sentiment = _match_sentiment(text)
    severity = _match_severity(text)

    unsupported = {
        "brand": bool(brand_ids or competitor_brand_ids),
        "community": community is not None,
        "sentiment": sentiment is not None,
        "severity": severity is not None,
    }
    unsupported_slots = tuple(
        slot for slot in UNSUPPORTED_ORDER if unsupported[slot]
    )

    if topic:
        intent = "topic_query"
    elif spu_id or family_id or category_id:
        intent = "entity_query"
    else:
        intent = "general"

    return IntentSlots(
        intent=intent,
        brand_ids=brand_ids,
        competitor_brand_ids=competitor_brand_ids,
        spu_id=spu_id,
        family_id=family_id,
        category_id=category_id,
        topic=topic,
        window_start_utc=window[0] if window else None,
        window_end_utc=window[1] if window else None,
        community=community,
        sentiment=sentiment,
        severity=severity,
        unsupported_slots=unsupported_slots,
    )


def build_query_plan(text: str, slots: IntentSlots) -> QueryPlan:
    """Map slots onto the exact call the query service can execute.

    Entity queries keep the original text because ``query_entity`` performs the
    governed degradation itself. Topic queries pass the canonical topic plus at
    most one binding filter (spu > family > category) and the window.
    """
    if slots.intent == "topic_query" and slots.topic:
        kwargs: dict[str, Any] = {}
        if slots.window is not None:
            kwargs["window"] = slots.window
        if slots.spu_id:
            kwargs["spu_id"] = slots.spu_id
        elif slots.family_id:
            kwargs["family_id"] = slots.family_id
        elif slots.category_id:
            kwargs["category_id"] = slots.category_id
        return QueryPlan(
            kind="topic_query",
            query=slots.topic,
            kwargs=kwargs,
            unsupported_slots=slots.unsupported_slots,
        )
    if slots.intent == "entity_query":
        kwargs = {}
        if slots.window is not None:
            kwargs["window"] = slots.window
        return QueryPlan(
            kind="entity_query",
            query=text,
            kwargs=kwargs,
            unsupported_slots=slots.unsupported_slots,
        )
    return QueryPlan(
        kind="general",
        query=text,
        kwargs={},
        unsupported_slots=slots.unsupported_slots,
    )
