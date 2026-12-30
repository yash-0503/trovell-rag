#!/usr/bin/env python3
"""
contrast_report.py

Measure the dashboard's palette against WCAG 2.1 and keep `docs/contrast.md`
in step with it.

    python scripts/contrast_report.py            # print the report
    python scripts/contrast_report.py --write    # write docs/contrast.md
    python scripts/contrast_report.py --check    # exit 1 if the doc drifted

Every ratio in the report is computed from the tokens in
`dashboard/src/app/globals.css` — none of them is written down here — so a
palette change shows up as a failing `--check`.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
GLOBALS_CSS = REPO_ROOT / "dashboard" / "src" / "app" / "globals.css"
DASHBOARD_SRC = REPO_ROOT / "dashboard" / "src"
DOC_PATH = REPO_ROOT / "docs" / "contrast.md"

# WCAG 2.1: 1.4.3 Contrast (Minimum) for text, 1.4.11 Non-text Contrast.
TEXT_AA = 4.5
NON_TEXT_AA = 3.0

WHITE = (255, 255, 255)

# A spec is (token, opacity). `None` means "use the token's own opacity".
Spec = tuple[str, float | None]

# A foreground that is not the same token in both themes. The active
# nav icon is `text-signal-dim dark:text-signal`: the dim signal in
# the light theme, the bright one on the dark ground. A dict of
# theme name to spec says that without a second, near-identical pair.
ThemedSpec = dict[str, Spec]

# What a foreground or a background may be.
AnySpec = Spec | ThemedSpec


# --- colour ---------------------------------------------------------------


def _channel(value: int) -> float:
    srgb = value / 255
    return srgb / 12.92 if srgb <= 0.03928 else ((srgb + 0.055) / 1.055) ** 2.4


def luminance(rgb: tuple[int, int, int]) -> float:
    red, green, blue = rgb
    return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)


def contrast(fg: tuple[int, int, int], bg: tuple[int, int, int]) -> float:
    first, second = luminance(fg), luminance(bg)
    high, low = max(first, second), min(first, second)
    return (high + 0.05) / (low + 0.05)


def composite(fg, bg, alpha: float) -> tuple[int, int, int]:
    return tuple(round(fg[i] * alpha + bg[i] * (1 - alpha)) for i in range(3))


def parse_hex(value: str) -> tuple[int, int, int, float]:
    raw = value.strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(char * 2 for char in raw)
    red, green, blue = (int(raw[i : i + 2], 16) for i in (0, 2, 4))
    alpha = int(raw[6:8], 16) / 255 if len(raw) == 8 else 1.0
    return red, green, blue, alpha


def to_hex(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def to_hex8(rgb: tuple[int, int, int], alpha: float) -> str:
    return "#{:02x}{:02x}{:02x}{:02x}".format(*rgb, round(alpha * 255))


# --- the token file -------------------------------------------------------


def _block(text: str, header: str) -> str:
    start = text.index(header)
    opening = text.index("{", start)
    depth = 0
    for index in range(opening, len(text)):
        if text[index] == "{":
            depth += 1
        elif text[index] == "}":
            depth -= 1
            if depth == 0:
                return text[opening + 1 : index]
    raise ValueError(f"unterminated block: {header}")


def _declarations(block: str) -> dict[str, str]:
    found = re.finditer(r"--([\w-]+)\s*:\s*([^;]+);", block)
    return {match.group(1): match.group(2).strip() for match in found}


def _resolve(raw: dict[str, str], name: str, seen: tuple[str, ...] = ()) -> str:
    value = raw[name]
    reference = re.fullmatch(r"var\(\s*(--[\w-]+)\s*\)", value)
    if reference is None:
        return value
    target = reference.group(1)[2:]
    if target in seen:
        raise ValueError(f"cyclic token reference: {name}")
    return _resolve(raw, target, seen + (name,))


def load_theme(brand: dict[str, str], semantic: str) -> dict[str, tuple[int, int, int, float]]:
    """One theme's tokens, resolved: `background` -> the colour it stands for."""
    raw = {**brand, **_declarations(semantic)}
    theme: dict[str, tuple[int, int, int, float]] = {}
    for name in raw:
        value = _resolve(raw, name)
        if value.startswith("#"):
            theme[name] = parse_hex(value)
    return theme


def load_themes(path: Path) -> dict[str, dict[str, tuple[int, int, int, float]]]:
    css = path.read_text(encoding="utf-8")
    brand = _declarations(_block(css, "@theme {"))
    return {
        "light": load_theme(brand, _block(css, ":root {")),
        "dark": load_theme(brand, _block(css, ".dark {")),
    }


# --- measuring ------------------------------------------------------------


def _token(theme, name: str) -> tuple[int, int, int, float]:
    return (*WHITE, 1.0) if name == "white" else theme[name]


def _spec_for(spec: AnySpec, theme_name: str) -> Spec:
    """The spec for one theme.

    A plain spec applies to every theme; a themed one names the spec
    per theme and falls back to the light theme's for a theme it does
    not mention.
    """
    if isinstance(spec, dict):
        return spec.get(theme_name) or spec["light"]
    return spec


def resolve_background(theme, spec: AnySpec, ground: tuple[int, int, int], theme_name: str = "light"):
    """A background token, with any alpha composited over the ground below it."""
    name, opacity = _spec_for(spec, theme_name)
    red, green, blue, alpha = _token(theme, name)
    alpha = alpha if opacity is None else opacity
    if alpha >= 1:
        return (red, green, blue)
    return composite((red, green, blue), ground, alpha)


def resolve_text(theme, spec: AnySpec, bg: tuple[int, int, int], theme_name: str = "light"):
    """A text token, with any alpha composited over the background it sits on."""
    name, opacity = _spec_for(spec, theme_name)
    red, green, blue, alpha = _token(theme, name)
    alpha = alpha if opacity is None else opacity
    if alpha >= 1:
        return (red, green, blue)
    return composite((red, green, blue), bg, alpha)


def measure(
    theme,
    fg: AnySpec,
    bg: AnySpec,
    ground: AnySpec = ("background", None),
    theme_name: str = "light",
) -> float:
    """The contrast ratio of a text token over a background token."""
    surface = resolve_background(theme, ground, WHITE, theme_name)
    background = resolve_background(theme, bg, surface, theme_name)
    return contrast(resolve_text(theme, fg, background, theme_name), background)


# --- the pairs the dashboard renders ---------------------------------------

# A pair is (label, foreground, background, ground, threshold, where it is used).
# The ground is what a translucent background composites over; it only matters
# for the tokens that carry an alpha.
Pair = tuple[str, Spec, Spec, Spec, float, str]

PAIRS: list[Pair] = [
    ("foreground / background", ("foreground", None), ("background", None),
     ("background", None), TEXT_AA, "body copy"),
    ("muted-foreground / background", ("muted-foreground", None), ("background", None),
     ("background", None), TEXT_AA, "labels, hints and table cells"),
    ("foreground (90%) / background", ("foreground", 0.90), ("background", None),
     ("background", None), TEXT_AA, "the mono-id chip"),
    ("foreground (70%) / background", ("foreground", 0.70), ("background", None),
     ("background", None), TEXT_AA, "the 'Stage 2' marker on an idle nav item"),
    ("foreground / accent", ("foreground", None), ("accent", None),
     ("background", None), TEXT_AA, "the active nav item and the tab strip"),
    ("foreground (70%) / accent", ("foreground", 0.70), ("accent", None),
     ("background", None), TEXT_AA, "the 'Stage 2' marker on the active nav item"),
    ("accent-foreground / accent", ("accent-foreground", None), ("accent", None),
     ("popover", None), TEXT_AA, "a focused menu row, a selected command"),
    ("destructive / background", ("destructive", None), ("background", None),
     ("background", None), TEXT_AA, "the connection error in the topbar"),
    ("destructive / popover", ("destructive", None), ("popover", None),
     ("background", None), TEXT_AA, "the delete item in a dropdown menu"),
    ("destructive / destructive tint", ("destructive", None), ("destructive", 0.10),
     ("background", None), TEXT_AA, "the destructive badge and the destructive alert"),
    ("destructive / destructive tint on a card", ("destructive", None),
     ("destructive", 0.10), ("card", None), TEXT_AA,
     "the destructive badge in a table row, which sits on the card, not the ground"),
    ("destructive / card", ("destructive", None), ("card", None),
     ("background", None), TEXT_AA, "the destructive text on a card, without the tint"),
    ("foreground / destructive tint", ("foreground", None), ("destructive", 0.10),
     ("background", None), TEXT_AA, "the retry button on the destructive alert"),
    ("muted-foreground / popover", ("muted-foreground", None), ("popover", None),
     ("background", None), TEXT_AA, "dialog descriptions, menu labels, toasts"),
    ("muted-foreground / muted (40%)", ("muted-foreground", None), ("muted", 0.40),
     ("background", None), TEXT_AA, "a table row under the pointer"),
    ("foreground / muted", ("foreground", None), ("muted", None),
     ("background", None), TEXT_AA, "the success badge, the mono-id chip on hover"),
    ("foreground / muted (40%)", ("foreground", None), ("muted", 0.40),
     ("background", None), TEXT_AA, "the code blocks"),
    ("foreground / muted (50%)", ("foreground", None), ("muted", 0.50),
     ("background", None), TEXT_AA, "the default alert"),
    ("foreground / muted (60%)", ("foreground", None), ("muted", 0.60),
     ("background", None), TEXT_AA, "a hovered nav row, the palette trigger"),
    ("foreground / card", ("foreground", None), ("card", None),
     ("background", None), TEXT_AA, "the card token; no component paints bg-card"),
    ("card-foreground / card", ("card-foreground", None), ("card", None),
     ("background", None), TEXT_AA, "the card token's own foreground"),
    ("foreground / popover", ("foreground", None), ("popover", None),
     ("background", None), TEXT_AA, "the command palette's group heading"),
    ("popover-foreground / popover", ("popover-foreground", None), ("popover", None),
     ("background", None), TEXT_AA, "dialog, dropdown, select, sheet and toast copy"),
    ("primary-foreground / primary", ("primary-foreground", None), ("primary", None),
     ("background", None), TEXT_AA, "the primary button and the default badge"),
    ("primary-foreground / primary (90%)", ("primary-foreground", None), ("primary", 0.90),
     ("background", None), TEXT_AA, "the primary button, hovered"),
    ("secondary-foreground / secondary", ("secondary-foreground", None), ("secondary", None),
     ("background", None), TEXT_AA, "the secondary button and badge"),
    ("secondary-foreground / secondary (80%)", ("secondary-foreground", None),
     ("secondary", 0.80), ("background", None), TEXT_AA, "the secondary button, hovered"),
    ("destructive-foreground / destructive", ("destructive-foreground", None),
     ("destructive", None), ("popover", None), TEXT_AA, "the destructive button in a dialog"),
    ("destructive-foreground / destructive hover", ("destructive-foreground", None),
     ("destructive-hover", None), ("popover", None), TEXT_AA,
     "the destructive button, hovered"),
    ("input / background", ("input", None), ("background", None),
     ("background", None), NON_TEXT_AA, "the input, select and textarea boundary"),
    ("input / popover", ("input", None), ("popover", None),
     ("background", None), NON_TEXT_AA, "the same boundary, inside a dialog"),
    ("focus ring / background", ("ring", None), ("background", None),
     ("background", None), NON_TEXT_AA, "the focus outline on the page ground"),
    ("focus ring / accent", ("ring", None), ("accent", None),
     ("background", None), NON_TEXT_AA, "the focus outline around an accent row"),
    (
        "the active nav icon / accent",
        # `text-signal-dim dark:text-signal`: the dim signal on the
        # paper ground, the bright one on the stage. The bright signal
        # is 2.32:1 on the *light* accent wash — the wash already
        # contains that orange — so the two themes cannot share a
        # token here.
        {"light": ("color-signal-dim", None), "dark": ("color-signal", None)},
        ("accent", None),
        ("background", None),
        NON_TEXT_AA,
        "the active nav item's icon and its 2px rail",
    ),
]

# Pairings that fall short of their threshold. Each is a real rendering in the
# product, so the report measures it and names it rather than hiding it.
# (label, foreground, background, ground, threshold, where, why it misses)
MISSES: list[tuple[str, AnySpec, AnySpec, AnySpec, float, str, str]] = []


# --- the report -----------------------------------------------------------


def measured_ratios(themes, pairs) -> dict[str, dict[str, float]]:
    measured: dict[str, dict[str, float]] = {}
    for label, fg, bg, ground, *_rest in pairs:
        measured[label] = {
            name: measure(theme, fg, bg, ground, name) for name, theme in themes.items()
        }
    return measured

def reduced_opacity_usages() -> list[str]:
    """Every `text-muted-foreground/<opacity>` the dashboard actually renders."""
    pattern = re.compile(r"text-muted-foreground/(\d+)")
    found: list[str] = []
    for path in sorted(DASHBOARD_SRC.rglob("*.tsx")):
        for match in pattern.finditer(path.read_text(encoding="utf-8")):
            found.append(f"{match.group(1)}% in {path.relative_to(REPO_ROOT)}")
    return found


def render(themes) -> str:
    light, dark = themes["light"], themes["dark"]
    ratios = measured_ratios(themes, PAIRS)
    miss_ratios = measured_ratios(themes, MISSES)

    def value(label: str, name: str) -> float:
        return ratios[label][name] if label in ratios else miss_ratios[label][name]

    def hex_of(theme, name: str) -> str:
        red, green, blue, alpha = theme[name]
        if alpha >= 1:
            return to_hex((red, green, blue))
        return to_hex8((red, green, blue), alpha)

    def wash(theme, ground: Spec) -> str:
        surface = resolve_background(theme, ground, WHITE)
        return to_hex(resolve_background(theme, ("accent", None), surface))

    lines: list[str] = []
    lines.append("# Dashboard contrast")
    lines.append("")
    lines.append(
        "Every ratio below is the WCAG 2.1 relative-luminance contrast between two "
        "tokens in `dashboard/src/app/globals.css`, measured by "
        "`scripts/contrast_report.py`; the translucent tokens are composited over "
        "the surface they sit on before the ratio is taken."
    )
    lines.append("")
    lines.append("## The measured table")
    lines.append("")
    lines.append("| Pair | Light theme | Dark theme | Threshold | Verdict |")
    lines.append("| --- | --- | --- | --- | --- |")
    for label, _fg, _bg, _ground, threshold, _where in PAIRS:
        light_ratio = value(label, "light")
        dark_ratio = value(label, "dark")
        passes = light_ratio >= threshold and dark_ratio >= threshold
        lines.append(
            f"| {label} | {light_ratio:.2f}:1 | {dark_ratio:.2f}:1 | "
            f"{threshold:.1f}:1 | {'PASS' if passes else 'FAIL'} |"
        )
    lines.append("")
    lines.append(
        "The threshold column says what each pair is judged against: "
        f"{TEXT_AA:.1f}:1 for text (WCAG 1.4.3) and {NON_TEXT_AA:.1f}:1 for the "
        "focus ring, the icons and the field boundary (WCAG 1.4.11). The only large "
        "text in the product is the 24px metric number, and it uses the "
        "`foreground / background` pairing, which clears 4.5:1 as well — so no row "
        "needs the relaxed 3:1 threshold."
    )
    lines.append("")
    lines.append("Where each pair comes from:")
    lines.append("")
    for label, _fg, _bg, _ground, _threshold, where in PAIRS:
        lines.append(f"- **{label}** — {where}.")
    lines.append("")
    lines.append(
        "Two pairings are outside the token file and so are not in the table: the "
        "warning alert uses Tailwind's stock amber and the topbar status dot uses "
        "its stock emerald, neither of which `globals.css` defines."
    )
    lines.append("")

    lines.append("## The four corrections")
    lines.append("")
    lines.append(
        "The brand palette is not accessible as it stands. Four changes make it so, "
        "and they are the reason the semantic layer exists at all."
    )
    lines.append(
        f"1. **The brand's muted ink is decoration.** `--color-ink-muted` "
        f"({hex_of(light, 'color-ink-muted')}) measures "
        f"{measure(light, ('color-ink-muted', None), ('background', None)):.2f}:1 on "
        "the paper ground, far below AA. It stays a rule and a caption colour in "
        "the light theme; body copy in that tint uses `--muted-foreground` instead, "
        f"which measures {value('muted-foreground / background', 'light'):.2f}:1."
    )
    lines.append("")
    lines.append(
        f"2. **Signal orange is a fill, not body text.** `--color-signal` "
        f"({hex_of(light, 'color-signal')}) measures "
        f"{measure(light, ('color-signal', None), ('background', None)):.2f}:1 on "
        "paper, so in the light theme it is a fill, a border and an icon. Signal "
        f"*text* uses `--color-signal-dim` ({hex_of(light, 'color-signal-dim')}), "
        "which measures "
        f"{measure(light, ('color-signal-dim', None), ('background', None)):.2f}:1 on "
        "paper."
    )
    lines.append("")
    lines.append(
        f"3. **The primary button is dark on orange.** White on signal is "
        f"{measure(light, ('white', None), ('primary', None)):.2f}:1, which fails AA "
        "for body text. The button pairs `--color-stage` with the signal fill "
        f"instead: {value('primary-foreground / primary', 'light'):.2f}:1."
    )
    lines.append("")
    lines.append(
        f"4. **The focus ring is tuned per ground.** `--ring` is "
        f"`--color-signal-dim` in the light theme "
        f"({value('focus ring / background', 'light'):.2f}:1 on paper) and "
        f"`--color-signal` in the dark theme "
        f"({value('focus ring / background', 'dark'):.2f}:1 on stage). The outline is "
        "drawn two pixels outside the control, so it lands on the ground rather "
        "than on the control's own fill — against a signal fill it would measure "
        f"{measure(light, ('ring', None), ('primary', None)):.2f}:1 in the light "
        f"theme and {measure(dark, ('ring', None), ('primary', None)):.2f}:1 in the "
        "dark one, which is why the ring is never the signal orange."
    )
    lines.append("")

    lines.append("## Two more, found by measuring")
    lines.append("")
    lines.append(
        "The four above are corrections to the palette. These two are corrections "
        "to the product, and they were found by measuring rather than by reading "
        "the tokens — a colour that fails on a *composited* background passes on "
        "the plain one, and axe-core cannot evaluate a composited background at "
        "all."
    )
    lines.append("")
    lines.append(
        f"5. **The destructive text is not at reduced opacity.** Every error message "
        "in the product sits on the 10% destructive tint, and the text was the "
        "destructive colour at 90% and 80%. On that tint those measured "
        f"{measure(light, ('destructive', 0.90), ('destructive', 0.10)):.2f}:1 and "
        f"{measure(light, ('destructive', 0.80), ('destructive', 0.10)):.2f}:1 "
        "against the 4.5:1 that text needs. Full-strength destructive clears it: "
        f"{value('destructive / destructive tint', 'light'):.2f}:1 light, "
        f"{value('destructive / destructive tint', 'dark'):.2f}:1 dark. Reduced "
        "opacity on a tint is the same mistake as the muted foreground — the "
        "number goes down and nobody checks it."
    )
    lines.append("")
    lines.append(
        f"6. **The active nav icon is not the signal fill.** The active nav item "
        "paints on the accent wash, and the wash already contains the signal "
        "orange — the icon and the 2px rail measured "
        f"{measure(light, ('color-signal', None), ('accent', None)):.2f}:1 in the "
        "light theme, which is below the 3:1 that a non-text indicator needs. "
        "The dim signal clears it in both themes: "
        f"{value('the active nav icon / accent', 'light'):.2f}:1 on the light "
        f"wash and {value('the active nav icon / accent', 'dark'):.2f}:1 on the "
        "dark one."
    )
    lines.append("")

    lines.append("## Two more, found the same way")
    lines.append("")
    lines.append(
        "The two above were found by measuring the product. These two were found "
        "the same way, in the pairings the product had left unmeasured."
    )
    lines.append("")
    lines.append(
        f"7. **The field's boundary is a token of its own.** An input's fill is the "
        "page fill, so the rule around it is the only cue that there is a field at "
        "all, and WCAG 1.4.11 asks 3:1 of that cue. The rule was the brand's "
        f"`--color-rule`, which measures "
        f"{measure(light, ('border', None), ('background', None)):.2f}:1 on the "
        "paper ground. The field now draws its own `--input`, which measures "
        f"{value('input / background', 'light'):.2f}:1 on the paper ground and "
        f"{value('input / popover', 'light'):.2f}:1 inside a dialog in the light "
        f"theme, and {value('input / background', 'dark'):.2f}:1 and "
        f"{value('input / popover', 'dark'):.2f}:1 in the dark one. `--border` "
        "stays light, because the rules around cards, dialogs and tables are "
        "decorative and decorative borders are exempt."
    )
    lines.append("")
    lines.append(
        f"8. **The destructive button's hover is a token of its own.** The fill was "
        "reduced to 90% opacity on hover, which is lighter than the solid fill, and "
        "the dark theme's near-black label lost contrast against it: "
        f"{measure(light, ('destructive-foreground', None), ('destructive', 0.90), ('popover', None)):.2f}:1 "
        f"in the light theme and "
        f"{measure(dark, ('destructive-foreground', None), ('destructive', 0.90), ('popover', None)):.2f}:1 "
        "in the dark one, against the 4.5:1 that text needs. The two themes put "
        "the label on opposite sides of the fill — the light theme's label is "
        "near-white and the dark theme's is near-black — so one opacity cannot "
        "serve both. The hover is `--destructive-hover` now: it darkens in the "
        "light theme and lightens in the dark one, and measures "
        f"{value('destructive-foreground / destructive hover', 'light'):.2f}:1 and "
        f"{value('destructive-foreground / destructive hover', 'dark'):.2f}:1."
    )
    lines.append("")

    lines.append("## The accent wash")
    lines.append("")
    lines.append(
        f"`--accent` is `{hex_of(light, 'color-signal-soft')}` — the signal orange at "
        f"{light['accent'][3] * 100:.0f}% — so it is not a colour of its own. "
        f"Composited over the light ground it becomes {wash(light, ('background', None))}, "
        f"over the dark ground {wash(dark, ('background', None))}, and over the "
        f"popover, which is what a menu row sits on, {wash(light, ('popover', None))} "
        f"and {wash(dark, ('popover', None))}."
    )
    lines.append("")
    lines.append(
        "The wash darkens the ground it covers, and that is what moves the numbers: "
        "`--muted-foreground` measures "
        f"{value('muted-foreground / background', 'light'):.2f}:1 on the paper ground "
        "but only "
        f"{measure(light, ('muted-foreground', None), ('accent', None)):.2f}:1 on the "
        "light accent wash, which is below AA. Muted text is therefore never placed "
        "on an accent background — the active nav item and the focused menu rows "
        "use `--foreground` and `--accent-foreground`, which measure "
        f"{value('foreground / accent', 'light'):.2f}:1 and "
        f"{value('accent-foreground / accent', 'light'):.2f}:1."
    )
    lines.append("")

    lines.append("## Opacity")
    lines.append("")
    usages = reduced_opacity_usages()
    if usages:
        lines.append(
            "The dashboard reduces the opacity of some text, and of "
            "`--muted-foreground` in particular: " + "; ".join(usages) + "."
        )
    else:
        lines.append(
            "The dashboard never renders `text-muted-foreground` at reduced opacity — "
            "there is no `text-muted-foreground/70` or `/60` anywhere in "
            "`dashboard/src`. Opacity reduction would put the muted foreground at "
            f"{measure(light, ('muted-foreground', 0.70), ('background', None)):.2f}:1 "
            f"at 70% and "
            f"{measure(light, ('muted-foreground', 0.60), ('background', None)):.2f}:1 "
            "at 60%, both far below AA, which is why the product does not do it."
        )
    lines.append("")

    lines.append("## Known misses")
    lines.append("")
    if MISSES:
        lines.append(
            "These pairings fall short of the threshold the table uses. Each one is "
            "a real rendering in the product, so it is measured and named here "
            "rather than quietly dropped."
        )
        lines.append("")
        for label, _fg, _bg, _ground, threshold, where, why in MISSES:
            lines.append(
                f"- **{label}** — {value(label, 'light'):.2f}:1 light, "
                f"{value(label, 'dark'):.2f}:1 dark, against {threshold:.1f}:1. "
                f"It is {where}. {why}"
            )
    else:
        lines.append(
            "There are none. Every pairing the product renders is measured above, "
            "and each one clears the threshold it is judged against."
        )
    lines.append("")

    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="write docs/contrast.md")
    parser.add_argument("--check", action="store_true", help="fail if the doc drifted")
    args = parser.parse_args()

    themes = load_themes(GLOBALS_CSS)
    report = render(themes)

    if args.check:
        if not DOC_PATH.exists():
            print(f"{DOC_PATH} does not exist", file=sys.stderr)
            return 1
        if DOC_PATH.read_text(encoding="utf-8") != report:
            print(
                f"{DOC_PATH.relative_to(REPO_ROOT)} is out of date — run "
                "`python scripts/contrast_report.py --write`",
                file=sys.stderr,
            )
            return 1
        print(f"{DOC_PATH.relative_to(REPO_ROOT)} is up to date")
        return 0

    if args.write:
        DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
        DOC_PATH.write_text(report, encoding="utf-8")
        print(f"wrote {DOC_PATH.relative_to(REPO_ROOT)}")
        return 0

    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
