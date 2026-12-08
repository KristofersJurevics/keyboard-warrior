"""Comprehensive unit tests for Keyboard Warrior (`keywar`), including zero-dependency checks."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = TESTS_DIR.parent

# Support running from either gh/tests or keyboard-warrior/tests
if (ROOT_DIR / "keyboard-warrior" / "scripts" / "keywar.py").is_file():
    SCRIPTS_DIR = ROOT_DIR / "keyboard-warrior" / "scripts"
elif (ROOT_DIR / "src" / "keywar.py").is_file():
    SCRIPTS_DIR = ROOT_DIR / "src"
else:
    SCRIPTS_DIR = ROOT_DIR / "skills" / "keywar" / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import keywar  # noqa: E402
from engine.browser_runner import RemoteTargetBlockedError, validate_target_url  # noqa: E402
from engine.dom_a11y_parser import parse_document  # noqa: E402
from engine.models import STATUS_FAIL, STATUS_NOT_RUN, STATUS_PASS  # noqa: E402
from engine.repair_kit import repair_document  # noqa: E402
from engine.trap_and_label_rules import evaluate_document  # noqa: E402

EXAMPLES_DIR = ROOT_DIR / "examples" / "trapped-checkout"
BROKEN_HTML = EXAMPLES_DIR / "checkout_broken.html"
REPAIRED_HTML = EXAMPLES_DIR / "checkout_repaired.html"
VALID_MODAL_HTML = EXAMPLES_DIR / "valid_modal.html"
MODAL_TSX = EXAMPLES_DIR / "Modal.tsx"
MODAL_SVELTE = EXAMPLES_DIR / "Modal.svelte"
FLOW_JSON = EXAMPLES_DIR / "flow.json"


class TestKeyboardWarriorCore(unittest.TestCase):
    def test_deterministic_tab_order_trace_excludes_disabled_inert_and_negative(self) -> None:
        html = """<!DOCTYPE html><html><body>
          <button id="b0">Zero</button>
          <button id="b2" tabindex="2">SecondPositive</button>
          <button id="b1" tabindex="1">FirstPositive</button>
          <button id="bdis" disabled>Disabled</button>
          <div inert><a href="/hidden">InertLink</a></div>
          <button id="bneg" tabindex="-1">ProgrammaticOnly</button>
        </body></html>"""
        doc = parse_document("inline.html", source_text=html)
        ids = [n.element_id for n in doc.tab_sequence]
        self.assertEqual(ids, ["b1", "b2", "b0"])
        self.assertEqual([n.tab_order for n in doc.tab_sequence], [1, 2, 3])

    def test_mouse_only_div_trap_detected_in_html_and_tsx(self) -> None:
        doc_html = parse_document(BROKEN_HTML)
        findings, checks, score, status, _, _ = evaluate_document(doc_html, mode="trap")
        self.assertEqual(status, STATUS_FAIL)
        self.assertEqual(checks["mouse_only_traps"], STATUS_FAIL)
        key01 = [f for f in findings if f.rule_id == "KEY-01"]
        self.assertGreaterEqual(len(key01), 2)
        self.assertLess(score, 80)

        doc_tsx = parse_document(MODAL_TSX)
        tsx_findings, tsx_checks, _, tsx_status, _, _ = evaluate_document(doc_tsx, mode="audit")
        self.assertEqual(tsx_status, STATUS_FAIL)
        self.assertEqual(tsx_checks["mouse_only_traps"], STATUS_FAIL)
        self.assertTrue(any(f.rule_id == "KEY-01" for f in tsx_findings))

    def test_mouse_only_svelte_modal_is_detected(self) -> None:
        doc = parse_document(MODAL_SVELTE)
        findings, checks, _, _, _, _ = evaluate_document(doc, mode="audit")
        self.assertGreaterEqual(sum(f.rule_id == "KEY-01" for f in findings), 2)
        self.assertEqual(checks["mouse_only_traps"], STATUS_FAIL)
        self.assertEqual(doc.source_format, "svelte")
        pay = next(node for node in doc.nodes if node.element_id == "pay")
        source_line = next(
            i for i, line in enumerate(MODAL_SVELTE.read_text().splitlines(), 1)
            if 'id="pay"' in line
        )
        self.assertEqual(pay.source_line, source_line)

    def test_svelte_keyboard_handlers_and_modifiers_are_recognized(self) -> None:
        for event in ("keydown", "keyup"):
            for modifier in ("", "|preventDefault"):
                with self.subTest(event=event, modifier=modifier):
                    source = (
                        '<div role="button" tabindex="0" on:click={() => save()} '
                        f'on:{event}{modifier}='
                        '{(event) => {\n'
                        'if (event.key === "Enter") save();\n}}>Save</div>'
                    )
                    doc = parse_document("Keyboard.svelte", source_text=source)
                    node = doc.nodes[0]
                    self.assertIn("onclick", node.attributes)
                    self.assertTrue(node.has_keyboard_handler)
                    self.assertFalse(node.clickable_mouse_only)
                    findings, _, _, _, _, _ = evaluate_document(doc, mode="audit")
                    self.assertFalse(any(f.rule_id == "KEY-01" for f in findings))

    def test_intentional_modal_containment_is_not_flagged_as_trap(self) -> None:
        doc_valid = parse_document(VALID_MODAL_HTML)
        findings, checks, score, status, _, _ = evaluate_document(doc_valid, mode="audit")
        self.assertEqual(checks["modal_containment"], STATUS_PASS)
        self.assertEqual(status, STATUS_PASS)
        self.assertEqual(score, 100)
        self.assertFalse(any(f.rule_id == "KEY-03" and f.status == STATUS_FAIL for f in findings))
        self.assertTrue(any(f.rule_id == "KEY-03" and f.status == STATUS_PASS for f in findings))

    def test_broken_modal_missing_escape_and_focus_return_is_flagged(self) -> None:
        doc_broken = parse_document(BROKEN_HTML)
        findings, checks, _, _, _, _ = evaluate_document(doc_broken, mode="trap")
        self.assertEqual(checks["modal_containment"], STATUS_FAIL)
        self.assertTrue(any(f.rule_id == "KEY-03" and f.status == STATUS_FAIL for f in findings))

    def test_missing_accessible_names_css_outline_and_aria_hidden_conflict(self) -> None:
        doc_broken = parse_document(BROKEN_HTML)
        findings, checks, _, _, _, _ = evaluate_document(doc_broken, mode="labels")
        self.assertEqual(checks["accessible_names"], STATUS_FAIL)
        self.assertEqual(checks["focus_visible"], STATUS_FAIL)
        self.assertEqual(checks["color_contrast"], STATUS_FAIL)
        self.assertEqual(checks["mouse_only_traps"], STATUS_NOT_RUN)  # scoped to labels mode
        self.assertTrue(any(f.rule_id == "KEY-04" for f in findings))
        self.assertTrue(any(f.rule_id == "KEY-05" for f in findings))
        self.assertTrue(any(f.rule_id == "KEY-08" for f in findings))

        ghost_html = '<html><body><div aria-hidden="true"><button id="ghost">Hidden Btn</button></div></body></html>'
        ghost_doc = parse_document("ghost.html", source_text=ghost_html)
        g_findings, g_checks, _, g_status, _, _ = evaluate_document(ghost_doc, mode="audit")
        self.assertEqual(g_status, STATUS_FAIL)
        self.assertEqual(g_checks["aria_hidden_focus"], STATUS_FAIL)
        self.assertTrue(any(f.rule_id == "KEY-07" for f in g_findings))

    def test_repair_and_verify_loop_lifts_broken_checkout_to_pass(self) -> None:
        flow_spec = json.loads(FLOW_JSON.read_text(encoding="utf-8"))
        doc = parse_document(BROKEN_HTML)
        res = repair_document(doc, flow_spec=flow_spec)
        self.assertEqual(res["before_status"], STATUS_FAIL)
        self.assertEqual(res["after_status"], STATUS_PASS)
        self.assertEqual(res["after_score"], 100)
        self.assertTrue(res["verified"])
        self.assertIn("--- a/", res["diff"])
        self.assertIn("+++ b/", res["diff"])
        self.assertTrue(all(st.status == STATUS_PASS for st in res["after_journey_steps"]))

    def test_localhost_safety_guard_blocks_remote_without_opt_in(self) -> None:
        ok_local, mode_local = validate_target_url("http://127.0.0.1:5173/checkout")
        self.assertTrue(ok_local)
        self.assertIn("localhost", mode_local)

        ok_lh, _ = validate_target_url("http://localhost:3000")
        self.assertTrue(ok_lh)

        with self.assertRaises(RemoteTargetBlockedError):
            validate_target_url("https://example.com/checkout", allow_remote=False)

        ok_remote, mode_remote = validate_target_url("https://example.com/checkout", allow_remote=True)
        self.assertTrue(ok_remote)
        self.assertIn("remote-authorized", mode_remote)


class TestKeyboardWarriorCLI(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(SCRIPTS_DIR / "keywar.py"), *args]
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False)

    def test_version_doctor_and_demo_json_html(self) -> None:
        v = self._run_cli("--version")
        self.assertEqual(v.returncode, 0)
        self.assertIn("Keyboard Warrior", v.stdout)

        doc_p = self._run_cli("doctor", "--format", "json")
        self.assertEqual(doc_p.returncode, 0)
        doc_data = json.loads(doc_p.stdout)
        self.assertTrue(doc_data["zero_dependency_core"])

        demo_p = self._run_cli("demo", "--format", "json")
        self.assertEqual(demo_p.returncode, 0)
        demo_data = json.loads(demo_p.stdout)
        self.assertEqual(demo_data["status"], STATUS_FAIL)
        self.assertIn("do not prove full WCAG", demo_data["disclaimer"])

        with tempfile.TemporaryDirectory() as tmp:
            html_out = Path(tmp) / "quest.html"
            hp = self._run_cli("audit", str(REPAIRED_HTML), "--flow", str(FLOW_JSON), "--format", "html", "--output", str(html_out))
            self.assertEqual(hp.returncode, 0)
            html_text = html_out.read_text(encoding="utf-8")
            self.assertIn("Focus Quest Map", html_text)
            self.assertIn("<svg", html_text)
            self.assertIn("do not prove full WCAG", html_text)

    def test_dry_run_preserves_files_and_fail_on_trap_exits_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_broken = Path(tmp) / "broken.html"
            original_bytes = BROKEN_HTML.read_bytes()
            copy_broken.write_bytes(original_bytes)

            fix_p = self._run_cli("fix", str(copy_broken), "--in-place", "--dry-run", "--quiet")
            self.assertEqual(fix_p.returncode, 0)
            self.assertEqual(copy_broken.read_bytes(), original_bytes)

            fail_p = self._run_cli("verify", str(copy_broken), "--fail-on-trap", "--quiet")
            self.assertEqual(fail_p.returncode, 1)

            pass_p = self._run_cli("verify", str(REPAIRED_HTML), "--flow", str(FLOW_JSON), "--fail-on-trap", "--quiet")
            self.assertEqual(pass_p.returncode, 0)

            remote_p = self._run_cli("audit", "--url", "https://example.com")
            self.assertEqual(remote_p.returncode, 2)
            self.assertIn("--allow-remote", remote_p.stderr)

    def test_install_host_and_config_loading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "keywar.json"
            cfg.write_text(json.dumps({"format": "markdown"}), encoding="utf-8")
            md_p = self._run_cli("audit", str(VALID_MODAL_HTML), "--config", str(cfg))
            self.assertEqual(md_p.returncode, 0)
            self.assertIn("# Keyboard Warrior", md_p.stdout)

            inst_p = self._run_cli("install-host", "antigravity", "--workspace", tmp)
            self.assertEqual(inst_p.returncode, 0)
            self.assertTrue((Path(tmp) / ".agents" / "skills" / "keywar" / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
