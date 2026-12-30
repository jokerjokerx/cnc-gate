"""Integration guard: a syntactically valid digest is not checked evidence."""

from __future__ import annotations

import json

from cncgate.cli import main
from cncgate.evidence_index import DEFAULT_NON_CERTIFICATION_NOTICE


def test_schema_only_validation_does_not_open_or_verify_artifacts(tmp_path, capsys):
    # Deliberately nonexistent artifact. Its digest is format-valid only.
    index = tmp_path / "index.json"
    artifact = tmp_path / "not-created.json"
    payload = {
        "index_schema": 1,
        "work_order_id": "AUDIT-SYNTHETIC-01",
        "non_certification_notice": DEFAULT_NON_CERTIFICATION_NOTICE,
        "entries": [
            {
                "tool_name": "cnc-gate",
                "tool_version": "0.3.0rc1",
                "declared_scope": "static",
                "independent_status": "REVIEW_REQUIRED",
                "artifact_ref": artifact.name,
                "artifact_sha256": "0" * 64,
                "recorded_at_utc": "2026-12-30T12:00:00Z",
            },
        ],
    }
    index.write_text(json.dumps(payload), encoding="utf-8")
    assert not artifact.exists()
    assert main(["evidence-index", "validate", str(index)]) == 0
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["valid"] is True
    assert receipt["verification"] == "schema_only"
    assert receipt["artifact_content_verified"] is False
    assert not artifact.exists()
