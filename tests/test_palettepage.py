import re, unittest
from tests.helpers import REPO, load_real_palette, tempdir, write_temp_palette
from umber import color, palette, palettepage, readability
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

if __name__ == "__main__":
    unittest.main()
