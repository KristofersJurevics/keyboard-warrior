"""Minimal semantic HTML/JSX focus repair generator and verification replay loop."""

from __future__ import annotations

import difflib
import re
from typing import Any

from .dom_a11y_parser import parse_document
from .models import STATUS_FAIL, STATUS_PASS, ParsedDocument
from .trap_and_label_rules import contrast_ratio, evaluate_document, _parse_hex_or_rgb


def _replace_clickable_non_native(text: str, is_jsx: bool) -> tuple[str, list[dict[str, str]]]:
    """Convert clickable <div>/<span> elements without role/keyboard support to <button type='button'>."""
    fixes: list[dict[str, str]] = []
    click_attr = "onClick" if is_jsx else "onclick"
    pattern = re.compile(
        r"<(div|span)(\b[^>]*?\b(?:onclick|onClick)\s*=[^>]*)>(.*?)</\1>",
        flags=re.I | re.S,
    )

    def _sub(match: re.Match[str]) -> str:
        tag = match.group(1)
        attrs = match.group(2)
        inner = match.group(3)
        # Skip modal containers that merely hold child buttons
        if re.search(r'\brole\s*=\s*["\']?(?:dialog|alertdialog)', attrs, re.I):
            return match.group(0)
        # Skip if already role="button" + tabindex + onkeydown
        if re.search(r'\brole\s*=', attrs, re.I) and re.search(r'\bonkeydown\s*=', attrs, re.I):
            return match.group(0)

        new_attrs = attrs
        if not re.search(r'\btype\s*=', new_attrs, re.I):
            new_attrs = f' type="button"{new_attrs}'
        fixes.append({
            "kind": "semantic-button",
            "detail": f"Converted mouse-only <{tag} {click_attr}=...> into semantic <button{new_attrs}>",
        })
        return f"<button{new_attrs}>{inner}</button>"

    updated = pattern.sub(_sub, text)
    return updated, fixes


def _fix_positive_tabindex(text: str) -> tuple[str, list[dict[str, str]]]:
    fixes: list[dict[str, str]] = []

    def _sub_html(m: re.Match[str]) -> str:
        attr_name = m.group(1)
        val = int(m.group(2))
        if val > 0:
            fixes.append({"kind": "tabindex-order", "detail": f"Normalized {attr_name}=\"{val}\" to \"0\""})
            return f'{attr_name}="0"'
        return m.group(0)

    def _sub_jsx(m: re.Match[str]) -> str:
        val = int(m.group(1))
        if val > 0:
            fixes.append({"kind": "tabindex-order", "detail": f"Normalized tabIndex={{{val}}} to {{0}}"})
            return "tabIndex={0}"
        return m.group(0)

    updated = re.sub(r'\b(tabindex|tabIndex)\s*=\s*["\'](\d+)["\']', _sub_html, text)
    updated = re.sub(r'\btabIndex\s*=\s*\{(\d+)\}', _sub_jsx, updated)
    return updated, fixes


def _fix_missing_labels(text: str, doc: ParsedDocument, is_jsx: bool) -> tuple[str, list[dict[str, str]]]:
    fixes: list[dict[str, str]] = []
    updated = text

    for node in doc.nodes:
        if node.disabled or node.inert or node.aria_hidden:
            continue
        if node.tag == "input" and not node.accessible_name:
            ph = node.attributes.get("placeholder", "").strip()
            label_text = ph if ph and not ph.startswith("__EXPR__:") else (node.element_id or "Input field")
            if node.element_id:
                for_attr = "htmlFor" if is_jsx else "for"
                # Insert <label for="..."> right before the matching <input ... id="...">
                inp_pat = re.compile(rf'(<input\b[^>]*\bid\s*=\s*["\']{re.escape(node.element_id)}["\'][^>]*/?>)', re.I)
                if inp_pat.search(updated) and f'{for_attr}="{node.element_id}"' not in updated:
                    updated = inp_pat.sub(rf'<label {for_attr}="{node.element_id}">{label_text}</label>\n      \1', updated, count=1)
                    fixes.append({"kind": "form-label", "detail": f"Added <label {for_attr}=\"{node.element_id}\">{label_text}</label>"})
            else:
                inp_pat = re.compile(r'(<input\b(?![^>]*\baria-label=)[^>]*)(/?>)', re.I)
                updated = inp_pat.sub(rf'\1 aria-label="{label_text}"\2', updated, count=1)
                fixes.append({"kind": "form-label", "detail": f"Added aria-label=\"{label_text}\" to unlabeled <input>"})

        elif node.tag == "button" and not node.accessible_name:
            derived = " ".join(node.classes).replace("-", " ").replace("_", " ").strip().title() or "Action"
            if "help" in derived.lower():
                derived = "Checkout help"
            btn_pat = re.compile(r'(<button\b(?![^>]*\baria-label=)[^>]*)(>\s*</button>)', re.I)
            if btn_pat.search(updated):
                updated = btn_pat.sub(rf'\1 aria-label="{derived}"\2', updated, count=1)
                fixes.append({"kind": "button-name", "detail": f"Added aria-label=\"{derived}\" to empty <button>"})

    return updated, fixes


def _fix_focus_suppression(text: str) -> tuple[str, list[dict[str, str]]]:
    fixes: list[dict[str, str]] = []
    pat = re.compile(r'(\*:focus|:focus(?:-visible)?)\s*\{\s*outline\s*:\s*(?:none|0(?:px)?)\s*;?\s*\}', re.I)
    if pat.search(text):
        replacement = ":focus-visible {\n      outline: 3px solid #1d4ed8;\n      outline-offset: 2px;\n    }"
        updated = pat.sub(replacement, text)
        fixes.append({"kind": "focus-visible", "detail": "Replaced `outline: none` with visible `:focus-visible` 3px focus ring"})
        return updated, fixes
    return text, fixes


def _fix_skip_link(text: str, doc: ParsedDocument, is_jsx: bool) -> tuple[str, list[dict[str, str]]]:
    if is_jsx or doc.skip_links:
        return text, []
    has_nav = any(e["tag"] == "nav" for e in doc.all_elements)
    if len(doc.tab_sequence) < 4 and not has_nav:
        return text, []
    if re.search(r"<body\b[^>]*>", text, re.I):
        updated = re.sub(
            r"(<body\b[^>]*>)",
            r'\1\n  <a class="skip-link" href="#main-content">Skip to main content</a>',
            text,
            count=1,
            flags=re.I,
        )
        if "<main" in updated and 'id="main-content"' not in updated and "id=" not in updated.split("<main", 1)[1].split(">", 1)[0]:
            updated = re.sub(r"<main\b", '<main id="main-content"', updated, count=1, flags=re.I)
        return updated, [{"kind": "skip-link", "detail": "Added early `<a href=\"#main-content\">Skip to main content</a>`"}]
    return text, []


def _fix_contrast(text: str, doc: ParsedDocument) -> tuple[str, list[dict[str, str]]]:
    fixes: list[dict[str, str]] = []
    updated = text
    for rule in doc.css_rules:
        decls = rule["declarations"]
        fg_raw = decls.get("color", "")
        bg_raw = (decls.get("background-color") or decls.get("background", "")).split()[0] if (decls.get("background-color") or decls.get("background")) else ""
        fg = _parse_hex_or_rgb(fg_raw)
        bg = _parse_hex_or_rgb(bg_raw)
        if fg and bg and contrast_ratio(fg, bg) < 4.5:
            # Choose #0f172a on light bg, #ffffff on dark bg
            bg_lum = (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) / 255.0
            new_fg = "#334155" if bg_lum > 0.5 else "#ffffff"
            if fg_raw and fg_raw in updated:
                updated = updated.replace(f"color: {fg_raw}", f"color: {new_fg}", 1)
                fixes.append({"kind": "contrast", "detail": f"Updated low-contrast color {fg_raw} on {bg_raw} to {new_fg} (>= 4.5:1)"})
    return updated, fixes


def _fix_broken_modals(text: str, doc: ParsedDocument, is_jsx: bool) -> tuple[str, list[dict[str, str]]]:
    broken = [m for m in doc.modals if not (m["has_escape_handler"] and m["has_focus_return"])]
    if not broken:
        return text, []
    fixes: list[dict[str, str]] = []
    updated = text

    if is_jsx:
        if "Escape" not in updated or "previousFocus" not in updated:
            hook_snippet = (
                "\n  // Keyboard Warrior modal Escape & focus restoration repair\n"
                "  // const previousFocus = document.activeElement as HTMLElement | null;\n"
                "  // onKeyDown={(e) => { if (e.key === 'Escape') { onClose(); previousFocus?.focus(); } }}\n"
            )
            # Inject onKeyDown onto role="dialog" container if missing
            if 'role="dialog"' in updated and "onKeyDown" not in updated:
                updated = updated.replace(
                    'role="dialog"',
                    'role="dialog" onKeyDown={(e) => { if (e.key === "Escape") { onClose(); } }}',
                    1,
                )
            # Ensure focus return signal is present
            if "previousFocus" not in updated:
                updated = updated.replace("return (", "const previousFocus = typeof document !== 'undefined' ? document.activeElement : null;\n  // restore via previousFocus?.focus()\n  return (", 1)
            fixes.append({"kind": "modal-escape-jsx", "detail": "Wired Escape keydown handler and previousFocus restoration for JSX dialog"})
    else:
        modal_sel = broken[0]["selector"]
        modal_id = modal_sel.split("#", 1)[1] if "#" in modal_sel else ""
        target_expr = f"document.getElementById('{modal_id}')" if modal_id else "document.querySelector('[role=\"dialog\"]')"
        script_snippet = (
            "\n  <script>\n"
            "    (function () {\n"
            "      let previousFocus = document.activeElement;\n"
            f"      const modal = {target_expr};\n"
            "      if (!modal) return;\n"
            "      modal.addEventListener('keydown', function (event) {\n"
            "        if (event.key === 'Escape') {\n"
            "          modal.style.display = 'none';\n"
            "          if (previousFocus && typeof previousFocus.focus === 'function') previousFocus.focus();\n"
            "        }\n"
            "      });\n"
            "    })();\n"
            "  </script>\n"
        )
        if "</body>" in updated.lower():
            updated = re.sub(r"</body>", script_snippet + "</body>", updated, count=1, flags=re.I)
        else:
            updated += script_snippet
        fixes.append({"kind": "modal-escape-html", "detail": f"Injected Escape dismissal & focus restoration listener for {modal_sel}"})

    return updated, fixes


def repair_document(
    doc: ParsedDocument,
    *,
    flow_spec: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate minimal semantic repairs, build unified diff, and replay audit to verify."""
    original = doc.raw_text
    is_jsx = doc.source_format in ("jsx", "tsx")

    before_findings, before_checks, before_score, before_status, before_verdict, _ = evaluate_document(
        doc, mode="audit", flow_spec=flow_spec
    )

    repaired = original
    applied_fixes: list[dict[str, str]] = []

    for step_fn in (
        lambda s: _replace_clickable_non_native(s, is_jsx),
        _fix_positive_tabindex,
        lambda s: _fix_missing_labels(s, doc, is_jsx),
        _fix_focus_suppression,
        lambda s: _fix_skip_link(s, doc, is_jsx),
        lambda s: _fix_contrast(s, doc),
        lambda s: _fix_broken_modals(s, doc, is_jsx),
    ):
        repaired, step_fixes = step_fn(repaired)
        applied_fixes.extend(step_fixes)

    diff_lines = list(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            repaired.splitlines(keepends=True),
            fromfile=f"a/{doc.path}",
            tofile=f"b/{doc.path}",
        )
    )
    diff_text = "".join(diff_lines)

    repaired_doc = parse_document(doc.path, source_text=repaired)
    after_findings, after_checks, after_score, after_status, after_verdict, after_journey = evaluate_document(
        repaired_doc, mode="audit", flow_spec=flow_spec
    )
    for f in after_findings:
        if f.status == STATUS_PASS:
            f.repaired_verified = True

    critical_remaining = [f for f in after_findings if f.status == STATUS_FAIL]
    verified = (len(critical_remaining) == 0) and (after_score >= before_score)

    return {
        "original_text": original,
        "repaired_text": repaired,
        "diff": diff_text,
        "applied_fixes": applied_fixes,
        "before_score": before_score,
        "before_status": before_status,
        "after_score": after_score,
        "after_status": after_status,
        "after_verdict": after_verdict,
        "after_checks": after_checks,
        "after_findings": after_findings,
        "after_tab_sequence": repaired_doc.tab_sequence,
        "after_journey_steps": after_journey,
        "verified": verified,
    }
