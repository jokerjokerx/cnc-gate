"""An encoding signature at the start of a program is not part of its first source line."""

import codecs
import json
import os
import subprocess
import sys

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


def run_with_stdout_encoding(cwd, encoding, *args):
    return subprocess.run(
        [sys.executable, "-m", "cncgate.cli", *args],
        cwd=cwd,
        env={**os.environ, "PYTHONIOENCODING": encoding},
        check=False,
        capture_output=True,
        timeout=30,
    )


@pytest.mark.parametrize("format_name", ["json", "sarif"])
def test_legacy_stdout_preserves_unicode_report_data(tmp_path, format_name):
    filename = "中文 输入.nc"
    raw_line = "?中文😀"
    (tmp_path / filename).write_text("(comment-only fixture)\n" + raw_line, encoding="utf-8")

    args = ("check", filename, "--format", format_name)
    utf8 = run_with_stdout_encoding(tmp_path, "utf-8", *args)
    legacy = run_with_stdout_encoding(tmp_path, "cp1252", *args)
    saved = run_with_stdout_encoding(tmp_path, "cp1252", *args, "--out", "report.json")
    assert utf8.returncode == legacy.returncode == saved.returncode == 1
    assert not (utf8.stderr or legacy.stderr or saved.stderr or saved.stdout)
    assert legacy.stdout.isascii()
    report = json.loads(utf8.stdout)
    assert json.loads(legacy.stdout) == report
    assert utf8.stdout == (tmp_path / "report.json").read_bytes() + os.linesep.encode()

    if format_name == "json":
        assert report["diagnostics"][0]["raw_line"] == raw_line
    else:
        finding = report["runs"][0]["results"][0]
        assert "中文😀" in finding["message"]["text"]
        assert finding["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == filename


@pytest.mark.parametrize("status", [0, 1])
def test_legacy_stdout_text_keeps_the_exit_status(tmp_path, status):
    filename = "中文 输入.nc"
    line = "(comment only)" if not status else "?中文😀"
    (tmp_path / filename).write_text(line, encoding="utf-8")
    utf8 = run_with_stdout_encoding(tmp_path, "utf-8", "check", filename)
    legacy = run_with_stdout_encoding(tmp_path, "cp1252", "check", filename)
    assert utf8.returncode == legacy.returncode == status
    assert not (utf8.stderr or legacy.stderr)
    utf8_text = utf8.stdout.decode()
    legacy_text = legacy.stdout.decode("cp1252")
    assert (
        filename in utf8_text
        and filename.encode("ascii", errors="backslashreplace").decode() in legacy_text
    )
    assert (
        "ERR_UNPARSED_TOKEN" if status else "No diagnostics from the configured static checks."
    ) in legacy_text
