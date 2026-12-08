# Worked Example — Liberating the Trapped Checkout

This walkthrough uses the bundled fixtures in `examples/trapped-checkout/`.

## 1. Audit the Broken Checkout

```shell
keywar audit examples/trapped-checkout/checkout_broken.html --flow examples/trapped-checkout/flow.json --verbose
```

Observed findings on `checkout_broken.html` (`0/100`, `FAIL — Dungeon Trap`):

- `KEY-01` (`FAIL`): `<div class="pay-btn" onclick="openConfirmModal()">Complete Purchase</div>` and `<div class="close-x" onclick="closeModal()">Close</div>` are invisible to the `Tab` key.
- `KEY-02` (`FAIL`): `input#email` sets `tabindex="3"`, jumping ahead of navigation links.
- `KEY-03` (`FAIL`): `div#confirm-modal` sets `role="dialog" aria-modal="true"` without an `Escape` listener or focus restoration.
- `KEY-04` (`FAIL`): `input#email` relies solely on `placeholder="Email for receipt"` and `button.help-icon` has no text or `aria-label`.
- `KEY-05` (`FAIL`): `*:focus { outline: none; }` erases focus rings across the page.
- `KEY-06` (`WARNING`): Missing early skip link (`<a href="#main-content">`).
- `KEY-08` (`FAIL`): `.low-contrast-note` uses `#cbd5e1` on `#ffffff` (`1.48:1`, below `4.5:1`).
- `FLOW-01` (`FAIL`): Step 4 (`Complete Purchase`) is unreachable via `Tab`.

## 2. Preview Minimal Semantic Repairs (`--dry-run`)

```shell
keywar fix examples/trapped-checkout/checkout_broken.html --flow examples/trapped-checkout/flow.json --dry-run --verbose
```

`repair_kit.py` applies targeted semantic patches without altering layout structure:

1. Converts both clickable `<div>` controls to `<button type="button">`.
2. Normalizes `tabindex="3"` to `tabindex="0"`.
3. Adds `<label for="email">Email for receipt</label>` and `aria-label="Checkout help"`.
4. Replaces `*:focus { outline: none; }` with `:focus-visible { outline: 3px solid #1d4ed8; outline-offset: 2px; }`.
5. Prepends `<a class="skip-link" href="#main-content">Skip to main content</a>`.
6. Darkens `#cbd5e1` to `#334155` (`10.88:1` on `#ffffff`).
7. Wires an `Escape` keydown listener and `previousFocus.focus()` restoration on `#confirm-modal`.

Replaying the exact same `flow.json` journey lifts the score from **0/100 (`FAIL`)** to **100/100 (`PASS — Mouse-Free Champion`)**.

## 3. Generate the HTML Focus Quest Map

```shell
keywar audit examples/trapped-checkout/checkout_repaired.html --flow examples/trapped-checkout/flow.json --format html --output quest-map.html
```

Open `quest-map.html` offline in any browser to inspect the numbered SVG Tab-order trace diagram, check matrix, and journey replay.
