"""Regression gates for Report v2 sharing and declaration-only evidence indexes."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from cncgate.cli import main
from cncgate.config import GateConfig
from cncgate.domain import AnalysisLimits
from cncgate.evidence_index import (
    DEFAULT_NON_CERTIFICATION_NOTICE,
    ToolEvidenceEntry,
    build_shared_evidence_index,
    validate_shared_evidence_index,
)
from cncgate.reporters.report_v2 import format_v2_json, format_v2_redacted_json
from cncgate.service import _compute_package_source_sha256, analyze_gcode, package_source_sha256

_SYNTHETIC = "G90 G21\n?FICTIONAL_PART\nM30\n"


def _report(profile_id: str = "FICTIONAL_PROFILE"):
    return analyze_gcode(
        _SYNTHETIC,
        profile_id=profile_id,
        profile_source="explicit",
        strict_source=True,
        unknown_keys=["FICTIONAL_UNKNOWN_KEY"],
    )


def _entry(ref: str = "reports/example.json", digest: str = "a" * 64) -> ToolEvidenceEntry:
    return ToolEvidenceEntry(
        tool_name="cnc-gate",
        tool_version="0.2.1",
        declared_scope="static lint only",
        independent_status="REVIEW_REQUIRED",
        artifact_ref=ref,
        artifact_sha256=digest,
        recorded_at_utc="2026-12-30T12:00:00Z",
    )


def _index() -> dict:
    return build_shared_evidence_index("WO-SYNTHETIC", [_entry()])


def test_local_and_public_v2_have_separate_identity_and_exact_nested_allowlists() -> None:
    report = _report()
    # Nested coverage is an evolving implementation detail. Even future fields must not leak.
    report.coverage.not_evaluable.append(
        {"line": 2, "scope": "synthetic", "new_private_detail": "FICTIONAL_COVERAGE"}
    )
    report.provenance["extra_private_metadata"] = "FICTIONAL_PROVENANCE"
    local_text = format_v2_json(report)
    share_text = format_v2_redacted_json(report)
    local = json.loads(local_text)
    shared = json.loads(share_text)
    assert set(shared) == {
        "report_schema",
        "report_kind",
        "run_status",
        "gate_decision",
        "coverage",
        "effective_profile",
        "summary",
        "diagnostics",
        "redaction",
        "public_context",
    }
    assert set(shared["coverage"]) == {
        "status",
        "total_lines",
        "modeled_lines",
        "unmodeled_blocks",
        "envelope_is_estimate",
    }
    assert set(shared["effective_profile"]) == {"source", "strict_source", "dialect", "units"}
    assert set(shared["summary"]) == {"errors", "warnings", "exit_code"}
    assert set(shared["public_context"]) == {
        "checker_version",
        "ruleset_revision",
        "capability_revision",
    }
    assert all(set(diagnostic) == {"severity", "rule_id"} for diagnostic in shared["diagnostics"])
    assert shared["summary"]["errors"] == local["summary"]["errors"]
    assert shared["coverage"]["status"] == local["coverage"]["status"]
    assert shared["redaction"] == {"mode": "counts_only", "shareable": True}
    assert "FICTIONAL_" not in share_text
    for key in ("config_sha256", "input_text_sha256", "package_source_sha256"):
        digest = local["provenance"][key]
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
        assert digest not in share_text and key not in share_text
    assert local["effective_profile"]["profile_id"] == "FICTIONAL_PROFILE"
    assert "FICTIONAL_COVERAGE" in local_text
    assert (
        local["provenance"]["input_text_sha256"]
        == hashlib.sha256(_SYNTHETIC.encode("utf-8")).hexdigest()
    )


def test_distinct_local_profiles_and_inputs_do_not_create_public_fingerprints() -> None:
    first = _report()
    cfg = GateConfig()
    cfg.tools = {999: 99.99}
    second = analyze_gcode(
        _SYNTHETIC.replace("FICTIONAL_PART", "FICTIONAL_OTHER"),
        config=cfg,
        profile_id="FICTIONAL_OTHER_PROFILE",
        profile_source="explicit",
        strict_source=True,
    )
    assert first.provenance["config_sha256"] != second.provenance["config_sha256"]
    assert first.input_text_sha256 != second.input_text_sha256
    assert first.package_source_sha256 == second.package_source_sha256
    assert format_v2_redacted_json(first) == format_v2_redacted_json(second)


def test_source_identity_uses_package_code_content_not_directory_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def make_package(path: Path) -> None:
        path.mkdir()
        (path / "__init__.py").write_bytes(b"# example\n")
        (path / "sub").mkdir()
        (path / "sub" / "test.py").write_bytes(b"value = 1\n")
        (path / "__pycache__").mkdir()
        (path / "__pycache__" / "secret.py").write_bytes(b"different ignored data")
        (path / "noncode.txt").write_bytes(b"ignored")

    first = tmp_path / "first"
    second = tmp_path / "second"
    make_package(first)
    make_package(second)
    (second / "noncode.txt").write_bytes(b"changed noncode")
    (second / "__pycache__" / "secret.py").write_bytes(b"changed cache")
    monkeypatch.setattr("cncgate.service.files", lambda _: first)
    digest = _compute_package_source_sha256()
    assert digest and re.fullmatch(r"[0-9a-f]{64}", digest)
    monkeypatch.setattr("cncgate.service.files", lambda _: second)
    assert _compute_package_source_sha256() == digest
    (second / "sub" / "test.py").write_bytes(b"value = 2\n")
    assert _compute_package_source_sha256() != digest

    def unavailable(_: str) -> Path:
        raise OSError("synthetic package read error")

    monkeypatch.setattr("cncgate.service.files", unavailable)
    assert _compute_package_source_sha256() is None
    package_source_sha256.cache_clear()
    try:
        assert json.loads(format_v2_json(_report()))["provenance"]["package_source_sha256"] is None
    finally:
        package_source_sha256.cache_clear()


def test_source_snapshot_cached_per_process_and_budget_rejection_has_no_input_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def source_digest() -> str:
        nonlocal calls
        calls += 1
        return "f" * 64

    monkeypatch.setattr("cncgate.service._compute_package_source_sha256", source_digest)
    package_source_sha256.cache_clear()
    try:
        accepted = _report()
        rejected = analyze_gcode(_SYNTHETIC, limits=AnalysisLimits(max_bytes=4))
        assert accepted.package_source_sha256 == rejected.package_source_sha256 == "f" * 64
        assert calls == 1
        assert accepted.input_text_sha256
        assert rejected.run_status.value == "BUDGET_EXHAUSTED"
        assert rejected.input_text_sha256 is None
    finally:
        package_source_sha256.cache_clear()


def test_cli_v2_share_provenance_and_v1_unchanged(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "FICTIONAL_PATH.nc"
    path.write_text(_SYNTHETIC, encoding="utf-8")
    for version, name, counts in (
        ("1", "legacy.json", False),
        ("2", "local.json", False),
        ("2", "share.json", True),
    ):
        args = [
            "check",
            str(path),
            "--format",
            "json",
            "--report-version",
            version,
            "--out",
            name,
        ]
        if counts:
            args += ["--counts-only"]
        assert main(args) == 1
    local = json.loads(Path("local.json").read_text("utf-8"))
    legacy = json.loads(Path("legacy.json").read_text("utf-8"))
    share_text = Path("share.json").read_text("utf-8")
    assert "FICTIONAL_" not in share_text
    assert "provenance" not in json.loads(share_text)
    assert "input_text_sha256" not in legacy["provenance"]
    assert "package_source_sha256" not in legacy["provenance"]
    assert (
        local["provenance"]["input_text_sha256"]
        == hashlib.sha256(_SYNTHETIC.encode("utf-8")).hexdigest()
    )
    assert main(["compare", "local.json", "share.json", "--require-provenance"]) == 2
    assert "provenance" in capsys.readouterr().err.lower()
    assert main(["compare", "local.json", "share.json"]) == 0


@pytest.mark.parametrize(
    "ref",
    [
        "",
        ".",
        "..",
        "./report.json",
        "../report.json",
        "reports/../report.json",
        "reports/./report.json",
        "reports//report.json",
        "reports/",
        "/reports/example.json",
        "//synthetic/share/report.json",
        r"\reports",
        r"\\synthetic\share\report.json",
        r"reports\example.json",
        r"reports\..\example.json",
        r"C:report.json",
        r"C:\report.json",
        "C:/report.json",
        "file:///reports/example.json",
        "https://example.invalid/report.json",
        "report.json:stream",
        "%2e%2e/report.json",
        "report.json?query",
        "report.json*",
        "report.json\x00",
        "report.json\n",
        " report.json",
        "report.json ",
        "report.json.",
        "report. /file.json",
        "CON.json",
        "CON .json",
        "reports/NUL",
        "LPT1.txt",
        "COM9.log",
        "CONIN$",
        "AUX.abc",
    ],
)
def test_index_rejects_nonportable_or_ambiguous_references_via_cli(ref, tmp_path, capsys) -> None:
    payload = _index()
    payload["entries"][0]["artifact_ref"] = ref
    with pytest.raises(ValueError, match="relative path"):
        validate_shared_evidence_index(payload)
    index_path = tmp_path / "index.json"
    index_path.write_text(json.dumps(payload), encoding="utf-8")
    assert main(["evidence-index", "validate", str(index_path)]) == 2
    assert "relative path" in capsys.readouterr().err


@pytest.mark.parametrize(
    "field,value,match",
    [
        ("recorded_at_utc", "2026-02-31T12:00:00Z", "UTC timestamp"),
        ("recorded_at_utc", "2026-12-30T25:00:00Z", "UTC timestamp"),
        ("recorded_at_utc", "2026-12-30T12:00:00+01:00", "UTC timestamp"),
        ("recorded_at_utc", "2026-12-30T12:00:00", "UTC timestamp"),
        ("artifact_sha256", "a" * 64 + "\n", "64 lowercase hex"),
        ("artifact_sha256", "a" * 64 + " ", "64 lowercase hex"),
        ("artifact_sha256", "A" * 64, "64 lowercase hex"),
        ("artifact_sha256", 123, "64 lowercase hex"),
        ("declared_scope", {"raw_line": "FICTIONAL_SOURCE"}, "Forbidden raw source key"),
        ("independent_status", {"OVERALL_PASS": True}, "Forbidden unified verdict key"),
        ("new_unreviewed_field", {"nested": True}, "outside the index schema"),
        ("tool_version", ["not", "a", "string"], "non-empty string"),
        ("declared_scope", "bad\x00value", "non-empty string"),
    ],
)
def test_index_rejects_nested_contract_or_invalid_declarations(field, value, match) -> None:
    payload = _index()
    payload["entries"][0][field] = value
    with pytest.raises(ValueError, match=match):
        validate_shared_evidence_index(payload)


def test_index_accepts_portable_relative_names_and_legacy_valid_index() -> None:
    legacy_notice = (
        "Each tool entry records independent static/virtual evidence within its own declared scope. "
        "This index does not combine results into a unified pass verdict or certify physical machine safety."
    )
    for ref in ("reports/example.json", "folder name/report name.json", "data/示例.json"):
        payload = build_shared_evidence_index("WO-SYNTHETIC", [_entry(ref)])
        assert payload["non_certification_notice"] == DEFAULT_NON_CERTIFICATION_NOTICE
        payload["non_certification_notice"] = legacy_notice
        assert validate_shared_evidence_index(payload).to_dict() == payload


def test_index_rejects_duplicate_aliases_unknown_root_and_missing_fields() -> None:
    payload = _index()
    payload["entries"].append(_entry("Reports/Example.JSON", "b" * 64).to_dict())
    with pytest.raises(ValueError, match="duplicates"):
        validate_shared_evidence_index(payload)
    payload = _index()
    payload["unexpected"] = {"possible_secret": "FICTIONAL"}
    with pytest.raises(ValueError, match="outside the index schema"):
        validate_shared_evidence_index(payload)
    payload = _index()
    del payload["entries"][0]["recorded_at_utc"]
    with pytest.raises(ValueError, match="missing required fields"):
        validate_shared_evidence_index(payload)


def test_index_builder_rejects_invalid_fields_before_sorting() -> None:
    valid = _entry()
    invalid = replace(valid, artifact_ref=None)
    with pytest.raises(ValueError, match="relative path"):
        build_shared_evidence_index("WO-SYNTHETIC", [valid, invalid])


def test_index_validation_checks_declarations_not_existence_or_content(
    tmp_path, monkeypatch, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    payload = _index()  # deliberately absent artifact and declared digest of unknown origin
    index_file = tmp_path / "index.json"
    index_file.write_text(json.dumps(payload), encoding="utf-8")
    original_read_bytes = Path.read_bytes

    def read_index_only(path: Path) -> bytes:
        assert path == index_file, "validator attempted to read a declared artifact"
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read_index_only)
    assert validate_shared_evidence_index(payload).entries[0].artifact_sha256 == "a" * 64
    assert main(["evidence-index", "validate", str(index_file)]) == 0
    assert json.loads(capsys.readouterr().out)["valid"] is True
