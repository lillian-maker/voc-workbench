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
        "friends",
        "there",
        "warmsprout",
    }
)

_NON_PERSON_TOKENS: FrozenSet[str] = frozenset(
    {
        "thanks", "thank", "you", "kindly", "again", "advance", "regards", "best", "kind", "warm",
        "sincerely", "cheers", "cordialement", "merci", "mfg", "grüße", "gruesse", "vielen", "dank",
        "hello", "hi", "hey", "dear", "good", "morning", "afternoon", "evening", "night",
        "please", "help", "can", "could", "would", "will", "hope", "looking", "forward", "hearing",
        "sent", "from", "my", "iphone", "ipad", "android", "outlook", "mobile", "mail", "app",
        "envoyé", "envoye", "enviado", "gesendet", "abbestellen", "unsubscribe",
        "yes", "no", "ok", "okay", "sure", "confirmed", "understood", "done", "resolved", "solved",
        "great", "awesome", "perfect", "excellent", "amazing", "wonderful", "fantastic", "super",
        "recommend", "recommended", "worth", "love", "loved", "happy", "satisfied", "disappointed",
        "terrible", "horrible", "awful", "broken", "defective", "leaking", "working", "works",
        "product", "products", "bottle", "bottles", "washer", "warmer", "sterilizer", "dryer",
        "dishwasher", "machine", "unit", "device", "item", "items", "order", "return", "refund",
        "replacement", "warranty", "support", "service", "customer", "team", "company", "brand",
        "store", "shop", "seller", "amazon", "shopify", "walmart", "target", "reddit",
        "warmsprout", "pro", "plus", "mini", "travel", "portable", "cordless",
        "tablets", "tablet", "pods", "filter", "hose", "tray", "rack", "lid", "cap", "pump", "cooler",
        "water", "milk", "formula", "baby", "newborn", "mom", "dad", "parents", "family",
        "address", "street", "city", "state", "zip", "postal", "code", "country", "phone", "email",
        "number", "name", "full", "invoice", "receipt", "photo", "photos", "picture", "pictures",
        "video", "videos", "screenshot", "attached", "attachment", "update", "notification", "settings",
        "canada", "united", "states", "kingdom", "usa", "uk", "germany", "france", "italy", "spain",
        "australia", "cyprus", "ontario", "quebec", "california", "texas", "florida", "york",
        "january", "february", "march", "april", "may", "june", "july", "august", "september",
        "october", "november", "december", "monday", "tuesday", "wednesday", "thursday", "friday",
        "saturday", "sunday", "today", "yesterday", "tomorrow", "week", "weekend", "day", "days",
        "the", "and", "for", "with", "that", "this", "from", "have", "has", "had", "not", "but",
        "very", "much", "anyways", "anyway", "sorry", "apologies", "issue", "problem", "question",
        "status", "delivered", "pending", "shipped", "cancelled", "tracking", "delivery", "shipping",
        "price", "match", "discount", "code", "offer", "deal", "sale", "prime", "credit",
        "still", "waiting", "needed", "urgently", "asap", "soon", "now", "here", "below", "above",
    }
)

_ZH_NON_PERSON_WORDS: FrozenSet[str] = frozenset(
    {"客服", "我们", "售后", "商家", "卖家", "电话", "邮箱", "物流", "平台", "人工"}
)


class PIILeakError(AssertionError):
    """Raised when assert_zero_pii detects unredacted PII in text."""


# Ordered detectors: URLs & emails & Order/Tracking IDs must run before phone numbers.
_URL_RE: Pattern[str] = re.compile(
    r"(?:https?://|s3://|\bwww\.)[^\s<>\"'\)\]]+",
    re.IGNORECASE,
)

# Avoid `\b` so markdown-wrapped emails like `_user@example.com_` or `**user@example.com**` are always caught.
_EMAIL_RE: Pattern[str] = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9])"
)

_AMAZON_ORDER_RE: Pattern[str] = re.compile(r"\b\d{3}-\d{7}-\d{7}\b")
_PLAIN_ORDER_ID_RE: Pattern[str] = re.compile(r"\bord_[A-Za-z0-9_]{6,}\b")
_STORE_ORDER_ID_RE: Pattern[str] = re.compile(
    r"(?:#[A-Z]{1,3}\d{5,10}\b|\bBLS-\d{6,10}\b|\b(?:Bestellung|Order)\s*#?\s*[A-Z]{1,3}\d{5,10}\b)",
    re.IGNORECASE,
)
_LABELED_ORDER_NUM_RE: Pattern[str] = re.compile(
    r"(\border\s*(?:number|no\.?|code|#)\s*(?:is|of|:)?\s*#?\s*)(?!\s*\[订单号\])([A-Z0-9-]{6,20})\b",
    re.IGNORECASE,
)
_REQUEST_TICKET_ID_RE: Pattern[str] = re.compile(r"\brequest\s*#\d{5,9}\b", re.IGNORECASE)
_LABELED_TRACKING_RE: Pattern[str] = re.compile(
    r"(\b(?:tracking\s*(?:number|no\.?|#|id)|waybill|parcel\s*(?:number|id))\s*(?:is|:|#)?\s*)(?!\s*\[运单号\])([A-Z0-9-]{8,30})\b",
    re.IGNORECASE,
)
_CARRIER_TRACKING_RE: Pattern[str] = re.compile(
    r"(?:\b1Z[A-Z0-9]{14,18}\b|\bYT\d{14,20}\b|\bTBA\d{10,16}\b|\b\d{2}[A-Z]{2,4}\d{8,22}\b)"
)
_ORDER_META_LINE_RE: Pattern[str] = re.compile(
    r"\b(Order\s+(?:Total|Status|Date|Subtotal)\s*:\s*)(?!\s*\[已脱敏\])([^\n]{2,40})",
    re.IGNORECASE,
)
_ORDER_ASIN_LINE_RE: Pattern[str] = re.compile(
    r"(\bASIN\s*:\s*)(?!\s*\[已脱敏\])(B0[A-Z0-9]{8})\b",
    re.IGNORECASE,
)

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
        "clean", "wash", "dry", "steam", "sterilize", "heat", "warm", "drain", "rinse",
        "upper", "lower", "top", "bottom", "front", "back", "side", "inside", "outside",
        "plastic", "silicone", "glass", "metal", "steel", "water", "milk", "soap", "detergent",
        "dishwasher", "washer", "warmer", "machine", "unit", "rack", "tray", "lid", "hose",
        "baby", "formula", "breast", "pump", "pacifier", "nipple", "nipples",
    }
)

_EN_ADDRESS_FULL_RE: Pattern[str] = re.compile(
    r"\b\d{1,6}(?:-\d{1,5})?\s+(?:[NSEW]\.?\s+)?(?P<street>[A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){0,2})\s+"
    r"(?P<suffix>Street|Avenue|Road|Boulevard|Drive|Lane|Court|Terrace|Parkway|Highway|Way|Place|Circle|Trail|Crescent|Gardens|House|Bank)"
    r"(?=$|[\s,;.)!?])"
    r"(?:(?:,\s*|\s+)(?:Apt\.?|Unit|Suite|Ste\.?|#)\s*[A-Za-z0-9-]+)?"
    r"(?:(?:,\s*|\s+)[A-Za-z .'-]+(?:,\s*|\s+)(?:[A-Z]{2}|Maryland|California|Texas|Florida|Virginia|Ontario|Quebec)\s*\d{5}(?:-\d{4})?)?",
    re.IGNORECASE,
)

# Abbreviated suffixes require TitleCase street name + strict trailing boundary so
# `5 foot drain hose`, `4 bottles plus`, `20 min steaming`, `72 Stunden steril` NEVER match.
_EN_ADDRESS_ABBR_RE: Pattern[str] = re.compile(
    r"\b\d{1,6}(?:-\d{1,5})?\s+(?:[NSEW]\.?\s+)?(?P<street>[A-Z][A-Za-z.'-]*(?:\s+[A-Z][A-Za-z.'-]*){0,2})\s+"
    r"(?P<suffix>St\.?|Ave\.?|Rd\.?|Blvd\.?|Dr\.?|Ln\.?|Ct\.?|Ter\.?|Pl\.?|Pkwy\.?|Cir\.?|Trl\.?|Cres\.?)"
    r"(?=$|[\s,;.)!?])"
    r"(?:(?:,\s*|\s+)(?:Apt\.?|Unit|Suite|Ste\.?|#)\s*[A-Za-z0-9-]+)?"
    r"(?:,\s*[A-Za-z .'-]+,\s*[A-Z]{2}\s*\d{5}(?:-\d{4})?)?"
)

_HYPHEN_ADDR_PREFIX_RE: Pattern[str] = re.compile(r"\b\d{1,5}-\[地址\]")

_FR_ADDRESS_RE: Pattern[str] = re.compile(
    r"\b\d{1,5}(?:\s*(?:bis|ter|e|er|ème))?\s+"
    r"(?:\d{1,3}(?:e|er|ème)\s+)?"
    r"(?:Rue|Avenue|Boulevard|Chemin|Allée|Impasse)\b"
    r"(?:\s+[A-Za-zÀ-ÖØ-öø-ÿ0-9.'-]+){0,4}"
    r"(?=$|[\s,;.)!?])"
    r"(?:,?\s*\d{5}\s+[A-Za-zÀ-ÖØ-öø-ÿ-]+)?",
    re.IGNORECASE,
)

_DE_ADDRESS_RE: Pattern[str] = re.compile(
    r"\b[A-ZÄÖÜ][a-zäöüß-]{2,28}(?:straße|strasse)\b(?:\s+\d{1,5}[a-z]?)?"
)

_IT_ADDRESS_RE: Pattern[str] = re.compile(
    r"\b(?:Street\s+Number\s*:\s*)[A-Za-zÀ-ÖØ-öø-ÿ0-9.' -]{4,45}(?=\n|$)",
    re.IGNORECASE,
)

# European street-number + Flat/Apt line (e.g., `Street Name 4, Flat 102/1B`) and `3083, City`
_EU_FLAT_ADDRESS_RE: Pattern[str] = re.compile(
    r"(?:^|\n)\s*[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ.'-]+(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ.'-]+){0,2}\s+\d{1,5}[A-Za-z]?"
    r",\s*(?:Flat|Apt\.?|Apartment|Suite|Unit|Floor|Block)\s*[A-Za-z0-9/-]{1,12}(?=\n|$)",
    re.IGNORECASE,
)
_EU_POSTAL_CITY_RE: Pattern[str] = re.compile(
    r"(?:^|\n)\s*\d{4,5}\s*,\s*[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'-]{2,24}(?:\n\s*(?:Cyprus|Greece|Germany|France|Italy|Spain|Netherlands|Belgium|Austria|Switzerland|Sweden|Poland|Portugal))?(?=\n|$)"
)

_CITY_STATE_ZIP_RE: Pattern[str] = re.compile(
    r"(?:^|\n)\s*[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?,?\s+(?:[A-Z]{2}|QC|ON|BC|AB|NS|NB|MB|SK|NL|PE)\s*,?\s*(?:\d{5}(?:-\d{4})?|[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTVWXYZ]\s*\d[ABCEGHJ-NPRSTVWXYZ]\d)\b"
)

_POSTCODE_RE: Pattern[str] = re.compile(
    r"(?:\b[A-Z]{1,2}\d[A-Z\d]?\s+\d[A-Z]{2}\b"
    r"|\b[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTVWXYZ]\s+\d[ABCEGHJ-NPRSTVWXYZ]\d\b"
    r"|(?<=Postal Code : )[A-Z0-9 ]{4,10}\b"
    r"|(?<=Postal Code: )[A-Z0-9 ]{4,10}\b"
    r"|(?<=Zip: )\d{5}(?:-\d{4})?\b)"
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
    _DE_ADDRESS_RE,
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
    # Common words `way` / `place` / `house` / `bank` / `circle` / `trail` require capitalized street + suffix or titlecase street
    if suffix.lower() in ("way", "place", "house", "bank", "circle", "trail", "gardens", "close"):
        if not street[0].isupper():
            return False
        if suffix.lower() in ("way", "place", "bank") and not suffix[0].isupper():
            return False
    # Guard against possessive brand names after `Dr.` (e.g., `Dr. Name's`)
    if suffix.lower().rstrip(".") == "dr":
        tail = match.string[match.end() : match.end() + 20].lstrip()
        if re.match(r"[A-Z][a-z]+(?:'s|s)\b", tail):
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
    out, c_hy = _HYPHEN_ADDR_PREFIX_RE.subn("[地址]", out)
    total += c_hy
    out, c_fr = _FR_ADDRESS_RE.subn("[地址]", out)
    total += c_fr
    out, c_de = _DE_ADDRESS_RE.subn("[地址]", out)
    total += c_de
    out, c_it = _IT_ADDRESS_RE.subn("Street Number: [地址]", out)
    total += c_it
    out, c_euf = _EU_FLAT_ADDRESS_RE.subn(lambda m: ("\n" if m.group(0).startswith("\n") else "") + "[地址]", out)
    total += c_euf
    out, c_eup = _EU_POSTAL_CITY_RE.subn(lambda m: ("\n" if m.group(0).startswith("\n") else "") + "[地址]", out)
    total += c_eup
    out, c_csz = _CITY_STATE_ZIP_RE.subn(lambda m: ("\n" if m.group(0).startswith("\n") else "") + "[地址]", out)
    total += c_csz
    out, c_pc = _POSTCODE_RE.subn("[地址]", out)
    total += c_pc
    out, c_zh = _ZH_ADDRESS_RE.subn("[地址]", out)
    total += c_zh
    return out, total


def _has_address_pii(text: str) -> bool:
    for pat in (_EN_ADDRESS_FULL_RE, _EN_ADDRESS_ABBR_RE):
        for m in pat.finditer(text):
            if _is_valid_en_address_match(m):
                return True
    return bool(
        _FR_ADDRESS_RE.search(text)
        or _DE_ADDRESS_RE.search(text)
        or _IT_ADDRESS_RE.search(text)
        or _EU_FLAT_ADDRESS_RE.search(text)
        or _EU_POSTAL_CITY_RE.search(text)
        or _CITY_STATE_ZIP_RE.search(text)
        or _POSTCODE_RE.search(text)
        or _ZH_ADDRESS_RE.search(text)
    )

_PHONE_PATTERNS: Tuple[Pattern[str], ...] = (
    # International E.164 / spaced (+1-415-555-0199, +86 138-1234-5678, +33 6 12 34 56 78)
    re.compile(r"(?<!\w)\+\d{1,3}[\s.-]?(?:\(?\d{1,4}\)?[\s.-]?){2,5}\d{2,4}\b"),
    # China mobile (11 digits starting with 13-19). ASCII letters and "_" also bound the match so
    # generated hex IDs such as snp_18481345734d are not read as phones; CJK text around a
    # number still counts as a boundary.
    re.compile(r"(?<![A-Za-z0-9_])1[3-9]\d[\s-]?\d{4}[\s-]?\d{4}(?![A-Za-z0-9_])"),
    # UK mobile (11 digits starting with 07)
    re.compile(r"(?<![A-Za-z0-9_])07\d{3}[\s-]?\d{6}(?![A-Za-z0-9_])"),
    # China landline (e.g., 010-88886666, 0755-26668888)
    re.compile(r"(?<!\d)0\d{2,3}-\d{7,8}(?!\d)"),
    # US/CA 10-digit with separators: (415) 555-0199, 415-555-0199, 415.555.0199
    re.compile(r"(?<!\d)(?:\(\d{3}\)\s*|\d{3}[-.\s])\d{3}[-.\s]\d{4}(?!\d)"),
    # French 10-digit phone: 06 12 34 56 78 / 01.42.68.55.00
    re.compile(r"(?<!\d)0[1-9](?:[\s.-]\d{2}){4}(?!\d)"),
)

_LABELED_PHONE_RE: Pattern[str] = re.compile(
    r"((?:contact\s+number|phone\s*(?:number|no\.?)|mobile|cell|tel\.?|call\s+me\s+at|reach\s+me\s+at)\s*(?:is|:)?\s*)(?!\[电话\])(\+?\d[\d\s.-]{7,16}\d)\b",
    re.IGNORECASE,
)
_STANDALONE_DIGIT_PHONE_RE: Pattern[str] = re.compile(
    r"(?:^|\n)\s*(?!\[电话\])(\+?1?\d{10}|\d{10,11})\s*(?=\n|$)"
)

_EN_FR_GREETING_RE: Pattern[str] = re.compile(
    r"\b(Dear|Hello|Hi|Hey|Bonjour|Bonsoir)\s+"
    r"((?:(?:Mr|Mrs|Ms|Dr|Mme|Mlle|M)\.?\s+)?[A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’-]+"
    r"(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]+){0,2})(?=[,!:\n]|$)"
)

_EN_FR_SIGNOFF_RE: Pattern[str] = re.compile(
    r"(?:^|\n|[.!?]\s+)[*_]{0,2}"
    r"((?i:Thanks(?:\s+(?:a\s+lot|so\s+much|very\s+much|kindly|in\s+advance|again))?"
    r"|Thank\s+you(?:\s+(?:so\s+much|very\s+much|in\s+advance|for\s+your\s+\w+(?:\s+\w+){0,4}))?"
    r"|Sincerely|Best\s+regards|Kind\s+regards|Warm\s+regards|With\s+love"
    r"|Regards|Best|Cheers|Cordialement|Merci|Bien\s+à\s+vous|MfG|Mit\s+freundlichen\s+Grüßen|Viele\s+Grüße|Liebe\s+Grüße)"
    r"|Love)"
    r"[.,!*_\s]*(?:,\s*|\n[*_\s]*|(?<=With love)\s+|(?<=with love)\s+)(?:\[姓名\][,.\s]*\n?[*_\s]*)?"
    r"([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]+(?:\s+(?:[A-Z]\.|(?:\([A-Z][a-z]+\))|[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]+|[a-zà-öø-ÿ]{2,14})){0,3})[*_\s]*(?=\s*[.!,\n]|$)"
)

_STRUCTURED_NAME_RE: Pattern[str] = re.compile(
    r"(?<!(?i:product)\s)(?<!(?i:item)\s)(?<!(?i:brand)\s)(?<!(?i:model)\s)"
    r"\b((?i:full\s*name|name\s+on\s+order|vollst[äa]ndiger\s+name|recipient(?:\s+name)?|customer\s+name|name)\s*[:：]\s*(?:\n\s*-?\s*)?)"
    r"(?!\[姓名\])([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]+(?:\s+(?:[A-Z]\.|[A-ZÀ-ÖØ-Þa-zà-öø-ÿ'’-]+)){1,3})(?=\s*[,;.\n]|$)"
)

_CONTEXT_NAME_RE: Pattern[str] = re.compile(
    r"\b((?i:my\s+name\s+is|new\s+question\s+from|as\s+request(?:ed)?\s+by|conversation\s+with|"
    r"send(?:ing)?\s+(?:(?:the\s+)?(?:replacement|both\s+items|items?|it)\s+)?to:?))\s+"
    r"(?!\[姓名\])([A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9'’_-]+(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]+){0,2}|(?<=with\s)[a-z][a-z0-9_]{5,24})(?=\s*[,!.\n]|$|\s+(?:and|on|at|earlier|today|via))"
)

_EMAIL_WROTE_RE: Pattern[str] = re.compile(
    r"\b([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’-]+(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]+){1,2})\s+(wrote|schrieb|a\s+écrit)\s*:",
)

_NAME_BEFORE_CONTACT_RE: Pattern[str] = re.compile(
    r"(?:^|\n)[*_\s]*([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’-]+(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]+){1,2})[*_\s]*"
    r"(?=(?:\n|\s+)(?:\[地址\]|\[邮箱\]|\[电话\]|Mobile\s*:|Phone\s*:|Email\s*:|Street\s|Sent\s+from\s+my\s+i(?:Phone|Pad)|"
    r"(?:Designer|Manager|Director|Engineer|Specialist|Coordinator|Founder|CEO|CTO|VP|President|Owner|Consultant|Attorney|Nurse|Doctor|Analyst|Architect|Assistant|Associate|Administrator)\b[^\n]{0,60}|"
    r"[^\n]{2,60}\b(?:Inc\.|LLC|Ltd\.|Corp\.|GmbH)\b))"
)

_TRAILING_SIG_LINE_RE: Pattern[str] = re.compile(
    r"(\n)[*_\s]*([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ'’-]{2,18}(?:\s+[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ'’-]{1,20}){0,2})[*_\s]*\.?\s*$"
)

_COMPANY_SIG_LINE_RE: Pattern[str] = re.compile(
    r"(?:^|\n)[*_\s]*(?:"
    r"(?:Designer|Manager|Director|Engineer|Specialist|Coordinator|Founder|CEO|CTO|VP|President|Owner|Consultant|Attorney|Nurse|Doctor|Analyst|Architect|Assistant|Associate|Administrator|Supervisor|Lead|Partner|Principal|Officer|Representative|"
    r"设计师|经理|总监|工程师|主管|顾问|创始人|总裁|副总裁|助理|负责人)"
    r"\s*[,，/|·-]\s*[^\n]{2,80}"
    r"|"
    r"[A-ZÀ-ÖØ-Þ][A-Za-zÀ-ÖØ-öø-ÿ0-9&.'’ -]{2,70},?\s*(?:Inc\.|LLC|Ltd\.|Corp\.|GmbH|PLLC|LLP)(?=\s|$|[,;.!?)])"
    r")(?=\n|$)"
)

_ZH_NAME_RE: Pattern[str] = re.compile(
    r"(请联系|联系|联系人[：:]|收件人[：:]|客户[：:]|买家[：:])\s*([\u4e00-\u9fff]{2,4})"
    r"(?=[，。！？、\s,;:\n]|$)"
)


def _looks_like_person_name(candidate: str, *, allow_single: bool = False) -> bool:
    raw = candidate.strip(" *.,!:")
    if not raw or "[" in raw or "]" in raw:
        return False
    low = raw.lower()
    if low in _NON_PERSON_ROLES:
        return False
    tokens = [t.strip("().,!*'-").lower() for t in raw.split() if t.strip("().,!*'-")]
    if not tokens or (not allow_single and len(tokens) < 2):
        return False
    if len(tokens) > 4:
        return False
    if any(t in _NON_PERSON_TOKENS or t in _NON_PERSON_ROLES or t.isdigit() for t in tokens):
        return False
    # Reject all-lowercase multi-word phrases unless explicitly structured
    if not any(tok[0].isupper() for tok in raw.split() if tok and tok[0].isalpha()):
        return False
    return True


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
    """Redact emails, phones, addresses, order IDs, URLs, and greeting/sign-off/signature names.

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

    # 3. Amazon, Plaintext & Store Order IDs + Tracking Numbers + Order Meta -> [订单号] / [运单号] / [已脱敏]
    redacted, count = _AMAZON_ORDER_RE.subn("[订单号]", redacted)
    findings += count
    redacted, count = _PLAIN_ORDER_ID_RE.subn("[订单号]", redacted)
    findings += count
    redacted, count = _STORE_ORDER_ID_RE.subn("[订单号]", redacted)
    findings += count
    redacted, count = _LABELED_ORDER_NUM_RE.subn(r"\1[订单号]", redacted)
    findings += count
    redacted, count = _REQUEST_TICKET_ID_RE.subn("[工单号]", redacted)
    findings += count
    redacted, count = _LABELED_TRACKING_RE.subn(r"\1[运单号]", redacted)
    findings += count
    redacted, count = _CARRIER_TRACKING_RE.subn("[运单号]", redacted)
    findings += count
    redacted, count = _ORDER_META_LINE_RE.subn(r"\1[已脱敏]", redacted)
    findings += count
    redacted, count = _ORDER_ASIN_LINE_RE.subn(r"\1[已脱敏]", redacted)
    findings += count

    # 4. Phone numbers -> [电话]
    for pattern in _PHONE_PATTERNS:
        redacted, count = pattern.subn("[电话]", redacted)
        findings += count
    redacted, count = _LABELED_PHONE_RE.subn(r"\1[电话]", redacted)
    findings += count
    redacted, count = _STANDALONE_DIGIT_PHONE_RE.subn(
        lambda m: ("\n" if m.group(0).startswith("\n") else "") + "[电话]",
        redacted,
    )
    findings += count

    # 5. Street addresses & postcodes -> [地址] (word-boundary & non-product-word guarded)
    redacted, count = _redact_addresses(redacted)
    findings += count

    # 6. Greeting / sign-off / structured / address-block / trailing signature names -> [姓名]
    def _replace_greeting(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if not _looks_like_person_name(name, allow_single=True):
            return match.group(0)
        findings += 1
        return f"{prefix} [姓名]"

    def _replace_signoff(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if not _looks_like_person_name(name, allow_single=True):
            return match.group(0)
        findings += 1
        raw_full = match.group(0)
        lead_idx = raw_full.find(prefix)
        lead = raw_full[:lead_idx] if lead_idx > 0 else ""
        return f"{lead}{prefix}, [姓名]"

    def _replace_structured_name(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if not _looks_like_person_name(name, allow_single=False):
            return match.group(0)
        findings += 1
        return f"{prefix}[姓名]"

    def _replace_context_name(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if prefix.lower().startswith("conversation with"):
            if name.strip().lower() in ("web", "user", "guest", "customer", "anonymous"):
                return match.group(0)
            findings += 1
            return f"{prefix} [姓名]"
        if not _looks_like_person_name(name, allow_single=True):
            return match.group(0)
        findings += 1
        return f"{prefix} [姓名]"

    def _replace_before_contact(match: re.Match) -> str:
        nonlocal findings
        name = match.group(1)
        if not _looks_like_person_name(name, allow_single=False):
            return match.group(0)
        findings += 1
        lead = "\n" if match.group(0).startswith("\n") else ""
        return f"{lead}[姓名]"

    def _replace_trailing_sig(match: re.Match) -> str:
        nonlocal findings
        nl, name = match.group(1), match.group(2)
        if not _looks_like_person_name(name, allow_single=True):
            return match.group(0)
        findings += 1
        return f"{nl}[姓名]"

    def _replace_zh_name(match: re.Match) -> str:
        nonlocal findings
        prefix, name = match.group(1), match.group(2)
        if name in _ZH_NON_PERSON_WORDS:
            return match.group(0)
        findings += 1
        return f"{prefix}[姓名]"

    def _replace_email_wrote(match: re.Match) -> str:
        nonlocal findings
        name, verb = match.group(1), match.group(2)
        if not _looks_like_person_name(name, allow_single=False):
            return match.group(0)
        findings += 1
        return f"[姓名] {verb}:"

    redacted = _EN_FR_GREETING_RE.sub(_replace_greeting, redacted)
    redacted = _STRUCTURED_NAME_RE.sub(_replace_structured_name, redacted)
    redacted = _CONTEXT_NAME_RE.sub(_replace_context_name, redacted)
    redacted = _EMAIL_WROTE_RE.sub(_replace_email_wrote, redacted)
    redacted = _EN_FR_SIGNOFF_RE.sub(_replace_signoff, redacted)
    # Second pass in case a sign-off had `[姓名]\nFull Name`
    redacted = _EN_FR_SIGNOFF_RE.sub(_replace_signoff, redacted)
    redacted = _NAME_BEFORE_CONTACT_RE.sub(_replace_before_contact, redacted)
    if "\n" in redacted:
        redacted = _TRAILING_SIG_LINE_RE.sub(_replace_trailing_sig, redacted)
    redacted, c_comp = _COMPANY_SIG_LINE_RE.subn(
        lambda m: ("\n" if m.group(0).startswith("\n") else "") + "[已脱敏]",
        redacted,
    )
    findings += c_comp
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
    if _AMAZON_ORDER_RE.search(text) or _PLAIN_ORDER_ID_RE.search(text) or _STORE_ORDER_ID_RE.search(text):
        leaks.append("amazon_order_id")
    if _LABELED_TRACKING_RE.search(text) or _CARRIER_TRACKING_RE.search(text):
        leaks.append("tracking_number")
    if _ORDER_META_LINE_RE.search(text) or _ORDER_ASIN_LINE_RE.search(text):
        leaks.append("order_meta_block")
    for pattern in _PHONE_PATTERNS:
        if pattern.search(text):
            leaks.append("phone")
            break
    if "phone" not in leaks and (_LABELED_PHONE_RE.search(text) or _STANDALONE_DIGIT_PHONE_RE.search(text)):
        leaks.append("phone")
    if _has_address_pii(text):
        leaks.append("address")

    for match in _EN_FR_GREETING_RE.finditer(text):
        if _looks_like_person_name(match.group(2), allow_single=True):
            leaks.append("greeting_name")
            break
    for match in _EN_FR_SIGNOFF_RE.finditer(text):
        if _looks_like_person_name(match.group(2), allow_single=True):
            leaks.append("signoff_name")
            break
    for match in _STRUCTURED_NAME_RE.finditer(text):
        if _looks_like_person_name(match.group(2), allow_single=False):
            leaks.append("structured_name")
            break
    for match in _EMAIL_WROTE_RE.finditer(text):
        if _looks_like_person_name(match.group(1), allow_single=False):
            leaks.append("email_quote_name")
            break
    for match in _NAME_BEFORE_CONTACT_RE.finditer(text):
        if _looks_like_person_name(match.group(1), allow_single=False):
            leaks.append("contact_block_name")
            break
    if "\n" in text:
        m_tail = _TRAILING_SIG_LINE_RE.search(text)
        if m_tail and _looks_like_person_name(m_tail.group(2), allow_single=True):
            leaks.append("trailing_signature_name")
    if _COMPANY_SIG_LINE_RE.search(text):
        leaks.append("company_signature")
    for match in _ZH_NAME_RE.finditer(text):
        if match.group(2) not in _ZH_NON_PERSON_WORDS:
            leaks.append("zh_contact_name")
            break

    if leaks:
        raise PIILeakError(f"Detected unredacted PII categories: {', '.join(leaks)}")
    return True
