"""The compare CLI writes a complete result without editing archived inputs."""

import json
from pathlib import Path

import pytest

from cncgate.cli import main


@pytest.fixture
def reports(tmp_path):
    source = tmp_path / "fixture.nc"
    before = tmp_path / "baseline.json"
    after = tmp_path / "candidate.json"
    source.write_text("(inert fixture)", encoding="utf-8")
    assert main(["check", str(source), "--format", "json", "--out", str(before)]) == 0
    source.write_text("?", encoding="utf-8")
    assert (
        main(["check", str(source), "--format", "json", "--counts-only", "--out", str(after)]) == 1
    )
    source.unlink()
    return before, after


def compare(before, after, *options):
    return main(["compare", str(before), str(after), "--require-provenance", *options])


@pytest.mark.parametrize("reverse", [False, True], ids=["increase", "decrease"])
def test_save_compare_json_with_normal_status(tmp_path, capsys, reports, reverse):
    before, after = reports[::-1] if reverse else reports
    expected_status = 0 if reverse else 1
    args = ("--format", "json", "--increases-only")
    dest = tmp_path / "CI 报告" / "差值.json"
    assert compare(before, after, *args) == expected_status
    reference = capsys.readouterr()
    assert not reference.err
    assert compare(before, after, *args, "--out", str(dest)) == expected_status
    result = capsys.readouterr()
    assert not result.out and not result.err
    assert dest.read_text(encoding="utf-8") == reference.out


@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
@pytest.mark.parametrize("index", [0, 1], ids=["baseline", "candidate"])
def test_save_never_overwrites_either_input(tmp_path, capsys, reports, index, alias):
    selected = reports[index]
    dest = selected if alias == "direct" else tmp_path / "alias.json"
    try:
        if alias == "symlink":
            dest.symlink_to(selected.name)
        elif alias == "hardlink":
            dest.hardlink_to(selected)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"{alias} not available: {exc}")

    original = [path.read_bytes() for path in reports]
    assert compare(*reports, "--format", "json", "--out", str(dest)) == 2
    result = capsys.readouterr()
    assert not result.out and "cannot overwrite the input file" in result.err
    assert [path.read_bytes() for path in reports] == original
    assert dest.samefile(selected)


@pytest.mark.parametrize("failure", ["malformed", "mismatch", "partial-write"])
def test_failed_compare_keeps_previous_artifact(tmp_path, capsys, monkeypatch, reports, failure):
    dest = tmp_path / "published.json"
    original = b"previous comparison result"
    dest.write_bytes(original)
    if failure == "malformed":
        reports[1].write_bytes(b"not a JSON report")
        message = "cannot read report"
    elif failure == "mismatch":
        document = json.loads(reports[1].read_bytes())
        document["provenance"]["checker_version"] = "0.0.0"
        reports[1].write_text(json.dumps(document), encoding="utf-8")
        message = "Report provenance differs"
    else:
        real_write = Path.write_text

        def interrupted_write(path, text, *args, **kwargs):
            real_write(path, text[:10], *args, **kwargs)
            raise OSError("simulated comparison write interruption")

        monkeypatch.setattr(Path, "write_text", interrupted_write)
        message = "simulated comparison write interruption"

    snapshot = set(tmp_path.iterdir())
    assert compare(*reports, "--format", "json", "--out", str(dest)) == 2
    result = capsys.readouterr()
    assert not result.out and message in result.err
    assert dest.read_bytes() == original and set(tmp_path.iterdir()) == snapshot


def test_directory_destination_is_an_output_error(tmp_path, capsys, reports):
    dest = tmp_path / "directory.json"
    dest.mkdir()
    assert compare(*reports, "--out", str(dest)) == 2
    result = capsys.readouterr()
    assert not result.out and "report destination must be a regular file" in result.err
    assert dest.is_dir() and not list(dest.iterdir())


def test_save_comparison_text_as_utf8(tmp_path, capsys, reports):
    before, after = reports
    document = json.loads(after.read_bytes())
    document["diagnostics"][0]["rule_id"] = "规则😀"
    after.write_text(json.dumps(document), encoding="utf-8")
    dest = tmp_path / "compare.txt"

    assert compare(before, after, "--out", str(dest)) == 1
    result = capsys.readouterr()
    assert not result.out and not result.err
    assert dest.read_text(encoding="utf-8") == "ERROR 规则😀: 0 -> 1 (+1)\n"
