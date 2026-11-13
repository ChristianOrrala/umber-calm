import json, re, shutil, subprocess, unittest
from tests.helpers import REPO, load_real_palette
from umber import checks, color, cvd, pageplay, palettepage, readability

P = load_real_palette()
CORE = REPO / "tools/umber/play_core.js"
BASE = {"colors": P.colors, "ansi": P.ansi}
DATA = json.loads(pageplay.data_block(P))   # what the page carries: keys sorted
PAGE = palettepage.render(P)
STYLE = re.search(r"<style>(.*?)</style>", PAGE, re.S).group(1)


def node(expr, payload):
    """`expr` evaluated under Node with play_core.js as `U` and `payload` (sent as JSON on stdin) as `p`."""
    program = (f"const U = require({json.dumps(str(CORE))});"
               "const p = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
               f"process.stdout.write(JSON.stringify({expr}));")
    done = subprocess.run(["node", "-e", program], input=json.dumps(payload), capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


@unittest.skipUnless(shutil.which("node"), "Node is not installed: the script's math is not compared with the build's here")
class CoreParityTest(unittest.TestCase):
    def test_contrast_blend_and_delta_e_match_the_build(self):
        hexes = list(P.colors.values()) + ["#000000", "#FFFFFF", "#7F7F7F"]
        pairs = [(a, b) for a in hexes for b in hexes]
        got = node("p.map(([a,b]) => [U.contrast(a,b), U.deltaE(a,b)])", pairs)
        for (a, b), (c, d) in zip(pairs, got):
            self.assertAlmostEqual(c, color.contrast(a, b), places=9)
            self.assertAlmostEqual(d, color.delta_e_ok(a, b), places=9)
        cases = [(a, P.colors["bg"], t / 100) for a in hexes for t in range(0, 41)]
        self.assertEqual(node("p.map(([a,b,t]) => U.blend(a,b,t))", cases), [color.blend(a, b, t) for a, b, t in cases])

    def test_adjust_keeps_a_color_it_does_not_move(self):
        self.assertEqual(node("p.map(h => U.adjust(h, 0, 0))", list(P.colors.values())), list(P.colors.values()))

    def test_adjust_always_gives_a_color(self):
        cases = [(h, dl, dc) for h in P.colors.values() for dl in (-20, 20) for dc in (-50, 50)]
        for hx in node("p.map(([h,l,c]) => U.adjust(h,l,c))", cases):
            self.assertRegex(hx, r"^#[0-9A-F]{6}$")

    def test_lighter_is_lighter(self):
        for name in ("muted", "orange", "bg"):
            up, down = node("[U.adjust(p, 6, 0), U.adjust(p, -6, 0)]", P.colors[name])
            self.assertGreater(color.luminance(up), color.luminance(P.colors[name]))
            self.assertLess(color.luminance(down), color.luminance(P.colors[name]))

    def test_hex_field_input(self):
        self.assertEqual(node("p.map(U.parseHex)", ["#12", "red", "#e08374", "E08374"]), [None, None, [224, 131, 116], [224, 131, 116]])

    def test_the_base_palette_has_no_findings(self):
        self.assertEqual(node("U.evaluate(U.resolve(p.base, {}, p.data), p.data)", {"base": BASE, "data": DATA}), [])

    def test_findings(self):
        def keys(state):
            return [(f["level"], f["key"]) for f in node("U.evaluate(U.resolve(p.base, p.state, p.data), p.data)", {"base": BASE, "data": DATA, "state": state})]
        self.assertIn(("floor", "muted on bg"), keys({"colors": {"muted": {"dl": -5}}}))
        self.assertIn(("away", "focus_shared"), keys({"roles": {"ui.focus": "green", "term.cursor": "green"}}))
        self.assertIn(("away", "red_elsewhere"), keys({"roles": {"syntax.keyword": "red"}}))
        self.assertIn(("away", "uneven"), keys({"colors": {"yellow": {"dl": 8}}}))
        self.assertIn(("away", "bg_too_dark"), keys({"colors": {"bg": {"dl": -6}}}))

    def test_more_findings(self):
        def found(state):
            return node("U.evaluate(U.resolve(p.base, p.state, p.data), p.data).map(f => [f.level, f.key, f.at, f.text])",
                        {"base": BASE, "data": DATA, "state": state})
        def keys(state):
            return [(lv, k, at) for lv, k, at, _ in found(state)]
        self.assertIn(("away", "too_bright", "text_bright"), keys({"colors": {"text_bright": {"dl": 5}}}))
        saturated = [t for lv, k, at, t in found({"colors": {"red": {"dc": 50}}}) if k == "too_saturated"]
        self.assertEqual(len(saturated), 1)
        self.assertRegex(saturated[0], r"% more colorful .* the limit is 15 %")
        self.assertIn("too_close", [k for _, k, _ in keys({"colors": {"blue": {"dl": 3}}})])
        self.assertIn(("away", "uneven", "orange"), keys({"colors": {"orange": {"dl": 10}}}))
        self.assertNotIn("uneven", [k for _, k, _ in keys({"colors": {"red": {"dl": -3}}})])   # red sits low on purpose
        dark = [t for _, k, _, t in found({"colors": {"blue": {"dl": -3}}}) if k == "uneven"]
        self.assertTrue(dark and "below" in dark[0] and "loud" not in dark[0], dark)

    def test_a_role_on_another_color_keeps_its_floor(self):
        def floors(state):
            return [(k, at) for lv, k, at in node("U.evaluate(U.resolve(p.base, p.state, p.data), p.data).map(f => [f.level, f.key, f.at])",
                                                  {"base": BASE, "data": DATA, "state": state}) if lv == "floor"]
        self.assertIn(("syntax.comment on ui.bg", "syntax.comment"), floors({"roles": {"syntax.comment": "inactive"}}))
        self.assertIn(("ui.focus on ui.bg", "ui.focus"), floors({"roles": {"ui.focus": "inactive"}}))
        self.assertTrue(any(at == "ui.bg" for _, at in floors({"roles": {"ui.bg": "text"}})))
        self.assertTrue(any(at == "ui.text" for _, at in floors({"roles": {"ui.text": "bg_dim"}})))

    def test_one_message_per_control_under_the_control_used(self):
        def summary(state):
            return node("U.summarize(U.evaluate(U.resolve(p.base, p.state, p.data), p.data), p.data)",
                        {"base": BASE, "data": DATA, "state": state})
        muted = summary({"colors": {"muted": {"dl": -5}}})
        self.assertEqual([(m["level"], m["at"]) for m in muted], [("floor", "muted")])
        self.assertTrue(muted[0]["text"].startswith("Too little contrast for muted on "), muted[0]["text"])
        self.assertIn("And 6 more places", muted[0]["text"])
        focus = summary({"roles": {"ui.focus": "green"}})
        self.assertEqual([(m["level"], m["at"]) for m in focus], [("away", "ui.focus")])
        self.assertIn("added lines, success marks, inline code and strings", focus[0]["text"])
        red = summary({"colors": {"red": {"dl": -10}}})
        self.assertEqual({m["at"] for m in red}, {"red"})              # no copy under bg for the terminal's red

    def test_messages_are_plain_and_true(self):
        states = [{"colors": {"muted": {"dl": -5}}}, {"colors": {"bg": {"dl": 6}}}, {"colors": {"bg": {"dl": -6}}},
                  {"colors": {"red": {"dc": 50}, "blue": {"dl": 3}, "dim_text": {"dl": -3}}},
                  {"roles": {"ui.focus": "green", "syntax.keyword": "red", "diag.ok": "orange"}},
                  {"roles": {"ui.selection_bg": "text"}}, {"tints": {"diff": 0.4, "search": 0.4}}]
        texts = []
        for state in states:
            r = "U.resolve(p.base, p.state, p.data)"
            texts += node(f"(() => {{ const f = U.evaluate({r}, p.data); return f.map(x => x.text).concat(U.summarize(f, p.data).map(x => x.text)); }})()",
                          {"base": BASE, "data": DATA, "state": state})
        self.assertGreater(len(texts), 20)
        for text in texts:
            self.assertIsNone(re.search(r"\(E\d\)|chroma|\b(?:syntax|ui|diag|term|ansi)\.[a-z]|\{\w+\}", text), text)
            for label, pattern in checks.WORDING_PATTERNS:
                self.assertIsNone(pattern.search(text), label)
        moved = " ".join(node("U.evaluate(U.resolve(p.base, p.state, p.data), p.data).map(f => f.text)",
                              {"base": BASE, "data": DATA, "state": {"colors": {"bg": {"dl": 6}}}}))
        self.assertNotIn("brightest base accent", moved)                 # the base band does not hold on a new background
        refused = node("U.evaluate(U.resolve(p.base, p.state, p.data), p.data).map(f => f.text)",
                       {"base": BASE, "data": DATA, "state": {"roles": {"syntax.keyword": "orange"}}})
        self.assertTrue(any("palette file does not accept red or orange" in t for t in refused), refused)

    def test_numbers_never_look_equal_when_they_differ(self):
        self.assertEqual(node("p.map(([a,b]) => U.distinct(a,b))", [[4.47, 4.5], [4.2, 4.5], [4.499, 4.5], [9.71, 9.3]]),
                         [["4.47", "4.5"], ["4.2", "4.5"], ["4.499", "4.5"], ["9.7", "9.3"]])

    def test_saved_changes_that_no_longer_fit_are_dropped(self):
        saved = {"colors": {"pink": {"dl": 3}, "muted": {"dl": 999}, "red": {"hex": "nope"}, "orange": {"dl": 6}},
                 "roles": {"ui.focus": "pink", "ui.nothing": "green", "term.cursor": "green"}, "tints": {"diag": 7, "search": 0.2}, "x": 1}
        self.assertEqual(node("U.sanitize(p.saved, p.data)", {"saved": saved, "data": DATA}),
                         {"colors": {"orange": {"dl": 6}}, "roles": {"term.cursor": "green"}, "tints": {"search": 0.2}})
        self.assertEqual(node("U.sanitize(p, {})", "junk"), {"colors": {}, "roles": {}, "tints": {}})

    def test_copy_as_text(self):
        state = {"colors": {"orange": {"dl": 6}}, "roles": {"ui.focus": "green"}}
        text = node("(() => { const r = U.resolve(p.base, p.state, p.data); return U.toText(p.base, p.state, r, U.evaluate(r, p.data), p.data); })()",
                    {"base": BASE, "data": DATA, "state": state})
        self.assertTrue(text.startswith(f"# Umber Calm {P.meta['release']}: changes from the base palette\n[colors]\norange = \"#"))
        self.assertIn("# base #EDA97C, lightness +6", text)
        self.assertIn('[roles.ui]\nfocus = "green"', text)
        self.assertIn("# base orange", text)
        self.assertIn("# Away from Umber Calm\n", text)
        self.assertNotIn("# Below a floor", text)


class DataTest(unittest.TestCase):
    def test_thresholds_come_from_the_base_palette(self):
        t = pageplay.thresholds(P)
        self.assertAlmostEqual(t["too_bright"], color.contrast(P.colors["text_bright"], P.colors["bg"]))
        self.assertEqual([round(v, 1) for v in t["band"]], [7.0, 9.3])
        self.assertAlmostEqual(t["min_delta_e"], color.delta_e_ok(P.colors["cyan"], P.colors["blue"]))

    def test_data_mirrors_the_palette_and_the_measured_pairs(self):
        d = pageplay.data(P)
        self.assertEqual(d["roles"], P.roles)
        owned = set(P.colors.values())
        self.assertEqual([tuple(p) for p in d["pairs"]],
                         [p for p in readability.PAIRS if not (p[1].startswith("ansi.") and P.ansi[p[1][5:]] in owned)])
        self.assertNotIn("ansi.red on bg", [p[0] for p in d["pairs"]])
        self.assertIn("ansi.bright_red on bg", [p[0] for p in d["pairs"]])
        self.assertEqual(set(d["messages"]), {"floor", "more", "too_bright", "uneven_bright", "uneven_dark", "uneven_spread",
                                              "too_saturated", "bg_too_dark", "too_close", "red_elsewhere", "focus_shared", "refused"})
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}", json.dumps(d)))

    def test_role_pairs_keep_their_base_colors_floor(self):
        pairs = {p[0]: p for p in pageplay.role_pairs(P)}
        self.assertEqual(pairs["syntax.comment on ui.bg"][3], 4.5)
        self.assertEqual(pairs["ui.focus on ui.surface"][3], 3.0)
        self.assertEqual(pairs["ui.selection_fg on ui.selection_bg"][1:], ["ui.selection_fg", "ui.selection_bg", 4.5])
        self.assertIn("ui.text_dim on ui.bg", pairs)
        self.assertNotIn("ui.text_dim on ui.surface", pairs)   # dim_text is only measured on bg
        self.assertNotIn("ui.border on ui.bg", pairs)          # lines and icons carry no text
        for label, fg, bg, minimum in pairs.values():
            self.assertGreaterEqual(color.contrast(P.resolve(fg), P.resolve(bg)), minimum, label)

    def test_every_background_and_role_has_plain_words(self):
        d = pageplay.data(P)
        for _, fg, bg, _ in d["pairs"] + d["role_pairs"]:
            self.assertIn(bg, d["places"])
            if "." in fg:
                self.assertIn(fg, d["words"])
        for contract, roles in P.roles.items():
            for role in roles:
                self.assertIn(f"{contract}.{role}", d["words"])

    def test_message_wording(self):
        text = " ".join(pageplay.MESSAGES.values())
        for label, pattern in checks.WORDING_PATTERNS:
            self.assertIsNone(pattern.search(text), label)


class PanelTest(unittest.TestCase):
    def test_the_panel_is_hidden_until_the_script_runs(self):
        self.assertIn('<aside class="panel" id="play" aria-labelledby="play-title" hidden>', PAGE)
        self.assertIn('<h2 id="play-title">Edit</h2>', PAGE)
        self.assertNotIn('class="play"', PAGE.split("<script", 1)[0])
        self.assertRegex(STYLE, r"body\.play \.page\s*\{[^}]*grid-template-columns")

    def test_the_panel_has_the_words_a_phone_needs(self):
        self.assertIn('<a class="jump" href="#demo">See them in the demo</a>', PAGE)   # the effect is far below the panel
        self.assertRegex(STYLE, r"min-width: 1100px\) \{ body\.play \.jump \{ display: none; \}")
        self.assertIn("matchMedia(\"(max-width: 1099px)\")", PAGE)                      # colors folded on a narrow screen
        self.assertIn(">More</summary>", PAGE)

    def test_controls_answer_the_pointer(self):
        self.assertIn("body.play .panel button:hover:not(:disabled)", STYLE)
        self.assertRegex(STYLE, r"body\.play \.pfoot button:hover:not\(:disabled\) \{ border-color: var\(--fixed-text\); \}")   # the footer reads only fixed colors

    def test_the_open_more_control_joins_its_controls(self):
        # Open, "More" sits at the right end of the first control row instead of alone on a row of its own.
        self.assertRegex(STYLE, r"body\.play \.pc \.more\[open\] \{[^}]*position: relative")
        self.assertRegex(STYLE, r"body\.play \.pc \.more\[open\] > summary \{[^}]*position: absolute[^}]*top: 0[^}]*right: 0")
        self.assertRegex(STYLE, r"body\.play \.mx \{[^}]*padding: [^;}]*52px")
        self.assertRegex(STYLE, r"body\.play \.mx \{[^}]*grid-template-columns: 6\.5em")   # labels wrap, so the hex field keeps its width

    def test_show_base_says_what_it_is_doing(self):
        self.assertIn("Showing the base palette. Your changes are kept.", PAGE)    # footer and live region while the base shows
        self.assertIn("Show my changes", PAGE)                                    # the button names the way back
        self.assertIn('<button type="button" data-k="reset">Reset color</button>', PAGE)

    def test_show_base_has_no_pressed_state(self):
        # The label already says which way it will switch; aria-pressed on top would read two opposite things.
        self.assertIn('<button type="button" id="play-base">Show base</button>', PAGE)
        self.assertNotIn("aria-pressed", PAGE)
        self.assertIn("body.play .panel button.on {", STYLE)
        self.assertIn('el.classList.toggle("on", showingBase)', PAGE)

    def test_the_color_rows_have_a_header(self):
        self.assertIn('<div class="pch" aria-hidden="true">', PAGE)
        self.assertIn("lightness", PAGE.split('class="pch"', 1)[1].split("</div>", 1)[0])

    def test_controls_are_at_least_24_px_tall(self):
        for rule in ("input[type=range] { width: 100%; height: 24px", "input[type=color] { width: 32px; height: 24px"):
            self.assertIn(rule, STYLE)

    def test_every_color_role_and_tint_has_a_control(self):
        for name in P.colors:
            self.assertRegex(PAGE, rf'data-color="{name}"[^>]*>.*?<input type="color"', name)
        for contract, roles in P.roles.items():
            for role, base in roles.items():
                row = re.search(rf'data-role="{contract}\.{role}".*?</select>', PAGE, re.S).group(0)
                self.assertEqual(row.count("<option"), len(P.colors))
                self.assertIn(f"<option selected>{base} (base)</option>", row)
        self.assertEqual(sorted(re.findall(r'data-tint="([a-z]+)"', PAGE)), ["diag", "diff", "search"])

    def test_one_script_and_nothing_loaded(self):
        scripts = re.findall(r"<script([^>]*)>(.*?)</script>", PAGE, re.S)
        self.assertEqual([a.strip() for a, _ in scripts], ['type="application/json" id="play-data"', ""])
        code = scripts[1][1]
        for token in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon", "import(", "http"):
            self.assertNotIn(token, code)
        for body in (scripts[0][1], code):
            self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}\b", body))
        self.assertIn("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'\">", PAGE)
        for token in ("<link", "<iframe", "src=", "@import"):
            self.assertNotIn(token, PAGE)
        self.assertEqual(re.findall(r"url\((?!#cvd-)", PAGE), [])

    def test_undo_and_reset_stay_readable(self):
        rule = re.search(r"body\.play \.pfoot[^{]*\{([^}]*)\}", STYLE).group(1)
        self.assertIn("var(--fixed-bg)", rule)
        self.assertIn("var(--fixed-text)", rule)
        self.assertEqual(re.findall(r"var\(--(?!fixed-)", rule), [])

    def test_the_filters_follow_the_color_vision_code(self):
        for kind, m in cvd.MATRICES.items():
            block = re.search(rf'<filter id="cvd-{kind}".*?</filter>', PAGE, re.S).group(0)
            for value in m[0]:
                self.assertIn(f"{value:g}", block)

    def test_every_tint_has_a_place_for_its_messages(self):
        for name in P.tints:
            self.assertRegex(PAGE, rf'<div class="pt" data-at="tint\.{name}">.*?<div class="pms"></div></div>')

    def test_the_footer_focus_ring_is_fixed(self):
        rule = re.search(r"body\.play \.pfoot :focus-visible\s*\{([^}]*)\}", STYLE).group(1)
        self.assertEqual(re.findall(r"var\(--(?!fixed-)", rule), [])
        self.assertIn("var(--fixed-text)", rule)

    def test_the_role_menus_fit_their_longest_name(self):
        columns = re.search(r"body\.play \.pr \{[^}]*grid-template-columns: ([^;]*);", STYLE).group(1)
        self.assertGreaterEqual(int(columns.split()[-1].removesuffix("px")), 160)   # "text_bright (base)" in full

    def test_the_demo_stacks_by_its_own_width(self):
        self.assertRegex(STYLE, r"\.win \{ container: demo / inline-size;")
        narrow = re.search(r"@container demo \(max-width: (\d+)px\) \{([^@]*)\}\n", STYLE)
        self.assertIn(".body, .low { grid-template-columns: minmax(0, 1fr); }", narrow.group(2))
        self.assertRegex(STYLE, r"@container demo \(max-width: \d+px\) \{\s*\.pop \{ display: none; \}")

    def test_the_data_block_is_the_data(self):
        block = re.search(r'<script type="application/json" id="play-data">(.*?)</script>', PAGE, re.S).group(1)
        self.assertEqual(json.loads(block), json.loads(json.dumps(pageplay.data(P))))


class WiringTest(unittest.TestCase):
    def test_the_script_uses_storage_and_clipboard_defensively(self):
        ui = (REPO / "tools/umber/play_ui.js").read_text(encoding="utf-8")
        self.assertIn('"umber-calm-play-v1"', ui)
        self.assertGreaterEqual(ui.count("try {"), 3)   # reading storage, writing storage, the clipboard
        self.assertIn("UmberPlay.sanitize(", ui)
        self.assertIn("aria-invalid", ui)
        self.assertNotIn("innerHTML", ui)                # text goes in as text
        self.assertNotIn("Rebuild", ui)                  # the self-check warning speaks to visitors
        self.assertIn("#terminal .two", ui)              # View as covers the samples below the demo
        self.assertIn("U.summarize(", ui)

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_both_scripts_parse(self):
        for name in ("play_core.js", "play_ui.js"):
            done = subprocess.run(["node", "--check", str(REPO / "tools/umber" / name)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
