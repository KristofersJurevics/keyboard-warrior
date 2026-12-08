"""Localhost-only safety-gated browser probe (Playwright/axe-core or headless Edge fallback)."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .models import STATUS_FAIL, STATUS_NOT_RUN, STATUS_PASS, JourneyStep

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0"})


class RemoteTargetBlockedError(ValueError):
    """Raised when a remote URL is supplied without explicit `--allow-remote` authorization."""


def is_url(target: str) -> bool:
    parsed = urlparse(target)
    return parsed.scheme in ("http", "https", "file")


def validate_target_url(target: str, *, allow_remote: bool = False) -> tuple[bool, str]:
    """Validate that a target URL stays on localhost/file unless `--allow-remote` is set."""
    parsed = urlparse(target)
    if parsed.scheme not in ("http", "https"):
        return True, "local-file"

    host = (parsed.hostname or "").lower()
    if host in LOCAL_HOSTS:
        return True, f"localhost:{host}"

    if allow_remote:
        return True, f"remote-authorized:{host}"

    raise RemoteTargetBlockedError(
        f"Refusing remote target '{target}' under localhost-only safety guard. "
        "Test against a local file or http://localhost URL, or pass --allow-remote explicitly."
    )


def find_edge_executable() -> str | None:
    """Locate Microsoft Edge or Chromium binary if available on this host."""
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for cand in candidates:
        if Path(cand).is_file():
            return cand
    for name in ("msedge", "microsoft-edge", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def detect_browser_capabilities() -> dict[str, Any]:
    """Report optional Playwright, axe-core, and headless Edge availability."""
    has_playwright = importlib.util.find_spec("playwright") is not None
    has_axe = any(
        importlib.util.find_spec(mod) is not None
        for mod in ("axe_playwright_python", "axe_selenium_python")
    )
    edge_path = find_edge_executable()
    return {
        "playwright_available": has_playwright,
        "axe_core_available": has_axe,
        "headless_browser": edge_path,
        "headless_available": edge_path is not None,
    }


def fetch_or_dump_url(url: str, *, allow_remote: bool = False, use_browser_dom: bool = True) -> tuple[str, dict[str, Any]]:
    """Fetch HTML from a validated URL using headless Edge DOM dump (preferred) or stdlib urllib."""
    _, mode = validate_target_url(url, allow_remote=allow_remote)
    caps = detect_browser_capabilities()
    edge = caps.get("headless_browser")

    if use_browser_dom and edge:
        with tempfile.TemporaryDirectory(prefix="keywar_edge_") as profile_dir:
            cmd = [
                edge,
                "--headless",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                f"--user-data-dir={profile_dir}",
                "--dump-dom",
                url,
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, check=False)
                if proc.returncode == 0 and proc.stdout.strip():
                    return proc.stdout, {"mode": mode, "backend": "headless-edge-dump-dom", "status": STATUS_PASS}
            except (OSError, subprocess.TimeoutExpired):
                pass

    req = urllib.request.Request(url, headers={"User-Agent": "KeyboardWarrior/0.1.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 (guarded by validate_target_url)
        html_text = resp.read().decode("utf-8", errors="replace")
    return html_text, {"mode": mode, "backend": "urllib-localhost", "status": STATUS_PASS}


def run_playwright_journey(
    target_url: str,
    flow_spec: dict[str, Any] | None = None,
    *,
    allow_remote: bool = False,
) -> tuple[list[JourneyStep], dict[str, Any]]:
    """Execute a live Tab/Shift+Tab/Enter/Escape journey when Playwright is installed."""
    validate_target_url(target_url, allow_remote=allow_remote)
    caps = detect_browser_capabilities()
    if not caps["playwright_available"]:
        return [], {
            "status": STATUS_NOT_RUN,
            "backend": "none",
            "reason": "Optional Playwright package not installed; static/Edge DOM audit executed instead.",
            **caps,
        }

    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    steps_out: list[JourneyStep] = []
    steps_raw = (flow_spec or {}).get("steps", [{"action": "Tab"}, {"action": "Tab"}, {"action": "Shift+Tab"}])

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(target_url, wait_until="domcontentloaded")
        for idx, step in enumerate(steps_raw, start=1):
            action = str(step.get("action", "Tab"))
            key_name = "Shift+Tab" if action.lower() == "shift+tab" else action
            if key_name in ("Tab", "Shift+Tab", "Enter", "Escape"):
                page.keyboard.press(key_name)
            if step.get("input"):
                page.keyboard.type(str(step["input"]))
            active = page.evaluate(
                "() => { const el = document.activeElement; return el ? (el.tagName.toLowerCase() + (el.id ? '#' + el.id : '')) : 'none'; }"
            )
            steps_out.append(JourneyStep(idx, action, str(step.get("target_selector", action)), str(active), STATUS_PASS, "Executed in headless Chromium"))
        browser.close()

    return steps_out, {"status": STATUS_PASS, "backend": "playwright", **caps}
