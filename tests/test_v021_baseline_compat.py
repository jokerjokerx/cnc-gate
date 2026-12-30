"""Verify frozen v0.2.1 contracts, allowing only an explicit candidate version change."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from cncgate import __version__
from cncgate.cli import main
from cncgate.reporters.provenance import valid_provenance

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE_DIR = Path(__file__).resolve().parent / "fixtures" / "baseline_v021"
EXAMPLES_DIR = REPO_ROOT / "examples"


def test_baseline_v021_fixture_checksums() -> None:
    sums_path = BASELINE_DIR / "SHA256SUMS"
    assert sums_path.exists()
    entries = [
        line.strip().split("  ", 1) for line in sums_path.read_text("utf-8").splitlines() if line
    ]
    assert len(entries) == 4
    for expected_hash, filename in entries:
        target = BASELINE_DIR / filename
        assert target.exists(), f"Missing frozen fixture: {filename}"
        actual_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        assert actual_hash == expected_hash, f"Checksum mismatch for {filename}"


def _assert_candidate_report_matches(actual, frozen):
    # Version is intentionally bumped: old reports are not relabeled on disk.
    assert __version__ == "0.3.0rc1"
    assert actual["provenance"]["checker_version"] == __version__
    assert frozen["provenance"]["checker_version"] == "0.2.1"
    assert actual == {
        **frozen,
        "provenance": {**frozen["provenance"], "checker_version": __version__},
    }


def test_v021_profile_json_matches_frozen_snapshot(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["profile", "--format", "json"]) == 0
    captured = capsys.readouterr()
    assert not captured.err
    actual = json.loads(captured.out)
    frozen = json.loads((BASELINE_DIR / "profile.json").read_text("utf-8"))
    _assert_candidate_report_matches(actual, frozen)
    assert valid_provenance(actual["provenance"])
    assert actual["provenance"]["schema"] == 1


def test_v021_check_safe_part_matches_frozen_snapshot(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    safe_nc = EXAMPLES_DIR / "safe_part.nc"
    assert main(["check", str(safe_nc), "--format", "json"]) == 0
    captured = capsys.readouterr()
    assert not captured.err
    actual = json.loads(captured.out)
    frozen = json.loads((BASELINE_DIR / "check_safe_part.json").read_text("utf-8"))
    _assert_candidate_report_matches(actual, frozen)
    assert valid_provenance(actual["provenance"])


def test_v021_check_unsafe_part_counts_only_matches_frozen_snapshot(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    unsafe_nc = EXAMPLES_DIR / "unsafe_part.nc"
    assert main(["check", str(unsafe_nc), "--format", "json", "--counts-only"]) == 1
    captured = capsys.readouterr()
    assert not captured.err
    actual = json.loads(captured.out)
    frozen = json.loads((BASELINE_DIR / "check_unsafe_part_counts.json").read_text("utf-8"))
    _assert_candidate_report_matches(actual, frozen)
    assert valid_provenance(actual["provenance"])


def test_v021_check_arc_overtravel_sarif_matches_frozen_snapshot(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    arc_nc = tmp_path / "arc_overtravel.nc"
    arc_nc.write_text((EXAMPLES_DIR / "arc_overtravel.nc").read_text("utf-8"), encoding="utf-8")
    assert main(["check", "arc_overtravel.nc", "--dialect", "linuxcnc", "--format", "sarif"]) == 1
    captured = capsys.readouterr()
    assert not captured.err
    actual = json.loads(captured.out)
    frozen = json.loads((BASELINE_DIR / "check_arc_overtravel_linuxcnc.sarif").read_text("utf-8"))
    actual_driver = actual["runs"][0]["tool"]["driver"]
    frozen_driver = frozen["runs"][0]["tool"]["driver"]
    assert __version__ == "0.3.0rc1"
    assert actual_driver["version"] == __version__
    assert frozen_driver["version"] == "0.2.1"
    # Only the declared tool version is expected to differ.
    frozen_driver["version"] = __version__
    assert actual == frozen


def test_v021_version_flag(capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])
    assert exc_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"cncgate {__version__}"


def test_v021_exit_codes_check_profile_compare(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)

    # check: 0 (clean), 1 (error / missing file), 2 (warning-only)
    clean_nc = tmp_path / "clean.nc"
    clean_nc.write_text("G90 G21\nG00 Z50\nM30\n", encoding="utf-8")
    assert main(["check", str(clean_nc), "--format", "json", "--out", "clean.json"]) == 0

    warn_nc = tmp_path / "warn_only.nc"
    warn_nc.write_text("G90 G21\nG00 Z10\nG00 X10 Y10\nM30\n", encoding="utf-8")
    assert main(["check", str(warn_nc), "--format", "json", "--out", "warn.json"]) == 2

    err_nc = tmp_path / "err.nc"
    err_nc.write_text("?invalid_token\n", encoding="utf-8")
    assert main(["check", str(err_nc), "--format", "json", "--out", "err.json"]) == 1
    assert main(["check", "does_not_exist.nc"]) == 1
    capsys.readouterr()

    # profile: 0 (valid), 2 (missing explicit config)
    assert main(["profile", "--format", "json"]) == 0
    assert main(["profile", "--config", "missing.toml", "--format", "json"]) == 2
    capsys.readouterr()

    # compare: 0 (no increase), 1 (increase), 2 (provenance/JSON/output conflict)
    assert (
        main(["compare", "clean.json", "clean.json", "--require-provenance", "--format", "json"])
        == 0
    )
    assert (
        main(
            [
                "compare",
                "clean.json",
                "err.json",
                "--require-provenance",
                "--increases-only",
                "--format",
                "json",
            ]
        )
        == 1
    )
    assert main(["compare", "clean.json", "err.json", "--out", "clean.json"]) == 2
    capsys.readouterr()
