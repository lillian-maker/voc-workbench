"""Amazon buyer-message mail relay (D17 option A).

Each store region gets its own inbound address
`amz-{region}-{store_short_id}-{hmac8}@inbound-{zone}.{base_domain}`. Mail reaches us through
SES Inbound -> a redaction Lambda that POSTs one signed JSON document per message. This
module checks the address signature, the mail authentication verdicts, the sender domain,
size and attachments, then reduces the message to redacted text plus keyed hashes.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional, Sequence, Tuple

from .message_text import ScrubbedText, scrub_message

MAX_MAIL_BYTES = 10 * 1024 * 1024
MAX_SIGNATURE_AGE_S = 300

REGION_ZONES = {"na": "us", "eu": "eu", "fe": "jp"}

ALLOWED_SENDER_DOMAINS: Tuple[str, ...] = (
    "amazon.com", "amazon.ca", "amazon.com.mx", "amazon.com.br",
    "amazon.co.uk", "amazon.de", "amazon.fr", "amazon.it", "amazon.es", "amazon.nl",
    "amazon.se", "amazon.pl", "amazon.com.be", "amazon.com.tr", "amazon.ae", "amazon.sa",
    "amazon.eg", "amazon.in", "amazon.co.jp", "amazon.com.au", "amazon.sg",
)

EXECUTABLE_EXTENSIONS = frozenset(
    {"exe", "bat", "cmd", "com", "js", "jse", "vbs", "vbe", "scr", "msi", "jar", "ps1",
     "sh", "dll", "apk", "app", "lnk", "hta", "wsf", "cpl", "reg", "iso", "dmg"}
)

_ADDRESS_RE = re.compile(r"^amz-(na|eu|fe)-([a-z0-9]{8})-([a-f0-9]{8})@([a-z0-9.-]+)$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
_MESSAGE_BLOCK_RE = re.compile(
    r"-{3,}\s*Message:\s*-{3,}\s*(.*?)\s*-{3,}\s*End message\s*-{3,}", re.IGNORECASE | re.DOTALL
)


class RelayRejected(ValueError):
    """Inbound mail refused; `code` is safe to log and to return to the relay."""

    def __init__(self, code: str, status: int = 422) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def inbound_domain(region: str, base_domain: str) -> str:
    return f"inbound-{REGION_ZONES[region]}.{base_domain}"


def _hmac8(secret: bytes, route_token: str) -> str:
    return hmac.new(secret, route_token.encode("ascii"), hashlib.sha256).hexdigest()[:8]


def new_route(region: str, secret: bytes, base_domain: str) -> Tuple[str, str]:
    """(route_token, inbound address) for a new store relay."""
    if region not in REGION_ZONES:
        raise ValueError("region must be na, eu or fe")
    route_token = f"amz-{region}-{secrets.token_hex(4)}"
    return route_token, address_for(route_token, secret, base_domain)


def address_for(route_token: str, secret: bytes, base_domain: str) -> str:
    region = route_token.split("-")[1]
    return f"{route_token}-{_hmac8(secret, route_token)}@{inbound_domain(region, base_domain)}"


def parse_recipient(recipients: Sequence[str], secret: bytes, base_domain: str) -> Tuple[str, str]:
    """(route_token, region) of the first well-signed relay address among the envelope recipients."""
    for raw in recipients:
        m = _ADDRESS_RE.match(str(raw).strip().lower())
        if not m:
            continue
        region, short_id, sig, domain = m.groups()
        token = f"amz-{region}-{short_id}"
        if domain != inbound_domain(region, base_domain):
            continue
        if hmac.compare_digest(sig, _hmac8(secret, token)):
            return token, region
    raise RelayRejected("unknown_recipient", 404)


def verify_ingress_signature(
    secret: bytes, timestamp: Optional[str], signature: Optional[str], raw_body: bytes, now_s: float
) -> bool:
    """`X-Sage-Relay-Signature: sha256=<hex>` over `{timestamp}.{raw body}`, within five minutes."""
    if not timestamp or not signature or not timestamp.strip().isdigit():
        return False
    if abs(now_s - int(timestamp.strip())) > MAX_SIGNATURE_AGE_S:
        return False
    sig = signature.strip()
    sig = sig[7:] if sig.lower().startswith("sha256=") else sig
    expected = hmac.new(secret, timestamp.strip().encode("ascii") + b"." + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig.lower(), expected)


def sign_ingress(secret: bytes, timestamp: int, raw_body: bytes) -> str:
    """Reference signer for the SES Lambda and for tests."""
    return "sha256=" + hmac.new(secret, str(timestamp).encode("ascii") + b"." + raw_body, hashlib.sha256).hexdigest()


def sender_domain(sender: str) -> Optional[str]:
    m = _EMAIL_RE.search(sender or "")
    return m.group(1).lower() if m else None


def _sender_allowed(domain: Optional[str]) -> bool:
    return bool(domain) and any(domain == d or domain.endswith("." + d) for d in ALLOWED_SENDER_DOMAINS)


def check_mail(payload: Mapping[str, Any], raw_size: int) -> None:
    size = max(raw_size, int(payload.get("size_bytes") or 0))
    if size > MAX_MAIL_BYTES:
        raise RelayRejected("too_large", 413)
    verdicts = payload.get("auth") or {}
    for check in ("spf", "dkim", "dmarc"):
        if str(verdicts.get(check) or "").strip().lower() != "pass":
            raise RelayRejected("auth_failed")
    if not _sender_allowed(sender_domain(str(payload.get("from") or ""))):
        raise RelayRejected("sender_not_allowed")
    for att in payload.get("attachments") or ():
        name = str((att or {}).get("filename") or "").lower()
        if "." in name and name.rsplit(".", 1)[1] in EXECUTABLE_EXTENSIONS:
            raise RelayRejected("executable_attachment")


@dataclass(frozen=True)
class RelayMessage:
    message_ref_hash: str
    buyer_hash: Optional[str]
    scrubbed: ScrubbedText
    subject_asins_source: str


def extract_buyer_text(body: str) -> str:
    """Amazon notifications wrap the buyer's words in Message / End message rules."""
    m = _MESSAGE_BLOCK_RE.search(body)
    return m.group(1) if m else body


def reduce_mail(payload: Mapping[str, Any], hasher: Callable[[str, str], str]) -> RelayMessage:
    message_id = str(payload.get("message_id") or "").strip()
    if not message_id:
        raise RelayRejected("missing_message_id", 400)
    text = str(payload.get("text") or "")
    is_html = False
    if not text.strip():
        text, is_html = str(payload.get("html") or ""), True
    scrubbed = scrub_message(extract_buyer_text(text) if not is_html else text, hasher, is_html=is_html)
    if scrubbed is None:
        raise RelayRejected("empty_or_unredactable")
    sender = str(payload.get("from") or "").strip().lower()
    alias = _EMAIL_RE.search(sender)
    buyer_hash = hasher("buyer", alias.group(0)) if alias else None
    return RelayMessage(
        message_ref_hash=hasher("mail", message_id),
        buyer_hash=buyer_hash,
        scrubbed=scrubbed,
        subject_asins_source=f"{payload.get('subject') or ''}\n{text}",
    )
