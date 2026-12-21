"""Headless CLI entrypoint for CNC-Gate."""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from pathlib import Path

from cncgate import __version__
from cncgate.config import DEFAULT_CONFIG_PATH, load_config, load_config_with_source
from cncgate.dialects.parser import SUPPORTED_DIALECTS
from cncgate.reporters.compare import ReportError, compare_with_provenance, format_changes
from cncgate.reporters.file_output import ReportOutputConflict, write_report
from cncgate.reporters.formatter import format_counts_json, format_json, format_sarif, format_text
from cncgate.reporters.provenance import format_profile, make_provenance
from cncgate.rules.engine import validate_gcode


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
        description="CNC-Gate: Headless G-code static safety, cutter compensation & travel-limit validator.",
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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "check" and args.counts_only and args.format != "json":
        parser.error("--counts-only requires --format json")

    if args.command == "profile":
        try:
            cfg, source = load_config_with_source(args.config)
        except FileNotFoundError:
            message = "Config file not found."
        except (OSError, UnicodeDecodeError):
            message = "Cannot read the config as a UTF-8 TOML file."
        except tomllib.TOMLDecodeError:
            message = "Invalid TOML syntax in the config file."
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
            changes, note = compare_with_provenance(
                args.baseline, args.candidate, require_provenance=args.require_provenance
            )
            output = format_changes(changes, args.format, increases_only=args.increases_only)
            if args.out is not None:
                write_report(args.out, output + "\n", input_files=(args.baseline, args.candidate))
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
        return int(any(c.delta > 0 for c in changes))

    if args.command == "check":
        target = Path(args.file)
        if not target.exists():
            print(f"Error: File not found: {target}", file=sys.stderr)
            return 1

        try:
            cfg = load_config(args.config)
            gcode_text = target.read_text(encoding="utf-8-sig", errors="strict")
            result = validate_gcode(gcode_text, dialect=args.dialect, config=cfg)
        except (FileNotFoundError, OSError, UnicodeDecodeError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        if args.format == "json":
            provenance = make_provenance(cfg, args.dialect)
            formatter = format_counts_json if args.counts_only else format_json
            output = formatter(result, provenance=provenance)
        elif args.format == "sarif":
            output = format_sarif(result, target_file=str(target))
        else:
            output = format_text(result, target_file=str(target))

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
