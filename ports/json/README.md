# JSON palette

`umber-calm.json` exports the Umber Calm palette (version 0.1.0, release 0.6.0, schema 1) for tooling: metadata, colors, the 16 ANSI slots, the role contracts (syntax, ui, diag, term) resolved to hex, and tint amounts.

Tier: 🧪 experimental

Target version: schema 1

Verified on: —

## Install

Read ports/json/umber-calm.json from your tooling.

## Uninstall

Stop reading the file.

## Verification checklist

- [ ] parses as JSON
- [ ] contains every metadata key, color, ANSI slot, role and tint

## Verification

Current digest: `sha256:3f3d607ff5c7d60d48cf7ec23688395ce7b8d97171fbcb42b99c893991a9b8cc`

Print it yourself with `python3 tools/build.py digest json`. It covers these files:

- `ports/json/umber-calm.json`

No verification recorded yet.

Generated from ports.toml and verifications.json — do not edit. MIT License — see the repository LICENSE.
