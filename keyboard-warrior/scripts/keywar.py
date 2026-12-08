#!/usr/bin/env python3
"""Keyboard Warrior (`keywar`) — Chivalrous CLI for keyboard-only accessibility & focus auditing."""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from engine.browser_runner import (
    RemoteTargetBlockedError,
    detect_browser_capabilities,
    fetch_or_dump_url,
    is_url,
    run_playwright_journey,
    validate_target_url,
)
from engine.dom_a11y_parser import parse_document
from engine.models import (
    ALIAS,
    DISCLAIMER,
    KNIGHT_QUIPS,
    PROJECT_NAME,
    STATUS_FAIL,
    STATUS_NOT_RUN,
    STATUS_PASS,
    VERSION,
    KeywarReport,
    ParsedDocument,
)
from engine.repair_kit import repair_document
from engine.reporters import (
    render_html_quest_map,
    render_json,
    render_markdown,
    render_terminal,
)
from engine.trap_and_label_rules import evaluate_document

HOST_TARGETS = {
    "claude": Path(".claude") / "skills" / "keywar",
    "antigravity": Path(".agents") / "skills" / "keywar",
    "codex": Path(".codex") / "skills" / "keywar",
    "cursor": Path(".cursor") / "skills" / "keywar",
}


def _find_demo_dir() -> Path | None:
    candidates = [
        SCRIPT_DIR.parent.parent / "examples" / "trapped-checkout",
        SCRIPT_DIR.parent / "examples" / "trapped-checkout",
        SCRIPT_DIR.parent.parent.parent / "examples" / "trapped-checkout",
    ]
    for cand in candidates:
        if (cand / "checkout_broken.html").is_file():
            return cand
    return None


def _find_skill_source() -> Path:
    candidates = [
        Path.cwd() / "skills" / "keywar",
        SCRIPT_DIR.parent,
        SCRIPT_DIR.parent.parent / "skills" / "keywar",
    ]
    for parent in SCRIPT_DIR.parents:
        candidates.append(parent / "skills" / "keywar")
        candidates.append(parent / "skill")
    for cand in candidates:
        if (cand / "SKILL.md").is_file():
            return cand
    raise FileNotFoundError("Could not locate bundled SKILL.md directory.")


def _load_json_file(path_str: str | None, kind: str) -> dict[str, Any]:
    if not path_str:
        return {}
    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"{kind} file not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def _write_or_print(text: str, output_path: str | None, *, dry_run: bool = False) -> None:
    if output_path:
        if dry_run:
            print(f"[dry-run] Would write {len(text)} bytes to {output_path}")
            return
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Wrote report to {out}")
    else:
        sys.stdout.write(text)


def _format_report(report: KeywarReport, fmt: str, *, verbose: bool = False, quiet: bool = False) -> str:
    if fmt == "json":
        return render_json(report)
    if fmt == "markdown":
        return render_markdown(report)
    if fmt == "html":
        return render_html_quest_map(report)
    return render_terminal(report, verbose=verbose, quiet=quiet)


def _load_target_document(
    target: str | None,
    url: str | None,
    *,
    allow_remote: bool,
) -> tuple[ParsedDocument, dict[str, Any], str]:
    raw_ref = url or target
    if not raw_ref:
        raise ValueError("Specify a file path TARGET or --url URL.")

    if is_url(raw_ref):
        validate_target_url(raw_ref, allow_remote=allow_remote)
        html_text, browser_meta = fetch_or_dump_url(raw_ref, allow_remote=allow_remote)
        doc = parse_document(raw_ref, source_text=html_text)
        return doc, browser_meta, raw_ref

    path = Path(raw_ref)
    if not path.is_file():
        raise FileNotFoundError(f"Target file not found: {path}")
    doc = parse_document(path)
    return doc, {"status": STATUS_NOT_RUN, "backend": "static-parser"}, str(path)


def _run_audit_command(
    command: str,
    target: str | None,
    ns: argparse.Namespace,
    cfg: dict[str, Any],
) -> tuple[KeywarReport, int]:
    allow_remote = bool(getattr(ns, "allow_remote", False) or cfg.get("allow_remote", False))
    fail_on_trap = bool(getattr(ns, "fail_on_trap", False) or cfg.get("fail_on_trap", False))
    flow_path = getattr(ns, "flow", None) or cfg.get("flow")
    flow_spec = _load_json_file(flow_path, "Flow") if flow_path else None

    doc, browser_meta, resolved_target = _load_target_document(
        target, getattr(ns, "url", None), allow_remote=allow_remote
    )

    findings, checks, score, status, verdict, journey_steps = evaluate_document(
        doc, mode=command, flow_spec=flow_spec
    )

    if command == "flows" and is_url(resolved_target):
        live_steps, live_meta = run_playwright_journey(
            resolved_target, flow_spec=flow_spec, allow_remote=allow_remote
        )
        if live_steps:
            journey_steps = live_steps
        browser_meta = live_meta
        checks["browser_probe"] = live_meta.get("status", STATUS_NOT_RUN)
    else:
        checks["browser_probe"] = browser_meta.get("status", STATUS_NOT_RUN)

    report = KeywarReport(
        command=command,
        target=resolved_target,
        status=status,
        verdict=verdict,
        score=score,
        checks=checks,
        findings=findings,
        tab_sequence=doc.tab_sequence,
        journey_steps=journey_steps,
        browser_meta=browser_meta,
        disclaimer=DISCLAIMER,
        knight_quip=KNIGHT_QUIPS[status],
        timestamp=datetime.now(timezone.utc).isoformat(),
        metadata={"source_format": doc.source_format, "modals_detected": len(doc.modals)},
    )
    exit_code = 1 if (fail_on_trap and status == STATUS_FAIL) else 0
    return report, exit_code


def _run_fix_command(ns: argparse.Namespace, cfg: dict[str, Any]) -> tuple[KeywarReport, int]:
    allow_remote = bool(getattr(ns, "allow_remote", False) or cfg.get("allow_remote", False))
    fail_on_trap = bool(getattr(ns, "fail_on_trap", False) or cfg.get("fail_on_trap", False))
    dry_run = bool(getattr(ns, "dry_run", False))
    in_place = bool(getattr(ns, "in_place", False))
    flow_path = getattr(ns, "flow", None) or cfg.get("flow")
    flow_spec = _load_json_file(flow_path, "Flow") if flow_path else None

    doc, browser_meta, resolved_target = _load_target_document(
        ns.target, getattr(ns, "url", None), allow_remote=allow_remote
    )
    res = repair_document(doc, flow_spec=flow_spec)

    if in_place and not is_url(resolved_target):
        if dry_run:
            print(f"[dry-run] Would write repaired markup ({len(res['repaired_text'])} bytes) to {resolved_target}")
        else:
            Path(resolved_target).write_text(res["repaired_text"], encoding="utf-8")

    status = res["after_status"]
    report = KeywarReport(
        command="fix",
        target=resolved_target,
        status=status,
        verdict=res["after_verdict"],
        score=res["after_score"],
        checks=res["after_checks"],
        findings=res["after_findings"],
        tab_sequence=res["after_tab_sequence"],
        journey_steps=res["after_journey_steps"],
        repairs=res["applied_fixes"],
        diff_preview=res["diff"],
        browser_meta=browser_meta,
        disclaimer=DISCLAIMER,
        knight_quip=(
            f"Forge complete! Score rose from {res['before_score']}/100 to {res['after_score']}/100 — "
            f"{'verified trap-free on replay!' if res['verified'] else 'review remaining findings.'}"
        ),
        timestamp=datetime.now(timezone.utc).isoformat(),
        metadata={
            "before_score": res["before_score"],
            "after_score": res["after_score"],
            "verified": res["verified"],
            "dry_run": dry_run,
        },
    )
    exit_code = 1 if (fail_on_trap and status == STATUS_FAIL) else 0
    return report, exit_code


def _run_demo(ns: argparse.Namespace) -> tuple[KeywarReport, int]:
    demo_dir = _find_demo_dir()
    if demo_dir is None:
        raise FileNotFoundError("Bundled examples/trapped-checkout fixtures not found.")
    broken = demo_dir / "checkout_broken.html"
    flow_file = demo_dir / "flow.json"
    flow_spec = _load_json_file(str(flow_file), "Flow")

    doc = parse_document(broken)
    findings, checks, score, status, verdict, journey = evaluate_document(
        doc, mode="demo", flow_spec=flow_spec
    )
    rep_res = repair_document(doc, flow_spec=flow_spec)

    report = KeywarReport(
        command="demo",
        target=str(broken),
        status=status,
        verdict=verdict,
        score=score,
        checks=checks,
        findings=findings,
        tab_sequence=doc.tab_sequence,
        journey_steps=journey,
        repairs=rep_res["applied_fixes"],
        diff_preview=rep_res["diff"],
        browser_meta={"status": STATUS_NOT_RUN, "backend": "offline-demo-fixture"},
        disclaimer=DISCLAIMER,
        knight_quip=(
            f"{KNIGHT_QUIPS[status]} (Auto-repair preview lifts score from {score}/100 to {rep_res['after_score']}/100!)"
        ),
        timestamp=datetime.now(timezone.utc).isoformat(),
        metadata={
            "repaired_preview_score": rep_res["after_score"],
            "repaired_preview_status": rep_res["after_status"],
        },
    )
    return report, 0


def _run_doctor(fmt: str) -> str:
    caps = detect_browser_capabilities()
    demo_dir = _find_demo_dir()
    payload = {
        "project": PROJECT_NAME,
        "alias": ALIAS,
        "version": VERSION,
        "python": platform.python_version(),
        "zero_dependency_core": True,
        "demo_fixtures_ready": demo_dir is not None,
        "demo_dir": str(demo_dir) if demo_dir else None,
        **caps,
    }
    if fmt == "json":
        return json.dumps(payload, indent=2) + "\n"
    lines = [
        f"{PROJECT_NAME} ({ALIAS} v{VERSION}) — Armory Doctor",
        f"  Python runtime        : {payload['python']} (zero-dependency core ready)",
        f"  Optional Playwright   : {'installed' if caps['playwright_available'] else 'not installed (static parser + Edge fallback active)'}",
        f"  Optional axe-core     : {'installed' if caps['axe_core_available'] else 'not installed'}",
        f"  Headless browser      : {caps['headless_browser'] or 'none detected'}",
        f"  Demo checkout fixture : {'ready (' + str(demo_dir) + ')' if demo_dir else 'missing'}",
    ]
    return "\n".join(lines) + "\n"


def _run_install_host(host: str, workspace: str, *, dry_run: bool = False) -> str:
    src = _find_skill_source()
    dest = Path(workspace).resolve() / HOST_TARGETS[host]
    if dry_run:
        return f"[dry-run] Would copy portable skill from {src} to {dest}\n"
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
    return f"Installed {PROJECT_NAME} (/{ALIAS}) into {host} workspace skill directory: {dest}\n"


def _add_common_flags(p: argparse.ArgumentParser, *, is_subparser: bool = False) -> None:
    sup = argparse.SUPPRESS
    p.add_argument("--url", metavar="URL", default=sup if is_subparser else None, help="Target localhost URL (remote URLs blocked unless --allow-remote).")
    p.add_argument("--flow", metavar="FILE", default=sup if is_subparser else None, help="Path to flow.json keyboard journey specification.")
    p.add_argument("--allow-remote", action="store_true", default=sup if is_subparser else False, help="Explicitly permit auditing non-localhost HTTP/HTTPS URLs.")
    p.add_argument("--fail-on-trap", action="store_true", default=sup if is_subparser else False, help="Exit with code 1 when keyboard traps or FAIL checks exist.")
    p.add_argument("--in-place", action="store_true", default=sup if is_subparser else False, help="Write repaired markup back to TARGET during `fix` (ignored under --dry-run).")
    p.add_argument("--config", metavar="FILE", default=sup if is_subparser else None, help="Load JSON configuration defaults.")
    p.add_argument("--output", "-o", metavar="FILE", default=sup if is_subparser else None, help="Write output report to FILE instead of stdout.")
    p.add_argument("--format", "-f", choices=["terminal", "json", "markdown", "html"], default=sup if is_subparser else None, help="Report format (default: terminal).")
    p.add_argument("--verbose", "-v", action="store_true", default=sup if is_subparser else False, help="Show evidence, repair diffs, and detailed traces.")
    p.add_argument("--quiet", "-q", action="store_true", default=sup if is_subparser else False, help="Print compact one-line score summary.")
    p.add_argument("--dry-run", action="store_true", default=sup if is_subparser else False, help="Preview repairs or report writes without modifying files.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=ALIAS,
        description=(
            f"{PROJECT_NAME} v{VERSION} — Chivalrous Tab-key knight fighting mouse tyranny. "
            "Audits HTML, JSX/TSX, Vue, and localhost pages for keyboard traps, broken modals, missing labels, and focus-ring suppression."
        ),
    )
    parser.add_argument("--version", action="version", version=f"{PROJECT_NAME} ({ALIAS}) {VERSION}")
    _add_common_flags(parser, is_subparser=False)

    sub = parser.add_subparsers(dest="command")

    for name, help_text in (
        ("walk", "Trace deterministic Tab focus order and skip-link reachability."),
        ("trap", "Detect mouse-only clickable traps, positive tabindex, and broken modals."),
        ("labels", "Audit accessible names, <label for>, aria-hidden conflicts, focus rings, and contrast."),
        ("audit", "Run full keyboard-only focus, trap, modal, label, and contrast suite."),
        ("flows", "Simulate or execute a Tab/Shift+Tab/Enter/Escape keyboard journey."),
        ("fix", "Generate semantic HTML/JSX focus repairs and replay Tab walk to verify."),
        ("verify", "Re-audit target after repairs and enforce --fail-on-trap gate."),
    ):
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("target", nargs="?", help="Path to HTML/JSX/TSX/Vue file (or omit when using --url).")
        _add_common_flags(sp, is_subparser=True)

    sp_demo = sub.add_parser("demo", help="Run offline battle demo on bundled trapped-checkout fixtures.")
    _add_common_flags(sp_demo, is_subparser=True)

    sp_doc = sub.add_parser("doctor", help="Check Python runtime, Playwright/axe-core/Edge adapters, and fixtures.")
    _add_common_flags(sp_doc, is_subparser=True)

    sp_inst = sub.add_parser("install-host", help="Install portable /keywar skill into a host workspace.")
    sp_inst.add_argument("host", choices=sorted(HOST_TARGETS.keys()), help="Target AI host.")
    sp_inst.add_argument("--workspace", required=True, help="Target project workspace directory.")
    _add_common_flags(sp_inst, is_subparser=True)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)
    if not ns.command:
        parser.print_help()
        return 0

    try:
        cfg = _load_json_file(getattr(ns, "config", None), "Config")
        fmt = getattr(ns, "format", None) or cfg.get("format", "terminal")
        verbose = bool(getattr(ns, "verbose", False) or cfg.get("verbose", False))
        quiet = bool(getattr(ns, "quiet", False) or cfg.get("quiet", False))
        dry_run = bool(getattr(ns, "dry_run", False))
        output_path = getattr(ns, "output", None)

        if ns.command == "doctor":
            _write_or_print(_run_doctor(fmt), output_path, dry_run=dry_run)
            return 0

        if ns.command == "install-host":
            msg = _run_install_host(ns.host, ns.workspace, dry_run=dry_run)
            _write_or_print(msg, output_path, dry_run=dry_run)
            return 0

        if ns.command == "demo":
            report, code = _run_demo(ns)
        elif ns.command == "fix":
            report, code = _run_fix_command(ns, cfg)
        elif ns.command == "verify":
            report, code = _run_audit_command("verify", ns.target, ns, cfg)
        else:
            report, code = _run_audit_command(ns.command, ns.target, ns, cfg)

        rendered = _format_report(report, fmt, verbose=verbose, quiet=quiet)
        _write_or_print(rendered, output_path, dry_run=dry_run)
        return code

    except RemoteTargetBlockedError as err:
        print(f"[BLOCKED] {err}", file=sys.stderr)
        return 2
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
