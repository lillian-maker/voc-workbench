from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat

from reddit_voc.models import RawCapture


_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_FORMAT_EXTENSIONS = {
    "html": "html",
    "json": "json",
    "text": "txt",
}


class RawArtifactError(ValueError):
    pass


@dataclass(frozen=True)
class PersistedRawArtifact:
    path: Path
    relative_path: PurePosixPath
    sha256: str
    bytes: int
    write_status: str


def _safe_id(value: object, label: str) -> str:
    if not isinstance(value, str) or _SAFE_ID.fullmatch(value) is None:
        raise RawArtifactError(f"{label} is invalid")
    return value


def _fsync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _private_directory(path: Path, *, label: str) -> None:
    if path.exists() or path.is_symlink():
        metadata = path.lstat()
        if (not stat.S_ISDIR(metadata.st_mode)
                or stat.S_IMODE(metadata.st_mode) != 0o700):
            raise RawArtifactError(f"{label} is unsafe")
        # A previous creation may have failed before its parent was durable.
        _fsync_directory(path.parent)
        return
    path.mkdir(parents=True, mode=0o700)
    metadata = path.lstat()
    if (not stat.S_ISDIR(metadata.st_mode)
            or stat.S_IMODE(metadata.st_mode) != 0o700):
        # Retain the unexpected directory rather than chmodding a path that may
        # have been replaced after mkdir.
        raise RawArtifactError(f"{label} is unsafe")
    _fsync_directory(path.parent)


def persist_raw_artifact(
    root: Path | str,
    capture: RawCapture,
    payload: bytes,
) -> PersistedRawArtifact:
    if not isinstance(payload, bytes):
        raise RawArtifactError("raw payload must be bytes")
    run_id = _safe_id(capture.run_id, "run_id")
    raw_capture_id = _safe_id(capture.raw_capture_id, "raw_capture_id")
    extension = _FORMAT_EXTENSIONS.get(capture.payload_format)
    if extension is None:
        raise RawArtifactError("raw payload format unsupported")
    digest = hashlib.sha256(payload).hexdigest()
    if capture.raw_payload_hash != "sha256:" + digest:
        raise RawArtifactError("raw payload hash mismatch")

    raw_root = Path(root)
    _private_directory(raw_root, label="raw artifact root")
    run_root = raw_root / run_id
    _private_directory(run_root, label="raw artifact run directory")
    relative_path = PurePosixPath(run_id) / f"{raw_capture_id}.{extension}"
    output = run_root / f"{raw_capture_id}.{extension}"

    if output.exists() or output.is_symlink():
        metadata = output.lstat()
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                or stat.S_IMODE(metadata.st_mode) != 0o600):
            raise RawArtifactError("raw artifact immutable collision")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        descriptor = os.open(output, flags)
        try:
            held = os.fstat(descriptor)
            if (not stat.S_ISREG(held.st_mode) or held.st_nlink != 1
                    or stat.S_IMODE(held.st_mode) != 0o600
                    or (held.st_dev, held.st_ino) != (metadata.st_dev, metadata.st_ino)):
                raise RawArtifactError("raw artifact immutable collision")
            with os.fdopen(descriptor, "rb", closefd=False) as handle:
                existing = handle.read()
            if existing != payload:
                raise RawArtifactError("raw artifact immutable collision")
            os.fsync(descriptor)
            _fsync_directory(run_root)
            try:
                after = os.fstat(descriptor)
                named = output.lstat()
            except OSError as exc:
                raise RawArtifactError("raw artifact immutable collision") from exc
            if (not stat.S_ISREG(named.st_mode) or named.st_nlink != 1
                    or stat.S_IMODE(named.st_mode) != 0o600
                    or (named.st_dev, named.st_ino) != (held.st_dev, held.st_ino)
                    or (after.st_dev, after.st_ino, after.st_nlink, after.st_mode,
                        after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                    != (held.st_dev, held.st_ino, held.st_nlink, held.st_mode,
                        held.st_size, held.st_mtime_ns, held.st_ctime_ns)):
                raise RawArtifactError("raw artifact immutable collision")
        finally:
            os.close(descriptor)
        return PersistedRawArtifact(
            path=output,
            relative_path=relative_path,
            sha256=digest,
            bytes=len(payload),
            write_status="no_change",
        )

    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(output, flags, 0o600)
    # On any write or fsync error the named file may contain partial or fully
    # written bytes. Retain it for reconciliation instead of deleting by path.
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w+b", closefd=False) as handle:
            handle.write(payload)
            handle.flush()
            held = os.fstat(descriptor)
            handle.seek(0)
            if handle.read() != payload:
                raise RawArtifactError("raw artifact immutable collision")
            os.fsync(descriptor)
        _fsync_directory(run_root)
        try:
            after = os.fstat(descriptor)
            named = output.lstat()
        except OSError as exc:
            raise RawArtifactError("raw artifact immutable collision") from exc
        if (not stat.S_ISREG(named.st_mode) or named.st_nlink != 1
                or stat.S_IMODE(named.st_mode) != 0o600
                or (named.st_dev, named.st_ino) != (held.st_dev, held.st_ino)
                or (after.st_dev, after.st_ino, after.st_nlink, after.st_mode,
                    after.st_size, after.st_mtime_ns, after.st_ctime_ns)
                != (held.st_dev, held.st_ino, held.st_nlink, held.st_mode,
                    held.st_size, held.st_mtime_ns, held.st_ctime_ns)):
            raise RawArtifactError("raw artifact immutable collision")
    finally:
        os.close(descriptor)
    return PersistedRawArtifact(
        path=output,
        relative_path=relative_path,
        sha256=digest,
        bytes=len(payload),
        write_status="created",
    )
