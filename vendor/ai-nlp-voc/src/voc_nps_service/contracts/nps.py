"""VOC NPS 打标服务契约：输入/输出字段完整定义。"""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class NpsLabelRequest(BaseModel):
    text: str = Field(
        min_length=1,
        max_length=10000,
        description=(
            "单条已脱敏 VOC 文本，不能为空；文本由 DeepSeek 处理，"
            "不得包含邮箱、电话号码等敏感信息"
        ),
    )

    @field_validator("text")
    @classmethod
    def strip_and_reject_blank_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("text_must_not_be_blank")
        return stripped


class TagResult(BaseModel):
    tag_id: str = Field(description="标签 ID，如 L0-GEN-099")
    tag_name: str = Field(description="标签中文名称")
    tag_sentiment: str = Field(
        description="标签情感极性：正向 / 负向 / 中性",
        pattern="^(正向|负向|中性)$",
    )
    tag_confidence: float = Field(
        ge=0.0, le=1.0,
        description="LLM 给出的置信度，0~1",
    )
    tag_quality: str = Field(
        description="标签质量等级：high / medium / low",
        pattern="^(high|medium|low)$",
    )


class NpsLabelResponse(BaseModel):
    brand_name: str | None = Field(
        default=None,
        description="识别到的品牌名称（Momcozy / Spectra / Elvie 等），未识别为 null",
    )
    spu_name: str | None = Field(
        default=None,
        description="识别到的 SPU/品类名称，未识别为 null",
    )
    overall_sentiment: str = Field(
        description="整条 VOC 的 NPS 情感档位：强烈推荐 / 喜欢 / 一般 / 不喜欢 / 强烈不推荐",
        pattern="^(强烈推荐|喜欢|一般|不喜欢|强烈不推荐)$",
    )
    tags: list[TagResult] = Field(
        default_factory=list,
        description="命中的标签列表，已排除品牌类标签（L0-BRD-*）",
    )
    persona_name: str | None = Field(
        default=None,
        description="识别到的用户画像名称（最多一个），未识别为 null",
    )
    processing_ms: int = Field(
        default=0,
        description="本次请求处理耗时（毫秒）",
    )
    nps_provenance: str = Field(
        default="provider_direct",
        exclude=True,
        description="内部情感来源；仅通过响应头暴露，不改变成功响应 JSON。",
        pattern="^(tag_rule_v1|provider_direct)$",
    )
