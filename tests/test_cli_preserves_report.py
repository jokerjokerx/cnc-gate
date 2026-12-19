"""Tests of CLI report destination behavior with purely inert input fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cncgate.cli import main


def fixture(tmp_path):
    source = tmp_path / "comment only.nc"
    source.write_text("(synthetic comment only)\n", encoding="utf-8")
    return source


@pytest.mark.parametrize("existing", [False, True])
def test_partial_write_never_changes_report(tmp_path, monkeypatch, capsys, existing):
    source = fixture(tmp_path)
    report = tmp_path / "报告.json"
    before = b'{"old_report": true}\n'
    if existing:
        report.write_bytes(before)
    names = set(tmp_path.iterdir())
    real_write = Path.write_text

    def interrupt(path, text, *args, **kwargs):
        real_write(path, text[:18], *args, **kwargs)
        raise OSError("synthetic write interruption")

    monkeypatch.setattr(Path, "write_text", interrupt)
    assert main(["check", str(source), "--format", "json", "--out", str(report)]) == 1
    result = capsys.readouterr()
    assert "Error writing output file: synthetic write interruption" in result.err
    assert not result.out
    assert set(tmp_path.iterdir()) == names
    if existing:
        assert report.read_bytes() == before


def test_failed_final_replace_keeps_the_previous_report(tmp_path, monkeypatch, capsys):
    source = fixture(tmp_path)
    report = tmp_path / "report.json"
    report.write_bytes(b"previous report")
    names = set(tmp_path.iterdir())

    def deny_replace(path, dest):
        raise PermissionError("synthetic target replacement denial")

    monkeypatch.setattr(Path, "replace", deny_replace)
    assert main(["check", str(source), "--out", str(report)]) == 1
    captured = capsys.readouterr()
    assert "Error writing output file: synthetic target replacement denial" in captured.err
    assert not captured.out
    assert report.read_bytes() == b"previous report"
    assert set(tmp_path.iterdir()) == names


def link_or_skip(path, target, kind):
    try:
        if kind == "symlink":
            path.symlink_to(target)
        else:
            path.hardlink_to(target)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"{kind} not available: {exc}")


def test_output_symlink_keeps_link_and_updates_regular_destination(tmp_path):
    source = fixture(tmp_path)
    saved = tmp_path / "saved.json"
    saved.write_text("previous report", encoding="utf-8")
    alias = tmp_path / "report.json"
    link_or_skip(alias, saved.name, "symlink")
    assert main(["check", str(source), "--format", "json", "--out", str(alias)]) == 0
    assert alias.is_symlink() and alias.resolve() == saved.resolve()
    assert json.loads(saved.read_bytes())["summary"]["exit_code"] == 0


def test_output_hardlink_does_not_mutate_other_report_names(tmp_path):
    source = fixture(tmp_path)
    saved = tmp_path / "earlier.json"
    saved.write_bytes(b"preserved in earlier archive")
    alias = tmp_path / "latest.json"
    link_or_skip(alias, saved, "hardlink")
    assert main(["check", str(source), "--format", "json", "--out", str(alias)]) == 0
    assert saved.read_bytes() == b"preserved in earlier archive"
    assert json.loads(alias.read_bytes())["summary"]["exit_code"] == 0


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_disallow_writing_a_report_via_an_input_alias(tmp_path, capsys, kind):
    source = fixture(tmp_path)
    old = source.read_bytes()
    alias = tmp_path / "report.json"
    link_or_skip(alias, source, kind)
    assert main(["check", str(source), "--format", "json", "--out", str(alias)]) == 1
    assert "cannot overwrite the input file" in capsys.readouterr().err
    assert source.read_bytes() == old


def test_circular_destination_links_are_a_report_error(tmp_path, capsys):
    source = fixture(tmp_path)
    one, two = (tmp_path / name for name in ("one.json", "two.json"))
    link_or_skip(one, two.name, "symlink")
    link_or_skip(two, one.name, "symlink")
    assert main(["check", str(source), "--format", "json", "--out", str(one)]) == 1
    assert "Error writing output file:" in capsys.readouterr().err
    assert one.is_symlink() and two.is_symlink()
