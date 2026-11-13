"""The palette page (docs/palette.html): every color, what it is for, and a neutral demo of every role.

Everything on the page comes from the palette file and from the same functions `check.py` measures with.
Colors are CSS variables in three layers (color, role, blends); the page's rules read only roles and blends.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from string import Template

from . import color, pageplay, readability
from .palette import ANSI_SLOTS, Palette, PaletteError

BACKGROUNDS = ("bg_dim", "bg", "surface", "overlay")
GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Backgrounds", BACKGROUNDS),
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
    if name in BACKGROUNDS:
        return "", ""
    floors = [minimum for label, _, _, minimum in readability.PAIRS if label.startswith(f"{name} on bg")]
    floor = min(floors) if floors else None
    ratio = color.contrast(pal.colors[name], pal.colors["bg"])
    digits = 2 if floor is not None and ratio - floor < 0.1 else 1  # a second decimal where one would hide the margin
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
    bg_var: str
    fg_var: str


def _wash(kind: str, tint: str) -> str:
    return f"blend:diag.{kind}:bg:tint.{tint}"


_STATE_SPECS: tuple[_StateSpec, ...] = (
    _StateSpec("Selection", "overlay", "text", "--ui-selection_bg", "--ui-selection_fg"),
    _StateSpec("Search match", _wash("search", "search"), "text", "--search-match", "--ui-text"),
    _StateSpec("Current search match", "diag.search", "bg", "--diag-search", "--ui-bg"),
    _StateSpec("Added", _wash("diff_add", "diff"), "text", "--diff-add", "--ui-text"),
    _StateSpec("Deleted", _wash("diff_delete", "diff"), "text", "--diff-delete", "--ui-text"),
    _StateSpec("Changed", _wash("diff_change", "diff"), "text", "--diff-change", "--ui-text"),
    _StateSpec("Added line", _wash("diff_add", "diag"), "text", "--diffline-add", "--ui-text"),
    _StateSpec("Deleted line", _wash("diff_delete", "diag"), "text", "--diffline-delete", "--ui-text"),
    _StateSpec("Changed line", _wash("diff_change", "diag"), "text", "--diffline-change", "--ui-text"),
    _StateSpec("Error wash", _wash("error", "diag"), "diag.error", "--wash-error", "--diag-error"),
    _StateSpec("Warning wash", _wash("warning", "diag"), "diag.warning", "--wash-warning", "--diag-warning"),
    _StateSpec("Info wash", _wash("info", "diag"), "diag.info", "--wash-info", "--diag-info"),
    _StateSpec("Hint wash", _wash("hint", "diag"), "diag.hint", "--wash-hint", "--diag-hint"),
    _StateSpec("Cursor", "term.cursor", "term.cursor_text", "--term-cursor", "--term-cursor_text"),
    _StateSpec("Your messages", "bg_dim", "text_bright", "--chat-yours", "--page-emphasis"),
)


def _color_name(pal: Palette, ref: str) -> str:
    """The palette color a reference stands for: `diag.diff_add` is `green`."""
    namespace, _, role = ref.partition(".")
    return pal.roles[namespace][role] if role else ref


def _state_note(pal: Palette, spec: _StateSpec) -> str:
    """What the swatch is, written from the same references that paint and measure it."""
    fg = _color_name(pal, spec.fg)
    if not spec.bg.startswith("blend:"):
        return f"{_color_name(pal, spec.bg)} \u00b7 {fg}"
    _, ref, _, tint = spec.bg.split(":")
    return f"{_color_name(pal, ref)} {round(pal.tint(tint) * 100)} % \u00b7 {fg}"


def states(pal: Palette) -> list[State]:
    """Every tinted background with the text on it, measured with the specs `readability.PAIRS` uses."""
    out = []
    for spec in _STATE_SPECS:
        bg, fg = readability.background(pal, spec.bg), pal.resolve(spec.fg)
        out.append(State(spec.label, bg, fg, _state_note(pal, spec), color.contrast(fg, bg)))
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
# The blended backgrounds the page paints with, as (variable, spec): the states' own, so each is written once.
BLENDS: tuple[tuple[str, str], ...] = tuple((s.bg_var, s.bg) for s in _STATE_SPECS if s.bg.startswith("blend:"))


def css_variables(pal: Palette) -> str:
    """The body of the one `:root` block: colors, the 16 terminal slots, roles, then the measured blends."""
    lines = [f"--{name}: {hx};" for name, hx in pal.colors.items()]
    for slot in ANSI_SLOTS:
        owner = next((n for n, hx in pal.colors.items() if hx == pal.ansi[slot]), None)
        lines.append(f"--ansi-{slot}: {f'var(--{owner})' if owner else pal.ansi[slot]};")
    lines += [f"--{contract}-{role}: var(--{name});" for contract, roles in pal.roles.items() for role, name in roles.items()]
    lines += [f"{var}: {readability.background(pal, spec)};" for var, spec in BLENDS]
    lines += ["--page-emphasis: var(--text_bright);", "--chat-yours: var(--bg_dim);"]
    # The edit panel's footer reads only these, so Undo and Reset all stay readable whatever is edited.
    lines += [f"--fixed-{key}: {pal.colors[name]};" for key, name in (("bg", "surface"), ("text", "text"), ("border", "inactive"))]
    return "\n".join(f"  {line}" for line in lines) + "\n"


_PAGE_CSS = """
* { box-sizing: border-box; }
html { background: var(--ui-bg); color: var(--ui-text); scrollbar-color: var(--ui-border_strong) var(--ui-chrome); }
body { margin: 0; font: 16px/1.5 var(--sans); }
::selection { background: var(--ui-selection_bg); color: var(--ui-selection_fg); }
:focus-visible { outline: 1px solid var(--ui-focus); outline-offset: 2px; }
a { color: var(--syntax-link); text-underline-offset: 3px; }
code { font-family: var(--mono); font-size: max(.875em, 12px); }
.hide { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

.page { max-width: 1180px; margin: 0 auto; padding: 56px 24px 96px; }
header h1 { font-size: 2rem; line-height: 1.15; letter-spacing: -.02em; margin: 0; color: var(--page-emphasis); font-weight: 600; }
header p { margin: 8px 0 0; color: var(--ui-text_secondary); max-width: 62ch; }
header .meta { margin-top: 12px; font-family: var(--mono); font-size: .8125rem; color: var(--ui-text_secondary); }
nav { margin-top: 24px; display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: .9375rem; }
nav a { color: var(--ui-text_secondary); text-decoration: none; display: inline-block; padding: 4px 0; }
nav a:hover { color: var(--ui-text); text-decoration: underline; }
section { margin-top: 72px; }
h2 { font-size: 1.25rem; margin: 0 0 4px; color: var(--page-emphasis); font-weight: 600; }
h2 + p { margin: 0 0 24px; color: var(--ui-text_secondary); max-width: 68ch; }
h1, h2, h3 { text-wrap: balance; }
p, blockquote { text-wrap: pretty; }
h3 { font-size: .8125rem; font-weight: 600; color: var(--ui-text_secondary); margin: 28px 0 8px; }
footer a { display: inline-block; padding: 4px 0; }
footer { margin-top: 72px; color: var(--ui-text_secondary); font-size: .875rem; }

.colors { width: 100%; border-collapse: collapse; table-layout: fixed; }
.colors thead th:nth-child(1) { width: 60px; }
.colors thead th:nth-child(2) { width: 108px; }
.colors thead th:nth-child(3) { width: 78px; }
.colors thead th:nth-child(4) { width: 24%; }
.colors thead th:nth-child(6) { width: 80px; }
.colors th { text-align: left; font-weight: 400; font-size: .8125rem; color: var(--ui-text_secondary); padding: 0 16px 6px 0; }
.colors td { padding: 9px 14px 9px 0; border-bottom: 1px solid var(--ui-border_strong); vertical-align: middle; }
.colors .grp th { padding: 26px 0 2px; font-size: .8125rem; font-weight: 600; color: var(--ui-text_secondary); }
.colors .grp + tr td { border-top: 0; }
.swc { width: 60px; }
.sw { display: block; width: 44px; height: 28px; border-radius: 4px; border: 1px solid var(--ui-border_strong); }
.name { font-family: var(--mono); font-size: .875rem; color: var(--page-emphasis); white-space: nowrap; }
.hex { font-family: var(--mono); font-size: .8125rem; color: var(--ui-text_secondary); }
.seen-main { display: block; }
.roles { display: block; overflow-wrap: anywhere; font-family: var(--mono); font-size: .75rem; color: var(--ui-text_secondary); line-height: 1.45; margin-top: 2px; }
.cr { font-family: var(--mono); font-size: .8125rem; font-variant-numeric: tabular-nums; text-align: right; white-space: nowrap; }
.cr .floor { display: block; font-size: .75rem; color: var(--ui-text_secondary); }
.cr.none { color: var(--ui-text_secondary); }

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
  .colors .cr.none { display: none; }
  .colors .purpose::before { content: "Used for"; display: block; font-size: .75rem; color: var(--ui-text_secondary); }
  .colors .seen::before { content: "Where you see it"; display: block; font-size: .75rem; color: var(--ui-text_secondary); }
  .colors .purpose { color: var(--page-emphasis); }
  .colors .seen-main { color: var(--ui-text_secondary); font-size: .9375rem; }
  .swc { width: auto; }
  .two { grid-template-columns: minmax(0, 1fr); gap: 32px; }
  .ansi-row { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .state { grid-template-columns: minmax(0, 1fr); gap: 2px; }
}
"""

_DEMO_CSS = """
.win { container: demo / inline-size; border: 1px solid var(--ui-border_strong); border-radius: 8px; overflow: hidden; background: var(--ui-bg); font-family: var(--mono); font-size: 12.5px; line-height: 20px; }
.tabs { display: flex; background: var(--ui-chrome); border-bottom: 1px solid var(--ui-border_strong); overflow-x: auto; }
.tab { padding: 7px 16px; color: var(--ui-text_secondary); border-right: 1px solid var(--ui-border_strong); border-top: 2px solid transparent; white-space: nowrap; }
.tab.on { background: var(--ui-bg); color: var(--ui-text); border-top-color: var(--ui-focus); }
.tab .dot { color: var(--diag-info); margin-left: 8px; }
.body { display: grid; grid-template-columns: 170px minmax(0, 2.1fr) minmax(0, 1fr); }
.side { background: var(--ui-surface); border-right: 1px solid var(--ui-border_strong); padding: 10px 0; }
.side .ttl { padding: 0 12px 6px; color: var(--ui-text_secondary); font-size: 12px; }
.row { padding: 1px 12px; display: flex; justify-content: space-between; color: var(--ui-text); white-space: nowrap; }
.row.ind { margin-left: 17px; padding-left: 9px; border-left: 1px solid var(--ui-border); }
.row.sel { background: var(--ui-selection_bg); color: var(--ui-selection_fg); }
.row.ign { color: var(--ui-text_dim); }
.st-mod { color: var(--diag-info); }
.st-add { color: var(--diag-ok); }
.st-del { color: var(--diag-error); }

.pane { min-width: 0; position: relative; display: flex; flex-direction: column; }
.pane-h { background: var(--ui-chrome); color: var(--ui-text_secondary); padding: 3px 12px; font-size: 12px; border-bottom: 1px solid var(--ui-border_strong); }
.editor { border: 1px solid var(--ui-focus); margin: -1px 0 0 -1px; padding: 8px 0; overflow-x: auto; flex: 1; }
.lines { min-width: max-content; }
.ln { display: grid; grid-template-columns: 44px 1fr; white-space: pre; }
.ln > i { font-style: normal; text-align: right; padding-right: 14px; color: var(--ui-line_number); background: var(--ui-chrome); }
.ln.cur > i { color: var(--ui-line_number_active); }
.ln.cur > span { background: var(--ui-surface); }
.ln > span { padding: 0 12px 0 10px; }
.ln.error > span { background: var(--wash-error); }
.ln.warning > span { background: var(--wash-warning); }
.ln.info > span { background: var(--wash-info); }
.ln.hint > span { background: var(--wash-hint); }
.vt { margin-left: 2ch; font-style: normal; }
.vt.error { color: var(--diag-error); }
.vt.warning { color: var(--diag-warning); }
.vt.info { color: var(--diag-info); }
.vt.hint { color: var(--diag-hint); }
.sq-error { text-decoration: underline wavy var(--diag-error); text-underline-offset: 3px; }
.sq-warning { text-decoration: underline wavy var(--diag-warning); text-underline-offset: 3px; }
.sel { background: var(--ui-selection_bg); color: var(--ui-selection_fg); }
.hit { background: var(--search-match); }
.hit.now { background: var(--diag-search); color: var(--ui-bg); }
.caret { background: var(--term-cursor); color: var(--term-cursor_text); }
.pop { position: absolute; right: 14px; top: 12px; width: 190px; background: var(--ui-surface); border: 1px solid var(--ui-border_strong); border-radius: 6px; padding: 4px 0; z-index: 2; }
.pop div { padding: 0 10px; display: flex; justify-content: space-between; }
.pop .on { background: var(--ui-selection_bg); }
.pop small { color: var(--ui-text_secondary); font-size: 12px; }
.pop .on small { color: var(--ui-selection_fg); }

.notes { border-left: 1px solid var(--ui-border_strong); font-family: var(--sans); font-size: 13.5px; line-height: 1.55; }
.notes .in { padding: 12px 16px 14px; }
.notes h3 { margin: 0 0 6px; font-size: 15px; font-weight: 600; }
.notes p { margin: 0 0 8px; }
.notes ul { margin: 0 0 8px; padding-left: 18px; }
.notes li::marker { color: var(--syntax-operator); }
.notes blockquote { margin: 0 0 10px; padding-left: 10px; border-left: 1px solid var(--ui-border); color: var(--ui-text_secondary); }
.chat { border-top: 1px solid var(--ui-border_strong); }
.chat .you { background: var(--chat-yours); color: var(--page-emphasis); padding: 8px 16px; }
.chat .ans { padding: 8px 16px 12px; }
.chat .who { display: block; color: var(--ui-text_dim); font-size: 12px; font-family: var(--mono); }

.low { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); border-top: 1px solid var(--ui-border_strong); }
.diff { border-right: 1px solid var(--ui-border_strong); overflow-x: auto; }
.dl { display: grid; grid-template-columns: 26px 1fr; white-space: pre; }
.dl > i { font-style: normal; text-align: center; color: var(--ui-text_dim); }
.dl b { font-weight: inherit; }
.dl.add { background: var(--diffline-add); }
.dl.add > i { color: var(--diag-diff_add); }
.dl.add b { background: var(--diff-add); }
.dl.del { background: var(--diffline-delete); }
.dl.del > i { color: var(--diag-diff_delete); }
.dl.del b { background: var(--diff-delete); }
.dl.chg { background: var(--diffline-change); }
.dl.chg > i { color: var(--diag-diff_change); }
.dl.chg b { background: var(--diff-change); }
.dl.hunk { color: var(--ui-text_secondary); }
.term { padding: 6px 12px 10px; white-space: pre; overflow-x: auto; background: var(--term-background); color: var(--term-foreground); flex: 1; }
.tsel { background: var(--term-selection_bg); color: var(--term-selection_fg); }
.a-green { color: var(--ansi-green); }
.a-yellow { color: var(--ansi-yellow); }
.a-fail { color: var(--ansi-red); }
.a-blue { color: var(--ansi-blue); }
.a-magenta { color: var(--ansi-magenta); }
.a-cyan { color: var(--ansi-cyan); }
.a-dim { color: var(--ansi-bright_black); }
.a-bw { color: var(--ansi-bright_white); }
.status { display: flex; flex-wrap: wrap; background: var(--ui-surface); border-top: 1px solid var(--ui-border_strong); font-size: 12px; }
.status span { padding: 2px 12px; color: var(--ui-text_secondary); }
.status .mode { background: var(--ui-focus); color: var(--term-cursor_text); }
.status .error { color: var(--diag-error); }
.status .warning { color: var(--diag-warning); }
.status .ok { color: var(--diag-ok); }
.status .sp { margin-left: auto; }
"""

# The demo switches to its stacked layout by its own width, not the window's: beside the edit panel it is narrower
# than the window suggests, and below this width the editor column would cut off its diagnostics.
_DEMO_PHONE_CSS = """
@container demo (max-width: 1060px) {
  .body, .low { grid-template-columns: minmax(0, 1fr); }
  .side { border-right: 0; border-bottom: 1px solid var(--ui-border_strong); columns: 2; column-gap: 0; }
  .side .ttl { column-span: all; }
  .side .row { break-inside: avoid; }
  .notes { border-left: 0; border-top: 1px solid var(--ui-border_strong); }
  .diff { border-right: 0; border-bottom: 1px solid var(--ui-border_strong); }
}
@container demo (max-width: 640px) {
  .pop { display: none; }
  .side { columns: 1; }
}
"""


def _syntax_css(pal: Palette) -> str:
    """One rule per syntax role, so a role added to the palette is styled the moment it is used."""
    rules = [f".syn-{role} {{ color: var(--syntax-{role}); }}\n" for role in pal.roles["syntax"]]
    return "".join(rules) + ".syn-comment { font-style: italic; }\n"


_PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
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

${panel}
<main>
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
</main>

<footer>
  <p>${title} \u00b7 ${license} license \u00b7 <a href="${homepage}">${homepage}</a></p>
</footer>

</div>
${filters}<script type="application/json" id="play-data">${data}</script>
<script>
${script}</script>
</body>
</html>
""")


_DEMO_INTRO = ("No real app, only the roles: an editor with a selection, search matches and four kinds of diagnostics, "
               "a file list, notes, a conversation, a diff and a terminal. The editor has the focus, so amber marks only "
               "where you are.")

# Short names for the classes the samples use; a (class, text) pair in a line becomes a span, a plain string stays text.
KW, OP, TY, FN, ST, CO, VA = (f"syn-{r}" for r in ("keyword", "operator", "type", "function", "string", "constant", "variable"))
NS, CM, BI, PP, ES, TAG, ATTR = (f"syn-{r}" for r in ("namespace", "comment", "builtin", "preproc", "escape", "tag", "attribute"))


def _code(*parts) -> str:
    """One line of sample text: plain strings are escaped, (class, text) pairs become spans."""
    return "".join(_esc(p) if isinstance(p, str) else f'<span class="{p[0]}">{_esc(p[1])}</span>' for p in parts)


def _editor_lines() -> list[tuple[str, str]]:
    """(line class, inner html) per line of the editor sample."""
    fs = (NS, "fs")
    return [
        ("", _code((CM, "// Sum the open invoices for one customer."))),
        ("", _code((KW, "import"), " ", (OP, "*"), " ", (KW, "as"), " ", fs, " ", (KW, "from"), " ", (ST, '"node:fs"'), (OP, ";"))),
        ("", ""),
        ("", _code((KW, "interface"), " ", (TY, "Invoice"), " ", (OP, "{"), " ", (VA, "id"), (OP, ":"), " ", (TY, "string"), (OP, ";"), " ",
                   ("hit", "total"), (OP, ":"), " ", (TY, "number"), (OP, ";"), " ", (OP, "}"))),
        ("info", _code((KW, "const"), " ", (CO, "TAX_RATE"), " ", (OP, "="), " ", (CO, "0.16"), (OP, ";"), ("vt info", "inferred type: 0.16"))),
        ("", ""),
        ("", _code((PP, "@memoize"))),
        ("", _code((KW, "export async function"), " ", (FN, "openTotal"), (OP, "("), (VA, "path"), (OP, ":"), " ", (TY, "string"), (OP, "):"), " ",
                   (TY, "Promise"), (OP, "<"), (TY, "number"), (OP, "> {"))),
        ("cur", _code("  ", (KW, "const"), " ", (VA, "raw"), " ", (OP, "="), " ", fs, (OP, "."), (FN, "readFileSync"), (OP, "("), (VA, "path"), (OP, ","), " ",
                      (ST, '"utf8"'), (OP, ")"), ("caret", ";"))),
        ("hint", _code("  ", (KW, "const"), " ", (VA, "invoices"), " ", (OP, "="), " ", (BI, "JSON"), (OP, "."), (FN, "parse"), (OP, "("), (VA, "raw"), (OP, ")"), " ",
                       (KW, "as"), " ", (TY, "Invoice"), (OP, "[];"), ("vt hint", "check the shape first"))),
        ("", _code("  ", (KW, "const"), " ", (VA, "open"), " ", (OP, "="), " ", ("sel", "invoices.filter((inv) => !inv.paid)"), (OP, ";"))),
        ("", _code("  ", (KW, "return"), " ", (VA, "open"), (OP, "."), (FN, "reduce"), (OP, "(("), (VA, "sum"), (OP, ","), " ", (VA, "inv"), (OP, ") =>"), " ",
                   (VA, "sum"), " ", (OP, "+"), " ", (VA, "inv"), (OP, "."), ("hit now", "total"), (OP, ","), " ", (CO, "0"), (OP, ") * ("), (CO, "1"), " ",
                   (OP, "+"), " ", (CO, "TAX_RATE"), (OP, ");"))),
        ("", _code((OP, "}"))),
        ("", ""),
        ("error", _code((KW, "const"), " ", (VA, "label"), " ", (OP, "="), " ", (ST, "`Total:"), (ES, "\\t"), (OP, "${"), (FN, "openTotal"), (OP, "("),
                        ("sq-error", "file"), (OP, ")}"), (ST, "`"), (OP, ";"), ("vt error", "cannot find name 'file'"))),
        ("warning", _code((KW, "let"), " ", ("sq-warning", "unused"), " ", (OP, "="), " ", (BI, "this"), (OP, "."), (VA, "cache"), (OP, ";"),
                          ("vt warning", "'unused' is never read"))),
        ("", _code((KW, "const"), " ", (VA, "cell"), " ", (OP, "= <"), (TAG, "td"), " ", (ATTR, "class"), (OP, "="), (ST, '"total"'), (OP, ">{"),
                   (VA, "label"), (OP, "}</"), (TAG, "td"), (OP, ">;"))),
    ]


def _editor() -> str:
    rows = "".join(f'<div class="ln {cls}"><i>{n}</i><span>{body or " "}</span></div>\n'
                   for n, (cls, body) in enumerate(_editor_lines(), 1))
    popup = ('<div class="pop">'
             f'<div class="on">{_code((FN, "readFileSync"))}<small>function</small></div>'
             f'<div>{_code((FN, "readdirSync"))}<small>function</small></div>'
             f'<div>{_code((TY, "ReadStream"))}<small>class</small></div></div>')
    return f'<div class="editor"><div class="lines">\n{rows}</div></div>\n{popup}'


_FILES = (
    ("row", "src", ""), ("row sel", "invoice.tsx", "mod"), ("row", "customer.ts", ""), ("row", "report.ts", "add"),
    ("row", "legacy.ts", "del"), ("row", "tests", ""), ("row", "invoice.test.ts", ""), ("row", "notes.md", ""),
    ("row ign", "node_modules", ""), ("row ign", ".cache", ""),
)
_INDENTED = {"invoice.tsx", "customer.ts", "report.ts", "legacy.ts", "invoice.test.ts"}


def _side() -> str:
    rows = []
    for cls, name, flag in _FILES:
        letter = {"mod": "M", "add": "A", "del": "D"}.get(flag, "")
        mark = f'<span class="st-{flag}">{letter}</span>' if flag else ""
        indent = " ind" if name in _INDENTED else ""
        rows.append(f'<div class="{cls}{indent}">{_esc(name)}{mark}</div>')
    return '<div class="side">\n<div class="ttl">FILES</div>\n' + "\n".join(rows) + "\n</div>"


def _notes() -> str:
    return (
        '<div class="notes pane">\n<div class="pane-h">notes.md \u00b7 preview</div>\n<div class="in">\n'
        '<h3 class="syn-heading">Open invoices</h3>\n'
        '<p>The total includes tax. See the <a class="syn-link" href="#demo">rate table</a> before changing '
        '<code class="syn-code">TAX_RATE</code>.</p>\n'
        '<ul><li>Paid invoices are skipped</li><li>Totals are in cents</li></ul>\n'
        '<blockquote>Secondary text sits one step back from the main text.</blockquote>\n</div>\n'
        '<div class="chat">\n<div class="you"><span class="who">you</span>Why does line 15 fail?</div>\n'
        '<div class="ans"><span class="who">assistant</span><code>file</code> is never declared. '
        'Pass the path you read in line 9.</div>\n</div>\n</div>')


_DIFF = (
    ("hunk", " ", "@@ -5,3 +5,3 @@"), ("del", "-", "const TAX_RATE = <0.15>;"), ("add", "+", "const TAX_RATE = <0.16>;"),
    ("", " ", ""), ("chg", "~", "  return open.reduce(<(sum, inv)> => sum + inv.total, 0)"), ("add", "+", "    * (1 + TAX_RATE);"),
)


def _diff() -> str:
    rows = []
    for cls, sign, text in _DIFF:
        before, _, rest = text.partition("<")
        word, _, after = rest.partition(">")
        body = _esc(before) + (f"<b>{_esc(word)}</b>" + _esc(after) if rest else "") or " "
        rows.append(f'<div class="dl {cls}"><i>{sign}</i><span>{body}</span></div>')
    return ('<div class="diff pane">\n<div class="pane-h">changes \u00b7 invoice.tsx</div>\n<div class="lines">\n'
            + "\n".join(rows) + "\n</div>\n</div>")


def _terminal() -> str:
    c = _code
    body = "\n".join([
        c(("a-green", "~/work/billing"), " ", ("a-magenta", "main"), " ", ("a-dim", "$"), " ", ("tsel", "npm test")),
        c(("a-green", "ok"), "    sums open invoices           ", ("a-dim", "12 ms")),
        c(("a-green", "ok"), "    skips paid invoices          ", ("a-dim", " 3 ms")),
        c(("a-yellow", "warn"), "  rounding is not checked"),
        c(("a-fail", "FAIL"), "  formats the label            ", ("a-dim", " 8 ms")),
        c("      ", ("a-cyan", "expected"), " ", ("a-bw", '"Total: 116"'), "  ", ("a-blue", "received"), " undefined"),
        c(("a-green", "~/work/billing"), " ", ("a-magenta", "main"), " ", ("a-dim", "$"), " ", ("caret", " ")),
    ])
    return f'<div class="pane">\n<div class="pane-h">terminal</div>\n<div class="term">{body}\n</div>\n</div>'


def _cursor_position() -> tuple[int, int]:
    """(line, column) of the caret in the editor sample, counted from the text before it."""
    for n, (cls, body) in enumerate(_editor_lines(), 1):
        if cls == "cur":
            before = body.split('<span class="caret">')[0]
            return n, len(html.unescape(re.sub(r"<[^>]+>", "", before))) + 1
    raise ValueError("the editor sample has no cursor line")


def demo(pal: Palette) -> str:
    """The inner HTML of the demo section: one neutral window that uses every role."""
    line, col = _cursor_position()
    return (f"  <h2>Demo</h2>\n  <p>{_esc(_DEMO_INTRO)}</p>\n\n"
            '  <div class="win">\n'
            '<div class="tabs"><div class="tab on">invoice.tsx<span class="dot">\u25cf</span></div>'
            '<div class="tab">notes.md</div><div class="tab">palette.toml</div></div>\n'
            f'<div class="body">\n{_side()}\n<div class="pane">\n{_editor()}</div>\n{_notes()}\n</div>\n'
            f'<div class="low">\n{_diff()}\n{_terminal()}\n</div>\n'
            '<div class="status"><span class="mode">EDIT</span><span>main</span><span class="error">1 error</span>'
            '<span class="warning">1 warning</span><span class="ok">2 passed</span>'
            f'<span class="sp">Ln {line}, Col {col}</span><span>TypeScript</span></div>\n'
            '  </div>\n')


def _esc(text: str) -> str:
    return html.escape(text)


def _note() -> str:
    families = ", ".join(f"<code>{_esc(k)}</code> is {_esc(v)}" for k, v in FAMILIES.items())
    return ("Under each description, the small names are roles, grouped by family: "
            f"{families}. Contrast is the WCAG ratio of the color against the background (<code>bg</code>); "
            "4.5 is the floor for text; lower floors are shown where the style guide sets them.")


def _contrast_cell(pal: Palette, name: str) -> str:
    ratio, floor = contrast_on_bg(pal, name)
    if not ratio:
        return '<td class="cr none">\u2013</td>'
    note = f"floor {floor}" if floor else "not text" if name == "inactive" else ""
    extra = f'<span class="floor">{note}</span>' if note else ""
    return f'<td class="cr"><span class="ratio">{ratio}</span>{extra}</td>'


def _color_rows(pal: Palette) -> str:
    out = []
    for group, names in GROUPS:
        out.append(f'    <tr class="grp"><th colspan="6" scope="colgroup">{_esc(group)}</th></tr>\n')
        for name in names:
            roles = " \u00b7 ".join(roles_using(pal, name))
            out.append(
                f'    <tr data-color="{_esc(name)}"><td class="swc"><span class="sw" style="background:var(--{name})"></span></td>'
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
                out.append(f'        <div class="cell"><span class="chip" style="background:var(--ansi-{slot})"></span><span class="lbl">{label}</span></div>\n')
        out.append("      </div>\n")
    return "".join(out)


def _states(pal: Palette) -> str:
    out = []
    for index, (spec, state) in enumerate(zip(_STATE_SPECS, states(pal))):
        out.append(f'        <div class="state" data-state="{index}"><span class="sample" style="background:var({spec.bg_var});'
                   f'color:var({spec.fg_var})">{_esc(state.label)}</span>'
                   f'<small>{_esc(state.note)} {state.ratio:.1f}</small></div>\n')
    return "".join(out)


def render(pal: Palette) -> str:
    """The whole page. Stops with a PaletteError when the palette has something the page cannot explain."""
    check_coverage(pal)
    return _PAGE.substitute(
        title=_esc(pal.meta["name"]), release=_esc(pal.meta["release"]), count=len(pal.colors),
        license=_esc(pal.meta["license"]), homepage=_esc(pal.meta["homepage"]),
        variables=css_variables(pal), mono=MONO, sans=SANS, css=_PAGE_CSS + _DEMO_CSS + _syntax_css(pal) + _PHONE_CSS + _DEMO_PHONE_CSS + pageplay.PLAY_CSS,
        note=_note(), rows=_color_rows(pal), demo=demo(pal), ansi=_ansi(pal), states=_states(pal),
        panel=pageplay.panel(pal), filters=pageplay.filters(), data=pageplay.data_block(pal), script=pageplay.script())
