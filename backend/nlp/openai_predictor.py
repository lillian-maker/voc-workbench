"""OpenAI-compatible tagging Predictor adapter for A7 gold-set evaluation & serving (shared contract).

Works with DeepSeek, Kimi (Moonshot), and any OpenAI-compatible /chat/completions endpoint.
API keys are read strictly from environment variables (never CLI args, logs, or reports).
Budget guard semantics: tracks estimated USD after each call and stops before sending the next
request once the cap is reached (`stop_before_next_call_after_cap`); always pair with a provider-side
account spend limit for a hard billing ceiling.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from .golden_eval import GoldItem, Prediction

THEMES_60_PATH = Path(__file__).resolve().parent / "themes_60_core.json"

VALID_SENTIMENTS: FrozenSet[str] = frozenset({"positive", "neutral", "negative"})
VALID_NPS_CLASSES: FrozenSet[str] = frozenset({"promoter", "passive", "detractor"})
MAX_TAGS_PER_ITEM = 5


class MissingApiKeyError(RuntimeError):
    """Raised when the configured API key environment variable is empty or unset."""


class EvalBudgetExceededError(RuntimeError):
    """Raised when on_budget_exceeded='raise' and cumulative estimated USD hits the budget cap."""

    def __init__(self, message: str, *, spent_usd: float, max_budget_usd: float) -> None:
        super().__init__(message)
        self.spent_usd = spent_usd
        self.max_budget_usd = max_budget_usd


@dataclass(frozen=True)
class ProviderPreset:
    name: str
    base_url: str
    default_model: str
    api_key_envs: Tuple[str, ...]
    input_usd_per_1m: float
    output_usd_per_1m: float


PROVIDER_PRESETS: Dict[str, ProviderPreset] = {
    "deepseek": ProviderPreset(
        name="deepseek",
        base_url="https://api.deepseek.com/v1",
        default_model="deepseek-chat",
        api_key_envs=("DEEPSEEK_API_KEY",),
        input_usd_per_1m=0.27,
        output_usd_per_1m=1.10,
    ),
    "kimi": ProviderPreset(
        name="kimi",
        base_url="https://api.moonshot.cn/v1",
        default_model="moonshot-v1-8k",
        api_key_envs=("MOONSHOT_API_KEY", "KIMI_API_KEY"),
        input_usd_per_1m=1.65,
        output_usd_per_1m=1.65,
    ),
    "moonshot": ProviderPreset(
        name="kimi",
        base_url="https://api.moonshot.cn/v1",
        default_model="moonshot-v1-8k",
        api_key_envs=("MOONSHOT_API_KEY", "KIMI_API_KEY"),
        input_usd_per_1m=1.65,
        output_usd_per_1m=1.65,
    ),
    "openai": ProviderPreset(
        name="openai",
        base_url="https://api.openai.com/v1",
        default_model="gpt-4o-mini",
        api_key_envs=("VOC_LLM_API_KEY", "OPENAI_API_KEY"),
        input_usd_per_1m=0.15,
        output_usd_per_1m=0.60,
    ),
}

# Signature: (url, headers, body_bytes, timeout_s) -> (http_status, response_bytes)
HttpTransport = Callable[[str, Mapping[str, str], bytes, float], Tuple[int, bytes]]


def stdlib_http_transport(
    url: str, headers: Mapping[str, str], body: bytes, timeout_s: float
) -> Tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return int(resp.status), resp.read()
    except urllib.error.HTTPError as exc:
        payload = exc.read() if exc.fp is not None else b""
        return int(exc.code), payload


def load_60_themes(path: Path = THEMES_60_PATH) -> Sequence[Dict[str, Any]]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return list(raw["themes"] if isinstance(raw, dict) else raw)


def build_60_theme_system_prompt(themes_path: Path = THEMES_60_PATH) -> Tuple[str, FrozenSet[str]]:
    """Build a deterministic closed-set tagging prompt covering all 60 cross-category core themes."""
    themes = load_60_themes(themes_path)
    lines = []
    valid_ids = set()
    for t in themes:
        tid = str(t["theme_id"])
        valid_ids.add(tid)
        kws = ", ".join(str(k) for k in (t.get("keywords") or [])[:6])
        lines.append(
            f"- {tid} | {t['name_cn']} ({t['name_en']}) | risk={t.get('risk_level', 'P2')} | "
            f"{t['definition']} | cues: {kws}"
        )

    prompt = (
        "You are a strict cross-border e-commerce voice-of-customer tagger.\n"
        "Classify each customer review into:\n"
        '1. "overall_sentiment": strictly one of "positive", "neutral", "negative".\n'
        '2. "proxy_nps": strictly one of "promoter", "passive", "detractor".\n'
        '3. "first_theme": the single primary theme ID (from the 60-theme catalog below), or null if none applies.\n'
        '4. "theme_ids": array of 1 to 5 theme IDs (primary theme first) chosen ONLY from the closed 60-theme catalog below.\n'
        '5. "theme_confidences": optional object mapping each selected theme_id to a confidence score in [0.0, 1.0].\n'
        '6. "theme_sentiments": optional object mapping each selected theme_id to its aspect-level sentiment '
        '("positive", "neutral", or "negative") so mixed reviews retain separate praise and defect polarities.\n'
        "Never invent new theme IDs. Never include personal data. Return ONLY a single valid JSON object "
        'with keys "overall_sentiment", "proxy_nps", "first_theme", "theme_ids", "theme_confidences", "theme_sentiments".\n\n'
        "60 Core Themes Catalog:\n"
        + "\n".join(lines)
    )
    return prompt, frozenset(valid_ids)


@dataclass(frozen=True)
class PredictorConfig:
    provider: str
    base_url: str
    model: str
    api_key_env: str
    timeout_s: float = 20.0
    max_budget_usd: Optional[float] = 5.0
    input_usd_per_1m: float = 0.27
    output_usd_per_1m: float = 1.10
    pricing_is_estimated: bool = False
    temperature: float = 0.0
    max_tokens: int = 320
    on_budget_exceeded: str = "stop_as_missing"  # "stop_as_missing" or "raise"


@dataclass
class AdapterStats:
    total_items: int = 0
    api_calls: int = 0
    succeeded_calls: int = 0
    failed_calls: int = 0
    timeout_calls: int = 0
    budget_skipped_calls: int = 0
    budget_tripped: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    spent_usd: float = 0.0
    errors_sample: list = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_items": self.total_items,
            "api_calls": self.api_calls,
            "succeeded_calls": self.succeeded_calls,
            "failed_calls": self.failed_calls,
            "timeout_calls": self.timeout_calls,
            "budget_skipped_calls": self.budget_skipped_calls,
            "budget_tripped": self.budget_tripped,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "spent_usd": round(self.spent_usd, 6),
            "errors_sample": list(self.errors_sample[:5]),
        }


_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json_object(text: str) -> Optional[Dict[str, Any]]:
    raw = str(text or "").strip()
    if not raw:
        return None
    fenced = _JSON_FENCE_RE.search(raw)
    if fenced:
        raw = fenced.group(1)
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            try:
                obj = json.loads(raw[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _is_timeout_error(exc: BaseException) -> bool:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return True
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, (TimeoutError, socket.timeout)):
        return True
    return "timed out" in str(exc).lower()


class OpenAICompatiblePredictor:
    """OpenAI Chat Completions Predictor adapter shared by gold-set eval and serving pipeline."""

    def __init__(
        self,
        config: PredictorConfig,
        *,
        api_key: str,
        transport: Optional[HttpTransport] = None,
        themes_path: Path = THEMES_60_PATH,
        allowed_theme_ids: Optional[FrozenSet[str]] = None,
    ) -> None:
        if not api_key:
            raise MissingApiKeyError(f"Environment variable '{config.api_key_env}' is not set.")
        self.config = config
        self._api_key = api_key
        self.transport = transport if transport is not None else stdlib_http_transport
        self.themes_path = Path(themes_path)
        raw_catalog = self.themes_path.read_bytes()
        parsed_cat = json.loads(raw_catalog.decode("utf-8"))
        self.catalog_version = str(parsed_cat.get("version") or "unknown") if isinstance(parsed_cat, dict) else "unknown"
        self.catalog_sha256 = hashlib.sha256(raw_catalog).hexdigest()[:16]
        system_prompt, default_ids = build_60_theme_system_prompt(self.themes_path)
        self.system_prompt = system_prompt
        self.prompt_sha256 = hashlib.sha256(system_prompt.encode("utf-8")).hexdigest()[:16]
        self.allowed_theme_ids = allowed_theme_ids if allowed_theme_ids is not None else default_ids
        self.stats = AdapterStats()

    @classmethod
    def from_env(
        cls,
        provider: str = "deepseek",
        *,
        env: Optional[Mapping[str, str]] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        api_key_env: Optional[str] = None,
        timeout_s: float = 20.0,
        max_budget_usd: Optional[float] = 5.0,
        input_usd_per_1m: Optional[float] = None,
        output_usd_per_1m: Optional[float] = None,
        on_budget_exceeded: str = "stop_as_missing",
        transport: Optional[HttpTransport] = None,
        themes_path: Path = THEMES_60_PATH,
    ) -> "OpenAICompatiblePredictor":
        env_map = os.environ if env is None else env
        key_name = provider.strip().lower()
        if key_name not in PROVIDER_PRESETS:
            raise ValueError(f"Unsupported provider '{provider}'. Choose from: {', '.join(sorted(PROVIDER_PRESETS))}")
        preset = PROVIDER_PRESETS[key_name]

        candidate_envs = (api_key_env,) if api_key_env else preset.api_key_envs
        chosen_env = candidate_envs[0]
        api_key = ""
        for env_var in candidate_envs:
            val = str(env_map.get(env_var) or "").strip()
            if val:
                chosen_env = env_var
                api_key = val
                break
        if not api_key:
            names = " or ".join(candidate_envs)
            raise MissingApiKeyError(
                f"API key not found in environment ({names}). Export it in your shell; never pass keys on CLI."
            )

        resolved_base = (base_url or env_map.get("VOC_LLM_BASE_URL") or preset.base_url).rstrip("/")
        resolved_model = model or env_map.get("VOC_LLM_MODEL") or preset.default_model
        custom_endpoint = resolved_base != preset.base_url.rstrip("/") or resolved_model != preset.default_model
        explicit_rates = input_usd_per_1m is not None or output_usd_per_1m is not None
        in_rate = float(input_usd_per_1m) if input_usd_per_1m is not None else preset.input_usd_per_1m
        out_rate = float(output_usd_per_1m) if output_usd_per_1m is not None else preset.output_usd_per_1m
        cfg = PredictorConfig(
            provider=preset.name,
            base_url=resolved_base,
            model=resolved_model,
            api_key_env=chosen_env,
            timeout_s=float(timeout_s),
            max_budget_usd=max_budget_usd,
            input_usd_per_1m=in_rate,
            output_usd_per_1m=out_rate,
            pricing_is_estimated=bool(custom_endpoint and not explicit_rates),
            on_budget_exceeded=on_budget_exceeded,
        )
        return cls(cfg, api_key=api_key, transport=transport, themes_path=themes_path)

    def _record_error(self, tag: str) -> None:
        if len(self.stats.errors_sample) < 5:
            self.stats.errors_sample.append(tag)

    def _account_cost(self, prompt_tokens: int, completion_tokens: int) -> None:
        self.stats.prompt_tokens += prompt_tokens
        self.stats.completion_tokens += completion_tokens
        delta = (
            (prompt_tokens / 1_000_000.0) * self.config.input_usd_per_1m
            + (completion_tokens / 1_000_000.0) * self.config.output_usd_per_1m
        )
        self.stats.spent_usd += delta
        if self.config.max_budget_usd is not None and self.stats.spent_usd >= self.config.max_budget_usd:
            self.stats.budget_tripped = True

    def _estimate_fallback_tokens(self, prompt_text: str, completion_text: str) -> Tuple[int, int]:
        return max(1, len(prompt_text) // 4), max(1, len(completion_text) // 4)

    def __call__(self, item: GoldItem) -> Prediction:
        self.stats.total_items += 1
        cap = self.config.max_budget_usd
        if cap is not None and (self.stats.budget_tripped or self.stats.spent_usd >= cap):
            self.stats.budget_tripped = True
            self.stats.budget_skipped_calls += 1
            if self.config.on_budget_exceeded == "raise":
                raise EvalBudgetExceededError(
                    f"Estimated budget cap reached (${self.stats.spent_usd:.4f} >= ${cap:.4f}); stopping before next request",
                    spent_usd=self.stats.spent_usd,
                    max_budget_usd=cap,
                )
            return Prediction(sentiment=None, nps_class=None, tags=frozenset(), first_theme=None)

        user_msg = (
            f"review_id: {item.item_id}\n"
            f"language: {item.language or 'unknown'}\n"
            f"review_text: {item.text}"
        )
        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": user_msg},
            ],
        }
        url = f"{self.config.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        self.stats.api_calls += 1
        try:
            status, raw_resp = self.transport(url, headers, body, self.config.timeout_s)
        except Exception as exc:  # noqa: BLE001 - failed model call must count as miss, never crash eval
            self.stats.failed_calls += 1
            if _is_timeout_error(exc):
                self.stats.timeout_calls += 1
                self._record_error(f"{item.item_id}: timeout")
            else:
                self._record_error(f"{item.item_id}: {exc.__class__.__name__}")
            return Prediction(sentiment=None, nps_class=None, tags=frozenset(), first_theme=None)

        if status < 200 or status >= 300:
            self.stats.failed_calls += 1
            self._record_error(f"{item.item_id}: HTTP {status}")
            return Prediction(sentiment=None, nps_class=None, tags=frozenset(), first_theme=None)

        try:
            envelope = json.loads(raw_resp.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.stats.failed_calls += 1
            self._record_error(f"{item.item_id}: invalid_json_envelope")
            return Prediction(sentiment=None, nps_class=None, tags=frozenset(), first_theme=None)

        content = ""
        choices = envelope.get("choices")
        if isinstance(choices, list) and choices:
            msg = choices[0].get("message") if isinstance(choices[0], Mapping) else None
            if isinstance(msg, Mapping):
                content = str(msg.get("content") or "")

        usage = envelope.get("usage") if isinstance(envelope, Mapping) else None
        if isinstance(usage, Mapping) and ("prompt_tokens" in usage or "completion_tokens" in usage):
            p_tok = max(0, int(usage.get("prompt_tokens") or 0))
            c_tok = max(0, int(usage.get("completion_tokens") or 0))
        else:
            p_tok, c_tok = self._estimate_fallback_tokens(self.system_prompt + user_msg, content)
        self._account_cost(p_tok, c_tok)

        parsed = _extract_json_object(content)
        if parsed is None:
            self.stats.failed_calls += 1
            self._record_error(f"{item.item_id}: invalid_model_json")
            return Prediction(sentiment=None, nps_class=None, tags=frozenset(), first_theme=None)

        sentiment = str(parsed.get("overall_sentiment") or "").strip().lower()
        nps_class = str(parsed.get("proxy_nps") or "").strip().lower()
        if sentiment not in VALID_SENTIMENTS:
            sentiment = ""
        if nps_class not in VALID_NPS_CLASSES:
            nps_class = ""

        raw_tags = parsed.get("theme_ids") or parsed.get("tags") or []
        clean_tags: List[str] = []
        if isinstance(raw_tags, list):
            for t in raw_tags:
                tid = str(t.get("theme_id") or t.get("tag_id") or "") if isinstance(t, Mapping) else str(t or "")
                tid = tid.strip()
                if tid in self.allowed_theme_ids and tid not in clean_tags:
                    clean_tags.append(tid)
                if len(clean_tags) >= MAX_TAGS_PER_ITEM:
                    break

        raw_first = str(parsed.get("first_theme") or "").strip()
        if raw_first in self.allowed_theme_ids:
            first_theme: Optional[str] = raw_first
            if raw_first not in clean_tags and len(clean_tags) < MAX_TAGS_PER_ITEM:
                clean_tags.insert(0, raw_first)
        else:
            first_theme = clean_tags[0] if clean_tags else None

        conf_map: Dict[str, float] = {}
        raw_conf = parsed.get("theme_confidences")
        if isinstance(raw_conf, Mapping):
            for tid, val in raw_conf.items():
                key = str(tid).strip()
                if key in clean_tags:
                    try:
                        score = float(val)
                    except (TypeError, ValueError):
                        continue
                    if 0.0 <= score <= 1.0:
                        conf_map[key] = round(score, 4)

        sent_map: Dict[str, str] = {}
        raw_theme_sents = parsed.get("theme_sentiments")
        if isinstance(raw_theme_sents, Mapping):
            for tid, val in raw_theme_sents.items():
                key = str(tid).strip()
                sval = str(val or "").strip().lower()
                if key in clean_tags and sval in VALID_SENTIMENTS:
                    sent_map[key] = sval
        # Also accept inline objects inside theme_ids/themes (e.g. {"theme_id": "...", "sentiment": "negative", "confidence": 0.9})
        if isinstance(raw_tags, list):
            for t in raw_tags:
                if not isinstance(t, Mapping):
                    continue
                tid = str(t.get("theme_id") or t.get("tag_id") or "").strip()
                if tid not in clean_tags:
                    continue
                sval = str(t.get("sentiment") or "").strip().lower()
                if sval in VALID_SENTIMENTS and tid not in sent_map:
                    sent_map[tid] = sval
                if "confidence" in t and tid not in conf_map:
                    try:
                        sc = float(t["confidence"])
                        if 0.0 <= sc <= 1.0:
                            conf_map[tid] = round(sc, 4)
                    except (TypeError, ValueError):
                        pass

        if not sentiment and not nps_class and not clean_tags:
            self.stats.failed_calls += 1
            self._record_error(f"{item.item_id}: empty_prediction")
            return Prediction(sentiment=None, nps_class=None, tags=frozenset(), first_theme=None)

        self.stats.succeeded_calls += 1
        return Prediction(
            sentiment=sentiment or None,
            nps_class=nps_class or None,
            tags=frozenset(clean_tags),
            first_theme=first_theme,
            confidences=conf_map,
            theme_sentiments=sent_map,
        )

    def binding_fingerprint(self) -> Dict[str, str]:
        """Version tuple shared by evaluation receipts and production serving gate."""
        return {
            "provider": self.config.provider,
            "model": self.config.model,
            "prompt_sha256": self.prompt_sha256,
            "catalog_version": self.catalog_version,
            "catalog_sha256": self.catalog_sha256,
        }

    def stats_dict(self) -> Dict[str, Any]:
        info = self.stats.to_dict()
        info.update(
            {
                "provider": self.config.provider,
                "model": self.config.model,
                "api_key_env": self.config.api_key_env,
                "max_budget_usd": self.config.max_budget_usd,
                "budget_guard_mode": "stop_before_next_call_after_cap",
                "input_usd_per_1m": self.config.input_usd_per_1m,
                "output_usd_per_1m": self.config.output_usd_per_1m,
                "pricing_is_estimated": self.config.pricing_is_estimated,
                "timeout_s": self.config.timeout_s,
                "prompt_sha256": self.prompt_sha256,
                "catalog_version": self.catalog_version,
                "catalog_sha256": self.catalog_sha256,
            }
        )
        return info
