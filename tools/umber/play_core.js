// The palette page's color math and rules: pure functions, no page and no storage.
// Contrast, blending and OKLab follow tools/umber/color.py step by step, so the page's numbers equal the build's.
(function (root) {
  "use strict";

  const HEX = /^#[0-9A-Fa-f]{6}$/;
  const EPS = 1e-9;  // the base palette sits exactly on its own thresholds; float noise must not flag it

  function parseHex(text) {
    if (typeof text !== "string" || !HEX.test(text)) return null;
    return [1, 3, 5].map((i) => parseInt(text.slice(i, i + 2), 16));
  }

  function toHex(rgb) {
    return "#" + rgb.map((c) => c.toString(16).padStart(2, "0")).join("").toUpperCase();
  }

  function linear(channel) {
    const c = channel / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  }

  function luminance(hex) {
    const [r, g, b] = parseHex(hex).map(linear);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function contrast(a, b) {
    const la = luminance(a), lb = luminance(b);
    const hi = Math.max(la, lb), lo = Math.min(la, lb);
    return (hi + 0.05) / (lo + 0.05);
  }

  // A blend amount as an exact fraction [numerator, denominator] (BigInt), read from its shortest decimal form,
  // as the build does with Fraction(str(t)): 0.12 is 12/100, not the nearest binary float.
  function exact(t) {
    const m = /^(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/.exec(String(t));
    if (!m) throw new RangeError("invalid blend amount");
    const digits = m[1] + (m[2] || "");
    const exp = (m[3] ? parseInt(m[3], 10) : 0) - (m[2] || "").length;
    const n = BigInt(digits), ten = 10n ** BigInt(Math.abs(exp));
    return exp >= 0 ? [n * ten, 1n] : [n, ten];
  }

  // `t` of fg over bg per sRGB channel, rounding half up: floor(t*f + (1-t)*b + 1/2) in integers.
  function blend(fg, bg, t) {
    const [n, d] = exact(t);
    if (n > d) throw new RangeError("blend amount is outside 0..1");
    const f = parseHex(fg), b = parseHex(bg);
    return toHex(f.map((x, i) => Number((2n * (n * BigInt(x) + (d - n) * BigInt(b[i])) + d) / (2n * d))));
  }

  function oklab(hex) {
    const [r, g, b] = parseHex(hex).map(linear);
    const l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3);
    const m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3);
    const s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3);
    return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
      1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
      0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s];
  }

  function deltaE(a, b) {
    const p = oklab(a), q = oklab(b);
    return 100 * Math.sqrt((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2);
  }

  function toOklch(hex) {
    const [l, a, b] = oklab(hex);
    return { l, c: Math.sqrt(a * a + b * b), h: Math.atan2(b, a) };
  }

  // Linear sRGB of an OKLCH color (the inverse of `oklab`), channels possibly outside 0..1.
  function linearRgb(l, c, h) {
    const a = c * Math.cos(h), b = c * Math.sin(h);
    const l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
    const m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
    const s_ = (l - 0.0894841775 * a - 1.2914855480 * b) ** 3;
    return [4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
      -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
      -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_];
  }

  function inGamut(rgb) {
    return rgb.every((v) => v >= -1e-7 && v <= 1 + 1e-7);
  }

  function encode(v) {
    v = Math.min(1, Math.max(0, v));
    const s = v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055;
    return Math.min(255, Math.max(0, Math.floor(s * 255 + 0.5)));
  }

  // An OKLCH color as hex; outside sRGB, chroma is reduced (hue and lightness kept) until it fits.
  function fromOklch(lch) {
    const l = Math.min(1, Math.max(0, lch.l)), h = lch.h;
    let c = Math.max(0, lch.c), rgb = linearRgb(l, c, h);
    if (!inGamut(rgb)) {
      let lo = 0, hi = c;
      for (let i = 0; i < 40; i++) {
        const mid = (lo + hi) / 2;
        if (inGamut(linearRgb(l, mid, h))) lo = mid; else hi = mid;
      }
      c = lo;
      rgb = linearRgb(l, c, h);
    }
    return toHex(rgb.map(encode));
  }

  // `dl` hundredths of OKLCH lightness added, chroma scaled by `dc` percent; hue kept.
  function adjust(hex, dl, dc) {
    if (!dl && !dc) return hex;
    const lch = toOklch(hex);
    return fromOklch({ l: lch.l + (dl || 0) / 100, c: lch.c * (1 + (dc || 0) / 100), h: lch.h });
  }

  function isObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function colorNames(data) {
    return (Array.isArray(data.groups) ? data.groups : []).flatMap((g) => (Array.isArray(g[1]) ? g[1] : []));
  }

  function intIn(v, lo, hi) {
    return Number.isInteger(v) && v >= lo && v <= hi;
  }

  // Only known colors, roles and tints with values in range; anything else is dropped, and so is a "change"
  // that equals the base.
  function sanitize(saved, data) {
    const out = { colors: {}, roles: {}, tints: {} };
    if (!isObject(saved) || !isObject(data)) return out;
    const names = colorNames(data);
    if (isObject(saved.colors)) {
      for (const name of names) {
        const c = saved.colors[name];
        if (!isObject(c)) continue;
        const kept = {};
        if (parseHex(c.hex)) kept.hex = c.hex.toUpperCase();
        if (intIn(c.dl, -20, 20) && c.dl !== 0) kept.dl = c.dl;
        if (intIn(c.dc, -50, 50) && c.dc !== 0) kept.dc = c.dc;
        if (Object.keys(kept).length) out.colors[name] = kept;
      }
    }
    const roles = isObject(data.roles) ? data.roles : {};
    if (isObject(saved.roles)) {
      for (const [contract, members] of Object.entries(roles)) {
        for (const [role, base] of Object.entries(members)) {
          const key = contract + "." + role, v = saved.roles[key];
          if (names.includes(v) && v !== base) out.roles[key] = v;
        }
      }
    }
    const tints = isObject(data.tints) ? data.tints : {};
    if (isObject(saved.tints)) {
      for (const [name, base] of Object.entries(tints)) {
        const v = saved.tints[name];
        if (typeof v === "number" && v >= 0 && v <= 0.4 && v !== base) out.tints[name] = v;
      }
    }
    return out;
  }

  // The effective palette: every color's hex, every role's color name, the tints, the blends and the ANSI slots.
  function resolve(base, state, data) {
    state = state || {};
    const changes = state.colors || {}, roleChanges = state.roles || {}, tintChanges = state.tints || {};
    const colors = {};
    for (const name of colorNames(data)) {
      const c = changes[name] || {};
      colors[name] = adjust(c.hex || base.colors[name], c.dl || 0, c.dc || 0);
    }
    const roles = {};
    for (const [contract, members] of Object.entries(data.roles)) {
      for (const [role, name] of Object.entries(members)) {
        roles[contract + "." + role] = roleChanges[contract + "." + role] || name;
      }
    }
    const tints = Object.assign({}, data.tints, tintChanges);
    // An ANSI slot that is a palette color in the base follows that color; the others stay as they are.
    const ansi = {};
    for (const [slot, hex] of Object.entries(base.ansi)) {
      const owner = colorNames(data).find((n) => base.colors[n].toUpperCase() === hex.toUpperCase());
      ansi[slot] = owner ? colors[owner] : hex.toUpperCase();
    }
    const resolved = { colors, roles, tints, ansi, blends: {} };
    for (const [variable, fg, over, tint] of data.blends) {
      resolved.blends[variable] = blend(ref(resolved, fg), ref(resolved, over), tintOf(resolved, tint));
    }
    return resolved;
  }

  function tintOf(resolved, spec) {
    return resolved.tints[spec.replace(/^tint\./, "")];
  }

  // The color name a reference stands for: `diag.diff_add` is `green`; an ANSI slot or a color is itself.
  function nameOf(resolved, spec) {
    return spec in resolved.roles ? resolved.roles[spec] : spec;
  }

  // A color, role or ANSI reference as hex.
  function ref(resolved, spec) {
    if (spec in resolved.colors) return resolved.colors[spec];
    if (spec in resolved.roles) return resolved.colors[resolved.roles[spec]];
    if (spec.startsWith("ansi.")) return resolved.ansi[spec.slice(5)];
    throw new RangeError("unknown reference " + spec);
  }

  // A reference, or a measured blend written `blend:<fg>:<base>:<tint>`, as hex.
  function background(resolved, spec) {
    if (!spec.startsWith("blend:")) return ref(resolved, spec);
    const [, fg, over, tint] = spec.split(":");
    return blend(ref(resolved, fg), ref(resolved, over), tintOf(resolved, tint));
  }

  function fill(template, values) {
    return template.replace(/\{(\w+)\}/g, (all, key) => (key in values ? String(values[key]) : all));
  }

  function one(x) { return x.toFixed(1); }

  // A ratio below its floor, never rounded up to the floor: 4.497 is "4.49".
  function below(x) { return (Math.floor(x * 100) / 100).toFixed(2); }

  function groupOf(data, title) {
    const g = (data.groups || []).find((entry) => entry[0] === title);
    return g ? g[1] : [];
  }

  // Each finding names the control it belongs to (`at`: a color name or a `contract.role`).
  function evaluate(resolved, data) {
    const out = [], t = data.thresholds, m = data.messages, colors = resolved.colors;
    const push = (level, key, at, values) => out.push({ level, key, at, text: fill(m[level === "floor" ? "floor" : key], values) });
    for (const [label, fg, bg, minimum] of data.pairs) {
      const ratio = contrast(ref(resolved, fg), background(resolved, bg));
      if (ratio < minimum) {
        // Every ANSI pair is on `bg`, and the slots that are palette colors also have their color's own pair.
        push("floor", label, fg.startsWith("ansi.") ? "bg" : fg, { name: label, value: below(ratio), floor: one(minimum) });
      }
    }
    const shown = groupOf(data, "Text").concat(groupOf(data, "Accents"));
    const accents = groupOf(data, "Accents");
    const bgHex = colors.bg;
    for (const name of shown) {
      const ratio = contrast(colors[name], bgHex);
      if (ratio > t.too_bright + 0.05) push("away", "too_bright", name, { name, value: one(ratio), high: one(t.too_bright) });
    }
    for (const name of data.accents) {
      const ratio = contrast(colors[name], bgHex);
      if (ratio < t.band[0] - EPS || ratio > t.band[1] + EPS) {
        push("away", "uneven", name, { name, value: one(ratio), low: one(t.band[0]), high: one(t.band[1]) });
      }
    }
    for (const name of shown) {
      const c = toOklch(colors[name]).c;
      if (c > t.max_chroma + EPS) push("away", "too_saturated", name, { name, value: one(c * 100), high: one(t.max_chroma * 100) });
    }
    const bgL = toOklch(bgHex).l;
    if (bgL < t.bg_min_l - EPS) push("away", "bg_too_dark", "bg", { name: "bg", value: one(bgL * 100), floor: one(t.bg_min_l * 100) });
    for (let i = 0; i < accents.length; i++) {
      for (let j = i + 1; j < accents.length; j++) {
        const d = deltaE(colors[accents[i]], colors[accents[j]]);
        if (d < t.min_delta_e - EPS) {
          push("away", "too_close", accents[i], { name: accents[i], other: accents[j], value: one(d), low: one(t.min_delta_e) });
        }
      }
    }
    const focus = resolved.roles["ui.focus"];
    for (const [role, name] of Object.entries(resolved.roles)) {
      if (name === "red" && !data.reserved.red_roles.includes(role)) push("away", "red_elsewhere", role, { role, name });
      if (name === focus && !data.reserved.focus_roles.includes(role)) push("away", "focus_shared", role, { role, name });
    }
    return out;
  }

  function signed(n) { return (n > 0 ? "+" : "-") + Math.abs(n); }

  function pad(text, width) { return text + " ".repeat(Math.max(0, width - text.length)); }

  // The changes as text shaped like the palette file, then the findings as comments.
  function toText(base, state, resolved, findings, data) {
    state = state || {};
    const blocks = [];  // [heading, [[key, value, comment]]]
    const colorRows = [];
    for (const name of colorNames(data)) {
      const c = (state.colors || {})[name];
      if (!c) continue;
      const notes = ["base " + base.colors[name]];
      if (c.hex) notes.push("picked " + c.hex);
      if (c.dl) notes.push("lightness " + signed(c.dl));
      if (c.dc) notes.push("color " + signed(c.dc) + " %");
      colorRows.push([name, '"' + resolved.colors[name] + '"', notes.join(", ")]);
    }
    if (colorRows.length) blocks.push(["[colors]", colorRows]);
    for (const [contract, members] of Object.entries(data.roles)) {
      const rows = [];
      for (const [role, name] of Object.entries(members)) {
        const v = (state.roles || {})[contract + "." + role];
        if (v) rows.push([role, '"' + v + '"', "base " + name]);
      }
      if (rows.length) blocks.push(["[roles." + contract + "]", rows]);
    }
    const tintRows = [];
    for (const [name, v] of Object.entries(data.tints)) {
      const changed = (state.tints || {})[name];
      if (changed !== undefined) tintRows.push([name, String(changed), "base " + v]);
    }
    if (tintRows.length) blocks.push(["[tints]", tintRows]);

    const lines = ["# Umber Calm " + data.release + ": changes from the base palette"];
    if (!blocks.length) lines.push("# No changes yet.");
    const width = Math.max(0, ...blocks.map(([, rows]) => {
      const keyWidth = Math.max(...rows.map((r) => r[0].length));
      return Math.max(...rows.map((r) => keyWidth + 3 + r[1].length));
    })) + 3;
    blocks.forEach(([heading, rows], i) => {
      if (i) lines.push("");
      lines.push(heading);
      const keyWidth = Math.max(...rows.map((r) => r[0].length));
      for (const [key, value, comment] of rows) lines.push(pad(pad(key, keyWidth) + " = " + value, width) + "# " + comment);
    });
    if (findings.length) lines.push("");
    for (const [level, heading] of [["floor", "# Below a floor"], ["away", "# Away from Umber Calm"]]) {
      const found = findings.filter((f) => f.level === level);
      if (!found.length) continue;
      lines.push(heading);
      for (const f of found) lines.push("#   " + f.text);
    }
    return lines.join("\n") + "\n";
  }

  const UmberPlay = {
    parseHex, toHex, contrast, blend, deltaE, toOklch, fromOklch, adjust,
    sanitize, resolve, evaluate, toText, ref, background, nameOf,
  };
  root.UmberPlay = UmberPlay;
  if (typeof module !== "undefined" && module.exports) module.exports = UmberPlay;
})(typeof globalThis !== "undefined" ? globalThis : this);
