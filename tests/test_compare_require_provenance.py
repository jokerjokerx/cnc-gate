"""CI can require recorded checker conditions without breaking default legacy comparisons."""

import json
from pathlib import Path

import pytest

from cncgate.cli import main


@pytest.fixture
def reports(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    quiet = Path("quiet.nc")
    quiet.write_text("(comment only)\n", encoding="utf-8")
    invalid = Path("invalid.nc")
    invalid.write_text("?\n", encoding="utf-8")
    for source, dest, expected in ((quiet, "clean.json", 0), (invalid, "findings.json", 1)):
        assert main(["check", str(source), "--format", "json", "--out", dest]) == expected
    old = json.loads(Path("clean.json").read_bytes())
    del old["provenance"]
    Path("old.json").write_text(json.dumps(old), encoding="utf-8")


@pytest.mark.parametrize(
    ("a", "b", "missing", "default_status"),
    [
        ("old.json", "findings.json", "baseline", 1),
        ("findings.json", "old.json", "candidate", 0),
        ("old.json", "old.json", "baseline and candidate", 0),
    ],
)
def test_required_context_refuses_legacy_reports_without_emitting_counts(
    reports, capsys, a, b, missing, default_status
):
    args = ["compare", a, b, "--format", "json"]
    assert main(args) == default_status
    result = capsys.readouterr()
    assert json.loads(result.out)["has_increases"] == bool(default_status)
    assert f"Provenance unknown for {missing};" in result.err

    assert main([*args, "--require-provenance"]) == 2
    result = capsys.readouterr()
    assert not result.out
    assert f"Provenance required but missing for {missing}." in result.err


@pytest.mark.parametrize(
    ("a", "b", "status"),
    [
        ("clean.json", "findings.json", 1),
        ("findings.json", "clean.json", 0),
        ("clean.json", "clean.json", 0),
    ],
)
def test_strict_compatible_reports_keep_exact_original_stdout_and_status(
    reports, capsys, a, b, status
):
    args = ["compare", a, b, "--format", "json"]
    assert main(args) == status
    normal = capsys.readouterr()
    assert main([*args, "--require-provenance"]) == status
    strict = capsys.readouterr()
    assert strict == normal and not strict.err


@pytest.mark.parametrize(
    "malformed", [False, True], ids=["different-settings", "incomplete-metadata"]
)
def test_strict_does_not_accept_mismatch_or_incomplete_metadata(reports, capsys, malformed):
    report = json.loads(Path("clean.json").read_bytes())
    if malformed:
        del report["provenance"]["units"]
    else:
        report["provenance"]["checker_version"] = "99.0-demo"
    Path("other.json").write_text(json.dumps(report), encoding="utf-8")
    assert main(["compare", "clean.json", "other.json", "--require-provenance"]) == 2
    output = capsys.readouterr()
    assert not output.out
    assert ("invalid or unsupported" if malformed else "checker_version") in output.err
