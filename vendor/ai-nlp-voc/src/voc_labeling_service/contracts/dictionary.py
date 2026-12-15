"""Immutable dictionary release contracts and public projections."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, computed_field, field_validator, model_validator

from .common import StrictFrozenModel, normalize_sha256
from .spu_vsi import SpuVsiTagPolicy


class DictionaryReleaseStatus(StrEnum):
    DRAFT = "draft"
    DIFF_REVIEWED = "diff_reviewed"
    MAPPING_REVIEWED = "mapping_reviewed"
    QUALITY_VALIDATED = "quality_validated"
    EVALUATION = "evaluation"
    APPROVED = "approved"
    ACTIVE = "active"
    DEPRECATED = "deprecated"
    RETIRED = "retired"


class DictionaryVisibility(StrEnum):
    GLOBAL = "global"
    RESTRICTED = "restricted"


class DictionaryTag(StrictFrozenModel):
    tag_id: str = Field(min_length=1)
    canonical_tag_id: str | None = None
    display_name: str = Field(min_length=1)
    short_definition: str = Field(min_length=1)
    scope: str | None = None
    locale: str | None = None
    status: str = Field(min_length=1)
    deprecated_to: str | None = None
    keywords: tuple[str, ...] = ()
    negative_blockers: tuple[str, ...] = ()
    dept_owner: str | None = None
    kpi_ids: tuple[str, ...] = ()
    storyline_ids: tuple[str, ...] = ()
    spu_vsi: SpuVsiTagPolicy | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )


class PublicDictionaryTag(StrictFrozenModel):
    tag_id: str
    canonical_tag_id: str
    display_name: str
    short_definition: str
    scope: str | None = None
    locale: str | None = None
    status: str
    deprecated_to: str | None = None


class DictionaryReleaseSummary(StrictFrozenModel):
    release_id: str
    manifest_sha256: str
    schema_version: str
    status: DictionaryReleaseStatus
    tag_count: int = Field(ge=0)
    mapping_status: str


class PublicDictionaryRelease(DictionaryReleaseSummary):
    tags: tuple[PublicDictionaryTag, ...]


class DictionaryRelease(StrictFrozenModel):
    release_id: str = Field(min_length=1)
    manifest_sha256: str
    schema_version: str = Field(min_length=1)
    status: DictionaryReleaseStatus
    mapping_status: str = Field(min_length=1)
    visibility: DictionaryVisibility = DictionaryVisibility.GLOBAL
    visible_tenant_ids: frozenset[str] = frozenset()
    tags: tuple[DictionaryTag, ...]

    @field_validator("manifest_sha256", mode="before")
    @classmethod
    def _normalize_manifest_sha256(cls, value: str) -> str:
        return normalize_sha256(value)

    @model_validator(mode="after")
    def _validate_release(self) -> "DictionaryRelease":
        if self.visibility is DictionaryVisibility.RESTRICTED and not self.visible_tenant_ids:
            raise ValueError("restricted release requires visible_tenant_ids")
        tag_ids = [tag.tag_id for tag in self.tags]
        if len(tag_ids) != len(set(tag_ids)):
            raise ValueError("dictionary release contains duplicate tag_id")
        return self

    @computed_field
    @property
    def tag_count(self) -> int:
        return len(self.tags)

    def is_visible_to(self, tenant_id: str) -> bool:
        if self.visibility is DictionaryVisibility.GLOBAL:
            return True
        return tenant_id in self.visible_tenant_ids

    def to_summary(self) -> DictionaryReleaseSummary:
        return DictionaryReleaseSummary(
            release_id=self.release_id,
            manifest_sha256=self.manifest_sha256,
            schema_version=self.schema_version,
            status=self.status,
            tag_count=self.tag_count,
            mapping_status=self.mapping_status,
        )

    def to_public(self) -> PublicDictionaryRelease:
        return PublicDictionaryRelease(
            **self.to_summary().model_dump(),
            tags=tuple(
                PublicDictionaryTag(
                    tag_id=tag.tag_id,
                    canonical_tag_id=tag.canonical_tag_id or tag.tag_id,
                    display_name=tag.display_name,
                    short_definition=tag.short_definition,
                    scope=tag.scope,
                    locale=tag.locale,
                    status=tag.status,
                    deprecated_to=tag.deprecated_to,
                )
                for tag in self.tags
            ),
        )
