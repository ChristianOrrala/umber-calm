import base64, json, math, plistlib, re, tempfile, tomllib, unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch
from tests import portformats as pf
from tests.helpers import REPO, load_real_palette
from umber import buildcmd, color, moshi, outputs, qr, readability, registry, structure
from umber.palette import ANSI_SLOTS

P = load_real_palette()
HEX = r"#[0-9A-F]{6}"

def setUpModule():
    buildcmd.build(REPO)

def out(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")

def lines(rel: str, comment: str) -> list[tuple[int, str]]:
    """Non-empty, non-comment lines with their line numbers, for structural checks."""
    return [(n, line) for n, line in enumerate(out(rel).splitlines(), 1)
            if line.strip() and not line.lstrip().startswith(comment)]

def port(pid: str) -> registry.Port:
    return next(p for p in registry.load_ports(REPO / "ports.toml") if p.id == pid)

def composite(value: str, base: str) -> str:
    """The solid color an app draws for `value` (#RRGGBB or #RRGGBBAA) over `base`."""
    alpha = Fraction(int(value[7:9], 16), 255) if len(value) == 9 else Fraction(1)
    return color.blend(value[:7], base, alpha)

class LaunchTerminalPorts(unittest.TestCase):
    def test_wezterm(self):
        data = tomllib.loads(out("ports/wezterm/umber-calm.toml"))
        colors = data["colors"]
        self.assertEqual(colors["background"], P.colors["bg"])
        self.assertEqual([len(colors["ansi"]), len(colors["brights"])], [8, 8])
        self.assertEqual(colors["brights"][0], P.ansi["bright_black"])
        self.assertEqual(colors["tab_bar"]["active_tab"]["fg_color"], P.colors["orange"])
        self.assertEqual(data["metadata"]["name"], "Umber Calm")
        for value in [v for v in colors.values() if isinstance(v, str)] + colors["ansi"] + colors["brights"]:
            self.assertRegex(value, f"^{HEX}$")

    def test_tmux(self):
        text = out("ports/tmux/umber-calm.tmux")
        c = {k: v.lower() for k, v in P.colors.items() if isinstance(v, str)}
        self.assertIn(f'set -g pane-active-border-style "fg={c["orange"]}"', text)
        self.assertIn(f'set -g pane-border-style "fg={c["inactive"]}"', text)
        self.assertIn(f'set -g clock-mode-colour "{c["text"]}"', text)
        self.assertNotIn(f'set -g clock-mode-colour "{c["orange"]}"', text)
        hex_lower = r"#[0-9a-f]{6}"
        style = rf'(fg|bg)={hex_lower}(,(fg|bg)={hex_lower})?(,bold)?'
        for n, line in lines("ports/tmux/umber-calm.tmux", "#"):
            self.assertRegex(line, rf'^set -g [a-z-]+ "({style}|{hex_lower})"$', f"line {n}")

    def test_tmux_hex_survives_format_expansion(self):
        """tmux expands styles as formats (#{E:mode-style} for the copy-mode selection, message and status formats),
        where #D is the pane id and #F the window flags: fg=#D6C9B6 becomes fg=%46C9B6. Lowercase hex is left alone."""
        body = "".join(line for _, line in lines("ports/tmux/umber-calm.tmux", "#"))
        self.assertNotRegex(body, r"#[0-9A-Fa-f]*[A-F]")

    def test_zellij(self):
        """Zellij 0.45.1 component theme: the focused pane frame is ui.focus (spec §5.2), set explicitly."""
        theme = pf.zellij_components(out("ports/zellij/umber-calm.kdl"))
        self.assertEqual(set(theme), set(pf.ZELLIJ_COMPONENTS))
        for name, values in theme.items():
            keys = pf.ZELLIJ_PLAYERS if name == "multiplayer_user_colors" else pf.ZELLIJ_STYLE_KEYS
            self.assertEqual(list(values), list(keys), name)
            for value in values.values():
                self.assertRegex(value, f"^{HEX}$", name)
        focus = P.resolve("ui.focus")
        self.assertEqual(theme["frame_selected"]["base"], focus)
        self.assertEqual(theme["frame_highlight"]["base"], focus)
        self.assertEqual(theme["ribbon_selected"]["background"], focus)
        self.assertNotEqual(theme["frame_unselected"]["base"], focus)
        uses_focus = {name for name, values in theme.items() if focus in values.values()}
        self.assertEqual(uses_focus, {"frame_selected", "frame_highlight", "ribbon_selected"},
                         "focus marks where the user is, never decoration")
        self.assertEqual(port("zellij").target_version, "0.45.1")

    def test_herdr(self):
        """Herdr TUI 0.9.1: every [theme.custom] token set; orange only on accent; the text ladder measured on its rows."""
        data = tomllib.loads(out("ports/herdr/umber-calm.toml"))
        self.assertEqual(set(data), {"theme"})
        self.assertEqual(data["theme"]["name"], "terminal")
        custom = data["theme"]["custom"]
        known = pf.keys_in((REPO / "tests/fixtures/herdr-0.9.1-theme-keys.txt").read_text(encoding="utf-8"))
        self.assertEqual(set(custom), known)
        for value in custom.values():
            self.assertRegex(value, f"^{HEX}$")
        focus = P.resolve("ui.focus")
        self.assertEqual({k for k, v in custom.items() if v == focus}, {"accent"},
                         "focus marks where the user is, never decoration (peach is not focus)")
        self.assertEqual({k for k, v in custom.items() if v == P.resolve("diag.error")}, {"red"})
        rows = ("panel_bg", "sidebar_bg", "active_row_bg")
        for bg in rows + ("selection_bg",):
            self.assertGreaterEqual(color.contrast(custom["text"], custom[bg]), 4.5, f"text on {bg}")
        for fg in ("subtext0", "mauve", "green"):  # labels, the branch name and the ahead count are text on every row
            for bg in rows:
                self.assertGreaterEqual(color.contrast(custom[fg], custom[bg]), 4.5, f"{fg} on {bg}")
        for fg in ("yellow", "red", "blue", "teal"):  # agent-state marks: text on panels, marks (3:1) on the active row
            for bg in rows[:2]:
                self.assertGreaterEqual(color.contrast(custom[fg], custom[bg]), 4.5, f"{fg} on {bg}")
            self.assertGreaterEqual(color.contrast(custom[fg], custom["active_row_bg"]), 3.0, f"{fg} mark on active_row_bg")
        for fg in ("overlay0", "overlay1"):
            for bg in ("panel_bg", "sidebar_bg"):
                self.assertGreaterEqual(color.contrast(custom[fg], custom[bg]), 4.5, f"{fg} on {bg}")
            self.assertGreaterEqual(color.contrast(custom[fg], custom["surface0"]), 3.0, f"{fg} on surface0 (dim tier)")
        self.assertNotEqual(custom["active_row_bg"], custom["selection_bg"], "navigate cursor distinct from the active row")
        self.assertEqual(port("herdr").target_version, "0.9.1")
        self.assertEqual(port("herdr").name, "Herdr TUI")
        self.assertEqual(port("herdr").docs, "https://herdr.dev/tui/docs/configuration/")

    def test_starship(self):
        data = tomllib.loads(out("ports/starship/umber-calm.toml"))
        pal = data["palettes"]["umber_calm"]
        self.assertEqual(pal["text"], P.colors["text"])
        for value in pal.values():
            self.assertRegex(value, f"^{HEX}$")

class ClaudeCodePort(unittest.TestCase):
    def test_overrides(self):
        data = json.loads(out("ports/claude-code/umber-calm.json"))
        self.assertEqual(data["base"], "dark-ansi")
        o = data["overrides"]
        self.assertEqual(o["composerSidebarBackground"], P.colors["surface"])
        self.assertEqual(o["selectionBg"], P.resolve("ui.selection_bg"), "dark-ansi selects in solid ANSI blue")
        band = P.colors["bg_dim"]
        self.assertEqual(band, "#1A1917")
        for key in ("userMessageBackground", "userMessageBackgroundHover", "bashMessageBackgroundColor",
                    "memoryBackgroundColor"):
            self.assertEqual(o[key], band, f"{key}: everything the owner types sits a step darker than the transcript")
        for value in o.values():
            self.assertRegex(value, f"^{HEX}$")

    # Claude Code's diff view rounds every theme color to the xterm 256-color set, on a truecolor terminal too
    # (2.1.319: #303127 and #372B27 drew as #303030, #B9C684 as #AFD787, #EC9A8C as #FF8787). Left unset, dark-ansi
    # names terminal colors, which the Umber Calm terminal paints exactly, and draws no row band.
    DIFF_KEYS = {"diffAdded", "diffRemoved", "diffAddedDimmed", "diffRemovedDimmed", "diffAddedWord", "diffRemovedWord"}

    def test_every_theme_color_is_set(self):
        """dark-ansi names terminal colors; set all but the diff colors, so the rest does not depend on the terminal."""
        o = json.loads(out("ports/claude-code/umber-calm.json"))["overrides"]
        known = pf.keys_in((REPO / "tests/fixtures/claude-code-2.1.319-theme-keys.txt").read_text(encoding="utf-8"))
        self.assertTrue(self.DIFF_KEYS <= known)
        self.assertEqual(set(o), known - self.DIFF_KEYS)
        allowed = set(P.colors.values()) | set(P.ansi.values()) | readability.measured_blends(P)
        self.assertFalse({k: v for k, v in o.items() if v not in allowed}, "a color outside the palette")

    def test_color_means_something(self):
        """The owner's picks (2026-11-08): every color has a meaning or helps reading; red marks errors and deletions,
        orange the active mode, plus two picks by the owner (the mascot and agents he colors orange)."""
        o = json.loads(out("ports/claude-code/umber-calm.json"))["overrides"]
        c, a = P.colors, P.ansi
        reds = {k for k, v in o.items() if v in (c["red"], a["bright_red"])}
        self.assertEqual(reds, {"error", "red_FOR_SUBAGENTS_ONLY"})
        oranges = {k for k, v in o.items() if v == c["orange"]}
        self.assertEqual(oranges, {"autoAccept", "clawd_body", "orange_FOR_SUBAGENTS_ONLY"})
        self.assertEqual(o["permission"], c["yellow"], "permission prompts: gold, not pale blue (inline code ignores custom themes)")
        self.assertEqual(o["claude"], c["subtle"])
        self.assertEqual(o["inactive"], P.resolve("ui.text_secondary"))
        self.assertEqual(o["subtle"], P.resolve("ui.border"))
        self.assertNotEqual(o["purple_FOR_SUBAGENTS_ONLY"], o["pink_FOR_SUBAGENTS_ONLY"])
        rainbow = {o[f"rainbow_{h}"] for h in ("red", "orange", "yellow", "green", "blue", "indigo", "violet")}
        self.assertEqual(rainbow, {o["effortUltra"]}, "the ultrathink rainbow is one color, the Ultracode one")
        for key in [k for k in o if "Shimmer" in k or k.endswith("_shimmer")]:
            base = key.replace("Shimmer", "").replace("_shimmer", "")
            self.assertNotEqual(o[key], o[base], f"{key}: the sweep must differ from {base} to show")

    def test_text_colors_are_readable(self):
        o = json.loads(out("ports/claude-code/umber-calm.json"))["overrides"]
        backgrounds = {"userMessageBackground", "userMessageBackgroundHover", "bashMessageBackgroundColor",
                       "memoryBackgroundColor", "composerSidebarBackground", "selectionBg", "clawd_background",
                       "inverseText"}
        structure = {"subtle": 2.2, "promptBorder": 3.0, "rate_limit_empty": 3.0}  # borders and tracks, not text
        for key, value in o.items():
            if key in backgrounds:
                continue
            floor = structure.get(key, 4.5)
            self.assertGreaterEqual(color.contrast(value, P.colors["bg"]), floor, key)
        for key in backgrounds - {"inverseText"}:
            self.assertGreaterEqual(color.contrast(P.colors["text"], o[key]), 4.5, key)

    def test_target_version_is_an_exact_build(self):
        self.assertRegex(port("claude-code").target_version, r"^\d+\.\d+\.\d+$")

# Backgrounds VS Code draws behind code or UI text (composited over the editor background), with the minimum contrast for
# `muted` on each (spec §4.4: panels 4.5, E3 highlights 3.0). `text` must reach 4.5 on all of them.
VSCODE_TEXT_BACKGROUNDS = {
    "editor.lineHighlightBackground": 4.5, "editor.selectionBackground": 3.0,
    "editor.inactiveSelectionBackground": 3.0, "editor.selectionHighlightBackground": 3.0,
    "editor.findMatchHighlightBackground": 3.0, "editor.wordHighlightBackground": 3.0,
    "editor.wordHighlightStrongBackground": 3.0, "editor.hoverHighlightBackground": 3.0,
    "editor.linkedEditingBackground": 3.0, "editor.findRangeHighlightBackground": 3.0,
    "editor.rangeHighlightBackground": 3.0, "editor.snippetTabstopHighlightBackground": 3.0,
    "editor.stackFrameHighlightBackground": 3.0, "editor.focusedStackFrameHighlightBackground": 3.0,
    "diffEditor.insertedLineBackground": 3.0, "diffEditor.removedLineBackground": 3.0,
    "inlineEdit.originalBackground": 3.0, "inlineEdit.modifiedBackground": 3.0,
    "merge.currentHeaderBackground": 3.0, "merge.incomingHeaderBackground": 3.0,
    "merge.currentContentBackground": 3.0, "merge.incomingContentBackground": 3.0,
    "mergeEditor.conflictingLines.background": 3.0, "testing.coveredBackground": 3.0, "testing.uncoveredBackground": 3.0,
    "editorInlayHint.background": 4.5, "peekViewEditor.background": 4.5, "editorHoverWidget.background": 4.5,
    "editorSuggestWidget.background": 4.5, "menu.background": 4.5, "quickInput.background": 4.5,
    "keybindingLabel.background": 4.5, "debugToolBar.background": 4.5, "textCodeBlock.background": 4.5,
    "menu.selectionBackground": 3.0, "quickInputList.focusBackground": 3.0, "inputOption.activeBackground": 3.0,
    "toolbar.hoverBackground": 3.0, "inputValidation.errorBackground": 3.0, "inputValidation.warningBackground": 3.0,
    "inputValidation.infoBackground": 3.0, "debugExceptionWidget.background": 3.0, "debugView.exceptionLabelBackground": 3.0,
    "peekViewResult.selectionBackground": 3.0, "button.secondaryHoverBackground": 2.0,
}
# Keys that may be orange: where the user is (docs/style-guide.md, Interface: focus).
VSCODE_FOCUS_KEYS = {"focusBorder", "editorCursor.foreground", "tab.activeBorderTop", "activityBar.activeBorder",
                     "activityBarTop.activeBorder", "panelTitle.activeBorder", "list.focusOutline", "terminalCursor.foreground"}

class VSCodePort(unittest.TestCase):
    def setUp(self):
        self.theme = json.loads(out("ports/vscode/themes/umber-calm-color-theme.json"))
        self.c = self.theme["colors"]

    def rule(self, scope: str) -> dict:
        return next(t["settings"] for t in self.theme["tokenColors"] if scope in t["scope"])

    def test_theme_and_manifest(self):
        c = self.c
        self.assertEqual(c["editor.background"], P.colors["bg"])
        self.assertEqual(c["editor.selectionBackground"], P.colors["overlay"])
        self.assertEqual(c["editorCursor.foreground"], P.colors["orange"])
        self.assertEqual(self.rule("keyword")["foreground"], P.colors["yellow"])
        pkg = json.loads(out("ports/vscode/package.json"))
        self.assertEqual(pkg["version"], P.meta["release"])
        self.assertEqual(pkg["contributes"]["themes"][0]["path"], "./themes/umber-calm-color-theme.json")
        self.assertEqual(pkg["engines"]["vscode"], "^" + port("vscode").min_version)

    def test_style_guide_syntax_rules(self):
        """docs/style-guide.md: keyword operators are keywords, `=>` is an operator, const and readonly bindings and
        properties are variables, brackets are punctuation, built-in self is a built-in."""
        s = lambda role: P.resolve(f"syntax.{role}")
        for scope in ("keyword.operator.expression", "keyword.operator.new", "keyword.operator.logical.python"):
            self.assertEqual(self.rule(scope)["foreground"], s("keyword"), scope)
        self.assertEqual(self.rule("storage.type.function.arrow")["foreground"], s("operator"))
        for scope in ("variable.other.constant", "support.type.property-name", "meta.object-literal.key"):
            self.assertEqual(self.rule(scope)["foreground"], s("variable"), scope)
        self.assertEqual(self.theme["semanticTokenColors"]["variable.readonly"], s("variable"))
        self.assertEqual(self.rule("variable.other.enummember")["foreground"], s("constant"))
        self.assertEqual(self.rule("keyword.other.unit")["foreground"], s("constant"))
        self.assertEqual(self.rule("variable.parameter.function.language.special")["foreground"], s("builtin"))
        for n in range(1, 7):
            self.assertEqual(self.c[f"editorBracketHighlight.foreground{n}"], s("operator"), n)
        self.assertEqual(self.rule("markup.deleted")["foreground"], P.resolve("diag.diff_delete"))

    def test_current_match_is_solid_with_bg_text(self):
        """VS Code (checked in 1.139) paints the current match's text with editor.findMatchHighlightForeground and
        the other matches' text with editor.findMatchForeground, the reverse of what the names suggest."""
        self.assertEqual(self.c["editor.findMatchBackground"], P.resolve("diag.search"))
        self.assertEqual(self.c["editor.findMatchHighlightForeground"], P.colors["bg"])
        self.assertGreaterEqual(color.contrast(P.colors["bg"], P.resolve("diag.search")), 4.5)
        other = composite(self.c["editor.findMatchHighlightBackground"], P.colors["bg"])
        self.assertEqual(self.c["editor.findMatchForeground"], P.colors["text"])
        self.assertGreaterEqual(color.contrast(P.colors["text"], other), 4.5)

    def test_text_backgrounds_are_measured(self):
        bg = self.c["editor.background"]
        for key, muted_min in VSCODE_TEXT_BACKGROUNDS.items():
            drawn = composite(self.c[key], bg)
            self.assertGreaterEqual(color.contrast(P.colors["text"], drawn), 4.5, key)
            self.assertGreaterEqual(color.contrast(P.colors["muted"], drawn), muted_min, key)
        side, status = self.c["sideBar.background"], self.c["statusBar.background"]
        hover = composite(self.c["list.hoverBackground"], side)
        self.assertNotIn(hover, (side, self.c["list.activeSelectionBackground"]), "hovered rows show on the sidebar")
        self.assertGreaterEqual(color.contrast(P.colors["text"], hover), 4.5)
        self.assertGreaterEqual(color.contrast(P.colors["muted"], hover), 3.0, "E3")
        for key in ("statusBarItem.hoverBackground", "statusBarItem.activeBackground"):
            self.assertGreaterEqual(color.contrast(self.c["statusBar.foreground"], composite(self.c[key], status)), 3.0, key)
        for fg in ("descriptionForeground", "disabledForeground", "gitDecoration.ignoredResourceForeground",
                   "editorGhostText.foreground", "editor.placeholder.foreground", "list.deemphasizedForeground"):
            self.assertGreaterEqual(color.contrast(self.c[fg], side), 4.5, f"{fg} is readable on panels")

    def test_controls_and_focus_reach_3_to_1(self):
        """WCAG 1.4.11: focus indicators, control borders and icons reach 3:1 on bg and on panels."""
        for base in (P.colors["bg"], P.colors["surface"]):
            for key in ("focusBorder", "list.focusOutline", "input.border", "dropdown.border", "checkbox.border",
                        "inputOption.activeBorder", "icon.foreground", "editorGutter.foldingControlForeground"):
                self.assertGreaterEqual(color.contrast(composite(self.c[key], base), base), 3.0, f"{key} on {base}")

    def test_diff_lines_and_words_land_on_the_measured_tints(self):
        """VS Code emphasizes changed words, so whole lines take the light tint and words the full one (style guide)."""
        bg = P.colors["bg"]
        for line, word, role in (("diffEditor.insertedLineBackground", "diffEditor.insertedTextBackground", "diag.diff_add"),
                                 ("diffEditor.removedLineBackground", "diffEditor.removedTextBackground", "diag.diff_delete"),
                                 ("mergeEditor.change.background", "mergeEditor.change.word.background", "diag.diff_add")):
            drawn_line = composite(self.c[line], bg)
            self.assertEqual(drawn_line, color.blend(P.resolve(role), bg, P.tints["diag"]), line)
            drawn_word = composite(self.c[word], drawn_line)
            self.assertEqual(drawn_word, color.blend(P.resolve(role), bg, P.tints["diff"]), word)
            self.assertGreaterEqual(color.contrast(P.colors["muted"], drawn_word), 3.0, f"comments on {word} (E3)")

    def test_alpha_tints_equal_the_measured_tints(self):
        bg = P.colors["bg"]
        search = color.blend(P.resolve("diag.search"), bg, P.tints["search"])
        for key in ("editor.findMatchHighlightBackground", "peekViewResult.matchHighlightBackground"):
            self.assertEqual(composite(self.c[key], bg), search, key)

    def test_symbol_icons_follow_the_syntax_roles(self):
        """Breadcrumbs, outline and suggestions color symbol icons; VS Code's defaults are orange, purple and bright blue."""
        for key, role in (("classForeground", "syntax.type"), ("enumeratorForeground", "syntax.type"),
                          ("eventForeground", "syntax.function"), ("methodForeground", "syntax.function"),
                          ("fieldForeground", "syntax.variable"), ("enumeratorMemberForeground", "syntax.constant"),
                          ("moduleForeground", "syntax.namespace")):
            self.assertEqual(self.c[f"symbolIcon.{key}"], P.resolve(role), key)

    def test_orange_only_marks_focus_and_red_only_errors_and_deletions(self):
        focus, error = P.resolve("ui.focus"), P.resolve("diag.error")
        self.assertEqual({k for k, v in self.c.items() if v.upper().startswith(focus)}, VSCODE_FOCUS_KEYS)
        red = {k for k, v in self.c.items() if v.upper().startswith(error)}
        allowed = ("error", "Error", "deleted", "Deleted", "removed", "Removed", "delete", "unexpectedBracket",
                   "Deletions", "original", "Original", "changeBase", "uncovered", "Failed", "exception", "Exception",
                   "stopForeground", "disconnectForeground", "noMatchesOutline", "ansiRed")
        self.assertEqual({k for k in red if not any(a in k for a in allowed)}, set(), "red only marks errors and deletions")

    def test_keys_are_registered_vscode_colors(self):
        """Every color key is a VS Code 1.140 color: the workbench exposes each as --vscode-<id with dots as dashes>
        (fixture: the color variables VSCodium 1.140 emitted with this theme)."""
        known = pf.keys_in((REPO / "tests/fixtures/vscode-1.140-color-variables.txt").read_text(encoding="utf-8"))
        self.assertEqual(sorted(k for k in self.c if k.replace(".", "-") not in known), [])

# Kiro IDE 1.4.26 is Code OSS 1.131.0 (product.json vsCodeVersion); its CLI refuses extensions whose engines.vscode
# range that version does not satisfy.
KIRO_CODE_OSS = (1, 131, 0)
# Colors Kiro's agent chat, Agent Focus window and dialogs read; VS Code's defaults for them are cool grays and bright
# blue (kiro-ui-agent-chat style.css and the Agent Focus tokens in workbench.desktop.main.css).
KIRO_READS = ("icon.foreground", "progressBar.background", "problemsErrorIcon.foreground", "debugToolBar.background",
              "descriptionForeground", "disabledForeground", "toolbar.hoverBackground", "inputOption.activeBackground",
              "inputOption.activeForeground", "inputOption.hoverBackground", "editorWidget.background",
              "list.hoverBackground", "list.activeSelectionBackground", "list.warningForeground", "titleBar.activeBackground",
              "editorGutter.addedBackground", "editorGutter.deletedBackground", "diffEditor.insertedTextBackground",
              "diffEditor.removedTextBackground", "button.background", "button.foreground", "notificationsInfoIcon.foreground")

class KiroPort(unittest.TestCase):
    def test_ships_the_vscode_theme_unchanged(self):
        p = port("kiro")
        self.assertEqual(p.inputs, ("ports/vscode/themes/umber-calm-color-theme.json", "assets/marketplace/icon.png"))
        self.assertTrue(p.syntax_exempt)
        theme = json.loads(out("ports/vscode/themes/umber-calm-color-theme.json"))["colors"]
        for key in KIRO_READS:
            self.assertIn(key, theme)
        self.assertEqual(theme["inputOption.activeBorder"], P.colors["blue"], "Kiro's chat toggles draw their active border with it")

    def test_manifest_installs_on_kiro_1_4(self):
        pkg = json.loads(out("ports/kiro/package.json"))
        self.assertEqual((pkg["name"], pkg["publisher"], pkg["version"]), ("umber-calm-kiro", "ChristianOrrala", P.meta["release"]))
        # The packager puts inputs at the extension root, next to package.json.
        self.assertEqual(pkg["contributes"]["themes"], [{"label": "Umber Calm", "uiTheme": "vs-dark",
                                                         "path": "./umber-calm-color-theme.json"}])
        floor = tuple(int(x) for x in re.fullmatch(r"\^(\d+)\.(\d+)\.(\d+)", pkg["engines"]["vscode"]).groups())
        self.assertLessEqual(floor, KIRO_CODE_OSS)
        self.assertEqual(floor[0], KIRO_CODE_OSS[0])
        self.assertEqual(port("kiro").target_version, "1.4.26")

class KiroCrewPort(unittest.TestCase):
    """Kiro Crew 0.9.0 level-0 theme pack: every variable set, no derivation, measured text pairs on every fill."""
    def setUp(self):
        self.v = json.loads(out("ports/kiro-crew/variables.json"))["dark"]

    def drawn(self, key: str, over: str = "bg") -> str:
        return composite(self.v[key], P.colors[over])

    def test_manifest_and_dark_only(self):
        manifest = json.loads(out("ports/kiro-crew/theme.json"))
        self.assertEqual((manifest["formatVersion"], manifest["level"]), (1, 0))
        self.assertEqual((manifest["slug"], manifest["name"]), (P.meta["slug"], P.meta["name"]))
        data = json.loads(out("ports/kiro-crew/variables.json"))
        self.assertEqual(data["light"], data["dark"], "Umber Calm has no light variant")
        known = pf.keys_in((REPO / "tests/fixtures/kirocrew-0.9.0-theme-vars.txt").read_text(encoding="utf-8"))
        self.assertEqual(set(self.v), known)
        self.assertEqual(port("kiro-crew").target_version, "0.9.0")

    def test_focus_and_error_colors_are_reserved(self):
        focus, error = P.resolve("ui.focus"), P.resolve("diag.error")
        self.assertEqual({k for k, v in self.v.items() if v == focus}, {"--ring"}, "orange only marks keyboard focus")
        self.assertEqual({k for k, v in self.v.items() if v == error}, {"--danger", "--diff-del-text"})
        for key in ("--json-key", "--json-str", "--json-num", "--json-bool"):
            self.assertNotIn(self.v[key], (focus, error), key)

    def test_text_on_every_fill(self):
        """Text tokens on the fills Kiro Crew draws them on (composited over bg and surface where translucent)."""
        for fill in ("--bg", "--bg-accent", "--bg-elevated", "--card", "--panel", "--panel-strong", "--chrome"):
            self.assertGreaterEqual(color.contrast(self.v["--text"], self.v[fill]), 4.5, fill)
            self.assertGreaterEqual(color.contrast(self.v["--accent"], self.v[fill]), 4.5, f"accent text on {fill}")
            for fg in ("--muted", "--muted-strong"):
                self.assertGreaterEqual(color.contrast(self.v[fg], self.v[fill]), 4.5, f"{fg} on {fill}")
        for over in ("bg", "surface"):
            for fill in ("--bg-hover", "--card-hl"):
                self.assertGreaterEqual(color.contrast(self.v["--text"], self.drawn(fill, over)), 4.5, f"{fill}/{over}")
                self.assertGreaterEqual(color.contrast(self.v["--muted"], self.drawn(fill, over)), 3.0, f"{fill}/{over} (E3)")
        for fill in ("--accent-subtle", "--aim-subtle"):  # selection, selected rows and agent tints: the overlay
            self.assertEqual(self.v[fill], P.resolve("ui.selection_bg"), fill)
            self.assertGreaterEqual(color.contrast(self.v["--text-strong"], self.v[fill]), 4.5, fill)
        self.assertGreaterEqual(color.contrast(self.v["--accent"], self.v["--accent-subtle"]), 4.5)
        self.assertGreaterEqual(color.contrast(self.v["--aim"], self.v["--aim-subtle"]), 4.5)

    def test_status_fills_and_tints(self):
        for fill in ("--accent", "--accent-hover", "--ok", "--warn", "--danger", "--info", "--aim"):
            fg = self.v.get(f"{fill}-fg", self.v["--accent-fg"])
            self.assertGreaterEqual(color.contrast(fg, self.v[fill]), 4.5, f"{fill}-fg on {fill}")
        self.assertGreaterEqual(color.contrast(self.v["--muted-fg"], self.v["--muted"]), 4.5)
        bg = P.colors["bg"]
        for tint, role in (("--ok-subtle", "diag.ok"), ("--warn-subtle", "diag.warning"), ("--danger-subtle", "diag.error"),
                           ("--clarify-subtle", "diag.warning"), ("--diff-add", "diag.diff_add"),
                           ("--diff-del", "diag.diff_delete"), ("--diff-hunk", "diag.diff_change")):
            self.assertEqual(self.v[tint], color.blend(P.resolve(role), bg, P.tints["diag"]), tint)
            self.assertGreaterEqual(color.contrast(P.resolve(role), self.v[tint]), 4.5, f"{role} on {tint}")
            self.assertGreaterEqual(color.contrast(self.v["--text"], self.v[tint]), 4.5, f"text on {tint}")
        for text, fill in (("--diff-add-text", "--diff-add"), ("--diff-del-text", "--diff-del"),
                           ("--diff-hunk-text", "--diff-hunk")):
            self.assertGreaterEqual(color.contrast(self.v[text], self.v[fill]), 4.5, f"{text} on {fill}")

    def test_control_borders_reach_3_to_1_on_the_page(self):
        """Kiro Crew draws inputs, dropdowns and card outlines with --border (measured in 0.9.0), so it meets WCAG 1.4.11
        on the page background; the stronger steps stay stronger."""
        self.assertGreaterEqual(color.contrast(self.v["--border"], self.v["--bg"]), 3.0)
        steps = [color.contrast(self.v[k], self.v["--bg"]) for k in ("--border", "--border-strong", "--border-hover")]
        self.assertEqual(steps, sorted(steps))

    def test_terminal_hues_match_the_ansi_slots(self):
        """Kiro Crew reads ANSI red, green, yellow and blue from the status colors, magenta and cyan from --term-*."""
        a = P.ansi
        self.assertEqual([self.v[k] for k in ("--danger", "--ok", "--warn", "--info", "--term-magenta", "--term-cyan")],
                         [a["red"], a["green"], a["yellow"], a["blue"], a["magenta"], a["cyan"]])

WT_KEYS = {"name", "background", "foreground", "cursorColor", "selectionBackground", "black", "red", "green",
           "yellow", "blue", "purple", "cyan", "white", "brightBlack", "brightRed", "brightGreen", "brightYellow",
           "brightBlue", "brightPurple", "brightCyan", "brightWhite"}
FZF_KEYS = {"fg", "bg", "hl", "fg+", "bg+", "hl+", "info", "prompt", "pointer", "marker", "spinner", "header",
            "border", "gutter"}

class CoreTerminalPorts(unittest.TestCase):
    def test_alacritty(self):
        data = tomllib.loads(out("ports/alacritty/umber-calm.toml"))
        c = data["colors"]
        self.assertEqual(c["primary"]["background"], P.colors["bg"])
        self.assertEqual(c["bright"]["black"], P.ansi["bright_black"])
        self.assertEqual(len(c["normal"]), 8)
        self.assertEqual(len(c["bright"]), 8)
        match, focused = c["search"]["matches"], c["search"]["focused_match"]
        self.assertEqual(match["background"], color.blend(P.resolve("diag.search"), P.colors["bg"], P.tints["search"]))
        self.assertGreaterEqual(color.contrast(focused["foreground"], focused["background"]), 4.5)

    def test_kitty_and_ghostty(self):
        self.assertIn(f"color8 {P.ansi['bright_black']}", out("ports/kitty/umber-calm.conf"))
        for n, line in lines("ports/kitty/umber-calm.conf", "#"):
            self.assertRegex(line, rf"^[a-z0-9_]+ {HEX}$", f"kitty line {n}")
        self.assertIn(f"palette = 8={P.ansi['bright_black']}", out("ports/ghostty/umber-calm"))
        slots = []
        for n, line in lines("ports/ghostty/umber-calm", "#"):
            m = re.fullmatch(rf"([a-z-]+) = (?:(\d+)=)?({HEX})", line)
            self.assertIsNotNone(m, f"ghostty line {n}: {line}")
            if m.group(1) == "palette":
                slots.append(int(m.group(2)))
        self.assertEqual(slots, list(range(16)))

    def test_iterm2_float_channels(self):
        data = plistlib.loads((REPO / "ports/iterm2/Umber Calm.itermcolors").read_bytes())
        bg = data["Background Color"]
        self.assertAlmostEqual(bg["Red Component"], 0x20 / 255, places=5)
        self.assertEqual(sorted(k for k in data if k.startswith("Ansi ")), sorted(f"Ansi {i} Color" for i in range(16)))
        for key, value in data.items():
            self.assertEqual(value["Color Space"], "sRGB", key)
            for channel in ("Red Component", "Green Component", "Blue Component"):
                self.assertTrue(0.0 <= value[channel] <= 1.0, key)

    def test_windows_terminal(self):
        data = json.loads(out("ports/windows-terminal/umber-calm.json"))
        self.assertEqual(set(data), WT_KEYS)
        self.assertEqual(data["purple"], P.ansi["magenta"])
        self.assertEqual(data["brightBlack"], P.ansi["bright_black"])
        for key in WT_KEYS - {"name"}:
            self.assertRegex(data[key], f"^{HEX}$", key)

    def test_xresources(self):
        text = out("ports/xresources/umber-calm.Xresources")
        self.assertIn(f"*.color8: {P.ansi['bright_black']}", text)
        self.assertIn(f"*.highlightColor: {P.resolve('term.selection_bg')}", text)
        self.assertIn("xresources patch", text)
        colors = []
        for n, line in lines("ports/xresources/umber-calm.Xresources", "!"):
            m = re.fullmatch(rf"(\*\.|XTerm\*)([A-Za-z0-9]+): ({HEX}|true)", line)
            self.assertIsNotNone(m, f"Xresources line {n}: {line}")
            if m.group(2).startswith("color"):
                colors.append(int(m.group(2)[5:]))
        self.assertEqual(colors, list(range(16)))

    def test_fzf(self):
        self.assertIn(f"pointer:{P.colors['orange']}", out("ports/fzf/umber-calm.sh"))
        self.assertIn("set -gx FZF_DEFAULT_OPTS", out("ports/fzf/umber-calm.fish"))
        for rel in ("ports/fzf/umber-calm.sh", "ports/fzf/umber-calm.fish"):
            spec = re.search(r"--color=([^\"]+)\"", out(rel)).group(1)
            pairs = dict(item.split(":", 1) for item in spec.split(","))
            self.assertEqual(set(pairs), FZF_KEYS, rel)
            for value in pairs.values():
                self.assertRegex(value, f"^{HEX}$", rel)

HELIX_NON_SYNTAX = ("ui.", "diagnostic", "diff.", "warning", "error", "info", "hint")


class EditorPorts(unittest.TestCase):
    def test_helix_syntax_scopes_use_role_aliases(self):
        data = tomllib.loads(out("ports/helix/umber-calm.toml"))
        pal = data["palette"]
        self.assertEqual(data["keyword"], "syntax_keyword")
        self.assertEqual(pal["syntax_keyword"], P.resolve("syntax.keyword"))
        for key, value in data.items():
            if key == "palette" or key.startswith(HELIX_NON_SYNTAX):
                continue
            fg = value if isinstance(value, str) else value.get("fg")
            if fg:
                self.assertTrue(fg.startswith("syntax_"), f"{key} uses {fg!r}, not a syntax_* alias")
                self.assertIn(fg, pal)
        self.assertEqual(pf.non_hex(pal.values(), pf.HEX6), [])

    def test_helix_selection_sets_foreground(self):
        data = tomllib.loads(out("ports/helix/umber-calm.toml"))
        self.assertEqual(data["ui.selection"], {"fg": "ui_selection_fg", "bg": "ui_selection_bg"})
        self.assertEqual(data["palette"]["ui_selection_fg"], P.resolve("ui.selection_fg"))

    def test_zed_shape_and_schema_keys(self):
        data = json.loads(out("ports/zed/themes/umber-calm.json"))
        self.assertEqual(set(data), {"$schema", "name", "author", "themes"})
        [theme] = data["themes"]
        self.assertEqual(theme["appearance"], "dark")
        style = theme["style"]
        known = pf.keys_in((REPO / "tests/fixtures/zed-theme-v0.2.0-keys.txt").read_text(encoding="utf-8"))
        self.assertEqual(sorted(set(style) - known), [])
        self.assertEqual(sorted({k for v in style["syntax"].values() for k in v} - known), [])
        colors = [v for k, v in style.items() if k not in ("players", "syntax")]
        colors += [v["color"] for v in style["syntax"].values()] + [c for p in style["players"] for c in p.values()]
        self.assertEqual(pf.non_hex(colors), [])
        self.assertEqual(style["syntax"]["keyword"]["color"], P.resolve("syntax.keyword"))
        self.assertIn(f'version = "{P.meta["release"]}"', out("ports/zed/extension.toml"))

    def test_jetbrains_maps_every_default_key(self):
        scheme = ET.fromstring(out("ports/jetbrains/UmberCalm.xml"))
        mapped = {o.get("name") for o in scheme.find("attributes")}
        required = pf.keys_in((REPO / "tests/fixtures/jetbrains-default-keys.txt").read_text(encoding="utf-8"))
        self.assertEqual(sorted(required - mapped), [])
        keyword = scheme.find("attributes/option[@name='DEFAULT_KEYWORD']/value/option[@name='FOREGROUND']")
        self.assertEqual("#" + keyword.get("value"), P.resolve("syntax.keyword"))
        # spec §5.1: documentation tags are the muted comment color, bold (FONT_TYPE 1 = bold, 2 = italic)
        tag = {o.get("name"): o.get("value")
               for o in scheme.find("attributes/option[@name='DEFAULT_DOC_COMMENT_TAG']/value")}
        self.assertEqual(tag, {"FOREGROUND": P.resolve("syntax.comment")[1:], "FONT_TYPE": "1"})

    def test_jetbrains_maps_darcula_language_keys(self):
        attributes = ET.fromstring(out("ports/jetbrains/UmberCalm.xml")).find("attributes")
        mapped = {o.get("name"): o for o in attributes}
        required = pf.keys_in((REPO / "tests/fixtures/jetbrains-darcula-language-keys.txt").read_text(encoding="utf-8"))
        self.assertEqual(sorted(required - set(mapped)), [])
        syntax = {P.resolve(f"syntax.{role}")[1:] for role in P.roles["syntax"]}
        reserved = {P.colors["red"][1:], P.colors["orange"][1:]}
        for name in sorted(required - {"KOTLIN_COROUTINE_DEBUGGER_VALUE"}):  # a debugger value, not syntax
            values = {o.get("name"): o.get("value") for o in mapped[name].find("value")}
            self.assertIn(values.get("FOREGROUND"), syntax, f"{name} must use a syntax role color")
            self.assertNotIn(values["FOREGROUND"], reserved, name)
            self.assertNotIn("BACKGROUND", values, f"{name}: Darcula's background must not survive")
        self.assertEqual(mapped["PY.KEYWORD_ARGUMENT"].find("value/option[@name='FOREGROUND']").get("value"),
                         P.resolve("syntax.variable")[1:])
        readme = out("ports/jetbrains/README.md")
        self.assertIn("## Known limitations", readme)
        self.assertIn("JavaScript and TypeScript", readme)
        self.assertIn("## Install", readme, "the intro keeps the generated install section")

    def test_jetbrains_plugin_and_theme(self):
        theme = json.loads(out("ports/jetbrains/UmberCalm.theme.json"))
        self.assertEqual(theme["editorScheme"], "/UmberCalm.xml")
        plugin = ET.fromstring(out("ports/jetbrains/META-INF/plugin.xml"))
        self.assertEqual(plugin.find("extensions/themeProvider").get("path"), "/UmberCalm.theme.json")
        self.assertEqual(plugin.find("version").text, P.meta["release"])

    def test_jetbrains_min_version_equals_since_build(self):
        build = ET.fromstring(out("ports/jetbrains/META-INF/plugin.xml")).find("idea-version").get("since-build")
        self.assertEqual(f"20{build[:2]}.{build[2:]}", port("jetbrains").min_version)

    def test_sublime(self):
        data = json.loads(out("ports/sublime/Umber Calm.sublime-color-scheme"))
        self.assertEqual(data["globals"]["background"], P.colors["bg"])
        self.assertEqual(data["globals"]["selection_foreground"], P.resolve("ui.selection_fg"))
        self.assertEqual(pf.non_hex(list(data["globals"].values()) + [r["foreground"] for r in data["rules"]]), [])

FRESH_LEGACY = {"editor.selection_modifier", "ui.semantic_highlight_modifier"}  # superseded by bundled attributes
FRESH_MODIFIER_KEYS = {"editor.bracket_rainbow_match_modifier"}

def fresh_colors() -> dict[str, tuple[str, tuple[str, ...]]]:
    """Every color key of the generated theme as 'section.key' -> ('#RRGGBB' or 'Default', modifiers)."""
    theme = json.loads(out("ports/fresh/umber-calm.json"))
    found = {}
    for section in ("editor", "ui", "search", "diagnostic", "syntax"):
        for key, value in theme.get(section, {}).items():
            if f"{section}.{key}" in FRESH_MODIFIER_KEYS:
                continue
            rgb, mods = (value.get("color"), tuple(value.get("modifier", ()))) if isinstance(value, dict) else (value, ())
            found[f"{section}.{key}"] = (rgb if rgb == "Default" else "#{:02X}{:02X}{:02X}".format(*rgb), mods)
    return found

CODE_BGS = ("editor.bg", "editor.current_line_bg", "editor.selection_bg", "editor.ruler_bg",
            "editor.diff_add_bg", "editor.diff_remove_bg", "editor.diff_modify_bg",
            "editor.diff_add_highlight_bg", "editor.diff_remove_highlight_bg",
            "diagnostic.error_bg", "diagnostic.warning_bg", "diagnostic.info_bg", "diagnostic.hint_bg", "search.match_bg",
            "ui.semantic_highlight_bg")  # occurrences of the word under the cursor, drawn over the code
CODE_FGS = ("editor.fg", "syntax.keyword", "syntax.string", "syntax.function", "syntax.type", "syntax.variable",
            "syntax.variable_builtin", "syntax.constant", "syntax.operator", "syntax.punctuation_bracket",
            "syntax.punctuation_delimiter", *(f"editor.bracket_rainbow_{i}" for i in range(1, 7)))
COMMENT_FLOORS = {"editor.bg": 4.5, "editor.current_line_bg": 4.5, "ui.semantic_highlight_bg": 4.5}  # 3.0 (E3) on every other code background
TEXT_PAIRS = (  # >= 4.5
    ("ui.tab_active_fg", "ui.tab_active_bg"), ("ui.tab_close_hover_fg", "ui.tab_active_bg"), ("ui.tab_close_hover_fg", "ui.tab_inactive_bg"),
    ("ui.menu_fg", "ui.menu_bg"), ("ui.menu_active_fg", "ui.menu_active_bg"), ("ui.menu_dropdown_fg", "ui.menu_dropdown_bg"),
    ("ui.menu_highlight_fg", "ui.menu_highlight_bg"), ("ui.menu_hover_fg", "ui.menu_hover_bg"),
    ("ui.status_lsp_on_fg", "ui.status_lsp_on_bg"), ("ui.status_lsp_actionable_fg", "ui.status_lsp_actionable_bg"),
    ("ui.prompt_fg", "ui.prompt_bg"), ("ui.prompt_selection_fg", "ui.prompt_selection_bg"), ("ui.prompt_fg", "ui.text_input_selection_bg"),
    ("ui.popup_text_fg", "ui.popup_bg"), ("ui.popup_selection_fg", "ui.popup_selection_bg"),
    ("ui.suggestion_fg", "ui.suggestion_bg"), ("ui.suggestion_fg", "ui.suggestion_selected_bg"),
    ("ui.help_fg", "ui.help_bg"), ("ui.help_key_fg", "ui.help_bg"),
    ("editor.fg", "ui.inline_code_bg"), ("editor.fg", "ui.tour_step_bg"), ("editor.fg", "ui.list_drop_target_bg"), ("editor.fg", "ui.tab_drop_zone_bg"),
    ("ui.terminal_fg", "ui.terminal_bg"), ("ui.settings_selected_fg", "ui.settings_selected_bg"),
    ("ui.status_warning_indicator_fg", "ui.status_warning_indicator_bg"), ("ui.status_warning_indicator_hover_fg", "ui.status_warning_indicator_hover_bg"),
    ("ui.status_error_indicator_fg", "ui.status_error_indicator_bg"), ("ui.status_error_indicator_hover_fg", "ui.status_error_indicator_hover_bg"),
    # Explorer rows keep their status color on the plain, cursor and selected grounds (Fresh 0.5.4 file_explorer.rs).
    *((f"ui.file_status_{s}_fg", bg) for s in ("added", "modified", "deleted", "renamed", "untracked", "conflicted")
      for bg in ("editor.bg", "editor.current_line_bg", "editor.selection_bg")),
    ("editor.fg", "editor.inactive_cursor"),  # Fresh draws editor.fg over the cursor block of an unfocused split
    ("search.match_fg", "search.match_bg"), ("search.current_match_fg", "search.current_match_bg"), ("search.label_fg", "search.label_bg"),
    *((f"diagnostic.{s}_fg", f"diagnostic.{s}_bg") for s in ("error", "warning", "info", "hint")),
    *((f"diagnostic.{s}_fg", "editor.bg") for s in ("error", "warning", "info", "hint")),
    ("editor.diff_add_collision_fg", "editor.diff_add_bg"), ("editor.diff_remove_collision_fg", "editor.diff_remove_bg"),
    ("editor.diff_modify_collision_fg", "editor.diff_modify_bg"))
SECONDARY_PAIRS = (  # (fg, bg, floor): 4.5 on bg-level backgrounds and on panels
    ("editor.line_number_fg", "editor.line_number_bg", 4.5), ("editor.line_number_fg", "editor.current_line_bg", 4.5),
    ("ui.tab_inactive_fg", "ui.tab_inactive_bg", 4.5),
    ("editor.line_number_fg", "editor.selection_bg", 3.0),  # cut files on a selected explorer row (E3)
    ("ui.tab_inactive_fg", "ui.tab_hover_bg", 4.5), ("ui.status_bar_fg", "ui.status_bar_bg", 4.5),
    ("ui.status_palette_fg", "ui.status_palette_bg", 4.5), ("ui.menu_disabled_fg", "ui.menu_disabled_bg", 4.5),
    ("ui.help_indicator_fg", "ui.help_indicator_bg", 4.5), ("ui.blame_header_fg", "ui.blame_header_bg", 4.5))
INDICATORS = ("editor.cursor", "editor.bracket_match_fg")  # >= 3.0 on editor.bg and editor.current_line_bg
DECORATION = {"editor.indentation_guide_fg", *(f"editor.indent_rainbow_{i}" for i in range(1, 7)), "editor.whitespace_indicator_fg",
              "editor.whitespace_indicator_selected_fg", "editor.after_eof_bg", "ui.tab_separator_bg", "ui.menu_border_fg",
              "ui.menu_separator_fg", "ui.status_separator_fg", "ui.status_separator_bg", "ui.popup_border_fg", "ui.help_separator_fg",
              "ui.split_separator_fg", "ui.split_separator_hover_fg", "ui.scrollbar_track_fg", "ui.scrollbar_thumb_fg",
              "ui.scrollbar_track_hover_fg", "ui.scrollbar_thumb_hover_fg", "ui.compose_margin_bg", "ui.tab_drop_zone_border"}
# Fixed (fg, bg) pairs Fresh 0.5.4 draws, read from its source at tag v0.5.4: every pair("a", "b"), attrs("a", "b", ...)
# and theme_fg(..., "a") ... theme_bg(..., "b") chain under crates/. Each is text at 4.5 unless declared below, or its
# foreground is decoration.
DRAWN_PAIR_FLOORS = {
    ("editor.line_number_fg", "ui.popup_bg"): 4.5,                # muted on a panel
    ("ui.status_bar_fg", "ui.status_bar_bg"): 4.5,
    ("editor.line_number_fg", "ui.suggestion_selected_bg"): 3.0,  # E3: muted on the selection band
}

FRESH_RED = {"diagnostic.error_fg", "diagnostic.error_bg", "editor.diff_remove_bg", "editor.diff_remove_highlight_bg",
             "ui.status_error_indicator_bg", "ui.status_error_indicator_hover_bg", "ui.file_status_deleted_fg"}

class FreshPort(unittest.TestCase):
    def test_sets_every_0_5_4_key_and_stands_alone(self):
        theme = json.loads(out("ports/fresh/umber-calm.json"))
        known = pf.keys_in((REPO / "tests/fixtures/fresh-0.5.4-theme-keys.txt").read_text(encoding="utf-8"))
        self.assertEqual(len(known), 145)
        self.assertEqual(set(fresh_colors()), known - FRESH_LEGACY - FRESH_MODIFIER_KEYS)
        self.assertEqual(theme["editor"]["bracket_rainbow_match_modifier"], ["bold", "underlined"])
        self.assertEqual(theme["name"], "Umber Calm")
        self.assertNotIn("extends", theme)
        self.assertEqual(port("fresh").target_version, "0.5.4")
        self.assertIn("terminal", port("fresh").risk, "Fresh leaves the cursor color to the terminal (loader.rs)")

    def test_orange_marks_only_focus(self):
        focus = P.resolve("ui.focus")
        self.assertEqual({k for k, (c, _) in fresh_colors().items() if c == focus}, {"editor.cursor", "ui.tab_active_fg"})

    def test_red_marks_only_errors_and_deletions(self):
        red, bg = P.resolve("diag.error"), P.colors["bg"]
        derived = {red, P.resolve("ansi.bright_red"), color.blend(red, bg, P.tints["diag"]), color.blend(red, bg, P.tints["diff"])}
        self.assertEqual({k for k, (c, _) in fresh_colors().items() if c in derived}, FRESH_RED)

    def test_inactive_cursor_is_a_text_ground_apart_from_its_neighbours(self):
        """No role gives both text >= 4.5 on the block and a 3:1 edge, so the character wins; the block stays distinct."""
        c = fresh_colors()
        self.assertEqual(c["editor.inactive_cursor"][0], P.resolve("ui.border"))
        for other in ("editor.bg", "editor.current_line_bg", "editor.selection_bg"):
            self.assertNotEqual(c["editor.inactive_cursor"][0], c[other][0], other)
        # unfocused splits draw no current-line band, so the edge that matters is on editor.bg (2.2 with ui.border)
        self.assertGreaterEqual(color.contrast(c["editor.inactive_cursor"][0], c["editor.bg"][0]), 2.0)

    def test_syntax_and_quiet_brackets_follow_the_roles(self):
        c = fresh_colors()
        roles = {"keyword": "syntax.keyword", "string": "syntax.string", "comment": "syntax.comment",
                 "function": "syntax.function", "type": "syntax.type", "variable": "syntax.variable",
                 "variable_builtin": "syntax.builtin", "constant": "syntax.constant", "operator": "syntax.operator",
                 "punctuation_bracket": "syntax.operator", "punctuation_delimiter": "syntax.operator"}
        for key, role in roles.items():
            self.assertEqual(c[f"syntax.{key}"][0], P.resolve(role), key)
        self.assertEqual(c["syntax.comment"][1], ("italic",))
        for i in range(1, 7):
            self.assertEqual(c[f"editor.bracket_rainbow_{i}"][0], P.resolve("syntax.operator"))
            self.assertEqual(c[f"editor.indent_rainbow_{i}"][0], P.resolve("ui.border_strong"))
        self.assertEqual(c["editor.bracket_match_fg"], (P.resolve("ui.text"), ("bold", "underlined")))

    def test_washes_land_on_the_measured_tints(self):
        c, bg = fresh_colors(), P.colors["bg"]
        blend = lambda role, tint: color.blend(P.resolve(role), bg, P.tints[tint])
        expected = {"editor.diff_add_bg": blend("diag.diff_add", "diag"), "editor.diff_remove_bg": blend("diag.diff_delete", "diag"),
                    "editor.diff_modify_bg": blend("diag.diff_change", "diag"),
                    "editor.diff_add_highlight_bg": blend("diag.diff_add", "diff"),
                    "editor.diff_remove_highlight_bg": blend("diag.diff_delete", "diff"),
                    "search.match_bg": blend("diag.search", "search"), "ui.list_drop_target_bg": blend("diag.info", "diag"),
                    **{f"diagnostic.{s}_bg": blend(f"diag.{s}", "diag") for s in ("error", "warning", "info", "hint")}}
        for key, value in expected.items():
            self.assertEqual(c[key][0], value, key)
        # "Default" is Color::Reset in Fresh 0.5.4: the terminal's own background, cutting through the current line
        self.assertEqual(c["ui.semantic_highlight_bg"], (P.resolve("ui.surface"), ("underlined",)), "a soft band plus an underline")

    def test_every_pair_reaches_its_floor(self):
        c = fresh_colors()
        ratio = lambda fg, bg: color.contrast(c[fg][0], c[bg][0])
        for fg in CODE_FGS:
            for bg in CODE_BGS:
                self.assertGreaterEqual(ratio(fg, bg), 4.5, f"{fg} on {bg}")
        for bg in CODE_BGS:
            self.assertGreaterEqual(ratio("syntax.comment", bg), COMMENT_FLOORS.get(bg, 3.0), f"comment on {bg}")
        for fg, bg in TEXT_PAIRS:
            self.assertGreaterEqual(ratio(fg, bg), 4.5, f"{fg} on {bg}")
        for fg, bg, floor in SECONDARY_PAIRS:
            self.assertGreaterEqual(ratio(fg, bg), floor, f"{fg} on {bg}")
        for fg in INDICATORS:
            for bg in ("editor.bg", "editor.current_line_bg"):
                self.assertGreaterEqual(ratio(fg, bg), 3.0, f"{fg} on {bg}")

    def test_every_pair_fresh_draws_reaches_its_floor(self):
        c = fresh_colors()
        text = (REPO / "tests/fixtures/fresh-0.5.4-drawn-pairs.txt").read_text(encoding="utf-8")
        drawn = [tuple(line.split()) for line in text.splitlines() if line.strip()]
        self.assertEqual(len(drawn), 72)
        for fg, bg in drawn:
            if fg in DECORATION:
                continue
            floor = DRAWN_PAIR_FLOORS.get((fg, bg), 4.5)
            self.assertGreaterEqual(color.contrast(c[fg][0], c[bg][0]), floor, f"{fg} on {bg}")
        self.assertLessEqual(set(DRAWN_PAIR_FLOORS), set(drawn), "a declared floor names a pair Fresh does not draw")

    def test_every_key_is_measured_or_decoration(self):
        measured = {*CODE_BGS, *CODE_FGS, "syntax.comment", *INDICATORS, "editor.bg", "editor.current_line_bg",
                    *(k for pair in TEXT_PAIRS for k in pair), *(k for fg, bg, _ in SECONDARY_PAIRS for k in (fg, bg))}
        self.assertEqual(measured & DECORATION, set())
        self.assertEqual(measured | DECORATION, set(fresh_colors()))


OPENCODE_VERSION = "2.2.5"
OPENCODE_PAIRS = REPO / f"tests/fixtures/opencode-{OPENCODE_VERSION}-drawn-pairs.txt"
OPENCODE_CLASSES = {"text", "secondary", "indicator", "disabled", "decoration"}
# theme.decrease() moves one step toward 100 (resolve.ts compileHueSteps): lighter on a dark theme.
OPENCODE_DECREASED = {"text.muted>1": ("neutral", "300"), "background.raised.base>1": ("neutral", "600")}
OPENCODE_FOCUS = {"background.action.primary.$focused", "text.action.primary.$selected", "text.formfield.$focused"}
OPENCODE_RED = {"text.feedback.error.base", "text.feedback.error.muted", "diff.text.removed", "diff.highlight.removed",
                "diff.background.removed", "diff.lineNumber.background.removed",
                *(f"background.action.destructive.{s}" for s in ("base", "$hovered", "$focused", "$pressed", "$selected", "$disabled"))}
OPENCODE_SYNTAX = {"comment": "syntax.comment", "keyword": "syntax.keyword", "function": "syntax.function",
                   "variable": "syntax.variable", "string": "syntax.string", "number": "syntax.constant",
                   "type": "syntax.type", "operator": "syntax.operator", "punctuation": "syntax.operator"}
OPENCODE_MARKDOWN = {"text": "ui.text", "heading": "syntax.heading", "link": "syntax.link", "linkText": "syntax.link",
                     "code": "syntax.code", "blockQuote": "ui.text_secondary", "emphasis": "ui.text", "strong": "ui.text",
                     "horizontalRule": "ui.border", "listItem": "syntax.operator", "listEnumeration": "syntax.operator",
                     "image": "syntax.link", "imageText": "syntax.link", "codeBlock": "ui.text"}


def opencode_pairs() -> list[tuple[str, str, str, str, str]]:
    """Fixture records: view, foreground, background, class, source."""
    lines = OPENCODE_PAIRS.read_text(encoding="utf-8").splitlines()
    return [tuple(line.split()) for line in lines if line and not line.startswith("#")]


def oklch_hue(hex_color: str) -> float:
    _, a, b = color._oklab(hex_color)
    return math.degrees(math.atan2(b, a)) % 360


class OpenCodePort(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(out("ports/opencode/umber-calm.json"))
        self.page = structure.opencode_view(self.doc)
        self.dialog = structure.opencode_view(self.doc, "dialog")
        self.hues = structure.opencode_hues(self.doc)

    def color(self, view: str, token: str) -> str:
        """A token as drawn: a transparent ground shows the view's own background."""
        if token in OPENCODE_DECREASED:
            hue, step = OPENCODE_DECREASED[token]
            return self.hues[hue][step]
        if token.startswith("hue."):
            _, hue, step = token.split(".")
            return self.hues[hue][step]
        table = self.dialog if view == "dialog" else self.page
        return table["background.base"] if table[token] == "transparent" else table[token]

    def test_format(self):
        self.assertEqual(port("opencode").target_version, OPENCODE_VERSION)
        self.assertEqual(set(self.doc), {"base", "dark"})
        self.assertEqual(self.page["background.base"], P.colors["bg"])
        self.assertEqual(self.dialog["background.base"], P.colors["surface"])
        self.assertEqual(self.dialog["background.action.primary.$hovered"], P.colors["overlay"])
        for risk in ("cursor", "error color", "OpenCode 1"):
            self.assertIn(risk, port("opencode").risk)

    def test_orange_marks_only_focus(self):
        focus = P.resolve("ui.focus")
        self.assertEqual({k for k, v in self.page.items() if v == focus}, OPENCODE_FOCUS)
        self.assertEqual({name for name, scale in self.hues.items() if focus in scale.values()}, {"orange"})
        self.assertNotIn("orange", self.doc["base"]["categorical"])
        self.assertEqual(self.page["text.action.primary.$focused"], P.resolve("term.cursor_text"), "the active row's text")

    def test_red_marks_only_errors_and_deletions(self):
        red, bg = P.resolve("diag.error"), P.colors["bg"]
        derived = {red, P.resolve("ansi.bright_red"), color.blend(red, bg, P.tints["diag"]), color.blend(red, bg, P.tints["diff"])}
        self.assertEqual({k for k, v in self.page.items() if v in derived}, OPENCODE_RED)
        self.assertEqual({name for name, scale in self.hues.items() if derived & set(scale.values())}, {"red"})
        self.assertNotIn("red", self.doc["base"]["categorical"])

    def test_syntax_and_markdown_follow_their_roles(self):
        for token, role in OPENCODE_SYNTAX.items():
            self.assertEqual(self.page[f"syntax.{token}"], P.resolve(role), token)
        for token, role in OPENCODE_MARKDOWN.items():
            self.assertEqual(self.page[f"markdown.{token}"], P.resolve(role), token)

    def test_neutrals_are_the_palette_from_bright_to_dark(self):
        names = ("text_bright", "text", "subtle", "muted", "dim_text", "surface", "surface", "bg", "bg_dim")
        scale = [self.hues["neutral"][step] for step in structure.OPENCODE_STEPS]
        self.assertEqual(scale, [P.colors[name] for name in names])
        self.assertEqual(scale, sorted(scale, key=color.luminance, reverse=True))

    def test_prompt_sits_on_surface(self):
        """The prompt, its status text and some bands are theme.decrease(background.raised.base), so neutral 600. On
        overlay it read as a permanent selection and held its secondary text at 3.33:1 (checked in the running app)."""
        self.assertEqual(self.hues["neutral"]["600"], P.colors["surface"])
        self.assertGreaterEqual(color.contrast(self.page["text.muted"], self.hues["neutral"]["600"]), 4.5)
        self.assertEqual(self.page["background.raised.high"], P.colors["overlay"], "the slash menu and the active tab")

    def test_paste_chip_stays_readable(self):
        """theme/syntax.ts draws the chip with text.action.primary.$focused on the warning color, so that token cannot
        be a light color, which rules out orange text on an overlay row (seen in the running app: unreadable)."""
        self.assertGreaterEqual(color.contrast(self.page["text.action.primary.$focused"],
                                               self.page["text.feedback.warning.base"]), 4.5)

    def test_every_scale_color_is_a_palette_color(self):
        """Nothing is generated: a scale step is a palette color, so no step can slip past the measured table."""
        allowed = {*P.colors.values(), *(P.resolve(f"ansi.{slot}") for slot in ANSI_SLOTS)}
        for name, scale in self.hues.items():
            self.assertLessEqual(set(scale.values()), allowed, name)

    def test_tokens_the_tui_shifts_come_from_a_scale(self):
        """theme.decrease() only moves a color read from a scale; a literal hex stays put (resolve.ts compileHueSteps)."""
        text, background = self.doc["base"]["text"], self.doc["base"]["background"]
        self.assertEqual(text["muted"], "$hue.neutral.400")
        self.assertEqual(background["base"], "$hue.neutral.800")
        self.assertEqual(background["raised"]["base"], "$hue.neutral.700")
        for kind, hue in (("error", "red"), ("warning", "yellow"), ("success", "green"), ("info", "cyan")):
            self.assertEqual(text["feedback"][kind]["base"], f"$hue.{hue}.200")

    def test_embedded_terminal_gets_the_ansi_table(self):
        """component/terminal-pane.tsx terminalPalette: normal slots from feedback tokens and the hues nearest pure blue
        and magenta (within 30 degrees, else hue.accent), bright slots theme.decrease() of those, so step 100. Umber's
        blue is too teal to be found, so hue.accent has to be blue. Read in the running app, all 16 slots match."""
        hues, ansi = self.hues, lambda slot: P.resolve(f"ansi.{slot}")

        def nearest(target: float) -> tuple[str, str]:
            found = []
            for name, scale in hues.items():
                _, a, b = color._oklab(scale["200"])
                if math.hypot(a, b) >= 0.03:
                    distance = abs(oklch_hue(scale["200"]) - target)
                    found.append((min(distance, 360 - distance), name))
            distance, name = min(found)
            return ("accent", "fallback") if distance > 30 else (name, "found")

        self.assertEqual(nearest(oklch_hue("#0000FF")), ("accent", "fallback"))
        self.assertEqual(nearest(oklch_hue("#FF00FF"))[1], "found")
        self.assertEqual(self.doc["dark"]["hue"]["accent"], "$hue.blue")
        slots = {"red": "red", "green": "green", "yellow": "yellow", "blue": "accent",
                 "magenta": nearest(oklch_hue("#FF00FF"))[0], "cyan": "cyan"}
        for slot, hue in slots.items():
            self.assertEqual(hues[hue]["200"], ansi(slot), slot)
            self.assertEqual(hues[hue]["100"], ansi(f"bright_{slot}"), slot)
        self.assertEqual(hues["neutral"]["200"], ansi("white"))
        self.assertEqual(hues["neutral"]["100"], ansi("bright_white"))

    def test_fixture_records_are_well_formed(self):
        pairs = opencode_pairs()
        self.assertEqual(len(pairs), 91)
        self.assertEqual(len(pairs), len({p[:3] for p in pairs}))
        for view, fg, bg, cls, source in pairs:
            self.assertIn(view, {"base", "dialog"}, source)
            self.assertIn(cls, OPENCODE_CLASSES, source)
            self.assertRegex(source, r"^[\w./-]+\.tsx?:\d+$")
            self.color(view, fg), self.color(view, bg)

    def test_every_pair_the_tui_draws_reaches_its_floor(self):
        floors = {P.colors["bg"]: 4.5, P.colors["surface"]: 4.5, P.colors["overlay"]: 3.0}
        for view, fg, bg, cls, source in opencode_pairs():
            ink, ground = self.color(view, fg), self.color(view, bg)
            if cls in {"disabled", "decoration"}:
                continue
            floor = {"text": 4.5, "indicator": 3.0}.get(cls) or floors.get(ground, 4.5)
            self.assertGreaterEqual(color.contrast(ink, ground), floor, f"{view} {fg} on {bg} ({source})")

    def test_code_is_readable_on_every_ground_it_lands_on(self):
        grounds = ("background.base", "background.raised.base", "diff.background.added", "diff.background.removed",
                   "diff.background.context")
        quiet = {"syntax.comment", "markdown.blockQuote"}
        decoration = {"markdown.horizontalRule"}
        tints = {self.page["diff.background.added"], self.page["diff.background.removed"]}
        code = [k for k in self.page if k.startswith(("syntax.", "markdown."))]
        for fg in code:
            for bg in grounds:
                if fg in decoration:
                    continue
                ink, ground = self.page[fg], self.page[bg]
                floor = 4.5
                if fg in quiet:
                    floor = 3.0 if ground in tints else 4.5
                self.assertGreaterEqual(color.contrast(ink, ground), floor, f"{fg} on {bg}")

    def test_diff_gutter_and_borrowed_error_color(self):
        number = self.page["diff.lineNumber.text"]
        self.assertGreaterEqual(color.contrast(number, self.page["diff.background.context"]), 4.5)
        for kind in ("added", "removed"):
            ground = self.page[f"diff.lineNumber.background.{kind}"]
            self.assertGreaterEqual(color.contrast(number, ground), 3.0, kind)
            self.assertGreaterEqual(color.contrast(self.page[f"diff.highlight.{kind}"], ground), 4.5, kind)
        # theme/syntax.ts paints builtins and tags with the error token, which has no other measured use on a tint.
        for kind in ("added", "removed"):
            self.assertGreaterEqual(color.contrast(self.page["text.feedback.error.base"],
                                                   self.page[f"diff.background.{kind}"]), 3.0, kind)


HERDR_APP_VERSION = "0.1.12"
HERDR_APP_KEYS = REPO / f"tests/fixtures/herdr-app-{HERDR_APP_VERSION}-theme-keys.txt"
HERDR_APP_PAIRS = REPO / f"tests/fixtures/herdr-app-{HERDR_APP_VERSION}-drawn-pairs.txt"
HERDR_APP_CLASSES = ("text", "secondary", "indicator", "decoration", "disabled")


def herdr_app_pairs() -> list[tuple[tuple[str, str | None], tuple[tuple[str, str | None], ...], str, str]]:
    """Theme ink and background stacks audited at Herdr tag v0.1.12 (defaults/ and src/)."""
    def token(value: str) -> tuple[str, str | None]:
        name, alpha = value.split("@") if "@" in value else (value, None)
        return name, alpha

    pairs = []
    for number, line in enumerate(HERDR_APP_PAIRS.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            fg, stack, cls, source = line.split()
            pairs.append((token(fg), tuple(token(part) for part in stack.split("+")), cls, source))
        except ValueError as error:
            raise ValueError(f"{HERDR_APP_PAIRS.name}:{number}: invalid pair record {line!r}") from error
    return pairs


class HerdrAppFixtures(unittest.TestCase):
    def test_keys_are_resolves_names(self):
        keys = HERDR_APP_KEYS.read_text(encoding="utf-8").split()
        self.assertEqual(len(keys), 42)
        self.assertEqual(len(set(keys)), 42)
        self.assertEqual(keys[-16:], [f"ansi{i}" for i in range(16)])
        self.assertLessEqual({"foreground", "terminal_foreground", "hover", "selected", "blocked", "accent"}, set(keys))

    def test_pairs_parse_and_name_known_colors(self):
        known, pairs = set(HERDR_APP_KEYS.read_text(encoding="utf-8").split()), herdr_app_pairs()
        self.assertEqual(len(pairs), 276)
        self.assertEqual(len({(fg, stack, cls) for fg, stack, cls, _ in pairs}), len(pairs))
        records = [line for line in HERDR_APP_PAIRS.read_text(encoding="utf-8").splitlines()
                   if line.strip() and not line.lstrip().startswith("#")]
        self.assertEqual(records, sorted(records))
        for fg, stack, cls, source in pairs:
            self.assertIn(fg[0], known, source)
            if fg[1] is not None:
                self.assertRegex(fg[1], r"^[0-9a-fA-F]{2}$", source)
            self.assertIn(cls, HERDR_APP_CLASSES, source)
            self.assertIsNone(stack[0][1], f"{source}: a stack starts on a solid panel")
            self.assertNotIn(stack[0][0], {"hover", "selected"}, source)
            for name, alpha in stack:
                self.assertIn(name, known, source)
                if alpha is not None:
                    self.assertRegex(alpha, r"^[0-9a-fA-F]{2}$", source)
            self.assertRegex(source, r"^(defaults|src)/[^:]+:\d+$", source)
        self.assertIn((("blocked", None), (("chrome", None), ("selected", None), ("blocked", "26"))),
                      {(f, s) for f, s, _, _ in pairs})

    def test_terminal_selection_and_reachable_focus_states(self):
        pairs = {(fg, stack, cls) for fg, stack, cls, _ in herdr_app_pairs()}
        for fg, bg, cls in (("terminal_foreground", "selection", "text"), ("accent", "canvas", "indicator")):
            with self.subTest(fg=fg, bg=bg):
                self.assertTrue(((fg, None), ((bg, None),), cls) in pairs, f"missing {fg} on {bg} ({cls})")
        self.assertIn((("done", None), (("chrome", None), ("raised", None)), "indicator"), pairs,
                      "missing done on chrome+raised (indicator) for the active compact space")
        for fg, names, cls in (("foreground", ("chrome", "selected", "hover"), "text"),
                               ("foreground", ("chrome", "selected", "hover"), "indicator"),
                               ("muted", ("chrome", "selected"), "secondary")):
            with self.subTest(fg=fg, stack=names, cls=cls):
                self.assertFalse(((fg, None), tuple((name, None) for name in names), cls) in pairs,
                                 f"unreachable {fg} on {'+'.join(names)} ({cls})")

    def test_malformed_pairs_name_the_line_and_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "bad-pairs.txt"
            for record in ("foreground background text", "foreground@AA@BB background text src/vt.rs:72",
                           "foreground background+hover@AA@BB text src/vt.rs:72"):
                with self.subTest(record=record):
                    fixture.write_text(f"# comment\n\n{record}\n", encoding="utf-8")
                    with patch(__name__ + ".HERDR_APP_PAIRS", fixture):
                        with self.assertRaises(ValueError) as error:
                            herdr_app_pairs()
                    self.assertIn("bad-pairs.txt:3:", str(error.exception))
                    self.assertIn(repr(record), str(error.exception))


HERDR_APP_TOP = ("background", "foreground", "selection", "cursor", "ansi", "colors")
HERDR_APP_ROLES = {  # colors -> palette role (the spec's map); highlight roles and alpha are tested below
    "foreground": "ui.text", "surface": "ui.bg", "canvas": "ui.chrome", "chrome": "ui.chrome",
    "popover": "ui.surface", "raised": "ui.surface", "border": "ui.border_strong", "input": "ui.border_strong",
    "ring": "ui.border", "muted": "ui.text_secondary", "dim": "ui.text_secondary", "accent": "ui.focus",
    "accent_foreground": "term.cursor_text", "solid": "ui.text", "solid_foreground": "ui.bg",
    "working": "diag.warning", "blocked": "ansi.bright_red", "done": "diag.ok",
    "idle": "ui.text_secondary", "unknown": "ui.text_secondary"}
HERDR_APP_HIGHLIGHTS = ("hover", "selected")
HERDR_APP_SECONDARY = {"muted", "dim", "idle", "unknown"}  # the port's secondary tier (all ui.text_secondary)


def herdr_app_floor(ink: str, fg_class: str, stack, theme: dict[str, str]) -> float | None:
    """decoration and disabled None; indicator 3.0; text 4.5 unless the ink is in HERDR_APP_SECONDARY. Secondary ink:
    find the topmost opaque layer (the base, or a later layer with no @XX whose theme value is #RRGGBB); 3.0 (E3) if any
    layer above it is translucent, else 4.5."""
    if fg_class in {"decoration", "disabled"}:
        return None
    if fg_class == "indicator":
        return 3.0
    if ink not in HERDR_APP_SECONDARY:
        return 4.5
    opaque = max(i for i, (name, alpha) in enumerate(stack)
                 if i == 0 or (alpha is None and len(theme[name]) == 7))
    if opaque < len(stack) - 1:
        return 3.0
    return 4.5


def herdr_app_drawn(stack, theme: dict[str, str]) -> str:
    """Composite every layer bottom-up with composite(); a code-imposed alpha replaces the theme value's own."""
    current = theme[stack[0][0]]
    for name, alpha in stack[1:]:
        current = composite(theme[name][:7] + alpha if alpha else theme[name], current)
    return current


def herdr_app_ink(fg, stack, theme: dict[str, str]) -> str:
    """The foreground as drawn: its color, with a code-imposed alpha if any, composited over herdr_app_drawn(stack);
    when the ink's @XX equals the top layer's @XX (one element faded as a whole), over herdr_app_drawn(stack[:-1]) instead."""
    name, alpha = fg
    ground = stack[:-1] if alpha is not None and alpha == stack[-1][1] else stack
    return composite(theme[name][:7] + alpha if alpha else theme[name], herdr_app_drawn(ground, theme))


def herdr_app_theme() -> dict[str, str]:
    """Resolve top-level terminal fields first, then colors overrides, as Herdr 0.1.12 does."""
    data = json.loads(out("ports/herdr-app/umber-calm.json"))
    return {"background": data["background"], "terminal_foreground": data["foreground"],
            "selection": data["selection"], "cursor": data["cursor"],
            **{f"ansi{i}": value for i, value in enumerate(data["ansi"])}, **data["colors"]}


class HerdrAppPort(unittest.TestCase):
    def setUp(self):
        self.file = json.loads(out("ports/herdr-app/umber-calm.json"))
        self.t = herdr_app_theme()

    def test_sets_every_name_and_lets_nothing_derive(self):
        self.assertEqual(tuple(self.file), HERDR_APP_TOP)
        self.assertEqual(set(self.file["colors"]), set(HERDR_APP_ROLES) | set(HERDR_APP_HIGHLIGHTS))
        self.assertEqual(set(self.t), set(HERDR_APP_KEYS.read_text(encoding="utf-8").split()))
        for name, value in self.t.items():
            self.assertRegex(value, r"^#[0-9A-F]{8}$" if name in HERDR_APP_HIGHLIGHTS else f"^{HEX}$", name)
        self.assertEqual(port("herdr-app").target_version, HERDR_APP_VERSION)

    def test_follows_the_roles(self):
        for name, role in HERDR_APP_ROLES.items():
            self.assertEqual(self.t[name], P.resolve(role), name)
        self.assertEqual(self.t["hover"][:7], P.resolve("ui.selection_bg"), "gpui-kit selects text in hover's color at 40%")
        self.assertEqual(self.t["selected"][:7], P.resolve("ui.text"))
        a = P.ansi
        self.assertEqual([self.t[f"ansi{i}"] for i in range(16)],
                         [a[k] for k in ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
                                         "bright_black", "bright_red", "bright_green", "bright_yellow", "bright_blue",
                                         "bright_magenta", "bright_cyan", "bright_white")])
        self.assertEqual((self.t["background"], self.t["terminal_foreground"], self.t["selection"], self.t["cursor"]),
                         (P.resolve("term.background"), P.resolve("term.foreground"),
                          P.resolve("term.selection_bg"), P.resolve("term.cursor")))

    def test_orange_marks_only_focus(self):
        self.assertEqual({k for k, v in self.t.items() if v == P.resolve("ui.focus")}, {"accent", "cursor"})

    def test_red_marks_only_errors_and_blocked_agents(self):
        reds = {P.ansi["red"], P.ansi["bright_red"]}
        self.assertEqual({k for k, v in self.t.items() if v in reds}, {"blocked", "ansi1", "ansi9"})

    def test_highlights_stay_distinct_on_every_panel(self):
        for base in ("chrome", "background", "popover"):
            shades = {self.t[base], herdr_app_drawn(((base, None), ("hover", None)), self.t),
                      herdr_app_drawn(((base, None), ("selected", None)), self.t)}
            self.assertEqual(len(shades), 3, base)
            hover, selected = (herdr_app_drawn(((base, None), (h, None)), self.t) for h in HERDR_APP_HIGHLIGHTS)
            self.assertLess(color.contrast(hover, self.t[base]), color.contrast(selected, self.t[base]), f"selected outranks hover on {base}")

    def test_element_opacity_fades_ink_and_fill_together(self):
        pairs = [(fg, stack, source) for fg, stack, cls, source in herdr_app_pairs()
                 if cls == "text" and fg[1] is not None and fg[1] == stack[-1][1]]
        self.assertEqual(len(pairs), 6)
        for fg, stack, source in pairs:
            with self.subTest(fg=fg, stack=stack, source=source):
                expected = composite(self.t[fg[0]][:7] + fg[1], herdr_app_drawn(stack[:-1], self.t))
                self.assertEqual(herdr_app_ink(fg, stack, self.t), expected)

    def test_every_pair_herdr_draws_reaches_its_floor(self):
        measured = 0
        for fg, stack, cls, source in herdr_app_pairs():
            floor = herdr_app_floor(fg[0], cls, stack, self.t)
            if floor is not None:
                measured += 1
                ratio = color.contrast(herdr_app_ink(fg, stack, self.t), herdr_app_drawn(stack, self.t))
                self.assertGreaterEqual(ratio, floor, f"{fg[0]} on {'+'.join(n for n, _ in stack)} ({source})")
        self.assertEqual(measured, 213)


EZA_LINE = re.compile(r'[a-z_]+:( \{ foreground: "#[0-9A-F]{6}"(, is_(?:bold|underline): true)? \})?'
                      r'|  [a-z_]+: \{ foreground: "#[0-9A-F]{6}"(, is_(?:bold|underline): true)? \}')
EZA_SECTIONS = {"colourful", "filekinds", "perms", "size", "users", "links", "git", "git_repo", "security_context",
                "file_type", "punctuation", "date", "inode", "blocks", "header", "octal", "flags", "symlink_path",
                "control_char", "broken_symlink", "broken_path_overlay", "filenames", "extensions"}
LAZYGIT_LINE = re.compile(r'gui:|  theme:|    [A-Za-z]+: \["#[0-9A-F]{6}"(, (?:bold|underline|reverse))?\]')
LAZYGIT_KEYS = {"activeBorderColor", "inactiveBorderColor", "searchingActiveBorderColor", "optionsTextColor",
                "selectedLineBgColor", "inactiveViewSelectedLineBgColor", "cherryPickedCommitFgColor",
                "cherryPickedCommitBgColor", "markedBaseCommitFgColor", "markedBaseCommitBgColor",
                "unstagedChangesColor", "defaultFgColor"}


class MoshiPort(unittest.TestCase):
    """Moshi theme format v1 (getmoshi.app/docs/personalization, "Custom themes"). The paste string and the QR code
    carry the same compact JSON in base64url without padding, as the links of Moshi's own theme gallery do."""
    ANSI = {"black": "black", "red": "red", "green": "green", "yellow": "yellow", "blue": "blue",
            "magenta": "magenta", "cyan": "cyan", "white": "white",
            **{f"bright{n.capitalize()}": f"bright_{n}"
               for n in ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")}}

    def theme(self) -> dict:
        return json.loads(out("ports/moshi/umber-calm.json"))

    def test_every_color_comes_from_the_terminal_roles(self):
        data = self.theme()
        self.assertEqual(list(data), ["v", "name", "mode", "colors"])
        self.assertEqual((data["v"], data["name"], data["mode"]), (1, "Umber Calm", "dark"))
        expected = {"background": P.resolve("term.background"), "foreground": P.resolve("term.foreground"),
                    "cursor": P.resolve("term.cursor"), "selectionBackground": P.resolve("term.selection_bg"),
                    **{k: P.ansi[v] for k, v in self.ANSI.items()}}
        self.assertEqual(data["colors"], {k: v.lower() for k, v in expected.items()})
        known = pf.keys_in((REPO / "tests/fixtures/moshi-theme-v1-keys.txt").read_text(encoding="utf-8"))
        self.assertEqual(set(data["colors"]), known - {"bold"}, "bold stays unset: bold text keeps its own color")
        focus = P.resolve("ui.focus").lower()
        self.assertEqual({k for k, v in data["colors"].items() if v == focus}, {"cursor"},
                         "focus marks where the user is, never decoration")

    def test_paste_string_and_qr_carry_the_theme(self):
        compact = json.dumps(self.theme(), separators=(",", ":"))
        encoded = base64.urlsafe_b64encode(compact.encode("utf-8")).decode("ascii").rstrip("=")
        self.assertEqual(out("ports/moshi/umber-calm-import.txt"), f"moshi-theme:{encoded}\n")
        matrix = qr.encode(f"moshi://theme?d={encoded}".encode("ascii"))
        self.assertEqual(out("ports/moshi/umber-calm-qr.svg"),
                         qr.svg(matrix, dark=P.colors["bg"], light=P.colors["text_bright"]))

    def test_qr_modules_stand_out(self):
        self.assertGreaterEqual(color.contrast(P.colors["bg"], P.colors["text_bright"]), 7.0)

    def test_plan_derives_nothing_without_the_theme(self):
        self.assertEqual(moshi.plan({}, P), {})

    def test_plan_refuses_a_template_that_writes_a_derived_path(self):
        theme = out("ports/moshi/umber-calm.json").encode("utf-8")
        for rel in (moshi.PASTE, moshi.QR):
            with self.subTest(rel), self.assertRaisesRegex(outputs.BuildError, "collision"):
                moshi.plan({moshi.THEME: ("moshi", theme), rel: ("moshi", b"")}, P)

    def test_target_version(self):
        self.assertEqual(port("moshi").target_version, "3.2.2")


class ShellCliPorts(unittest.TestCase):
    def test_fish_uses_roles(self):
        text = out("ports/fish/Umber Calm.theme")
        self.assertIn(f"fish_color_keyword {P.resolve('syntax.keyword')[1:]}", text)
        self.assertIn(f"fish_color_autosuggestion {P.resolve('ui.text_secondary')[1:]}", text)

    def test_bat_tmtheme(self):
        data = plistlib.loads((REPO / "ports/bat/Umber Calm.tmTheme").read_bytes())
        self.assertEqual(data["settings"][0]["settings"]["background"], P.colors["bg"])

    def test_changing_the_bat_theme_expires_delta(self):
        bat = "ports/bat/Umber Calm.tmTheme"
        paths = list(buildcmd.states(REPO)["delta"].inputs)
        self.assertIn(bat, paths, "delta renders syntax through the bat theme, so its verification covers it")
        with tempfile.TemporaryDirectory() as d:
            for rel in paths:
                (Path(d) / rel).parent.mkdir(parents=True, exist_ok=True)
                (Path(d) / rel).write_bytes((REPO / rel).read_bytes())
            before = registry.digest(Path(d), paths)
            (Path(d) / bat).write_bytes((REPO / bat).read_bytes().replace(P.colors["yellow"].encode(), b"#000000"))
            self.assertNotEqual(registry.digest(Path(d), paths), before)

    def test_delta_uses_measured_tints(self):
        text = out("ports/delta/umber-calm.gitconfig")
        self.assertIn('[delta "umber-calm"]', text)
        line = P.resolve("diag.diff_add")
        from umber import color
        self.assertIn(f'plus-style = syntax "{color.blend(line, P.colors["bg"], P.tints["diag"])}"', text)
        self.assertIn(f'plus-emph-style = syntax "{color.blend(line, P.colors["bg"], P.tints["diff"])}"', text)
        self.assertNotIn("0.30", (REPO / "templates/delta/umber-calm.gitconfig.tmpl").read_text(encoding="utf-8"))

    def test_lazygit_and_btop(self):
        text = out("ports/lazygit/umber-calm.yml")
        self.assertEqual(pf.line_problems(text, LAZYGIT_LINE), [])
        self.assertEqual(sorted(set(re.findall(r"^    ([A-Za-z]+):", text, re.M)) - LAZYGIT_KEYS), [])
        self.assertIn(P.resolve("ui.focus"), text)
        self.assertIn(f'theme[main_bg]="{P.colors["bg"]}"', out("ports/btop/umber-calm.theme"))

    def test_eza_shape_and_dircolors(self):
        text = out("ports/eza/theme.yml")
        self.assertEqual(pf.line_problems(text, EZA_LINE), [])
        self.assertEqual(sorted(set(re.findall(r"^([a-z_]+):", text, re.M)) - EZA_SECTIONS), [])
        self.assertIn(f'"{P.colors["blue"]}"', text)
        self.assertIn("DIR 01;34", out("ports/dircolors/umber-calm.dircolors"))

    def test_yazi_keys_exist_in_25_5_28_preset(self):
        data = tomllib.loads(out("ports/yazi/umber-calm.yazi/flavor.toml"))
        known = pf.keys_in((REPO / "tests/fixtures/yazi-25.5.28-theme-keys.txt").read_text(encoding="utf-8"))
        ours = {f"{s}.{k}" for s, t in data.items() if s != "filetype" for k in t}
        ours |= {f"filetype.rules[].{k}" for rule in data["filetype"]["rules"] for k in rule}
        self.assertEqual(sorted(ours - known), [])
        self.assertEqual(data["mgr"]["cwd"]["fg"], P.colors["blue"])
        self.assertEqual(port("yazi").target_version, "25.5.28")

    def test_yazi_flavor_package_files(self):
        flavor = REPO / "ports/yazi/umber-calm.yazi"
        self.assertEqual(sorted(p.name for p in flavor.iterdir()),
                         ["LICENSE", "LICENSE-tmtheme", "README.md", "flavor.toml", "tmtheme.xml"])
        self.assertEqual((flavor / "tmtheme.xml").read_bytes(), (REPO / "ports/bat/Umber Calm.tmTheme").read_bytes())
        self.assertEqual((flavor / "LICENSE").read_bytes(), (REPO / "LICENSE").read_bytes())
        self.assertEqual((flavor / "LICENSE-tmtheme").read_bytes(), (REPO / "LICENSE").read_bytes())
        bat_t = (REPO / "templates/bat/Umber Calm.tmTheme.tmpl").read_text(encoding="utf-8")
        yazi_t = (REPO / "templates/yazi/umber-calm.yazi/tmtheme.xml.tmpl").read_text(encoding="utf-8")
        self.assertEqual(yazi_t, bat_t.replace("{{ meta.template }}", "templates/bat/Umber Calm.tmTheme.tmpl"))

class LinuxTerminalPorts(unittest.TestCase):
    def test_gnome_installer_text(self):
        text = out("ports/gnome-terminal/install.sh")
        self.assertTrue(text.startswith("#!/usr/bin/env bash"))
        self.assertIn('UUID="b6885571-c238-4b0d-8904-5a8531dfdbae"', text)
        self.assertIn(f"'{P.colors['bg']}'", text)
        self.assertNotIn("sed ", text)

    def test_konsole_sections_and_decimal(self):
        cp = pf.ini(out("ports/konsole/Umber Calm.colorscheme"))
        expected = {"General", "Background", "BackgroundIntense", "Foreground", "ForegroundIntense"}
        expected |= {f"Color{i}{s}" for i in range(8) for s in ("", "Intense")}
        self.assertEqual(set(cp.sections()), expected)
        r, g, b = (int(P.colors["bg"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertEqual(cp["Background"]["Color"], f"{r},{g},{b}")
        self.assertIn("inherited", port("konsole").install)

    def test_foot(self):
        cp = pf.ini(out("ports/foot/umber-calm.ini"))
        self.assertEqual(cp.sections(), ["colors-dark"])
        colors = cp["colors-dark"]
        self.assertEqual(colors["background"], P.colors["bg"][1:])
        self.assertEqual(len([k for k in colors if re.fullmatch(r"(regular|bright)[0-7]", k)]), 16)
        self.assertEqual(pf.non_hex(["#" + v for k, v in colors.items() if k != "cursor"], pf.HEX6), [])
        self.assertIn("--check-config", " ".join(port("foot").checklist))
        # [colors-dark] was added in foot 1.26.0 (upstream CHANGELOG); older releases reject the section.
        self.assertEqual(port("foot").target_version, "1.26.0")
        self.assertIn("foot 1.26.0 or newer", port("foot").install)

    def test_xfce_termux_ptyxis(self):
        xfce = pf.ini(out("ports/xfce4-terminal/umber-calm.theme"))["Scheme"]
        self.assertEqual(xfce["ColorBackground"], P.colors["bg"])
        self.assertEqual(len(xfce["ColorPalette"].split(";")), 16)
        # xfce4-terminal: ColorSelection is the selected-text colour, ColorSelectionBackground the highlight.
        self.assertEqual(xfce["ColorSelection"], P.resolve("term.selection_fg"))
        self.assertEqual(xfce["ColorSelectionBackground"], P.resolve("term.selection_bg"))
        termux = pf.ini(out("ports/termux/colors.properties"), sectionless=True)["root"]
        self.assertEqual(termux["color8"], P.ansi["bright_black"])
        self.assertEqual(len([k for k in termux if re.fullmatch(r"color\d+", k)]), 16)
        ptyxis = pf.ini(out("ports/ptyxis/umber-calm.palette"))
        self.assertEqual(ptyxis["Dark"]["Background"], P.colors["bg"])
        self.assertEqual(ptyxis["Dark"]["Cursor"], P.resolve("term.cursor"))
        self.assertEqual(len([k for k in ptyxis["Dark"] if re.fullmatch(r"Color\d+", k)]), 16)

class DesktopPorts(unittest.TestCase):
    def test_window_managers(self):
        self.assertIn(f"client.focused          {P.colors['orange']}", out("ports/i3/umber-calm.i3"))
        self.assertEqual(out("ports/i3/umber-calm.i3").splitlines()[1:], out("ports/sway/umber-calm.sway").splitlines()[1:])

    def test_fuzzel_rrggbbaa(self):
        colors = pf.ini(out("ports/fuzzel/umber-calm.ini"))["colors"]
        self.assertEqual(colors["background"], P.colors["bg"][1:] + "FF")
        self.assertEqual([v for v in colors.values() if not re.fullmatch(r"[0-9A-F]{8}", v)], [])

    def test_kde_sections_and_qt_palette_lengths(self):
        kde = pf.ini(out("ports/kde/UmberCalm.colors"))
        self.assertEqual(kde.sections(), ["General", "Colors:Window", "Colors:View", "Colors:Button",
                                          "Colors:Selection", "Colors:Tooltip", "WM"])
        r, g, b = (int(P.colors["bg"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertEqual(kde["Colors:Window"]["BackgroundNormal"], f"{r},{g},{b}")
        qt = pf.ini(out("ports/qt5ct/umber-calm.conf"))["ColorScheme"]
        for group in ("active_colors", "inactive_colors", "disabled_colors"):
            entries = qt[group].split(", ")
            self.assertEqual(len(entries), 21, group)
            self.assertEqual(pf.non_hex(entries, re.compile(r"#[0-9A-F]{8}")), [])
        self.assertIn("#FF" + P.colors["bg"][1:], qt["active_colors"])

    def test_gtk_rofi_dunst_waybar_zathura(self):
        self.assertIn(f"@define-color window_bg_color {P.colors['bg']};", out("ports/gtk/gtk.css"))
        self.assertIn(f"bg: {P.colors['bg']};", out("ports/rofi/umber-calm.rasi"))
        dunst = pf.ini(out("ports/dunst/umber-calm.dunstrc"))
        self.assertEqual(dunst.sections(), ["global", "urgency_low", "urgency_normal", "urgency_critical"])
        self.assertEqual(dunst["urgency_critical"]["frame_color"], f'"{P.colors["red"]}"')
        self.assertIn(f"@define-color focus {P.colors['orange']};", out("ports/waybar/umber-calm.css"))
        zathura = out("ports/zathura/umber-calm.zathurarc")
        self.assertIn(f'set default-bg "{P.colors["bg"]}"', zathura)
        self.assertNotIn("0.4", (REPO / "templates/zathura/umber-calm.zathurarc.tmpl").read_text(encoding="utf-8"))

    def test_base24_has_24_slots(self):
        text = out("ports/base24/umber-calm.yaml")
        self.assertIn('system: "base24"', text)
        self.assertEqual(len(re.findall(r'^  base[0-9A-F]{2}: "#[0-9A-F]{6}"$', text, re.M)), 24)
        self.assertIn(f'base00: "{P.colors["bg"]}"', text)

FIREFOX_THEME_COLORS = {
    "frame", "frame_inactive", "tab_background_text", "tab_selected", "tab_text", "tab_line", "tab_loading",
    "tab_background_separator", "toolbar", "toolbar_text", "toolbar_field", "toolbar_field_text",
    "toolbar_field_border", "toolbar_field_focus", "toolbar_field_text_focus", "toolbar_field_border_focus",
    "toolbar_field_highlight", "toolbar_field_highlight_text", "toolbar_field_separator", "toolbar_top_separator",
    "toolbar_bottom_separator", "toolbar_vertical_separator", "popup", "popup_text", "popup_border",
    "popup_highlight", "popup_highlight_text", "sidebar", "sidebar_text", "sidebar_border", "sidebar_highlight",
    "sidebar_highlight_text", "icons", "icons_attention", "ntp_background", "ntp_card_background", "ntp_text",
    "button_background_hover", "button_background_active", "bookmark_text"}  # MDN manifest.json/theme, theme.colors
RISK_PINS = {"discord": r"Vencord (v?\d+\.\d+\.\d+|[0-9a-f]{7,40}) on Discord Stable \d+",
             "spotify": r"Spicetify \d+\.\d+\.\d+ on Spotify \d+(\.[0-9A-Za-z]+)+"}


class AppPorts(unittest.TestCase):
    def test_slack_legacy_string(self):
        parts = out("ports/slack/umber-calm.txt").strip().split(",")
        self.assertEqual(len(parts), 8)
        self.assertEqual(pf.non_hex(parts, pf.HEX6), [])
        self.assertIn("Import theme", port("slack").install)

    def test_firefox_manifest(self):
        data = json.loads(out("ports/firefox/manifest.json"))
        self.assertEqual(data["manifest_version"], 2)
        self.assertEqual(set(data), {"manifest_version", "name", "version", "description", "browser_specific_settings", "theme"})
        self.assertEqual(sorted(set(data["theme"]["colors"]) - FIREFOX_THEME_COLORS), [])
        self.assertEqual(pf.non_hex(data["theme"]["colors"].values()), [])
        self.assertEqual(data["theme"]["colors"]["tab_line"], P.colors["orange"])

    def test_obsidian_manifest_and_min_version(self):
        data = json.loads(out("ports/obsidian/manifest.json"))
        self.assertEqual(data["version"], P.meta["release"])
        self.assertEqual(data["minAppVersion"], port("obsidian").min_version)
        self.assertIn(f"--background-primary: {P.colors['bg']};", out("ports/obsidian/theme.css"))

    def test_other_json_files_parse(self):
        for rel in ("ports/vivaldi/settings.json", "ports/opencode/umber-calm.json"):
            json.loads(out(rel))

    def test_css_family(self):
        self.assertIn(f"--color-umber-bg: {P.colors['bg']};", out("ports/tailwind/umber-calm.css"))
        self.assertIn(f"--umber-bg: {P.colors['bg']};", out("ports/css/umber-calm.css"))
        self.assertIn("@name Umber Calm", out("ports/discord/umber-calm.theme.css"))

    def test_spotify_and_aider(self):
        self.assertIn(f"main               = {P.colors['bg'][1:]}", out("ports/spotify/color.ini"))
        self.assertIn(f'tool-error-color: "{P.colors["red"]}"', out("ports/aider/aider.conf.yml"))

    def test_risk_ports_are_pinned_or_candidates(self):
        for pid, pattern in RISK_PINS.items():
            p = port(pid)
            self.assertTrue(p.risk, pid)
            if p.format_confirmed:
                self.assertRegex(p.target_version, f"^{pattern}$")
            else:
                self.assertTrue(p.target_version.startswith("unpinned"), pid)


# Orca, pinned to stablyai/orca main at cadff971 (see structure.ORCA_FIXTURE for the files read).
ORCA_TOKENS = REPO / f"tests/fixtures/{structure.ORCA_FIXTURE}-theme-tokens.txt"
ORCA_TERMINAL_KEYS = REPO / f"tests/fixtures/{structure.ORCA_FIXTURE}-terminal-keys.txt"
ORCA_ROLES = {  # opaque token -> palette role (or palette color, for chart series and emphasis)
    "--background": "ui.bg", "--editor-surface": "ui.bg", "--foreground": "ui.text",
    "--card": "ui.surface", "--card-foreground": "ui.text", "--popover": "ui.surface", "--popover-foreground": "ui.text",
    "--primary": "ui.text", "--primary-foreground": "ui.bg", "--secondary": "ui.selection_bg",
    "--secondary-foreground": "ui.text", "--muted": "ui.surface", "--muted-foreground": "ui.text_secondary",
    "--accent": "ui.selection_bg", "--accent-foreground": "ui.selection_fg", "--border": "ui.border_strong",
    "--floating-border": "ui.border_strong", "--menu-separator": "ui.border_strong",
    "--input": "ui.border", "--ring": "ui.focus",
    "--chart-1": "blue", "--chart-2": "green", "--chart-3": "yellow", "--chart-4": "purple", "--chart-5": "cyan",
    "--sidebar": "ui.chrome", "--sidebar-foreground": "ui.text", "--sidebar-primary": "ui.text",
    "--sidebar-primary-foreground": "ui.bg", "--sidebar-accent": "ui.selection_bg",
    "--sidebar-accent-foreground": "ui.selection_fg", "--sidebar-border": "ui.border_strong", "--sidebar-ring": "ui.focus",
    "--worktree-sidebar": "ui.chrome", "--worktree-sidebar-foreground": "ui.text",
    "--worktree-sidebar-accent": "ui.surface", "--worktree-sidebar-accent-foreground": "ui.text",
    "--worktree-sidebar-border": "ui.border_strong", "--worktree-sidebar-section-divider": "ui.border_strong",
    "--worktree-sidebar-ring": "ui.focus",
    "--worktree-sidebar-active": "ui.selection_bg", "--worktree-sidebar-active-border": "ui.border_strong",
    "--host-badge-foreground": "ui.text",
    "--tab-bar": "ui.chrome", "--tab-active": "ui.bg", "--tab-active-foreground": "ui.text",
    "--tab-active-indicator": "ui.focus", "--tab-inactive": "ui.chrome", "--tab-inactive-foreground": "ui.text_secondary",
    "--split-divider": "ui.border", "--split-divider-hover": "ui.text_secondary",
    "--chat-bold-foreground": "text_bright", "--chat-muted-foreground": "ui.text_secondary",
    "--chat-inline-code": "ui.bg", "--chat-inline-code-foreground": "syntax.code",
    "--chat-inline-code-border": "ui.border_strong", "--chat-code-block": "ui.bg",
    "--chat-selection": "ui.selection_bg", "--chat-selection-foreground": "ui.selection_fg",
    "--text-link": "syntax.link", "--theme-accent-foreground": "ui.bg", "--diff-added": "diag.diff_add", "--diff-removed": "diag.diff_delete",
    "--git-decoration-added": "diag.diff_add", "--git-decoration-modified": "diag.diff_change",
    "--git-decoration-deleted": "diag.diff_delete", "--git-decoration-renamed": "diag.ok",
    "--git-decoration-untracked": "diag.ok", "--git-decoration-copied": "diag.ok",
    "--git-decoration-ignored": "ui.text_secondary"}
ORCA_TINTS = {  # translucent token -> (palette role, alpha); Orca paints these over the layer its checks name
    "--host-badge": ("ui.text", "17"), "--chat-user-message": ("ui.text", "12"),
    # Painted over the editor, text at 28 lands on the selection color (overlay), and find matches still show through.
    "--editor-selection": ("ui.text", "28"),
    # 12 % lines plus 12 % changed words stack to the 22 % diff tint, as in VS Code; the gutter takes the 22 % itself.
    "--diff-added-background": ("diag.diff_add", "1E"), "--diff-added-emphasis": ("diag.diff_add", "1D"),
    "--diff-added-gutter": ("diag.diff_add", "38"), "--diff-removed-background": ("diag.diff_delete", "1E"),
    "--diff-removed-emphasis": ("diag.diff_delete", "1D"), "--diff-removed-gutter": ("diag.diff_delete", "38")}
# --tab-active-indicator is ignored from Orca 1.4.292; it is still set for the older versions the port supports.
ORCA_FOCUS = {"--ring", "--sidebar-ring", "--worktree-sidebar-ring", "--tab-active-indicator"}
ORCA_TERMINAL_ROLES = {"background": "term.background", "foreground": "term.foreground", "cursor": "term.cursor",
                       "cursorAccent": "term.cursor_text", "selectionBackground": "term.selection_bg",
                       "selectionForeground": "term.selection_fg", "bold": "term.foreground"}
ORCA_ANSI = {"black": "black", "red": "red", "green": "green", "yellow": "yellow", "blue": "blue", "magenta": "magenta",
             "cyan": "cyan", "white": "white", "brightBlack": "bright_black", "brightRed": "bright_red",
             "brightGreen": "bright_green", "brightYellow": "bright_yellow", "brightBlue": "bright_blue",
             "brightMagenta": "bright_magenta", "brightCyan": "bright_cyan", "brightWhite": "bright_white"}
# Orca's derived chat colors (src/shared/plugins/artifacts/plugin-theme-css-fallbacks.ts, dark base): name ->
# (percent of --foreground, the color it is mixed into).
ORCA_CHAT_DERIVED = (("--chat-canvas", 5, "--background"), ("--chat-foreground", 88, "--chat-canvas"),
                     ("--chat-foreground-strong", 98, "--chat-canvas"), ("--chat-code-foreground", 85, "--chat-canvas"),
                     ("--chat-link", 30, "--text-link"), ("--chat-diff-added", 30, "--diff-added"),
                     ("--chat-diff-removed", 30, "--diff-removed"))


def orca_role(name: str) -> str:
    return P.resolve(name) if "." in name else P.colors[name]


def orca_effective() -> dict[str, str]:
    """The theme's tokens plus the chat colors Orca derives from them, as its contrast checks see them."""
    effective = dict(json.loads(out("ports/orca/themes/umber-calm.json"))["tokens"])
    for name, percent, into in ORCA_CHAT_DERIVED:
        effective[name] = color.blend(effective["--foreground"], effective[into], Fraction(percent, 100))
    return effective


def orca_painted(token: str, over: tuple[str, ...], e: dict[str, str]) -> str:
    """`token` composited over the `over` layers (topmost first, the last one opaque)."""
    if not over:
        return e[token]
    base = e[over[-1]]
    for layer in reversed(over[:-1]):
        base = composite(e[layer], base)
    return composite(e[token], base)


def orca_contrast_rules() -> list[tuple[str, str, tuple[str, ...], float]]:
    """(surface, text, layers beneath the surface, floor): src/renderer/src/app-shell/appearance/
    plugin-theme-contrast-rules.ts at cadff971. The code-block/muted pair also passes there when no worse than on the chat; it clears 4.5 here anyway."""
    def pair(surface, text, over=()):
        return (surface, text, tuple(over), 4.5)

    def chat(surface, text, under=()):
        return pair(surface, text, (*under, "--chat-canvas"))
    rules = [pair(s, t) for s, t in (
        ("--background", "--foreground"), ("--background", "--muted-foreground"), ("--editor-surface", "--foreground"),
        ("--editor-surface", "--muted-foreground"), ("--card", "--card-foreground"), ("--popover", "--popover-foreground"),
        ("--primary", "--primary-foreground"), ("--secondary", "--secondary-foreground"),
        ("--muted", "--muted-foreground"), ("--accent", "--accent-foreground"), ("--sidebar", "--sidebar-foreground"),
        ("--sidebar-primary", "--sidebar-primary-foreground"), ("--sidebar-accent", "--sidebar-accent-foreground"),
        ("--worktree-sidebar", "--worktree-sidebar-foreground"),
        ("--worktree-sidebar-accent", "--worktree-sidebar-accent-foreground"),
        ("--editor-surface", "--text-link"), ("--text-link", "--theme-accent-foreground"),
        ("--chat-canvas", "--chat-bold-foreground"), ("--chat-canvas", "--chat-muted-foreground"))]
    rules += [pair(s, t, ["--tab-bar"]) for s, t in (("--tab-active", "--tab-active-foreground"),
              ("--tab-inactive", "--tab-inactive-foreground"), ("--tab-inactive", "--tab-active-foreground"))]
    rules += [pair("--editor-selection", "--foreground", ["--editor-surface"]),
              pair("--worktree-sidebar-active", "--worktree-sidebar-foreground", ["--worktree-sidebar"]),
              pair("--host-badge", "--host-badge-foreground", ["--worktree-sidebar"]),
              chat("--chat-user-message", "--chat-foreground-strong"), chat("--chat-user-message", "--chat-bold-foreground"),
              chat("--chat-user-message", "--chat-link"), chat("--chat-code-block", "--chat-code-foreground"),
              chat("--chat-code-block", "--chat-foreground"), chat("--chat-code-block", "--chat-muted-foreground")]
    for side in ("added", "removed"):
        rules += [pair(f"--diff-{side}-background", "--foreground", ["--editor-surface"]),
                  pair(f"--diff-{side}-emphasis", "--foreground", ["--editor-surface"]),
                  pair(f"--diff-{side}-background", f"--chat-diff-{side}", ["--chat-canvas"]),
                  chat(f"--diff-{side}-background", f"--chat-diff-{side}", ["--chat-code-block"])]
    for under in ((), ("--chat-user-message",)):
        rules += [chat("--chat-inline-code", "--chat-inline-code-foreground", under),
                  chat("--chat-inline-code", "--chat-link", under)]
    for under in ((), ("--chat-user-message",), ("--chat-code-block",), ("--chat-inline-code",),
                  ("--chat-inline-code", "--chat-user-message")):
        rules.append(chat("--chat-selection", "--chat-selection-foreground", under))
    rules += [("--sidebar", f"--git-decoration-{status}", (), 3.0)
              for status in ("added", "modified", "deleted", "renamed", "untracked", "copied", "ignored")]
    return rules


class OrcaPort(unittest.TestCase):
    def setUp(self):
        self.theme = json.loads(out("ports/orca/themes/umber-calm.json"))
        self.t = self.theme["tokens"]
        self.term = json.loads(out("ports/orca/terminal/umber-calm.json"))["terminal"]
        self.e = orca_effective()

    def test_pinned_to_main_at_the_fixture_commit(self):
        p = port("orca")
        self.assertEqual(p.target_version, "main (cadff971)")
        self.assertEqual(structure.ORCA_FIXTURE, "orca-main-cadff971")
        self.assertIn("/stablyai/orca/blob/main/", p.docs)

    def test_sets_every_token_and_terminal_key(self):
        known = set(ORCA_TOKENS.read_text(encoding="utf-8").split())
        self.assertEqual(set(ORCA_ROLES) | set(ORCA_TINTS), known)
        self.assertFalse(set(ORCA_ROLES) & set(ORCA_TINTS))
        self.assertEqual(set(self.t), known)
        self.assertEqual(set(ORCA_TINTS) | {"--worktree-sidebar-active", "--chat-inline-code", "--chat-code-block",
                                            "--chat-selection"}, structure.ORCA_TRANSLUCENT)
        self.assertEqual(set(self.term), set(ORCA_TERMINAL_KEYS.read_text(encoding="utf-8").split()))

    def test_follows_the_roles(self):
        for name, role in ORCA_ROLES.items():
            self.assertEqual(self.t[name], orca_role(role), name)
        for name, (role, alpha) in ORCA_TINTS.items():
            self.assertEqual(self.t[name], orca_role(role) + alpha, name)
        for name, role in ORCA_TERMINAL_ROLES.items():
            self.assertEqual(self.term[name], P.resolve(role), name)
        for name, slot in ORCA_ANSI.items():
            self.assertEqual(self.term[name], P.ansi[slot], name)

    def test_orange_marks_only_focus(self):
        orange = P.resolve("ui.focus")
        self.assertEqual({k for k, v in self.t.items() if v[:7] == orange}, ORCA_FOCUS)
        self.assertEqual({k for k, v in self.term.items() if v == orange}, {"cursor"})

    def test_red_marks_only_deletions(self):
        reds = {P.ansi["red"], P.ansi["bright_red"]}
        self.assertEqual({k for k, v in self.t.items() if v[:7] in reds},
                         {"--diff-removed", "--diff-removed-background", "--diff-removed-emphasis",
                          "--diff-removed-gutter", "--git-decoration-deleted"})
        self.assertEqual({k for k, v in self.term.items() if v in reds}, {"red", "brightRed"})

    def test_every_check_orca_runs_passes(self):
        """A pair under its floor makes Orca drop the theme's colors for it and paint its own."""
        for surface, text, over, floor in orca_contrast_rules():
            drawn = orca_painted(surface, over, self.e)
            self.assertEqual(len(drawn), 7, f"{surface} must end opaque over {over}")
            self.assertEqual(len(self.e[text]), 7, f"{text} must be opaque")
            self.assertGreaterEqual(color.contrast(self.e[text], drawn), floor, f"{text} on {surface} over {over}")
        for ring, surface in (("--ring", "--background"), ("--sidebar-ring", "--sidebar"),
                              ("--worktree-sidebar-ring", "--worktree-sidebar")):
            self.assertGreaterEqual(color.contrast(self.t[ring], self.t[surface]), 2.0, ring)
        for border in ("--border", "--floating-border", "--menu-separator", "--input", "--sidebar-border",
                       "--worktree-sidebar-border", "--worktree-sidebar-section-divider",
                       "--worktree-sidebar-active-border", "--split-divider", "--split-divider-hover",
                       "--chat-inline-code-border"):
            self.assertRegex(self.t[border], f"^{HEX}$", border)

    def test_rows_and_chat_surfaces_stay_distinct(self):
        rows = [self.t["--worktree-sidebar"], self.t["--worktree-sidebar-accent"], self.t["--worktree-sidebar-active"]]
        steps = [color.contrast(row, rows[0]) for row in rows]
        self.assertEqual(steps, sorted(set(steps)), "sidebar, hovered row and current workspace rise in that order")
        for row in rows:
            self.assertNotEqual(composite(self.t["--host-badge"], row), row)
            self.assertGreaterEqual(color.contrast(self.t["--host-badge-foreground"],
                                                   composite(self.t["--host-badge"], row)), 4.5)
        bubble = orca_painted("--chat-user-message", ("--chat-canvas",), self.e)
        self.assertEqual(len({self.e["--chat-canvas"], bubble, self.t["--chat-selection"], self.t["--chat-code-block"]}), 4)

    def test_code_colors_clear_orcas_floor(self):
        for rule in self.theme["tokenColors"]:
            fg = rule["settings"].get("foreground")
            if fg:
                self.assertGreaterEqual(color.contrast(fg, self.t["--editor-surface"]), 4.5, rule["scope"])

    def test_manifest(self):
        data = json.loads(out("ports/orca/orca-plugin.json"))
        self.assertEqual((data["id"], data["name"], data["version"]), (P.meta["slug"], P.meta["name"], P.meta["release"]))
        self.assertEqual(data["engines"]["orca"], f">={port('orca').min_version}")
        self.assertNotIn("publisher", data)
        self.assertEqual([e["id"] for e in data["contributes"]["themes"] + data["contributes"]["terminalThemes"]],
                         [P.meta["slug"]] * 2)


if __name__ == "__main__":
    unittest.main()
