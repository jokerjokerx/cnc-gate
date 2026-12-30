from __future__ import annotations

from cncgate.rules.engine import Diagnostic

# The engine's detailed messages may contain literal program tokens, offsets,
# identifiers or positions. This MCP view intentionally uses fixed text.
_REVIEW_MESSAGES = {
    "ERR_UNPARSED_TOKEN": "Unparsed program token.",
    "ERR_UNKNOWN_GCODE": "Unknown motion or modal code.",
    "ERR_UNSUPPORTED_GCODE": "Operation is outside the modeled subset.",
    "ERR_CONFLICTING_MODAL_CODES": "Conflicting modal or motion commands.",
    "ERR_MISSING_WORK_OFFSET": "A required work offset is not configured.",
    "ERR_DUPLICATE_AXIS": "Duplicate axis in one block.",
    "ERR_DUPLICATE_WORD": "Duplicate parameter in one block.",
    "ERR_UNSUPPORTED_AXIS": "Axis is outside the modeled subset.",
    "ERR_INVALID_PARAMETER": "Invalid parameter for the modeled operation.",
    "ERR_INVALID_ARC_GEOMETRY": "Invalid modeled arc geometry.",
    "ERR_SOFT_LIMIT_EXCEEDED": "Modeled position exceeds a configured travel limit.",
    "WARN_RAPID_BELOW_SAFE_Z": "Modeled rapid move below configured review height.",
    "ERR_CUT_WITHOUT_SPINDLE": "Modeled cutting state lacks spindle activation.",
    "ERR_CUT_WITHOUT_FEED": "Modeled cutting state lacks feed.",
    "WARN_CUT_WITHOUT_COOLANT": "Modeled cutting state lacks configured coolant state.",
    "ERR_TOOL_CHANGE_SPINDLE_ON": "Tool-change block retains spindle activation.",
    "WARN_TOOL_CHANGE_MODAL_ACTIVE": "Tool-change block retains an active modal state.",
    "ERR_TOOL_CHANGE_LOW_Z": "Tool-change position is below configured review height.",
    "ERR_CUTTER_COMP_ARC_ENTRY_EXIT": "Unsupported cutter compensation arc entry or exit.",
    "ERR_UNKNOWN_TOOL_OFFSET": "Required tool offset is not configured.",
    "ERR_CUTTER_COMP_INTERFERENCE": "Modeled cutter compensation rule has a finding.",
    "WARN_G28_WITHOUT_G91": "Reference return warrants review of coordinate mode.",
    "ERR_DUPLICATE_BLOCK_NUMBER": "Duplicate block number.",
}


def diagnostic_view(diagnostic: Diagnostic) -> dict[str, object]:
    """Return only the fields needed to locate and review a static finding."""
    return {
        "line": diagnostic.line,
        "rule_id": diagnostic.rule_id,
        "severity": diagnostic.severity.value,
        "message": _REVIEW_MESSAGES.get(diagnostic.rule_id, "Static rule finding."),
        "suggestion": "Review this rule and line in the local program and full local report.",
    }


def envelope_view(envelope: dict[str, dict[str, float]]) -> dict[str, dict[str, float]]:
    """Keep only the documented numeric XYZ calculation, not arbitrary extra fields."""
    return {
        bound: {axis: envelope[bound][axis] for axis in ("x", "y", "z") if axis in envelope[bound]}
        for bound in ("min", "max")
        if bound in envelope
    }
