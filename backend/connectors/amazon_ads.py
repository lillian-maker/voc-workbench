"""Amazon Ads search-term reports (D17 part 2.5).

Login with Amazon is a separate client from SP-API. Reports are asynchronous: create, poll,
then download a GZIP_JSON file from a pre-signed URL. `AdsReportProvider` hides the report
API version so the Reporting v3 shutdown (2027-06-30) only needs a new provider class.
Search terms are shopper queries, so each term is redacted and stored with a keyed hash.
"""

from __future__ import annotations

import abc
import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from urllib.parse import urlencode

from ..core.pii import redact_pii
from .http_transport import ApiClient, ConnectorHttpError, HttpResponse, ReadOnlyGuard

SCOPE = "advertising::campaign_management"

API_HOSTS = {
    "na": "advertising-api.amazon.com",
    "eu": "advertising-api-eu.amazon.com",
    "fe": "advertising-api-fe.amazon.com",
}
TOKEN_URLS = {
    "na": "https://api.amazon.com/auth/o2/token",
    "eu": "https://api.amazon.co.uk/auth/o2/token",
    "fe": "https://api.amazon.co.jp/auth/o2/token",
}
CONSENT_URLS = {
    "na": "https://www.amazon.com/ap/oa",
    "eu": "https://eu.account.amazon.com/ap/oa",
    "fe": "https://apac.account.amazon.com/ap/oa",
}

MAX_SPAN_DAYS = 31


@dataclass(frozen=True)
class ReportSpec:
    report_type: str
    ad_product: str
    retention_days: int
    attribution_days: int
    columns: Tuple[str, ...]
    keyword_col: str
    purchases_col: str
    sales_col: str
    units_col: str


REPORT_SPECS: Dict[str, ReportSpec] = {
    "spSearchTerm": ReportSpec(
        "spSearchTerm", "SPONSORED_PRODUCTS", 65, 7,
        ("date", "campaignId", "campaignName", "adGroupId", "adGroupName", "keywordId", "keyword",
         "matchType", "targeting", "searchTerm", "impressions", "clicks", "cost", "purchases7d",
         "sales7d", "unitsSoldClicks7d", "campaignBudgetCurrencyCode"),
        "keyword", "purchases7d", "sales7d", "unitsSoldClicks7d",
    ),
    "sbSearchTerm": ReportSpec(
        "sbSearchTerm", "SPONSORED_BRANDS", 60, 14,
        ("date", "campaignId", "campaignName", "adGroupId", "adGroupName", "keywordId", "keywordText",
         "matchType", "searchTerm", "impressions", "clicks", "cost", "purchases", "sales", "unitsSold",
         "campaignBudgetCurrencyCode"),
        "keywordText", "purchases", "sales", "unitsSold",
    ),
}

_DUPLICATE_RE = re.compile(r"duplicate of\s*:?\s*([A-Za-z0-9-]{8,})", re.IGNORECASE)


def ads_guard() -> ReadOnlyGuard:
    """Reads plus the two POSTs the flow needs: token exchange and report creation."""
    posts = {(h, "/reporting/reports") for h in API_HOSTS.values()}
    posts |= {(u.split("/")[2], "/auth/o2/token") for u in TOKEN_URLS.values()}
    return ReadOnlyGuard(frozenset(posts))


def consent_url(region: str, client_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode({"client_id": client_id, "scope": SCOPE, "response_type": "code", "redirect_uri": redirect_uri, "state": state})
    return f"{CONSENT_URLS[region]}?{query}"


@dataclass(frozen=True)
class LwaTokens:
    access_token: str
    refresh_token: Optional[str]
    expires_in: int

    def __repr__(self) -> str:
        return f"LwaTokens(expires_in={self.expires_in}, access_token='***')"


def _token_call(api: ApiClient, region: str, form: Mapping[str, str]) -> LwaTokens:
    resp = api.request(
        "POST",
        TOKEN_URLS[region],
        {"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
        urlencode(dict(form)).encode("utf-8"),
    )
    data = resp.json() or {}
    if not data.get("access_token"):
        raise ConnectorHttpError(resp.status, "token response without access_token")
    return LwaTokens(str(data["access_token"]), data.get("refresh_token"), int(data.get("expires_in") or 3600))


def exchange_code(api: ApiClient, region: str, code: str, client_id: str, client_secret: str, redirect_uri: str) -> LwaTokens:
    return _token_call(api, region, {
        "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
        "client_id": client_id, "client_secret": client_secret,
    })


def refresh_access(api: ApiClient, region: str, refresh_token: str, client_id: str, client_secret: str) -> LwaTokens:
    tokens = _token_call(api, region, {
        "grant_type": "refresh_token", "refresh_token": refresh_token,
        "client_id": client_id, "client_secret": client_secret,
    })
    return LwaTokens(tokens.access_token, tokens.refresh_token or refresh_token, tokens.expires_in)


def _headers(client_id: str, access_token: str, profile_id: Optional[str] = None) -> Dict[str, str]:
    h = {"Authorization": f"Bearer {access_token}", "Amazon-Advertising-API-ClientId": client_id, "Accept": "application/json"}
    if profile_id:
        h["Amazon-Advertising-API-Scope"] = str(profile_id)
    return h


def list_profiles(api: ApiClient, region: str, client_id: str, access_token: str) -> List[Dict[str, str]]:
    """Only the ids needed to request reports; account names stay with Amazon."""
    data = api.get_json(f"https://{API_HOSTS[region]}/v2/profiles", _headers(client_id, access_token)) or []
    out = []
    for p in data:
        if p.get("profileId") is None:
            continue
        info = p.get("accountInfo") or {}
        if info.get("type") not in (None, "seller", "vendor"):
            continue
        out.append({
            "profile_id": str(p["profileId"]),
            "country_code": str(p.get("countryCode") or ""),
            "currency": str(p.get("currencyCode") or ""),
        })
    return out


class AdsReportProvider(abc.ABC):
    """One reporting API generation: create, poll, fetch rows."""

    @abc.abstractmethod
    def create(self, profile_id: str, spec: ReportSpec, start: date, end: date) -> str: ...

    @abc.abstractmethod
    def status(self, profile_id: str, report_id: str) -> Tuple[str, Optional[str], Optional[str]]:
        """(pending|completed|failed, download url, failure reason)."""

    @abc.abstractmethod
    def rows(self, url: str) -> List[Mapping[str, Any]]: ...


class ReportingV3Provider(AdsReportProvider):
    def __init__(self, api: ApiClient, region: str, client_id: str, access_token: str) -> None:
        self.api, self.region, self.client_id, self.access_token = api, region, client_id, access_token
        self.base = f"https://{API_HOSTS[region]}"

    def create(self, profile_id: str, spec: ReportSpec, start: date, end: date) -> str:
        body = {
            "name": f"customer-voice {spec.report_type} {start.isoformat()}..{end.isoformat()}",
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "configuration": {
                "adProduct": spec.ad_product,
                "groupBy": ["searchTerm"],
                "columns": list(spec.columns),
                "reportTypeId": spec.report_type,
                "timeUnit": "DAILY",
                "format": "GZIP_JSON",
            },
        }
        headers = dict(_headers(self.client_id, self.access_token, profile_id))
        headers["Content-Type"] = "application/vnd.createasyncreportrequest.v3+json"
        resp = self.api.request(
            "POST", f"{self.base}/reporting/reports", headers, json.dumps(body).encode("utf-8"), ok=(200, 202, 425)
        )
        data = resp.json() or {}
        if resp.status == 425:
            # Same report already requested: Amazon names the original id in the error detail.
            existing = duplicate_report_id(str(data.get("detail") or data.get("message") or ""))
            if not existing:
                raise ConnectorHttpError(425, "duplicate report without an id")
            return existing
        return str(data["reportId"])

    def status(self, profile_id: str, report_id: str) -> Tuple[str, Optional[str], Optional[str]]:
        data = self.api.get_json(
            f"{self.base}/reporting/reports/{report_id}", _headers(self.client_id, self.access_token, profile_id)
        ) or {}
        raw = str(data.get("status") or "").upper()
        if raw == "COMPLETED" and data.get("url"):
            return "completed", str(data["url"]), None
        if raw in ("FAILED", "FAILURE", "CANCELLED"):
            return "failed", None, str(data.get("failureReason") or raw.lower())[:200]
        return "pending", None, None

    def rows(self, url: str) -> List[Mapping[str, Any]]:
        resp: HttpResponse = self.api.request("GET", url, {})
        data = resp.json() or []
        return [r for r in data if isinstance(r, Mapping)]


def report_window(last_loaded: Optional[date], today: date, spec: ReportSpec) -> Optional[Tuple[date, date]]:
    """Next date range to request: up to yesterday, at most 31 days, never older than retention."""
    end = today - timedelta(days=1)
    earliest = today - timedelta(days=spec.retention_days - 1)
    start = (last_loaded + timedelta(days=1)) if last_loaded else end - timedelta(days=MAX_SPAN_DAYS - 1)
    start = max(start, earliest)
    if start > end:
        return None
    end = min(end, start + timedelta(days=MAX_SPAN_DAYS - 1))
    return start, end


def _num(value: Any, cast: Callable[[Any], Any]) -> Any:
    try:
        return cast(value) if value not in (None, "") else cast(0)
    except (TypeError, ValueError):
        return cast(0)


def normalize_row(spec: ReportSpec, row: Mapping[str, Any], hasher: Callable[[str, str], str]) -> Optional[Dict[str, Any]]:
    term = str(row.get("searchTerm") or "").strip()
    if not term or not row.get("date") or row.get("campaignId") in (None, "") or row.get("adGroupId") in (None, ""):
        return None
    redacted, _ = redact_pii(term)
    return {
        "ad_product": spec.ad_product,
        "report_date": str(row["date"])[:10],
        "campaign_id": str(row["campaignId"]),
        "campaign_name": row.get("campaignName"),
        "ad_group_id": str(row["adGroupId"]),
        "ad_group_name": row.get("adGroupName"),
        "keyword_id": str(row.get("keywordId") or ""),
        "keyword_text": row.get(spec.keyword_col),
        "match_type": row.get("matchType"),
        "targeting": row.get("targeting"),
        "search_term_redacted": redacted[:300],
        "search_term_hash": hasher("search_term", term.lower()),
        "impressions": _num(row.get("impressions"), int),
        "clicks": _num(row.get("clicks"), int),
        "cost": _num(row.get("cost"), float),
        "purchases": _num(row.get(spec.purchases_col), int),
        "sales": _num(row.get(spec.sales_col), float),
        "units_sold": _num(row.get(spec.units_col), int),
        "attribution_window_days": spec.attribution_days,
        "currency": row.get("campaignBudgetCurrencyCode"),
    }


def duplicate_report_id(message: str) -> Optional[str]:
    m = _DUPLICATE_RE.search(message or "")
    return m.group(1) if m else None
