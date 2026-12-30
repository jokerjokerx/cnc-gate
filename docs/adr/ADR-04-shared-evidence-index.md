# ADR-04: Built-In Rule Registry & Shared Multi-Tool Evidence Index

- **Status**: Accepted (Batch 4 design; CNC-side schema tightened for 0.3.0rc1)
- **Scope**: CG-601 (Built-in Rule Registry), CG-602 (Plugin Deferral Policy), CG-603 (Shared Evidence Index)

## Context

Manufacturing teams using `cnc-gate` alongside `stepdiff` (CAD assembly geometry diff) and `plc-fat-gym` (IEC 61131-3 virtual I/O logic testing) need:
1. A machine-readable, versioned catalog of `cnc-gate`'s built-in static rules (CG-601).
2. A lightweight way to link independent evidence artifacts from all three tools under one work order without merging repositories or fabricating a single "combined green" machine-safety verdict (CG-603).
3. A clear boundary on external third-party rule plugins (CG-602).

## Decisions

### 1. Built-In Rule Registry (`cncgate/rules/registry.py`, CG-601)
- `cnc-gate` organizes all 23 built-in `ERR_*` and `WARN_*` rules into two explicit packs:
  - `cncgate.core.geometry_travel` (7 rules: soft limits, safe-Z rapid, arc geometry, cutter compensation).
  - `cncgate.core.machining_modal` (16 rules: lexer/syntax, modal conflicts, WCS, duplicate block numbers, spindle/feed/coolant, tool change).
- `RuleRegistry` enforces unique `rule_id` across packs and exposes `format_rules_catalog(..., "text" | "json")`.
- All rule metadata (`rule_revision`, `scope`, `preconditions`, `not_evaluable_triggers`, `positive_fixture`, `negative_fixture`) is bundled with zero external runtime dependencies.

### 2. CG-602 External Plugin Deferral Policy
- **Third-party external plugin execution remains deferred.**
- `cnc-gate` will not load or execute arbitrary external Python rule plugins until there is demonstrated external maintainer demand after V0.5 field trials.
- Keeping rules strictly built-in preserves deterministic behavior, zero runtime dependencies, and a small security surface for local CLI and MCP usage.

### 3. Independent Shared Evidence Index (`cncgate/evidence_index.py`, CG-603)
- `SharedEvidenceIndex` (`index_schema = 1`) links independent `ToolEvidenceEntry` records for `stepdiff`, `cnc-gate`, and `plc-fat-gym` under a `work_order_id`.
- **No Unified Green Light**: `validate_shared_evidence_index` fails closed (`ValueError`) if any unified verdict key (`overall_pass`, `overall_green`, `combined_green`, `unified_status`, `unified_verdict`, `machine_approved`, `safety_certified`) appears anywhere in the payload.
- **Restrict the declared schema**: Reject raw-source/unified-verdict keys and unknown fields. Require unambiguous portable relative artifact references (reject drive-relative/absolute paths, URI schemes, traversal, reserved/device names and duplicate aliases), a lowercase 64-hex digest and real UTC timestamps. This is schema validation only, not a content check or an anonymity guarantee. CLI `evidence-index validate` explicitly returns `verification: schema_only` and `artifact_content_verified: false`. The other tool repositories are not modified by this candidate; check their compatibility separately.
- **No Monorepo Merge**: Each tool remains an independent package with its own declared scope; the index carries an explicit `non_certification_notice`.
