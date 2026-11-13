import html, re, unittest
from html.parser import HTMLParser
from tests.helpers import REPO, load_real_palette, tempdir, write_temp_palette
from umber import checks, color, docsgen, hygiene, outputs, palette, palettepage, readability
from umber.palette import PaletteError

P = load_real_palette()
GUIDE = (REPO / "docs/style-guide.md").read_text(encoding="utf-8")

class DataTest(unittest.TestCase):
    def test_groups_cover_every_color_once(self):
        names = [n for _, group in palettepage.GROUPS for n in group]
        self.assertEqual(sorted(names), sorted(P.colors))
        self.assertEqual(len(names), len(set(names)))

    def test_purpose_matches_the_style_guide(self):
        rows = dict(re.findall(r"^\| `([a-z_]+)` \| `#[0-9A-F]{6}` \| (.+?) \|$", GUIDE, re.M))
        self.assertEqual(palettepage.PURPOSE, {k: re.sub(r" \(.*\)$", "", v) for k, v in rows.items()})

    def test_seen_is_plain_words(self):
        self.assertEqual(set(palettepage.SEEN), set(P.colors))
        for text in palettepage.SEEN.values():
            self.assertIsNone(re.search(r"\b(?:syntax|ui|diag|term|ansi)\.", text))

    def test_roles_using(self):
        self.assertEqual(palettepage.roles_using(P, "orange"), ["ui.focus", "term.cursor"])
        self.assertIn("ansi.bright_black", palettepage.roles_using(P, "dim_text"))
        every = [r for name in P.colors for r in palettepage.roles_using(P, name)]
        for contract, roles in P.roles.items():
            for role in roles:
                self.assertIn(f"{contract}.{role}", every)

    def test_contrast_on_bg(self):
        self.assertEqual(palettepage.contrast_on_bg(P, "text"), ("10.1", "4.5"))
        self.assertEqual(palettepage.contrast_on_bg(P, "dim_text"), ("3.45", "3.4"))
        self.assertEqual(palettepage.contrast_on_bg(P, "inactive"), ("2.2", ""))
        self.assertEqual(palettepage.contrast_on_bg(P, "surface"), ("", ""))
        self.assertEqual(palettepage.contrast_on_bg(P, "text_bright"), ("13.0", ""))

    def test_states_are_measured(self):
        states = palettepage.states(P)
        self.assertEqual(len(states), 15)
        allowed = readability.measured_blends(P) | set(P.colors.values())
        for s in states:
            self.assertIn(s.bg, allowed, s.label)
            self.assertEqual(s.ratio, color.contrast(s.fg, s.bg), s.label)
        self.assertEqual([s.bg for s in states[1:2]], ["#423C2E"])

    def test_an_unknown_color_stops_the_build(self):
        with tempdir() as tmp:
            path = write_temp_palette(tmp, {'purple      = "#C9A0C0"': 'purple      = "#C9A0C0"\npink        = "#D0A0B0"'})
            with self.assertRaisesRegex(PaletteError, "pink"):
                palettepage.check_coverage(palette.load(path))

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

def open_tags_left(page):
    """Tags still open at the end of the page, or a mismatch: html.parser and a stack of non-void tags."""
    stack, problems = [], []
    class Parser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag not in VOID:
                stack.append(tag)
        def handle_endtag(self, tag):
            if not stack or stack[-1] != tag:
                problems.append(f"unexpected </{tag}> after {stack[-3:]}")
            else:
                stack.pop()
    Parser().feed(page)
    return problems + stack

PAGE = palettepage.render(P)
STYLE = re.search(r"<style>(.*?)</style>", PAGE, re.S).group(1)
ROOT = re.search(r":root \{(.*?)\}", STYLE, re.S).group(1)
REST = STYLE.replace(ROOT, "")
ACCENTS = ("red", "orange", "yellow", "green", "cyan", "blue", "purple")

class PageTest(unittest.TestCase):
    def test_every_color_and_role_is_a_variable(self):
        for name, hx in P.colors.items():
            self.assertIn(f"--{name}: {hx};", ROOT)
        for contract, roles in P.roles.items():
            for role, name in roles.items():
                self.assertIn(f"--{contract}-{role}: var(--{name});", ROOT)
        self.assertIn("--ansi-black: var(--surface);", ROOT)
        self.assertIn("--ansi-bright_red: #EC9A8C;", ROOT)
        self.assertIn("--search-match: #423C2E;", ROOT)

    def test_hex_only_in_the_variable_block(self):
        self.assertIsNone(re.search(r"#[0-9A-Fa-f]{3,8}\b", REST))
        self.assertEqual(re.findall(r'style="[^"]*#[0-9A-Fa-f]{6}', PAGE), [])
        for fn in ("rgb(", "hsl(", "color-mix(", "box-shadow"):
            self.assertNotIn(fn, PAGE)

    def test_no_palette_color_is_read_outside_the_variables(self):
        for name in P.colors:
            self.assertNotIn(f"var(--{name})", REST)

    def test_nothing_is_loaded(self):
        for token in ("<link", "<iframe", "src=", "@import"):
            self.assertNotIn(token, PAGE)
        self.assertEqual(re.findall(r"url\((?!#cvd-)", PAGE), [])
        self.assertIn('<meta name="color-scheme" content="dark">', PAGE)

    def test_colors_table(self):
        for name, hx in P.colors.items():
            self.assertIn(f'style="background:var(--{name})"', PAGE)
            self.assertIn(hx, PAGE)
            self.assertIn(html.escape(palettepage.PURPOSE[name]), PAGE)
            self.assertIn(html.escape(palettepage.SEEN[name]), PAGE)
        self.assertIn("Where you see it", PAGE)
        self.assertIn(">3.45<", PAGE)

    def test_hex_is_printed_only_in_the_variables_and_the_hex_column(self):
        body = PAGE.replace(ROOT, "")
        body = re.sub(r'<td class="hex">#[0-9A-F]{6}</td>', "", body)
        self.assertEqual(re.findall(r"#[0-9A-Fa-f]{6}\b", body), [])

    def test_not_text_is_only_for_inactive(self):
        rows = dict(re.findall(r'<td class="name">(\w+)</td>(.*?)</tr>', PAGE, re.S))
        for name, row in rows.items():
            self.assertEqual("not text" in row, name == "inactive", name)
        self.assertNotIn("floor", rows["text_bright"])
        self.assertIn(">13.", rows["text_bright"])

    def test_the_demo_intro_does_not_claim_amber_is_only_in_the_editor(self):
        self.assertIn("The editor has the focus, so amber marks only where you are.", PAGE)
        self.assertNotIn("only place amber", PAGE)

    def test_states_show_their_measured_numbers(self):
        rows = re.findall(r'<div class="state" data-state="\d+">(.*?)</div>', PAGE, re.S)
        self.assertEqual(len(rows), len(palettepage.states(P)))
        for s, row in zip(palettepage.states(P), rows):
            self.assertIn(html.escape(s.label), row)
            self.assertTrue(row.endswith(f"{html.escape(s.note)} {s.ratio:.1f}</small>"), (s.label, row))

    def test_state_notes_follow_the_palette(self):
        notes = {s.label: s.note for s in palettepage.states(P)}
        self.assertEqual(notes["Added"], "green 22 % \u00b7 text")
        self.assertEqual(notes["Error wash"], "red 12 % \u00b7 red")
        with tempdir() as tmp:
            path = write_temp_palette(tmp, {"diff   = 0.22": "diff   = 0.20", 'diff_add    = "green"': 'diff_add    = "cyan"'})
            changed = {s.label: s.note for s in palettepage.states(palette.load(path))}
        self.assertEqual(changed["Added"], "cyan 20 % \u00b7 text")
        self.assertEqual(changed["Added line"], "cyan 12 % \u00b7 text")
        self.assertEqual(changed["Deleted"], "red 20 % \u00b7 text")

    def test_the_status_bar_says_where_the_cursor_is(self):
        line = re.search(r'<div class="ln cur"><i>(\d+)</i><span>(.*?)</span></div>', DEMO)
        before = DEMO[line.start():].split('<span class="caret">')[0].split("<span>", 1)[1]
        col = len(html.unescape(re.sub(r"<[^>]+>", "", before))) + 1
        self.assertIn(f"Ln {line.group(1)}, Col {col}", DEMO)

    def test_the_floor_note_mentions_the_lower_floors(self):
        self.assertIn("lower floors are shown where the style guide sets them", PAGE)

    def test_a_role_change_reaches_the_page(self):
        with tempdir() as tmp:
            page = palettepage.render(palette.load(write_temp_palette(tmp, {'keyword   = "yellow"': 'keyword   = "purple"'})))
        self.assertIn("--syntax-keyword: var(--purple);", page)

    def test_a_color_change_reaches_the_page(self):
        with tempdir() as tmp:
            page = palettepage.render(palette.load(write_temp_palette(tmp, {'red         = "#E08374"': 'red         = "#E08475"'})))
        self.assertIn("--red: #E08475;", page)
        self.assertNotIn("#E08374", page)

    def test_well_formed_and_deterministic(self):
        self.assertNotIn("\r", PAGE)
        self.assertEqual(PAGE, palettepage.render(P))
        self.assertEqual(open_tags_left(PAGE), [])

    def test_public_text_rules(self):
        self.assertEqual(hygiene.scan_text(PAGE, "docs/palette.html"), [])
        for label, pattern in checks.WORDING_PATTERNS:
            self.assertIsNone(pattern.search(PAGE), label)
        self.assertNotIn("§", PAGE)

DEMO = PAGE[PAGE.index('<section id="demo">'):PAGE.index('<section id="terminal">')]

class DemoTest(unittest.TestCase):
    def test_every_syntax_role_appears(self):
        for role in P.roles["syntax"]:
            self.assertIn(f'class="syn-{role}"', DEMO, role)
            self.assertRegex(REST, rf"\.syn-{role}\b[^}}]*var\(--syntax-{role}\)")

    def test_every_role_variable_is_used(self):
        for contract, roles in P.roles.items():
            for role in roles:
                self.assertIn(f"var(--{contract}-{role})", REST, f"{contract}.{role}")

    def test_focus_is_only_where_you_are(self):
        rules = re.findall(r"([^{}]+)\{([^}]*var\(--(?:ui-focus|term-cursor)\)[^}]*)\}", REST)
        self.assertEqual(sorted(sel.strip() for sel, _ in rules),
                         [".caret", ".editor", ".status .mode", ".tab.on", ":focus-visible"])

    def test_red_is_only_errors_and_deletions(self):
        for sel, _ in re.findall(r"([^{}]+)\{([^}]*var\(--(?:diag-error|diag-diff_delete|ansi-red|ansi-bright_red)\)[^}]*)\}", REST):
            self.assertRegex(sel, r"error|del|fail|chip", sel.strip())

    def test_the_demo_has_every_part(self):
        for cls in ("tabs", "side", "editor", "notes", "chat", "diff", "term", "status"):
            self.assertIn(f'class="{cls}', DEMO)
        for wash in ("error", "warning", "info", "hint"):
            self.assertIn(f"var(--wash-{wash})", REST)

    def test_the_page_has_landmarks_and_no_skipped_heading(self):
        self.assertIn("<main>", PAGE)
        self.assertEqual(re.findall(r"<(h\d)", PAGE.split("<body>")[1].split("<script")[0]).count("h4"), 0)
        self.assertIn('<h3 class="syn-heading">Open invoices</h3>', DEMO)

    def test_page_text_does_not_use_the_dimmest_text_color(self):
        # dim_text is measured on bg only: the page's own chrome reads secondary text, only demo samples show dim_text.
        for sel in ("header .meta", "footer", ".colors th", ".cr .floor", ".cr.none", ".side .ttl"):
            rule = re.search(re.escape(sel) + r" \{[^}]*\}", REST).group(0)
            self.assertNotIn("text_dim", rule, sel)

    def test_the_stacked_demo_keeps_the_file_list_short(self):
        self.assertRegex(REST, r"\.side \{[^}]*columns: 2")

    def test_type_wraps_for_reading_and_sizes_stay_readable(self):
        self.assertIn("h1, h2, h3 { text-wrap: balance; }", REST)
        self.assertIn("p, blockquote { text-wrap: pretty; }", REST)
        self.assertNotIn("11px", REST)   # the demo's smallest text is 12px
        self.assertRegex(REST, r"\.colors thead th:nth-child\(4\) \{ width: 24%; \}")

    def test_long_names_wrap_and_links_are_tall_enough(self):
        self.assertRegex(REST, r"\.roles \{[^}]*overflow-wrap: anywhere")        # a long role name never leaves its cell on a phone
        self.assertRegex(REST, r"footer a \{[^}]*padding: 4px 0")                 # the footer link is a 24 px target
        self.assertRegex(REST, r"min-width: 1100px\) and \(max-width: 1499px\) \{ body\.play \.ansi-row \{ grid-template-columns: repeat\(4")

    def test_the_table_does_not_reflow_and_phone_cards_label_their_text(self):
        self.assertRegex(REST, r"\.colors \{[^}]*table-layout: fixed")
        self.assertIn('.colors .purpose::before { content: "Used for"', REST)
        self.assertIn('.colors .seen::before { content: "Where you see it"', REST)
        self.assertRegex(REST, r"code \{[^}]*font-size: max\(\.875em, 12px\)")

    def test_phone_layout_exists(self):
        self.assertIn("@media (max-width: 720px)", REST)
        self.assertRegex(REST, r"\.editor\b[^}]*overflow-x: auto")

class BuildTest(unittest.TestCase):
    def test_the_build_plans_the_page(self):
        planned = docsgen.plan(REPO, P)
        self.assertEqual(planned["docs/palette.html"], ("docs", palettepage.render(P).encode("utf-8")))
        self.assertTrue(outputs.is_allowed("docs/palette.html"))

    def test_the_page_has_a_structure_check(self):
        from umber import structure
        self.assertEqual(structure.problems(REPO, "docs/palette.html", PAGE), [])
        broken = structure.problems(REPO, "docs/palette.html", PAGE.replace("</footer>", "", 1))
        self.assertTrue(any("footer" in p for p in broken), broken)

    def test_the_committed_page_is_current(self):
        self.assertEqual((REPO / "docs/palette.html").read_bytes(), palettepage.render(P).encode("utf-8"))

class PagesTest(unittest.TestCase):
    def test_the_workflow_publishes_only_the_page(self):
        text = (REPO / ".github/workflows/pages.yml").read_text(encoding="utf-8")
        self.assertIn("docs/palette.html", text)
        self.assertIn("_site/index.html", text)
        self.assertIn("workflow_dispatch", text)
        self.assertEqual(checks._workflow_problems(REPO), [])

if __name__ == "__main__":
    unittest.main()
