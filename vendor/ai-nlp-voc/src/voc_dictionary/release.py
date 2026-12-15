"""Fail-closed loader for the shared VOC v6.5.1 candidate release manifest."""
from __future__ import annotations

import csv
import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


RELEASE_SCHEMA_VERSION = "voc.dictionary-release.v1"
DEFAULT_RELEASE_ID = "voc-v7.4-api-theme-closed-set"
ACCEPTED_RELEASE_IDS = frozenset(
    {
        "voc-v6.5.1-unified-candidate-1",
        "voc-v7.4-yewu-feedback-candidate",
        "voc-v7.4-final",
        DEFAULT_RELEASE_ID,
        "voc-v7.4-api-theme-closed-set-final",
        "voc-v7.4.1-api-theme-closed-set",
        "voc-v7.4.1-api-theme-closed-set-final",
        "voc-v7.4.1-final",
        # v7.5.1 runtime candidate contract for the API2 theme closed set.
        "voc-v7.5.1-api-theme-closed-set",
        "voc-v7.5.1-api-theme-closed-set-final",
        # v7.6 runtime closed set: accepted 2026-09-30 with the authorised switch.
        "voc-v7.6-api-theme-closed-set",
        "voc-v7.6-api-theme-closed-set-final",
    }
)
EXPECTED_ELIGIBLE_TAG_COUNT_BY_RELEASE = {
    "voc-v6.5.1-unified-candidate-1": 754,
    "voc-v7.4-api-theme-closed-set": 739,
    "voc-v7.4-api-theme-closed-set-final": 739,
    "voc-v7.4-yewu-feedback-candidate": 4154,
    "voc-v7.4-final": 4154,
    "voc-v7.4.1-api-theme-closed-set": 3983,
    "voc-v7.4.1-api-theme-closed-set-final": 3983,
    "voc-v7.4.1-final": 3983,
    # v7.5.1 closed set: 3,123 ATTRIBUTION-eligible (3,125 rows - 2 fallback
    # buckets). The dictionary's id count is validated separately via
    # tag_dictionary_id_count, so the two numbers can no longer be confused.
    "voc-v7.5.1-api-theme-closed-set": 3123,
    "voc-v7.5.1-api-theme-closed-set-final": 3123,
    # v7.6 closed set: 2,581 ATTRIBUTION-eligible (2,583 rows - 2 fallback
    # buckets). Registered 2026-09-30 under the Owner-authorised switch of the
    # local candidate runtime dictionary from v7.5.1.
    "voc-v7.6-api-theme-closed-set": 2581,
    "voc-v7.6-api-theme-closed-set-final": 2581,
}


class ReleaseContractError(RuntimeError):
    """The candidate release is absent, malformed, or does not match its assets."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def csv_row_count(path: Path) -> int:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return sum(1 for _ in csv.DictReader(handle))


@dataclass(frozen=True, slots=True)
class ReleaseAsset:
    name: str
    release_id: str
    filename: str
    canonical_path: str
    sha256: str
    row_count: int

    @classmethod
    def from_payload(cls, name: str, payload: object) -> "ReleaseAsset":
        if not isinstance(payload, dict):
            raise ReleaseContractError(f"release_asset_invalid:{name}")
        try:
            asset = cls(
                name=name,
                release_id=str(
                    payload.get("release_id")
                    or Path(str(payload["filename"])).stem.replace("_", "-")
                ),
                filename=str(payload["filename"]),
                canonical_path=str(payload["canonical_path"]),
                sha256=str(payload["sha256"]).lower(),
                row_count=int(payload["row_count"]),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ReleaseContractError(f"release_asset_invalid:{name}") from exc
        if (
            not asset.filename
            or not asset.release_id
            or Path(asset.filename).name != asset.filename
            or len(asset.sha256) != 64
            or any(ch not in "0123456789abcdef" for ch in asset.sha256)
            or asset.row_count < 1
        ):
            raise ReleaseContractError(f"release_asset_invalid:{name}")
        return asset

    def verify(self, path: Path) -> None:
        if path.is_symlink() or not path.is_file():
            raise ReleaseContractError(f"release_asset_missing:{self.name}")
        if sha256_file(path) != self.sha256:
            raise ReleaseContractError(f"release_asset_hash_mismatch:{self.name}")
        if csv_row_count(path) != self.row_count:
            raise ReleaseContractError(f"release_asset_row_count_mismatch:{self.name}")


@dataclass(frozen=True, slots=True)
class UnifiedReleaseManifest:
    path: Path
    schema_version: str
    release_id: str
    status: str
    evidence_grade: str
    base_version: str
    assets: dict[str, ReleaseAsset]
    eligible_statuses: tuple[str, ...]
    excluded_prefixes: tuple[str, ...]
    eligible_tag_count: int
    eligible_tag_ids_sha256: str
    # Every id in the release dictionary file. The runtime digests this set, so it
    # is the field load_release_contract compares -- NOT eligible_tag_count, which
    # is the attribution-eligible subset.
    tag_dictionary_id_count: int
    tag_dictionary_ids_sha256: str
    selector_version: str
    candidate_k_options: tuple[int, ...]
    provisional_k: int
    selected_k: int | None
    prompt_schema_version: str
    promotion_status: str

    @property
    def manifest_sha256(self) -> str:
        return sha256_file(self.path)

    @property
    def tag_asset(self) -> ReleaseAsset:
        return self.assets["tag_dictionary"]

    @property
    def persona_asset(self) -> ReleaseAsset:
        return self.assets["persona_dictionary"]

    @property
    def sentiment_asset(self) -> ReleaseAsset:
        return self.assets["sentiment_dictionary"]

    def verify_assets(
        self,
        *,
        tag_dictionary: Path,
        persona_dictionary: Path,
        sentiment_dictionary: Path,
    ) -> None:
        self.tag_asset.verify(tag_dictionary)
        self.persona_asset.verify(persona_dictionary)
        self.sentiment_asset.verify(sentiment_dictionary)


def _manifest_candidates() -> tuple[Path, ...]:
    configured = os.getenv("VOC_DICTIONARY_RELEASE_MANIFEST", "").strip()
    root = Path(__file__).resolve().parents[2]
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured).expanduser().resolve())
    candidates.extend(
        (
            root / "deploy/voc-nps-service/release-manifest.json",
            root / "release-manifest.json",
            root
            / "configs/tag-dictionaries/releases"
            / DEFAULT_RELEASE_ID
            / "release-manifest.json",
        )
    )
    return tuple(candidates)


def resolve_release_manifest_path() -> Path:
    for candidate in _manifest_candidates():
        if candidate.is_file():
            return candidate
    raise ReleaseContractError("release_manifest_missing")


def _require_mapping(payload: object, field: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ReleaseContractError(f"release_manifest_field_invalid:{field}")
    return payload


def _require_sha256(value: object, field: str) -> str:
    digest = str(value).lower()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise ReleaseContractError(f"release_manifest_field_invalid:{field}")
    return digest


def load_release_manifest(path: Path | None = None) -> UnifiedReleaseManifest:
    manifest_path = path.resolve() if path is not None else resolve_release_manifest_path()
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise ReleaseContractError("release_manifest_missing")
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReleaseContractError("release_manifest_invalid_json") from exc
    root = _require_mapping(payload, "root")
    assets_payload = _require_mapping(root.get("assets"), "assets")
    eligibility = _require_mapping(root.get("eligibility"), "eligibility")
    selector = _require_mapping(root.get("candidate_selector"), "candidate_selector")
    prompt = _require_mapping(root.get("prompt"), "prompt")
    promotion = _require_mapping(root.get("promotion"), "promotion")
    try:
        schema_version = str(root["schema_version"])
        release_id = str(root["release_id"])
        status = str(root["status"])
        evidence_grade = str(root["evidence_grade"])
        base_version = str(root["base_version"])
        eligible_statuses = tuple(str(x) for x in eligibility["statuses"])
        excluded_prefixes = tuple(str(x) for x in eligibility["excluded_prefixes"])
        eligible_tag_count = int(eligibility["eligible_tag_count"])
        eligible_ids_sha = _require_sha256(
            eligibility["eligible_tag_ids_sha256"], "eligible_tag_ids_sha256"
        )
        has_dict_count = "tag_dictionary_id_count" in eligibility
        has_dict_sha = "tag_dictionary_ids_sha256" in eligibility
        requires_split_dict_count = release_id.startswith(("voc-v7.5.1-", "voc-v7.6-"))
        if has_dict_count != has_dict_sha or (requires_split_dict_count and not has_dict_count):
            raise ReleaseContractError("release_manifest_invalid")
        if has_dict_count:
            tag_dictionary_id_count = int(eligibility["tag_dictionary_id_count"])
            tag_dictionary_ids_sha = _require_sha256(
                eligibility["tag_dictionary_ids_sha256"], "tag_dictionary_ids_sha256"
            )
        else:
            # Pre-v7.5.1 manifests have no fallback buckets, so all eligible ids match file ids.
            tag_dictionary_id_count = eligible_tag_count
            tag_dictionary_ids_sha = eligible_ids_sha
        selector_version = str(selector["version"])
        k_options = tuple(int(x) for x in selector["candidate_k_options"])
        provisional_k = int(selector["provisional_k"])
        selected_raw = selector.get("selected_k")
        selected_k = None if selected_raw is None else int(selected_raw)
        prompt_schema_version = str(prompt["schema_version"])
        promotion_status = str(promotion["status"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ReleaseContractError("release_manifest_invalid") from exc
    if schema_version != RELEASE_SCHEMA_VERSION:
        raise ReleaseContractError("release_manifest_schema_unsupported")
    if release_id not in ACCEPTED_RELEASE_IDS or status != "candidate":
        raise ReleaseContractError("release_manifest_identity_invalid")
    if not evidence_grade.startswith("L2"):
        raise ReleaseContractError("release_manifest_evidence_invalid")
    if set(eligible_statuses) != {"active", "low_freq"}:
        raise ReleaseContractError("release_manifest_status_filter_invalid")
    if "L0-BRD-" not in excluded_prefixes:
        raise ReleaseContractError("release_manifest_brand_exclusion_missing")
    if eligible_tag_count != EXPECTED_ELIGIBLE_TAG_COUNT_BY_RELEASE.get(release_id):
        raise ReleaseContractError("release_manifest_eligible_count_invalid")
    if not k_options or provisional_k not in k_options:
        raise ReleaseContractError("release_manifest_candidate_k_invalid")
    if selected_k is not None and selected_k not in k_options:
        raise ReleaseContractError("release_manifest_selected_k_invalid")
    required_assets = {
        "tag_dictionary",
        "persona_dictionary",
        "sentiment_dictionary",
    }
    if set(assets_payload) != required_assets:
        raise ReleaseContractError("release_manifest_assets_invalid")
    assets = {
        name: ReleaseAsset.from_payload(name, value)
        for name, value in assets_payload.items()
    }
    return UnifiedReleaseManifest(
        path=manifest_path,
        schema_version=schema_version,
        release_id=release_id,
        status=status,
        evidence_grade=evidence_grade,
        base_version=base_version,
        assets=assets,
        eligible_statuses=eligible_statuses,
        excluded_prefixes=excluded_prefixes,
        eligible_tag_count=eligible_tag_count,
        eligible_tag_ids_sha256=eligible_ids_sha,
        tag_dictionary_id_count=tag_dictionary_id_count,
        tag_dictionary_ids_sha256=tag_dictionary_ids_sha,
        selector_version=selector_version,
        candidate_k_options=k_options,
        provisional_k=provisional_k,
        selected_k=selected_k,
        prompt_schema_version=prompt_schema_version,
        promotion_status=promotion_status,
    )
