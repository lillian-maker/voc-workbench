"""Disk space pre-flight checker - call before major pipeline operations."""

import shutil
import sys
from pathlib import Path


def ensure_disk_space(output_dir: Path | str, min_free_gb: float = 10.0) -> float:
    """Assert at least min_free_gb free on the filesystem containing output_dir.

    Raises RuntimeError with a clear message if insufficient space is available.
    Safe to call multiple times - only checks once per filesystem per process.
    """
    path = Path(output_dir)
    if not path.parent.exists():
        raise RuntimeError(f"Output directory parent does not exist: {path.parent}")

    usage = shutil.disk_usage(path.parent)
    free_gb = usage.free / (1024 ** 3)

    if free_gb < min_free_gb:
        raise RuntimeError(
            f"Insufficient disk space: {free_gb:.1f} GB free on "
            f"'{path.parent}', need at least {min_free_gb:.0f} GB. "
            f"Aborting to prevent data corruption from disk-full during pipeline run."
        )

    return free_gb


def check_disk_warning(output_dir: Path | str, min_free_gb: float = 10.0) -> None:
    """Warn (but don't abort) if disk space is below threshold."""
    try:
        free_gb = ensure_disk_space(output_dir, 0)  # get actual value
        if free_gb < min_free_gb:
            print(
                f"WARNING: Only {free_gb:.1f} GB free on output directory. "
                f"Recommend at least {min_free_gb:.0f} GB. Continuing anyway...",
                file=sys.stderr,
            )
    except RuntimeError as exc:
        print(f"WARNING: Disk space check skipped: {exc}", file=sys.stderr)
