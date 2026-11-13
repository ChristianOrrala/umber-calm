import json, re, shutil, subprocess, unittest
from tests.helpers import REPO, load_real_palette
from umber import checks, color, cvd, pageplay, palettepage, readability

P = load_real_palette()
CORE = REPO / "tools/umber/play_core.js"
BASE = {"colors": P.colors, "ansi": P.ansi}
DATA = pageplay.data(P)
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
        self.assertEqual(node("p.map(U.parseHex)", ["#12", "red", "#e08374", "E08374"]), [None, None, [224, 131, 116], None])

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
        self.assertEqual([tuple(p) for p in d["pairs"]], readability.PAIRS)
        self.assertEqual(set(d["messages"]), {"floor", "too_bright", "uneven", "too_saturated", "bg_too_dark", "too_close", "red_elsewhere", "focus_shared"})
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}", json.dumps(d)))

    def test_message_wording(self):
        text = " ".join(pageplay.MESSAGES.values())
        for label, pattern in checks.WORDING_PATTERNS:
            self.assertIsNone(pattern.search(text), label)


class PanelTest(unittest.TestCase):
    def test_the_panel_is_hidden_until_the_script_runs(self):
        self.assertIn('<aside class="panel" id="play" hidden>', PAGE)
        self.assertNotIn('class="play"', PAGE.split("<script", 1)[0])
        self.assertRegex(STYLE, r"body\.play \.page\s*\{[^}]*grid-template-columns")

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

    @unittest.skipUnless(shutil.which("node"), "Node is not installed")
    def test_both_scripts_parse(self):
        for name in ("play_core.js", "play_ui.js"):
            done = subprocess.run(["node", "--check", str(REPO / "tools/umber" / name)], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
