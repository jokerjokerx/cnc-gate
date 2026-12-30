"""Independent multi-tool evidence index schema and fail-closed validator."""

from __future__ import annotations

import re
from dataclasses import dataclass

ALLOWED_TOOL_NAMES = frozenset({"stepdiff", "cnc-gate", "plc-fat-gym"})
FORBIDDEN_UNIFIED_KEYS = frozenset(
    {
        "overall_pass",
        "overall_green",
        "combined_green",
        "unified_status",
        "unified_verdict",
        "machine_approved",
        "safety_certified",
    }
)
FORBIDDEN_RAW_SOURCE_KEYS = frozenset({"raw_gcode", "raw_line", "step_content", "st_source"})

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_WIN_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")

DEFAULT_NON_CERTIFICATION_NOTICE = (
    "Each tool entry records independent static/virtual evidence within its own declared scope. "
    "This index does not combine results into a unified pass verdict or certify physical machine safety."
)


@dataclass(frozen=True)
class ToolEvidenceEntry:
    """Single tool's independent evidence reference for a work order."""

    tool_name: str
    tool_version: str
    declared_scope: str
    independent_status: str
    artifact_ref: str
    artifact_sha256: str
    recorded_at_utc: str

    def to_dict(self) -> dict[str, object]:
        return {
            "tool_name": self.tool_name,
            "tool_version": self.tool_version,
            "declared_scope": self.declared_scope,
            "independent_status": self.independent_status,
            "artifact_ref": self.artifact_ref,
            "artifact_sha256": self.artifact_sha256,
            "recorded_at_utc": self.recorded_at_utc,
        }


@dataclass(frozen=True)
class SharedEvidenceIndex:
    """Work-order index linking independent tool evidence without unified green-light claims."""

    index_schema: int
    work_order_id: str
    entries: tuple[ToolEvidenceEntry, ...]
    non_certification_notice: str = DEFAULT_NON_CERTIFICATION_NOTICE

    def to_dict(self) -> dict[str, object]:
        return {
            "index_schema": self.index_schema,
            "work_order_id": self.work_order_id,
            "non_certification_notice": self.non_certification_notice,
            "entries": [e.to_dict() for e in self.entries],
        }


def _scan_forbidden_keys(obj: object) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            key_lower = str(key).lower()
            if key_lower in FORBIDDEN_UNIFIED_KEYS:
                raise ValueError(f"Forbidden unified verdict key '{key}' in shared evidence index.")
            if key_lower in FORBIDDEN_RAW_SOURCE_KEYS:
                raise ValueError(f"Forbidden raw source key '{key}' in shared evidence index.")
            _scan_forbidden_keys(value)
    elif isinstance(obj, list):
        for item in obj:
            _scan_forbidden_keys(item)


def _validate_artifact_ref(ref: object) -> str:
    if not isinstance(ref, str) or not ref.strip():
        raise ValueError("artifact_ref must be a non-empty relative path.")
    cleaned = ref.strip()
    if (
        cleaned.startswith(("/", "\\", "\\\\"))
        or _WIN_ABS_RE.match(cleaned)
        or ".." in cleaned.replace("\\", "/").split("/")
    ):
        raise ValueError(
            f"artifact_ref '{cleaned}' must be a relative path without '..' traversal."
        )
    return cleaned


def _require_non_empty_str(val: object, field_name: str) -> str:
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"Field '{field_name}' must be a non-empty string.")
    return val.strip()


def validate_shared_evidence_index(data: dict[str, object]) -> SharedEvidenceIndex:
    """Validate a shared evidence index dict fail-closed and return SharedEvidenceIndex."""
    if not isinstance(data, dict):
        raise ValueError("Shared evidence index must be a JSON object.")  # noqa: TRY004
    _scan_forbidden_keys(data)

    schema = data.get("index_schema")
    if type(schema) is not int or schema != 1:
        raise ValueError(f"Unsupported index_schema: {schema!r}")

    work_order_id = _require_non_empty_str(data.get("work_order_id"), "work_order_id")
    notice = _require_non_empty_str(
        data.get("non_certification_notice"), "non_certification_notice"
    )
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list):
        raise ValueError("Field 'entries' must be a list.")  # noqa: TRY004

    parsed_entries: list[ToolEvidenceEntry] = []
    for idx, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            raise ValueError(f"entries[{idx}] must be an object.")  # noqa: TRY004
        tool_name = _require_non_empty_str(item.get("tool_name"), f"entries[{idx}].tool_name")
        if tool_name not in ALLOWED_TOOL_NAMES:
            raise ValueError(f"Unsupported tool_name '{tool_name}' in entries[{idx}].")
        tool_version = _require_non_empty_str(
            item.get("tool_version"), f"entries[{idx}].tool_version"
        )
        declared_scope = _require_non_empty_str(
            item.get("declared_scope"), f"entries[{idx}].declared_scope"
        )
        independent_status = _require_non_empty_str(
            item.get("independent_status"), f"entries[{idx}].independent_status"
        )
        artifact_ref = _validate_artifact_ref(item.get("artifact_ref"))
        artifact_sha256 = _require_non_empty_str(
            item.get("artifact_sha256"), f"entries[{idx}].artifact_sha256"
        )
        if not _SHA256_HEX_RE.match(artifact_sha256):
            raise ValueError(f"entries[{idx}].artifact_sha256 must be 64 lowercase hex characters.")
        recorded_at_utc = _require_non_empty_str(
            item.get("recorded_at_utc"), f"entries[{idx}].recorded_at_utc"
        )
        parsed_entries.append(
            ToolEvidenceEntry(
                tool_name=tool_name,
                tool_version=tool_version,
                declared_scope=declared_scope,
                independent_status=independent_status,
                artifact_ref=artifact_ref,
                artifact_sha256=artifact_sha256,
                recorded_at_utc=recorded_at_utc,
            )
        )

    return SharedEvidenceIndex(
        index_schema=1,
        work_order_id=work_order_id,
        entries=tuple(parsed_entries),
        non_certification_notice=notice,
    )


def build_shared_evidence_index(
    work_order_id: str,
    entries: list[ToolEvidenceEntry],
) -> dict[str, object]:
    """Build and validate a deterministic, JSON-serializable shared evidence index."""
    sorted_entries = sorted(entries, key=lambda e: (e.tool_name, e.artifact_ref))
    payload: dict[str, object] = {
        "index_schema": 1,
        "work_order_id": work_order_id,
        "non_certification_notice": DEFAULT_NON_CERTIFICATION_NOTICE,
        "entries": [e.to_dict() for e in sorted_entries],
    }
    validated = validate_shared_evidence_index(payload)
    return validated.to_dict()
