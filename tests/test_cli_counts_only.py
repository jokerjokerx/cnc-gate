"""Counts-only evidence retains comparisons without disclosing the fixture's source."""

import json
from collections import Counter

import pytest

from cncgate.cli import main
from cncgate.config import GateConfig
from cncgate.reporters.formatter import format_counts_json
from cncgate.reporters.provenance import make_provenance
from cncgate.rules.engine import Diagnostic, Severity, ValidationResult


def test_counts_reports_remove_source_details_without_changing_strict_comparison(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    full, counts = [], []
    marker = "SYNTHETIC_SHARE_TEST_只含标记😀"
    for name, lines, status in (
        ("baseline", "(comment only)\n", 0),
        ("candidate", f"?{marker}\n?{marker}\n", 1),
    ):
        source = tmp_path / f"临时 {name}.nc"
        source.write_text(lines, encoding="utf-8")
        den = tmp_path / f"{name}.json"
        compact = tmp_path / f"{name}.counts.json"
        args = ["check", str(source), "--format", "json", "--out"]
        assert main([*args, str(den)]) == status
        data = json.loads(den.read_bytes())
        assert {"total_lines", "envelope", "tools_used"} <= data["summary"].keys()
        if status:
            assert marker in data["diagnostics"][0]["raw_line"]
            assert data["diagnostics"][0]["modal_snapshot"]

        assert main([*args, str(compact), "--counts-only"]) == status
        compact_data = json.loads(compact.read_bytes())
        assert set(compact_data) == {"summary", "diagnostics", "provenance"}
        assert compact_data["summary"] == {
            key: data["summary"][key] for key in ("errors", "warnings", "exit_code")
        }
        assert compact_data["provenance"] == data["provenance"]
        assert set(compact_data["provenance"]) == {
            "schema",
            "checker_version",
            "dialect",
            "units",
            "config_sha256",
        }
        assert all(set(row) == {"severity", "rule_id"} for row in compact_data["diagnostics"])

        def group(rows):
            return Counter((row["severity"], row["rule_id"]) for row in rows)

        assert group(compact_data["diagnostics"]) == group(data["diagnostics"])
        raw = compact.read_text(encoding="utf-8")
        assert all(
            text not in raw for text in (marker, str(tmp_path), source.name, "modal_snapshot")
        )
        source.unlink()
        full.append(str(den))
        counts.append(str(compact))

    args = ["--require-provenance", "--format", "json"]
    assert main(["compare", *full, *args]) == 1
    original = capsys.readouterr()
    for pair in (counts, [full[0], counts[1]], [counts[0], full[1]]):
        assert main(["compare", *pair, *args]) == 1
        assert capsys.readouterr() == original


def test_counts_output_also_supports_stdout(tmp_path, capsys):
    source = tmp_path / "comment.nc"
    source.write_text("(offline comment only)", encoding="utf-8")
    assert main(["check", str(source), "--format", "json", "--counts-only"]) == 0
    capture = capsys.readouterr()
    report = json.loads(capture.out)
    assert report["diagnostics"] == []
    assert report["summary"] == {"errors": 0, "warnings": 0, "exit_code": 0}
    assert not capture.err


@pytest.mark.parametrize("format_args", [(), ("--format", "text"), ("--format", "sarif")])
def test_unsupported_counts_format_errors_before_io(tmp_path, monkeypatch, capsys, format_args):
    def no_profile_read(*args, **kwargs):
        pytest.fail("invalid format must fail before reading the profile")

    monkeypatch.setattr("cncgate.cli.load_config", no_profile_read)
    source = tmp_path / "missing.nc"
    out = tmp_path / "no-directory" / "unwritten.json"

    with pytest.raises(SystemExit) as exc:
        main(["check", str(source), "--counts-only", "--out", str(out), *format_args])
    assert exc.value.code == 2
    result = capsys.readouterr()
    assert not result.out and "--counts-only requires --format json" in result.err
    assert not out.parent.exists()


def test_warning_counts_are_sorted_and_do_not_reveal_original_finding_order():
    warning_a = Diagnostic(3, "WARN_A", Severity.WARNING, "omitted", "(synthetic)")
    warning_z = Diagnostic(9, "WARN_Z", Severity.WARNING, "omitted", "(synthetic)")
    result = ValidationResult(diagnostics=[warning_z, warning_a, warning_z])
    provenance = make_provenance(GateConfig(), None)

    output = format_counts_json(result, provenance=provenance)
    result.diagnostics[0], result.diagnostics[1] = result.diagnostics[1], result.diagnostics[0]
    assert output == format_counts_json(result, provenance=provenance)
    report = json.loads(output)
    assert report["summary"] == {"errors": 0, "warnings": 3, "exit_code": 2}
    assert report["diagnostics"] == [
        {"severity": "WARNING", "rule_id": "WARN_A"},
        {"severity": "WARNING", "rule_id": "WARN_Z"},
        {"severity": "WARNING", "rule_id": "WARN_Z"},
    ]
