"""Core data models, 5-state taxonomy, and chivalrous knight voice constants."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PROJECT_NAME = "Keyboard Warrior"
ALIAS = "keywar"
VERSION = "0.1.0"
TAGLINE = "Your app should work without a mouse."

STATUS_PASS = "PASS"
STATUS_FAIL = "FAIL"
STATUS_WARNING = "WARNING"
STATUS_NOT_RUN = "NOT_RUN"
STATUS_UNKNOWN = "UNKNOWN"
ALL_STATUSES = (STATUS_PASS, STATUS_FAIL, STATUS_WARNING, STATUS_NOT_RUN, STATUS_UNKNOWN)

DISCLAIMER = (
    "Automated DOM, ARIA, and keyboard checks catch focus traps, missing labels, and color contrast "
    "failures, but do not prove full WCAG 2.2 AA/AAA conformance — manual keyboard and screen-reader testing remains essential."
)

KNIGHT_QUIPS = {
    STATUS_PASS: "Thy Tab key rides unopposed across the realm — not a single rodent ambush in sight!",
    STATUS_WARNING: "The drawbridge lowers, Squire, though a few dim lanterns and missing skip-links merit polish.",
    STATUS_FAIL: "Halt! Mouse tyranny lurks in the DOM — clickable <div> traps block the righteous Tab key!",
    STATUS_NOT_RUN: "Thy gauntlet rests in its scabbard; no audit target was engaged.",
    STATUS_UNKNOWN: "Fog shrouds the accessibility tree; inspect the target manually before riding out.",
}

VERDICTS = {
    STATUS_PASS: "Mouse-Free Champion",
    STATUS_WARNING: "Squire of Tab (Minor Polish)",
    STATUS_FAIL: "Dungeon Trap (Mouse Required)",
    STATUS_NOT_RUN: "Quest Not Started",
    STATUS_UNKNOWN: "Uncharted DOM Territory",
}


@dataclass
class FocusableNode:
    """Represents a DOM/JSX/Vue element evaluated for sequential keyboard focus."""

    node_id: str
    tag: str
    role: str
    accessible_name: str
    name_source: str
    tabindex: int | None
    tab_order: int | None
    source_line: int
    attributes: dict[str, str] = field(default_factory=dict)
    text_content: str = ""
    in_modal: bool = False
    disabled: bool = False
    inert: bool = False
    aria_hidden: bool = False
    clickable_mouse_only: bool = False
    has_keyboard_handler: bool = False
    is_native_interactive: bool = False
    selector_hint: str = ""
    inline_style: str = ""
    classes: list[str] = field(default_factory=list)
    element_id: str = ""
    parent_tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class FocusFinding:
    """One deterministic keyboard, ARIA, label, focus-ring, or contrast audit finding."""

    rule_id: str
    title: str
    status: str
    severity: str
    message: str
    element: str = ""
    source_line: int | None = None
    evidence: str = ""
    fix_hint: str = ""
    repaired_verified: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class JourneyStep:
    """Single step in a simulated or live Tab/Shift+Tab/Enter/Escape keyboard journey."""

    step: int
    action: str
    target: str
    focused_node: str
    status: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedDocument:
    """Normalized representation of an HTML, JSX/TSX, or Vue template for focus & ARIA audits."""

    path: str
    source_format: str
    title: str
    nodes: list[FocusableNode]
    tab_sequence: list[FocusableNode]
    all_elements: list[dict[str, Any]]
    labels_by_for: dict[str, str]
    ids: set[str]
    css_rules: list[dict[str, Any]]
    skip_links: list[FocusableNode]
    modals: list[dict[str, Any]]
    focus_suppression: list[dict[str, Any]]
    raw_text: str
    js_handlers: list[str] = field(default_factory=list)


@dataclass
class KeywarReport:
    """Top-level report shared across terminal, JSON, Markdown, and HTML Focus Quest Map reporters."""

    command: str
    target: str
    status: str
    verdict: str
    score: int
    checks: dict[str, str]
    findings: list[FocusFinding]
    tab_sequence: list[FocusableNode]
    journey_steps: list[JourneyStep] = field(default_factory=list)
    repairs: list[dict[str, Any]] = field(default_factory=list)
    diff_preview: str = ""
    browser_meta: dict[str, Any] = field(default_factory=dict)
    disclaimer: str = DISCLAIMER
    knight_quip: str = ""
    timestamp: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project": PROJECT_NAME,
            "alias": ALIAS,
            "version": VERSION,
            "command": self.command,
            "target": self.target,
            "status": self.status,
            "verdict": self.verdict,
            "score": self.score,
            "checks": dict(self.checks),
            "findings": [f.to_dict() for f in self.findings],
            "tab_sequence": [n.to_dict() for n in self.tab_sequence],
            "journey_steps": [j.to_dict() for j in self.journey_steps],
            "repairs": list(self.repairs),
            "diff_preview": self.diff_preview,
            "browser_meta": dict(self.browser_meta),
            "disclaimer": self.disclaimer,
            "knight_quip": self.knight_quip,
            "timestamp": self.timestamp,
            "metadata": dict(self.metadata),
        }
