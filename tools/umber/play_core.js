// The palette page's color math and rules: pure functions, no page and no storage.
// Contrast, blending and OKLab follow tools/umber/color.py step by step, so the page's numbers equal the build's.
(function (root) {
  "use strict";

  const HEX = /^#?([0-9A-Fa-f]{6})$/;
  const EPS = 1e-9;  // the base palette sits exactly on its own thresholds; float noise must not flag it

  // `#RRGGBB` in any case; the `#` may be left out, as people often type a hex without it.
  function parseHex(text) {
    const m = typeof text === "string" ? HEX.exec(text.trim()) : null;
    return m ? [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)) : null;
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
        if (parseHex(c.hex)) kept.hex = toHex(parseHex(c.hex));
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
    // What differs from the base, so each finding can be shown under the control that caused it.
    const changed = {
      colors: colorNames(data).filter((n) => colors[n] !== base.colors[n].toUpperCase()),
      roles: Object.keys(roles).filter((k) => roles[k] !== data.roles[k.split(".")[0]][k.split(".")[1]]),
      tints: Object.keys(tints).filter((k) => tints[k] !== data.tints[k]),
    };
    const resolved = { colors, roles, tints, ansi, changed, blends: {} };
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
    const text = template.replace(/\{(\w+)\}/g, (all, key) => (key in values ? String(values[key]) : all));
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  // Two numbers with as few decimals as keeps them apart (one, else two, else three): 4.47 against 4.5, never 4.5
  // against 4.5. At three decimals a value just below is cut rather than rounded, so it never reads as reaching it.
  function distinct(a, b) {
    let d = 1;
    while (d < 3 && a.toFixed(d) === b.toFixed(d)) d++;
    const shown = a.toFixed(d) === b.toFixed(d) && a < b ? Math.floor(a * 1000) / 1000 : a;
    return [shown.toFixed(d), b.toFixed(Math.min(d, Math.max(1, decimals(b))))];
  }

  function decimals(x) {
    const m = /\.(\d+)/.exec(String(x));
    return m ? m[1].length : 0;
  }

  function listWords(items) {
    return items.length < 2 ? items.join("") : items.slice(0, -1).join(", ") + " and " + items[items.length - 1];
  }

  function groupOf(data, title) {
    const g = (data.groups || []).find((entry) => entry[0] === title);
    return g ? g[1] : [];
  }

  function isChanged(r, id) {
    if (id.startsWith("tint.")) return r.changed.tints.includes(id.slice(5));
    return id in r.roles ? r.changed.roles.includes(id) : r.changed.colors.includes(id);
  }

  // The controls a reference depends on, nearest first: a role, then its color; a blend's base, color, then tint.
  function controlsOf(r, spec) {
    if (spec.startsWith("blend:")) {
      const [, fg, over, tint] = spec.split(":");
      return controlsOf(r, over).concat(controlsOf(r, fg), [tint]);
    }
    if (spec in r.roles) return [spec, r.roles[spec]];
    return spec in r.colors ? [spec] : [];
  }

  // The control whose change caused a finding: the first changed one, text side before background side.
  function causeOf(r, specs) {
    for (const spec of specs) {
      const hit = controlsOf(r, spec).find((id) => isChanged(r, id));
      if (hit) return hit;
    }
    return null;
  }

  function fgWords(data, spec) {
    return data.words[spec] || spec;
  }

  // Every finding, one per measured pair or rule: `{level, key, at, text}`, `at` being the control that caused it
  // (a color name, a `contract.role` or `tint.<name>`). `summarize` turns them into one message per control.
  function evaluate(resolved, data) {
    const out = [], t = data.thresholds, m = data.messages, r = resolved, colors = r.colors;
    const push = (level, key, at, template, values, score) =>
      out.push({ level, key, at, text: fill(m[template], values), score: score || 0 });

    const floor = (label, fg, bg, minimum) => {
      const ratio = contrast(ref(r, fg), background(r, bg));
      if (ratio >= minimum) return;
      const [value, need] = distinct(ratio, minimum);
      push("floor", label, causeOf(r, [fg, bg]), "floor",
        { name: fgWords(data, fg), place: data.places[bg], value, floor: need }, ratio / minimum);
    };
    data.pairs.forEach(([label, fg, bg, minimum]) => floor(label, fg, bg, minimum));
    // A role measured on its own only when it, or the background role under it, does another color's job.
    data.role_pairs.forEach(([label, fg, bg, minimum]) => {
      if (isChanged(r, fg) || isChanged(r, bg)) floor(label, fg, bg, minimum);
    });

    const shown = groupOf(data, "Text").concat(groupOf(data, "Accents"));
    const accents = groupOf(data, "Accents");
    const bgHex = colors.bg, bgMoved = isChanged(r, "bg");
    const onBg = (name) => contrast(colors[name], bgHex);
    const own = (name) => (isChanged(r, name) ? name : bgMoved ? "bg" : name);

    shown.forEach((name) => {
      const ratio = onBg(name);
      if (ratio > t.too_bright + 0.05) {
        const [value, high] = distinct(ratio, t.too_bright);
        push("away", "too_bright", own(name), "too_bright", { name, value, high });
      }
    });

    // Accents stay inside the band the base accents share. Red and orange sit lower on purpose, so only their upper
    // edge counts. Once the background moves the base band no longer applies: the accents' spread is compared instead.
    const ratios = data.accents.map((name) => [name, onBg(name)]).sort((x, y) => x[1] - y[1]);
    const [lowest, highest] = [ratios[0], ratios[ratios.length - 1]];
    const reserved = accents.filter((name) => !data.accents.includes(name));
    if (!bgMoved) {
      ratios.forEach(([name, ratio]) => {
        if (ratio > t.band[1] + EPS) {
          const [value, high] = distinct(ratio, t.band[1]);
          push("away", "uneven", name, "uneven_bright", { name, value, high });
        } else if (ratio < t.band[0] - EPS) {
          const [value, low] = distinct(ratio, t.band[0]);
          push("away", "uneven", name, "uneven_dark", { name, value, low });
        }
      });
      reserved.forEach((name) => {
        const ratio = onBg(name);
        if (ratio > t.band[1] + EPS) {
          const [value, high] = distinct(ratio, t.band[1]);
          push("away", "uneven", name, "uneven_bright", { name, value, high });
        }
      });
    } else {
      if (highest[1] / lowest[1] > t.band[1] / t.band[0] + EPS) {
        const [low, high] = distinct(lowest[1], highest[1]);
        push("away", "uneven", "bg", "uneven_spread", { low, high, lowname: lowest[0], highname: highest[0] });
      }
      reserved.forEach((name) => {
        const ratio = onBg(name);
        if (ratio > highest[1] + EPS) {
          const [value, high] = distinct(ratio, highest[1]);
          push("away", "uneven", own(name), "uneven_bright", { name, value, high });
        }
      });
    }

    const baseChroma = t.max_chroma / (1 + t.chroma_margin);
    shown.forEach((name) => {
      const c = toOklch(colors[name]).c;
      if (c > t.max_chroma + EPS) {
        const [value] = distinct((c / baseChroma - 1) * 100, t.chroma_margin * 100);
        push("away", "too_saturated", name, "too_saturated", { name, value, limit: Math.round(t.chroma_margin * 100) });
      }
    });

    const bgL = toOklch(bgHex).l;
    if (bgL < t.bg_min_l - EPS) {
      const [value, need] = distinct(bgL * 100, t.bg_min_l * 100);
      push("away", "bg_too_dark", "bg", "bg_too_dark", { value, floor: need });
    }

    for (let i = 0; i < accents.length; i++) {
      for (let j = i + 1; j < accents.length; j++) {
        const [a, b] = [accents[i], accents[j]], d = deltaE(colors[a], colors[b]);
        if (d < t.min_delta_e - EPS) {
          const [value, low] = distinct(d, t.min_delta_e);
          push("away", "too_close", isChanged(r, a) ? a : b, "too_close", { name: a, other: b, value, low });
        }
      }
    }

    const focus = r.roles["ui.focus"], sharing = [];
    Object.keys(r.roles).forEach((role) => {
      const name = r.roles[role];
      if (name === "red" && !data.reserved.red_roles.includes(role)) {
        push("away", "red_elsewhere", role, "red_elsewhere", { role: fgWords(data, role) });
      }
      if (name === focus && !data.reserved.focus_roles.includes(role)) {
        if (isChanged(r, role)) push("away", "focus_shared", role, "focus_shared", { name, roles: fgWords(data, role) });
        else sharing.push(fgWords(data, role));
      }
      if (role.startsWith("syntax.") && data.reserved.syntax.includes(name)) push("away", "refused", role, "refused", {});
    });
    if (sharing.length) push("away", "focus_shared", "ui.focus", "focus_shared", { name: focus, roles: listWords(sharing) });
    return out;
  }

  // One message per control and level: the worst floor (or the first note) and how many more there are.
  function summarize(findings, data) {
    const groups = new Map();
    findings.forEach((f) => {
      const key = f.level + " " + f.at;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(f);
    });
    return Array.from(groups.values()).map((group) => {
      const level = group[0].level;
      const first = level === "floor" ? group.slice().sort((a, b) => a.score - b.score)[0] : group[0];
      const more = group.length - 1;
      const what = level === "floor" ? (more === 1 ? "place" : "places") : (more === 1 ? "note" : "notes");
      const text = first.text + (more ? data.messages.more.replace("{count}", more).replace("{what}", what) : "");
      return { level, at: first.at, text, count: group.length };
    });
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
    sanitize, resolve, evaluate, summarize, toText, distinct, ref, background, nameOf,
  };
  root.UmberPlay = UmberPlay;
  if (typeof module !== "undefined" && module.exports) module.exports = UmberPlay;
})(typeof globalThis !== "undefined" ? globalThis : this);
