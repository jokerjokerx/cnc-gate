"""Zero-script, offline-safe HTML viewer for CNC-Gate batch and redacted indexes."""

from __future__ import annotations

import html

_DECISION_BADGES = {
    "PASS_SCOPE_ONLY": ("badge-scope", "PASS (Declared Static Scope Only)"),
    "REVIEW_REQUIRED": ("badge-review", "REVIEW REQUIRED"),
    "FAIL_FINDINGS": ("badge-fail", "FAIL (Findings Present)"),
    "ERROR": ("badge-error", "EXECUTION / BUDGET ERROR"),
}


def _esc(value: object) -> str:
    return html.escape(str(value), quote=True)


def _badge_for_decision(decision: str) -> str:
    css_class, label = _DECISION_BADGES.get(decision, ("badge-review", decision))
    return f'<span class="badge {css_class}">{_esc(label)}</span>'


def render_batch_html(batch_index: dict[str, object]) -> str:
    """Render a self-contained, script-free HTML review aid from a batch or redacted index."""
    project_name = _esc(batch_index.get("project_name", "CNC-Gate Batch"))
    policy_version = _esc(batch_index.get("policy_version", "unknown"))
    overall_decision = str(batch_index.get("gate_decision", "REVIEW_REQUIRED"))
    total_cases = _esc(batch_index.get("total_cases", 0))

    redaction = batch_index.get("redaction")
    is_redacted = (isinstance(redaction, dict) and redaction.get("shareable") is True) or bool(
        batch_index.get("redacted_reports")
    )
    redaction_label = "REDACTED SUMMARY" if is_redacted else "LOCAL FULL"
    redaction_class = "badge-scope" if is_redacted else "badge-review"

    findings_present = _esc(batch_index.get("findings_present", False))
    coverage_gaps_present = _esc(batch_index.get("coverage_gaps_present", False))
    ambiguity_present = _esc(batch_index.get("ambiguity_present", False))
    execution_errors_present = _esc(batch_index.get("execution_errors_present", False))

    cases_raw = batch_index.get("cases", [])
    cases = cases_raw if isinstance(cases_raw, list) else []

    case_rows: list[str] = []
    for item in cases:
        if not isinstance(item, dict):
            continue
        case_id = _esc(item.get("case_id", ""))
        run_status = _esc(item.get("run_status", "UNKNOWN"))
        coverage_status = _esc(item.get("coverage_status", "UNKNOWN"))
        errors = _esc(item.get("error_count", 0))
        warnings = _esc(item.get("warning_count", 0))
        diff = item.get("diff_summary")
        if isinstance(diff, dict) and diff:
            diff_text = ", ".join(f"{k}={v}" for k, v in sorted(diff.items()))
        else:
            diff_text = "none"
        case_decision = str(item.get("gate_decision", "REVIEW_REQUIRED"))
        reasons_raw = item.get("reasons", [])
        reasons_text = (
            "; ".join(str(r) for r in reasons_raw)
            if isinstance(reasons_raw, list) and reasons_raw
            else "None"
        )
        case_rows.append(
            "<tr>"
            f"<td><code>{case_id}</code></td>"
            f"<td><code>{run_status}</code></td>"
            f"<td>Errors: {errors}, Warnings: {warnings}<br><small>Diff: {_esc(diff_text)}</small></td>"
            f"<td><code>{coverage_status}</code></td>"
            f"<td>{_badge_for_decision(case_decision)}<br><small>{_esc(reasons_text)}</small></td>"
            "</tr>"
        )

    rows_html = (
        "\n".join(case_rows) if case_rows else '<tr><td colspan="5">No cases recorded.</td></tr>'
    )

    review_tpl = batch_index.get("human_review_record_template")
    if isinstance(review_tpl, dict):
        reviewer_role = _esc(review_tpl.get("reviewer_role", "cam_or_manufacturing_engineer"))
        review_status = _esc(review_tpl.get("review_status", "PENDING_HUMAN_SIGNOFF"))
        phys_approval = _esc(review_tpl.get("physical_machine_approval", False))
        disclaimer = _esc(
            review_tpl.get(
                "disclaimer",
                "Static software linting within declared scope only. Does NOT certify physical machine safety.",
            )
        )
    else:
        reviewer_role = "cam_or_manufacturing_engineer"
        review_status = "PENDING_HUMAN_SIGNOFF"
        phys_approval = "False"
        disclaimer = "Static software linting within declared scope only."

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>CNC-Gate Review Aid — {project_name}</title>
<style>
  body {{ font-family: system-ui, -apple-system, Segoe UI, sans-serif; margin: 24px; color: #1e293b; background: #f8fafc; }}
  .banner {{ background: #fef3c7; border: 1px solid #d97706; border-radius: 6px; padding: 12px 16px; margin-bottom: 16px; }}
  .banner strong {{ color: #92400e; }}
  .header {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 16px; }}
  .badge {{ display: inline-block; padding: 3px 8px; border-radius: 4px; font-size: 12px; font-weight: 600; }}
  .badge-scope {{ background: #e2e8f0; color: #1e293b; border: 1px solid #94a3b8; }}
  .badge-review {{ background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; }}
  .badge-fail {{ background: #fee2e2; color: #991b1b; border: 1px solid #ef4444; }}
  .badge-error {{ background: #ede9fe; color: #5b21b6; border: 1px solid #8b5cf6; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; margin-bottom: 20px; }}
  .card {{ background: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 12px; }}
  .card h3 {{ margin: 0 0 6px 0; font-size: 13px; color: #475569; text-transform: uppercase; }}
  table {{ width: 100%; border-collapse: collapse; background: #ffffff; border: 1px solid #cbd5e1; margin-bottom: 20px; }}
  th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid #e2e8f0; vertical-align: top; font-size: 14px; }}
  th {{ background: #f1f5f9; color: #334155; font-size: 12px; text-transform: uppercase; }}
  .checklist {{ background: #ffffff; border: 1px solid #cbd5e1; border-radius: 6px; padding: 14px 16px; }}
  code {{ background: #f1f5f9; padding: 1px 4px; border-radius: 3px; font-size: 13px; }}
</style>
</head>
<body>
  <div class="banner">
    <strong>Static Software Review Aid Only — NOT Machine Safety Certification or Collision Simulation</strong>
    <div>Redaction Mode: <span class="badge {redaction_class}">{redaction_label}</span></div>
  </div>

  <div class="header">
    <h1 style="margin:0;">{project_name}</h1>
    {_badge_for_decision(overall_decision)}
    <span>Policy: <code>{policy_version}</code> | Cases: <code>{total_cases}</code></span>
  </div>

  <div class="grid">
    <div class="card">
      <h3>1. Run Status</h3>
      <div>Execution Errors Present: <code>{execution_errors_present}</code></div>
    </div>
    <div class="card">
      <h3>2. Findings</h3>
      <div>Findings Present: <code>{findings_present}</code></div>
      <div>Ambiguity Present: <code>{ambiguity_present}</code></div>
    </div>
    <div class="card">
      <h3>3. Coverage &amp; Scope</h3>
      <div>Coverage Gaps Present: <code>{coverage_gaps_present}</code></div>
    </div>
    <div class="card">
      <h3>4. Software Gate Decision</h3>
      <div>{_badge_for_decision(overall_decision)}</div>
    </div>
  </div>

  <table>
    <thead>
      <tr>
        <th>Case ID</th>
        <th>Run Status</th>
        <th>Findings (Errors / Warnings / Diff)</th>
        <th>Coverage &amp; Unmodeled Scope</th>
        <th>Software Gate Decision</th>
      </tr>
    </thead>
    <tbody>
      {rows_html}
    </tbody>
  </table>

  <div class="checklist">
    <h2 style="margin-top:0; font-size:16px;">Human Software Review Checklist (Read-Only Record Template)</h2>
    <ul>
      <li>Reviewer Role: <code>{reviewer_role}</code></li>
      <li>Review Status: <code>{review_status}</code></li>
      <li>Physical Machine Approval: <code>{phys_approval}</code></li>
    </ul>
    <p style="margin-bottom:0;"><small>{disclaimer}</small></p>
  </div>
</body>
</html>
"""
