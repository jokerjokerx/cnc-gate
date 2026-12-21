"""Report-only comparisons for review and CI; no machine operations."""

import codecs
import json

import pytest

from cncgate.cli import main


def write_report(path, entries):
    path.write_text(
        json.dumps(
            {
                "summary": {
                    "errors": sum(s == "ERROR" for s, _ in entries),
                    "warnings": sum(s == "WARNING" for s, _ in entries),
                },
                "diagnostics": [
                    {"line": i + 1, "severity": s, "rule_id": rule}
                    for i, (s, rule) in enumerate(entries)
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_real_check_reports_compare_without_reading_source(tmp_path, capsys):
    # A comment and an unrecognised token are enough to exercise the static checker.
    program = tmp_path / "sample.nc"
    baseline, candidate = tmp_path / "before.json", tmp_path / "after.json"
    args = ["check", str(program), "--format", "json", "--out"]
    program.write_text("(comment only)\n", encoding="utf-8")
    assert main([*args, str(baseline)]) == 0
    program.write_text("?\n", encoding="utf-8")
    assert main([*args, str(candidate)]) == 1
    program.unlink()
    args = ["compare", str(baseline), str(candidate)]
    assert main(args) == 1
    assert "ERROR ERR_UNPARSED_TOKEN: 0 -> 1 (+1)" in capsys.readouterr().out
    assert main(["compare", str(candidate), str(baseline), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "has_increases": False,
        "changes": [
            {
                "severity": "ERROR",
                "rule_id": "ERR_UNPARSED_TOKEN",
                "before": 1,
                "after": 0,
                "delta": -1,
            }
        ],
    }


def test_same_totals_can_hide_mixed_rule_deltas(tmp_path, capsys):
    old = write_report(tmp_path / "old.json", [("ERROR", "B"), ("ERROR", "B"), ("WARNING", "W")])
    new = write_report(tmp_path / "new.json", [("WARNING", "W"), ("ERROR", "Z"), ("ERROR", "A")])
    assert main(["compare", str(old), str(new), "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["has_increases"] is True
    assert [(c["rule_id"], c["delta"]) for c in report["changes"]] == [
        ("A", 1),
        ("B", -2),
        ("Z", 1),
    ]


def test_line_order_and_message_changes_do_not_count(tmp_path, capsys):
    entries = [("ERROR", "E"), ("WARNING", "W")]
    old = write_report(tmp_path / "old.json", entries)
    new = write_report(tmp_path / "new.json", entries[::-1])
    data = json.loads(new.read_text())
    data["diagnostics"][0].update(line=990, message="edited")
    new.write_text(json.dumps(data))
    assert main(["compare", str(old), str(new)]) == 0
    assert capsys.readouterr().out.strip() == "No rule counts changed."


def test_severities_are_compared_separately(tmp_path, capsys):
    old = write_report(tmp_path / "old.json", [("WARNING", "SAME_RULE")])
    new = write_report(tmp_path / "new.json", [("ERROR", "SAME_RULE")])
    assert main(["compare", str(old), str(new)]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "ERROR SAME_RULE: 0 -> 1 (+1)",
        "WARNING SAME_RULE: 1 -> 0 (-1)",
    ]


@pytest.mark.parametrize(
    "bad",
    [
        None,
        b"not json",
        b"\xff",
        b"[]",
        b'{"runs":[]}',
        b'{"summary":{"errors":false,"warnings":0},"diagnostics":[]}',
        b'{"summary":{"errors":1,"warnings":0},"diagnostics":[]}',
        b'{"summary":{},"diagnostics":null}',
        b'{"summary":{},"diagnostics":[42]}',
        b'{"summary":{},"diagnostics":[{"rule_id":"X","severity":"INFO"}]}',
        b'{"summary":{},"diagnostics":[{"rule_id":"","severity":"ERROR"}]}',
    ],
)
def test_unreadable_or_inconsistent_reports_are_not_comparable(tmp_path, capsys, bad):
    good = write_report(tmp_path / "valid.json", [])
    path = tmp_path / "invalid.json"
    if bad is not None:
        path.write_bytes(bad)
    for a, b in ((path, good), (good, path)):
        assert main(["compare", str(a), str(b), "--format", "json"]) == 2
        output = capsys.readouterr()
        assert str(path) in output.err and not output.out


@pytest.mark.parametrize(
    ("codec", "bom"), [("utf-16-le", codecs.BOM_UTF16_LE), ("utf-16-be", codecs.BOM_UTF16_BE)]
)
def test_bom_marked_utf16_archive_preserves_rule_changes(tmp_path, capsys, codec, bom):
    base = write_report(tmp_path / "base.json", [])
    candidate = write_report(tmp_path / "candidate.json", [("WARNING", "规则😀")])
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    candidate.write_bytes(bom + json.dumps(payload, ensure_ascii=False).encode(codec))

    for old, new, status, delta in ((base, candidate, 1, 1), (candidate, base, 0, -1)):
        assert main(["compare", str(old), str(new), "--format", "json"]) == status
        captured = capsys.readouterr()
        (change,) = json.loads(captured.out)["changes"]
        assert (change["rule_id"], change["delta"]) == ("规则😀", delta)
        assert "Provenance unknown" in captured.err


@pytest.mark.parametrize("damage", ["no-bom", "truncated", "duplicate-key"])
def test_invalid_utf16_report_does_not_produce_a_comparison(tmp_path, capsys, damage):
    good = write_report(tmp_path / "base.json", [])
    raw = good.read_text(encoding="utf-8")
    if damage == "duplicate-key":
        raw = raw.replace('"errors": 0', '"errors": 0, "errors": 0')
    blob = raw.encode("utf-16-le")
    if damage != "no-bom":
        blob = codecs.BOM_UTF16_LE + blob
    archived = tmp_path / "archive.json"
    archived.write_bytes(blob[:-1] if damage == "truncated" else blob)
    assert main(["compare", str(good), str(archived), "--format", "json"]) == 2
    captured = capsys.readouterr()
    assert archived.name in captured.err and not captured.out
    if damage == "duplicate-key":
        assert "duplicate JSON object key" in captured.err


def test_increases_only_keeps_new_and_existing_increases_when_total_is_unchanged(tmp_path, capsys):
    old = write_report(
        tmp_path / "old.json",
        [("ERROR", "DROPPED")] * 2 + [("ERROR", "EXISTING"), ("WARNING", "STABLE")],
    )
    new = write_report(
        tmp_path / "new.json",
        [("ERROR", "EXISTING")] * 2 + [("ERROR", "NEW"), ("WARNING", "STABLE")],
    )
    args = ["compare", str(old), str(new)]
    assert main([*args, "--format", "json"]) == 1
    original = capsys.readouterr()
    full = json.loads(original.out)
    assert full["has_increases"] is True
    assert [(row["rule_id"], row["delta"]) for row in full["changes"]] == [
        ("DROPPED", -2),
        ("EXISTING", 1),
        ("NEW", 1),
    ]

    assert main([*args, "--increases-only", "--format", "json"]) == 1
    result = capsys.readouterr()
    assert result.err == original.err
    assert json.loads(result.out) == {
        "has_increases": True,
        "changes": [
            {"severity": "ERROR", "rule_id": "EXISTING", "before": 1, "after": 2, "delta": 1},
            {"severity": "ERROR", "rule_id": "NEW", "before": 0, "after": 1, "delta": 1},
        ],
    }

    assert main([*args, "--increases-only"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "ERROR EXISTING: 1 -> 2 (+1)",
        "ERROR NEW: 0 -> 1 (+1)",
    ]


def test_increases_only_does_not_claim_decreases_were_unchanged(tmp_path, capsys):
    old = write_report(tmp_path / "old.json", [("WARNING", "FIXED")])
    new = write_report(tmp_path / "new.json", [])
    args = ["compare", str(old), str(new)]
    assert main(args) == 0
    assert capsys.readouterr().out.splitlines() == ["WARNING FIXED: 1 -> 0 (-1)"]

    assert main([*args, "--increases-only"]) == 0
    assert capsys.readouterr().out.splitlines() == ["No rule counts increased."]

    assert main([*args, "--increases-only", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"has_increases": False, "changes": []}


@pytest.mark.parametrize("invalid", [False, True], ids=["missing-provenance", "invalid-report"])
def test_increases_only_still_checks_inputs_before_filtering(tmp_path, capsys, invalid):
    report = write_report(tmp_path / "report.json", [])
    if invalid:
        report.write_text("[]", encoding="utf-8")
    args = ["compare", str(report), str(report), "--format", "json", "--require-provenance"]
    assert main(args) == 2
    original = capsys.readouterr()
    assert original.err and not original.out
    assert main([*args, "--increases-only"]) == 2
    assert capsys.readouterr() == original
