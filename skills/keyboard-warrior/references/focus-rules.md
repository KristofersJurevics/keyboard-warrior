# Keyboard Warrior Rules (`KEY-01` through `KEY-08`)

Every check reports one of five honest states: `PASS`, `FAIL`, `WARNING`, `NOT_RUN`, or `UNKNOWN`.

| Rule ID | Check Name | What Passes | What Fails or Warns |
| --- | --- | --- | --- |
| `KEY-01` | `mouse_only_traps` | Click handlers live on native `<button>`, `<a>`, `<input>`, or elements with interactive `role`, `tabindex >= 0`, and keyboard handler (`onkeydown`/`onkeypress`/`onkeyup`). | `FAIL`: Clickable `<div>`, `<span>`, `<li>`, `<img>`, or `<svg>` lacks keyboard reachability or activation. |
| `KEY-02` | `tabindex_order` | Interactive controls use natural DOM order or `tabindex="0"` / `tabindex="-1"`. | `FAIL`: Positive `tabindex > 0` scrambles sequential Tab order. |
| `KEY-03` | `modal_containment` | When modals exist (`role="dialog"`, `aria-modal="true"`, `<dialog>`), they provide **all three**: `Escape` dismissal, a keyboard-focusable close button, and focus restoration to the opener. Intentional Tab cycling inside a compliant modal **PASSES**. | `FAIL`: A modal traps Tab focus without `Escape` dismissal, a keyboard close button, or focus restoration. `NOT_RUN` when no modal exists. |
| `KEY-04` | `accessible_names` | Every visible `<button>`, `<a>`, `<input>`, `<select>`, `<textarea>`, and `[role="button"]` has an accessible name from text, `<label for>`, wrapping `<label>`, `aria-label`, or `aria-labelledby`. | `FAIL`: Empty icon button, unlabeled input, or placeholder-only input without a real `<label>` or `aria-label`. |
| `KEY-05` | `focus_visible` | `:focus` / `:focus-visible` keeps a visible focus indicator (`outline`, `box-shadow`, or `border`). | `FAIL`: `outline: none` or `outline: 0` without a visible replacement indicator. |
| `KEY-06` | `skip_link` | Multi-control pages (`>= 5` non-modal Tab stops or `<nav>`) include an early `#id` skip link in the first 3 Tab stops. | `WARNING`: Missing skip link on multi-section pages. `NOT_RUN` on small isolated components. |
| `KEY-07` | `aria_hidden_focus` | Elements inside `aria-hidden="true"` are non-focusable (`inert`, `disabled`, or `tabindex="-1"`). | `FAIL`: A keyboard-focusable control resides inside `aria-hidden="true"`, creating ghost Tab stops. |
| `KEY-08` | `color_contrast` | Explicit foreground + background CSS/inline color pairs meet WCAG 2.1 contrast (`>= 4.5:1` normal text, `>= 3.0:1` large text `>= 24px`). | `FAIL`: Contrast falls below WCAG threshold. `NOT_RUN` if no explicit color + background pair is declared. |

## Intentional Modal Containment vs. Broken Trap

WAI-ARIA Authoring Practices require an open modal dialog to keep Tab/Shift+Tab inside the dialog so keyboard users do not accidentally wander into dimmed background controls. `keywar` explicitly separates the two cases:

- **Valid intentional modal (`PASS`)**: `role="dialog"` + `aria-modal="true"` (or native `<dialog>`) **with** `Escape` key handler + keyboard-focusable Close/Cancel button + focus return to trigger element (`previousFocus.focus()` / `triggerRef`).
- **Broken modal trap (`FAIL`)**: Missing any of `Escape` handling, keyboard close control, or focus restoration.
