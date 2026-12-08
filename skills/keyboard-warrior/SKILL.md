---
name: keywar
description: "Audit HTML, JSX/TSX, Vue templates, and localhost apps for keyboard-only accessibility and focus traps. Traces deterministic Tab order, detects mouse-only clickable divs, positive tabindex hijacks, broken modals (without flagging valid intentional WAI-ARIA modal containment), missing accessible names, CSS outline suppression, and low color contrast, then generates verified semantic repairs and an offline HTML Focus Quest Map. Use when running /keywar or checking keyboard navigation."
---

# Keyboard Warrior (`/keywar`)

*Your app should work without a mouse.*

Keyboard Warrior (`keywar` / `/keywar`) sends a chivalrous Tab-key knight through your HTML, JSX/TSX, Vue, or localhost pages to hunt mouse-only traps, broken modals, invisible focus rings, and unlabeled controls — then forges minimal semantic repairs and replays the Tab walk to prove the fix works.

## Short Command and Host Syntax

- **Terminal CLI**: `keywar --help` (or `python <skill-dir>/scripts/keywar.py --help`)
- **Antigravity**: `/keywar`
- **Claude**: `/keyboard-warrior:keywar`
- **ChatGPT / Codex**: Mention `Keyboard Warrior` or `$keywar` with the target file or localhost URL

## Four-Stage Keyboard Quest Workflow

### 1. Walk and Audit the Accessibility Tree (`walk`, `trap`, `labels`, `audit`)
Trace deterministic Tab order and check all eight keyboard/ARIA invariants (`KEY-01` through `KEY-08`):

```shell
python <skill-dir>/scripts/keywar.py audit <target-file> --verbose
python <skill-dir>/scripts/keywar.py audit <target-file> --format html --output quest-map.html
```

Consult `references/focus-rules.md` for rule definitions and how `KEY-03` distinguishes legitimate WAI-ARIA modal focus containment from broken keyboard traps.

### 2. Replay a Keyboard Journey (`flows`)
Simulate or run `Tab`, `Shift+Tab`, `Enter`, and `Escape` against a `flow.json` script using synthetic dummy inputs:

```shell
python <skill-dir>/scripts/keywar.py flows <target-file> --flow flow.json --verbose
python <skill-dir>/scripts/keywar.py flows --url http://127.0.0.1:3000 --flow flow.json
```

Remote HTTP/HTTPS URLs are blocked by the localhost-only safety guard unless `--allow-remote` is explicitly passed.

### 3. Forge Minimal Semantic Repairs (`fix`)
Convert mouse-only clickable `<div>`/`<span>` traps into `<button type="button">`, wire `<label for>` and `aria-label`, restore `:focus-visible` outlines, add `Escape` + focus return to broken modals, and replay the identical Tab walk to verify the score improvement:

```shell
python <skill-dir>/scripts/keywar.py fix <target-file> --flow flow.json --dry-run --verbose
python <skill-dir>/scripts/keywar.py fix <target-file> --flow flow.json --in-place
```

### 4. Gate CI with `verify`
Enforce zero traps in continuous integration with `--fail-on-trap`:

```shell
python <skill-dir>/scripts/keywar.py verify <target-file> --flow flow.json --fail-on-trap
```

Automated DOM, ARIA, and contrast checks catch structural keyboard barriers, but do not prove full WCAG 2.2 AA/AAA conformance — always complement with manual screen-reader and keyboard testing. Consult `references/worked-example.md` for a full before-and-after walkthrough.

## Offline Demo

Run the bundled trapped-checkout battle demo anytime with zero setup:

```shell
python <skill-dir>/scripts/keywar.py demo --verbose
```
