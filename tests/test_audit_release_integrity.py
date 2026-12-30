"""Exercise integrity gates with synthetic archives; no claim of actual run success here."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from scripts import release_evidence as evidence

ROOT = Path(__file__).resolve().parents[1]


def test_historical_manifest_is_immutable_and_pending_receipt_is_not_signoff():
    old = ROOT / "release-evidence" / "manifest.v1.historical.json"
    pending = json.loads((ROOT / "release-evidence" / "manifest.json").read_text("utf-8"))
    assert (
        evidence.digest(old) == "e0258143ccf6e2b8e64bdbfd22b307ca607c72bd396b71334f11992d8bf11fc9"
    )
    assert pending["status"] == "PENDING_INTEGRATED_CANDIDATE_EVIDENCE"
    assert pending["candidate_evidence"] is None
    historical = pending["historical_manifest"]
    assert historical["sha256"] == evidence.digest(old)
    assert historical["matching_entries"] == 18
    assert historical["checked_entries"] == 20
    assert {row["path"] for row in historical["observed_baseline_mismatches"]} == {
        "release-evidence/QA/execution-matrix.json",
        "release-evidence/DX/performance.csv",
    }
    assert "NOT_SIGNED_OFF" in (ROOT / "release-evidence" / "signed-off.md").read_text("utf-8")
    assert evidence.source_version(ROOT) == evidence.VERSION


def test_frozen_fixture_hashes_preserved():
    manifest = json.loads(
        (ROOT / "release-evidence" / "manifest.v1.historical.json").read_text("utf-8")
    )
    for name, digest in manifest["frozen_fixtures"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    (root / "cncgate").mkdir()
    (root / "cncgate" / "__init__.py").write_text(
        f'__version__ = "{evidence.VERSION}"\n', encoding="utf-8"
    )
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "cnc-gate"\nversion = "{evidence.VERSION}"\ndependencies = []\n',
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "-c",
            "user.name=Integrity Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "Synthetic fixture",
        ],
        check=True,
    )
    return root.resolve()


def write_distribution_files(directory, *, version=evidence.VERSION):
    """Container metadata fixtures only, never install these pretend distributions."""
    properties = (
        "Metadata-Version: 2.4\nName: cnc-gate\n"
        f"Version: {version}\n"
        'Requires-Dist: mcp>=1; extra == "mcp"\n\n'
    ).encode()
    with zipfile.ZipFile(directory / "artifacts" / evidence.WHEEL, "w") as wheel:
        wheel.writestr(f"cnc_gate-{evidence.VERSION}.dist-info/METADATA", properties)
    with tarfile.open(directory / "artifacts" / evidence.SDIST, "w:gz") as tar:
        member = tarfile.TarInfo(f"cnc_gate-{evidence.VERSION}/PKG-INFO")
        member.size = len(properties)
        tar.addfile(member, io.BytesIO(properties))
        for name in ("docs/privacy.md", "docs/release-evidence.md"):
            payload = b"Synthetic document fixture"
            doc = tarfile.TarInfo(f"cnc_gate-{evidence.VERSION}/{name}")
            doc.size = len(payload)
            tar.addfile(doc, io.BytesIO(payload))


@pytest.fixture
def synthetic_bundle(tmp_path, source):
    directory = (tmp_path / "evidence").resolve()
    (directory / "logs").mkdir(parents=True)
    (directory / "artifacts").mkdir()
    write_distribution_files(directory)
    record = {
        "schema_version": 2,
        "source": evidence.source_identity(source),
        "status": evidence.PASS,
        "independent_signoff": "NOT_PERFORMED",
        "steps": [],
    }
    for step in evidence.REQUIRED_STEPS:
        text = f"cncgate {evidence.VERSION}" if step == "installed-version" else "Synthetic fixture"
        name = f"logs/{step}.txt"
        (directory / name).write_text(text, encoding="utf-8")
        record["steps"].append({"id": step, "log": name, "exit_code": 0})
    evidence.write_receipt(directory, record)
    return directory, record


def test_structural_integrity_of_synthetic_bundle(source, synthetic_bundle):
    directory, _ = synthetic_bundle
    assert evidence.verify(source, directory) == evidence.digest(directory / "manifest.json")


def test_build_refuses_existing_output_directory(source, synthetic_bundle):
    directory, _ = synthetic_bundle
    before = evidence.digest(directory / "manifest.json")
    with pytest.raises(ValueError, match="new evidence directory"):
        evidence.build(source, directory)
    assert evidence.digest(directory / "manifest.json") == before


def test_dirty_source_refused(source, synthetic_bundle):
    directory, _ = synthetic_bundle
    (source / "extra.txt").write_text("uncommitted")
    with pytest.raises(ValueError, match="clean and committed"):
        evidence.verify(source, directory)


@pytest.mark.parametrize("action", ("tamper", "delete", "extra", "sums"))
def test_integrity_rejects_changed_records(source, synthetic_bundle, action):
    directory, _ = synthetic_bundle
    path = directory / "logs" / "pytest.txt"
    if action == "tamper":
        path.write_text("Overwritten!")
    elif action == "delete":
        path.unlink()
    elif action == "extra":
        (directory / "logs" / "unlisted.txt").write_text("unexpected")
    else:
        (directory / "SHA256SUMS").write_text("0" * 64)
    with pytest.raises(ValueError, match="inventory mismatch|SHA256SUMS mismatch"):
        evidence.verify(source, directory)


@pytest.mark.parametrize("action", ("failed", "skip_step", "exit", "signoff", "old_source"))
def test_rehash_cannot_change_status_and_required_steps(source, synthetic_bundle, action):
    directory, record = synthetic_bundle
    if action == "failed":
        record["status"] = evidence.FAIL
    elif action == "skip_step":
        record["steps"].pop(0)
    elif action == "exit":
        record["steps"][0]["exit_code"] = 1
    elif action == "signoff":
        record["independent_signoff"] = "SIGNED_OFF"
    else:
        record["source"]["commit"] = "0" * 40
    evidence.write_receipt(directory, record)
    with pytest.raises(ValueError):
        evidence.verify(source, directory)


def test_rehashed_old_version_artifacts_are_rejected(source, synthetic_bundle):
    directory, record = synthetic_bundle
    write_distribution_files(directory, version="0.2.1")
    evidence.write_receipt(directory, record)
    with pytest.raises(ValueError, match="version mismatch"):
        evidence.verify(source, directory)


def test_refuses_wrong_installed_version_after_rehash(source, synthetic_bundle):
    directory, record = synthetic_bundle
    (directory / "logs" / "installed-version.txt").write_text("cncgate 0.2.1")
    evidence.write_receipt(directory, record)
    with pytest.raises(ValueError, match="Installed CLI version"):
        evidence.verify(source, directory)


@pytest.mark.parametrize("path", ("../manifest.json", "C:/outside", "/absolute", "logs\\outside"))
def test_rejects_unsafe_record_paths(tmp_path, path):
    with pytest.raises(ValueError, match="Unsafe evidence path"):
        evidence.covered_file(tmp_path.resolve(), path)


def test_duplicate_manifest_key_fails_closed_cli(source, synthetic_bundle):
    directory, _ = synthetic_bundle
    manifest = directory / "manifest.json"
    manifest.write_text('{"schema_version": 1, "schema_version": 2}', encoding="utf-8")
    assert evidence.main(["verify", "--repo", str(source), "--out", str(directory)]) == 1


def test_sanitize_windows_path_spellings_including_repr():
    path = r"C:\Synthetic\Private"
    strings = (path, path.replace("\\", "/"), path.replace("\\", "\\\\"))
    for text in strings:
        assert evidence.sanitize(text, [(path, "<PRIVATE>")]) == "<PRIVATE>"


def test_previous_raw_evidence_is_not_in_current_candidate():
    index = (ROOT / "release-evidence" / "HISTORICAL-RECORDS.md").read_text("utf-8")
    assert "725e8831e29cb52796f165487e00446089553c2e" in index
    for folder in ("DX", "MCP", "QA"):
        directory = ROOT / "release-evidence" / folder
        assert not directory.exists() or not any(p.is_file() for p in directory.rglob("*"))
        assert "prune release-evidence/" + folder in (ROOT / "MANIFEST.in").read_text("utf-8")
    assert "release-evidence/QA/execution-matrix.json" in index
    assert "not copied into the current candidate" in index


@pytest.mark.parametrize("separator", [bytes([92]), bytes([92, 92]), b"/"])
def test_release_scan_rejects_fictional_home_path_marker(separator):
    # Construct a fictional identifier at runtime; never embed a real path.
    fake = b"C:" + separator + b"Users" + separator + b"test-fixture" + separator + b"log"
    with pytest.raises(ValueError, match="home-directory identifier"):
        evidence.reject_workstation_identifiers(io.BytesIO(fake))
    with pytest.raises(ValueError, match="home-directory identifier"):
        # Marker starts just before the 64 KiB chunk boundary.
        evidence.reject_workstation_identifiers(io.BytesIO(b" " * 65533 + fake))
    evidence.reject_workstation_identifiers(io.BytesIO(b"public relative reports/demo.json"))


def test_release_scan_rejects_historical_raw_member():
    evidence.reject_historical_raw_member(
        "cnc_gate-0.3.0rc1/release-evidence/HISTORICAL-RECORDS.md"
    )
    with pytest.raises(ValueError, match="Historical raw execution evidence"):
        evidence.reject_historical_raw_member(
            "cnc_gate-0.3.0rc1/release-evidence/QA/execution-matrix.json"
        )
