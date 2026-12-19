"""Archived report comparison must not discard a repeated JSON member."""

import json

import pytest

from cncgate.cli import main


@pytest.mark.parametrize("strict", [False, True], ids=["ordinary", "strict"])
@pytest.mark.parametrize(
    ("original", "repeated"),
    [
        ('"exit_code": 0', '"exit_code": 1, "exit_code": 0'),
        ('"exit_code": 0', '"exit\\u005fcode": 0, "exit_code": 0'),
        ('"summary": {', '"summary": {"errors": 9, "warnings": 0}, "summary": {'),
    ],
    ids=["contradictory", "same-decoded-key-and-value", "top-level"],
)
def test_reject_repeated_object_keys(tmp_path, capsys, strict, original, repeated):
    source = tmp_path / "comment only.nc"
    source.write_text("(inert fixture)", encoding="utf-8")
    good, damaged = (tmp_path / n for n in ("ok.json", "归档 report.json"))
    assert main(["check", str(source), "--format", "json", "--out", str(good)]) == 0
    original_report = good.read_text(encoding="utf-8")
    assert original_report.count(original) == 1
    damaged.write_text(original_report.replace(original, repeated), encoding="utf-8")

    switches = ["--format", "json"]
    if strict:
        switches.append("--require-provenance")
    for before, after in ((good, damaged), (damaged, good)):
        assert main(["compare", str(before), str(after), *switches]) == 2
        captured = capsys.readouterr()
        assert not captured.out
        assert damaged.name in captured.err and "duplicate JSON object key" in captured.err


def test_legacy_unique_report_is_still_readable_with_an_optional_bom(tmp_path, capsys):
    legacy = tmp_path / "legacy.json"
    legacy.write_text(
        '{"summary":{"errors":0,"warnings":0},"diagnostics":[]}',
        encoding="utf-8-sig",
    )
    switches = ["--format", "json"]
    assert main(["compare", str(legacy), str(legacy), *switches]) == 0
    result = capsys.readouterr()
    assert json.loads(result.out) == {"has_increases": False, "changes": []}
    assert "Provenance unknown" in result.err

    assert main(["compare", str(legacy), str(legacy), *switches, "--require-provenance"]) == 2
    result = capsys.readouterr()
    assert not result.out and "Provenance required but missing" in result.err
