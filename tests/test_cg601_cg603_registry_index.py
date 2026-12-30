"""Tests for CG-601 built-in rule registry and CG-603 shared evidence index."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from cncgate.evidence_index import (
    ToolEvidenceEntry,
    build_shared_evidence_index,
    validate_shared_evidence_index,
)
from cncgate.rules.registry import (
    RulePack,
    RuleRegistry,
    RuleSpec,
    format_rules_catalog,
    get_default_registry,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE_PATH = REPO_ROOT / "cncgate" / "rules" / "engine.py"


def test_default_registry_covers_all_engine_rules_in_two_packs() -> None:
    engine_text = ENGINE_PATH.read_text(encoding="utf-8")
    engine_rule_ids = set(re.findall(r"\b(?:ERR|WARN)_[A-Z0-9_]+\b", engine_text))
    assert len(engine_rule_ids) >= 20

    registry = get_default_registry()
    packs = registry.list_packs()
    assert [p.pack_id for p in packs] == [
        "cncgate.core.geometry_travel",
        "cncgate.core.machining_modal",
    ]

    registered_ids = {r.rule_id for r in registry.list_rules()}
    assert engine_rule_ids <= registered_ids

    for rule in registry.list_rules():
        assert rule.namespace
        assert rule.rule_revision
        assert rule.default_severity in ("ERROR", "WARNING")
        assert rule.scope
        assert rule.preconditions
        assert len(rule.not_evaluable_triggers) >= 1
        assert rule.positive_fixture
        assert rule.negative_fixture

    catalog_json = json.loads(format_rules_catalog(registry, "json"))
    assert catalog_json["registry_schema"] == 1
    assert len(catalog_json["packs"]) == 2
    assert "cncgate.core.geometry_travel" in format_rules_catalog(registry, "text")


def test_registry_rejects_duplicate_rule_across_packs() -> None:
    spec = RuleSpec(
        namespace="p1",
        rule_id="ERR_DUP",
        rule_revision="1.0",
        default_severity="ERROR",
        scope="s",
        preconditions="p",
        not_evaluable_triggers=("ERR_X",),
        positive_fixture="examples/safe_part.nc",
        negative_fixture="examples/unsafe_part.nc",
    )
    reg = RuleRegistry()
    reg.register_pack(RulePack("p1", "1.0", "d1", (spec,)))
    with pytest.raises(ValueError, match="Duplicate rule_id"):
        reg.register_pack(RulePack("p2", "1.0", "d2", (spec,)))


def _sample_entries() -> list[ToolEvidenceEntry]:
    sha = "a" * 64
    return [
        ToolEvidenceEntry(
            tool_name="cnc-gate",
            tool_version="0.2.1",
            declared_scope="static gcode travel & modal lint",
            independent_status="PASS_SCOPE_ONLY",
            artifact_ref="reports/cncgate-v2.json",
            artifact_sha256=sha,
            recorded_at_utc="2026-12-30T12:00:00Z",
        ),
        ToolEvidenceEntry(
            tool_name="stepdiff",
            tool_version="0.1.0",
            declared_scope="cad assembly geometry diff",
            independent_status="DIFF_REVIEWED",
            artifact_ref="reports/stepdiff.json",
            artifact_sha256="b" * 64,
            recorded_at_utc="2026-12-30T12:00:00Z",
        ),
    ]


def test_shared_evidence_index_round_trip() -> None:
    payload = build_shared_evidence_index("WO-2026-001", _sample_entries())
    assert payload["index_schema"] == 1
    assert "non_certification_notice" in payload
    validated = validate_shared_evidence_index(payload)
    assert validated.work_order_id == "WO-2026-001"
    assert len(validated.entries) == 2


@pytest.mark.parametrize(
    "forbidden_key",
    ["overall_green", "unified_verdict", "machine_approved", "overall_pass", "safety_certified"],
)
def test_shared_evidence_index_rejects_unified_verdict_keys(forbidden_key: str) -> None:
    payload = build_shared_evidence_index("WO-2026-001", _sample_entries())
    payload[forbidden_key] = True
    with pytest.raises(ValueError, match="Forbidden unified verdict key"):
        validate_shared_evidence_index(payload)


@pytest.mark.parametrize("raw_key", ["raw_gcode", "raw_line", "step_content", "st_source"])
def test_shared_evidence_index_rejects_raw_source_keys(raw_key: str) -> None:
    payload = build_shared_evidence_index("WO-2026-001", _sample_entries())
    entries = list(payload["entries"])  # type: ignore[arg-type]
    entries[0][raw_key] = "G01 X10"  # type: ignore[index]
    with pytest.raises(ValueError, match="Forbidden raw source key"):
        validate_shared_evidence_index(payload)


@pytest.mark.parametrize(
    "bad_ref",
    ["C:\\secret\\report.json", "/etc/passwd", "\\\\server\\share\\a.json", "../outside/a.json"],
)
def test_shared_evidence_index_rejects_unsafe_artifact_ref(bad_ref: str) -> None:
    payload = build_shared_evidence_index("WO-2026-001", _sample_entries())
    entries = list(payload["entries"])  # type: ignore[arg-type]
    entries[0]["artifact_ref"] = bad_ref  # type: ignore[index]
    with pytest.raises(ValueError, match="relative path"):
        validate_shared_evidence_index(payload)


def test_shared_evidence_index_rejects_invalid_sha256() -> None:
    payload = build_shared_evidence_index("WO-2026-001", _sample_entries())
    entries = list(payload["entries"])  # type: ignore[arg-type]
    entries[0]["artifact_sha256"] = "NOT_A_SHA256"  # type: ignore[index]
    with pytest.raises(ValueError, match="64 lowercase hex"):
        validate_shared_evidence_index(payload)
