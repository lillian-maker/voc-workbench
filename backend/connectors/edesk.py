"""eDesk Open API v2 read-only puller (D17 option B).

Sync follows eDesk's documented recipe: tickets ordered by `last_updated_at` ascending,
followed by `paginator.nextCursor` until null; store the largest `last_updated_at` seen but
never later than the run start; the next run starts a few minutes before that mark. Only
customer (Incoming) messages become voices. Ticket contacts are never requested.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple
from urllib.parse import urlencode

from .http_transport import ApiClient, ReadOnlyGuard, TokenBucket, Transport
from .message_text import ScrubbedText, find_asins, scrub_message

BASE_URL = "https://api.edesk.com/v1"
RATE_PER_S = 2.0
WATERMARK_OVERLAP = timedelta(minutes=5)
MESSAGES_PER_PAGE = 100
MAX_MESSAGE_PAGES = 20
DEFAULT_BACKFILL = timedelta(days=90)

# Ticket fields kept for analysis. Everything else (contact, owner, custom fields, ship-to) is dropped.
TICKET_FIELDS = ("id", "type", "channel_id", "status", "external_order_id", "last_updated_at", "marketplace_product_ids")


def _iso_z(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_edesk_time(value: Any) -> Optional[datetime]:
    """eDesk tickets use 'YYYY-MM-DD HH:MM:SS' UTC strings; messages use Unix seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    text = str(value).strip().replace("Z", "+00:00").replace(" ", "T", 1)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def make_client(
    token: str,
    transport: Transport,
    *,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
) -> "EdeskClient":
    api = ApiClient(
        transport=transport,
        guard=ReadOnlyGuard(),
        bucket=TokenBucket(RATE_PER_S, RATE_PER_S, clock=clock, sleep=sleep),
        sleep=sleep,
    )
    return EdeskClient(api, token)


@dataclass
class EdeskClient:
    api: ApiClient
    token: str = field(repr=False)

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}

    def list_channels(self) -> List[Mapping[str, Any]]:
        data = self.api.get_json(f"{BASE_URL}/channels", self._headers()) or {}
        return list(data.get("data") or [])

    def ticket_pages(self, updated_since: datetime) -> Iterator[Tuple[List[Mapping[str, Any]], Optional[str]]]:
        cursor: Optional[str] = None
        while True:
            query = {
                "order_by": "last_updated_at",
                "order_direction": "asc",
                "filter_last_updated_at_gte": _iso_z(updated_since),
                "include": "marketplace_product_ids",
            }
            if cursor:
                query["cursor"] = cursor
            data = self.api.get_json(f"{BASE_URL}/tickets?{urlencode(query)}", self._headers()) or {}
            cursor = ((data.get("paginator") or {}).get("nextCursor")) or None
            yield list(data.get("data") or []), cursor
            if cursor is None:
                return

    def ticket(self, ticket_id: int) -> Mapping[str, Any]:
        query = urlencode({"include": "marketplace_product_ids"})
        data = self.api.get_json(f"{BASE_URL}/tickets/{int(ticket_id)}?{query}", self._headers()) or {}
        return data.get("data") if isinstance(data.get("data"), Mapping) else data

    def ticket_messages(self, ticket_id: int) -> List[Mapping[str, Any]]:
        out: List[Mapping[str, Any]] = []
        for page in range(1, MAX_MESSAGE_PAGES + 1):
            query = urlencode({"page": page, "itemsPerPage": MESSAGES_PER_PAGE})
            data = self.api.get_json(f"{BASE_URL}/tickets/{int(ticket_id)}/messages?{query}", self._headers()) or {}
            items = list(data.get("data") or [])
            if not items:
                break
            out.extend(items)
            total = (data.get("paginator") or {}).get("totalItemsCount")
            if isinstance(total, int) and len(out) >= total:
                break
        return out


def slim_ticket(ticket: Mapping[str, Any]) -> Dict[str, Any]:
    return {k: ticket.get(k) for k in TICKET_FIELDS if k in ticket}


@dataclass(frozen=True)
class EdeskVoice:
    message_ref_hash: str
    ticket_ref_hash: str
    scrubbed: ScrubbedText
    occurred_at: datetime
    ticket_type: Optional[str]
    asins: Tuple[str, ...]


def message_to_voice(
    ticket: Mapping[str, Any], message: Mapping[str, Any], hasher: Callable[[str, str], str]
) -> Optional[EdeskVoice]:
    if str(message.get("direction") or "") != "Incoming":
        return None
    body = message.get("body")
    if not body:
        return None
    scrubbed = scrub_message(str(body), hasher, is_html=True)
    if scrubbed is None:
        return None
    order_hash = scrubbed.order_ref_hash
    if order_hash is None and ticket.get("external_order_id") not in (None, ""):
        order_hash = hasher("order", str(ticket["external_order_id"]))
    occurred = parse_edesk_time(message.get("created_at")) or parse_edesk_time(ticket.get("last_updated_at"))
    asins = tuple(a for a in (ticket.get("marketplace_product_ids") or []) if isinstance(a, str)) or tuple(
        find_asins(str(message.get("subject") or ""), str(body))
    )
    return EdeskVoice(
        message_ref_hash=hasher("edesk_message", str(message.get("id"))),
        ticket_ref_hash=hasher("edesk_ticket", str(ticket.get("id"))),
        scrubbed=ScrubbedText(scrubbed.text, scrubbed.findings, order_hash),
        occurred_at=occurred or datetime.now(timezone.utc),
        ticket_type=str(ticket.get("type")) if ticket.get("type") else None,
        asins=asins,
    )


def next_watermark(current: Optional[datetime], seen: Optional[datetime], run_started: datetime) -> Optional[datetime]:
    """Largest last_updated_at received, capped at the run start (tickets can carry future times)."""
    if seen is None:
        return current
    capped = min(seen, run_started)
    return max(capped, current) if current else capped


def sync_start(watermark: Optional[datetime], run_started: datetime) -> datetime:
    return (watermark - WATERMARK_OVERLAP) if watermark else (run_started - DEFAULT_BACKFILL)
