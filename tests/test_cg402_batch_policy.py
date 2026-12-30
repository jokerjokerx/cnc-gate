"""End-to-end tests for CG-402 batch runner, CLI compare --match findings, and trial project."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from cncgate.cli import main

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_cli_compare_match_findings_exit_codes(tmp_path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    base_nc = tmp_path / "base.nc"
    cand_same = tmp_path / "cand_same.nc"
    cand_swap = tmp_path / "cand_swap.nc"

    base_nc.write_text("G90 G21\nM03 S1000\nG00 Z50\nG01 X500.0 F200.0\nM30\n", encoding="utf-8")
    cand_same.write_text(
        "(inserted comment)\n\nG90 G21\nM03 S1000\nG00 Z50\nG01 X500.0 F200.0\nM30\n",
        encoding="utf-8",
    )
    cand_swap.write_text("G90 G21\nM03 S1000\nG00 Z50\nG01 Y500.0 F200.0\nM30\n", encoding="utf-8")

    assert (
        main(
            [
                "check",
                str(base_nc),
                "--format",
                "json",
                "--report-version",
                "2",
                "--out",
                "base.json",
            ]
        )
        == 1
    )
    assert (
        main(
            [
                "check",
                str(cand_same),
                "--format",
                "json",
                "--report-version",
                "2",
                "--out",
                "cand_same.json",
            ]
        )
        == 1
    )
    assert (
        main(
            [
                "check",
                str(cand_swap),
                "--format",
                "json",
                "--report-version",
                "2",
                "--out",
                "cand_swap.json",
            ]
        )
        == 1
    )
    assert (
        main(
            [
                "check",
                str(cand_swap),
                "--format",
                "json",
                "--report-version",
                "2",
                "--counts-only",
                "--out",
                "cand_counts.json",
            ]
        )
        == 1
    )
    capsys.readouterr()

    # Blank/comment line shift -> unchanged, exit 0
    assert (
        main(
            [
                "compare",
                "base.json",
                "cand_same.json",
                "--match",
                "findings",
                "--require-provenance",
                "--format",
                "json",
            ]
        )
        == 0
    )
    unchanged = json.loads(capsys.readouterr().out)
    assert unchanged["summary_counts"]["unchanged"] == 1
    assert unchanged["summary_counts"]["new"] == 0

    # Swapped finding (same count=1, different axis/anchor) -> exit 1
    assert (
        main(
            [
                "compare",
                "base.json",
                "cand_swap.json",
                "--match",
                "findings",
                "--require-provenance",
                "--format",
                "json",
            ]
        )
        == 1
    )
    swapped = json.loads(capsys.readouterr().out)
    assert swapped["summary_counts"]["new"] == 1
    assert swapped["summary_counts"]["resolved"] == 1

    # Counts-only rejected fail-closed -> exit 2
    assert (
        main(
            [
                "compare",
                "base.json",
                "cand_counts.json",
                "--match",
                "findings",
                "--format",
                "json",
            ]
        )
        == 2
    )
    assert "full reports" in capsys.readouterr().err


def test_batch_clean_mixed_and_deterministic_ordering(tmp_path, capsys) -> None:
    proj = tmp_path / "proj"
    (proj / "programs").mkdir(parents=True)
    (proj / ".cncgate.toml").write_text('[machine]\ndialect="fanuc"\n', encoding="utf-8")
    (proj / "programs" / "b_clean.nc").write_text("G90 G21\nG00 Z50\nM30\n", encoding="utf-8")
    (proj / "programs" / "a_clean.nc").write_text("G90 G21\nG00 Z50\nM30\n", encoding="utf-8")

    manifest = proj / "project.toml"
    manifest.write_text(
        '[project]\nschema = 1\nname = "clean-batch"\nrequire_profile = true\n\n'
        '[[cases]]\ncase_id = "z_case"\ncandidate = "programs/b_clean.nc"\n\n'
        '[[cases]]\ncase_id = "a_case"\ncandidate = "programs/a_clean.nc"\n',
        encoding="utf-8",
    )

    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    sarif_dir = tmp_path / "sarif"
    assert (
        main(["batch", str(manifest), "--out-dir", str(out1), "--sarif-dir", str(sarif_dir)]) == 0
    )
    capsys.readouterr()
    assert main(["batch", str(manifest), "--out-dir", str(out2)]) == 0
    capsys.readouterr()

    idx1 = json.loads((out1 / "batch-index.json").read_text("utf-8"))
    idx2 = json.loads((out2 / "batch-index.json").read_text("utf-8"))
    assert idx1 == idx2
    assert [c["case_id"] for c in idx1["cases"]] == ["a_case", "z_case"]
    assert idx1["gate_decision"] == "PASS_SCOPE_ONLY"
    assert (sarif_dir / "a_case.sarif").exists()
    assert (out1 / "review-summary.md").exists()

    # Mixed error + pass must not average away the error
    (proj / "programs" / "b_clean.nc").write_text("?invalid_tok\n", encoding="utf-8")
    out_mix = tmp_path / "out_mix"
    assert main(["batch", str(manifest), "--out-dir", str(out_mix)]) == 1
    capsys.readouterr()
    mix_idx = json.loads((out_mix / "batch-index.json").read_text("utf-8"))
    assert mix_idx["gate_decision"] == "FAIL_FINDINGS"
    assert mix_idx["findings_present"] is True
    assert mix_idx["human_review_record_template"]["physical_machine_approval"] is False


def test_batch_manifest_security_boundaries_and_t13_redaction(tmp_path, capsys) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    outside = tmp_path / "outside.nc"
    outside.write_text("G90 G21\nM30\n", encoding="utf-8")

    # Path escape via ..
    m_escape = proj / "escape.toml"
    m_escape.write_text(
        '[project]\nschema = 1\nname = "esc"\n\n[[cases]]\ncase_id = "c1"\ncandidate = "../outside.nc"\n',
        encoding="utf-8",
    )
    assert main(["batch", str(m_escape), "--out-dir", str(tmp_path / "out_esc")]) == 2
    assert "escapes project root" in capsys.readouterr().err

    # Duplicate case_id
    (proj / "a.nc").write_text("G90 G21\nM30\n", encoding="utf-8")
    m_dup = proj / "dup.toml"
    m_dup.write_text(
        '[project]\nschema = 1\nname = "dup"\n\n'
        '[[cases]]\ncase_id = "same"\ncandidate = "a.nc"\n\n'
        '[[cases]]\ncase_id = "same"\ncandidate = "a.nc"\n',
        encoding="utf-8",
    )
    assert main(["batch", str(m_dup), "--out-dir", str(tmp_path / "out_dup")]) == 2
    assert "Duplicate case_id" in capsys.readouterr().err

    # Symlink escape
    link_nc = proj / "link_outside.nc"
    try:
        link_nc.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink privilege not available on this host")
    m_sym = proj / "sym.toml"
    m_sym.write_text(
        '[project]\nschema = 1\nname = "sym"\n\n[[cases]]\ncase_id = "s1"\ncandidate = "link_outside.nc"\n',
        encoding="utf-8",
    )
    assert main(["batch", str(m_sym), "--out-dir", str(tmp_path / "out_sym")]) == 2
    assert "escapes project root" in capsys.readouterr().err

    # T13 redaction in redacted-index.json
    t13_src = REPO_ROOT / "tests" / "fixtures" / "golden" / "T13_sensitive_sentinels.nc"
    shutil.copy2(t13_src, proj / "t13.nc")
    m_t13 = proj / "t13.toml"
    m_t13.write_text(
        '[project]\nschema = 1\nname = "t13"\n\n[[cases]]\ncase_id = "t13"\ncandidate = "t13.nc"\n',
        encoding="utf-8",
    )
    out_t13 = tmp_path / "out_t13"
    assert main(["batch", str(m_t13), "--out-dir", str(out_t13), "--redacted"]) == 1
    capsys.readouterr()
    redacted_raw = (out_t13 / "redacted-index.json").read_text("utf-8")
    assert "FICTIONAL-CUSTOMER-ACME" not in redacted_raw
    assert "FICTIONAL_SECRET_PATH" not in redacted_raw
    assert str(tmp_path) not in redacted_raw


def test_v04_trial_project_end_to_end(tmp_path, capsys) -> None:
    # Verify the real bundled user entry, not a privately patched copy.
    trial = REPO_ROOT / "examples" / "v04-trial-project"
    manifest = trial / "project.toml"
    policy = trial / "policy.toml"
    historical = json.loads((trial / "baselines" / "swapped_baseline.json").read_text("utf-8"))
    assert historical["provenance"]["checker_version"] == "0.2.1"
    baseline = trial / "baselines" / "rc1" / "swapped_baseline.json"
    rebuilt = tmp_path / "reproduced-baseline.json"
    assert (
        main(
            [
                "check",
                str(trial / "programs" / "swapped_baseline_synthetic.nc"),
                "--config",
                str(trial / ".cncgate.toml"),
                "--require-profile",
                "--format",
                "json",
                "--report-version",
                "2",
                "--out",
                str(rebuilt),
            ]
        )
        == 1
    )
    assert json.loads(rebuilt.read_text("utf-8")) == json.loads(baseline.read_text("utf-8"))
    capsys.readouterr()
    out_dir = tmp_path / "trial_out"

    assert (
        main(
            [
                "batch",
                str(manifest),
                "--out-dir",
                str(out_dir),
                "--match",
                "findings",
                "--require-provenance",
                "--policy",
                str(policy),
            ]
        )
        == 1
    )
    capsys.readouterr()
    idx = json.loads((out_dir / "batch-index.json").read_text("utf-8"))
    assert idx["gate_decision"] == "FAIL_FINDINGS"
    by_id = {c["case_id"]: c for c in idx["cases"]}
    assert by_id["clean_part"]["gate_decision"] == "PASS_SCOPE_ONLY"
    assert by_id["swapped_finding"]["gate_decision"] == "FAIL_FINDINGS"
    assert by_id["swapped_finding"]["diff_summary"]["new"] == 1
    assert by_id["swapped_finding"]["diff_summary"]["resolved"] == 1


def test_bundled_demo_verifies_expected_synthetic_results(capsys) -> None:
    from scripts.demo_90s import main as demo_main

    assert demo_main() == 0
    output = capsys.readouterr().out
    assert "Demo checks verified" in output
    assert "gate_decision=FAIL_FINDINGS" in output
