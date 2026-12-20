"""Field Blacklist + PII-First Redaction Pipeline (CR-11 / CR-13)."""

from __future__ import annotations

import copy
import re
from typing import Any, FrozenSet, List, Pattern, Tuple


BLACKLISTED_FIELDS: FrozenSet[str] = frozenset(
    {
        "author",
        "author_name",
        "buyer_name",
        "customer_name",
        "email",
        "phone",
        "address",
        "shipping_address",
        "reviewer_id",
    }
)

_NON_PERSON_ROLES: FrozenSet[str] = frozenset(
    {
        "support",
        "customer",
        "team",
        "seller",
        "amazon",
        "service",
        "all",
        "everyone",
        "staff",
        "helpdesk",
        "equipe",
        "équipe",
        "service client",
    }
)

_ZH_NON_PERSON_WORDS: FrozenSet[str] = frozenset(
    {"客服", "我们", "售后", "商家", "卖家", "电话", "邮箱", "物流", "平台", "人工"}
)


class PIILeakError(AssertionError):
    """Raised when assert_zero_pii detects unredacted PII in text."""


# Ordered detectors: URLs & emails & Amazon Order IDs must run before phone numbers.
_URL_RE: Pattern[str] = re.compile(
    r"(?:https?://|s3://|\bwww\.)[^\s<>\"'\)\]]+",
    re.IGNORECASE,
)

_EMAIL_RE: Pattern[str] = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)

_AMAZON_ORDER_RE: Pattern[str] = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
_PLAIN_ORDER_ID_RE: Pattern[str] = re.compile(r"\bord_[A-Za-z0-9_]{6,}\b")

_ADDRESS_NON_STREET_WORDS = frozenset(
    {
        "min", "mins", "minute", "minutes", "sec", "secs", "second", "seconds",
        "hr", "hrs", "hour", "hours", "day", "days", "week", "weeks",
        "month", "months", "year", "years", "time", "times", "cycle", "cycles",
        "bottle", "bottles", "part", "parts", "piece", "pieces", "pack", "packs",
        "foot", "feet", "ft", "inch", "inches", "cm", "mm", "oz", "ml", "lb", "lbs",
        "star", "stars", "mode", "modes", "setting", "settings", "step", "steps",
        "steril", "sternen", "stunden", "tage", "monate", "flaschen", "von", "bis", "zu",
        "heures", "jours", "mois", "ans", "biberons", "avec", "pour", "de", "la", "le", "les",
        "and", "or", "to", "of", "in", "on", "at", "for", "with", "the", "a", "an",
        "my", "our", "your", "his", "her", "its", "is", "are", "was", "were", "be",
        "have", "has", "had", "do", "does", "did", "can", "will", "would", "could",
        "maybe", "about", "almost", "around", "only", "just", "over", "under", "more", "less",
        "all", "both", "each", "every", "other", "another", "first", "last", "next", "new", "old",
    }
)

_EN_ADDRESS_FULL_RE: Pattern[str] = re.compile(
    r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?P<street>[A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){0,2})\s+"
    r"(?P<suffix>Street|Avenue|Road|Boulevard|Drive|Lane|Court|Terrace|Parkway|Highway|Way|Place)"
    r"(?=$|[\s,;.)!?])"
    r"(?:(?:,\s*|\s+)(?:Apt\.?|Unit|Suite|Ste\.?|#)\s*[A-Za-z0-9-]+)?"
    r"(?:,\s*[A-Za-z .'-]+,\s*[A-Z]{2}\s*\d{5}(?:-\d{4})?)?",
    re.IGNORECASE,
)

# Abbreviated suffixes require TitleCase street name + strict trailing boundary so
# `5 foot drain hose`, `4 bottles plus`, `20 min steaming`, `72 Stunden steril` NEVER match.
_EN_ADDRESS_ABBR_RE: Pattern[str] = re.compile(
    r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?(?P<street>[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,2})\s+"
    r"(?P<suffix>St\.?|Ave\.?|Rd\.?|Blvd\.?|Dr\.?|Ln\.?|Ct\.?|Ter\.?|Pl\.?|Pkwy\.?)"
    r"(?=$|[\s,;.)!?])"
    r"(?:(?:,\s*|\s+)(?:Apt\.?|Unit|Suite|Ste\.?|#)\s*[A-Za-z0-9-]+)?"
    r"(?:,\s*[A-Za-z .'-]+,\s*[A-Z]{2}\s*\d{5}(?:-\d{4})?)?"
)

_FR_ADDRESS_RE: Pattern[str] = re.compile(
    r"\b\d{1,5}(?:\s*(?:bis|ter))?\s+"
    r"(?:Rue|Avenue|Boulevard|Chemin|Allée|Impasse)\s+"
    r"[A-Za-zÀ-ÖØ-öø-ÿ0-9.'-]+(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ0-9.'-]+){0,4}"
    r"(?=$|[\s,;.)!?])"
    r"(?:,?\s*\d{5}\s+[A-Za-zÀ-ÖØ-öø-ÿ-]+)?",
    re.IGNORECASE,
)

_ZH_ADDRESS_RE: Pattern[str] = re.compile(
    r"(?:[\u4e00-\u9fff]{2,6}(?:省|市|自治区))?"
    r"[\u4e00-\u9fff]{2,8}(?:市|区|县)"
    r"[\u4e00-\u9fff0-9A-Za-z]{1,20}(?:路|街|大道|巷|弄|胡同|园区|科技园|小区|村)"
    r"(?:[\u4e00-\u9fff0-9A-Za-z-]{0,16}(?:号|栋|幢|单元|楼|层|室))+"
)

_ADDRESS_PATTERNS: Tuple[Pattern[str], ...] = (
    _EN_ADDRESS_FULL_RE,
    _EN_ADDRESS_ABBR_RE,
    _FR_ADDRESS_RE,
    _ZH_ADDRESS_RE,
)


def _is_valid_en_address_match(match: re.Match) -> bool:
    """Reject product/time/unit false positives while preserving genuine English street addresses."""
    street = (match.group("street") or "").strip()
    suffix = (match.group("suffix") or "").strip()
    tokens = [t.strip(".").lower() for t in street.split() if t.strip(".")]
    if not tokens:
        return False
    if tokens[0] in _ADDRESS_NON_STREET_WORDS or tokens[-1] in _ADDRESS_NON_STREET_WORDS:
        return False
    # Common words `way` / `place` require capitalized street + suffix (e.g. `120 Sunset Way`)
    if suffix.lower() in ("way", "place") and not (street[0].isupper() and suffix[0].isupper()):
        return False
    # Guard against `Dr. Browns` brand mentions
    if suffix.lower().rstrip(".") == "dr":
        tail = match.string[match.end() : match.end() + 12].lstrip().lower()
        if tail.startswith("brown"):
            return False
    return True


def _redact_addresses(text: str) -> Tuple[str, int]:
    total = 0

    def _en_repl(m: re.Match) -> str:
        nonlocal total
        if not _is_valid_en_address_match(m):
            return m.group(0)
        total += 1
        return "[地址]"

    out = _EN_ADDRESS_FULL_RE.sub(_en_repl, text)
    out = _EN_ADDRESS_ABBR_RE.sub(_en_repl, out)
    out, c_fr = _FR_ADDRESS_RE.subn("[地址]", out)
    total += c_fr
    out, c_zh = _ZH_ADDRESS_RE.subn("[地址]", out)
    total += c_zh
    return out, total


def _has_address_pii(text: str) -> bool:
    for pat in (_EN_ADDRESS_FULL_RE, _EN_ADDRESS_ABBR_RE):
        for m in pat.finditer(text):
            if _is_valid_en_address_match(m):
                return True
    return bool(_FR_ADDRESS_RE.search(text) or _ZH_ADDRESS_RE.search(text))

_PHONE_PATTERNS: Tuple[Pattern[str], ...] = (
    # International E.164 / spaced (+1-415-555-0199, +86 138-1234-5678, +33 6 12 34 56 78)
    re.compile(r"(?<!\w)\+\d{1,3}[\s.-]?(?:\(?\d{1,4}\)?[\s.-]?){2,5}\d{2,4}\b"),
    # China mobile (11 digits starting with 13-19). ASCII letters and "_" also bound the match so
    # generated hex IDs such as snp_18481345734d are not read as phones; CJK text around a
    # number still counts as a boundary.
    re.compile(r"(?<![A-Za-z0-9_])1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?![A-Za-z0-9_])"),
    # China landline (e.g., 010-88886666, 0755-26668888)
    re.compile(r"(?<!\d)0\d{2,3}-\d{7,8}(?!\d)"),
    # US/CA 10-digit with separators: (415) 555-0199, 415-555-0199, 415.555.0199
    re.compile(r"(?<!\d)(?:\(\d{3}\)\s*|\d{3}[-.\s])\d{3}[-.\s]\d{4}(?!\d)"),
    # French 10-digit phone: 06 12 34 56 78 / 01.42.68.55.00
    re.compile(r"(?<!\d)0[1-9](?:[\s.-]\d{2}){4}(?!\d)"),
)

_EN_FR_GREETING_RE: Pattern[str] = re.compile(
    r"\b(Dear|Hello|Hi|Bonjour|Bonsoir)\s+"
    r"((?:(?:Mr|Mrs|Ms|Dr|Mme|Mlle|M)\.?\s+)?[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+"
    r"(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+){0,2})(?=[,!:\n]|$)"
)

_EN_FR_SIGNOFF_RE: Pattern[str] = re.compile(
    r"\b(Thanks|Thank you|Sincerely|Best regards|Kind regards|Warm regards|"
    r"Regards|Best|Cheers|Cordialement|Merci|Bien à vous),\s*"
    r"([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+(?:\s+[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]+){0,2})(?=[.!,\n]|$)"
)

_ZH_NAME_RE: Pattern[str] = re.compile(
    r"(请联系|联系|联系人[：:]|收件人[：:]|客户[：:]|买家[：:])\s*([\u4e00-\u9fff]{2,4})"
    r"(?=[，。！？、\s,;:\n]|$)"
)


def strip_blacklisted_fields(record: Any) -> Any:
    """Recursively remove raw identity/PII fields from dicts and lists without mutating input."""
    if isinstance(record, dict):
        cleaned = {}
        for key, val in record.items():
            if isinstance(key, str) and key.lower() in BLACKLISTED_FIELDS:
                continue
            cleaned[key] = strip_blacklisted_fields(val)
        return cleaned
    if isinstance(record, list):
        return [strip_blacklisted_fields(item) for item in record]
    return copy.deepcopy(record)


def redact_pii(text: str) -> Tuple[str, int]:
    """Redact emails, phones, addresses, Amazon order IDs, URLs, and greeting/sign-off names.

    Returns:
        (redacted_text, findings_count)
    """
    if not text:
        return text, 0

    redacted = text
    findings = 0

    # 1. Attachment / signed URLs -> [附件链接]
    redacted, count = _URL_RE.subn("[附件链接]", redacted)
    findings += count

    # 2. Emails -> [邮箱]
    redacted, count = _EMAIL_RE.subn("[邮箱]", redacted)
    findings += count

    # 3. Amazon & Plaintext Order IDs -> [订单号]
    redacted, count = _AMAZON_ORDER_RE.subn("[订单号]", redacted)
    findings += count
    redacted, count = _PLAIN_ORDER_ID_RE.subn("[订单号]", redacted)
    findings += count

    # 4. Phone numbers -> [电话]
    for pattern in _PHONE_PATTERNS:
        redacted, count = pattern.subn("[电话]", redacted)
        findings += count

    # 5. Street addresses -> [地址] (word-boundary & non-product-word guarded)
    redacted, count = _redact_addresses(redacted)
    findings += count

    # 6. Greeting / sign-off names -> [姓名]
    def _replace_greeting(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if name.strip().lower() in _NON_PERSON_ROLES:
            return match.group(0)
        findings += 1
        return f"{prefix} [姓名]"

    def _replace_signoff(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if name.strip().lower() in _NON_PERSON_ROLES:
            return match.group(0)
        findings += 1
        return f"{prefix}, [姓名]"

    def _replace_zh_name(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if name in _ZH_NON_PERSON_WORDS:
            return match.group(0)
        findings += 1
        return f"{prefix}[姓名]"

    redacted = _EN_FR_GREETING_RE.sub(_replace_greeting, redacted)
    redacted = _EN_FR_SIGNOFF_RE.sub(_replace_signoff, redacted)
    redacted = _ZH_NAME_RE.sub(_replace_zh_name, redacted)

    return redacted, findings


def assert_zero_pii(text: str) -> bool:
    """Assert that text contains zero detectable PII; raise PIILeakError on any match."""
    if not text:
        return True

    leaks: List[str] = []

    if _URL_RE.search(text):
        leaks.append("url")
    if _EMAIL_RE.search(text):
        leaks.append("email")
    if _AMAZON_ORDER_RE.search(text) or _PLAIN_ORDER_ID_RE.search(text):
        leaks.append("amazon_order_id")
    for pattern in _PHONE_PATTERNS:
        if pattern.search(text):
            leaks.append("phone")
            break
    if _has_address_pii(text):
        leaks.append("address")

    for match in _EN_FR_GREETING_RE.finditer(text):
        if match.group(2).strip().lower() not in _NON_PERSON_ROLES:
            leaks.append("greeting_name")
            break
    for match in _EN_FR_SIGNOFF_RE.finditer(text):
        if match.group(2).strip().lower() not in _NON_PERSON_ROLES:
            leaks.append("signoff_name")
            break
    for match in _ZH_NAME_RE.finditer(text):
        if match.group(2) not in _ZH_NON_PERSON_WORDS:
            leaks.append("zh_contact_name")
            break

    if leaks:
        raise PIILeakError(f"Detected unredacted PII categories: {', '.join(leaks)}")
    return True
