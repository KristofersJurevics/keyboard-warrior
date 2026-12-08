"""Deterministic keyboard-trap, modal-containment, accessible-name, and WCAG contrast rules."""

from __future__ import annotations

import re
from typing import Any

from .dom_a11y_parser import NAMED_COLORS, _parse_style_declarations
from .models import (
    KNIGHT_QUIPS,
    STATUS_FAIL,
    STATUS_NOT_RUN,
    STATUS_PASS,
    STATUS_UNKNOWN,
    STATUS_WARNING,
    VERDICTS,
    FocusFinding,
    FocusableNode,
    JourneyStep,
    ParsedDocument,
)

RULE_CATEGORIES = {
    "walk": {"KEY-02", "KEY-06"},
    "trap": {"KEY-01", "KEY-02", "KEY-03", "KEY-07"},
    "labels": {"KEY-04", "KEY-05", "KEY-07", "KEY-08"},
    "audit": {"KEY-01", "KEY-02", "KEY-03", "KEY-04", "KEY-05", "KEY-06", "KEY-07", "KEY-08"},
    "flows": {"KEY-01", "KEY-02", "KEY-03", "KEY-04", "KEY-05", "KEY-06", "KEY-07", "KEY-08"},
    "fix": {"KEY-01", "KEY-02", "KEY-03", "KEY-04", "KEY-05", "KEY-06", "KEY-07", "KEY-08"},
    "verify": {"KEY-01", "KEY-02", "KEY-03", "KEY-04", "KEY-05", "KEY-06", "KEY-07", "KEY-08"},
    "demo": {"KEY-01", "KEY-02", "KEY-03", "KEY-04", "KEY-05", "KEY-06", "KEY-07", "KEY-08"},
}

CHECK_KEYS = (
    ("KEY-01", "mouse_only_traps"),
    ("KEY-02", "tabindex_order"),
    ("KEY-03", "modal_containment"),
    ("KEY-04", "accessible_names"),
    ("KEY-05", "focus_visible"),
    ("KEY-06", "skip_link"),
    ("KEY-07", "aria_hidden_focus"),
    ("KEY-08", "color_contrast"),
)


def _parse_hex_or_rgb(val: str) -> tuple[int, int, int] | None:
    s = val.strip().lower()
    if s in NAMED_COLORS:
        s = NAMED_COLORS[s]
    if not s:
        return None
    m_hex = re.match(r"^#([0-9a-f]{3}|[0-9a-f]{6})$", s)
    if m_hex:
        h = m_hex.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    m_rgb = re.match(r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", s)
    if m_rgb:
        return tuple(max(0, min(255, int(m_rgb.group(i)))) for i in (1, 2, 3))  # type: ignore[return-value]
    return None


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    def chan(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def contrast_ratio(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    """Compute WCAG 2.1 contrast ratio between two sRGB colors."""
    l1 = _relative_luminance(fg)
    l2 = _relative_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _extract_color_pairs(doc: ParsedDocument) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    # 1. CSS rules in <style>
    for rule in doc.css_rules:
        decls = rule["declarations"]
        fg_raw = decls.get("color", "")
        bg_raw = decls.get("background-color") or decls.get("background", "")
        # Extract first hex/rgb token from background shorthand
        bg_token = bg_raw.split()[0] if bg_raw else ""
        fg = _parse_hex_or_rgb(fg_raw)
        bg = _parse_hex_or_rgb(bg_token)
        if fg and bg:
            font_sz = decls.get("font-size", "")
            is_large = False
            m_px = re.match(r"^(\d+(?:\.\d+)?)px$", font_sz)
            if m_px and float(m_px.group(1)) >= 24.0:
                is_large = True
            pairs.append({
                "selector": rule["selector"],
                "line": rule["line"],
                "fg": fg,
                "bg": bg,
                "fg_raw": fg_raw,
                "bg_raw": bg_token,
                "is_large": is_large,
            })

    # 2. Inline styles
    for elem in doc.all_elements:
        style_str = elem["attrs"].get("style", "")
        if not style_str:
            continue
        decls = _parse_style_declarations(style_str)
        fg_raw = decls.get("color", "")
        bg_raw = decls.get("background-color") or decls.get("background", "")
        bg_token = bg_raw.split()[0] if bg_raw else ""
        fg = _parse_hex_or_rgb(fg_raw)
        bg = _parse_hex_or_rgb(bg_token)
        if fg and bg:
            el_id = elem["attrs"].get("id", "")
            sel = f"{elem['tag']}#{el_id}" if el_id else f"{elem['tag']}@L{elem['line']}"
            pairs.append({
                "selector": sel,
                "line": elem["line"],
                "fg": fg,
                "bg": bg,
                "fg_raw": fg_raw,
                "bg_raw": bg_token,
                "is_large": False,
            })
    return pairs


def _match_node(step: dict[str, Any], node: FocusableNode) -> bool:
    sel = step.get("target_selector", "")
    if sel:
        if sel.startswith("#") and node.element_id == sel[1:]:
            return True
        if sel.startswith(".") and sel[1:] in node.classes:
            return True
    exp_name = step.get("expect_name") or step.get("expect") or step.get("expect_label") or ""
    if exp_name:
        if exp_name.lower() in (node.accessible_name or "").lower():
            return True
        if exp_name.lower() in (node.text_content or "").lower():
            return True
    exp_role = step.get("expect_role", "")
    if exp_role and not exp_name and not sel:
        return node.role == exp_role.lower()
    return False


def simulate_flow(doc: ParsedDocument, flow_spec: dict[str, Any]) -> tuple[list[JourneyStep], list[FocusFinding]]:
    """Simulate a keyboard journey (`Tab`, `Shift+Tab`, `Enter`, `Escape`) against ParsedDocument."""
    steps_raw = flow_spec.get("steps", [])
    seq = doc.tab_sequence
    cursor = -1
    journey: list[JourneyStep] = []
    flow_findings: list[FocusFinding] = []
    modal_open = False
    trigger_node: FocusableNode | None = None

    for idx, step in enumerate(steps_raw, start=1):
        action = str(step.get("action", "Tab")).strip()
        target_desc = (
            step.get("target_selector")
            or step.get("target_name")
            or step.get("expect_name")
            or step.get("expect")
            or step.get("expect_label")
            or step.get("expect_return_focus")
            or action
        )

        if action.lower() == "tab":
            if not seq:
                journey.append(JourneyStep(idx, action, target_desc, "none", STATUS_FAIL, "No focusable controls in Tab sequence."))
                continue
            # Advance along Tab order; if step specifies a target, walk up to it or report unreachable
            matched_idx = None
            for cand_i in range(cursor + 1, len(seq)):
                if _match_node(step, seq[cand_i]):
                    matched_idx = cand_i
                    break
            if matched_idx is not None:
                cursor = matched_idx
                node = seq[cursor]
                role_ok = True
                if step.get("expect_role") and node.role != step["expect_role"].lower():
                    role_ok = False
                if role_ok:
                    note = f"Reached via Tab at stop #{node.tab_order}"
                    if step.get("input"):
                        note += f" (synthetic input: {step['input']!r})"
                    journey.append(JourneyStep(idx, action, target_desc, f"{node.selector_hint} ({node.accessible_name or 'unnamed'})", STATUS_PASS, note))
                else:
                    journey.append(JourneyStep(idx, action, target_desc, node.selector_hint, STATUS_FAIL, f"Expected role '{step['expect_role']}', got '{node.role}'."))
            else:
                # Check if target exists as a mouse-only clickable div!
                mouse_trap = next((n for n in doc.nodes if n.clickable_mouse_only and _match_node(step, n)), None)
                if mouse_trap:
                    msg = f"Target '{target_desc}' is trapped on mouse-only <{mouse_trap.tag}> (line {mouse_trap.source_line}) outside Tab order!"
                    journey.append(JourneyStep(idx, action, target_desc, f"{mouse_trap.selector_hint} [UNREACHABLE]", STATUS_FAIL, msg))
                    flow_findings.append(FocusFinding(
                        rule_id="FLOW-01",
                        title="Keyboard Journey Blocked by Mouse-Only Control",
                        status=STATUS_FAIL,
                        severity="critical",
                        message=msg,
                        element=mouse_trap.selector_hint,
                        source_line=mouse_trap.source_line,
                        fix_hint=f"Replace <{mouse_trap.tag}> with semantic <button type=\"button\">.",
                    ))
                else:
                    cursor = min(cursor + 1, len(seq) - 1)
                    node = seq[cursor]
                    msg = f"Target '{target_desc}' not reachable in expected Tab order (landed on {node.selector_hint})."
                    journey.append(JourneyStep(idx, action, target_desc, node.selector_hint, STATUS_FAIL, msg))

        elif action.lower() == "shift+tab":
            if not seq:
                journey.append(JourneyStep(idx, action, target_desc, "none", STATUS_FAIL, "Empty Tab sequence."))
            else:
                cursor = max(0, cursor - 1)
                node = seq[cursor]
                journey.append(JourneyStep(idx, action, target_desc, node.selector_hint, STATUS_PASS, f"Moved backward to stop #{node.tab_order}."))

        elif action.lower() == "enter":
            current = seq[cursor] if 0 <= cursor < len(seq) else None
            tname = str(step.get("target_name", "")).lower()
            if current and (not tname or tname in (current.accessible_name or "").lower() or tname in (current.text_content or "").lower()):
                if current.is_native_interactive or current.has_keyboard_handler:
                    trigger_node = current
                    if doc.modals:
                        modal_open = True
                    journey.append(JourneyStep(idx, action, target_desc, current.selector_hint, STATUS_PASS, "Activated interactive control with Enter."))
                else:
                    journey.append(JourneyStep(idx, action, target_desc, current.selector_hint, STATUS_FAIL, "Focused element lacks keyboard Enter activation."))
            else:
                journey.append(JourneyStep(idx, action, target_desc, current.selector_hint if current else "none", STATUS_FAIL, f"Could not activate '{target_desc}' with Enter because focus never reached it."))

        elif action.lower() == "escape":
            if doc.modals:
                m = doc.modals[0]
                if m["has_escape_handler"] and m["has_focus_return"]:
                    modal_open = False
                    ret_name = trigger_node.accessible_name if trigger_node else (step.get("expect_return_focus") or "trigger")
                    journey.append(JourneyStep(idx, action, target_desc, f"returned -> {ret_name}", STATUS_PASS, "Escape dismissed modal and restored focus to trigger."))
                else:
                    missing = []
                    if not m["has_escape_handler"]:
                        missing.append("Escape handler")
                    if not m["has_focus_return"]:
                        missing.append("focus restoration")
                    msg = f"Modal {m['selector']} trapped keyboard user on Escape (missing {', '.join(missing)})."
                    journey.append(JourneyStep(idx, action, target_desc, m["selector"], STATUS_FAIL, msg))
            else:
                journey.append(JourneyStep(idx, action, target_desc, "document", STATUS_PASS, "No open modal to trap Escape."))
        else:
            journey.append(JourneyStep(idx, action, target_desc, "unknown", STATUS_NOT_RUN, f"Unsupported synthetic step action: {action}"))

    return journey, flow_findings


def evaluate_document(
    doc: ParsedDocument,
    *,
    mode: str = "audit",
    flow_spec: dict[str, Any] | None = None,
) -> tuple[list[FocusFinding], dict[str, str], int, str, str, list[JourneyStep]]:
    """Run deterministic focus, trap, modal, label, and contrast checks on a ParsedDocument."""
    active_rules = RULE_CATEGORIES.get(mode, RULE_CATEGORIES["audit"])
    findings: list[FocusFinding] = []
    rule_status: dict[str, str] = {rid: STATUS_NOT_RUN for rid, _ in CHECK_KEYS}

    # KEY-01: Clickable non-native mouse-only traps
    if "KEY-01" in active_rules:
        mouse_traps = [n for n in doc.nodes if n.clickable_mouse_only]
        if mouse_traps:
            rule_status["KEY-01"] = STATUS_FAIL
            for n in mouse_traps:
                findings.append(FocusFinding(
                    rule_id="KEY-01",
                    title="Mouse-Only Clickable Element Trap",
                    status=STATUS_FAIL,
                    severity="critical",
                    message=(
                        f"Clickable <{n.tag}> ('{n.text_content or n.selector_hint}') uses a click handler "
                        "without native interactive semantics or keyboard focusability/handler."
                    ),
                    element=n.selector_hint,
                    source_line=n.source_line,
                    evidence=f"tag=<{n.tag}> role={n.role} tabindex={n.tabindex} keydown={n.has_keyboard_handler}",
                    fix_hint=f"Replace <{n.tag}> with <button type=\"button\"> (or add role=\"button\", tabIndex=0, and Enter/Space keydown handler).",
                ))
        else:
            rule_status["KEY-01"] = STATUS_PASS

    # KEY-02: Positive tabindex > 0 hijack
    if "KEY-02" in active_rules:
        pos_nodes = [n for n in doc.nodes if n.tabindex is not None and n.tabindex > 0]
        if pos_nodes:
            rule_status["KEY-02"] = STATUS_FAIL
            for n in pos_nodes:
                findings.append(FocusFinding(
                    rule_id="KEY-02",
                    title="Positive tabindex Breaks DOM Reading Order",
                    status=STATUS_FAIL,
                    severity="major",
                    message=f"{n.selector_hint} sets tabindex=\"{n.tabindex}\", jumping ahead of earlier controls and scrambling Tab order.",
                    element=n.selector_hint,
                    source_line=n.source_line,
                    evidence=f"tabindex={n.tabindex} -> forced Tab stop #{n.tab_order}",
                    fix_hint="Remove positive tabindex (or use tabindex=\"0\") and order elements naturally in the DOM.",
                ))
        else:
            rule_status["KEY-02"] = STATUS_PASS

    # KEY-03: Modal Escape & focus-return containment (distinguishing intentional modal loops from broken traps)
    if "KEY-03" in active_rules:
        if not doc.modals:
            rule_status["KEY-03"] = STATUS_NOT_RUN
        else:
            modal_failed = False
            for m in doc.modals:
                missing_parts: list[str] = []
                if not m["has_escape_handler"]:
                    missing_parts.append("Escape key handler")
                if not m["has_close_control"]:
                    missing_parts.append("keyboard-focusable Close/Cancel button")
                if not m["has_focus_return"]:
                    missing_parts.append("focus restoration to trigger on close")

                if missing_parts:
                    modal_failed = True
                    findings.append(FocusFinding(
                        rule_id="KEY-03",
                        title="Broken Modal Keyboard Trap",
                        status=STATUS_FAIL,
                        severity="critical",
                        message=f"Modal {m['selector']} lacks {', '.join(missing_parts)}.",
                        element=m["selector"],
                        source_line=m["line"],
                        evidence=f"escape={m['has_escape_handler']}, close_btn={m['has_close_control']}, focus_return={m['has_focus_return']}",
                        fix_hint="Add an Escape keydown listener, a semantic <button> close control, and restore focus to the opener element on close.",
                    ))
                else:
                    findings.append(FocusFinding(
                        rule_id="KEY-03",
                        title="Intentional WAI-ARIA Modal Containment Verified",
                        status=STATUS_PASS,
                        severity="info",
                        message=(
                            f"Modal {m['selector']} intentionally confines Tab focus while open and cleanly provides "
                            "Escape dismissal, keyboard close button, and focus restoration (NOT a broken trap)."
                        ),
                        element=m["selector"],
                        source_line=m["line"],
                        evidence=f"escape=True, close_btn=True, focus_return=True, tab_wrap={m['has_tab_wrap']}",
                    ))
            rule_status["KEY-03"] = STATUS_FAIL if modal_failed else STATUS_PASS

    # KEY-04: Missing accessible names & form labels
    if "KEY-04" in active_rules:
        label_fail = False
        label_warn = False
        for n in doc.nodes:
            if n.disabled or n.inert or n.aria_hidden or n.tag == "dialog":
                continue
            if n.tag in ("input", "select", "textarea"):
                itype = n.attributes.get("type", "text").lower()
                if itype in ("hidden", "submit", "reset", "button") and n.accessible_name:
                    continue
                if not n.accessible_name:
                    if n.name_source == "placeholder-only":
                        label_fail = True
                        findings.append(FocusFinding(
                            rule_id="KEY-04",
                            title="Form Input Uses Placeholder Instead of Label",
                            status=STATUS_FAIL,
                            severity="major",
                            message=f"{n.selector_hint} relies on placeholder=\"{n.attributes.get('placeholder', '')}\" without a <label for>, aria-label, or aria-labelledby.",
                            element=n.selector_hint,
                            source_line=n.source_line,
                            evidence=f"name_source={n.name_source}",
                            fix_hint=f"Add <label for=\"{n.element_id or 'field-id'}\">...</label> or aria-label.",
                        ))
                    else:
                        label_fail = True
                        findings.append(FocusFinding(
                            rule_id="KEY-04",
                            title="Unlabeled Form Control",
                            status=STATUS_FAIL,
                            severity="critical",
                            message=f"<{n.tag}> ({n.selector_hint}) has no accessible name for screen readers or speech input.",
                            element=n.selector_hint,
                            source_line=n.source_line,
                            evidence="accessible_name=''",
                            fix_hint="Associate a <label for=\"...\"> or add aria-label.",
                        ))
            elif n.tag in ("button", "a") or n.role in ("button", "link"):
                if not n.accessible_name:
                    label_fail = True
                    findings.append(FocusFinding(
                        rule_id="KEY-04",
                        title="Interactive Control Missing Accessible Name",
                        status=STATUS_FAIL,
                        severity="critical",
                        message=f"<{n.tag}> ({n.selector_hint}) is an empty icon/button with no text, aria-label, or aria-labelledby.",
                        element=n.selector_hint,
                        source_line=n.source_line,
                        evidence=f"role={n.role}, text='{n.text_content}'",
                        fix_hint="Provide visible button text or a descriptive aria-label=\"...\".",
                    ))
        if label_fail:
            rule_status["KEY-04"] = STATUS_FAIL
        elif label_warn:
            rule_status["KEY-04"] = STATUS_WARNING
        else:
            rule_status["KEY-04"] = STATUS_PASS

    # KEY-05: CSS/inline focus-visible suppression
    if "KEY-05" in active_rules:
        if doc.focus_suppression:
            rule_status["KEY-05"] = STATUS_FAIL
            for sup in doc.focus_suppression:
                findings.append(FocusFinding(
                    rule_id="KEY-05",
                    title="Focus Indicator Suppressed Without Replacement",
                    status=STATUS_FAIL,
                    severity="critical",
                    message=f"Selector `{sup['selector']}` disables focus rings (`{sup['declaration']}`), making keyboard focus invisible.",
                    element=sup["selector"],
                    source_line=sup["line"],
                    evidence=sup["declaration"],
                    fix_hint="Replace with `:focus-visible { outline: 3px solid #1d4ed8; outline-offset: 2px; }`.",
                ))
        else:
            rule_status["KEY-05"] = STATUS_PASS

    # KEY-06: Skip-to-content link presence
    if "KEY-06" in active_rules:
        has_nav = any(e["tag"] == "nav" for e in doc.all_elements)
        non_modal_stops = [n for n in doc.tab_sequence if not n.in_modal]
        if doc.source_format in ("jsx", "tsx") and not has_nav and len(non_modal_stops) < 5:
            rule_status["KEY-06"] = STATUS_NOT_RUN
        elif len(non_modal_stops) >= 5 or has_nav:
            if doc.skip_links:
                rule_status["KEY-06"] = STATUS_PASS
            else:
                rule_status["KEY-06"] = STATUS_WARNING
                findings.append(FocusFinding(
                    rule_id="KEY-06",
                    title="Missing Skip-to-Main-Content Link",
                    status=STATUS_WARNING,
                    severity="minor",
                    message="Page contains navigation or 4+ controls without an early skip link (`<a href=\"#main-content\">Skip to main content</a>`).",
                    element="body",
                    source_line=1,
                    evidence=f"tab_stops={len(doc.tab_sequence)}, skip_links=0",
                    fix_hint="Add `<a class=\"skip-link\" href=\"#main-content\">Skip to main content</a>` as the first focusable control.",
                ))
        else:
            rule_status["KEY-06"] = STATUS_NOT_RUN

    # KEY-07: aria-hidden="true" focusable element conflict
    if "KEY-07" in active_rules:
        hidden_conflicts = [
            n for n in doc.nodes
            if n.aria_hidden and not n.disabled and not n.inert and (n.is_native_interactive or (n.tabindex is not None and n.tabindex >= 0))
        ]
        if hidden_conflicts:
            rule_status["KEY-07"] = STATUS_FAIL
            for n in hidden_conflicts:
                findings.append(FocusFinding(
                    rule_id="KEY-07",
                    title="Focusable Element Inside aria-hidden=\"true\"",
                    status=STATUS_FAIL,
                    severity="critical",
                    message=f"{n.selector_hint} remains keyboard-focusable inside an `aria-hidden=\"true\"` region, creating ghost focus stops.",
                    element=n.selector_hint,
                    source_line=n.source_line,
                    evidence=f"aria_hidden=True, tabindex={n.tabindex}",
                    fix_hint="Add `inert` to the hidden container or `tabindex=\"-1\"` to hidden interactive descendants.",
                ))
        else:
            rule_status["KEY-07"] = STATUS_PASS

    # KEY-08: WCAG 2.1 color contrast check on explicit color/background pairs
    if "KEY-08" in active_rules:
        pairs = _extract_color_pairs(doc)
        if not pairs:
            rule_status["KEY-08"] = STATUS_NOT_RUN
        else:
            contrast_failed = False
            for pair in pairs:
                ratio = contrast_ratio(pair["fg"], pair["bg"])
                threshold = 3.0 if pair["is_large"] else 4.5
                if ratio < threshold:
                    contrast_failed = True
                    findings.append(FocusFinding(
                        rule_id="KEY-08",
                        title="Low WCAG 2.1 Color Contrast",
                        status=STATUS_FAIL,
                        severity="major",
                        message=(
                            f"Selector `{pair['selector']}` has contrast ratio {ratio:.2f}:1 "
                            f"({pair['fg_raw']} on {pair['bg_raw']}), below {threshold:.1f}:1 minimum."
                        ),
                        element=pair["selector"],
                        source_line=pair["line"],
                        evidence=f"contrast={ratio:.2f}:1 (required >= {threshold:.1f}:1)",
                        fix_hint="Darken text or increase background contrast to reach at least 4.5:1 for normal text.",
                    ))
            rule_status["KEY-08"] = STATUS_FAIL if contrast_failed else STATUS_PASS

    # Build checks dict using human-friendly check names + 5-state taxonomy
    checks: dict[str, str] = {}
    for rid, cname in CHECK_KEYS:
        checks[cname] = rule_status[rid]

    journey_steps: list[JourneyStep] = []
    if flow_spec is not None:
        journey_steps, flow_findings = simulate_flow(doc, flow_spec)
        findings.extend(flow_findings)
        if any(s.status == STATUS_FAIL for s in journey_steps):
            checks["flow_walk"] = STATUS_FAIL
        elif journey_steps and all(s.status == STATUS_PASS for s in journey_steps):
            checks["flow_walk"] = STATUS_PASS
        else:
            checks["flow_walk"] = STATUS_NOT_RUN
    else:
        checks["flow_walk"] = STATUS_NOT_RUN

    checks["browser_probe"] = STATUS_NOT_RUN

    # Compute overall status and 0-100 score
    score = 100
    for f in findings:
        if f.status == STATUS_FAIL:
            score -= 18 if f.severity == "critical" else 12
        elif f.status == STATUS_WARNING:
            score -= 6
    score = max(0, min(100, score))

    check_vals = set(checks.values())
    if STATUS_FAIL in check_vals:
        overall = STATUS_FAIL
    elif STATUS_UNKNOWN in check_vals:
        overall = STATUS_UNKNOWN
    elif STATUS_WARNING in check_vals:
        overall = STATUS_WARNING
    elif all(v == STATUS_NOT_RUN for v in check_vals):
        overall = STATUS_NOT_RUN
    else:
        overall = STATUS_PASS

    verdict = VERDICTS[overall]
    quip = KNIGHT_QUIPS[overall]
    return findings, checks, score, overall, verdict, journey_steps
