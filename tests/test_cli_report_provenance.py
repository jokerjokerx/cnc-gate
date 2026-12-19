"""Report provenance tests use only inert, local text fixtures."""

import json
import re

import pytest

from cncgate import __version__
from cncgate.cli import main


def run_check(tmp_path, output, *, config=None, dialect=None):
    program = tmp_path / "source.nc"
    program.write_text("(comment only)\n")
    name = tmp_path / output
    args = ["check", str(program), "--format", "json", "--out", str(name)]
    if config is not None:
        args.extend(["--config", str(config)])
    if dialect is not None:
        args.extend(["--dialect", dialect])
    assert main(args) == 0
    return name, json.loads(name.read_bytes())


def test_fingerprint_is_independent_of_toml_spelling_order_and_path(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    one = tmp_path / "private-client-alias.toml"
    one.write_text('[machine]\ndialect="fanuc"\nunits="mm"\n[tools]\nT5=4\nT2=3\n')
    two = tmp_path / ".cncgate.toml"
    two.write_text(
        '# personal comment\n[tools]\nT2=3.0\nT5=4\n[machine]\nunits="mm"\ndialect="haas"\n'
    )
    # Same effective dialect despite distinct configured defaults.
    a, first = run_check(tmp_path, "a.json", config=one, dialect="grbl")
    b, second = run_check(tmp_path, "b.json", dialect="grbl")
    info = first["provenance"]
    assert info == second["provenance"]
    assert info == {
        "schema": 1,
        "checker_version": __version__,
        "dialect": "grbl",
        "units": "mm",
        "config_sha256": info["config_sha256"],
    }
    assert re.fullmatch(r"[0-9a-f]{64}", info["config_sha256"])
    assert str(tmp_path) not in json.dumps(info) and one.name not in json.dumps(info)
    assert main(["compare", str(a), str(b), "--format", "json"]) == 0
    response = capsys.readouterr()
    assert json.loads(response.out) == {"changes": [], "has_increases": False}
    assert not response.err


def test_default_profile_equals_explicit_empty_profile(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _, default = run_check(tmp_path, "default.json")
    empty = tmp_path / "empty.toml"
    empty.write_text("# explicitly using defaults")
    _, explicit = run_check(tmp_path, "explicit.json", config=empty)
    assert default["provenance"] == explicit["provenance"]


@pytest.mark.parametrize(
    ("profile", "dialect", "field"),
    [
        ("[rules]\nstrict_cutter_comp=false", None, "config_sha256"),
        ('[machine]\nunits="inch"', None, "units"),
        ("", "grbl", "dialect"),
    ],
)
def test_refuse_change_in_recorded_context_even_if_counts_equal(
    tmp_path, monkeypatch, capsys, profile, dialect, field
):
    monkeypatch.chdir(tmp_path)
    a, _ = run_check(tmp_path, "a.json")
    cfg = tmp_path / "candidate.toml"
    cfg.write_text(profile)
    b, _ = run_check(tmp_path, "b.json", config=cfg, dialect=dialect)
    assert main(["compare", str(a), str(b), "--format", "json"]) == 2
    response = capsys.readouterr()
    assert not response.out and field in response.err


def test_refuse_different_declared_checker_version(tmp_path, capsys):
    a, report = run_check(tmp_path, "a.json")
    report["provenance"]["checker_version"] = "99.0-test"
    b = tmp_path / "b.json"
    b.write_text(json.dumps(report))
    assert main(["compare", str(a), str(b)]) == 2
    response = capsys.readouterr()
    assert not response.out and "checker_version" in response.err


@pytest.mark.parametrize(
    ("old_a", "old_b", "label"),
    [
        (True, True, "baseline and candidate"),
        (True, False, "baseline"),
        (False, True, "candidate"),
    ],
)
def test_legacy_reports_remain_readable_with_stderr_note(tmp_path, capsys, old_a, old_b, label):
    for filename, legacy in (("a.json", old_a), ("b.json", old_b)):
        path, report = run_check(tmp_path, filename)
        if legacy:
            del report["provenance"]
            path.write_text(json.dumps(report))
    assert (
        main(["compare", str(tmp_path / "a.json"), str(tmp_path / "b.json"), "--format", "json"])
        == 0
    )
    response = capsys.readouterr()
    assert json.loads(response.out) == {"has_increases": False, "changes": []}
    assert (
        response.err.strip() == f"Note: Provenance unknown for {label}; comparing rule counts only."
    )


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {},
        {"schema": 2},
        {"schema": True},
        {"config_sha256": "not a digest"},
        {"dialect": "\n"},
        {"checker_version": 3},
        {"units": None},
    ],
)
def test_malformed_or_unsupported_provenance_is_not_legacy(tmp_path, capsys, bad):
    a, report = run_check(tmp_path, "a.json")
    if bad is None or bad == {}:
        report["provenance"] = bad
    else:
        report["provenance"].update(bad)
    b = tmp_path / "bad.json"
    b.write_text(json.dumps(report))
    assert main(["compare", str(a), str(b)]) == 2
    output = capsys.readouterr()
    assert not output.out and "invalid or unsupported report provenance" in output.err
