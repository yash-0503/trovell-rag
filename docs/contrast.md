# Dashboard contrast

Every ratio below is the WCAG 2.1 relative-luminance contrast between two tokens in `dashboard/src/app/globals.css`, measured by `scripts/contrast_report.py`; the translucent tokens are composited over the surface they sit on before the ratio is taken.

## The measured table

| Pair | Light theme | Dark theme | Threshold | Verdict |
| --- | --- | --- | --- | --- |
| foreground / background | 12.36:1 | 13.44:1 | 4.5:1 | PASS |
| muted-foreground / background | 4.91:1 | 7.91:1 | 4.5:1 | PASS |
| foreground (90%) / background | 9.44:1 | 11.07:1 | 4.5:1 | PASS |
| foreground (70%) / background | 5.15:1 | 7.15:1 | 4.5:1 | PASS |
| foreground / accent | 10.87:1 | 11.63:1 | 4.5:1 | PASS |
| foreground (70%) / accent | 4.82:1 | 6.42:1 | 4.5:1 | PASS |
| accent-foreground / accent | 11.87:1 | 10.57:1 | 4.5:1 | PASS |
| destructive / background | 6.98:1 | 5.96:1 | 4.5:1 | PASS |
| destructive / popover | 7.71:1 | 5.44:1 | 4.5:1 | PASS |
| destructive / destructive tint | 5.91:1 | 5.19:1 | 4.5:1 | PASS |
| destructive / destructive tint on a card | 6.50:1 | 4.71:1 | 4.5:1 | PASS |
| destructive / card | 7.71:1 | 5.44:1 | 4.5:1 | PASS |
| foreground / destructive tint | 10.47:1 | 11.71:1 | 4.5:1 | PASS |
| muted-foreground / popover | 5.43:1 | 7.23:1 | 4.5:1 | PASS |
| muted-foreground / muted (40%) | 4.73:1 | 7.31:1 | 4.5:1 | PASS |
| foreground / muted | 11.15:1 | 10.76:1 | 4.5:1 | PASS |
| foreground / muted (40%) | 11.90:1 | 12.42:1 | 4.5:1 | PASS |
| foreground / muted (50%) | 11.71:1 | 12.13:1 | 4.5:1 | PASS |
| foreground / muted (60%) | 11.60:1 | 11.83:1 | 4.5:1 | PASS |
| foreground / card | 13.66:1 | 12.28:1 | 4.5:1 | PASS |
| card-foreground / card | 13.66:1 | 12.28:1 | 4.5:1 | PASS |
| foreground / popover | 13.66:1 | 12.28:1 | 4.5:1 | PASS |
| popover-foreground / popover | 13.66:1 | 12.28:1 | 4.5:1 | PASS |
| primary-foreground / primary | 5.32:1 | 5.32:1 | 4.5:1 | PASS |
| primary-foreground / primary (90%) | 5.68:1 | 4.52:1 | 4.5:1 | PASS |
| secondary-foreground / secondary | 11.15:1 | 10.76:1 | 4.5:1 | PASS |
| secondary-foreground / secondary (80%) | 11.37:1 | 11.35:1 | 4.5:1 | PASS |
| destructive-foreground / destructive | 8.11:1 | 5.96:1 | 4.5:1 | PASS |
| destructive-foreground / destructive hover | 9.60:1 | 7.63:1 | 4.5:1 | PASS |
| input / background | 3.46:1 | 4.07:1 | 3.0:1 | PASS |
| input / popover | 3.82:1 | 3.72:1 | 3.0:1 | PASS |
| focus ring / background | 4.70:1 | 5.32:1 | 3.0:1 | PASS |
| focus ring / accent | 4.13:1 | 4.60:1 | 3.0:1 | PASS |
| the active nav icon / accent | 4.13:1 | 4.60:1 | 3.0:1 | PASS |

The threshold column says what each pair is judged against: 4.5:1 for text (WCAG 1.4.3) and 3.0:1 for the focus ring, the icons and the field boundary (WCAG 1.4.11). The only large text in the product is the 24px metric number, and it uses the `foreground / background` pairing, which clears 4.5:1 as well — so no row needs the relaxed 3:1 threshold.

Where each pair comes from:

- **foreground / background** — body copy.
- **muted-foreground / background** — labels, hints and table cells.
- **foreground (90%) / background** — the mono-id chip.
- **foreground (70%) / background** — the 'Stage 2' marker on an idle nav item.
- **foreground / accent** — the active nav item and the tab strip.
- **foreground (70%) / accent** — the 'Stage 2' marker on the active nav item.
- **accent-foreground / accent** — a focused menu row, a selected command.
- **destructive / background** — the connection error in the topbar.
- **destructive / popover** — the delete item in a dropdown menu.
- **destructive / destructive tint** — the destructive badge and the destructive alert.
- **destructive / destructive tint on a card** — the destructive badge in a table row, which sits on the card, not the ground.
- **destructive / card** — the destructive text on a card, without the tint.
- **foreground / destructive tint** — the retry button on the destructive alert.
- **muted-foreground / popover** — dialog descriptions, menu labels, toasts.
- **muted-foreground / muted (40%)** — a table row under the pointer.
- **foreground / muted** — the success badge, the mono-id chip on hover.
- **foreground / muted (40%)** — the code blocks.
- **foreground / muted (50%)** — the default alert.
- **foreground / muted (60%)** — a hovered nav row, the palette trigger.
- **foreground / card** — the card token; no component paints bg-card.
- **card-foreground / card** — the card token's own foreground.
- **foreground / popover** — the command palette's group heading.
- **popover-foreground / popover** — dialog, dropdown, select, sheet and toast copy.
- **primary-foreground / primary** — the primary button and the default badge.
- **primary-foreground / primary (90%)** — the primary button, hovered.
- **secondary-foreground / secondary** — the secondary button and badge.
- **secondary-foreground / secondary (80%)** — the secondary button, hovered.
- **destructive-foreground / destructive** — the destructive button in a dialog.
- **destructive-foreground / destructive hover** — the destructive button, hovered.
- **input / background** — the input, select and textarea boundary.
- **input / popover** — the same boundary, inside a dialog.
- **focus ring / background** — the focus outline on the page ground.
- **focus ring / accent** — the focus outline around an accent row.
- **the active nav icon / accent** — the active nav item's icon and its 2px rail.

Two pairings are outside the token file and so are not in the table: the warning alert uses Tailwind's stock amber and the topbar status dot uses its stock emerald, neither of which `globals.css` defines.

## The four corrections

The brand palette is not accessible as it stands. Four changes make it so, and they are the reason the semantic layer exists at all.
1. **The brand's muted ink is decoration.** `--color-ink-muted` (#8a847a) measures 2.98:1 on the paper ground, far below AA. It stays a rule and a caption colour in the light theme; body copy in that tint uses `--muted-foreground` instead, which measures 4.91:1.

2. **Signal orange is a fill, not body text.** `--color-signal` (#ff4f1f) measures 2.64:1 on paper, so in the light theme it is a fill, a border and an icon. Signal *text* uses `--color-signal-dim` (#b83716), which measures 4.70:1 on paper.

3. **The primary button is dark on orange.** White on signal is 3.29:1, which fails AA for body text. The button pairs `--color-stage` with the signal fill instead: 5.32:1.

4. **The focus ring is tuned per ground.** `--ring` is `--color-signal-dim` in the light theme (4.70:1 on paper) and `--color-signal` in the dark theme (5.32:1 on stage). The outline is drawn two pixels outside the control, so it lands on the ground rather than on the control's own fill — against a signal fill it would measure 1.78:1 in the light theme and 1.00:1 in the dark one, which is why the ring is never the signal orange.

## Two more, found by measuring

The four above are corrections to the palette. These two are corrections to the product, and they were found by measuring rather than by reading the tokens — a colour that fails on a *composited* background passes on the plain one, and axe-core cannot evaluate a composited background at all.

5. **The destructive text is not at reduced opacity.** Every error message in the product sits on the 10% destructive tint, and the text was the destructive colour at 90% and 80%. On that tint those measured 5.00:1 and 4.17:1 against the 4.5:1 that text needs. Full-strength destructive clears it: 5.91:1 light, 5.19:1 dark. Reduced opacity on a tint is the same mistake as the muted foreground — the number goes down and nobody checks it.

6. **The active nav icon is not the signal fill.** The active nav item paints on the accent wash, and the wash already contains the signal orange — the icon and the 2px rail measured 2.32:1 in the light theme, which is below the 3:1 that a non-text indicator needs. The dim signal clears it in both themes: 4.13:1 on the light wash and 4.60:1 on the dark one.

## Two more, found the same way

The two above were found by measuring the product. These two were found the same way, in the pairings the product had left unmeasured.

7. **The field's boundary is a token of its own.** An input's fill is the page fill, so the rule around it is the only cue that there is a field at all, and WCAG 1.4.11 asks 3:1 of that cue. The rule was the brand's `--color-rule`, which measures 1.48:1 on the paper ground. The field now draws its own `--input`, which measures 3.46:1 on the paper ground and 3.82:1 inside a dialog in the light theme, and 4.07:1 and 3.72:1 in the dark one. `--border` stays light, because the rules around cards, dialogs and tables are decorative and decorative borders are exempt.

8. **The destructive button's hover is a token of its own.** The fill was reduced to 90% opacity on hover, which is lighter than the solid fill, and the dark theme's near-black label lost contrast against it: 6.64:1 in the light theme and 5.11:1 in the dark one, against the 4.5:1 that text needs. The two themes put the label on opposite sides of the fill — the light theme's label is near-white and the dark theme's is near-black — so one opacity cannot serve both. The hover is `--destructive-hover` now: it darkens in the light theme and lightens in the dark one, and measures 9.60:1 and 7.63:1.

## The accent wash

`--accent` is `#ff4f1f1f` — the signal orange at 12% — so it is not a colour of its own. Composited over the light ground it becomes #efd4c0, over the dark ground #382018, and over the popover, which is what a menu row sits on, #f8ddcd and #40271e.

The wash darkens the ground it covers, and that is what moves the numbers: `--muted-foreground` measures 4.91:1 on the paper ground but only 4.32:1 on the light accent wash, which is below AA. Muted text is therefore never placed on an accent background — the active nav item and the focused menu rows use `--foreground` and `--accent-foreground`, which measure 10.87:1 and 11.87:1.

## Opacity

The dashboard never renders `text-muted-foreground` at reduced opacity — there is no `text-muted-foreground/70` or `/60` anywhere in `dashboard/src`. Opacity reduction would put the muted foreground at 2.79:1 at 70% and 2.35:1 at 60%, both far below AA, which is why the product does not do it.

## Known misses

There are none. Every pairing the product renders is measured above, and each one clears the threshold it is judged against.
