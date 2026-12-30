"""Tests for CG-304 opt-in Report v2, redaction, require-profile, and v1/v2 compare."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cncgate.cli import main
from cncgate.service import CAPABILITY_REVISION, RULESET_REVISION

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_v2_full_json_schema_on_safe_part(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    safe_nc = REPO_ROOT / "examples" / "safe_part.nc"
    assert main(["check", str(safe_nc), "--format", "json", "--report-version", "2"]) == 0
    captured = capsys.readouterr()
    assert not captured.err
    data = json.loads(captured.out)
    assert data["report_schema"] == 2
    assert data["report_kind"] == "local_full"
    assert data["run_status"] == "COMPLETED"
    assert data["gate_decision"] == "PASS_SCOPE_ONLY"
    assert data["coverage"]["status"] == "FULL"
    assert data["effective_profile"]["source"] == "builtin_example"
    assert data["effective_profile"]["strict_source"] is False
    assert data["redaction"] == {"mode": "local_full", "shareable": False}
    assert data["provenance"]["ruleset_revision"] == RULESET_REVISION
    assert data["provenance"]["capability_revision"] == CAPABILITY_REVISION
    assert "envelope" in data["summary"]
    assert "tools_used" in data["summary"]


def test_v2_redacted_summary_zero_sentinel_leakage(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / "client.toml"
    cfg.write_text(
        '[machine]\ndialect="fanuc"\n[secret_custom_section]\nsecret_custom_key="FICTIONAL-CUSTOMER-ACME"\n',
        encoding="utf-8",
    )
    secret_dir = tmp_path / "FICTIONAL_SECRET_PATH"
    secret_dir.mkdir()
    part = secret_dir / "part.nc"
    part.write_text(
        "(FICTIONAL-CUSTOMER-ACME)\n?FICTIONAL-CUSTOMER-ACME\nG90 G21\nG00 Z50\nM30\n",
        encoding="utf-8",
    )
    assert (
        main(
            [
                "check",
                str(part),
                "--config",
                str(cfg),
                "--format",
                "json",
                "--report-version",
                "2",
                "--counts-only",
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert not captured.err
    raw = captured.out
    assert "FICTIONAL-CUSTOMER-ACME" not in raw
    assert "FICTIONAL_SECRET_PATH" not in raw
    assert "secret_custom_section" not in raw
    assert "secret_custom_key" not in raw

    data = json.loads(raw)
    assert data["report_schema"] == 2
    assert data["report_kind"] == "redacted_summary"
    assert data["gate_decision"] == "FAIL_FINDINGS"
    assert data["redaction"] == {"mode": "counts_only", "shareable": True}
    assert set(data["summary"]) == {"errors", "warnings", "exit_code"}
    assert "unknown_keys" not in data["effective_profile"]
    assert data["diagnostics"] == [{"severity": "ERROR", "rule_id": "ERR_UNPARSED_TOKEN"}]


def test_require_profile_on_check_and_profile(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    nc = tmp_path / "part.nc"
    nc.write_text("G90 G21\nG00 Z50\nM30\n", encoding="utf-8")

    # Without .cncgate.toml or --config, --require-profile fails
    assert main(["profile", "--require-profile", "--format", "json"]) == 2
    err_prof = capsys.readouterr()
    assert not err_prof.out and "required" in err_prof.err.lower()

    assert main(["check", str(nc), "--require-profile", "--format", "json"]) == 1
    err_chk = capsys.readouterr()
    assert not err_chk.out and "required" in err_chk.err.lower()

    # With working-directory .cncgate.toml, --require-profile succeeds
    (tmp_path / ".cncgate.toml").write_text('[machine]\ndialect="fanuc"\n', encoding="utf-8")
    assert main(["profile", "--require-profile", "--format", "json"]) == 0
    capsys.readouterr()
    assert (
        main(["check", str(nc), "--require-profile", "--format", "json", "--report-version", "2"])
        == 0
    )
    data = json.loads(capsys.readouterr().out)
    assert data["effective_profile"]["source"] == "working_directory"
    assert data["effective_profile"]["strict_source"] is True


@pytest.mark.parametrize("fmt", ["text", "sarif"])
def test_report_version_2_requires_json_format(tmp_path, monkeypatch, fmt) -> None:
    monkeypatch.chdir(tmp_path)
    nc = tmp_path / "part.nc"
    nc.write_text("G90 G21\nM30\n", encoding="utf-8")
    with pytest.raises(SystemExit) as exc_info:
        main(["check", str(nc), "--format", fmt, "--report-version", "2"])
    assert exc_info.value.code == 2


def test_compare_v1_vs_v2_and_v2_vs_v2(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    clean_nc = tmp_path / "clean.nc"
    clean_nc.write_text("G90 G21\nG00 Z50\nM30\n", encoding="utf-8")
    bad_nc = tmp_path / "bad.nc"
    bad_nc.write_text("?bad\n", encoding="utf-8")

    assert main(["check", str(clean_nc), "--format", "json", "--out", "v1_clean.json"]) == 0
    assert (
        main(
            [
                "check",
                str(clean_nc),
                "--format",
                "json",
                "--report-version",
                "2",
                "--out",
                "v2_clean.json",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "check",
                str(bad_nc),
                "--format",
                "json",
                "--report-version",
                "2",
                "--counts-only",
                "--out",
                "v2_bad.json",
            ]
        )
        == 1
    )

    # v1 default untouched
    v1_data = json.loads((tmp_path / "v1_clean.json").read_text("utf-8"))
    assert "report_schema" not in v1_data
    assert "gate_decision" not in v1_data

    # v1 vs v2 rejected with exit 2
    assert main(["compare", "v1_clean.json", "v2_clean.json", "--format", "json"]) == 2
    assert "different report schemas" in capsys.readouterr().err

    # v2 vs v2 same -> exit 0
    assert (
        main(
            [
                "compare",
                "v2_clean.json",
                "v2_clean.json",
                "--require-provenance",
                "--format",
                "json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == {"has_increases": False, "changes": []}

    # A public v2 counts-only summary intentionally does not establish strict provenance.
    assert (
        main(
            [
                "compare",
                "v2_clean.json",
                "v2_bad.json",
                "--require-provenance",
                "--increases-only",
                "--format",
                "json",
            ]
        )
        == 2
    )
    strict_result = capsys.readouterr()
    assert not strict_result.out
    assert "provenance" in strict_result.err.lower()

    # Non-strict count comparison remains available without claiming configuration identity.
    assert (
        main(
            [
                "compare",
                "v2_clean.json",
                "v2_bad.json",
                "--increases-only",
                "--format",
                "json",
            ]
        )
        == 1
    )
    diff = json.loads(capsys.readouterr().out)
    assert diff["has_increases"] is True
    assert diff["changes"][0]["rule_id"] == "ERR_UNPARSED_TOKEN"

    # v2 aborted run_status rejected under --require-provenance
    aborted = json.loads((tmp_path / "v2_clean.json").read_text("utf-8"))
    aborted["run_status"] = "ABORTED_INPUT_ERROR"
    (tmp_path / "v2_aborted.json").write_text(json.dumps(aborted), encoding="utf-8")
    assert (
        main(
            [
                "compare",
                "v2_clean.json",
                "v2_aborted.json",
                "--require-provenance",
                "--format",
                "json",
            ]
        )
        == 2
    )
    assert "run_status" in capsys.readouterr().err
