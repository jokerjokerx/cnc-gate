"""An encoding signature at the start of a program is not part of its first source line."""

import codecs
import json

import pytest

from cncgate.cli import main


@pytest.mark.parametrize(
    ("text", "status"), [("(comment only)\r\n", 0), ("(comment only)\r\n?\r\n", 1)]
)
def test_initial_utf8_signature_does_not_change_report_or_line_numbers(
    tmp_path, capsys, text, status
):
    path = tmp_path / "带 空格.nc"
    original = text.encode("utf-8")
    output = []
    for prefix in (b"", codecs.BOM_UTF8):
        path.write_bytes(prefix + original)
        assert main(["check", str(path), "--format", "json"]) == status
        output.append(capsys.readouterr())
    assert output[0] == output[1] and not output[0].err
    diagnostics = json.loads(output[0].out)["diagnostics"]
    assert [d["line"] for d in diagnostics] == ([2] if status else [])


def test_embedded_mark_is_not_stripped(tmp_path, capsys):
    path = tmp_path / "sample.nc"
    path.write_text("(comment)\n\ufeff(another comment)\n", encoding="utf-8-sig")
    assert main(["check", str(path), "--format", "json"]) == 1
    assert [
        (d["rule_id"], d["line"]) for d in json.loads(capsys.readouterr().out)["diagnostics"]
    ] == [("ERR_UNPARSED_TOKEN", 2)]


def test_non_utf8_is_still_unreadable(tmp_path, capsys):
    path = tmp_path / "invalid.nc"
    path.write_bytes(b"\xff\xfe(\x00)\x00")
    assert main(["check", str(path), "--format", "json"]) == 1
    result = capsys.readouterr()
    assert result.err and not result.out
