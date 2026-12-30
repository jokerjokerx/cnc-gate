"""File input cap and exact legacy decoding behavior for local CLI intake."""

from __future__ import annotations

import codecs

import pytest

from cncgate.cli import main
from cncgate.domain import AnalysisLimits
from cncgate.input_limits import InputBudgetExceeded, read_program_text


def test_bounded_reader_accepts_bom_and_normalizes_newlines(tmp_path):
    path = tmp_path / "synthetic.nc"
    data = b"(a)\r\n(b)\r(c)\n"
    path.write_bytes(codecs.BOM_UTF8 + data)
    assert read_program_text(path, max_bytes=len(data)) == "(a)\n(b)\n(c)\n"
    with pytest.raises(InputBudgetExceeded):
        read_program_text(path, max_bytes=len(data) - 1)
    path.write_bytes(b"\xff")
    with pytest.raises(UnicodeDecodeError):
        read_program_text(path, max_bytes=1)


@pytest.mark.parametrize("report_version", ["1", "2"])
def test_cli_over_budget_fails_and_preserves_output(tmp_path, capsys, report_version):
    path = tmp_path / "synthetic.nc"
    # Inert comment-only data; a single byte over the default raw input cap.
    path.write_bytes(b"(" + b"x" * AnalysisLimits().max_bytes + b")")
    out = tmp_path / "previous.json"
    sentinel = b"prior successful local evidence\n"
    out.write_bytes(sentinel)
    status = main(
        [
            "check",
            str(path),
            "--format",
            "json",
            "--report-version",
            report_version,
            "--out",
            str(out),
        ]
    )
    assert status == 1
    captured = capsys.readouterr()
    assert "input byte budget" in captured.err
    assert not captured.out
    assert out.read_bytes() == sentinel
