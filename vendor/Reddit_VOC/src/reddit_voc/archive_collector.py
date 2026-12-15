"""Archive-backed Reddit collector (Arctic-Shift via Apify).

Why this exists next to `apify_collector`:

The realtime actor (`trudax~reddit-scraper-lite`) can only be asked for "the newest
N items" plus a `postDateLimit` floor, and its crawl depth is bounded by
`scrollTimeout`. Measured on 2026-10-27: even with `maxItems=800` and a floor three
months back, it returned nothing older than one day. So it can neither express
"exactly yesterday" nor backfill a historical gap.

`logiover~reddit-historical-archive-scraper` now uses Arctic-Shift. Historical
measurements in this module used an earlier provider version and cannot prove
current recall or exact actor-side boundary semantics. The run requests a
slightly widened UTC range for Shanghai natural days, and filters discovered
posts locally. Replies to selected posts can fall outside that date range.

The production daily pipeline still uses the realtime actor; archive collection
is a separate backfill path, not an automatic daily fallback.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from datetime import time as clock_time
from pathlib import Path
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo

from .analyzer import analyze_text
from .models import DailyCollectionSummary, RawCapture, RedditComment, RedditThread
from .raw_artifacts import persist_raw_artifact
from .storage import VocStore

logger = logging.getLogger("reddit_voc.archive")

DEFAULT_ARCHIVE_ACTOR = "logiover~reddit-historical-archive-scraper"
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")

# One lane = one query/target. A lane is the smallest retryable unit and the unit
# the coverage ledger records, so "did we look at this day" is answerable per query
# instead of per opaque run.
LANE_SEARCH_POSTS = "search_posts"
LANE_SEARCH_COMMENTS = "search_comments"
LANE_SUBREDDIT = "subreddit"
LANE_POST_THREAD = "post_thread"


def _day_bounds(date_from: date, date_to: date, day_start_hour: int) -> tuple[datetime, datetime]:
    if isinstance(day_start_hour, bool) or not isinstance(day_start_hour, int) or not 0 <= day_start_hour <= 23:
        raise ValueError("day_start_hour must be an integer from 0 to 23")
    if date_to < date_from:
        raise ValueError("date_to must not precede date_from")
    start = datetime.combine(date_from, clock_time(day_start_hour), tzinfo=SHANGHAI_TZ)
    end = datetime.combine(date_to + timedelta(days=1), clock_time(day_start_hour), tzinfo=SHANGHAI_TZ)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def shanghai_day_bounds(day: date) -> tuple[str, str]:
    """Inclusive start / exclusive end ISO dates for a Shanghai natural day.

    The return values are calendar labels, not provider UTC timestamps; use
    `_build_input` to construct the actual widened UTC request interval.
    """
    return day.isoformat(), (day + timedelta(days=1)).isoformat()


def shanghai_today() -> date:
    return datetime.now(SHANGHAI_TZ).date()


def shanghai_t1() -> date:
    """Last fully closed Shanghai business day (the T-1 the product reports on)."""
    return shanghai_today() - timedelta(days=1)


def _parse_ts(value: Any) -> datetime | None:
    if value is None:
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, tz=timezone.utc)
        text = str(value).strip()
        if not text:
            return None
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return stamp if stamp.tzinfo is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def _event_date(item: dict, *, day_start_hour: int = 0) -> date | None:
    """Business date of the content itself, from its own timestamp.

    Never falls back to "now": an unknown timestamp must stay unknown so the
    coverage ledger can report it instead of silently filing the row under today.
    """
    stamp = _parse_ts(item.get("createdUtc") or item.get("created_utc"))
    if stamp is None:
        return None
    return (stamp.astimezone(SHANGHAI_TZ) - timedelta(hours=day_start_hour)).date()


class ArcticShiftError(RuntimeError):
    """Arctic-Shift direct API failed after its retry budget (or refused a request)."""


class TargetUnavailableError(ArcticShiftError):
    """The API rejects the target itself (422 — typically a gone/banned subreddit).

    Not a lane failure: the caller treats it as an empty page for that target and
    keeps walking the remaining targets.
    """


class ArcticShiftDirectClient:
    """Arctic-Shift public API client — the archive lane's provider, direct.

    The lane previously reached Arctic-Shift through an Apify actor wrapper; that
    wrapper needs APIFY_API_KEY, and the Apify account behind the daily lane was
    revoked on 2026-11-12 (the outage behind Bug-011). The public API needs no
    credentials and returns native reddit objects, whose field names the existing
    ingest already reads (`created_utc` epoch floats, `link_id` normalized to
    `linkId` for comments).

    Responses stay inside an observation envelope (input + endpoint + status +
    truncation flag) so the lane's raw-capture contract survives the provider swap.
    The API reports failure as HTTP 200 with `{data: null, error: msg}`; that shape
    is treated as an error, and 429/5xx are retried with exponential backoff while
    other 4xx raise immediately.
    """

    BASE_URL = "https://arctic-shift.photon-reddit.com/api"
    USER_AGENT = "EchoAgent-ArchiveBackfill/1.0 (+https://radar.luteos.com)"

    def __init__(
        self,
        *,
        timeout_seconds: int = 60,
        max_retries: int = 3,
        backoff_base: float = 2.0,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(1, max_retries)
        self.backoff_base = backoff_base

    def _get(self, url: str) -> Any:
        last: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": self.USER_AGENT})
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                if isinstance(payload, dict) and payload.get("data") is None and payload.get("error"):
                    # Provider-level failure behind HTTP 200 ("Timeout. Maybe slow
                    # down a bit" is their rate-limit voice). Retry like 429.
                    last = ArcticShiftError(f"arctic_shift_error_payload: {payload['error']}")
                else:
                    return payload
            except urllib.error.HTTPError as exc:
                if exc.code == 422:
                    raise TargetUnavailableError(f"arctic_shift_target_unavailable: {url}") from exc
                if 400 <= exc.code < 500 and exc.code != 429:
                    raise ArcticShiftError(f"arctic_shift_http_{exc.code}: {exc.reason}") from exc
                last = exc
            except Exception as exc:  # noqa: BLE001 - network errors vary
                last = exc
            if attempt < self.max_retries:
                delay = self.backoff_base ** attempt
                logger.warning("arctic-shift request failed (attempt %s/%s): %s; retrying in %.0fs",
                               attempt, self.max_retries, last, delay)
                time.sleep(delay)
        raise ArcticShiftError(f"arctic_shift failed after {self.max_retries} attempts: {last}") from last

    def search_posts(
        self,
        *,
        subreddit: str,
        after: str,
        before: str,
        limit: int = 100,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Fetch one subreddit's posts in [after, before) UTC, paginating full pages.

        A full page is not truncation: the window walk continues from the last
        item's `created_utc` cursor until a short page ends the window, so the
        coverage ledger records real recall, not a silently smaller corpus. The
        API caps `limit` at 100 and accepts ISO datetime bounds.
        """
        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        cursor = after
        truncated = False
        first_url = ""
        for _page in range(1, 21):  # hard page cap: 20 pages × 100 = 2000/sub/day
            url = (f"{self.BASE_URL}/posts/search?subreddit={urllib.parse.quote(subreddit)}"
                   f"&after={cursor}&before={before}&limit={int(limit)}&sort=asc")
            if not first_url:
                first_url = url
            try:
                payload = self._get(url)
            except TargetUnavailableError:
                return ([], {"endpoint": first_url, "status": "TARGET_UNAVAILABLE",
                             "truncated": False, "provider": "arctic_shift_direct",
                             "target_unavailable": True, "row_count": 0})
            data = payload.get("data") if isinstance(payload, dict) else None
            rows = [row for row in (data or []) if isinstance(row, dict)]
            fresh = [row for row in rows if str(row.get("id")) not in seen_ids]
            for row in fresh:
                seen_ids.add(str(row.get("id")))
            items.extend(fresh)
            if len(rows) < limit or not fresh:
                break
            last_stamp = rows[-1].get("created_utc")
            if last_stamp is None:
                truncated = True
                break
            cursor = datetime.fromtimestamp(float(last_stamp), tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
        else:
            # 20 pages and still full: report honest truncation.
            truncated = True
        meta = {
            "endpoint": first_url,
            "status": "SUCCEEDED",
            "truncated": truncated,
            "provider": "arctic_shift_direct",
            "row_count": len(items),
        }
        return items, meta

    def fetch_comments_for_posts(
        self,
        post_ids: Sequence[str],
        *,
        batch_size: int = 25,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Fetch comments belonging to the given posts, normalized for ingest.

        The ingest path reads `linkId` (the actor's field name); the direct API
        returns `link_id`, so it is normalized here, before anything downstream.
        """
        collected: list[dict[str, Any]] = []
        truncated = False
        endpoints: list[str] = []
        for offset in range(0, len(post_ids), batch_size):
            batch = post_ids[offset:offset + batch_size]
            url = (f"{self.BASE_URL}/comments/search?link_id="
                   + ",".join(urllib.parse.quote(pid) for pid in batch)
                   + f"&limit=100&sort=asc")
            endpoints.append(url)
            payload = self._get(url)
            data = payload.get("data") if isinstance(payload, dict) else None
            rows = [row for row in (data or []) if isinstance(row, dict)]
            if len(rows) >= 100:
                truncated = True
            for row in rows:
                if "link_id" in row and "linkId" not in row:
                    row["linkId"] = row["link_id"]
                collected.append(row)
        meta = {
            "endpoint": endpoints[0] if endpoints else f"{self.BASE_URL}/comments/search",
            "batches": len(endpoints),
            "status": "SUCCEEDED",
            "truncated": truncated,
            "provider": "arctic_shift_direct",
            "row_count": len(collected),
        }
        return collected, meta


class ArchiveRedditClient:
    """Thin Apify client for the archive actor; no hard cost ceiling is enforced."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        timeout_seconds: int = 60,
        max_retries: int = 3,
    ) -> None:
        self.api_key = (api_key or os.getenv("APIFY_API_KEY", "")).strip()
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        if not self.api_key:
            raise ValueError("APIFY_API_KEY is required")

    def _request(self, url: str, *, data: bytes | None = None) -> Any:
        # A timed-out POST may already have created a billable run. Never retry
        # it blindly. GETs may retry transient failures, but not client errors
        # such as permission denial, invalid parameters, or rate limiting.
        attempts = 1 if data is not None else max(1, self.max_retries)
        last: Exception | None = None
        for attempt in range(1, attempts + 1):
            try:
                req = urllib.request.Request(
                    url,
                    data=data,
                    headers={"Content-Type": "application/json"} if data is not None else {},
                )
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except Exception as exc:  # noqa: BLE001 - provider errors vary
                last = exc
                if attempt == attempts or (isinstance(exc, urllib.error.HTTPError) and 400 <= exc.code < 500):
                    break
                backoff = 2 ** attempt
                logger.warning("archive request failed (attempt %s/%s): %s; retrying in %ss",
                               attempt, attempts, exc, backoff)
                time.sleep(backoff)
        raise RuntimeError(f"archive provider request failed after {attempt} attempts: {last}") from last

    def run_actor(
        self,
        input_data: dict[str, Any],
        *,
        actor_id: str = DEFAULT_ARCHIVE_ACTOR,
        max_wait_seconds: int = 900,
        poll_seconds: int = 8,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Run the actor and return (items, run_metadata).

        Unlike the realtime client, a run still RUNNING at the deadline is reported
        as TRUNCATED rather than silently accepted as complete: partial data must be
        visible to the coverage ledger.
        """
        trigger = self._request(
            f"https://api.apify.com/v2/acts/{actor_id}/runs?token={self.api_key}",
            data=json.dumps(input_data).encode("utf-8"),
        )
        run = trigger["data"]
        run_id, dataset_id = run["id"], run["defaultDatasetId"]
        logger.info("archive actor run started: %s", run_id)

        deadline = time.time() + max_wait_seconds
        status = "RUNNING"
        meta: dict[str, Any] = {}
        while time.time() < deadline:
            time.sleep(poll_seconds)
            meta = self._request(
                f"https://api.apify.com/v2/actor-runs/{run_id}?token={self.api_key}"
            )["data"]
            status = meta["status"]
            if status not in ("READY", "RUNNING"):
                break

        if status not in ("SUCCEEDED", "RUNNING", "READY"):
            raise RuntimeError(f"archive actor run {run_id} ended or changed state to: {status}")

        items = self._request(
            f"https://api.apify.com/v2/datasets/{dataset_id}/items?token={self.api_key}&clean=true"
        )
        if not isinstance(items, list):
            items = []
        truncated = status in ("RUNNING", "READY")
        meta = dict(meta or {})
        meta["status"] = status
        meta["truncated"] = truncated
        meta["run_id"] = run_id
        meta["dataset_id"] = dataset_id
        if truncated:
            logger.warning("archive run %s still %s at deadline; %s items are PARTIAL",
                           run_id, status, len(items))
        return items, meta


def build_plan(
    *,
    date_from: date,
    date_to: date,
    search_queries: Sequence[str],
    comment_queries: Sequence[str],
    subreddits: Sequence[str] = (),
    max_items: int = 1500,
    max_items_per_target: int = 300,
    max_cost_usd: float = 3.0,
    day_start_hour: int = 0,
) -> dict[str, Any]:
    """Declare what a run intends to cover, before it runs.

    The plan id is a content hash, so two runs that ask the same thing are the same
    plan and a changed query set is a different plan -- which is what makes the
    coverage ledger auditable.
    """
    _day_bounds(date_from, date_to, day_start_hour)
    body = {
        "provider": "apify_archive",
        "actor": DEFAULT_ARCHIVE_ACTOR,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "search_queries": sorted(search_queries),
        "comment_queries": sorted(comment_queries),
        "subreddits": sorted(subreddits),
        "max_items": max_items,
        "max_items_per_target": max_items_per_target,
        "max_cost_usd": max_cost_usd,
        "business_timezone": "Asia/Shanghai",
    }
    # Preserve existing natural-day plan identities while making shifted
    # windows distinct from them.
    if day_start_hour:
        body["business_day_start_hour"] = day_start_hour
    plan_id = hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return {**body, "plan_id": plan_id}


def backfill_week_shards(date_from: date, date_to: date) -> list[tuple[date, date]]:
    """Split a span into Monday-aligned weekly shards.

    Weekly is the agreed granularity: small enough that a failed shard is cheap to
    retry, large enough that a 74-day hole is ~11 runs instead of 74.
    """
    shards: list[tuple[date, date]] = []
    cursor = date_from
    while cursor <= date_to:
        # advance to the next Monday boundary, capped by the overall end
        offset = (7 - cursor.weekday()) % 7 or 7
        nxt = min(cursor + timedelta(days=offset - 1), date_to)
        shards.append((cursor, nxt))
        cursor = nxt + timedelta(days=1)
    return shards


def _build_input(
    *,
    date_from: date,
    date_to: date,
    search_queries: Sequence[str],
    comment_queries: Sequence[str],
    subreddits: Sequence[str],
    max_items: int,
    max_items_per_target: int,
    day_start_hour: int = 0,
) -> dict[str, Any]:
    start, end = _day_bounds(date_from, date_to, day_start_hour)
    payload: dict[str, Any] = {
        # The backend's lower bound can be strict; widen one second and filter
        # discoveries locally to the exact Shanghai business-day interval.
        "afterDate": (start - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "beforeDate": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sort": "new",
        "maxItems": max_items,
        "maxItemsPerTarget": max_items_per_target,
        "proxyConfiguration": {"useApifyProxy": True},
    }
    if search_queries:
        payload["searchQueries"] = list(search_queries)
    if comment_queries:
        payload["commentSearchQueries"] = list(comment_queries)
    if subreddits:
        payload["subreddits"] = list(subreddits)
    return payload


def _split_items(items: Iterable[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
    posts: list[dict] = []
    comments: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("body") is not None and item.get("title") is None:
            comments.append(item)
        elif item.get("title") is not None or item.get("id"):
            posts.append(item)
    return posts, comments


def _coverage_rows(
    *,
    date_from: date,
    date_to: date,
    posts: list[dict],
    comments: list[dict],
    lane: str,
    truncated: bool,
    incomplete_reason: str | None = None,
    day_start_hour: int = 0,
) -> list[dict[str, Any]]:
    """Per-business-day coverage for one lane.

    `reached_floor` means at least one dated item was observed on a day in a
    completed run; it is not proof that all posts or comments were collected.
    Truncated or otherwise incomplete runs leave every day unknown. Days with
    zero observations are reported as missing instead of indistinguishable from
    days nobody asked about.
    """
    by_day_posts: dict[date, int] = {}
    by_day_comments: dict[date, int] = {}
    undated = 0
    for post in posts:
        day = _event_date(post, day_start_hour=day_start_hour)
        if day is None:
            undated += 1
            continue
        by_day_posts[day] = by_day_posts.get(day, 0) + 1
    for comment in comments:
        day = _event_date(comment, day_start_hour=day_start_hour)
        if day is None:
            undated += 1
            continue
        by_day_comments[day] = by_day_comments.get(day, 0) + 1

    rows: list[dict[str, Any]] = []
    cursor = date_from
    while cursor <= date_to:
        p = by_day_posts.get(cursor, 0)
        c = by_day_comments.get(cursor, 0)
        if truncated or incomplete_reason or undated:
            status = "unknown"
            if truncated:
                reason = "run_truncated_at_deadline"
            elif incomplete_reason:
                reason = incomplete_reason
            else:
                reason = f"{undated}_items_without_parseable_timestamp"
        elif p or c:
            status = "complete"
            reason = None
        else:
            status = "missing"
            reason = "lane_returned_zero_items_for_day"
        rows.append({
            "business_date": cursor.isoformat(),
            "lane": lane,
            "observed_posts": p,
            "observed_comments": c,
            "reached_floor": bool(p or c) and status == "complete",
            "completeness": status,
            "reason": reason,
        })
        cursor += timedelta(days=1)

    return rows


def provider_post_count(
    client: "ArcticShiftDirectClient",
    *,
    subreddit: str,
    after: str,
    before: str,
) -> int:
    """Provider-side post count for one subreddit window (coverage denominator).

    Used by the coverage gate (S7/B): a daily/archive run whose ingested count is
    far below the provider's own window count published a hole and must not be
    called a covered day. The count request is a single page fetch capped at the
    provider's own page limit ceiling; for gate purposes the first page's row count
    (capped at 100) is the practical denominator.
    """
    rows, _meta = client.search_posts(subreddit=subreddit, after=after, before=before, limit=100)
    return len(rows)


def coverage_ratio(*, ingested: int, provider_count: int) -> float:
    """Ingested vs provider count; provider 0 → 1.0 (nothing to miss)."""
    if provider_count <= 0:
        return 1.0
    return ingested / provider_count


def coverage_gate(
    *,
    ingested: int,
    provider_count: int,
    threshold: float = 0.3,
) -> bool:
    """True when the run may publish (S7/B). Vacuous pass on provider count 0."""
    return coverage_ratio(ingested=ingested, provider_count=provider_count) >= threshold


def _direct_discovery(
    archive: Any,
    subreddits: Sequence[str],
    start_utc: datetime,
    end_utc: datetime,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Discover posts across subreddits via the direct API for one window.

    The actor accepted multiple targets in one call; the direct API is per-subreddit,
    so this walks targets and unions the results. Any target flagged truncated at the
    page cap marks the combined discovery truncated — the coverage ledger must see
    the uncertainty, not a silently smaller corpus. No search-query sweep here: the
    actor's search mode measured unreliable (see collect_archive docstring) and the
    per-subreddit window walk is the lane's actual discovery basis.
    """
    after = start_utc.strftime("%Y-%m-%d")
    # The API's before bound is exclusive at day granularity; extend one day so the
    # final business day is fully inside, then rely on collect_archive's exact
    # local filtering to the Shanghai window.
    before = (end_utc + timedelta(days=1)).strftime("%Y-%m-%d")
    items: list[dict[str, Any]] = []
    truncated = False
    per_target: dict[str, int] = {}
    for subreddit in subreddits:
        rows, meta = archive.search_posts(subreddit=subreddit, after=after, before=before, limit=100)
        items.extend(rows)
        per_target[subreddit] = len(rows)
        if meta.get("truncated"):
            truncated = True
    combined_meta: dict[str, Any] = {
        "endpoint": f"{ArcticShiftDirectClient.BASE_URL}/posts/search (per-subreddit union)",
        "status": "SUCCEEDED",
        "truncated": truncated,
        "provider": "arctic_shift_direct",
        "per_target_rows": per_target,
        "row_count": len(items),
    }
    return items, combined_meta


def collect_archive(
    store: VocStore,
    *,
    run_id: str,
    client: ArchiveRedditClient | None = None,
    date_from: date,
    date_to: date,
    search_queries: Sequence[str] = ("Momcozy",),
    comment_queries: Sequence[str] = (),
    subreddits: Sequence[str] = (),
    max_items: int = 1500,
    max_items_per_target: int = 300,
    max_wait_seconds: int = 900,
    raw_artifact_root: Path | str | None = None,
    ingest_comments_as_entities: bool = True,
    expand_comments: bool = True,
    max_expand_posts: int = 60,
    expand_batch_size: int = 15,
    day_start_hour: int = 0,
) -> tuple[DailyCollectionSummary, list[dict[str, Any]]]:
    """Collect one date window from the archive and ingest it.

    Two phases, because the provider's modes are not interchangeable -- measured
    on 2026-10-28 over 2026-07-23..07-27:

      - `searchQueries`        : 3 queries -> 0 items. Unreliable, cannot drive a SLA.
      - `commentSearchQueries` : advertised as archived-COMMENT full-text search, but
                                 returned 300 items that were ALL posts, 0 comments.
                                 Not usable as a comment channel.
      - `subreddits`           : 4 subreddits -> 800 posts. Reliable discovery.
      - `postIds`              : 5 posts -> 45 comments = 9.0 comments/post. The only
                                 reliable way to reach comments (realtime actor gets
                                 ~4.7/post, so this is strictly better).

    So: phase 1 discovers post ids (subreddits first, searches as an optional second
    sweep), phase 2 expands comments for the highest-value posts in batches.

    Returns the run summary plus the per-day coverage ledger rows the caller must
    persist, so a partially covered window is visible rather than inferred.
    """
    # Validate before constructing the client or starting any provider run.
    start_utc, end_utc = _day_bounds(date_from, date_to, day_start_hour)
    archive = client or ArcticShiftDirectClient()
    # Provider dispatch (S6 2026-11-30): a direct client speaks search_posts /
    # fetch_comments_for_posts; the legacy Apify client speaks run_actor. Both
    # feed the same ingest below. Default is now direct: the Apify account behind
    # the actor wrapper was revoked on 2026-11-12 and the public API needs no key.
    direct = hasattr(archive, "search_posts")
    if not direct and not hasattr(archive, "run_actor"):
        raise TypeError("archive client must implement run_actor or search_posts")
    plan = build_plan(
        date_from=date_from,
        date_to=date_to,
        search_queries=search_queries,
        comment_queries=comment_queries,
        subreddits=subreddits,
        max_items=max_items,
        max_items_per_target=max_items_per_target,
        day_start_hour=day_start_hour,
    )

    summary = DailyCollectionSummary(
        run_id=run_id,
        status="running",
        window_start_utc=start_utc.isoformat(),
        window_end_utc=end_utc.isoformat(),
        subreddits=list(subreddits),
        provider_call=True,
    )

    payload = _build_input(
        date_from=date_from,
        date_to=date_to,
        search_queries=search_queries,
        comment_queries=comment_queries,
        subreddits=subreddits,
        max_items=max_items,
        max_items_per_target=max_items_per_target,
        day_start_hour=day_start_hour,
    )

    try:
        if direct:
            items, meta = _direct_discovery(archive, subreddits, start_utc, end_utc)
        else:
            items, meta = archive.run_actor(payload, max_wait_seconds=max_wait_seconds)
    except Exception as exc:  # noqa: BLE001
        logger.exception("archive collection failed: %s", exc)
        summary.status = "failed"
        summary.issues.append({"stage": "archive_execution", "error": str(exc)})
        store.upsert_run(run_id, "failed", summary.window_start_utc, summary.window_end_utc, provider_call=True)
        return summary, []

    # Keep the decoded dataset returned by each invocation before any local
    # filtering or deduplication, together with its input and public run IDs.
    # This is a normalized observation envelope, not wire-level response bytes.
    observations = [{
        "input": payload,
        "metadata": {key: meta.get(key) for key in ("run_id", "dataset_id", "status", "truncated")},
        "items": items,
    }]
    discovery_at_limit = max_items > 0 and len(items) >= max_items
    # The combined dataset has no per-target counts, so once its size reaches
    # a target's cap we cannot rule out a truncated target, even if other targets
    # returned less. Treat the window as uncertain rather than complete.
    target_limit_possible = max_items_per_target > 0 and len(items) >= max_items_per_target
    if discovery_at_limit:
        summary.issues.append({"stage": "archive_completion", "error": "discovery_item_limit_reached"})
    if target_limit_possible:
        summary.issues.append({"stage": "archive_completion", "error": "discovery_target_limit_possible"})

    # Limit discovered posts to the requested Shanghai days before expanding.
    # Undated posts stay in the raw batch for audit and are skipped during ingest.
    # Replies to in-window posts may be newer than the discovery window.
    discovered_posts, discovered_comments = _split_items(items)
    def in_requested_window(item: dict) -> bool:
        stamp = _parse_ts(item.get("createdUtc") or item.get("created_utc"))
        return stamp is None or start_utc <= stamp < end_utc

    items = [post for post in discovered_posts if in_requested_window(post)]
    retained_ids = {str(post.get("id") or "").removeprefix("t3_") for post in items}
    items.extend(
        comment for comment in discovered_comments
        if str(comment.get("linkId") or "").removeprefix("t3_") in retained_ids
        or in_requested_window(comment)
    )

    # ---- phase 2: comment expansion -------------------------------------------
    expand_meta: list[dict[str, Any]] = []
    if expand_comments and not meta.get("truncated"):
        discovered_ids = [
            str(p.get("id"))
            for p in items
            if isinstance(p, dict) and p.get("title") and p.get("id")
        ]
        # Prioritise posts that report the most comments: VOC value is concentrated
        # there, and the expansion budget is finite.
        reported = {
            str(p.get("id")): int(p.get("numComments") or 0)
            for p in items
            if isinstance(p, dict) and p.get("id")
        }
        ranked = sorted(dict.fromkeys(discovered_ids), key=lambda pid: -reported.get(pid, 0))
        targets = ranked[:max_expand_posts]
        if len(targets) < len(ranked):
            summary.issues.append({
                "stage": "comment_expansion",
                "error": "expansion_post_limit_reached",
                "posts_not_expanded": len(ranked) - len(targets),
            })
        for offset in range(0, len(targets), expand_batch_size):
            batch = targets[offset:offset + expand_batch_size]
            batch_payload = {
                "postIds": batch,
                "maxItems": max_items,
                "proxyConfiguration": {"useApifyProxy": True},
            }
            try:
                if direct:
                    expanded, batch_meta = archive.fetch_comments_for_posts(batch)
                    batch_meta = dict(batch_meta)
                    batch_meta.setdefault("status", "SUCCEEDED")
                else:
                    expanded, batch_meta = archive.run_actor(batch_payload, max_wait_seconds=max_wait_seconds)
            except Exception as exc:  # noqa: BLE001
                # Preserve discovered posts, but do not start more potentially
                # billable batches after a denial or an ambiguous failure.
                observations.append({"input": batch_payload, "error": str(exc)})
                summary.issues.append({
                    "stage": "comment_expansion",
                    "error": str(exc),
                    "posts_in_batch": len(batch),
                    "posts_not_attempted": len(targets) - offset - len(batch),
                })
                break
            observations.append({
                "input": batch_payload,
                "metadata": {key: batch_meta.get(key) for key in ("run_id", "dataset_id", "status", "truncated")},
                "items": expanded,
            })
            batch_comments = [i for i in expanded if isinstance(i, dict) and i.get("body")]
            expand_meta.append({
                "posts": len(batch),
                "comments": len(batch_comments),
                "truncated": bool(batch_meta.get("truncated")),
                "status": batch_meta.get("status"),
            })
            items.extend(batch_comments)
            if max_items > 0 and len(expanded) >= max_items:
                summary.issues.append({
                    "stage": "comment_expansion",
                    "error": "expansion_item_limit_reached",
                    "posts_in_batch": len(batch),
                })
            if batch_meta.get("truncated"):
                summary.issues.append({
                    "stage": "comment_expansion",
                    "error": "expansion run truncated at deadline",
                    "posts_in_batch": len(batch),
                    "posts_not_attempted": len(targets) - offset - len(batch),
                })
                break

    raw_bytes = json.dumps({
        "schema_version": "archive_actor_observations_v1",
        "calls": observations,
    }, ensure_ascii=False, indent=2).encode("utf-8")
    payload_hash = "sha256:" + hashlib.sha256(raw_bytes).hexdigest()
    capture = RawCapture(
        # Include the payload hash so a same-run retry cannot collide.
        raw_capture_id=f"raw_archive_{run_id}_{payload_hash[7:23]}",
        run_id=run_id,
        source_method="apify_archive",
        source_url=f"https://api.apify.com/v2/acts/{DEFAULT_ARCHIVE_ACTOR}",
        captured_at_utc=datetime.now(timezone.utc),
        auth_boundary="apify_provider",
        raw_payload_hash=payload_hash,
        payload_format="json",
        browser_status="ok",
        secrets_written=False,
    )
    if raw_artifact_root is not None:
        persist_raw_artifact(raw_artifact_root, capture, raw_bytes)
    store.insert_raw_capture(capture)

    # Phase 1 and phase 2 can both surface the same comment (a search hit and a
    # postIds expansion of the same thread). Dedupe by comment id before splitting,
    # otherwise the same reply is ingested twice and inflates every downstream count.
    deduped: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("body") is not None and item.get("title") is None:
            key = "comment:" + str(item.get("id") or "")
            deduped.setdefault(key, item)
        else:
            key = "post:" + str(item.get("id") or "")
            deduped.setdefault(key, item)
    items = list(deduped.values())

    posts, comments = _split_items(items)
    summary.discovered_posts = len(posts)

    # Post ids present in this batch, so comments can be attached and orphans counted.
    batch_post_ids = {str(p.get("id") or "").removeprefix("t3_") for p in posts}
    comments_by_link: dict[str, list[dict]] = {}
    orphan_comments = 0
    for comment in comments:
        link = str(comment.get("linkId") or "").removeprefix("t3_")
        # A comment whose parent post is not in this batch cannot be attached. Count
        # it instead of dropping it silently: the previous collector lost these and
        # nothing downstream could tell that the corpus was incomplete.
        if not link or link not in batch_post_ids:
            orphan_comments += 1
            continue
        comments_by_link.setdefault(link, []).append(comment)

    for post in posts:
        post_id = str(post.get("id") or "").removeprefix("t3_")
        if not post_id:
            continue
        title = post.get("title") or ""
        selftext = post.get("selftext") or ""
        subreddit = str(post.get("subreddit") or "unknown")
        created = _parse_ts(post.get("createdUtc") or post.get("created_utc"))
        if created is None:
            continue
        thread_comments = [
            comment for comment in comments_by_link.get(post_id, [])
            if _parse_ts(comment.get("createdUtc") or comment.get("created_utc")) is not None
        ]
        reported = post.get("numComments")
        analysis = analyze_text(f"{title} {selftext}")

        if not thread_comments:
            grade = "post_only"
        elif isinstance(reported, int) and len(thread_comments) >= reported:
            grade = "full"
        else:
            grade = "partial"

        store.upsert_thread(RedditThread(
            post_id=post_id,
            run_id=run_id,
            raw_capture_id=capture.raw_capture_id,
            subreddit=subreddit,
            title=title,
            source_url=post.get("url") or post.get("permalink") or "",
            created_at_utc=created,
            selftext=selftext,
            score=post.get("score"),
            num_comments_reported=reported,
            parsed_comment_count=len(thread_comments),
            more_node_count=0,
            coverage_grade=grade,
            matched_keywords=analysis.keyword_match.matched_terms,
        ))
        summary.ingested_threads += 1
        # Append-only provenance. The thread row is a destructive upsert, so without
        # this the fact that a post was FIRST seen by an earlier run is erased the
        # moment a later run re-observes it.
        store.record_observation(
            entity_type="post",
            entity_id=post_id,
            run_id=run_id,
            event_at_utc=created.isoformat(),
            payload_sha256=payload_hash,
        )

        if not ingest_comments_as_entities:
            continue
        for comment in thread_comments:
            comment_id = str(comment.get("id") or "").removeprefix("t1_")
            if not comment_id:
                continue
            comment_created = _parse_ts(comment.get("createdUtc") or comment.get("created_utc"))
            if comment_created is None:
                continue
            body = comment.get("body") or ""
            c_analysis = analyze_text(body)
            store.upsert_comment(RedditComment(
                comment_id=comment_id,
                post_id=post_id,
                run_id=run_id,
                raw_capture_id=capture.raw_capture_id,
                body=body,
                created_at_utc=comment_created,
                parent_id=comment.get("parentId"),
                score=comment.get("score"),
                depth=comment.get("depth"),
                matched_keywords=c_analysis.keyword_match.matched_terms,
                deleted_or_removed=body.strip() in ("[deleted]", "[removed]"),
            ))
            summary.ingested_comments += 1

    if orphan_comments:
        summary.issues.append({
            "stage": "comment_parent_link",
            "error": f"{orphan_comments}_comments_had_no_linkId",
        })

    undated_count = sum(_event_date(item) is None for item in posts + comments)
    if undated_count:
        summary.issues.append({
            "stage": "timestamp",
            "error": "items_without_parseable_timestamp",
            "items": undated_count,
        })
    expansion_incomplete = any(issue.get("stage") == "comment_expansion" for issue in summary.issues)
    incomplete_reason = (
        "discovery_item_limit_reached" if discovery_at_limit else
        "discovery_target_limit_possible" if target_limit_possible else
        "comment_expansion_incomplete" if expansion_incomplete else
        "orphan_comments" if orphan_comments else
        "comment_expansion_not_requested" if day_start_hour and not expand_comments else
        "business_window_coverage_unverified" if day_start_hour else None
    )
    linked_comments = [comment for group in comments_by_link.values() for comment in group]
    coverage_rows = _coverage_rows(
        date_from=date_from,
        date_to=date_to,
        posts=posts,
        comments=linked_comments,
        lane=f"archive_window_{day_start_hour:02d}00" if day_start_hour else "archive_window",
        truncated=bool(meta.get("truncated")),
        incomplete_reason=incomplete_reason,
        day_start_hour=day_start_hour,
    )

    summary.coverage = {
        "posts": len(posts),
        "comments": len(comments),
        "orphan_comments": orphan_comments,
        "truncated": int(bool(meta.get("truncated"))),
        "plan_id": plan["plan_id"][:16],
    }
    if day_start_hour:
        # The current provider's exact boundary and target completeness have not
        # been verified. Do not let this experimental window pass run-level gates.
        summary.issues.append({"stage": "archive_completion", "error": "business_window_coverage_unverified"})
    if meta.get("truncated"):
        summary.issues.append({
            "stage": "archive_completion",
            "error": "run hit the wall-clock deadline; window is PARTIAL",
        })
        summary.status = "partial"
    elif discovery_at_limit or target_limit_possible or expansion_incomplete or orphan_comments or undated_count or day_start_hour:
        summary.status = "partial"
    else:
        summary.status = "success" if (summary.ingested_threads or summary.ingested_comments) else "empty_success"

    store.upsert_run(run_id, summary.status, summary.window_start_utc, summary.window_end_utc, provider_call=True)
    return summary, coverage_rows
