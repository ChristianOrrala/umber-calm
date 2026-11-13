"""The palette page (docs/palette.html): every color, what it is for, and a neutral demo of every role.

Everything on the page comes from the palette file and from the same functions `check.py` measures with.
Colors are CSS variables in three layers (color, role, blends); the page's rules read only roles and blends.
"""
from __future__ import annotations

from dataclasses import dataclass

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
