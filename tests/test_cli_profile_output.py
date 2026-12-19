"""An offline report must not overwrite its input profile or become the default config."""

import json
from pathlib import Path

import pytest

from cncgate.cli import main


@pytest.mark.parametrize("explicit", [False, True], ids=["auto-discovered", "explicit"])
@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_report_preserves_profile(tmp_path: Path, monkeypatch, capsys, explicit, alias):
    monkeypatch.chdir(tmp_path)
    program = Path("sample.nc")
    program.write_text("(offline fixture)\n", encoding="utf-8")
    profile = Path("settings.toml" if explicit else ".cncgate.toml")
    original = b"# user's saved profile\r\n"
    profile.write_bytes(original)
    output = profile if alias == "direct" else Path("report.json")
    if alias != "direct":
        try:
            if alias == "symlink":
                output.symlink_to(profile)
            else:
                output.hardlink_to(profile)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"{alias} not supported on this filesystem: {exc}")

    config_args = ["--config", str(profile)] if explicit else []
    args = ["check", str(program), *config_args, "--format", "json", "--out"]
    assert main([*args, str(output)]) == 1
    assert "cannot overwrite the config file" in capsys.readouterr().err
    assert profile.read_bytes() == original

    assert main([*args, "separate.json"]) == 0
    assert json.loads(Path("separate.json").read_bytes())["summary"]["errors"] == 0


@pytest.mark.parametrize("explicit", [False, True])
def test_default_config_name_is_reserved_without_default_profile(
    tmp_path: Path, monkeypatch, explicit
):
    monkeypatch.chdir(tmp_path)
    Path("sample.nc").write_text("(offline fixture)\n", encoding="utf-8")
    config_args = []
    if explicit:
        Path("selected.toml").write_text("# selected profile", encoding="utf-8")
        config_args = ["--config", "selected.toml"]
    assert main(["check", "sample.nc", *config_args, "--out", ".cncgate.toml"]) == 1
    assert not Path(".cncgate.toml").exists()
