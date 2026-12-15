"""Release-pinned golden answers for the message-level demo (Wave 1 T18).

A demo answer is only trustworthy if it names the exact generation it was
computed from. The query index already pins ``data_as_of_utc`` and a release
token, but ``release_id``/``data_as_of`` alone are frozen facts shared by many
generations: two different indexes can carry the same ``release_id`` while
their bytes, bindings and run id differ. This module therefore pins:

* ``release_id`` + ``release_token`` (pointer digest + manifest digest),
* ``manifest_sha256`` and ``base_dataset_version``,
* ``data_as_of_utc`` and ``collector_run_id``,
* the index schema version and a *logical* digest over meta/posts/bindings/
  comments (file bytes are not stable across VACUUM, the logical content is).

The static cases file (``quality/echo-agent-golden-answer-cases-v1.json``)
carries semantics only — binding level, entity ids, governance reason, reply
fragments. It deliberately carries no counts: a count is a property of one
generation, not a contract, and hardcoding it would bless a stale release.

Design rules:

* local-only: no network, no Feishu, no production writes;
* building never touches the query log or ``generate_agent_reply``; the reply
  text comes from the pure ``reply_engine._format_query_answer`` renderer;
* windows are anchored to the index's ``data_as_of_utc``, never to wall clock,
  so "本周" means the release week on every run;
* failures are typed by ``GoldenAnswerError.code`` so the CLIs can separate
  "this release is wrong" (exit 1) from "cannot evaluate" (exit 2).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Mapping

from .intent_slots import build_query_plan, parse_intent_slots
from .query_service import DEFAULT_LEDGER, query_entity
from .reply_engine import _format_query_answer

SNAPSHOT_SCHEMA_VERSION = "echo_agent_golden_answer_set_v1"
CASES_SCHEMA_VERSION = "echo_agent_golden_answer_cases_v1"
INDEX_SCHEMA_VERSION = "echo_agent_query_index_v1"
WINDOW_ANCHOR = "data_as_of_utc"

RELEASE_KEYS = (
    "release_id",
    "release_token",
    "manifest_sha256",
    "base_dataset_version",
    "data_as_of_utc",
    "collector_run_id",
    "index_schema_version",
    "logical_index_digest",
)

LEVELS = frozenset({"spu_exact", "product_family", "category", "unavailable"})
EXPECT_KEYS = frozenset(
    {"level", "family_id", "spu_id", "category_id", "governance_reason", "note_contains"}
)
ANSWER_KEYS = frozenset(
    {"level", "family_id", "spu_id", "category_id", "governance_reason"}
)
DOCUMENT_KEYS = frozenset({"schema_version", "window_anchor", "description", "cases"})
CASE_KEYS = frozenset({"case_id", "question", "expect", "reply_must_contain"})
PLAN_KINDS = frozenset({"entity_query", "topic_query", "general"})

_TOKEN_RE = re.compile(r"^[0-9a-f]{16}:[0-9a-f]{16}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CASE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,63}$")
# Counts are generation facts, not semantics. Digits that describe binding
# volume ("3 条", "50/850") are rejected in reply fragments; entity ids such as
# SPU000168 remain legal.
_COUNT_SMELL_RE = re.compile(r"\d+\s*(?:帖|条|篇|评|个|%)|\d+\s*/\s*\d+")

_TABLE_ORDER = (
    (
        "meta",
        "key",
    ),
    ("posts", "post_id"),
    (
        "post_bindings",
        "post_id, binding_level, exact_spu_id, product_family_id, category_id, "
        "governance_status, match_type, governance_reason",
    ),
    ("comments", "comment_id"),
)

# Codes the verify CLI reports with exit 2; everything else is a breach (1).
UNEVALUABLE_CODES = frozenset({"golden_release_unevaluable"})


class GoldenAnswerError(RuntimeError):
    """A typed golden-answer failure.

    ``code`` is stable and machine-readable; ``details`` carries the diff, so
    an operator can see which field drifted without parsing prose.
    """

    def __init__(
        self, code: str, message: str, details: Mapping[str, Any] | None = None
    ) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.details = dict(details or {})


def canonical_bytes(value: object) -> bytes:
    """Sorted, compact JSON with a trailing newline (same as build receipts)."""
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode("utf-8")


def _normalise(value: object) -> Any:
    """Round-trip through canonical JSON so tuples, dict order and ints match."""
    return json.loads(canonical_bytes(value))


def _digest(value: object) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def _validate_ledger_document(document: object, path: Path) -> None:
    """Mirror ``query_service._load_ledger_cached``'s structural contract.

    ``query_service`` treats an unreadable or malformed ledger as ``None`` and
    silently falls back to static category aliases, losing governance blocks.
    Hashing such a file would pin it as provenance for answers it never
    produced, so the golden layer refuses it instead.
    """

    def reject(reason: str) -> None:
        raise GoldenAnswerError(
            "golden_release_unevaluable",
            f"product-entity ledger {path} is unusable: {reason}",
        )

    if not isinstance(document, dict):
        reject("not a JSON object")
    categories = document.get("categories")
    families = document.get("families")
    spus = document.get("exact_spu_ledger")
    if not isinstance(categories, list) or not isinstance(families, list) or not isinstance(
        spus, list
    ):
        reject("categories/families/exact_spu_ledger must be lists")
    for entry in categories:
        if not isinstance(entry, dict) or not isinstance(entry.get("category_id"), str):
            reject("category entry is missing a string category_id")
    for entry in families:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("family_id"), str)
            or not isinstance(entry.get("category_id"), str)
        ):
            reject("family entry is missing string family_id/category_id")
    for entry in spus:
        if (
            not isinstance(entry, dict)
            or not isinstance(entry.get("spu_id"), str)
            or not isinstance(entry.get("family_id"), str)
        ):
            reject("exact_spu_ledger entry is missing string spu_id/family_id")


def _ledger_digest(ledger_path: str | Path | None) -> str:
    """Hash the governed product-entity ledger the answers were resolved with.

    A missing ledger is not a benign fallback here: ``query_service`` would
    silently switch to static category aliases and lose governance blocks, so
    the golden build must refuse instead of pinning an answer nobody's ledger
    produced. The same applies to a readable but malformed ledger.
    """
    path = Path(ledger_path) if ledger_path is not None else DEFAULT_LEDGER
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise GoldenAnswerError(
            "golden_release_unevaluable", f"cannot read product-entity ledger {path}: {exc}"
        ) from exc
    try:
        document = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GoldenAnswerError(
            "golden_release_unevaluable",
            f"product-entity ledger {path} is not valid UTF-8 JSON: {exc}",
        ) from exc
    _validate_ledger_document(document, path)
    return hashlib.sha256(payload).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _atomic_write(path: Path, payload: bytes, *, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        with open(temporary, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _load_json(path: str | Path, *, code: str) -> Any:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise GoldenAnswerError(code, f"cannot read {path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise GoldenAnswerError(code, f"{path} is not valid UTF-8: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise GoldenAnswerError(code, f"invalid JSON in {path}: {exc}") from exc


def _parse_utc(value: object, *, field: str, code: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise GoldenAnswerError(code, f"{field} must be a non-empty ISO-8601 string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise GoldenAnswerError(code, f"{field} is not ISO-8601: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise GoldenAnswerError(code, f"{field} must carry a UTC offset: {value!r}")
    return parsed.astimezone(timezone.utc)


def _utc_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _now_utc_z() -> str:
    return _utc_z(datetime.now(timezone.utc))


@dataclass(frozen=True)
class IndexIdentity:
    """The generation an index was built from, as pinned by its meta table."""

    release_id: str
    release_token: str
    manifest_sha256: str
    base_dataset_version: str
    data_as_of_utc: str
    collector_run_id: str
    index_schema_version: str
    logical_index_digest: str

    def to_dict(self) -> dict[str, str]:
        return {key: getattr(self, key) for key in RELEASE_KEYS}

    @classmethod
    def from_dict(cls, payload: Mapping[str, object]) -> "IndexIdentity":
        missing = sorted(key for key in RELEASE_KEYS if not payload.get(key))
        if missing:
            raise GoldenAnswerError(
                "golden_schema_invalid",
                "release block is missing fields",
                {"missing": missing},
            )
        return cls(**{key: str(payload[key]) for key in RELEASE_KEYS})


def _file_stamp(index_path: str | Path) -> tuple[int, int, int, int]:
    """Physical identity of the index file, used to detect a mid-run swap."""
    stat = Path(index_path).stat()
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)


def _confirm_unchanged(
    index_path: str | Path,
    identity: IndexIdentity,
    stamp: tuple[int, int, int, int],
    *,
    stage: str,
) -> None:
    """Fail closed if the index was replaced while answers were computed.

    Per-case queries open their own connections by path, so a pipeline swap can
    otherwise mix generations inside one build/verify. The stamp catches a
    physical replacement; the identity re-read catches an in-place rewrite.
    """
    try:
        current_stamp = _file_stamp(index_path)
        current = read_index_identity(index_path)
    except OSError as exc:
        raise GoldenAnswerError(
            "golden_index_mismatch",
            f"query index disappeared {stage}: {index_path}: {exc}",
        ) from exc
    if current_stamp != stamp or current != identity:
        raise GoldenAnswerError(
            "golden_index_mismatch",
            f"query index changed {stage}",
            {
                "pinned": identity.to_dict(),
                "actual": current.to_dict(),
                "stamp_changed": current_stamp != stamp,
            },
        )


def _read_meta(connection: sqlite3.Connection) -> dict[str, str]:
    return {str(key): str(value) for key, value in connection.execute("SELECT key, value FROM meta")}


def _logical_digest(connection: sqlite3.Connection) -> str:
    """Hash the semantic index content, not the SQLite file bytes.

    FTS tables are derived from the base rows and are intentionally excluded —
    they can be rebuilt without changing any answer. Every other table is read
    in a fixed order so the digest is stable across runs and VACUUM.
    """
    digest = hashlib.sha256()
    for table, order_by in _TABLE_ORDER:
        cursor = connection.execute(f"SELECT * FROM {table} ORDER BY {order_by}")
        columns = [description[0] for description in cursor.description]
        digest.update(f"table:{table}\n".encode("utf-8"))
        digest.update(
            json.dumps(columns, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        digest.update(b"\n")
        for row in cursor:
            digest.update(
                json.dumps(
                    list(row), ensure_ascii=False, separators=(",", ":"), default=str
                ).encode("utf-8")
            )
            digest.update(b"\n")
    return digest.hexdigest()


def logical_index_digest(index_path: str | Path) -> str:
    """Public helper: logical digest of one index file (read-only)."""
    path = Path(index_path)
    if not path.is_file():
        raise GoldenAnswerError(
            "golden_release_unevaluable", f"query index not found: {path}"
        )
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise GoldenAnswerError(
            "golden_release_unevaluable", f"cannot open query index {path}: {exc}"
        ) from exc
    try:
        return _logical_digest(connection)
    except sqlite3.Error as exc:
        raise GoldenAnswerError(
            "golden_release_unevaluable", f"cannot read query index {path}: {exc}"
        ) from exc
    finally:
        connection.close()


def read_index_identity(index_path: str | Path) -> IndexIdentity:
    """Read and validate the release identity of a query index."""
    path = Path(index_path)
    if not path.is_file():
        raise GoldenAnswerError(
            "golden_release_unevaluable", f"query index not found: {path}"
        )
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        raise GoldenAnswerError(
            "golden_release_unevaluable", f"cannot open query index {path}: {exc}"
        ) from exc
    try:
        meta = _read_meta(connection)
        digest = _logical_digest(connection)
    except sqlite3.Error as exc:
        raise GoldenAnswerError(
            "golden_release_unevaluable", f"cannot read query index {path}: {exc}"
        ) from exc
    finally:
        connection.close()

    schema_version = meta.get("schema_version") or ""
    if schema_version != INDEX_SCHEMA_VERSION:
        raise GoldenAnswerError(
            "golden_release_unevaluable",
            f"unsupported index schema {schema_version!r}",
            {"expected": INDEX_SCHEMA_VERSION, "actual": schema_version},
        )

    required = {
        "release_id": meta.get("release_id"),
        "release_token": meta.get("release_token"),
        "manifest_sha256": meta.get("manifest_sha256"),
        "base_dataset_version": meta.get("base_dataset_version"),
        "data_as_of_utc": meta.get("data_as_of_utc"),
        "collector_run_id": meta.get("collector_run_id"),
    }
    missing = sorted(key for key, value in required.items() if not value)
    if missing:
        raise GoldenAnswerError(
            "golden_release_unevaluable",
            "index meta is missing required keys",
            {"missing": missing},
        )

    release_token = str(required["release_token"])
    if not _TOKEN_RE.fullmatch(release_token):
        raise GoldenAnswerError(
            "golden_release_unevaluable",
            f"release_token has the wrong shape: {release_token!r}",
        )
    _parse_utc(
        required["data_as_of_utc"],
        field="data_as_of_utc",
        code="golden_release_unevaluable",
    )

    return IndexIdentity(
        release_id=str(required["release_id"]),
        release_token=release_token,
        manifest_sha256=str(required["manifest_sha256"]),
        base_dataset_version=str(required["base_dataset_version"]),
        data_as_of_utc=str(required["data_as_of_utc"]),
        collector_run_id=str(required["collector_run_id"]),
        index_schema_version=schema_version,
        logical_index_digest=digest,
    )


def validate_cases_document(document: object) -> list[dict[str, Any]]:
    """Validate the static cases contract and return normalised cases."""
    if not isinstance(document, dict):
        raise GoldenAnswerError("golden_schema_invalid", "cases document must be an object")
    unknown = sorted(set(document) - DOCUMENT_KEYS)
    if unknown:
        raise GoldenAnswerError(
            "golden_schema_invalid",
            "cases document has unknown keys (counts are not a contract)",
            {"unknown": unknown},
        )
    if document.get("schema_version") != CASES_SCHEMA_VERSION:
        raise GoldenAnswerError(
            "golden_schema_invalid",
            f"cases schema_version must be {CASES_SCHEMA_VERSION!r}",
            {"actual": document.get("schema_version")},
        )
    if document.get("window_anchor") != WINDOW_ANCHOR:
        raise GoldenAnswerError(
            "golden_schema_invalid",
            f"window_anchor must be {WINDOW_ANCHOR!r}",
            {"actual": document.get("window_anchor")},
        )
    raw_cases = document.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise GoldenAnswerError("golden_schema_invalid", "cases must be a non-empty list")

    cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_cases):
        if not isinstance(raw, dict):
            raise GoldenAnswerError(
                "golden_schema_invalid", f"case #{index} must be an object"
            )
        unknown = sorted(set(raw) - CASE_KEYS)
        if unknown:
            raise GoldenAnswerError(
                "golden_schema_invalid",
                f"case #{index} has unknown keys (counts are not a contract)",
                {"unknown": unknown},
            )
        case_id = raw.get("case_id")
        if not isinstance(case_id, str) or not _CASE_ID_RE.fullmatch(case_id):
            raise GoldenAnswerError(
                "golden_schema_invalid", f"case #{index} has an invalid case_id"
            )
        if case_id in seen:
            raise GoldenAnswerError(
                "golden_schema_invalid", f"duplicate case_id: {case_id}"
            )
        seen.add(case_id)

        question = raw.get("question")
        if not isinstance(question, str) or not question.strip():
            raise GoldenAnswerError(
                "golden_schema_invalid", f"{case_id}: question must be non-empty"
            )
        expect = raw.get("expect")
        if not isinstance(expect, dict):
            raise GoldenAnswerError(
                "golden_schema_invalid", f"{case_id}: expect must be an object"
            )
        unknown = sorted(set(expect) - EXPECT_KEYS)
        if unknown:
            raise GoldenAnswerError(
                "golden_schema_invalid",
                f"{case_id}: unknown expect keys (counts are not a contract)",
                {"unknown": unknown},
            )
        level = expect.get("level")
        if not isinstance(level, str) or level not in LEVELS:
            raise GoldenAnswerError(
                "golden_schema_invalid", f"{case_id}: expect.level is invalid"
            )
        for key in ("family_id", "spu_id", "category_id", "governance_reason"):
            value = expect.get(key)
            if value is not None and not isinstance(value, str):
                raise GoldenAnswerError(
                    "golden_schema_invalid", f"{case_id}: expect.{key} must be a string or null"
                )
        if "note_contains" in expect and (
            not isinstance(expect["note_contains"], str) or not expect["note_contains"]
        ):
            raise GoldenAnswerError(
                "golden_schema_invalid", f"{case_id}: expect.note_contains must be non-empty"
            )

        fragments = raw.get("reply_must_contain")
        if (
            not isinstance(fragments, list)
            or not fragments
            or any(not isinstance(item, str) or not item for item in fragments)
        ):
            raise GoldenAnswerError(
                "golden_schema_invalid",
                f"{case_id}: reply_must_contain must be a non-empty list of strings",
            )
        for fragment in fragments:
            if _COUNT_SMELL_RE.search(fragment):
                raise GoldenAnswerError(
                    "golden_schema_invalid",
                    f"{case_id}: reply fragment carries a binding count",
                    {"fragment": fragment},
                )

        cases.append(
            {
                "case_id": case_id,
                "question": question.strip(),
                "expect": dict(expect),
                "reply_must_contain": tuple(fragments),
            }
        )
    return cases


def _build_case_records(
    *,
    index_path: str | Path,
    ledger_path: str | Path | None,
    cases: list[dict[str, Any]],
    anchor_utc: str,
) -> list[dict[str, Any]]:
    anchor = _parse_utc(anchor_utc, field="window anchor", code="golden_release_unevaluable")
    records: list[dict[str, Any]] = []
    for case in cases:
        case_id = case["case_id"]
        try:
            slots = parse_intent_slots(
                case["question"], now=anchor, ledger_path=ledger_path
            )
            plan = build_query_plan(case["question"], slots)
        except GoldenAnswerError:
            raise
        except Exception as exc:  # missing brand registry, unparsable config, ...
            raise GoldenAnswerError(
                "golden_release_unevaluable",
                f"{case_id}: cannot build a query plan: {exc}",
            ) from exc
        if plan.kind == "topic_query":
            # TopicAnswer has a different shape and no golden renderer. Refuse
            # explicitly instead of letting the entity-only formatter crash or
            # silently pin answers for a plan this contract does not cover.
            raise GoldenAnswerError(
                "golden_semantics_drift",
                f"{case_id}: question routes to a topic query "
                f"({plan.query!r}); golden cases support entity/general plans only",
                {"plan_kind": plan.kind, "topic": plan.query},
            )
        plan_document = {
            "kind": plan.kind,
            "query": plan.query,
            "kwargs": _normalise(plan.kwargs),
            "unsupported_slots": list(plan.unsupported_slots),
        }
        try:
            answer = _execute_plan(plan, index_path=index_path, ledger_path=ledger_path)
        except GoldenAnswerError:
            raise
        except Exception as exc:  # query failure means this release cannot be evaluated
            raise GoldenAnswerError(
                "golden_release_unevaluable",
                f"{case_id}: query failed against the pinned index: {exc}",
            ) from exc

        answer_document = _normalise(answer.to_dict())
        _assert_expectations(case, answer_document)

        reply_text = _format_query_answer(answer)
        missing = [fragment for fragment in case["reply_must_contain"] if fragment not in reply_text]
        if missing:
            raise GoldenAnswerError(
                "golden_semantics_drift",
                f"{case_id}: reply is missing asserted fragments",
                {"missing": missing},
            )

        records.append(
            {
                "case_id": case_id,
                "question": case["question"],
                "plan": plan_document,
                "answer": answer_document,
                "reply_text": reply_text,
                "reply_sha256": _sha256_text(reply_text),
            }
        )
    return records


def _execute_plan(plan, *, index_path: str | Path, ledger_path: str | Path | None):
    if plan.kind == "topic_query":
        raise GoldenAnswerError(
            "golden_semantics_drift",
            "topic plans are outside the golden cases contract",
            {"topic": plan.query},
        )
    kwargs = dict(plan.kwargs)
    return query_entity(
        plan.query,
        index_path,
        window=kwargs.get("window"),
        ledger_path=ledger_path,
    )


def _assert_expectations(case: Mapping[str, Any], answer: Mapping[str, Any]) -> None:
    expect = case["expect"]
    differing: dict[str, Any] = {}
    for key in ANSWER_KEYS:
        if key in expect and answer.get(key) != expect[key]:
            differing[key] = {"expected": expect[key], "actual": answer.get(key)}
    if "note_contains" in expect and expect["note_contains"] not in str(answer.get("note", "")):
        differing["note_contains"] = {
            "expected": expect["note_contains"],
            "actual": answer.get("note", ""),
        }
    if differing:
        raise GoldenAnswerError(
            "golden_semantics_drift",
            f"{case['case_id']}: pinned semantics do not hold on this release",
            {"differing": differing},
        )


def build_golden_set(
    *,
    index_path: str | Path,
    cases_path: str | Path,
    ledger_path: str | Path | None = None,
    generated_at_utc: str | None = None,
    generated_by: str = "scripts/build_golden_answer_set.py",
) -> dict[str, Any]:
    """Build the release-pinned answer set from one index generation."""
    cases_document = _load_json(cases_path, code="golden_schema_invalid")
    cases = validate_cases_document(cases_document)
    identity = read_index_identity(index_path)
    stamp = _file_stamp(index_path)
    ledger_sha256 = _ledger_digest(ledger_path)
    records = _build_case_records(
        index_path=index_path,
        ledger_path=ledger_path,
        cases=cases,
        anchor_utc=identity.data_as_of_utc,
    )
    _confirm_unchanged(index_path, identity, stamp, stage="while the golden set was built")
    generated_at = (
        _utc_z(
            _parse_utc(
                generated_at_utc,
                field="generated_at_utc",
                code="golden_schema_invalid",
            )
        )
        if generated_at_utc
        else _now_utc_z()
    )
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "generated_by": generated_by,
        "generated_at_utc": generated_at,
        "window_anchor": WINDOW_ANCHOR,
        "cases_schema_version": CASES_SCHEMA_VERSION,
        "cases_digest": _digest(cases_document),
        "ledger_sha256": ledger_sha256,
        "release": identity.to_dict(),
        "case_count": len(records),
        "answers": records,
    }


def _validate_snapshot(snapshot: object) -> dict[str, Any]:
    if not isinstance(snapshot, dict):
        raise GoldenAnswerError("golden_schema_invalid", "snapshot must be an object")
    if snapshot.get("schema_version") != SNAPSHOT_SCHEMA_VERSION:
        raise GoldenAnswerError(
            "golden_schema_invalid",
            f"snapshot schema_version must be {SNAPSHOT_SCHEMA_VERSION!r}",
            {"actual": snapshot.get("schema_version")},
        )
    release = snapshot.get("release")
    if not isinstance(release, dict):
        raise GoldenAnswerError("golden_schema_invalid", "snapshot.release must be an object")
    for key in RELEASE_KEYS:
        value = release.get(key)
        if not isinstance(value, str) or not value:
            raise GoldenAnswerError(
                "golden_schema_invalid", f"snapshot.release.{key} is missing"
            )
    if not _TOKEN_RE.fullmatch(release["release_token"]):
        raise GoldenAnswerError("golden_schema_invalid", "snapshot release_token is malformed")
    if not _SHA256_RE.fullmatch(release["logical_index_digest"]):
        raise GoldenAnswerError(
            "golden_schema_invalid", "snapshot logical_index_digest is malformed"
        )
    _parse_utc(
        release["data_as_of_utc"],
        field="snapshot.release.data_as_of_utc",
        code="golden_schema_invalid",
    )
    if not isinstance(snapshot.get("cases_digest"), str) or not _SHA256_RE.fullmatch(
        str(snapshot.get("cases_digest"))
    ):
        raise GoldenAnswerError("golden_schema_invalid", "snapshot cases_digest is malformed")
    if snapshot.get("cases_schema_version") != CASES_SCHEMA_VERSION:
        raise GoldenAnswerError(
            "golden_schema_invalid", "snapshot cases_schema_version is malformed"
        )
    if snapshot.get("window_anchor") != WINDOW_ANCHOR:
        raise GoldenAnswerError("golden_schema_invalid", "snapshot window_anchor is malformed")
    if not isinstance(snapshot.get("ledger_sha256"), str) or not _SHA256_RE.fullmatch(
        str(snapshot.get("ledger_sha256"))
    ):
        raise GoldenAnswerError("golden_schema_invalid", "snapshot ledger_sha256 is malformed")
    if not isinstance(snapshot.get("generated_at_utc"), str) or not snapshot.get(
        "generated_at_utc"
    ):
        raise GoldenAnswerError("golden_schema_invalid", "snapshot generated_at_utc is missing")
    answers = snapshot.get("answers")
    if not isinstance(answers, list) or snapshot.get("case_count") != len(answers):
        raise GoldenAnswerError(
            "golden_schema_invalid", "snapshot case_count does not match answers"
        )
    for index, record in enumerate(answers):
        if not isinstance(record, dict):
            raise GoldenAnswerError(
                "golden_schema_invalid", f"snapshot answer #{index} must be an object"
            )
        for key in ("case_id", "question", "plan", "answer", "reply_text", "reply_sha256"):
            if key not in record:
                raise GoldenAnswerError(
                    "golden_schema_invalid", f"snapshot answer #{index} is missing {key}"
                )
        plan_kind = record["plan"].get("kind") if isinstance(record["plan"], dict) else None
        if not isinstance(plan_kind, str) or plan_kind not in PLAN_KINDS:
            raise GoldenAnswerError(
                "golden_schema_invalid", f"snapshot answer #{index} plan is malformed"
            )
        answer = record["answer"]
        answer_level = answer.get("level") if isinstance(answer, dict) else None
        if not isinstance(answer_level, str) or answer_level not in LEVELS:
            raise GoldenAnswerError(
                "golden_schema_invalid", f"snapshot answer #{index} answer is malformed"
            )
        if (
            answer.get("release_token") != release["release_token"]
            or answer.get("data_as_of_utc") != release["data_as_of_utc"]
        ):
            raise GoldenAnswerError(
                "golden_schema_invalid",
                f"snapshot answer #{index} does not belong to the pinned release",
            )
        if not _SHA256_RE.fullmatch(str(record.get("reply_sha256", ""))):
            raise GoldenAnswerError(
                "golden_schema_invalid", f"snapshot answer #{index} reply_sha256 is malformed"
            )
    return snapshot


def release_expectation_from_document(document: object) -> dict[str, str]:
    """Extract the release fields a served pointer or workbench lock pins.

    Two shapes are accepted:

    * a ``current-release.json`` pointer (``freshness`` + ``datasets``): the
      release token is recomputed from the canonical parsed pointer, exactly
      as ``scripts/build_query_index.py`` does;
    * a workbench lock (``pointer_sha256`` + ``run_id`` + ``datasets``): its
      pointer hash is over the served bytes, not canonical JSON, so only the
      generation-identifying fields are compared.
    """
    if not isinstance(document, dict):
        raise GoldenAnswerError(
            "golden_release_unevaluable", "release document must be an object"
        )
    datasets = document.get("datasets")
    freshness = document.get("freshness")
    if isinstance(freshness, dict) and isinstance(datasets, dict):
        base = datasets.get("base") or {}
        release_id = document.get("release_id")
        data_as_of = freshness.get("data_as_of_utc")
        run_id = freshness.get("collector_run_id")
        manifest = base.get("public_manifest_sha256") if isinstance(base, dict) else None
        fields = {
            "release_id": release_id,
            "data_as_of_utc": data_as_of,
            "collector_run_id": run_id,
            "manifest_sha256": manifest,
        }
        _require_expectation_fields(fields, shape="pointer")
        # Must match scripts/build_query_index.py exactly: sort_keys, compact
        # separators, default ensure_ascii, no trailing newline. This is NOT
        # build_receipt.canonical_bytes (which escapes differently and appends
        # a newline), so recomputing with that helper would false-positive on
        # any non-ASCII pointer field.
        token = hashlib.sha256(
            json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()[:16]
        return {
            "release_id": str(release_id),
            "release_token": f"{token}:{str(manifest)[:16]}",
            "manifest_sha256": str(manifest),
            "data_as_of_utc": str(data_as_of),
            "collector_run_id": str(run_id),
        }

    if "pointer_sha256" in document and "run_id" in document and isinstance(datasets, dict):
        base = datasets.get("base") or {}
        fields = {
            "release_id": document.get("release_id"),
            "data_as_of_utc": document.get("data_as_of_utc"),
            "collector_run_id": document.get("run_id"),
            "manifest_sha256": base.get("public_manifest_sha256")
            if isinstance(base, dict)
            else None,
        }
        _require_expectation_fields(fields, shape="workbench_lock")
        return {
            "release_id": str(fields["release_id"]),
            "manifest_sha256": str(fields["manifest_sha256"]),
            "data_as_of_utc": str(fields["data_as_of_utc"]),
            "collector_run_id": str(fields["collector_run_id"]),
        }

    raise GoldenAnswerError(
        "golden_release_unevaluable",
        "release document is neither a current-release pointer nor a workbench lock",
    )


def _require_expectation_fields(fields: Mapping[str, object], *, shape: str) -> None:
    missing = sorted(
        key for key, value in fields.items() if not isinstance(value, str) or not value
    )
    if missing:
        raise GoldenAnswerError(
            "golden_release_unevaluable",
            f"{shape} release document is missing fields",
            {"missing": missing},
        )


def check_release_expectation(
    identity: IndexIdentity,
    expectation: Mapping[str, str],
    *,
    source: str = "release document",
) -> None:
    """Fail closed when the index is not the generation the document names."""
    actual = identity.to_dict()
    differing = {
        key: {"expected": value, "actual": actual.get(key)}
        for key, value in expectation.items()
        if actual.get(key) != value
    }
    if differing:
        raise GoldenAnswerError(
            "golden_release_mismatch",
            f"index generation does not match {source}",
            {"differing": differing},
        )


def load_release_expectation(path: str | Path) -> dict[str, str]:
    """Load a pointer/lock file and return the release fields it pins."""
    document = _load_json(path, code="golden_release_unevaluable")
    return release_expectation_from_document(document)


def verify_golden_set(
    *,
    snapshot_path: str | Path,
    index_path: str | Path,
    cases_path: str | Path,
    ledger_path: str | Path | None = None,
    require_release_path: str | Path | None = None,
) -> dict[str, Any]:
    """Recompute every answer and compare it with the pinned snapshot."""
    snapshot = _load_json(snapshot_path, code="golden_schema_invalid")
    _validate_snapshot(snapshot)
    cases_document = _load_json(cases_path, code="golden_schema_invalid")
    cases = validate_cases_document(cases_document)

    if snapshot["cases_digest"] != _digest(cases_document):
        raise GoldenAnswerError(
            "golden_semantics_drift",
            "cases file changed since the snapshot was built",
        )
    pinned_roster = [record["case_id"] for record in snapshot["answers"]]
    case_roster = [case["case_id"] for case in cases]
    if pinned_roster != case_roster:
        raise GoldenAnswerError(
            "golden_case_roster_mismatch",
            "case roster differs from the snapshot",
            {"pinned": pinned_roster, "cases": case_roster},
        )

    identity = read_index_identity(index_path)
    stamp = _file_stamp(index_path)
    # Run the release-identity preflight before ledger/answer evaluation: a
    # foreign lock must stay exit 1 golden_release_mismatch even when the rest
    # of the verification cannot be evaluated (missing ledger, bad query row).
    release_checked = False
    if require_release_path is not None:
        document = _load_json(require_release_path, code="golden_release_unevaluable")
        expectation = release_expectation_from_document(document)
        check_release_expectation(
            identity, expectation, source=f"release document {require_release_path}"
        )
        release_checked = True

    differences = {
        key: {"pinned": snapshot["release"].get(key), "actual": identity.to_dict().get(key)}
        for key in RELEASE_KEYS
        if snapshot["release"].get(key) != identity.to_dict().get(key)
    }
    if differences:
        raise GoldenAnswerError(
            "golden_index_mismatch",
            "index generation differs from the pinned release",
            {"differing": differences},
        )

    ledger_sha256 = _ledger_digest(ledger_path)
    if snapshot["ledger_sha256"] != ledger_sha256:
        raise GoldenAnswerError(
            "golden_ledger_mismatch",
            "product-entity ledger differs from the one pinned in the snapshot",
            {
                "pinned": snapshot["ledger_sha256"],
                "actual": ledger_sha256,
            },
        )

    rebuilt = _build_case_records(
        index_path=index_path,
        ledger_path=ledger_path,
        cases=cases,
        anchor_utc=identity.data_as_of_utc,
    )
    for pinned, fresh in zip(snapshot["answers"], rebuilt):
        case_id = pinned["case_id"]
        if pinned.get("question") != fresh["question"]:
            raise GoldenAnswerError(
                "golden_answer_drift", f"{case_id}: question drifted from the cases file"
            )
        if _normalise(pinned["plan"]) != _normalise(fresh["plan"]):
            raise GoldenAnswerError(
                "golden_answer_drift",
                f"{case_id}: resolved query plan drifted",
                {"pinned": pinned["plan"], "actual": fresh["plan"]},
            )
        if _normalise(pinned["answer"]) != _normalise(fresh["answer"]):
            raise GoldenAnswerError(
                "golden_answer_drift",
                f"{case_id}: answer drifted from the pinned release",
            )
        if (
            pinned.get("reply_text") != fresh["reply_text"]
            or pinned.get("reply_sha256") != fresh["reply_sha256"]
        ):
            raise GoldenAnswerError(
                "golden_answer_drift", f"{case_id}: reply text or digest drifted"
            )

    _confirm_unchanged(
        index_path, identity, stamp, stage="while the golden set was verified"
    )

    checks = [
        "snapshot_schema",
        "cases_digest",
        "case_roster",
        "index_identity",
        "ledger_digest",
        "answers",
        "reply_digests",
    ]
    if release_checked:
        checks.append("release_expectation")

    return {
        "ok": True,
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "case_count": len(rebuilt),
        "release": identity.to_dict(),
        "checks": checks,
    }


def write_snapshot(path: str | Path, snapshot: Mapping[str, Any]) -> bytes:
    """Atomically write a snapshot; returns the exact bytes written."""
    payload = canonical_bytes(snapshot)
    _atomic_write(Path(path), payload)
    return payload
