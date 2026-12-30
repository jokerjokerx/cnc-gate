"""Tests for docs/capability.csv, capability-matrix.md, and honest static-scope wording."""

from __future__ import annotations

import ast
import csv
from pathlib import Path

from cncgate.cli import build_parser
from cncgate.dialects.parser import SUPPORTED_DIALECTS

REPO_ROOT = Path(__file__).resolve().parent.parent
CAPABILITY_CSV = REPO_ROOT / "docs" / "capability.csv"
CAPABILITY_MATRIX = REPO_ROOT / "docs" / "capability-matrix.md"

EXPECTED_COLUMNS = [
    "feature_id",
    "dialect",
    "category",
    "feature",
    "support_status",
    "preconditions",
    "limitations",
    "code_reference",
    "fixture_id",
]
ALLOWED_STATUSES = {"supported", "parsed_only", "explicitly_rejected", "unmodeled"}


def _top_level_symbols(py_path: Path) -> set[str]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    symbols: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    symbols.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            symbols.add(node.target.id)
    return symbols


def _mcp_tool_docstrings() -> dict[str, str]:
    mcp_path = REPO_ROOT / "cncgate" / "mcp_server.py"
    tree = ast.parse(mcp_path.read_text(encoding="utf-8"), filename=str(mcp_path))
    docs: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in {
            "validate",
            "simulate_trace",
            "suggest_fix",
        }:
            docs[node.name] = ast.get_docstring(node) or ""
    return docs


def test_capability_csv_schema_and_references() -> None:
    assert CAPABILITY_CSV.is_file(), "docs/capability.csv must exist"
    with CAPABILITY_CSV.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == EXPECTED_COLUMNS
        rows = list(reader)

    assert len(rows) >= 20
    seen_ids: set[str] = set()
    symbol_cache: dict[Path, set[str]] = {}

    for row in rows:
        for col in EXPECTED_COLUMNS:
            assert row[col] and row[col].strip(), f"Empty '{col}' in row {row}"

        fid = row["feature_id"]
        assert fid not in seen_ids, f"Duplicate feature_id: {fid}"
        seen_ids.add(fid)

        status = row["support_status"]
        assert status in ALLOWED_STATUSES, f"Invalid support_status '{status}' in {fid}"

        code_ref = row["code_reference"]
        assert ":" in code_ref, f"code_reference must be file:symbol in {fid}: {code_ref}"
        rel_file, symbol = code_ref.split(":", 1)
        src_path = REPO_ROOT / rel_file
        assert src_path.is_file(), f"Missing code_reference file '{rel_file}' in {fid}"
        if src_path not in symbol_cache:
            symbol_cache[src_path] = _top_level_symbols(src_path)
        assert symbol in symbol_cache[src_path], (
            f"Symbol '{symbol}' not found in '{rel_file}' for {fid}"
        )

        fixture_id = row["fixture_id"]
        if status == "supported":
            assert fixture_id != "N/A", f"supported row {fid} must cite a real fixture_id"
            if "::" in fixture_id:
                test_rel, test_fn = fixture_id.split("::", 1)
                test_path = REPO_ROOT / test_rel
                assert test_path.is_file(), f"Missing test file '{test_rel}' in {fid}"
                if test_path not in symbol_cache:
                    symbol_cache[test_path] = _top_level_symbols(test_path)
                assert test_fn in symbol_cache[test_path], (
                    f"Test '{test_fn}' not found in '{test_rel}' for {fid}"
                )
            else:
                assert (REPO_ROOT / fixture_id).is_file(), (
                    f"Missing fixture file '{fixture_id}' in {fid}"
                )


def test_capability_csv_covers_dialects_and_unmodeled_domains() -> None:
    with CAPABILITY_CSV.open("r", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    supported_dialects = {
        r["dialect"]
        for r in rows
        if r["category"] == "dialect" and r["support_status"] == "supported"
    }
    assert supported_dialects == set(SUPPORTED_DIALECTS)

    unmodeled_or_rejected = {
        r["feature_id"]: r["support_status"]
        for r in rows
        if r["support_status"] in {"explicitly_rejected", "unmodeled"}
    }
    for required_id in (
        "SYNTAX_EXPRESSIONS",
        "WCS_G54_1",
        "COMP_G43_TABLE",
        "CYCLE_G82_G89",
        "FEED_G93_G95",
        "MCODE_ARBITRARY",
        "UNMODELED_COLLISION",
        "UNMODELED_DYNAMICS",
        "UNMODELED_COMP_PATH",
        "UNMODELED_MACROS",
    ):
        assert required_id in unmodeled_or_rejected


def test_mcp_tool_descriptions_honest_static_scope() -> None:
    docs = _mcp_tool_docstrings()
    assert set(docs) == {"validate", "simulate_trace", "suggest_fix"}

    validate_doc = docs["validate"].lower()
    assert "for collisions" not in validate_doc
    assert "spindle safety" not in validate_doc
    assert "static" in validate_doc

    sim_doc = docs["simulate_trace"].lower()
    assert "static" in sim_doc
    assert "not physical" in sim_doc

    fix_doc = docs["suggest_fix"].lower()
    assert "deterministic" in fix_doc
    assert "review" in fix_doc
    assert "does not auto-apply" in fix_doc


def test_cli_help_honest_static_scope() -> None:
    help_text = build_parser().format_help().lower()
    assert "static" in help_text
    assert "safety certification" not in help_text
    assert "static safety" not in help_text
    assert "collision" not in help_text


def test_readme_and_matrix_links_consistent() -> None:
    matrix_text = CAPABILITY_MATRIX.read_text(encoding="utf-8")
    assert "capability.csv" in matrix_text

    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_zh = (REPO_ROOT / "README.zh-CN.md").read_text(encoding="utf-8")

    for doc in (readme_en, readme_zh):
        assert "docs/capability-matrix.md" in doc
        assert "docs/capability.csv" in doc
        assert "M8ven" in doc
