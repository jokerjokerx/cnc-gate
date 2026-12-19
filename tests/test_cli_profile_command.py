"""Preview metadata offline, without printing local profile contents."""

import json
import re

import pytest

from cncgate.cli import main


def test_empty_directory_previews_example_without_writing_files(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["profile"]) == 0
    text = capsys.readouterr().out
    assert "Profile source: built-in example" in text and "no config file was loaded" in text
    assert not list(tmp_path.iterdir())
    assert main(["profile", "--format", "json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["source"] == "builtin_example"
    assert data["provenance"]["dialect"] == "fanuc" and data["provenance"]["units"] == "mm"
    assert re.fullmatch(r"[0-9a-f]{64}", data["provenance"]["config_sha256"])


def test_only_current_directory_is_searched(tmp_path, monkeypatch, capsys):
    (tmp_path / ".cncgate.toml").write_text('[machine]\ndialect="haas"')
    child = tmp_path / "subdir"
    child.mkdir()
    monkeypatch.chdir(child)
    assert main(["profile", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["source"] == "builtin_example"


@pytest.mark.parametrize("explicit", [False, True])
def test_preview_matches_check_provenance_and_only_discloses_summary(
    tmp_path, monkeypatch, capsys, explicit
):
    monkeypatch.chdir(tmp_path)
    cfg = tmp_path / ("PRIVATE-client-123.toml" if explicit else ".cncgate.toml")
    cfg.write_text(
        '# PRIVATE marker\n[machine]\ndialect="haas"\nunits="inch"\n[rules]\nstrict_cutter_comp=false\n'
    )
    args = []
    if explicit:
        # An explicit profile wins even if the cwd file is malformed.
        (tmp_path / ".cncgate.toml").write_text("this is not TOML")
        args += ["--config", str(cfg)]
    args += ["--dialect", "grbl", "--format", "json"]
    assert main(["profile", *args]) == 0
    output = capsys.readouterr()
    assert not output.err and str(tmp_path) not in output.out and "PRIVATE" not in output.out
    preview = json.loads(output.out)
    assert set(preview) == {"source", "provenance", "rules", "note"}
    assert preview["source"] == ("explicit" if explicit else "working_directory")
    assert preview["rules"] == {"require_coolant_on_cut": False, "strict_cutter_comp": False}
    info = preview["provenance"]
    assert (info["dialect"], info["units"]) == ("grbl", "inch")

    (tmp_path / "comments.nc").write_text("(inert fixture)")
    assert main(["check", "comments.nc", *args]) == 0
    assert json.loads(capsys.readouterr().out)["provenance"] == info


@pytest.mark.parametrize(
    ("content", "hint"),
    [
        (None, "not found"),
        (b"this is not TOML", "Invalid TOML"),
        (b'[machine]\nunits="PRIVATE-secret"', "Invalid config settings"),
        (b"\xff", "UTF-8"),
    ],
)
def test_explicit_config_errors_do_not_fall_back_or_disclose_path(
    tmp_path, monkeypatch, capsys, content, hint
):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".cncgate.toml").write_text("# valid fallback must not apply")
    path = tmp_path / "PRIVATE-user-file.toml"
    if content is not None:
        path.write_bytes(content)
    assert main(["profile", "--config", str(path), "--format", "json"]) == 2
    result = capsys.readouterr()
    assert not result.out and hint in result.err
    assert "PRIVATE" not in result.err and str(tmp_path) not in result.err


def test_invalid_discovered_profile_is_not_an_example(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".cncgate.toml").mkdir()
    assert main(["profile", "--format", "json"]) == 2
    result = capsys.readouterr()
    assert not result.out and "Cannot read" in result.err


def test_config_link_does_not_silently_fall_back_when_target_disappears(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    local = tmp_path / ".cncgate.toml"
    target = tmp_path / "检查条件.toml"
    target.write_text('[machine]\ndialect="linuxcnc"', encoding="utf-8")
    try:
        local.symlink_to(target.name)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"Symbolic links are not available for this test: {exc}")
    assert main(["profile", "--format", "json"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["source"] == "working_directory"
    assert preview["provenance"]["dialect"] == "linuxcnc"

    source = tmp_path / "comment.nc"
    source.write_text("(inert fixture)", encoding="utf-8")
    report_path = tmp_path / "report.json"
    args = ["check", str(source), "--format", "json", "--out", str(report_path)]
    assert main(args) == 0
    saved = report_path.read_bytes()
    assert json.loads(saved)["provenance"] == preview["provenance"]
    target.unlink()

    assert main(["profile", "--format", "json"]) == 2
    result = capsys.readouterr()
    assert not result.out and "Config file not found" in result.err
    assert "检查条件" not in result.err and str(tmp_path) not in result.err
    assert main(args) == 1
    result = capsys.readouterr()
    assert not result.out and "Config file not found" in result.err
    assert report_path.read_bytes() == saved
    assert main(["check", str(source), "--format", "json", "--out", "new.json"]) == 1
    assert not (tmp_path / "new.json").exists()

    local.unlink()
    assert main(["profile", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["source"] == "builtin_example"
