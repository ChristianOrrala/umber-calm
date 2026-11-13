"""The palette page's edit panel: the data its script reads, the panel, the color-vision filters and the script.

Every threshold comes from the base palette here, at build time, so the page's guidance follows the palette file.
The script (play_core.js, play_ui.js beside this module) holds no color: it reads the base from the page's variables.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

from . import color, cvd, palettepage, readability
from .palette import RESERVED_SYNTAX, Palette

# Templates the script fills. Plain words, mechanism only: what the eye sees, never an outcome.
MESSAGES: dict[str, str] = {
    "floor": "Too little contrast for {name} on {place}: {value}, needs {floor}.",
    "more": " And {count} more {what}, listed under Your changes.",
    "too_bright": ("{name} is {value} on the main background, brighter than text_bright in the base ({high}). "
                   "Very bright text on a dark background tends to glow at its edges."),
    "uneven_bright": ("{name} is {value} on the main background, above the {high} of the brightest base accent. "
                      "One loud accent pulls the eye from the rest."),
    "uneven_dark": ("{name} is {value} on the main background, below the {low} of the dimmest base accent. "
                    "It recedes, so what it colors is harder to pick out."),
    "uneven_spread": ("On this background the accents run from {low} ({lowname}) to {high} ({highname}), further apart "
                      "than in the base. One loud accent pulls the eye from the rest."),
    "too_saturated": ("{name} is {value} % more colorful than the most colorful base accent; the limit is {limit} %. "
                      "Strong color on a dark background looks louder than its contrast says."),
    "bg_too_dark": ("The main background is darker than bg_dim, the darkest base color (lightness {value} against {floor}). "
                    "A larger jump between background and text makes the eye adapt again each time it moves between them."),
    "too_close": ("{name} and {other} are hard to tell apart: their difference is {value}, less than between any two "
                  "base accents ({low})."),
    "red_elsewhere": "Red now colors {role}. In Umber Calm red only means errors and deletions, so anything red reads as a problem.",
    "focus_shared": ("{name} is the focus color and now also colors {roles}. In Umber Calm the focus color only marks "
                     "where you are, so a second use competes with it."),
    "refused": "The palette file does not accept red or orange for code coloring, so a build stops on this change.",
}

RESERVED = {"red_roles": ["diag.error", "diag.diff_delete"], "focus_roles": ["ui.focus", "term.cursor"],
            "syntax": list(RESERVED_SYNTAX)}
SATURATION_MARGIN = 0.15

# What each role colors, in the words a newcomer uses; the page never shows a role key to explain a finding.
WORDS: dict[str, str] = {
    "syntax.keyword": "keywords", "syntax.preproc": "decorators", "syntax.function": "function names",
    "syntax.tag": "tags", "syntax.type": "type names", "syntax.namespace": "namespaces",
    "syntax.attribute": "attributes", "syntax.string": "strings", "syntax.escape": "escape sequences",
    "syntax.constant": "constants and numbers", "syntax.builtin": "built-in names", "syntax.variable": "variables",
    "syntax.operator": "operators and punctuation", "syntax.comment": "comments", "syntax.heading": "headings",
    "syntax.link": "links", "syntax.code": "inline code",
    "ui.bg": "the main background", "ui.surface": "panels", "ui.chrome": "tab bars and gutters",
    "ui.selection_bg": "the selection", "ui.selection_fg": "selected text", "ui.border_strong": "strong borders",
    "ui.border": "thin borders", "ui.text": "ordinary text", "ui.text_secondary": "secondary text",
    "ui.line_number": "line numbers", "ui.line_number_active": "the current line number",
    "ui.text_dim": "the least important text", "ui.focus": "the focus marks",
    "diag.error": "errors", "diag.warning": "warnings", "diag.info": "information messages", "diag.hint": "hints",
    "diag.ok": "success marks", "diag.diff_add": "added lines", "diag.diff_delete": "deleted lines",
    "diag.diff_change": "changed lines", "diag.search": "the current search match",
    "term.background": "the terminal background", "term.foreground": "terminal text", "term.cursor": "the terminal cursor",
    "term.cursor_text": "the text under the cursor", "term.selection_bg": "the terminal selection",
    "term.selection_fg": "selected terminal text",
    **{f"ansi.bright_{c}": f"bright {c} in the terminal" for c in ("red", "green", "yellow", "blue", "magenta", "cyan")},
}

# Every background a pair is measured on, named the way the page names it.
_DIFF_WORDS = {"add": ("an added word", "an added line"), "delete": ("a deleted word", "a deleted line"),
               "change": ("a changed word", "a changed line")}
PLACES: dict[str, str] = {
    "bg": "the main background", "surface": "panels", "overlay": "selected text", "bg_dim": "your messages",
    "ui.bg": "the main background", "ui.surface": "panels", "ui.selection_bg": "selected text",
    "diag.search": "the current search match", "term.cursor": "the cursor",
    "blend:diag.search:bg:tint.search": "a search match",
    **{f"blend:diag.diff_{k}:bg:tint.diff": w[0] for k, w in _DIFF_WORDS.items()},
    **{f"blend:diag.diff_{k}:bg:tint.diag": w[1] for k, w in _DIFF_WORDS.items()},
    **{f"blend:diag.{s}:bg:tint.diag": f"{a} {s} line" for s, a in (("error", "an"), ("warning", "a"), ("info", "an"), ("hint", "a"))},
}


def _group(title: str) -> tuple[str, ...]:
    return dict(palettepage.GROUPS)[title]


def thresholds(pal: Palette) -> dict:
    """The limits of 'away from Umber Calm', measured on the base palette."""
    bg = pal.colors["bg"]
    accents = [pal.colors[n] for n in _group("Accents")]
    band = [color.contrast(pal.colors[n], bg) for n in readability.ACCENTS]
    return {
        "too_bright": color.contrast(pal.colors["text_bright"], bg),
        "band": [min(band), max(band)],
        "max_chroma": (1 + SATURATION_MARGIN) * max(_chroma(hx) for hx in accents),
        "chroma_margin": SATURATION_MARGIN,
        "bg_min_l": color._oklab(pal.colors["bg_dim"])[0],
        "min_delta_e": min(color.delta_e_ok(a, b) for i, a in enumerate(accents) for b in accents[i + 1:]),
    }


def _chroma(hx: str) -> float:
    _, a, b = color._oklab(hx)
    return (a * a + b * b) ** 0.5


def pairs(pal: Palette) -> list[list]:
    """The measured pairs, without the terminal slots that are palette colors: their color's own pairs cover them."""
    owned = set(pal.colors.values())
    return [list(p) for p in readability.PAIRS
            if not (p[1].startswith("ansi.") and pal.ansi[p[1].removeprefix("ansi.")] in owned)]


def role_pairs(pal: Palette) -> list[list]:
    """A role that carries text, an accent or focus keeps its base color's floor when it gets another color.

    The floor is the lowest its base color meets on `bg` or `surface`, measured on the `ui.bg` and `ui.surface` roles
    where the base color is measured (on both when it has neither); `ui.selection_fg` is also measured on the selection.
    """
    out, carries_text = [], set(_group("Text")) | set(_group("Accents"))
    for contract, roles in pal.roles.items():
        for role, name in roles.items():
            if name not in carries_text:
                continue
            own = {bg: m for _, fg, bg, m in readability.PAIRS if fg == name and bg in ("bg", "surface")}
            floor = min(own.values()) if own else min(m for _, fg, _, m in readability.PAIRS if fg == name)
            for bg in own or ("bg", "surface"):
                out.append([f"{contract}.{role} on ui.{bg}", f"{contract}.{role}", f"ui.{bg}", floor])
    selection = min(m for _, fg, bg, m in readability.PAIRS if fg == pal.roles["ui"]["selection_fg"] and bg == "overlay")
    out.append(["ui.selection_fg on ui.selection_bg", "ui.selection_fg", "ui.selection_bg", selection])
    return out


def data(pal: Palette) -> dict:
    """What the script needs besides the colors, which it reads from the page's variables."""
    return {
        "release": pal.meta["release"],
        "groups": [[title, list(names)] for title, names in palettepage.GROUPS],
        "roles": pal.roles,
        "tints": pal.tints,
        "pairs": pairs(pal),
        "role_pairs": role_pairs(pal),
        "blends": [[var, *spec.split(":")[1:]] for var, spec in palettepage.BLENDS],
        "states": [[s.label, s.bg, s.fg] for s in palettepage._STATE_SPECS],
        "accents": list(readability.ACCENTS),
        "thresholds": thresholds(pal),
        "reserved": RESERVED,
        "messages": MESSAGES,
        "words": WORDS,
        "places": PLACES,
        "families": palettepage.FAMILIES,
    }


_VIEWS = (("", "Normal"), ("grayscale", "Grayscale"), ("deuteranopia", "Deuteranopia"),
          ("protanopia", "Protanopia"), ("tritanopia", "Tritanopia"))
_TINT_LABELS = (("diag", "Diagnostics wash"), ("diff", "Diff"), ("search", "Search match"))


def _esc(text: str) -> str:
    return html.escape(text)


def _color_row(name: str) -> str:
    """One color's controls on one line: swatch, name, picker, lighter or darker, offset, then the rest folded."""
    n = _esc(name)
    return (f'<div class="pc" data-color="{n}"><span class="dot" style="background:var(--{n})"></span>'
            f'<span class="n">{n}</span><input type="color" aria-label="{n}: pick a color">'
            f'<input type="range" data-k="dl" min="-20" max="20" value="0" aria-label="{n}: lighter or darker">'
            f'<span class="v" data-v="dl">0</span>'
            f'<details class="more"><summary aria-label="More options for {n}">More</summary><div class="mx">'
            f'<label for="hex-{n}">hex</label><input type="text" id="hex-{n}" data-k="hex" maxlength="7" spellcheck="false" autocomplete="off">'
            f'<button type="button" data-k="reset">Reset color</button>'
            f'<label for="dc-{n}">more or less color</label><input type="range" id="dc-{n}" data-k="dc" min="-50" max="50" value="0">'
            f'<span class="v" data-v="dc">0</span></div></details><div class="pms"></div></div>\n')


def _role_row(pal: Palette, contract: str, role: str, base: str) -> str:
    key, var = f"{contract}.{role}", f"--{contract}-{role}"
    options = "".join(f"<option selected>{_esc(n)} (base)</option>" if n == base else f"<option>{_esc(n)}</option>"
                      for _, names in palettepage.GROUPS for n in names)
    return (f'<div class="pr" data-role="{_esc(key)}"><span class="dot" style="background:var({var})"></span>'
            f'<label class="n" for="role-{contract}-{role}">{_esc(role)}</label>'
            f'<select id="role-{contract}-{role}">{options}</select><div class="pms"></div></div>\n')


def panel(pal: Palette) -> str:
    """The edit panel, hidden until the script shows it: with scripts off the page stays the reference it is."""
    views = "".join(f'<option value="{v}">{label}</option>' for v, label in _VIEWS)
    out = ['<aside class="panel" id="play" aria-labelledby="play-title" hidden>\n<h2 id="play-title">Edit</h2>\n'
           '<p class="lead">Try changes here. The base palette stays as it is. '
           '<a class="jump" href="#demo">See them in the demo</a></p>\n'
           '<div class="pv"><button type="button" id="play-base" aria-pressed="false">Show base</button>'
           f'<label for="play-view">View as</label><select id="play-view">{views}</select></div>\n'
           '<details class="sec" open><summary>Colors <span data-count="colors"></span></summary>\n']
    out.append('<div class="pch" aria-hidden="true"><span></span><span>color</span><span></span><span>lightness</span><span></span><span></span></div>\n')
    out += [_color_row(name) for _, names in palettepage.GROUPS for name in names]
    out.append('<div class="pm-list"></div>\n</details>\n')
    for contract, roles in pal.roles.items():
        title = palettepage.FAMILIES[contract]
        out.append(f'<details class="sec"><summary>{_esc(title[:1].upper() + title[1:])} '
                   f'<span data-count="{contract}"></span></summary>\n')
        out += [_role_row(pal, contract, role, base) for role, base in roles.items()]
        out.append("</details>\n")
    out.append('<details class="sec"><summary>Tint strength <span data-count="tints"></span></summary>\n')
    for name, label in _TINT_LABELS:
        value = round(pal.tints[name] * 100)
        out.append(f'<div class="pt" data-at="tint.{name}"><label for="tint-{name}">{label}</label>'
                   f'<input type="range" id="tint-{name}" data-tint="{name}" min="0" max="40" value="{value}">'
                   f'<span class="v">{value} %</span><div class="pms"></div></div>\n')
    out.append('</details>\n<details class="sec"><summary>Your changes</summary>\n<pre id="play-out"></pre>\n</details>\n'
               '<div class="pfoot"><p id="play-count"></p>'
               '<button type="button" id="play-undo" disabled>Undo</button>'
               '<button type="button" id="play-copy">Copy as text</button>'
               '<button type="button" id="play-reset">Reset all</button>'
               '<p id="play-status" aria-live="polite"></p></div>\n</aside>\n')
    return "".join(out)


_GRAY = (0.2126, 0.7152, 0.0722)


def filters() -> str:
    """The demo seen in grayscale and under the three simulations `cvd` computes, as SVG filters on linear RGB."""
    def matrix(rows) -> str:
        return "  ".join(" ".join(f"{v:g}" for v in row) + " 0 0" for row in rows) + "  0 0 0 1 0"
    kinds = [("grayscale", (_GRAY, _GRAY, _GRAY)), *cvd.MATRICES.items()]
    body = "".join(f'<filter id="cvd-{kind}" color-interpolation-filters="linearRGB">'
                   f'<feColorMatrix type="matrix" values="{matrix(rows)}"/></filter>' for kind, rows in kinds)
    return f'<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">{body}</svg>\n'


# Everything sits under `body.play`, which only the script sets: with scripts off nothing here applies.
PLAY_CSS = """
body.play .page { max-width: 1640px; }
body.play .panel { display: block; margin-top: 32px; max-height: 80vh; overflow-y: auto; background: var(--ui-surface); border: 1px solid var(--ui-border_strong); border-radius: 8px; font-size: .8125rem; }
@media (min-width: 1100px) {
  body.play .page { display: grid; grid-template-columns: minmax(0, 1fr) 372px; column-gap: 40px; align-items: start; }
  body.play .page > header, body.play .page > main, body.play .page > footer { grid-column: 1; }
  body.play .panel { grid-column: 2; grid-row: 1 / span 3; position: sticky; top: 16px; margin-top: 0; max-height: calc(100vh - 80px); }
}
@media (min-width: 1100px) and (max-width: 1499px) { body.play .ansi-row { grid-template-columns: repeat(4, minmax(0, 1fr)); } }
body.play .panel h2 { font-size: .9375rem; margin: 0; padding: 12px 14px 0; }
body.play .panel .lead { margin: 2px 14px 10px; color: var(--ui-text_secondary); }
body.play .jump { display: inline-block; padding: 4px 0; }
@media (min-width: 1100px) { body.play .jump { display: none; } }
body.play .panel summary { cursor: pointer; }
body.play .panel button, body.play .panel select, body.play .panel input[type=text] { background: var(--ui-chrome); color: var(--ui-text); border: 1px solid var(--ui-border_strong); border-radius: 4px; padding: 2px 8px; font: inherit; }
body.play .panel button { cursor: pointer; }
body.play .panel button:hover:not(:disabled), body.play .panel select:hover, body.play .panel input[type=text]:hover { border-color: var(--ui-text_secondary); }
body.play .panel summary:hover { color: var(--ui-text); }
body.play .panel button[aria-pressed=true] { border-color: var(--ui-text_secondary); color: var(--page-emphasis); }
body.play .panel input[type=range] { width: 100%; height: 24px; margin: 0; accent-color: var(--ui-text_secondary); }
body.play .panel input[type=color] { width: 32px; height: 24px; padding: 0; border: 1px solid var(--ui-border); border-radius: 4px; background: none; }
body.play .panel input.error { border-color: var(--diag-error); }
body.play .panel .dot { display: block; width: 16px; height: 16px; border-radius: 3px; border: 1px solid var(--ui-border_strong); }
body.play .panel .n { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
body.play .panel .v { text-align: right; color: var(--ui-text_secondary); font-variant-numeric: tabular-nums; white-space: nowrap; }
body.play .pv { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 0 14px 12px; }
body.play .pv label { margin-left: auto; color: var(--ui-text_secondary); }
body.play .sec { border-top: 1px solid var(--ui-border_strong); }
body.play .sec > summary { padding: 8px 14px; color: var(--ui-text_secondary); font-weight: 600; }
body.play .sec > summary span { float: right; font-weight: 400; font-family: var(--mono); font-size: .75rem; }
body.play .sec[open] { padding-bottom: 8px; }
body.play .pc { display: grid; grid-template-columns: 16px 84px 32px minmax(0, 1fr) 30px 44px; gap: 2px 8px; align-items: center; padding: 3px 14px; font-family: var(--mono); font-size: .75rem; }
body.play .pc .more > summary { list-style: none; text-align: center; color: var(--ui-text_secondary); padding: 3px 0; }
body.play .pc .more > summary::-webkit-details-marker { display: none; }
body.play .pc .more[open] { grid-column: 1 / -1; position: relative; }
body.play .pc .more[open] > summary { position: absolute; top: 0; right: 0; width: 44px; text-align: right; }
body.play .mx { display: grid; grid-template-columns: 6.5em minmax(0, 1fr) auto; gap: 6px 8px; align-items: center; padding: 0 52px 6px 8px; }
body.play .mx label { color: var(--ui-text_secondary); }
body.play .pr { display: grid; grid-template-columns: 16px minmax(0, 1fr) 168px; gap: 2px 8px; align-items: center; padding: 3px 14px; font-family: var(--mono); font-size: .75rem; }
body.play .pr select { width: 100%; }
body.play .pt { display: grid; grid-template-columns: 128px minmax(0, 1fr) 44px; gap: 8px; align-items: center; padding: 3px 14px; }
body.play .pch { display: grid; grid-template-columns: 16px 84px 32px minmax(0, 1fr) 30px 44px; gap: 2px 8px; padding: 0 14px 2px; font-family: var(--mono); font-size: .75rem; color: var(--ui-text_secondary); }
body.play .pch span:nth-child(4) { grid-column: 4; }
body.play .pc.changed .n, body.play .pr.changed .n { color: var(--page-emphasis); }
body.play .pc.changed .n::after, body.play .pr.changed .n::after { content: " \\2022"; }
body.play .pms, body.play .pm-list { grid-column: 1 / -1; }
body.play .pms:empty, body.play .pm-list:empty { display: none; }
body.play .pm-list { padding: 4px 14px 0; }
body.play .pm { margin: 2px 0 4px; padding: 4px 8px; border-radius: 4px; font-family: var(--sans); font-size: .75rem; line-height: 1.4; }
body.play .pm.error { background: var(--wash-error); color: var(--diag-error); }
body.play .pm.warning { background: var(--wash-warning); color: var(--diag-warning); }
body.play .panel pre { margin: 0 14px 6px; padding: 8px 10px; max-height: 280px; overflow: auto; background: var(--ui-bg); border: 1px solid var(--ui-border_strong); border-radius: 4px; font: .75rem/1.45 var(--mono); white-space: pre-wrap; overflow-wrap: anywhere; }
body.play .pfoot { position: sticky; bottom: 0; padding: 10px 14px 12px; background: var(--fixed-bg); color: var(--fixed-text); border-top: 1px solid var(--fixed-border); }
body.play .pfoot p { margin: 0 0 8px; font-family: var(--mono); font-size: .75rem; }
body.play .pfoot p:last-child { margin: 8px 0 0; }
body.play .pfoot p:empty { display: none; }
body.play .pfoot button { margin: 0 6px 0 0; background: var(--fixed-bg); color: var(--fixed-text); border: 1px solid var(--fixed-border); border-radius: 4px; padding: 3px 10px; font: inherit; cursor: pointer; }
body.play .pfoot button:hover:not(:disabled) { border-color: var(--fixed-text); }
body.play .pfoot button:disabled { border-style: dashed; cursor: default; }
body.play .pfoot :focus-visible { outline: 1px solid var(--fixed-text); outline-offset: 2px; }
body.play .was { margin-right: 6px; text-decoration: line-through; color: var(--ui-text_secondary); }
"""


def script() -> str:
    """The page's one script: the color math, then the wiring."""
    here = Path(__file__).resolve().parent
    return "\n".join((here / name).read_text(encoding="utf-8") for name in ("play_core.js", "play_ui.js"))


def data_block(pal: Palette) -> str:
    """The data as JSON for a `<script type="application/json">`; `<` is escaped so no text can close the element."""
    return json.dumps(data(pal), sort_keys=True, separators=(",", ":")).replace("<", "\\u003c")
