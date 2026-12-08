"""Pure-Python HTML, JSX/TSX, and Vue accessibility & sequential-focus parser."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from .models import FocusableNode, ParsedDocument

VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})

INTERACTIVE_ROLES = frozenset({
    "button", "link", "menuitem", "menuitemcheckbox", "menuitemradio",
    "option", "radio", "checkbox", "switch", "tab", "textbox",
    "combobox", "searchbox", "slider", "spinbutton", "treeitem",
})

CLICKABLE_NON_NATIVE_TAGS = frozenset({
    "div", "span", "li", "p", "td", "tr", "img", "svg", "section", "article", "label",
})

NAMED_COLORS = {
    "black": "#000000",
    "white": "#ffffff",
    "red": "#ff0000",
    "green": "#008000",
    "blue": "#0000ff",
    "gray": "#808080",
    "grey": "#808080",
    "silver": "#c0c0c0",
    "navy": "#000080",
    "yellow": "#ffff00",
    "orange": "#ffa500",
    "purple": "#800080",
    "transparent": "",
}


def _preprocess_jsx_or_vue(raw: str, fmt: str) -> str:
    """Normalize JSX/TSX, Vue or Svelte syntax into HTMLParser-safe markup while keeping line count."""
    text = raw
    if fmt == "svelte":
        text = re.sub(r"\bon:(click|keydown|keyup)(?:\|[a-zA-Z0-9_-]+)*(?=\s*=)", r"on\1", text)
    if fmt == "vue":
        text = re.sub(r"@click\b", "onclick", text)
        text = re.sub(r"@keydown(?:\.[a-zA-Z0-9_-]+)?", "onkeydown", text)
        text = re.sub(r"@keyup(?:\.[a-zA-Z0-9_-]+)?", "onkeyup", text)
        text = re.sub(r"v-on:click\b", "onclick", text)
        text = re.sub(r":tabindex\b", "tabindex", text)
        text = re.sub(r":disabled\b", "disabled", text)
        text = re.sub(r":aria-label\b", "aria-label", text)
        return text

    # For JSX/TSX, convert prop names and mask `={...}` blocks so `=>` doesn't break HTMLParser
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "=" and i + 1 < n and text[i + 1] == "{":
            # Mask balanced { ... } expression into quoted attribute preserving newlines
            depth = 0
            j = i + 1
            expr_chars: list[str] = []
            in_str: str | None = None
            while j < n:
                ch = text[j]
                if in_str:
                    if ch == "\\" and j + 1 < n:
                        expr_chars.append(ch)
                        expr_chars.append(text[j + 1])
                        j += 2
                        continue
                    if ch == in_str:
                        in_str = None
                else:
                    if ch in ("'", '"', "`"):
                        in_str = ch
                    elif ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            j += 1
                            break
                expr_chars.append(" " if ch == '"' else ch)
                j += 1
            inner = "".join(expr_chars).strip()
            inner_clean = inner.replace("\r", "")
            # Preserve exact line count by placing newlines outside or keeping single line
            nl_count = inner_clean.count("\n")
            inner_flat = " ".join(inner_clean.splitlines()).strip()
            out.append(f'="__EXPR__:{inner_flat}"')
            out.append("\n" * nl_count)
            i = j
            continue
        out.append(text[i])
        i += 1

    normalized = "".join(out)
    replacements = [
        (r"\bclassName=", "class="),
        (r"\bhtmlFor=", "for="),
        (r"\btabIndex=", "tabindex="),
        (r"\bonClick=", "onclick="),
        (r"\bonKeyDown=", "onkeydown="),
        (r"\bonKeyUp=", "onkeyup="),
        (r"\bonKeyPress=", "onkeypress="),
        (r"\bonCancel=", "oncancel="),
        (r"\breadOnly\b", "readonly"),
    ]
    for pat, rep in replacements:
        normalized = re.sub(pat, rep, normalized)
    return normalized


def _parse_style_declarations(decl_text: str) -> dict[str, str]:
    decls: dict[str, str] = {}
    for part in decl_text.split(";"):
        if ":" not in part:
            continue
        k, v = part.split(":", 1)
        k_clean = k.strip().lower()
        v_clean = v.strip()
        if k_clean:
            decls[k_clean] = v_clean
    return decls


def _parse_css_rules(css_text: str, base_line: int = 1) -> list[dict[str, Any]]:
    cleaned = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), css_text, flags=re.S)
    rules: list[dict[str, Any]] = []
    for match in re.finditer(r"([^{}@]+)\{([^{}]*)\}", cleaned, flags=re.S):
        selector = " ".join(match.group(1).split())
        body = match.group(2)
        line = base_line + cleaned[: match.start()].count("\n")
        decls = _parse_style_declarations(body)
        rules.append({
            "selector": selector,
            "declarations": decls,
            "line": line,
            "raw": match.group(0).strip(),
        })
    return rules


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[dict[str, Any]] = []
        self.stack: list[dict[str, Any]] = []
        self.style_blocks: list[tuple[int, str]] = []
        self.script_blocks: list[tuple[int, str]] = []
        self.title: str = ""
        self._in_style = False
        self._style_start = 1
        self._style_buf: list[str] = []
        self._in_script = False
        self._script_start = 1
        self._script_buf: list[str] = []
        self._in_title = False
        self._title_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str | None, str | None]]) -> None:
        tag_l = tag.lower()
        line, _ = self.getpos()
        attr_dict: dict[str, str] = {}
        for k, v in attrs:
            if k is None:
                continue
            attr_dict[k.lower()] = "" if v is None else v

        if tag_l == "style":
            self._in_style = True
            self._style_start = line
            self._style_buf = []
        elif tag_l == "script":
            self._in_script = True
            self._script_start = line
            self._script_buf = []
        elif tag_l == "title":
            self._in_title = True
            self._title_buf = []

        elem = {
            "index": len(self.elements),
            "tag": tag_l,
            "attrs": attr_dict,
            "line": line,
            "text_parts": [],
            "parent_indices": [p["index"] for p in self.stack],
            "parent_tags": [p["tag"] for p in self.stack],
            "children_indices": [],
        }
        if self.stack:
            self.stack[-1]["children_indices"].append(elem["index"])
        self.elements.append(elem)
        if tag_l not in VOID_TAGS:
            self.stack.append(elem)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str | None, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        tag_l = tag.lower()
        if tag_l not in VOID_TAGS and self.stack and self.stack[-1]["tag"] == tag_l:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "style" and self._in_style:
            self._in_style = False
            self.style_blocks.append((self._style_start, "".join(self._style_buf)))
        elif tag_l == "script" and self._in_script:
            self._in_script = False
            self.script_blocks.append((self._script_start, "".join(self._script_buf)))
        elif tag_l == "title" and self._in_title:
            self._in_title = False
            self.title = " ".join("".join(self._title_buf).split())

        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx]["tag"] == tag_l:
                del self.stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self._style_buf.append(data)
            return
        if self._in_script:
            self._script_buf.append(data)
            return
        if self._in_title:
            self._title_buf.append(data)
        if self.stack:
            for elem in self.stack:
                elem["text_parts"].append(data)


def _parse_tabindex(raw: str | None) -> int | None:
    if raw is None:
        return None
    s = raw.strip()
    if s.startswith("__EXPR__:"):
        s = s[len("__EXPR__:"):].strip().strip("{}")
    try:
        return int(s)
    except ValueError:
        return None


def _is_native_interactive(tag: str, attrs: dict[str, str]) -> bool:
    if tag == "a":
        return "href" in attrs
    if tag == "input":
        return attrs.get("type", "text").lower() != "hidden"
    if tag in ("button", "select", "textarea", "summary"):
        return True
    if tag == "area":
        return "href" in attrs
    if tag in ("audio", "video"):
        return "controls" in attrs
    if tag == "iframe":
        return True
    return False


def _implicit_role(tag: str, attrs: dict[str, str]) -> str:
    if "role" in attrs and attrs["role"].strip():
        return attrs["role"].strip().lower().split()[0]
    if tag == "a" and "href" in attrs:
        return "link"
    if tag == "button":
        return "button"
    if tag == "select":
        return "combobox"
    if tag == "textarea":
        return "textbox"
    if tag == "input":
        itype = attrs.get("type", "text").lower()
        mapping = {
            "button": "button",
            "submit": "button",
            "reset": "button",
            "checkbox": "checkbox",
            "radio": "radio",
            "range": "slider",
            "search": "searchbox",
        }
        return mapping.get(itype, "textbox")
    if tag == "dialog":
        return "dialog"
    if tag == "nav":
        return "navigation"
    if tag == "main":
        return "main"
    return tag


def _selector_hint(tag: str, attrs: dict[str, str], line: int) -> str:
    el_id = attrs.get("id", "").strip()
    if el_id:
        return f"{tag}#{el_id}"
    cls = attrs.get("class", "").strip()
    if cls and not cls.startswith("__EXPR__:"):
        first_cls = cls.split()[0]
        return f"{tag}.{first_cls}"
    return f"{tag}@L{line}"


def _detect_format(path: Path | None, source_text: str) -> str:
    if path is not None:
        ext = path.suffix.lower()
        if ext in (".jsx", ".tsx"):
            return ext.lstrip(".")
        if ext == ".vue":
            return "vue"
        if ext == ".svelte":
            return "svelte"
        if ext in (".html", ".htm"):
            return "html"
    if "<template" in source_text and ("@click" in source_text or "export default" in source_text):
        return "vue"
    if "className=" in source_text or "onClick=" in source_text or "export function" in source_text:
        return "tsx"
    return "html"


def parse_document(source: str | Path, *, source_text: str | None = None) -> ParsedDocument:
    """Parse an HTML, JSX/TSX, Vue or Svelte file or raw markup string into a ParsedDocument."""
    if source_text is None:
        path_obj = Path(source)
        raw_text = path_obj.read_text(encoding="utf-8", errors="replace")
        path_str = str(path_obj)
        fmt = _detect_format(path_obj, raw_text)
    else:
        raw_text = source_text
        path_str = str(source)
        fmt = _detect_format(Path(path_str) if "." in path_str else None, raw_text)

    markup = _preprocess_jsx_or_vue(raw_text, fmt) if fmt in ("jsx", "tsx", "vue", "svelte") else raw_text

    builder = _TreeBuilder()
    builder.feed(markup)
    builder.close()

    elements = builder.elements
    by_idx = {e["index"]: e for e in elements}

    # Collect IDs and text by ID for aria-labelledby resolution
    ids: set[str] = set()
    text_by_id: dict[str, str] = {}
    labels_by_for: dict[str, str] = {}

    for elem in elements:
        el_id = elem["attrs"].get("id", "").strip()
        txt = " ".join("".join(elem["text_parts"]).split())
        elem["text"] = txt
        if el_id:
            ids.add(el_id)
            text_by_id[el_id] = txt
        if elem["tag"] == "label":
            target_for = elem["attrs"].get("for", "").strip()
            if target_for and txt:
                labels_by_for[target_for] = txt

    # Parse CSS rules from <style> blocks
    css_rules: list[dict[str, Any]] = []
    for base_line, css_text in builder.style_blocks:
        css_rules.extend(_parse_css_rules(css_text, base_line=base_line))

    focus_suppression: list[dict[str, Any]] = []
    for rule in css_rules:
        sel_l = rule["selector"].lower()
        decls = rule["declarations"]
        if ":focus" in sel_l:
            outline = decls.get("outline", "").lower()
            outline_w = decls.get("outline-width", "").lower()
            has_replacement = any(
                k in decls and decls[k].lower() not in ("none", "0", "0px")
                for k in ("box-shadow", "border", "border-color", "background", "background-color")
            )
            if (outline in ("none", "0", "0px") or outline_w in ("0", "0px")) and not has_replacement:
                focus_suppression.append({
                    "selector": rule["selector"],
                    "line": rule["line"],
                    "declaration": f"outline: {decls.get('outline', decls.get('outline-width', 'none'))}",
                })

    # Collect JS/TSX/Vue keyboard and focus-return signals
    script_text = "\n".join(buf for _, buf in builder.script_blocks)
    if fmt in ("jsx", "tsx", "vue"):
        script_text += "\n" + raw_text
    js_handlers: list[str] = []
    for pat in (r"Escape", r"keydown", r"keyup", r"keypress", r"activeElement", r"previousFocus", r"returnFocus", r"triggerRef", r"\.focus\("):
        if re.search(pat, script_text):
            js_handlers.append(pat.replace("\\", ""))

    # Identify modal roots
    modal_indices: set[int] = set()
    modals_raw: list[dict[str, Any]] = []
    for elem in elements:
        attrs = elem["attrs"]
        role = attrs.get("role", "").lower()
        is_modal = (
            role in ("dialog", "alertdialog")
            or elem["tag"] == "dialog"
            or attrs.get("aria-modal", "").lower() == "true"
        )
        if is_modal:
            modal_indices.add(elem["index"])
            modals_raw.append({"elem": elem, "index": elem["index"]})

    # Build FocusableNode list for interactive, focusable, or clickable elements
    nodes: list[FocusableNode] = []
    for elem in elements:
        tag = elem["tag"]
        attrs = elem["attrs"]
        role = _implicit_role(tag, attrs)
        tabindex = _parse_tabindex(attrs.get("tabindex"))
        native = _is_native_interactive(tag, attrs)
        has_click = "onclick" in attrs
        has_kbd = any(k in attrs for k in ("onkeydown", "onkeyup", "onkeypress"))

        # Inherited states from ancestors
        ancestors = [by_idx[i] for i in elem["parent_indices"] if i in by_idx]
        is_disabled = "disabled" in attrs or attrs.get("aria-disabled", "").lower() == "true"
        is_inert = "inert" in attrs or any("inert" in a["attrs"] for a in ancestors)
        is_aria_hidden = attrs.get("aria-hidden", "").lower() == "true" or any(
            a["attrs"].get("aria-hidden", "").lower() == "true" for a in ancestors
        )
        is_hidden_attr = "hidden" in attrs
        inline_style = attrs.get("style", "")
        style_decls = _parse_style_declarations(inline_style) if inline_style else {}
        if style_decls.get("display", "").lower() == "none" or style_decls.get("visibility", "").lower() == "hidden":
            # Keep modal containers if hidden via inline style? Interactive items with display:none are unfocusable unless modal-controlled
            pass

        in_modal = elem["index"] in modal_indices or any(pi in modal_indices for pi in elem["parent_indices"])

        relevant = (
            native
            or tabindex is not None
            or has_click
            or role in INTERACTIVE_ROLES
            or tag == "dialog"
        )
        if not relevant:
            continue

        # Resolve accessible name (WAI-ARIA name computation approximation)
        acc_name = ""
        name_source = "none"
        if attrs.get("aria-label", "").strip() and not attrs["aria-label"].startswith("__EXPR__:"):
            acc_name = attrs["aria-label"].strip()
            name_source = "aria-label"
        elif attrs.get("aria-labelledby", "").strip():
            ref_ids = attrs["aria-labelledby"].strip().split()
            joined = " ".join(text_by_id.get(rid, "") for rid in ref_ids).strip()
            if joined:
                acc_name = joined
                name_source = "aria-labelledby"
        elif tag in ("input", "select", "textarea"):
            el_id = attrs.get("id", "").strip()
            if el_id and el_id in labels_by_for:
                acc_name = labels_by_for[el_id]
                name_source = "label[for]"
            elif "label" in elem["parent_tags"]:
                for anc in reversed(ancestors):
                    if anc["tag"] == "label" and anc["text"]:
                        acc_name = anc["text"]
                        name_source = "wrapping-label"
                        break
            if not acc_name and tag == "input" and attrs.get("type", "").lower() in ("submit", "reset", "button"):
                val = attrs.get("value", "").strip()
                if val:
                    acc_name = val
                    name_source = "value"
            if not acc_name and attrs.get("title", "").strip():
                acc_name = attrs["title"].strip()
                name_source = "title"
            if not acc_name and attrs.get("placeholder", "").strip():
                acc_name = ""  # Placeholder alone is NOT a sufficient accessible label
                name_source = "placeholder-only"
        else:
            if elem["text"]:
                acc_name = elem["text"]
                name_source = "text-content"
            elif attrs.get("title", "").strip():
                acc_name = attrs["title"].strip()
                name_source = "title"
            elif attrs.get("alt", "").strip():
                acc_name = attrs["alt"].strip()
                name_source = "alt"

        clickable_mouse_only = (
            has_click
            and not native
            and tag in CLICKABLE_NON_NATIVE_TAGS
            and (tabindex is None or tabindex < 0 or not has_kbd or role not in INTERACTIVE_ROLES)
        )

        # Inline focus suppression check
        if style_decls.get("outline", "").lower() in ("none", "0", "0px"):
            focus_suppression.append({
                "selector": _selector_hint(tag, attrs, elem["line"]),
                "line": elem["line"],
                "declaration": f"style=\"outline: {style_decls['outline']}\"",
            })

        classes_raw = attrs.get("class", "")
        classes = [] if classes_raw.startswith("__EXPR__:") else classes_raw.split()

        node = FocusableNode(
            node_id=f"n{len(nodes) + 1}",
            tag=tag,
            role=role,
            accessible_name=acc_name,
            name_source=name_source,
            tabindex=tabindex,
            tab_order=None,
            source_line=elem["line"],
            attributes=attrs,
            text_content=elem["text"],
            in_modal=in_modal,
            disabled=is_disabled,
            inert=is_inert,
            aria_hidden=is_aria_hidden,
            clickable_mouse_only=clickable_mouse_only,
            has_keyboard_handler=has_kbd,
            is_native_interactive=native,
            selector_hint=_selector_hint(tag, attrs, elem["line"]),
            inline_style=inline_style,
            classes=classes,
            element_id=attrs.get("id", "").strip(),
            parent_tags=list(elem["parent_tags"]),
        )
        # Skip hidden input type=hidden; non-focusable hidden attr prevents tab stop
        if not is_hidden_attr:
            nodes.append(node)
        else:
            node.inert = True
            nodes.append(node)

    # Compute deterministic sequential Tab order:
    # 1. Positive tabindex (>0) sorted ascending, stable by DOM order
    # 2. tabindex == 0 or native interactive without negative tabindex, in DOM order
    seq_candidates: list[tuple[int, int, FocusableNode]] = []
    for dom_idx, node in enumerate(nodes):
        if node.disabled or node.inert or node.aria_hidden:
            continue
        if node.tabindex is not None and node.tabindex < 0:
            continue
        if node.tabindex is not None and node.tabindex > 0:
            seq_candidates.append((node.tabindex, dom_idx, node))
        elif node.tabindex == 0 or node.is_native_interactive:
            seq_candidates.append((10**9, dom_idx, node))

    seq_candidates.sort(key=lambda item: (item[0], item[1]))
    tab_sequence: list[FocusableNode] = []
    for order_idx, (_, _, node) in enumerate(seq_candidates, start=1):
        node.tab_order = order_idx
        tab_sequence.append(node)

    # Identify skip links (early anchor links targeting #id or main)
    skip_links: list[FocusableNode] = []
    for node in tab_sequence[:3]:
        href = node.attributes.get("href", "")
        if node.tag == "a" and href.startswith("#") and len(href) > 1:
            target_id = href[1:]
            if target_id in ids or "skip" in node.accessible_name.lower() or target_id in ("main", "main-content", "content"):
                skip_links.append(node)

    # Enrich modal metadata for intentional containment vs broken trap analysis
    modals: list[dict[str, Any]] = []
    has_escape_in_script = bool(re.search(r"Escape|keyCode\s*===?\s*27|onCancel", script_text))
    has_focus_return_in_script = bool(
        re.search(r"previousFocus|returnFocus|triggerRef|opener|activeElement", script_text)
        and re.search(r"\.focus\(", script_text)
    )
    for m_info in modals_raw:
        m_elem = m_info["elem"]
        m_idx = m_info["index"]
        m_attrs = m_elem["attrs"]
        m_nodes = [
            n for n in nodes
            if n.in_modal and (
                n.element_id == m_attrs.get("id", "")
                or n.source_line >= m_elem["line"]
            )
        ]
        # Focusable children inside this modal
        focusable_in_modal = [n for n in tab_sequence if n.in_modal]
        close_controls = [
            n for n in focusable_in_modal
            if any(w in (n.accessible_name + " " + n.element_id + " " + " ".join(n.classes)).lower() for w in ("close", "cancel", "dismiss", "save", "confirm"))
        ]
        m_has_kbd = any(k in m_attrs for k in ("onkeydown", "onkeyup", "oncancel")) or any(
            n.has_keyboard_handler for n in m_nodes
        )
        is_native_dialog = m_elem["tag"] == "dialog"
        has_escape = is_native_dialog or has_escape_in_script or (
            m_has_kbd and ("Escape" in script_text or "oncancel" in m_attrs or "Escape" in str(m_attrs))
        )
        has_focus_return = is_native_dialog or has_focus_return_in_script or ("returnFocus" in raw_text)
        modals.append({
            "selector": _selector_hint(m_elem["tag"], m_attrs, m_elem["line"]),
            "line": m_elem["line"],
            "tag": m_elem["tag"],
            "aria_modal": m_attrs.get("aria-modal", "").lower() == "true" or is_native_dialog,
            "focusable_count": len(focusable_in_modal),
            "has_close_control": len(close_controls) > 0,
            "has_escape_handler": has_escape,
            "has_focus_return": has_focus_return,
            "has_tab_wrap": bool(re.search(r"shiftKey|focusables|Tab", script_text)) or is_native_dialog,
        })

    return ParsedDocument(
        path=path_str,
        source_format=fmt,
        title=builder.title or Path(path_str).name,
        nodes=nodes,
        tab_sequence=tab_sequence,
        all_elements=elements,
        labels_by_for=labels_by_for,
        ids=ids,
        css_rules=css_rules,
        skip_links=skip_links,
        modals=modals,
        focus_suppression=focus_suppression,
        raw_text=raw_text,
        js_handlers=js_handlers,
    )
