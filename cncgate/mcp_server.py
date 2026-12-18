"""Lightweight MCP Server exposing CNC-Gate validation & simulation tools."""

from __future__ import annotations

import json
from typing import Any

from cncgate.config import load_config
from cncgate.dialects.parser import parse_gcode
from cncgate.rules.engine import validate_gcode


def cncgate_validate(
    gcode: str,
    dialect: str | None = None,
    config_path: str | None = None,
) -> dict[str, Any]:
    """Validate G-code and return structured diagnostics with modal snapshots."""
    cfg = load_config(config_path)
    result = validate_gcode(gcode, dialect=dialect, config=cfg)
    return result.to_dict()


def cncgate_simulate_trace(
    gcode: str,
    dialect: str | None = None,
    config_path: str | None = None,
) -> dict[str, Any]:
    """Simulate G-code and return coordinate envelope, cut time, and tool list."""
    cfg = load_config(config_path)
    result = validate_gcode(gcode, dialect=dialect, config=cfg)
    return {
        "total_lines": result.total_lines,
        "envelope": result.envelope,
        "tools_used": result.tools_used,
        "estimated_cut_time_min": round(result.estimated_cut_time_min, 3),
        "errors": result.error_count,
        "warnings": result.warning_count,
    }


def cncgate_suggest_fix(
    gcode: str,
    line_number: int,
    dialect: str | None = None,
    config_path: str | None = None,
) -> dict[str, Any]:
    """Return deterministic fix suggestions for diagnostics on a specific line."""
    cfg = load_config(config_path)
    active_dialect = (dialect or cfg.dialect).lower()
    lines = parse_gcode(gcode, dialect=active_dialect)
    if line_number < 1 or line_number > len(lines):
        return {
            "line": line_number,
            "error": f"Line number {line_number} is out of range (1..{len(lines)}).",
            "suggestions": [],
        }
    result = validate_gcode(gcode, dialect=active_dialect, config=cfg)
    line_diags = [d for d in result.diagnostics if d.line == line_number]
    raw_line = lines[line_number - 1].raw_text
    return {
        "line": line_number,
        "raw_line": raw_line.strip(),
        "suggestions": [
            {
                "rule_id": d.rule_id,
                "severity": d.severity.value,
                "message": d.message,
                "suggestion": d.suggestion,
            }
            for d in line_diags
        ],
    }


def create_mcp_server() -> Any:
    """Create and configure the MCP server instance (supports mcp 1.x and 2.x)."""
    server_cls: Any = None
    try:
        from mcp.server.fastmcp import FastMCP

        server_cls = FastMCP
    except ImportError:
        try:
            from mcp.server.mcpserver import MCPServer

            server_cls = MCPServer
        except ImportError as exc:
            raise RuntimeError(
                "The 'mcp' package is required to run cncgate-mcp. Install with: pip install cnc-gate[mcp]"
            ) from exc

    mcp = server_cls("cnc-gate")

    @mcp.tool()
    def validate(gcode: str, dialect: str | None = None, config_path: str | None = None) -> str:
        """Validate CNC G-code for collisions, over-travel, cutter comp, and spindle safety."""
        return json.dumps(cncgate_validate(gcode, dialect, config_path), indent=2)

    @mcp.tool()
    def simulate_trace(
        gcode: str, dialect: str | None = None, config_path: str | None = None
    ) -> str:
        """Simulate G-code and return axis envelope, tools used, and estimated cut time."""
        return json.dumps(cncgate_simulate_trace(gcode, dialect, config_path), indent=2)

    @mcp.tool()
    def suggest_fix(
        gcode: str, line_number: int, dialect: str | None = None, config_path: str | None = None
    ) -> str:
        """Suggest deterministic fixes for safety diagnostics on a given G-code line."""
        return json.dumps(cncgate_suggest_fix(gcode, line_number, dialect, config_path), indent=2)

    return mcp


def main() -> None:
    server = create_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
