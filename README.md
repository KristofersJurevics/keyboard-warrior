<div align="center">

<img src="assets/logo.png" alt="Keyboard Warrior logo" width="220" />

# Keyboard Warrior

*Your app should work without a mouse.*

[![MIT license](https://img.shields.io/badge/license-MIT-287c65)](LICENSE) [![Version 0.1.0](https://img.shields.io/badge/version-0.1.0-4268b2)](#status) [![Platforms](https://img.shields.io/badge/platforms-ChatGPT%20%7C%20Codex%20%7C%20Claude%20%7C%20Antigravity-6957a0)](#platform-packages) [![CI workflow](https://img.shields.io/badge/CI-unittest-3b82f6)](.github/workflows/ci.yml)

</div>

Keyboard Warrior (`keywar` / `/keywar`) audits HTML, JSX/TSX, Vue templates, and localhost apps for keyboard-only accessibility failures. It traces deterministic Tab order, hunts mouse-only `<div onclick>` traps, positive `tabindex` hijacks, broken modals (while preserving legitimate WAI-ARIA modal focus containment), missing accessible names, CSS `:focus` outline suppression, and low contrast, then generates minimal semantic repairs and replays the Tab walk to prove the fix works.

## Why it matters and who benefits

Apps that pass a quick mouse click-through often leave keyboard, switch, and screen-reader users stranded at the first custom `<div class="btn">`, inside a modal without `Escape` handling, or lost on a page where `*:focus { outline: none; }` erases every focus ring.

- **Frontend developers and UI engineers** trace exact Tab order and catch clickable `<div>` traps in HTML, React JSX/TSX, and Vue templates before code review.
- **Accessibility testers and QA teams** replay `Tab`, `Shift+Tab`, `Enter`, and `Escape` journeys via `flow.json` and inspect the offline dark-mode HTML **Focus Quest Map**.
- **Maintainers and CI pipelines** enforce zero-trap merges with `--fail-on-trap`, JSON reports, and a localhost-only safety guard that blocks remote URLs unless `--allow-remote` is passed.

## How it works

![Keyboard Warrior quick overview](assets/overview.png)

## See it run

![Keyboard Warrior CLI and Focus Quest Map walkthrough](assets/demo.gif)

[Read the full recorded command transcript](assets/demo-transcript.txt)

## Platform packages

| Platform | Skill location | Invocation |
| --- | --- | --- |
| Claude | `skills/keywar/SKILL.md` with `.claude-plugin/plugin.json` | `/keyboard-warrior:keywar` where plugin skills are supported |
| Antigravity | `skills/keywar/SKILL.md` with `plugin.json` | `/keywar` where skill slash commands are supported |
| ChatGPT / Codex | `skills/keyboard-warrior/SKILL.md` with `plugin.json` | Mention `Keyboard Warrior` or `$keywar` with the target path |
| GitHub / CLI | `keyboard-warrior/SKILL.md` with runtime, launchers, and tests | Run `keywar --help` locally or load the skill in a compatible host |

The core runtime requires Python 3.10 or newer and zero third-party packages. Installing optional `playwright` enables live headless browser Tab journeys (with automatic headless Edge `--dump-dom` detection when Edge is present on the host).

## Install from GitHub or direct download

One repository works for **Claude**, **Antigravity**, **ChatGPT / Codex**, and local CLI use.

```shell
# Claude (run inside Claude)
/plugin marketplace add himanshu5trpth/keyboard-warrior
/plugin install keyboard-warrior@keyboard-warrior-marketplace

# Antigravity (Windows PowerShell)
git clone https://github.com/himanshu5trpth/keyboard-warrior.git "$HOME\.gemini\config\plugins\keyboard-warrior"

# Antigravity (macOS / Linux)
git clone https://github.com/himanshu5trpth/keyboard-warrior.git ~/.gemini/config/plugins/keyboard-warrior

# ChatGPT / Codex (Windows PowerShell)
git clone https://github.com/himanshu5trpth/keyboard-warrior.git "$HOME\.codex\skills\keyboard-warrior"

# Local CLI install via pip (zero-dependency core, or add [browser] for Playwright)
git clone https://github.com/himanshu5trpth/keyboard-warrior.git
cd keyboard-warrior
python -m pip install .
python -m pip install ".[browser]"
keywar --help

# Direct ZIP download
curl -L -o keyboard-warrior.zip https://github.com/himanshu5trpth/keyboard-warrior/archive/refs/heads/main.zip
```

After extracting the ZIP archive, run `python keyboard-warrior/scripts/keywar.py --help` or add the folder to `PATH` to call `keywar.cmd` on Windows and `sh ./keywar` on macOS or Linux. You can also copy the portable skill into any workspace with `keywar install-host antigravity --workspace /path/to/project` (or `claude`, `codex`, `cursor`).

## Quick start

Run the bundled offline trapped-checkout battle demo first:

```shell
keywar --help
keywar --version
keywar doctor
keywar demo --verbose
keywar audit examples/trapped-checkout/checkout_broken.html --flow examples/trapped-checkout/flow.json
keywar fix examples/trapped-checkout/checkout_broken.html --flow examples/trapped-checkout/flow.json --dry-run --verbose
keywar verify examples/trapped-checkout/checkout_repaired.html --flow examples/trapped-checkout/flow.json --fail-on-trap
keywar audit examples/trapped-checkout/checkout_repaired.html --flow examples/trapped-checkout/flow.json --format html --output quest-map.html
```

## Detailed workflow

![Keyboard Warrior full component architecture](assets/architecture.png)

1. **Parse accessibility tree & Tab sequence (`dom_a11y_parser.py`)**: Reads `.html`, `.jsx`, `.tsx`, `.vue`, and `.svelte` inputs into a unified element tree (`ParsedDocument`). Computes deterministic sequential Tab order (`tabindex > 0` first, then `tabindex == 0` and native interactive controls, excluding `disabled`, `inert`, `aria-hidden="true"`, and `tabindex="-1"`), resolves `<label for>`, `aria-label`, and `aria-labelledby` names, detects skip links, and extracts CSS `:focus` / `:focus-visible` and color rules.
2. **Evaluate keyboard & label rules (`trap_and_label_rules.py`)**: Checks eight deterministic rules (`KEY-01` through `KEY-08`) plus optional `flow.json` journey simulation (`Tab`, `Shift+Tab`, `Enter`, `Escape`). Crucially, `KEY-03` distinguishes compliant WAI-ARIA modal containment (`Escape` handler + keyboard close button + focus restoration = `PASS`) from broken modal traps (`FAIL`). Every check reports `PASS`, `FAIL`, `WARNING`, `NOT_RUN`, or `UNKNOWN`.
3. **Gate remote targets & probe localhost (`browser_runner.py`)**: Enforces a localhost-only safety guard that permits local files and loopback addresses (`localhost`, `127.0.0.1`, `::1`) while blocking remote HTTP/HTTPS URLs unless `--allow-remote` is explicitly provided. Uses optional `playwright` (+ `axe-core` if installed) or headless `msedge` `--dump-dom` when available.
4. **Forge verified repairs & Focus Quest Map (`repair_kit.py` + `reporters.py`)**: Generates minimal semantic fixes (converting `<div onclick>` to `<button type="button">`, adding `<label for>` / `aria-label`, wiring `Escape` + focus restoration, restoring `:focus-visible` rings) with `--dry-run` unified diff previews, then replays the identical Tab walk to verify the post-repair score. Outputs terminal text, JSON, Markdown, or the offline dark-mode HTML **Focus Quest Map** featuring an inline SVG numbered Tab-order trace diagram.

> **Scope notice:** Automated DOM, ARIA, and contrast checks catch structural keyboard barriers, but do not prove full WCAG 2.2 AA/AAA conformance. Manual keyboard and screen-reader testing remains essential.

## Eight rules and verdicts

| Rule | Check | What triggers a failure or warning |
| --- | --- | --- |
| `KEY-01` | Mouse-Only Interactive Traps | Clickable `<div>`, `<span>`, `<li>`, `<img>`, or `<svg>` without interactive role, focusability, or keyboard handler |
| `KEY-02` | Positive `tabindex > 0` | Elements with `tabindex > 0` that scramble natural DOM reading order |
| `KEY-03` | Modal Escape & Focus Return | Modals missing `Escape` dismissal, keyboard close control, or focus restoration (`PASS` when intentional modal containment is compliant) |
| `KEY-04` | Accessible Names & Labels | Empty `<button>` / `<a>`, unlabeled `<input>` / `<select>`, or placeholder-only fields without `<label>` / `aria-label` |
| `KEY-05` | Focus-Visible Indicator | `:focus` / `:focus-visible` sets `outline: none` or `outline: 0` without a visible replacement |
| `KEY-06` | Skip-to-Content Link | Multi-control pages (`>= 5` non-modal stops or `<nav>`) missing an early `#id` skip link (`WARNING`) |
| `KEY-07` | `aria-hidden` Focus Conflict | Keyboard-focusable element trapped inside `aria-hidden="true"` without `inert` or `tabindex="-1"` |
| `KEY-08` | WCAG 2.1 Color Contrast | Explicit CSS or inline foreground/background pairs falling below `4.5:1` (`3.0:1` large text) |

## Commands and options

| Command | Purpose |
| --- | --- |
| `keywar walk TARGET` | Trace deterministic sequential Tab order and skip-link reachability |
| `keywar trap TARGET` | Detect mouse-only clickable traps, positive `tabindex`, and broken modals |
| `keywar labels TARGET` | Audit accessible names, `<label for>`, `aria-hidden` focus conflicts, focus rings, and contrast |
| `keywar audit TARGET` | Run the full 8-rule keyboard and accessibility suite |
| `keywar flows TARGET --flow FILE` | Execute a `Tab`, `Shift+Tab`, `Enter`, and `Escape` keyboard journey |
| `keywar fix TARGET` | Forge minimal semantic HTML/JSX/CSS repairs and replay Tab walk to verify (`--dry-run` safe) |
| `keywar verify TARGET` | Re-audit target and fail (`--fail-on-trap`) if any trap or failure remains |
| `keywar demo` | Run the offline trapped-checkout demo and repair preview |
| `keywar install-host HOST --workspace DIR` | Copy the portable `/keywar` skill into `claude`, `antigravity`, `codex`, or `cursor` |
| `keywar doctor` | Check Python runtime, optional Playwright/axe-core/Edge adapters, and fixtures |

Supported options: `--url`, `--flow`, `--allow-remote`, `--fail-on-trap`, `--in-place`, `--config`, `--output`, `--format {terminal,json,markdown,html}`, `--verbose`, `--quiet`, `--dry-run`, `--help`, `--version`.

## Testing

Run the standard-library test suite from the repository root:

```shell
python -m unittest discover -s tests -v
```

## Status

Version 0.1.0 is verified with `unittest` on Python 3.11 in the `smk` Conda environment, covering the zero-dependency standard-library core, HTML/TSX fixture parsing, modal-containment distinction, repair verification replay, and localhost safety gate. A GitHub Actions CI matrix for Python 3.10, 3.11, and 3.12 lives in `.github/workflows/ci.yml`.

## License

MIT. Copyright (c) 2026 Himanshu Tripathi.
