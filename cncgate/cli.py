"""Headless CLI entrypoint for CNC-Gate."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from cncgate import __version__
from cncgate.batch import ManifestError, run_batch
from cncgate.config import (
    DEFAULT_CONFIG_PATH,
    ProfileSourceError,
    load_config,
    load_config_with_details,
    load_config_with_source,
)
from cncgate.dialects.parser import SUPPORTED_DIALECTS
from cncgate.evidence_index import (
    ToolEvidenceEntry,
    build_shared_evidence_index,
    validate_shared_evidence_index,
)
from cncgate.input_limits import read_program_text
from cncgate.reporters.compare import (
    ReportError,
    _unique_object,
    compare_findings_with_provenance,
    compare_with_provenance,
    format_changes,
)
from cncgate.reporters.file_output import ReportOutputConflict, write_report
from cncgate.reporters.finding_diff import format_finding_changes
from cncgate.reporters.formatter import format_counts_json, format_json, format_sarif, format_text
from cncgate.reporters.html_viewer import render_batch_html
from cncgate.reporters.provenance import format_profile, make_provenance
from cncgate.reporters.report_v2 import format_v2_json, format_v2_redacted_json
from cncgate.rules.engine import validate_gcode
from cncgate.rules.registry import format_rules_catalog, get_default_registry
from cncgate.service import analyze_gcode


def _print_result(output: str, *, json_output: bool = False) -> None:
    """Escape only when the destination cannot represent the report as written."""
    encoding = sys.stdout.encoding
    if encoding:
        try:
            output.encode(encoding)
        except UnicodeEncodeError:
            if json_output:
                # JSON requires surrogate-pair escapes for characters outside the BMP.
                output = json.dumps(json.loads(output), indent=2, ensure_ascii=True)
            else:
                output = output.encode(encoding, errors="backslashreplace").decode(encoding)
    print(output)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cncgate",
        description="CNC-Gate: Headless static G-code linter for travel limits, modal state, and selected cutter compensation rules within declared scope.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_p = subparsers.add_parser("check", help="Validate a G-code file")
    check_p.add_argument("file", help="Path to the G-code (.nc/.gcode/.tap) file")
    check_p.add_argument(
        "--dialect",
        choices=SUPPORTED_DIALECTS,
        default=None,
        help="G-code dialect (overrides .cncgate.toml)",
    )
    check_p.add_argument("--config", default=None, help="Path to .cncgate.toml config file")
    check_p.add_argument(
        "--format",
        choices=("text", "json", "sarif"),
        default="text",
        help="Output format (default: text)",
    )
    check_p.add_argument(
        "--counts-only",
        action="store_true",
        help="With --format json, omit source details and coordinates; keep counts and provenance",
    )
    check_p.add_argument(
        "--out",
        default=None,
        help="Report path (cannot be the input, --config, or the default .cncgate.toml)",
    )
    check_p.add_argument(
        "--report-version",
        choices=("1", "2"),
        default="1",
        help="JSON report schema version (default: 1)",
    )
    check_p.add_argument(
        "--require-profile",
        action="store_true",
        help="Require an explicit or working-directory .cncgate.toml profile",
    )

    profile_p = subparsers.add_parser(
        "profile", help="Inspect the effective static checker profile without a program"
    )
    profile_p.add_argument(
        "--config", help="Explicit TOML profile (takes precedence over the current directory)"
    )
    profile_p.add_argument(
        "--dialect", choices=SUPPORTED_DIALECTS, help="Override the profile dialect"
    )
    profile_p.add_argument("--format", choices=("text", "json"), default="text")
    profile_p.add_argument(
        "--require-profile",
        action="store_true",
        help="Require an explicit or working-directory .cncgate.toml profile",
    )

    compare_p = subparsers.add_parser(
        "compare",
        help="Compare rule counts in two saved JSON reports",
        description=(
            "Compare counts, not individual findings. Recorded version, dialect and profile must match. "
            "Exit 0: no count increased; 1: a count increased; 2: invalid input, mismatched or required-but-missing provenance."
        ),
    )
    compare_p.add_argument("baseline", type=Path, help="Earlier CNC-Gate JSON report")
    compare_p.add_argument("candidate", type=Path, help="New CNC-Gate JSON report")
    compare_p.add_argument("--format", choices=("text", "json"), default="text")
    compare_p.add_argument(
        "--out", type=Path, help="Save the UTF-8 comparison here instead of printing to stdout"
    )
    compare_p.add_argument(
        "--increases-only",
        action="store_true",
        help="Show only increases in rule counts, without changing comparison exit codes",
    )
    compare_p.add_argument(
        "--require-provenance",
        action="store_true",
        help="Require recorded checker/profile metadata and a consistent check exit code when present",
    )
    compare_p.add_argument(
        "--match",
        choices=("counts", "findings"),
        default="counts",
        help="Comparison mode: rule counts (default) or finding-level diff",
    )

    batch_p = subparsers.add_parser(
        "batch",
        help="Validate and policy-gate a bounded project manifest of G-code programs",
    )
    batch_p.add_argument("manifest", type=Path, help="Path to project.toml batch manifest")
    batch_p.add_argument(
        "--out-dir",
        type=Path,
        required=True,
        help="Output directory for batch reports, diffs, and index",
    )
    batch_p.add_argument(
        "--match",
        choices=("counts", "findings"),
        default="findings",
        help="Baseline comparison mode (default: findings)",
    )
    batch_p.add_argument(
        "--require-provenance",
        action="store_true",
        help="Require matching report provenance on baseline comparisons",
    )
    batch_p.add_argument(
        "--policy",
        type=Path,
        default=None,
        help="Optional TOML policy configuration file",
    )
    batch_p.add_argument(
        "--sarif-dir",
        type=Path,
        default=None,
        help="Optional directory for per-case SARIF v2.1.0 outputs",
    )
    batch_p.add_argument(
        "--redacted",
        action="store_true",
        help="Write redacted shareable v2 summaries to reports/",
    )
    batch_p.add_argument(
        "--html",
        type=Path,
        default=None,
        help="Optional output path for zero-script HTML review aid",
    )

    rules_p = subparsers.add_parser(
        "rules",
        help="List built-in static rule packs and rule metadata",
    )
    rules_p.add_argument("--format", choices=("text", "json"), default="text")

    view_p = subparsers.add_parser(
        "view",
        help="Render a zero-script HTML review aid from a saved batch or redacted index JSON",
    )
    view_p.add_argument(
        "index_json", type=Path, help="Path to batch-index.json or redacted-index.json"
    )
    view_p.add_argument("--out", type=Path, required=True, help="Output HTML file path")

    ev_p = subparsers.add_parser(
        "evidence-index",
        help="Build or validate an ADR-04 shared multi-tool evidence index",
    )
    ev_sub = ev_p.add_subparsers(dest="evidence_command", required=True)
    ev_build = ev_sub.add_parser("build", help="Build a shared evidence index JSON")
    ev_build.add_argument("--work-order", required=True, help="Work order identifier")
    ev_build.add_argument(
        "--entry",
        action="append",
        required=True,
        dest="entries",
        help="Entry spec: <tool>:<version>:<scope>:<status>:<artifact_path>",
    )
    ev_build.add_argument("--out", type=Path, required=True, help="Output index JSON path")

    ev_val = ev_sub.add_parser(
        "validate",
        help="Validate index schema only; does not read or verify referenced artifacts",
    )
    ev_val.add_argument("index_json", type=Path, help="Path to shared evidence index JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "check" and args.counts_only and args.format != "json":
        parser.error("--counts-only requires --format json")
    if args.command == "check" and args.report_version == "2" and args.format != "json":
        parser.error("--report-version 2 requires --format json")

    if args.command == "profile":
        try:
            cfg, source = load_config_with_source(args.config, require_profile=args.require_profile)
        except FileNotFoundError:
            message = "Config file not found."
        except (OSError, UnicodeDecodeError):
            message = "Cannot read the config as a UTF-8 TOML file."
        except tomllib.TOMLDecodeError:
            message = "Invalid TOML syntax in the config file."
        except ProfileSourceError as exc:
            message = str(exc)
        except ValueError:
            message = "Invalid config settings; check field types and allowed values."
        else:
            _print_result(
                format_profile(cfg, args.dialect, source, args.format),
                json_output=args.format == "json",
            )
            return 0
        print(f"Error: {message}", file=sys.stderr)
        return 2

    if args.command == "compare":
        try:
            if args.match == "findings":
                changeset = compare_findings_with_provenance(
                    args.baseline, args.candidate, require_provenance=args.require_provenance
                )
                output = format_finding_changes(
                    changeset, args.format, increases_only=args.increases_only
                )
                if args.out is not None:
                    write_report(
                        args.out, output + "\n", input_files=(args.baseline, args.candidate)
                    )
                note = changeset.provenance_note
                exit_code = changeset.exit_code
            else:
                changes, note = compare_with_provenance(
                    args.baseline, args.candidate, require_provenance=args.require_provenance
                )
                output = format_changes(changes, args.format, increases_only=args.increases_only)
                if args.out is not None:
                    write_report(
                        args.out, output + "\n", input_files=(args.baseline, args.candidate)
                    )
                exit_code = int(any(c.delta > 0 for c in changes))
        except (ReportError, ReportOutputConflict) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        except OSError as exc:
            print(f"Error writing output file: {exc}", file=sys.stderr)
            return 2
        if note:
            print(f"Note: {note}", file=sys.stderr)
        if args.out is None:
            _print_result(output, json_output=args.format == "json")
        return exit_code

    if args.command == "rules":
        catalog = format_rules_catalog(get_default_registry(), output_format=args.format)
        _print_result(catalog, json_output=args.format == "json")
        return 0

    if args.command == "view":
        try:
            raw = args.index_json.read_bytes().decode("utf-8-sig")
            data = json.loads(raw, object_pairs_hook=_unique_object)
            if (
                not isinstance(data, dict)
                or not isinstance(data.get("cases"), list)
                or not isinstance(data.get("gate_decision"), str)
            ):
                raise ReportError(
                    f"{args.index_json}: expected a CNC-Gate batch-index or redacted-index JSON object"
                )
            html_output = render_batch_html(data)
            write_report(args.out, html_output, input_files=(args.index_json,))
        except (ReportError, ReportOutputConflict, ValueError, UnicodeDecodeError, OSError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        return 0

    if args.command == "evidence-index":
        if args.evidence_command == "build":
            try:
                built_entries: list[ToolEvidenceEntry] = []
                input_paths: list[Path] = []
                now_utc = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
                for raw_entry in args.entries:
                    parts = raw_entry.split(":", 4)
                    if len(parts) != 5:
                        raise ValueError(
                            "Invalid --entry format; expected <tool>:<version>:<scope>:<status>:<artifact_path>."
                        )
                    tool_name, tool_ver, scope, status, art_raw = parts
                    art_path = Path(art_raw)
                    if not art_path.is_file():
                        raise FileNotFoundError(f"Artifact file not found: {art_path}")
                    digest = hashlib.sha256(art_path.read_bytes()).hexdigest()
                    if art_path.is_absolute() or ".." in art_path.parts:
                        safe_ref = art_path.name
                    else:
                        safe_ref = art_path.as_posix()
                    built_entries.append(
                        ToolEvidenceEntry(
                            tool_name=tool_name,
                            tool_version=tool_ver,
                            declared_scope=scope,
                            independent_status=status,
                            artifact_ref=safe_ref,
                            artifact_sha256=digest,
                            recorded_at_utc=now_utc,
                        )
                    )
                    input_paths.append(art_path)
                payload = build_shared_evidence_index(args.work_order, built_entries)
                write_report(
                    args.out,
                    json.dumps(payload, indent=2) + "\n",
                    input_files=tuple(input_paths),
                )
            except (ReportOutputConflict, ValueError, FileNotFoundError, OSError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2
            _print_result(
                json.dumps(
                    {"work_order_id": args.work_order, "entries": len(built_entries)},
                    indent=2,
                ),
                json_output=True,
            )
            return 0

        if args.evidence_command == "validate":
            try:
                raw = args.index_json.read_bytes().decode("utf-8-sig")
                data = json.loads(raw, object_pairs_hook=_unique_object)
                if not isinstance(data, dict):
                    raise TypeError("Shared evidence index must be a JSON object.")
                idx = validate_shared_evidence_index(data)
            except (ReportError, TypeError, ValueError, UnicodeDecodeError, OSError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2
            _print_result(
                json.dumps(
                    {
                        "valid": True,
                        "verification": "schema_only",
                        "artifact_content_verified": False,
                        "index_schema": idx.index_schema,
                        "work_order_id": idx.work_order_id,
                        "entries": len(idx.entries),
                    },
                    indent=2,
                ),
                json_output=True,
            )
            return 0

    if args.command == "batch":
        try:
            batch_res = run_batch(
                args.manifest,
                args.out_dir,
                match_mode=args.match,
                require_provenance=args.require_provenance,
                policy_path=args.policy,
                sarif_dir=args.sarif_dir,
                redacted=args.redacted,
                html_out=args.html,
            )
        except (ManifestError, ReportOutputConflict, ValueError, OSError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        _print_result(
            json.dumps(
                {
                    "gate_decision": batch_res.decision.gate_decision,
                    "total_cases": batch_res.decision.total_cases,
                    "exit_code": batch_res.exit_code,
                },
                indent=2,
            ),
            json_output=True,
        )
        return batch_res.exit_code

    if args.command == "check":
        target = Path(args.file)
        if not target.exists():
            print(f"Error: File not found: {target}", file=sys.stderr)
            return 1

        try:
            if args.format == "json" and args.report_version == "2":
                cfg, profile_source, unknown_keys = load_config_with_details(
                    args.config, require_profile=args.require_profile
                )
                gcode_text = read_program_text(target)
                report_v2 = analyze_gcode(
                    gcode_text,
                    dialect=args.dialect,
                    config=cfg,
                    profile_source=profile_source,
                    strict_source=args.require_profile,
                    unknown_keys=unknown_keys,
                )
                result = report_v2.result
                output = (
                    format_v2_redacted_json(report_v2)
                    if args.counts_only
                    else format_v2_json(report_v2)
                )
            else:
                if args.require_profile:
                    cfg, _, _ = load_config_with_details(args.config, require_profile=True)
                else:
                    cfg = load_config(args.config)
                gcode_text = read_program_text(target)
                result = validate_gcode(gcode_text, dialect=args.dialect, config=cfg)
                if args.format == "json":
                    provenance = make_provenance(cfg, args.dialect)
                    formatter = format_counts_json if args.counts_only else format_json
                    output = formatter(result, provenance=provenance)
                elif args.format == "sarif":
                    output = format_sarif(result, target_file=str(target))
                else:
                    output = format_text(result, target_file=str(target))
        except (FileNotFoundError, OSError, UnicodeDecodeError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        if args.out:
            config_files = (DEFAULT_CONFIG_PATH,)
            if args.config is not None:
                config_files += (Path(args.config),)
            try:
                write_report(
                    Path(args.out), output, input_files=(target,), config_files=config_files
                )
            except ReportOutputConflict as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            except OSError as exc:
                print(f"Error writing output file: {exc}", file=sys.stderr)
                return 1
        else:
            _print_result(output, json_output=args.format in ("json", "sarif"))

        return result.exit_code

    return 0


if __name__ == "__main__":
    sys.exit(main())
