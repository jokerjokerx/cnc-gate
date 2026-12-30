"""Independent multi-tool evidence index schema and fail-closed validator."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from unicodedata import normalize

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

_SHA256_HEX_RE = re.compile(r"[0-9a-f]{64}")
_UTC_TIMESTAMP_RE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|\+00:00)"
)
_WINDOWS_RESERVED = re.compile(
    r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)", re.IGNORECASE
)
_INDEX_KEYS = frozenset({"index_schema", "work_order_id", "non_certification_notice", "entries"})
_ENTRY_KEYS = frozenset(
    {
        "tool_name",
        "tool_version",
        "declared_scope",
        "independent_status",
        "artifact_ref",
        "artifact_sha256",
        "recorded_at_utc",
    }
)

DEFAULT_NON_CERTIFICATION_NOTICE = (
    "Each tool entry records independent static/virtual evidence within its own declared scope. "
    "This index does not combine results into a unified pass verdict or certify physical machine safety. "
    "Validation checks the structure and declared references only, not artifact existence, "
    "content, digest equality, origin, or accuracy. Identifiers and digests are not anonymous."
)


@dataclass(frozen=True)
class ToolEvidenceEntry:
    """Author-declared independent evidence reference; digest text is not attestation."""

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
    """Author-declared work-order index; no artifact content verification is performed."""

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
    pending = [obj]
    seen: set[int] = set()
    while pending:
        item = pending.pop()
        if not isinstance(item, (dict, list)) or id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, dict):
            for key, value in item.items():
                key_lower = str(key).lower()
                if key_lower in FORBIDDEN_UNIFIED_KEYS:
                    raise ValueError(
                        f"Forbidden unified verdict key '{key_lower}' in shared evidence index."
                    )
                if key_lower in FORBIDDEN_RAW_SOURCE_KEYS:
                    raise ValueError(
                        f"Forbidden raw source key '{key_lower}' in shared evidence index."
                    )
                pending.append(value)
        else:
            pending.extend(item)


def _validate_keys(data: dict[str, object], allowed: frozenset[str], label: str) -> None:
    if data.keys() - allowed:
        # Unknown field names themselves may contain customer information.
        raise ValueError(f"{label} contains fields outside the index schema.")
    if allowed - data.keys():
        raise ValueError(f"{label} is missing required fields.")


def _validate_artifact_ref(ref: object) -> str:
    """Accept portable POSIX-style relative names only; never resolve or open them."""
    message = "artifact_ref must be an unambiguous portable relative path."
    if (
        not isinstance(ref, str)
        or not ref
        or ref != ref.strip()
        or not ref.isprintable()
        or any(char in ref for char in '\\:%<>|?*"')
    ):
        raise ValueError(message)
    # Split literally; pathlib normalization would discard ambiguous empty or dot segments.
    for part in ref.split("/"):
        if (
            part in ("", ".", "..")
            or part.endswith((" ", "."))
            or _WINDOWS_RESERVED.fullmatch(part.split(".", 1)[0].rstrip(" ")) is not None
        ):
            raise ValueError(message)
    return ref


def _validate_recorded_at_utc(value: object) -> str:
    if not isinstance(value, str) or not _UTC_TIMESTAMP_RE.fullmatch(value):
        raise ValueError("recorded_at_utc must be a valid ISO 8601 UTC timestamp.")
    try:
        datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("recorded_at_utc must be a valid ISO 8601 UTC timestamp.") from exc
    return value


def _require_non_empty_str(val: object, field_name: str) -> str:
    if not isinstance(val, str) or not val.strip() or not val.isprintable():
        raise ValueError(f"Field '{field_name}' must be a non-empty string.")
    return val.strip()


def validate_shared_evidence_index(data: dict[str, object]) -> SharedEvidenceIndex:
    """Validate schema and declarations only; do not read referenced artifacts.

    A structurally valid index may refer to missing, changed, or untrusted files.
    This function does not verify the bytes, origin, declared scope or verdict, and
    does not make an index anonymous or safe to publish.
    """
    if not isinstance(data, dict):
        raise ValueError("Shared evidence index must be a JSON object.")  # noqa: TRY004
    _scan_forbidden_keys(data)

    schema = data.get("index_schema")
    if type(schema) is not int or schema != 1:
        raise ValueError("Unsupported index_schema; expected integer 1.")
    _validate_keys(data, _INDEX_KEYS, "Shared evidence index")

    work_order_id = _require_non_empty_str(data.get("work_order_id"), "work_order_id")
    notice = _require_non_empty_str(
        data.get("non_certification_notice"), "non_certification_notice"
    )
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list):
        raise ValueError("Field 'entries' must be a list.")  # noqa: TRY004

    parsed_entries: list[ToolEvidenceEntry] = []
    seen_refs: set[str] = set()
    for idx, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            raise ValueError(f"entries[{idx}] must be an object.")  # noqa: TRY004
        _validate_keys(item, _ENTRY_KEYS, f"entries[{idx}]")
        tool_name = _require_non_empty_str(item.get("tool_name"), f"entries[{idx}].tool_name")
        if tool_name not in ALLOWED_TOOL_NAMES:
            raise ValueError(f"Unsupported tool_name in entries[{idx}].")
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
        # Avoid aliases that cannot identify distinct artifacts on all consumers.
        ref_key = normalize("NFC", artifact_ref).casefold()
        if ref_key in seen_refs:
            raise ValueError(f"entries[{idx}].artifact_ref duplicates a previous reference.")
        seen_refs.add(ref_key)
        artifact_sha256 = item.get("artifact_sha256")
        if not isinstance(artifact_sha256, str) or not _SHA256_HEX_RE.fullmatch(artifact_sha256):
            raise ValueError(f"entries[{idx}].artifact_sha256 must be 64 lowercase hex characters.")
        recorded_at_utc = _validate_recorded_at_utc(item.get("recorded_at_utc"))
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
    # Validate first; sorting malformed fields before validation can raise an unrelated TypeError.
    if any(not isinstance(entry, ToolEvidenceEntry) for entry in entries):
        raise ValueError("Each evidence entry must be a ToolEvidenceEntry.")
    payload: dict[str, object] = {
        "index_schema": 1,
        "work_order_id": work_order_id,
        "non_certification_notice": DEFAULT_NON_CERTIFICATION_NOTICE,
        "entries": [entry.to_dict() for entry in entries],
    }
    validated = validate_shared_evidence_index(payload)
    ordered = tuple(sorted(validated.entries, key=lambda e: (e.tool_name, e.artifact_ref)))
    return SharedEvidenceIndex(
        index_schema=validated.index_schema,
        work_order_id=validated.work_order_id,
        entries=ordered,
        non_certification_notice=validated.non_certification_notice,
    ).to_dict()
