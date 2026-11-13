"""The palette page (docs/palette.html): every color, what it is for, and a neutral demo of every role.

Everything on the page comes from the palette file and from the same functions `check.py` measures with.
Colors are CSS variables in three layers (color, role, blends); the page's rules read only roles and blends.
"""
from __future__ import annotations

import html
from dataclasses import dataclass
from string import Template

from . import color, readability
from .palette import ANSI_SLOTS, Palette, PaletteError

GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Backgrounds", ("bg_dim", "bg", "surface", "overlay")),
    ("Lines and icons, never text", ("inactive",)),
    ("Text", ("dim_text", "muted", "subtle", "text", "text_bright")),
    ("Accents", ("red", "orange", "yellow", "green", "cyan", "blue", "purple")),
)

# The Purpose column of the Colors table in docs/style-guide.md, without the ratio in parentheses.
PURPOSE: dict[str, str] = {
    "bg": "Primary background",
    "bg_dim": "Inactive chrome: tab bars, gutters",
    "surface": "Panels, status bars, floating windows, sidebars",
    "overlay": "Selection background, strong borders",
    "inactive": "Non-text UI only: borders, indent guides, inactive icons",
    "dim_text": "Least important readable text; also ANSI bright black",
    "muted": "Comments, secondary text",
    "subtle": "Operators, punctuation",
    "text": "Main foreground",
    "text_bright": "Emphasis only",
    "red": "Errors, deletions",
    "orange": "Focus",
    "yellow": "Keywords, warnings",
    "green": "Strings, success, additions",
    "cyan": "Types, hints",
    "blue": "Functions, info",
    "purple": "Constants, numbers",
}

# Where a newcomer sees each color, in plain words (the role names stay a second line on the page).
SEEN: dict[str, str] = {
    "bg": "The main background of the editor and the terminal",
    "bg_dim": "Tab bars, the gutter beside line numbers, and your own messages in a conversation",
    "surface": "Sidebars, status bars, floating lists and the line the cursor is on",
    "overlay": "Selected text, the selected row in a list, and strong borders",
    "inactive": "Thin borders, indent guides and icons that are switched off",
    "dim_text": "Ignored files and the least important labels",
    "muted": "Comments, line numbers and other secondary text",
    "subtle": "Operators and punctuation in code",
    "text": "Ordinary text and variable names",
    "text_bright": "Bold emphasis and the brightest white in the terminal",
    "red": "Error messages, deleted lines and failed tests",
    "orange": "Where you are: the cursor, the active tab and the focused pane",
    "yellow": "Keywords, warnings, headings and the current search match",
    "green": "Strings, added lines, passed tests and inline code",
    "cyan": "Type names, attributes and hints",
    "blue": "Function names, links, tags and information messages",
    "purple": "Numbers, constants and escape sequences",
}

FAMILIES: dict[str, str] = {
    "syntax": "code coloring",
    "ui": "the interface",
    "diag": "problems and changes",
    "term": "the terminal",
    "ansi": "the terminal's 16 colors",
}


def roles_using(pal: Palette, name: str) -> list[str]:
    """Every `contract.role` whose color is `name` in palette order, then every `ansi.slot` with that color."""
    found = [f"{contract}.{role}" for contract, roles in pal.roles.items() for role, c in roles.items() if c == name]
    return found + [f"ansi.{slot}" for slot in ANSI_SLOTS if pal.ansi[slot] == pal.colors[name]]


def contrast_on_bg(pal: Palette, name: str) -> tuple[str, str]:
    """(ratio, floor) of a color on `bg` as text; backgrounds give two empty strings."""
    if name in GROUPS[0][1]:
        return "", ""
    floors = [minimum for label, _, _, minimum in readability.PAIRS if label.startswith(f"{name} on bg")]
    floor = min(floors) if floors else None
    ratio = color.contrast(pal.colors[name], pal.colors["bg"])
    digits = 2 if floor == 3.4 else 1
    return f"{ratio:.{digits}f}", "" if floor is None else f"{floor:.1f}"


@dataclass(frozen=True)
class State:
    label: str
    bg: str
    fg: str
    note: str
    ratio: float


@dataclass(frozen=True)
class _StateSpec:
    """One tinted background: the specs `readability.PAIRS` uses, and the CSS variables that show it."""
    label: str
    bg: str
    fg: str
    note: str
    bg_var: str
    fg_var: str


def _wash(kind: str, tint: str) -> str:
    return f"blend:diag.{kind}:bg:tint.{tint}"


_STATE_SPECS: tuple[_StateSpec, ...] = (
    _StateSpec("Selection", "overlay", "text", "overlay · text", "--ui-selection_bg", "--ui-selection_fg"),
    _StateSpec("Search match", _wash("search", "search"), "text", "yellow 18 % · text", "--search-match", "--ui-text"),
    _StateSpec("Current search match", "diag.search", "bg", "yellow, text on bg", "--diag-search", "--ui-bg"),
    _StateSpec("Added", _wash("diff_add", "diff"), "text", "green 22 % · text", "--diff-add", "--ui-text"),
    _StateSpec("Deleted", _wash("diff_delete", "diff"), "text", "red 22 % · text", "--diff-delete", "--ui-text"),
    _StateSpec("Changed", _wash("diff_change", "diff"), "text", "blue 22 % · text", "--diff-change", "--ui-text"),
    _StateSpec("Added line", _wash("diff_add", "diag"), "text", "green 12 % · text", "--diffline-add", "--ui-text"),
    _StateSpec("Deleted line", _wash("diff_delete", "diag"), "text", "red 12 % · text", "--diffline-delete", "--ui-text"),
    _StateSpec("Changed line", _wash("diff_change", "diag"), "text", "blue 12 % · text", "--diffline-change", "--ui-text"),
    _StateSpec("Error wash", _wash("error", "diag"), "diag.error", "red 12 % · red", "--wash-error", "--diag-error"),
    _StateSpec("Warning wash", _wash("warning", "diag"), "diag.warning", "yellow 12 % · yellow", "--wash-warning", "--diag-warning"),
    _StateSpec("Info wash", _wash("info", "diag"), "diag.info", "blue 12 % · blue", "--wash-info", "--diag-info"),
    _StateSpec("Hint wash", _wash("hint", "diag"), "diag.hint", "cyan 12 % · cyan", "--wash-hint", "--diag-hint"),
    _StateSpec("Cursor", "term.cursor", "term.cursor_text", "orange, text on bg", "--term-cursor", "--term-cursor_text"),
    _StateSpec("Your messages", "bg_dim", "text_bright", "bg_dim · bright text", "--bg_dim", "--text_bright"),
)


def states(pal: Palette) -> list[State]:
    """Every tinted background with the text on it, measured with the specs `readability.PAIRS` uses."""
    out = []
    for spec in _STATE_SPECS:
        bg, fg = readability.background(pal, spec.bg), pal.resolve(spec.fg)
        out.append(State(spec.label, bg, fg, spec.note, color.contrast(fg, bg)))
    return out


def check_coverage(pal: Palette) -> None:
    """Stop the build when the palette has a color or role contract this page does not know how to explain."""
    grouped = {n for _, group in GROUPS for n in group}
    problems = []
    for label, known in (("a group", grouped), ("a purpose", set(PURPOSE)), ("a plain-words description", set(SEEN))):
        missing = [n for n in pal.colors if n not in known]
        if missing:
            problems.append(f"palette colors without {label} in tools/umber/palettepage.py: {', '.join(missing)}")
    missing = [c for c in pal.roles if c not in FAMILIES]
    if missing:
        problems.append(f"role contracts without a family description in tools/umber/palettepage.py: {', '.join(missing)}")
    if problems:
        raise PaletteError("; ".join(problems))


MONO = '"Atkinson Hyperlegible Mono", "Source Code Pro", "IBM Plex Mono", ui-monospace, "SF Mono", Menlo, Consolas, monospace'
SANS = 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif'
# The blended backgrounds the page paints with, as (variable, spec) in `readability.background` notation.
BLENDS: tuple[tuple[str, str], ...] = (
    *((f"--wash-{s}", _wash(s, "diag")) for s in ("error", "warning", "info", "hint")),
    *((f"--diff-{k}", _wash(f"diff_{k}", "diff")) for k in ("add", "delete", "change")),
    *((f"--diffline-{k}", _wash(f"diff_{k}", "diag")) for k in ("add", "delete", "change")),
    ("--search-match", _wash("search", "search")),
)


def css_variables(pal: Palette) -> str:
    """The body of the one `:root` block: colors, the 16 terminal slots, roles, then the measured blends."""
    lines = [f"--{name}: {hx};" for name, hx in pal.colors.items()]
    for slot in ANSI_SLOTS:
        owner = next((n for n, hx in pal.colors.items() if hx == pal.ansi[slot]), None)
        lines.append(f"--ansi-{slot}: {f'var(--{owner})' if owner else pal.ansi[slot]};")
    lines += [f"--{contract}-{role}: var(--{name});" for contract, roles in pal.roles.items() for role, name in roles.items()]
    lines += [f"{var}: {readability.background(pal, spec)};" for var, spec in BLENDS]
    return "\n".join(f"  {line}" for line in lines) + "\n"


_PAGE_CSS = """
* { box-sizing: border-box; }
html { background: var(--ui-bg); color: var(--ui-text); scrollbar-color: var(--ui-border_strong) var(--ui-chrome); }
body { margin: 0; font: 16px/1.5 var(--sans); }
::selection { background: var(--ui-selection_bg); color: var(--ui-selection_fg); }
:focus-visible { outline: 1px solid var(--ui-focus); outline-offset: 2px; }
a { color: var(--syntax-link); text-underline-offset: 3px; }
code { font-family: var(--mono); font-size: .875em; }
.hide { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

.page { max-width: 1180px; margin: 0 auto; padding: 56px 24px 96px; }
header h1 { font-size: 2rem; line-height: 1.15; letter-spacing: -.02em; margin: 0; color: var(--text_bright); font-weight: 600; }
header p { margin: 8px 0 0; color: var(--ui-text_secondary); max-width: 62ch; }
header .meta { margin-top: 12px; font-family: var(--mono); font-size: .8125rem; color: var(--ui-text_dim); }
nav { margin-top: 24px; display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: .9375rem; }
nav a { color: var(--ui-text_secondary); text-decoration: none; }
nav a:hover { color: var(--ui-text); text-decoration: underline; }
section { margin-top: 72px; }
h2 { font-size: 1.25rem; margin: 0 0 4px; color: var(--text_bright); font-weight: 600; }
h2 + p { margin: 0 0 24px; color: var(--ui-text_secondary); max-width: 68ch; }
h3 { font-size: .8125rem; font-weight: 600; color: var(--ui-text_secondary); margin: 28px 0 8px; }
footer { margin-top: 72px; color: var(--ui-text_dim); font-size: .875rem; }

.colors { width: 100%; border-collapse: collapse; }
.colors th { text-align: left; font-weight: 400; font-size: .75rem; color: var(--ui-text_dim); padding: 0 16px 6px 0; }
.colors td { padding: 9px 16px 9px 0; border-bottom: 1px solid var(--ui-border_strong); vertical-align: middle; }
.colors .grp th { padding: 26px 0 2px; font-size: .8125rem; font-weight: 600; color: var(--ui-text_secondary); }
.colors .grp + tr td { border-top: 0; }
.swc { width: 60px; }
.sw { display: block; width: 44px; height: 28px; border-radius: 4px; border: 1px solid var(--ui-border_strong); }
.name { font-family: var(--mono); font-size: .875rem; color: var(--text_bright); white-space: nowrap; }
.hex { font-family: var(--mono); font-size: .8125rem; color: var(--ui-text_secondary); }
.seen-main { display: block; }
.roles { display: block; font-family: var(--mono); font-size: .75rem; color: var(--ui-text_secondary); line-height: 1.45; margin-top: 2px; }
.cr { font-family: var(--mono); font-size: .8125rem; font-variant-numeric: tabular-nums; text-align: right; white-space: nowrap; }
.cr .floor { display: block; font-size: .75rem; color: var(--ui-text_dim); }
.cr.none { color: var(--ui-text_dim); }

.two { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 48px; }
.two h3:first-child { margin-top: 0; }
.ansi-row { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 6px; font-family: var(--mono); font-size: .75rem; }
.ansi-row .cell { display: grid; gap: 4px; text-align: center; color: var(--ui-text_secondary); }
.chip { display: block; height: 34px; border-radius: 4px; border: 1px solid var(--ui-border_strong); }
.states { font-family: var(--mono); font-size: .8125rem; display: grid; gap: 6px; }
.state { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: center; gap: 16px; }
.state .sample { padding: 4px 10px; border-radius: 4px; }
.state small { font-family: var(--sans); color: var(--ui-text_secondary); font-size: .8125rem; }
"""

_PHONE_CSS = """
@media (max-width: 720px) {
  .page { padding: 32px 16px 64px; }
  .colors thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .colors, .colors tbody, .colors .grp { display: block; }
  .colors tr { display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; gap: 4px 12px; align-items: center; padding: 14px 0; border-bottom: 1px solid var(--ui-border_strong); }
  .colors .grp { border: 0; padding: 0; }
  .colors .grp th { display: block; padding: 22px 0 0; }
  .colors td { display: block; padding: 0; border: 0; }
  .colors .purpose, .colors .seen, .colors .cr { grid-column: 1 / -1; text-align: left; }
  .colors .cr .floor { display: inline; margin-left: 8px; }
  .swc { width: auto; }
  .two { grid-template-columns: minmax(0, 1fr); gap: 32px; }
  .ansi-row { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .state { grid-template-columns: minmax(0, 1fr); gap: 2px; }
}
"""

_PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<title>${title} palette</title>
<style>
:root {
${variables}  --mono: ${mono};
  --sans: ${sans};
}
${css}</style>
</head>
<body>
<div class="page">

<header>
  <h1>${title}</h1>
  <p>Every color in the palette, what each one is for, and all of them at work in one neutral workspace.</p>
  <div class="meta">release ${release} \u00b7 ${count} colors</div>
  <nav><a href="#colors">Colors</a><a href="#demo">Demo</a><a href="#terminal">Terminal and states</a></nav>
</header>

<section id="colors">
  <h2>Colors</h2>
  <p>${note}</p>
  <table class="colors">
  <thead><tr><th><span class="hide">Color</span></th><th>Name</th><th>Hex</th><th>What it is for</th><th>Where you see it</th><th>Contrast</th></tr></thead>
  <tbody>
${rows}  </tbody>
  </table>
</section>

<section id="demo">
${demo}</section>

<section id="terminal">
  <h2>Terminal and states</h2>
  <p>The sixteen terminal colors, and the only tinted backgrounds the palette allows. Each tint is measured with text on it.</p>
  <div class="two">
    <div>
${ansi}    </div>
    <div>
      <h3>Tinted backgrounds, with the contrast of the text on them</h3>
      <div class="states">
${states}      </div>
    </div>
  </div>
</section>

<footer>
  <p>${title} \u00b7 ${license} license \u00b7 <a href="${homepage}">${homepage}</a></p>
</footer>

</div>
</body>
</html>
""")


def _esc(text: str) -> str:
    return html.escape(text)


def _note() -> str:
    families = ", ".join(f"<code>{_esc(k)}</code> is {_esc(v)}" for k, v in FAMILIES.items())
    return ("Under each description, the small names are roles, grouped by family: "
            f"{families}. Contrast is the WCAG ratio of the color against the background (<code>bg</code>); "
            "4.5 is the floor for text.")


def _contrast_cell(pal: Palette, name: str) -> str:
    ratio, floor = contrast_on_bg(pal, name)
    if not ratio:
        return '<td class="cr none">\u2013</td>'
    note = f"floor {floor}" if floor else "not text"
    return f'<td class="cr"><span class="ratio">{ratio}</span><span class="floor">{note}</span></td>'


def _color_rows(pal: Palette) -> str:
    out = []
    for group, names in GROUPS:
        out.append(f'    <tr class="grp"><th colspan="6" scope="colgroup">{_esc(group)}</th></tr>\n')
        for name in names:
            roles = " \u00b7 ".join(roles_using(pal, name))
            out.append(
                f'    <tr><td class="swc"><span class="sw" style="background:var(--{name})"></span></td>'
                f'<td class="name">{_esc(name)}</td><td class="hex">{pal.colors[name]}</td>'
                f'<td class="purpose">{_esc(PURPOSE[name])}</td>'
                f'<td class="seen"><span class="seen-main">{_esc(SEEN[name])}</span><span class="roles">{_esc(roles)}</span></td>'
                f'{_contrast_cell(pal, name)}</tr>\n')
    return "".join(out)


def _ansi(pal: Palette) -> str:
    out = []
    for heading, prefix in (("Terminal colors, normal", ""), ("Terminal colors, bright", "bright_")):
        out.append(f'      <h3>{heading}</h3>\n      <div class="ansi-row">\n')
        for slot in ANSI_SLOTS:
            if slot.startswith("bright_") == bool(prefix):
                label = slot.removeprefix("bright_")
                out.append(f'        <div class="cell"><span class="chip" style="background:var(--ansi-{slot})" '
                           f'title="{pal.ansi[slot]}"></span><span class="lbl">{label}</span></div>\n')
        out.append("      </div>\n")
    return "".join(out)


def _states(pal: Palette) -> str:
    out = []
    for spec, state in zip(_STATE_SPECS, states(pal)):
        out.append(f'        <div class="state"><span class="sample" style="background:var({spec.bg_var});'
                   f'color:var({spec.fg_var})">{_esc(state.label)}</span>'
                   f'<small>{_esc(state.note)} {state.ratio:.1f}</small></div>\n')
    return "".join(out)


def render(pal: Palette) -> str:
    """The whole page. Stops with a PaletteError when the palette has something the page cannot explain."""
    check_coverage(pal)
    return _PAGE.substitute(
        title=_esc(pal.meta["name"]), release=_esc(pal.meta["release"]), count=len(pal.colors),
        license=_esc(pal.meta["license"]), homepage=_esc(pal.meta["homepage"]),
        variables=css_variables(pal), mono=MONO, sans=SANS, css=_PAGE_CSS + _PHONE_CSS,
        note=_note(), rows=_color_rows(pal), demo="", ansi=_ansi(pal), states=_states(pal))
