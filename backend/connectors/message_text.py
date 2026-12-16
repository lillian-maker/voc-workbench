"""Turns inbound buyer-message text into stored, redacted voice text.

Shared by the Amazon mail relay and the eDesk puller so both apply one PII rule set:
HTML to text, quoted history removed, order numbers lifted out as keyed hashes, then
the CR-11 redactor. A message that still trips the zero-PII check is dropped, never stored.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Callable, List, Optional, Tuple

from ..core.pii import PIILeakError, assert_zero_pii, redact_pii

MAX_TEXT_CHARS = 4000

_ORDER_RE = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
_ASIN_RE = re.compile(r"\bB0[A-Z0-9]{8}\b")
_QUOTE_HEADER_RE = re.compile(
    r"^(?:-{2,}\s*Original Message\s*-{2,}|On .{3,200} wrote:|From:\s.+|Le .{3,200} a écrit\s*:)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_HANGUL_RE = re.compile(r"[\uac00-\ud7af]")


class _TextExtractor(HTMLParser):
    _BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # type: ignore[override]
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head") and self._skip:
            self._skip -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    if "<" not in markup:
        return html.unescape(markup)
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    return "".join(parser.parts)


def strip_quoted_history(text: str) -> str:
    """Keep only the newest message: drop '>' quoted lines and everything after a reply header."""
    match = _QUOTE_HEADER_RE.search(text)
    if match:
        text = text[: match.start()]
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith(">")]
    return "\n".join(lines)


def normalize_whitespace(text: str) -> str:
    lines = [re.sub(r"[ \t\u00a0]+", " ", ln).strip() for ln in text.splitlines()]
    out = "\n".join(ln for ln in lines if ln)
    return out[:MAX_TEXT_CHARS]


def detect_lang(text: str) -> Tuple[str, str]:
    if _KANA_RE.search(text):
        return "ja", "ja-JP"
    if _HANGUL_RE.search(text):
        return "ko", "ko-KR"
    if _HAN_RE.search(text):
        return "zh", "zh-CN"
    return "en", "en-US"


def find_asins(*texts: str) -> List[str]:
    seen: List[str] = []
    for t in texts:
        for m in _ASIN_RE.findall(t or ""):
            if m not in seen:
                seen.append(m)
    return seen


@dataclass(frozen=True)
class ScrubbedText:
    text: str
    findings: int
    order_ref_hash: Optional[str]


def scrub_message(raw: str, hasher: Callable[[str, str], str], *, is_html: bool = False) -> Optional[ScrubbedText]:
    """Redacted message text plus a keyed hash of the first order number, or None to drop it."""
    text = html_to_text(raw) if is_html else raw
    text = normalize_whitespace(strip_quoted_history(text))
    if not text:
        return None
    orders = _ORDER_RE.findall(text)
    order_hash = hasher("order", orders[0]) if orders else None
    redacted, findings = redact_pii(text)
    try:
        assert_zero_pii(redacted)
    except PIILeakError:
        return None
    return ScrubbedText(redacted, findings, order_hash)
