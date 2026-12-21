"""Text normalization, textless order-log detection, language detection, and star-sentiment conflict checks.

Implements PRD v1.2 Section 6.1, 6.2, and 7.1:
- Physical separation guard for textless order status logs (Amazon order ord_... status=Shipped/Cancelled)
- Title/body separation & punctuation spacing repair (`months.I` -> `months. I`)
- Zendesk header, raw divider (`======`), and attachment filename stripping (`IMG_6886.HEIC`, `Invoice.pdf`, `影片.mov`)
- Content-based multilingual language detection (strictly decoupled from `country_code`)
- Extreme star-vs-sentiment conflict check (1★ + positive or 5★ + negative)
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Mapping, Optional, Tuple

# Textless automated order status log pattern (must reside in `orders`, NEVER in `voices`)
_TEXTLESS_ORDER_LOG_RE = re.compile(
    r"^\s*(?:amazon\s+order|shopify\s+order|order)\s+[A-Za-z0-9_-]{4,}\s+status\s*=\s*[A-Za-z_-]+\s*$",
    re.IGNORECASE,
)

# Zendesk / support transcript noise patterns
_ZENDESK_HEADER_RE = re.compile(
    r"(?:^|\n)\s*(?:Conversation\s+with\s+Web\s+User[^\n]*|(?:Subject|From|To|Sent|Date)\s*:[^\n]*)(?:\n|$)",
    re.IGNORECASE,
)
_RAW_DIVIDER_RE = re.compile(r"[=_\-~]{4,}")
_ZENDESK_HASH_DIVIDER_RE = re.compile(r"(?:^|\n)\s*#{1,6}\s*(?=\n|$)")
_INLINE_HASH_DIVIDER_RE = re.compile(r"\s+#{1,6}\s+")
_ATTACHMENT_NAME_RE = re.compile(
    r"(?<!\w)(?:IMG|DSC|VID|MOV|PXL|Screenshot|Screen\s*Shot|Photo|Video|Image|Attachment|Invoice|Receipt|Order|Document|文件|图片|影片|视频)[\w\-\s().]{0,36}\.(?:heic|heif|jpe?g|png|gif|webp|bmp|pdf|mov|mp4|avi|mkv|docx?|xlsx?|csv|zip)\b",
    re.IGNORECASE,
)
_BARE_IMAGE_TOKEN_RE = re.compile(r"\b(?:image\d{1,3}|attachment\d{1,3})\b", re.IGNORECASE)
_MISSING_PUNCT_SPACE_RE = re.compile(r"([.!?])([A-ZÀ-ÖØ-Þ](?:[a-zà-öø-ÿ]|\s))")
_PAREN_GLUE_RE = re.compile(r"(\))([A-Za-zÀ-ÖØ-öø-ÿ])")
_BULLET_LEFT_GLUE_RE = re.compile(r"([:.;!?)A-Za-zÀ-ÖØ-öø-ÿ0-9])([•·▪►])")
_BULLET_RIGHT_GLUE_RE = re.compile(r"([•▪►])([^\s•▪►])")
_ALLCAPS_CAP_GLUE_RE = re.compile(r"\b([A-ZÀ-ÖØ-Þ]{3,})([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]{1,})\b")
_LOWER_UPPER_WORD_RE = re.compile(r"\b([a-zà-öø-ÿ]{3,})([A-ZÀ-ÖØ-Þ][a-zà-öø-ÿ]{2,}[A-Za-zÀ-ÖØ-öø-ÿ]*)\b")
_CAMELCASE_ALLOWLIST = frozenset(
    {
        "warmsprout", "youtube", "iphone", "ipad", "icloud", "macbook", "airpods",
        "paypal", "whatsapp", "tiktok", "ebay", "oneplus", "playstation", "fedex", "github",
        "linkedin", "powerbank", "highend", "amazonprime", "trustpilot",
        "superclean", "quickwash", "autodry", "steamclean", "fastclean",
    }
)
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def _split_glued_camel_token(match: re.Match) -> str:
    full = match.group(0)
    if full.lower() in _CAMELCASE_ALLOWLIST:
        return full
    return f"{match.group(1)} {match.group(2)}"


def is_textless_order_log(text: Optional[str], source_domain: Optional[str] = None) -> bool:
    """Return True if a record is a textless order status log that belongs in `orders`, not `voices`."""
    raw = str(text or "").strip()
    dom = str(source_domain or "").strip().lower()
    if _TEXTLESS_ORDER_LOG_RE.match(raw):
        return True
    if dom == "order":
        if not raw:
            return True
        if re.match(r"^(?:amazon\s+)?order\b.*status\s*=", raw, re.IGNORECASE) and len(raw) < 90:
            return True
    return False


def hash_order_id(tenant_id: str, raw_order_id: str) -> str:
    """One-way per-tenant SHA-256 hash of an order ID; zero plaintext order IDs persisted or shown."""
    digest = hashlib.sha256(f"{tenant_id}|order|{raw_order_id.strip()}".encode("utf-8")).hexdigest()[:32]
    return f"ordh_{digest}"


def normalize_voice_text(text: Optional[str], *, title: Optional[str] = None) -> str:
    """Clean ingested customer text per PRD 7.1 while preserving genuine semantic content."""
    body = str(text or "")
    body = body.replace("\r\n", "\n").replace("\r", "\n")
    # Strip Zendesk headers, raw dividers, standalone `#` dividers, and bare attachment filenames
    body = _ZENDESK_HEADER_RE.sub("\n", body)
    body = _ZENDESK_HASH_DIVIDER_RE.sub("\n", body)
    body = _INLINE_HASH_DIVIDER_RE.sub(" ", body)
    body = _RAW_DIVIDER_RE.sub(" ", body)
    body = _ATTACHMENT_NAME_RE.sub(" ", body)
    body = _BARE_IMAGE_TOKEN_RE.sub(" ", body)
    # Repair missing space after sentence punctuation, closing parens, bullets, and glued title+body words
    body = _MISSING_PUNCT_SPACE_RE.sub(r"\1 \2", body)
    body = _PAREN_GLUE_RE.sub(r"\1 \2", body)
    body = _BULLET_LEFT_GLUE_RE.sub(r"\1 \2", body)
    body = _BULLET_RIGHT_GLUE_RE.sub(r"\1 \2", body)
    body = _ALLCAPS_CAP_GLUE_RE.sub(r"\1 \2", body)
    body = _LOWER_UPPER_WORD_RE.sub(_split_glued_camel_token, body)
    # Normalize whitespace without erasing paragraph breaks
    body = _MULTI_SPACE_RE.sub(" ", body)
    body = _MULTI_NEWLINE_RE.sub("\n\n", body)
    lines = [ln.strip() for ln in body.split("\n")]
    body = "\n".join(ln for ln in lines if ln).strip()

    if title and str(title).strip():
        clean_title = str(title).strip()
        if not body:
            return clean_title
        if not body.lower().startswith(clean_title.lower()):
            return f"{clean_title}\n{body}"
    return body


# Lightweight deterministic multilingual token profiles (strictly content-driven, decoupled from country_code)
_LANG_STOPWORDS = {
    "de": frozenset({
        "und", "der", "die", "das", "ist", "nicht", "sehr", "mit", "für", "auf", "ein", "eine",
        "ich", "wir", "auch", "aber", "nach", "noch", "sind", "war", "kann", "wird", "gerät",
        "flaschen", "super", "gut", "zeit", "habe", "haben", "mein", "meine", "es", "zu", "von",
    }),
    "fr": frozenset({
        "le", "la", "les", "de", "des", "du", "un", "une", "est", "sont", "pas", "très", "pour",
        "avec", "dans", "sur", "que", "qui", "mais", "nous", "vous", "je", "ai", "mon", "ma",
        "biberons", "appareil", "produit", "bien", "plus", "tout", "cette", "ce", "au", "aux",
    }),
    "es": frozenset({
        "el", "la", "los", "las", "de", "del", "en", "con", "por", "para", "que", "muy", "pero",
        "una", "uno", "como", "más", "todo", "esta", "este", "es", "son", "no", "sí", "mi",
        "producto", "excelente", "bueno", "fácil", "bien", "tiempo", "biberones", "agua",
    }),
    "it": frozenset({
        "il", "lo", "la", "gli", "le", "di", "del", "della", "che", "non", "per", "con", "una",
        "molto", "bene", "ottimo", "prodotto", "anche", "sono", "questo", "questa", "più",
        "tutto", "tempo", "facile", "biberon", "acqua", "come", "dopo", "prima",
    }),
    "en": frozenset({
        "the", "and", "is", "it", "to", "for", "this", "that", "with", "of", "in", "on", "was",
        "not", "very", "my", "we", "have", "has", "are", "but", "great", "good", "use", "easy",
        "time", "bottles", "water", "work", "works", "worked", "after", "would", "just",
    }),
    "nl": frozenset({
        "het", "een", "van", "en", "op", "voor", "met", "niet", "zijn", "ook", "maar", "zeer",
        "goed", "flesjes", "apparaat", "gebruik", "heel", "erg",
    }),
    "sv": frozenset({
        "och", "det", "att", "som", "för", "med", "inte", "den", "har", "är", "bra", "mycket",
        "flaskor", "fungerar", "väldigt", "enkelt", "produkt", "använda", "varje",
    }),
    "pl": frozenset({
        "bardzo", "dobry", "produkt", "jest", "nie", "się", "dla", "łatwy", "obsłudze",
        "polecam", "świetny", "działa", "szybko", "butelki", "wody", "ale", "tylko", "też",
    }),
    "pt": frozenset({
        "que", "não", "com", "para", "uma", "muito", "mais", "como", "mas", "este", "esta",
        "produto", "excelente", "ótimo", "fácil", "água", "tempo",
    }),
}

_COUNTRY_FALLBACK_LANG = {
    "US": "en",
    "UK": "en",
    "GB": "en",
    "CA": "en",
    "AU": "en",
    "DE": "de",
    "AT": "de",
    "CH": "de",
    "FR": "fr",
    "BE": "fr",
    "ES": "es",
    "MX": "es",
    "IT": "it",
    "JP": "ja",
    "CN": "zh",
    "TW": "zh",
    "NL": "nl",
    "SE": "sv",
    "PL": "pl",
    "BR": "pt",
    "KR": "ko",
}

_LOCALE_BY_LANG = {
    "en": "en-US",
    "de": "de-DE",
    "fr": "fr-FR",
    "es": "es-ES",
    "it": "it-IT",
    "ja": "ja-JP",
    "zh": "zh-CN",
    "nl": "nl-NL",
    "sv": "sv-SE",
    "pl": "pl-PL",
    "pt": "pt-BR",
    "ko": "ko-KR",
}


def detect_language_code(text: Optional[str], fallback_country: Optional[str] = None) -> Tuple[str, str]:
    """Detect `(language_code, locale)` strictly from text content (never blindly copying country_code)."""
    raw = str(text or "").strip()
    cc = str(fallback_country or "").strip().upper()
    fallback_lang = _COUNTRY_FALLBACK_LANG.get(cc, "en")
    if not raw:
        return fallback_lang, _LOCALE_BY_LANG.get(fallback_lang, "en-US")

    # 1. Script-based detection (CJK / Kana / Hangul)
    kana = len(re.findall(r"[\u3040-\u30ff]", raw))
    hangul = len(re.findall(r"[\uac00-\ud7af]", raw))
    han = len(re.findall(r"[\u4e00-\u9fff]", raw))
    if kana >= 2:
        return "ja", "ja-JP"
    if hangul >= 2:
        return "ko", "ko-KR"
    if han >= 4 and han >= len(re.findall(r"[A-Za-z]", raw)) * 0.25:
        return "zh", "zh-CN"

    # 2. Latin-script scoring using stopwords + language-distinctive diacritics
    tokens = re.findall(r"[a-zA-ZÀ-ÖØ-öø-ÿ']+", raw.lower())
    if not tokens:
        return fallback_lang, _LOCALE_BY_LANG.get(fallback_lang, "en-US")

    scores = {lang: 0.0 for lang in _LANG_STOPWORDS}
    for tok in tokens:
        for lang, sw in _LANG_STOPWORDS.items():
            if tok in sw:
                scores[lang] += 1.0

    # Distinctive diacritics / character cues
    if re.search(r"[äöüß]", raw.lower()):
        scores["de"] += 2.5
    if re.search(r"[çœæàèùêîôûé]", raw.lower()):
        scores["fr"] += 1.8
    if re.search(r"[ñ¡¿áíóú]", raw.lower()):
        scores["es"] += 2.2
    if re.search(r"[åäö]", raw.lower()) and not re.search(r"[üß]", raw.lower()):
        if scores["sv"] > 0:
            scores["sv"] += 1.5
    if re.search(r"[ąćęłńóśźż]", raw.lower()):
        scores["pl"] += 2.5
    if re.search(r"[ãõç]", raw.lower()) and scores["pt"] > 0:
        scores["pt"] += 2.0

    best_lang, best_score = max(scores.items(), key=lambda kv: (kv[1], 1 if kv[0] == "en" else 0))
    if best_score < 1.5:
        best_lang = fallback_lang
    locale = _LOCALE_BY_LANG.get(best_lang, "en-US")
    if best_lang == "en" and cc in ("UK", "GB", "CA", "AU"):
        locale = f"en-{ 'GB' if cc == 'UK' else cc }"
    return best_lang, locale


def has_star_sentiment_conflict(rating: Optional[Any], sentiment: Optional[str]) -> bool:
    """PRD 6.2 Layer-2 guard: flag extreme 1★ + positive or 5★ + negative conflicts for review."""
    if rating is None or not sentiment:
        return False
    try:
        r = float(rating)
    except (TypeError, ValueError):
        return False
    s = str(sentiment).strip().lower()
    return (r <= 1.5 and s == "positive") or (r >= 4.5 and s == "negative")


def has_chinese_chars(text: Optional[str]) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", str(text or "")))


def extract_voice_summary_zh(voice: Mapping[str, Any]) -> str:
    """Return clean Chinese translation if present, or original if already Chinese, else honest fallback."""
    zh = str(voice.get("translated_zh") or "").strip()
    if zh and has_chinese_chars(zh):
        return zh
    orig = str(voice.get("content_redacted") or voice.get("original") or "").strip()
    if orig and has_chinese_chars(orig):
        return orig
    return ""
