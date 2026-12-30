"""Built-in rule registry organizing CNC-Gate's static rules into versioned packs."""

from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class RuleSpec:
    """Metadata specification for a single built-in static lint rule."""

    namespace: str
    rule_id: str
    rule_revision: str
    default_severity: str
    scope: str
    preconditions: str
    not_evaluable_triggers: tuple[str, ...]
    positive_fixture: str
    negative_fixture: str

    def to_dict(self) -> dict[str, object]:
        return {
            "namespace": self.namespace,
            "rule_id": self.rule_id,
            "rule_revision": self.rule_revision,
            "default_severity": self.default_severity,
            "scope": self.scope,
            "preconditions": self.preconditions,
            "not_evaluable_triggers": list(self.not_evaluable_triggers),
            "positive_fixture": self.positive_fixture,
            "negative_fixture": self.negative_fixture,
        }


@dataclass(frozen=True)
class RulePack:
    """Versioned collection of related static lint rules."""

    pack_id: str
    pack_revision: str
    description: str
    rules: tuple[RuleSpec, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "pack_id": self.pack_id,
            "pack_revision": self.pack_revision,
            "description": self.description,
            "rules": [r.to_dict() for r in self.rules],
        }


@dataclass
class RuleRegistry:
    """Registry of built-in rule packs; rejects duplicate rule IDs across packs."""

    _packs: dict[str, RulePack] = field(default_factory=dict)
    _rules_by_id: dict[str, RuleSpec] = field(default_factory=dict)

    def register_pack(self, pack: RulePack) -> None:
        if pack.pack_id in self._packs:
            raise ValueError(f"Duplicate pack_id '{pack.pack_id}'.")
        for rule in pack.rules:
            if rule.rule_id in self._rules_by_id:
                raise ValueError(f"Duplicate rule_id '{rule.rule_id}' across packs.")
        self._packs[pack.pack_id] = pack
        for rule in pack.rules:
            self._rules_by_id[rule.rule_id] = rule

    def list_packs(self) -> list[RulePack]:
        return list(self._packs.values())

    def list_rules(self) -> list[RuleSpec]:
        return list(self._rules_by_id.values())

    def get_rule(self, rule_id: str) -> RuleSpec | None:
        return self._rules_by_id.get(rule_id)

    def to_dict(self) -> dict[str, object]:
        return {
            "registry_schema": 1,
            "packs": [p.to_dict() for p in self._packs.values()],
        }


_GEOMETRY_TRAVEL_NS = "cncgate.core.geometry_travel"
_MACHINING_MODAL_NS = "cncgate.core.machining_modal"

_GEOMETRY_TRAVEL_SPECS: tuple[tuple[str, str, str, str, tuple[str, ...], str, str], ...] = (
    (
        "ERR_SOFT_LIMIT_EXCEEDED",
        "ERROR",
        "Configured XYZAB soft limits at endpoints, arc extrema, G28 intermediate, and G81 R/Z.",
        "Configured [limits] bounds and modeled motion block.",
        ("ERR_UNPARSED_TOKEN", "ERR_UNSUPPORTED_GCODE"),
        "examples/safe_part.nc",
        "examples/arc_overtravel.nc",
    ),
    (
        "WARN_RAPID_BELOW_SAFE_Z",
        "WARNING",
        "Horizontal G00 rapid moves below configured safe_z outside G28/canned cycles.",
        "Configured machine.safe_z and G00 XY motion.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "examples/unsafe_part.nc",
    ),
    (
        "ERR_INVALID_ARC_GEOMETRY",
        "ERROR",
        "G02/G03 arc radius, center offset consistency, and turn count validation.",
        "Active G17/G18/G19 plane and IJK/R parameters.",
        ("ERR_INVALID_PARAMETER",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_invalid_arc_geometry_detected",
    ),
    (
        "ERR_CUTTER_COMP_ARC_ENTRY_EXIT",
        "ERROR",
        "Reject enabling/cancelling G41/G42/G40 during G02/G03 arc motion.",
        "rules.strict_cutter_comp = true.",
        ("ERR_CONFLICTING_MODAL_CODES",),
        "examples/safe_part.nc",
        "examples/unsafe_part.nc",
    ),
    (
        "ERR_UNKNOWN_TOOL_OFFSET",
        "ERROR",
        "Verify active D/T register exists in [tools] when G41/G42 is enabled.",
        "rules.strict_cutter_comp = true and [tools] table.",
        ("ERR_INVALID_PARAMETER",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_unknown_d_register_flagged_on_enable",
    ),
    (
        "ERR_CUTTER_COMP_INTERFERENCE",
        "ERROR",
        "Reject concave arc radius smaller than configured tool radius under G41/G42.",
        "rules.strict_cutter_comp = true and valid arc geometry.",
        ("ERR_INVALID_ARC_GEOMETRY", "ERR_UNKNOWN_TOOL_OFFSET"),
        "examples/safe_part.nc",
        "examples/unsafe_part.nc",
    ),
    (
        "WARN_G28_WITHOUT_G91",
        "WARNING",
        "Warn when G28 with axis words runs in G90 absolute distance mode.",
        "G28 block with at least one XYZAB word under G90.",
        ("ERR_CONFLICTING_MODAL_CODES",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_g28_without_g91_warning",
    ),
)

_MACHINING_MODAL_SPECS: tuple[tuple[str, str, str, str, tuple[str, ...], str, str], ...] = (
    (
        "ERR_UNPARSED_TOKEN",
        "ERROR",
        "Reject unparsed expressions, macro variables, or overflow numeric tokens.",
        "Single-line G-code lexer in declared dialect.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_unparsed_expression_detected",
    ),
    (
        "ERR_UNKNOWN_GCODE",
        "ERROR",
        "Reject unrecognized G-code numbers outside declared modal groups.",
        "Parsed G-word on active line.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_unknown_gcode_duplicate_axis_and_modal_conflict",
    ),
    (
        "ERR_UNSUPPORTED_GCODE",
        "ERROR",
        "Explicitly reject recognized but unmodeled G-codes (e.g. G43, G54.1, G82-G89, G93, G95).",
        "Parsed G-word in unmodeled set or invalid modal context.",
        ("ERR_UNSUPPORTED_GCODE",),
        "examples/safe_part.nc",
        "tests/test_modal_boundaries.py::test_validation",
    ),
    (
        "ERR_CONFLICTING_MODAL_CODES",
        "ERROR",
        "Reject multiple G-codes from the same modal group in one block.",
        "Parsed G-words on a single block.",
        ("ERR_UNKNOWN_GCODE",),
        "examples/safe_part.nc",
        "tests/test_modal_boundaries.py::test_validation",
    ),
    (
        "ERR_MISSING_WORK_OFFSET",
        "ERROR",
        "Reject G59.1/G59.2/G59.3 when not configured in [work_offsets].",
        "Extended WCS code without [work_offsets] entry.",
        ("ERR_UNSUPPORTED_GCODE",),
        "tests/test_modal_boundaries.py::test_extended_wcs_reference",
        "tests/test_modal_boundaries.py::test_validation",
    ),
    (
        "ERR_DUPLICATE_AXIS",
        "ERROR",
        "Reject repeated XYZAB axis words in a single block.",
        "Parsed axis words on a single block.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_unknown_gcode_duplicate_axis_and_modal_conflict",
    ),
    (
        "ERR_DUPLICATE_WORD",
        "ERROR",
        "Reject repeated non-axis words (I/J/K/R/P/L/D/H/T/F/S) in one block.",
        "Parsed parameter words on a single block.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_unknown_gcode_duplicate_axis_and_modal_conflict",
    ),
    (
        "ERR_DUPLICATE_BLOCK_NUMBER",
        "ERROR",
        "Flag repeated leading N block numbers within a single program.",
        "Leading N-word on an active block.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "tests/fixtures/golden/T04_duplicate_ambiguous_blocks.nc",
    ),
    (
        "ERR_UNSUPPORTED_AXIS",
        "ERROR",
        "Reject unmodeled secondary axes C, U, V, and W.",
        "Parsed axis letter in {C, U, V, W}.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "tests/test_cncgate_review.py::test_overtravel",
    ),
    (
        "ERR_INVALID_PARAMETER",
        "ERROR",
        "Reject invalid integer/domain parameters (D/H/T/L/P, missing G81 R/Z, G92 no axis).",
        "Parsed parameter words and active modal context.",
        ("ERR_UNSUPPORTED_GCODE",),
        "examples/safe_part.nc",
        "tests/test_modal_boundaries.py::test_validation",
    ),
    (
        "ERR_CUT_WITHOUT_SPINDLE",
        "ERROR",
        "Reject cutting motion (G01/G02/G03/G81) when spindle is M05 or S <= 0.",
        "Active cutting motion mode with axis/offset words.",
        ("ERR_UNSUPPORTED_GCODE",),
        "examples/safe_part.nc",
        "examples/unsafe_part.nc",
    ),
    (
        "ERR_CUT_WITHOUT_FEED",
        "ERROR",
        "Reject cutting motion when feed rate F <= 0.",
        "Active cutting motion mode with axis/offset words.",
        ("ERR_UNSUPPORTED_GCODE",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_cut_without_feed",
    ),
    (
        "WARN_CUT_WITHOUT_COOLANT",
        "WARNING",
        "Warn on cutting motion when coolant is not M08 and require_coolant_on_cut=true.",
        "rules.require_coolant_on_cut = true.",
        ("ERR_UNSUPPORTED_GCODE",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_coolant_required_rule",
    ),
    (
        "ERR_TOOL_CHANGE_SPINDLE_ON",
        "ERROR",
        "Reject M06 tool change while spindle state is not M05.",
        "M06 word with prev_state.spindle_state != M05.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "tests/test_cncgate.py::test_tool_change_spindle_on_and_low_z",
    ),
    (
        "WARN_TOOL_CHANGE_MODAL_ACTIVE",
        "WARNING",
        "Warn on M06 while cutter comp, length comp, or canned cycle is active.",
        "M06 word with active G41/G42, G43.1, or G81.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "examples/unsafe_part.nc",
    ),
    (
        "ERR_TOOL_CHANGE_LOW_Z",
        "ERROR",
        "Reject M06 tool change when previous Z is below configured tool_change_z.",
        "M06 word with prev_state.pos_z < config.tool_change_z.",
        ("ERR_UNPARSED_TOKEN",),
        "examples/safe_part.nc",
        "examples/unsafe_part.nc",
    ),
)


def _build_pack(
    pack_id: str,
    pack_revision: str,
    description: str,
    specs: tuple[tuple[str, str, str, str, tuple[str, ...], str, str], ...],
) -> RulePack:
    rules = tuple(
        RuleSpec(
            namespace=pack_id,
            rule_id=rule_id,
            rule_revision="1.0",
            default_severity=severity,
            scope=scope,
            preconditions=preconditions,
            not_evaluable_triggers=triggers,
            positive_fixture=pos_fix,
            negative_fixture=neg_fix,
        )
        for rule_id, severity, scope, preconditions, triggers, pos_fix, neg_fix in specs
    )
    return RulePack(
        pack_id=pack_id,
        pack_revision=pack_revision,
        description=description,
        rules=rules,
    )


def get_default_registry() -> RuleRegistry:
    """Return the built-in RuleRegistry containing CNC-Gate's two core rule packs."""
    registry = RuleRegistry()
    registry.register_pack(
        _build_pack(
            _GEOMETRY_TRAVEL_NS,
            "1.0",
            "Built-in static checks for travel limits, arcs, safe-Z rapid, and cutter comp.",
            _GEOMETRY_TRAVEL_SPECS,
        )
    )
    registry.register_pack(
        _build_pack(
            _MACHINING_MODAL_NS,
            "1.0",
            "Built-in static checks for syntax, modal groups, spindle/feed/coolant, and tool changes.",
            _MACHINING_MODAL_SPECS,
        )
    )
    return registry


def format_rules_catalog(registry: RuleRegistry, output_format: str = "text") -> str:
    """Render the registered rule packs as JSON or concise plain text."""
    if output_format == "json":
        return json.dumps(registry.to_dict(), indent=2)
    if output_format != "text":
        raise ValueError(f"Unsupported rules catalog format: {output_format!r}")

    lines: list[str] = []
    for pack in registry.list_packs():
        lines.append(f"[{pack.pack_id}@{pack.pack_revision}] {pack.description}")
        for rule in pack.rules:
            lines.append(f"  - {rule.rule_id} ({rule.default_severity}): {rule.scope}")
    return "\n".join(lines)
