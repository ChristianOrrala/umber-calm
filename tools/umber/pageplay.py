"""The palette page's edit panel: the data its script reads, the panel, the color-vision filters and the script.

Every threshold comes from the base palette here, at build time, so the page's guidance follows the palette file.
The script (play_core.js, play_ui.js beside this module) holds no color: it reads the base from the page's variables.
"""
from __future__ import annotations

from . import color, palettepage, readability
from .palette import Palette

# One template per finding; placeholders are filled by the script. Mechanism only: what the eye sees, never an outcome.
MESSAGES: dict[str, str] = {
    "floor": "{name} is {value}, the floor is {floor}",
    "too_bright": ("{name} is {value} on the background, brighter than text_bright in the base ({high}). "
                   "Very bright text on a dark background tends to glow at its edges."),
    "uneven": "{name} is at {value}; the other accents sit between {low} and {high}. One loud accent pulls the eye from the rest.",
    "too_saturated": ("{name} has a chroma of {value}, above {high} (15 % past the most saturated base accent). "
                      "Strong color on a dark background looks louder than its contrast says."),
    "bg_too_dark": ("bg has a lightness of {value}, darker than bg_dim in the base ({floor}). A larger jump between "
                    "background and text makes the eye adapt again each time it moves between them."),
    "too_close": "{name} and {other} are {value} apart; the closest base pair is {low}. Colors this close are hard to tell apart.",
    "red_elsewhere": "{role} uses red. In Umber Calm red only means errors and deletions, so anything red reads as a problem.",
    "focus_shared": ("{role} also uses {name}, the focus color. In Umber Calm the focus color only marks where you are, "
                     "so a second use competes with it."),
}

RESERVED = {"red_roles": ["diag.error", "diag.diff_delete"], "focus_roles": ["ui.focus", "term.cursor"]}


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
        "max_chroma": 1.15 * max(_chroma(hx) for hx in accents),
        "bg_min_l": color._oklab(pal.colors["bg_dim"])[0],
        "min_delta_e": min(color.delta_e_ok(a, b) for i, a in enumerate(accents) for b in accents[i + 1:]),
    }


def _chroma(hx: str) -> float:
    _, a, b = color._oklab(hx)
    return (a * a + b * b) ** 0.5


def data(pal: Palette) -> dict:
    """What the script needs besides the colors, which it reads from the page's variables."""
    return {
        "release": pal.meta["release"],
        "groups": [[title, list(names)] for title, names in palettepage.GROUPS],
        "roles": pal.roles,
        "tints": pal.tints,
        "pairs": [list(p) for p in readability.PAIRS],
        "blends": [[var, *spec.split(":")[1:]] for var, spec in palettepage.BLENDS],
        "states": [[s.label, s.bg, s.fg] for s in palettepage._STATE_SPECS],
        "accents": list(readability.ACCENTS),
        "thresholds": thresholds(pal),
        "reserved": RESERVED,
        "messages": MESSAGES,
        "families": palettepage.FAMILIES,
    }
