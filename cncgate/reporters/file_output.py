"""Protect inputs and publish a completed UTF-8 report by its destination name."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory


class ReportOutputConflict(ValueError):
    """The chosen destination aliases a protected input or configuration file."""


def _resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except RuntimeError as exc:
        # Python 3.11/3.12 raise RuntimeError for circular symlinks.
        raise OSError("cannot resolve the report or protected file path") from exc


def _same_destination(destination: Path, source: Path) -> bool:
    if destination == _resolve(source):
        return True
    try:
        return destination.samefile(source)
    except FileNotFoundError:
        return False


def _protect(
    destination: Path, input_files: tuple[Path, ...], config_files: tuple[Path, ...]
) -> None:
    if any(_same_destination(destination, source) for source in input_files):
        raise ReportOutputConflict("Output path cannot overwrite the input file.")
    if any(_same_destination(destination, config) for config in config_files):
        raise ReportOutputConflict("Output path cannot overwrite the config file.")


def _writable_mode(destination: Path) -> int | None:
    """Check an existing report without truncating it or opening a special file."""
    try:
        info = destination.stat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode):
        raise OSError("report destination must be a regular file")
    # Verify prior write access; the ability to replace a directory entry alone is not enough.
    flags = os.O_WRONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(destination, flags)
    try:
        return os.fstat(fd).st_mode & 0o777
    finally:
        os.close(fd)


def write_report(
    path: Path, text: str, *, input_files: tuple[Path, ...], config_files: tuple[Path, ...] = ()
) -> None:
    """Write or replace a complete report; leave a valid destination symlink intact."""
    destination = _resolve(path)
    _protect(destination, input_files, config_files)
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = _writable_mode(destination)

    # A private directory inside the destination directory keeps staging on the same
    # filesystem, without changing the usual process umask for a newly created report.
    with TemporaryDirectory(
        prefix=".cncgate-", dir=destination.parent, ignore_cleanup_errors=True
    ) as scratch:
        staged = Path(scratch) / "report.tmp"
        staged.write_text(text, encoding="utf-8")
        if mode is not None:
            staged.chmod(mode)
        if _resolve(path) != destination:
            raise OSError("report destination changed before replacement")
        _protect(destination, input_files, config_files)
        staged.replace(destination)
