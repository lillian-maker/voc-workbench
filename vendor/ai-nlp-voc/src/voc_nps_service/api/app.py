"""VOC NPS 服务 FastAPI 应用：POST /v1/nps-label（同步并发）。"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ..contracts.nps import NpsLabelRequest, NpsLabelResponse
from ..core.labeler import (
    NpsLabeler,
    ProviderUnavailableError,
    SensitiveDataDetectedError,
)
from ..core.loaders import get_dependency_status, load_release_contract
from voc_dictionary.release import DEFAULT_RELEASE_ID

log = logging.getLogger(__name__)

_labeler: NpsLabeler | None = None
_admission_gate: AdmissionGate | None = None

SCHEMA_VERSION = "1.0"
SERVICE_RELEASE = os.getenv("NPS_SERVICE_RELEASE", "voc-nps-beta-local")
DICTIONARY_RELEASE = os.getenv("NPS_DICTIONARY_RELEASE", DEFAULT_RELEASE_ID)
PERSONA_RELEASE = os.getenv("NPS_PERSONA_RELEASE", "dim-persona-v1")
SENTIMENT_RELEASE = os.getenv("NPS_SENTIMENT_RELEASE", "dim-voc-sentiment-v1")


class AdmissionGate:
    def __init__(self, limit: int) -> None:
        if limit < 1:
            raise ValueError("admission limit must be positive")
        self.limit = limit
        self._active = 0
        self._lock = asyncio.Lock()

    async def try_acquire(self) -> bool:
        async with self._lock:
            if self._active >= self.limit:
                return False
            self._active += 1
            return True

    async def release(self) -> None:
        async with self._lock:
            if self._active <= 0:
                raise RuntimeError("admission_gate_release_without_acquire")
            self._active -= 1


def _provider_config_path() -> Path:
    configured = os.getenv("NPS_PROVIDER_CONFIG_FILE")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path("/run/secrets/llm_keys.json")


def _load_deepseek_config() -> dict:
    keys = json.loads(_provider_config_path().read_text(encoding="utf-8"))
    deepseek = keys.get("deepseek") or keys.get("DeepSeek") or {}
    if not deepseek.get("api_key"):
        raise RuntimeError("deepseek_api_key_missing")
    return deepseek


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时初始化 labeler（加载字典 + 创建 LLM client）。"""
    global _admission_gate, _labeler

    ds = _load_deepseek_config()
    release = load_release_contract()
    expected_release_ids = (
        release.release_id,
        release.persona_asset.release_id,
        release.sentiment_asset.release_id,
    )
    configured_release_ids = (
        DICTIONARY_RELEASE,
        PERSONA_RELEASE,
        SENTIMENT_RELEASE,
    )
    if configured_release_ids != expected_release_ids:
        raise RuntimeError("configured_release_headers_do_not_match_manifest")

    from openai import AsyncOpenAI

    primary_client = AsyncOpenAI(
        api_key   = ds["api_key"],
        base_url  = ds.get("base_url", "https://api.deepseek.com/v1"),
        timeout   = float(os.getenv("NPS_PROVIDER_TIMEOUT_SECONDS", "90")),
        max_retries = 0,
    )

    model     = ds.get("default_model", "deepseek-v4-flash")
    _labeler  = NpsLabeler(
        client    = primary_client,
        model     = model,
        max_tokens= int(os.getenv("NPS_MAX_TOKENS", "16000")),
        max_attempts=int(os.getenv("NPS_PROVIDER_MAX_ATTEMPTS", "2")),
        total_timeout_seconds=float(os.getenv("NPS_TOTAL_TIMEOUT_SECONDS", "100")),
    )
    _admission_gate = AdmissionGate(int(os.getenv("NPS_CONCURRENCY_LIMIT", "4")))
    log.info("voc_nps_service 启动完成, model=%s", model)
    try:
        yield
    finally:
        _admission_gate = None
        _labeler = None
        await primary_client.close()
        log.info("voc_nps_service 关闭")


app = FastAPI(
    title       = "VOC NPS Labeling API",
    version     = "1.1.0",
    description = (
        "同步 VOC 打标服务。"
        "输入单条已脱敏文本，直接返回品牌/SPU/NPS情感/标签/画像完整结果。"
        "文本将由 DeepSeek 处理；常见结构化敏感信息会在调用前被拒绝。"
    ),
    lifespan    = lifespan,
)


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def _error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    retryable: bool,
    retry_after: int | None = None,
) -> JSONResponse:
    headers = {"Retry-After": str(retry_after)} if retry_after is not None else None
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "request_id": _request_id(request),
                "retryable": retryable,
            }
        },
        status_code=status_code,
        headers=headers,
    )


@app.middleware("http")
async def contract_headers(request: Request, call_next):
    incoming = request.headers.get("X-Request-ID", "")
    request.state.request_id = (
        incoming
        if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", incoming)
        else str(uuid.uuid4())
    )
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Schema-Version"] = SCHEMA_VERSION
    response.headers["X-Service-Release"] = SERVICE_RELEASE
    response.headers["X-Dictionary-Release"] = DICTIONARY_RELEASE
    response.headers["X-Persona-Release"] = PERSONA_RELEASE
    response.headers["X-Sentiment-Release"] = SENTIMENT_RELEASE
    return response


@app.get("/health/live")
async def live():
    return {"status": "ok", "service_release": SERVICE_RELEASE}


@app.get("/health/ready")
async def ready():
    components = get_dependency_status()
    if _labeler is None or _admission_gate is None:
        return JSONResponse(
            {"status": "not_ready", "components": components}, status_code=503
        )
    degraded = [
        name
        for name in ("brand_db", "spu_db")
        if components.get(name) not in ("ready", "csv_loaded")
    ]
    return {
        "status": "degraded" if degraded else "ok",
        "components": components,
        "degraded_components": degraded,
        "service_release": SERVICE_RELEASE,
    }


@app.post(
    "/v1/nps-label",
    response_model = NpsLabelResponse,
    summary        = "同步 VOC NPS 打标",
    description    = (
        "输入单条 VOC 文本，同步返回品牌名称、SPU名称、NPS情感5档、"
        "多标签（含情感/置信度/质量）、用户画像。"
    ),
)
async def nps_label(
    body: NpsLabelRequest,
    request: Request,
    response: Response,
) -> NpsLabelResponse:
    if _labeler is None or _admission_gate is None:
        raise HTTPException(status_code=503, detail="service_not_ready")
    acquired = await _admission_gate.try_acquire()
    if not acquired:
        return _error_response(
            request,
            status_code=429,
            code="CONCURRENCY_LIMIT",
            message="服务繁忙，请稍后重试",
            retryable=True,
            retry_after=1,
        )
    try:
        result = await _labeler.label(body)
        response.headers["X-NPS-Provenance"] = result.nps_provenance
        return result
    finally:
        await _admission_gate.release()


@app.exception_handler(ProviderUnavailableError)
async def provider_unavailable_handler(
    request: Request, exc: ProviderUnavailableError
) -> JSONResponse:
    log.warning(
        "provider unavailable request_id=%s error_type=%s",
        _request_id(request),
        type(exc).__name__,
    )
    return _error_response(
        request,
        status_code=503,
        code="PROVIDER_UNAVAILABLE",
        message="打标依赖暂时不可用，请稍后重试",
        retryable=True,
        retry_after=5,
    )


@app.exception_handler(SensitiveDataDetectedError)
async def sensitive_data_handler(
    request: Request, exc: SensitiveDataDetectedError
) -> JSONResponse:
    log.info(
        "sensitive data rejected request_id=%s categories=%s",
        _request_id(request),
        ",".join(exc.categories),
    )
    return _error_response(
        request,
        status_code=422,
        code="SENSITIVE_DATA_DETECTED",
        message="请先移除邮箱、电话号码等敏感信息后重试",
        retryable=False,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    return _error_response(
        request,
        status_code=422,
        code="INVALID_REQUEST",
        message="请求参数不符合接口契约",
        retryable=False,
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if exc.status_code == 503:
        return _error_response(
            request,
            status_code=503,
            code="SERVICE_NOT_READY",
            message="服务尚未就绪",
            retryable=True,
            retry_after=5,
        )
    return _error_response(
        request,
        status_code=exc.status_code,
        code="HTTP_ERROR",
        message="请求未被接受",
        retryable=False,
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    log.exception(
        "unhandled error path=%s request_id=%s error_type=%s",
        request.url.path,
        _request_id(request),
        type(exc).__name__,
    )
    return _error_response(
        request,
        status_code=500,
        code="INTERNAL_ERROR",
        message="服务内部异常，请重试",
        retryable=True,
    )
