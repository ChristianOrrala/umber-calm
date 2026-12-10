# Orca — Umber Calm

> ⚠️ **Warning:** Orca paints some colors in code that no theme reaches. The code editor takes its cursor from the focus ring, so it is orange. Before Orca 1.4.260 the editor also takes its selection from the ring, so selections there are tinted orange (the ring at 30 %, 15 % when the editor is not focused) and comments inside a selection read about 2.7:1. The editor colors bracket pairs with Monaco's defaults (gold, orchid and blue). Agent status dots use Orca's own amber, trust and approval dialogs keep Orca's colors, and program icons keep their own.

Tier: ✅ supported

Target version: main (cadff971) · Minimum version: 1.4.246 · Format documentation: https://github.com/stablyai/orca/blob/main/docs/reference/plugin-themes.md

Verified on: 1.4.302 · macOS 26.6.2 (2026-12-10)

## Install

The folder is an Orca plugin. Keep a copy of it (or unzip umber-calm-orca-<version>.zip into a new folder), then in Orca open Settings → Plugins, turn on plugins, choose Development folders… and add that folder (or run `orca plugin dev load <folder>`). Pick Umber Calm as the Dark theme in Settings → Appearance and as the terminal theme in Settings → Terminal. Umber Calm is dark only, so it shows while Orca is in dark mode.

## Uninstall

Pick other themes in Appearance and Terminal, then remove the folder under Settings → Plugins → Development folders… (or run `orca plugin dev unload <folder>`).

## Verification checklist

- [ ] window, editor and terminals on bg with warm text; both sidebars and the tab strip a step darker; cards, menus and popovers a step lighter
- [ ] focus rings, the editor cursor and the terminal cursor are orange; nothing else is (the active tab is a lighter pill, with no orange line, from Orca 1.4.292)
- [ ] workspace sidebar: hovered rows a step lighter, the current workspace on the selection color, host badges readable on every row
- [ ] secondary text readable: inactive tabs, descriptions, settings help
- [ ] editor selection on the selection color, not orange, with find matches showing through it; a step fainter when the editor is not focused
- [ ] menus, popovers and dialogs outlined, menu separators, and the line between Bots and Projects in the workspace sidebar all on the border color
- [ ] inputs, switches and checkboxes have visible borders; primary buttons light with dark text
- [ ] editor: keywords gold, functions teal-slate, types sea-green, strings olive, constants mauve, operators tan, comments muted italic
- [ ] diffs: changed lines on the light tint, changed words and the gutter stronger; Source Control file statuses (added and untracked green, modified blue, deleted red, ignored muted)
- [ ] agent chat: your messages on a soft band, code on the background with a thin border around inline code, bold text brighter, links blue, selection readable
- [ ] terminal: 16 ANSI colors, selection

## Verification

Current digest: `sha256:25ec4ea031c1a31d3f26f7f3bc6e47c3b2cd8feea85ad37b562cd29b7e9f39ee`

Print it yourself with `python3 tools/build.py digest orca`. It covers these files:

- `ports/orca/orca-plugin.json`
- `ports/orca/terminal/umber-calm.json`
- `ports/orca/themes/umber-calm.json`

| Date | Result | App version | OS | OS version | Note | Evidence | Digest |
|---|---|---|---|---|---|---|---|
| 2026-12-10 | ✅ verified | 1.4.302 | macOS | 26.6.2 | 0.6.0 loaded in the app. Theme files unchanged since the same-day checklist check; only the manifest version differs. |  | `25ec4ea031c1` |
| 2026-12-10 | ✅ verified | 1.4.302 | macOS | 26.6.2 | New tokens checked on Orca 1.4.300 and the rest of the checklist on 1.4.302; the theme files are the same in both. |  | `7073c14f6c87` |
| 2026-11-08 | ✅ verified | 1.4.253 | macOS | 26.6.2 | Agent chat not checked: Orca 1.4.253 skips the chat tokens. Terminal selection not on screen. |  | `784b295cba54` |

Generated from ports.toml and verifications.json — do not edit. MIT License — see the repository LICENSE.
