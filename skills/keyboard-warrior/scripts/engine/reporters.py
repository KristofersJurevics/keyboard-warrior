"""Terminal, JSON, Markdown, and offline dark-mode HTML Focus Quest Map reporters."""

from __future__ import annotations

import html
import json
from typing import Any

from .models import (
    ALIAS,
    PROJECT_NAME,
    STATUS_FAIL,
    STATUS_NOT_RUN,
    STATUS_PASS,
    STATUS_UNKNOWN,
    STATUS_WARNING,
    TAGLINE,
    VERSION,
    KeywarReport,
)


def render_terminal(report: KeywarReport, *, verbose: bool = False, quiet: bool = False) -> str:
    if quiet:
        fails = sum(1 for f in report.findings if f.status == STATUS_FAIL)
        warns = sum(1 for f in report.findings if f.status == STATUS_WARNING)
        return (
            f"[{report.status}] {report.command} | score={report.score}/100 | "
            f"tab_stops={len(report.tab_sequence)} | fail={fails} warn={warns} | {report.verdict}\n"
        )

    lines = [
        f"=== {PROJECT_NAME} ({ALIAS} v{VERSION}) — {report.verdict} ===",
        f"Target  : {report.target}",
        f"Command : {report.command} | Status: [{report.status}] | Score: {report.score}/100",
        f"Knight  : {report.knight_quip}",
        "",
        "Check Matrix (5-State Taxonomy):",
    ]
    for name, state in report.checks.items():
        lines.append(f"  - {name:<20} [{state}]")

    if report.tab_sequence:
        lines.append("")
        lines.append(f"Sequential Tab Order ({len(report.tab_sequence)} focusable stops):")
        for node in report.tab_sequence:
            label = node.accessible_name or "(unnamed!)"
            modal_tag = " [in-modal]" if node.in_modal else ""
            lines.append(
                f"  #{node.tab_order:<2} {node.selector_hint:<22} role={node.role:<10} name={label!r} (L{node.source_line}){modal_tag}"
            )

    if report.findings:
        lines.append("")
        lines.append(f"Findings ({len(report.findings)}):")
        for f in report.findings:
            loc = f" (L{f.source_line})" if f.source_line else ""
            lines.append(f"  [{f.status}] {f.rule_id} {f.title} — {f.element}{loc}")
            lines.append(f"         {f.message}")
            if verbose and f.evidence:
                lines.append(f"         Evidence : {f.evidence}")
            if f.fix_hint and (verbose or f.status in (STATUS_FAIL, STATUS_WARNING)):
                lines.append(f"         Fix      : {f.fix_hint}")

    if report.journey_steps:
        lines.append("")
        lines.append(f"Keyboard Journey ({len(report.journey_steps)} steps):")
        for st in report.journey_steps:
            lines.append(f"  Step {st.step}: {st.action:<9} -> {st.focused_node} [{st.status}] {st.note}")

    if report.repairs:
        lines.append("")
        lines.append(f"Applied Semantic Repairs ({len(report.repairs)}):")
        for rep in report.repairs:
            lines.append(f"  * [{rep.get('kind', 'fix')}] {rep.get('detail', '')}")

    if verbose and report.diff_preview:
        lines.append("")
        lines.append("Unified Diff Preview:")
        lines.extend("  " + dline for dline in report.diff_preview.splitlines()[:60])

    lines.append("")
    lines.append(f"Notice: {report.disclaimer}")
    return "\n".join(lines) + "\n"


def render_json(report: KeywarReport) -> str:
    return json.dumps(report.to_dict(), indent=2) + "\n"


def render_markdown(report: KeywarReport) -> str:
    lines = [
        f"# {PROJECT_NAME} (`{ALIAS}`) Report — {report.verdict}",
        "",
        f"- **Target**: `{report.target}`",
        f"- **Command**: `{report.command}`",
        f"- **Status**: `{report.status}`",
        f"- **Keyboard Readiness Score**: **{report.score}/100**",
        f"- **Knight's Verdict**: _{report.knight_quip}_",
        "",
        "## Check Matrix",
        "",
        "| Check | Status |",
        "| --- | --- |",
    ]
    for name, state in report.checks.items():
        lines.append(f"| `{name}` | `{state}` |")

    if report.tab_sequence:
        lines.extend(["", "## Sequential Tab Order", ""])
        for n in report.tab_sequence:
            lines.append(f"{n.tab_order}. `{n.selector_hint}` — role `{n.role}`, name `{n.accessible_name or 'unnamed'}` (line {n.source_line})")

    if report.findings:
        lines.extend(["", "## Findings", ""])
        for f in report.findings:
            loc = f" (line {f.source_line})" if f.source_line else ""
            lines.append(f"- **[{f.status}] {f.rule_id}: {f.title}** `{f.element}`{loc} — {f.message}")
            if f.fix_hint:
                lines.append(f"  - *Fix*: {f.fix_hint}")

    if report.journey_steps:
        lines.extend(["", "## Keyboard Journey", "", "| Step | Action | Landed On | Status | Note |", "| --- | --- | --- | --- | --- |"])
        for st in report.journey_steps:
            lines.append(f"| {st.step} | `{st.action}` | `{st.focused_node}` | `{st.status}` | {st.note} |")

    lines.extend(["", f"> **Scope notice:** {report.disclaimer}", ""])
    return "\n".join(lines)


def _status_badge_colors(status: str) -> tuple[str, str]:
    return {
        STATUS_PASS: ("#064E3B", "#6EE7B7"),
        STATUS_FAIL: ("#7F1D1D", "#FCA5A5"),
        STATUS_WARNING: ("#78350F", "#FDE68A"),
        STATUS_NOT_RUN: ("#1E293B", "#94A3B8"),
        STATUS_UNKNOWN: ("#312E81", "#C7D2FE"),
    }.get(status, ("#1E293B", "#CBD5E1"))


def _build_tab_trace_svg(report: KeywarReport) -> str:
    """Build an inline SVG numbered Tab-order trace diagram + unreachable trap row."""
    seq = report.tab_sequence[:12]
    traps = [
        f for f in report.findings
        if f.rule_id in ("KEY-01", "KEY-03", "FLOW-01") and f.status == STATUS_FAIL
    ]
    cols = 4
    box_w, box_h = 200, 68
    gap_x, gap_y = 44, 42
    pad_x, pad_y = 26, 26

    rows = max(1, (len(seq) + cols - 1) // cols) if seq else 1
    trap_rows = 1 if traps else 0
    svg_w = pad_x * 2 + cols * box_w + (cols - 1) * gap_x
    svg_h = pad_y * 2 + rows * box_h + max(0, rows - 1) * gap_y + (96 if trap_rows else 0)

    parts = [
        f'<svg viewBox="0 0 {svg_w} {svg_h}" width="100%" role="img" aria-label="Numbered Tab-order trace diagram" '
        'style="background:#090F1D;border:1px solid #283444;border-radius:12px;">',
        '<defs>',
        '<marker id="tabArrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#F2CE67" />',
        '</marker>',
        '</defs>',
    ]

    if not seq:
        parts.append(
            f'<text x="{svg_w // 2}" y="{svg_h // 2}" fill="#94A3B8" font-size="14" text-anchor="middle">'
            'No focusable controls detected in Tab sequence.</text>'
        )

    coords: list[tuple[int, int]] = []
    for idx, node in enumerate(seq):
        r = idx // cols
        c = idx % cols
        x = pad_x + c * (box_w + gap_x)
        y = pad_y + r * (box_h + gap_y)
        coords.append((x, y))

    # Draw connecting Tab arrows
    for idx in range(len(coords) - 1):
        x1, y1 = coords[idx]
        x2, y2 = coords[idx + 1]
        if y1 == y2:
            parts.append(
                f'<line x1="{x1 + box_w}" y1="{y1 + box_h // 2}" x2="{x2 - 4}" y2="{y2 + box_h // 2}" '
                'stroke="#F2CE67" stroke-width="2.4" marker-end="url(#tabArrow)" />'
            )
        else:
            mid_y = y1 + box_h + gap_y // 2
            parts.append(
                f'<path d="M {x1 + box_w // 2} {y1 + box_h} L {x1 + box_w // 2} {mid_y} '
                f'L {x2 + box_w // 2} {mid_y} L {x2 + box_w // 2} {y2 - 4}" '
                'fill="none" stroke="#F2CE67" stroke-width="2.2" stroke-dasharray="5,4" marker-end="url(#tabArrow)" />'
            )

    # Draw numbered keycap boxes
    for idx, node in enumerate(seq):
        x, y = coords[idx]
        unnamed = not bool(node.accessible_name)
        stroke = "#EF4444" if unnamed else ("#10B981" if node.in_modal else "#67B7E8")
        fill = "#1E1B2E" if unnamed else "#132036"
        label = html.escape((node.accessible_name or "UNNAMED!")[:22])
        sel = html.escape(node.selector_hint[:24])
        parts.append(f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2" />')
        parts.append(f'<circle cx="{x + 20}" cy="{y + 21}" r="12" fill="#F2CE67" />')
        parts.append(f'<text x="{x + 20}" y="{y + 25}" fill="#0B1120" font-size="12" font-weight="700" text-anchor="middle">{node.tab_order}</text>')
        parts.append(f'<text x="{x + 40}" y="{y + 25}" fill="#F1F4F8" font-size="13" font-weight="600">{label}</text>')
        parts.append(f'<text x="{x + 14}" y="{y + 50}" fill="#94A3B8" font-size="11">{sel} · {html.escape(node.role)}</text>')

    # Draw unreachable mouse-only trap callouts
    if traps:
        ty = pad_y + rows * (box_h + gap_y) + 6
        parts.append(f'<text x="{pad_x}" y="{ty + 14}" fill="#FCA5A5" font-size="12" font-weight="700">UNREACHABLE / TRAP NODES (SKIPPED BY TAB):</text>')
        for tidx, t in enumerate(traps[:4]):
            tx = pad_x + tidx * (box_w + 22)
            parts.append(f'<rect x="{tx}" y="{ty + 24}" width="{box_w}" height="46" rx="8" fill="#3B1219" stroke="#EF4444" stroke-width="2" stroke-dasharray="5,3" />')
            parts.append(f'<text x="{tx + 12}" y="{ty + 44}" fill="#FECACA" font-size="12" font-weight="700">TRAP: {html.escape(t.element[:22])}</text>')
            parts.append(f'<text x="{tx + 12}" y="{ty + 60}" fill="#FCA5A5" font-size="10">{html.escape(t.rule_id)} · line {t.source_line or "?"}</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def render_html_quest_map(report: KeywarReport) -> str:
    """Render a standalone offline dark-mode HTML Focus Quest Map with inline SVG Tab trace."""
    bg_s, fg_s = _status_badge_colors(report.status)
    checks_html = []
    for cname, state in report.checks.items():
        cbg, cfg = _status_badge_colors(state)
        checks_html.append(
            f'<div class="pill" style="background:{cbg};color:{cfg};border:1px solid {cfg}33;">'
            f'<span>{html.escape(cname)}</span><strong>{html.escape(state)}</strong></div>'
        )

    findings_html = []
    for f in report.findings:
        fbg, ffg = _status_badge_colors(f.status)
        loc = f"Line {f.source_line}" if f.source_line else "Document"
        fix_blk = f'<div class="fix"><strong>Repair:</strong> {html.escape(f.fix_hint)}</div>' if f.fix_hint else ""
        findings_html.append(
            f'<div class="card finding">'
            f'<div class="fhead"><span class="badge" style="background:{fbg};color:{ffg}">{html.escape(f.status)}</span>'
            f'<strong>{html.escape(f.rule_id)} — {html.escape(f.title)}</strong>'
            f'<span class="meta">{html.escape(f.element)} · {loc}</span></div>'
            f'<p>{html.escape(f.message)}</p>{fix_blk}</div>'
        )
    if not findings_html:
        findings_html.append('<div class="card"><p>No keyboard traps, label gaps, or focus suppression failures found.</p></div>')

    journey_html = ""
    if report.journey_steps:
        jrows = []
        for st in report.journey_steps:
            jbg, jfg = _status_badge_colors(st.status)
            jrows.append(
                f"<tr><td>{st.step}</td><td><code>{html.escape(st.action)}</code></td>"
                f"<td><code>{html.escape(st.focused_node)}</code></td>"
                f'<td><span class="badge" style="background:{jbg};color:{jfg}">{html.escape(st.status)}</span></td>'
                f"<td>{html.escape(st.note)}</td></tr>"
            )
        journey_html = (
            '<section><h2>Keyboard Journey Replay</h2>'
            '<table><thead><tr><th>#</th><th>Key</th><th>Focus Target</th><th>Status</th><th>Notes</th></tr></thead>'
            f'<tbody>{"".join(jrows)}</tbody></table></section>'
        )

    diff_html = ""
    if report.diff_preview:
        diff_html = f'<section><h2>Semantic Repair Diff</h2><pre class="diff">{html.escape(report.diff_preview)}</pre></section>'

    svg_diagram = _build_tab_trace_svg(report)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{html.escape(PROJECT_NAME)} — Focus Quest Map</title>
  <style>
    :root {{
      color-scheme: dark;
      --bg: #0B1120;
      --panel: #111A2E;
      --border: #283444;
      --text: #F1F4F8;
      --muted: #94A3B8;
      --sky: #67B7E8;
      --lemon: #F2CE67;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; padding: 28px;
      background: var(--bg); color: var(--text);
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      line-height: 1.5;
    }}
    .wrap {{ max-width: 1120px; margin: 0 auto; }}
    header {{
      display: flex; justify-content: space-between; align-items: center; gap: 20px;
      background: linear-gradient(135deg, #132036, #1B283D);
      border: 1px solid var(--border); border-radius: 16px; padding: 22px 26px; margin-bottom: 22px;
    }}
    h1 {{ margin: 0 0 4px 0; font-size: 24px; color: var(--sky); }}
    .tagline {{ margin: 0; color: var(--lemon); font-style: italic; font-size: 14px; }}
    .quip {{ margin: 8px 0 0 0; color: #CBD5E1; font-size: 14px; }}
    .scorebox {{
      text-align: center; min-width: 160px; padding: 14px 18px;
      background: #090F1D; border: 1px solid var(--sky); border-radius: 14px;
    }}
    .score {{ font-size: 34px; font-weight: 800; color: var(--lemon); }}
    .badge {{ display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .pills {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; margin-bottom: 22px; }}
    .pill {{
      display: flex; justify-content: space-between; align-items: center;
      padding: 10px 14px; border-radius: 10px; font-size: 13px;
    }}
    section {{ margin-bottom: 24px; }}
    h2 {{ font-size: 17px; color: var(--sky); margin: 0 0 10px 0; }}
    .card {{
      background: var(--panel); border: 1px solid var(--border);
      border-radius: 12px; padding: 14px 18px; margin-bottom: 10px;
    }}
    .fhead {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 6px; }}
    .meta {{ margin-left: auto; color: var(--muted); font-size: 12px; font-family: ui-monospace, monospace; }}
    .fix {{ background: #090F1D; border-left: 3px solid var(--sky); padding: 8px 12px; border-radius: 6px; font-size: 13px; color: #BAE6FD; }}
    table {{ width: 100%; border-collapse: collapse; background: var(--panel); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }}
    th, td {{ padding: 10px 12px; border-bottom: 1px solid var(--border); text-align: left; font-size: 13px; }}
    th {{ background: #162238; color: var(--sky); }}
    pre.diff {{
      background: #090F1D; border: 1px solid var(--border); border-radius: 10px;
      padding: 14px; overflow-x: auto; font-size: 12px; color: #E2E8F0;
    }}
    .disclaimer {{
      background: #172033; border: 1px solid #F2CE6766; border-radius: 10px;
      padding: 12px 16px; color: #FDE68A; font-size: 13px;
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>{html.escape(PROJECT_NAME)} ({html.escape(ALIAS)} v{html.escape(VERSION)}) — Focus Quest Map</h1>
        <p class="tagline">{html.escape(TAGLINE)}</p>
        <p class="quip">Target: <code>{html.escape(report.target)}</code> · {html.escape(report.knight_quip)}</p>
      </div>
      <div class="scorebox">
        <div class="score">{report.score}/100</div>
        <div class="badge" style="background:{bg_s};color:{fg_s};margin-top:4px;">{html.escape(report.status)}</div>
        <div style="font-size:12px;color:#CBD5E1;margin-top:6px;">{html.escape(report.verdict)}</div>
      </div>
    </header>

    <div class="pills">{"".join(checks_html)}</div>

    <section>
      <h2>Sequential Tab-Order Trace ({len(report.tab_sequence)} stops)</h2>
      {svg_diagram}
    </section>

    <section>
      <h2>Audit Findings ({len(report.findings)})</h2>
      {"".join(findings_html)}
    </section>

    {journey_html}
    {diff_html}

    <div class="disclaimer">
      <strong>Automated Scope Notice:</strong> {html.escape(report.disclaimer)}
    </div>
  </div>
</body>
</html>
"""
