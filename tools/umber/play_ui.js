// The palette page's wiring: reads the base from the page's own variables, checks it against what the build wrote,
// then lets the edit panel change colors, roles and tints on top of it. Text always goes in as text.
(function () {
  "use strict";
  const UmberPlay = globalThis.UmberPlay, U = UmberPlay;
  const KEY = "umber-calm-play-v1";
  const MISMATCH = "Editing is turned off on this copy of the page: its script and its numbers disagree. "
    + "Everything shown is the palette as it was built.";
  const doc = document, rootEl = doc.documentElement;
  const panel = doc.getElementById("play"), status = doc.getElementById("play-status");
  const out = doc.getElementById("play-out"), count = doc.getElementById("play-count");
  const undoButton = doc.getElementById("play-undo");
  const EMPTY = { colors: {}, roles: {}, tints: {} };
  if (!UmberPlay || !panel) return;

  let data;
  try {
    data = JSON.parse(doc.getElementById("play-data").textContent);
  } catch (e) {
    return;
  }
  const names = data.groups.flatMap((g) => g[1]);

  // 1. The base, from the variables the build wrote (the ANSI slot names from the `:root` rule itself).
  const computed = getComputedStyle(rootEl);
  const read = (variable) => computed.getPropertyValue(variable).trim().toUpperCase();
  const slots = [];
  for (const sheet of Array.from(doc.styleSheets)) {
    for (const rule of Array.from(sheet.cssRules)) {
      if (rule.selectorText !== ":root") continue;
      for (let i = 0; i < rule.style.length; i++) {
        if (rule.style[i].startsWith("--ansi-")) slots.push(rule.style[i].slice("--ansi-".length));
      }
    }
  }
  const base = { colors: {}, ansi: {} };
  names.forEach((n) => { base.colors[n] = read("--" + n); });
  slots.forEach((s) => { base.ansi[s] = read("--ansi-" + s); });

  // The table's rows and state rows, with the text the build wrote in them.
  const rows = Array.from(doc.querySelectorAll("tr[data-color]")).map((tr) => ({
    name: tr.dataset.color, hex: tr.querySelector(".hex"), ratio: tr.querySelector(".ratio"), roles: tr.querySelector(".roles"),
  }));
  rows.forEach((r) => {
    r.baseHex = r.hex.textContent;
    r.baseRatio = r.ratio ? r.ratio.textContent : "";
  });
  const states = Array.from(doc.querySelectorAll("[data-state]")).map((el) => {
    const spec = data.states[Number(el.dataset.state)];
    const small = el.querySelector("small");
    return { spec, small, baseText: small.textContent };
  });

  // As `palettepage.contrast_on_bg`: a second decimal where one would hide the margin to the floor.
  function ratioText(r, name) {
    const floors = data.pairs.filter((p) => p[0].startsWith(name + " on bg")).map((p) => p[3]);
    const floor = floors.length ? Math.min(...floors) : null;
    const ratio = U.contrast(r.colors[name], r.colors.bg);
    return ratio.toFixed(floor !== null && ratio - floor < 0.1 ? 2 : 1);
  }

  // As `palettepage._state_note`, then the ratio the build prints after it.
  function stateText(r, spec) {
    const [, bgSpec, fgRef] = spec;
    const fg = U.nameOf(r, fgRef);
    let note;
    if (!bgSpec.startsWith("blend:")) {
      note = U.nameOf(r, bgSpec) + " · " + fg;
    } else {
      const [, ref, , tint] = bgSpec.split(":");
      note = U.nameOf(r, ref) + " " + Math.round(r.tints[tint.replace(/^tint\./, "")] * 100) + " % · " + fg;
    }
    return note + " " + U.contrast(U.ref(r, fgRef), U.background(r, bgSpec)).toFixed(1);
  }

  // The data block's keys are sorted; the panel's role rows are in the palette's order, as the build lists them.
  const roleOrder = Array.from(panel.querySelectorAll("[data-role]")).map((el) => el.dataset.role);

  function rolesText(r, name) {
    const roles = roleOrder.filter((k) => r.roles[k] === name);
    const ansi = slots.filter((s) => r.ansi[s] === r.colors[name]).map((s) => "ansi." + s);
    return roles.concat(ansi).join(" · ");
  }

  // 2. Self-check: the script's numbers for the base must be the build's, or nothing is shown but a warning.
  function selfCheck() {
    if (!names.every((n) => U.parseHex(base.colors[n])) || !slots.every((s) => U.parseHex(base.ansi[s]))) return false;
    const r = U.resolve(base, EMPTY, data);
    for (const row of rows) {
      if (row.baseHex !== base.colors[row.name]) return false;
      if (row.ratio && row.baseRatio !== ratioText(r, row.name)) return false;
      if (row.roles && row.roles.textContent !== rolesText(r, row.name)) return false;
    }
    return states.every((s) => s.baseText === stateText(r, s.spec));
  }
  if (!selfCheck()) {
    status.textContent = MISMATCH;
    doc.querySelector("header").appendChild(status);
    return;
  }

  // 3. The saved changes, if any and if storage can be read.
  let state = UmberPlay.sanitize(null, data);
  try {
    const saved = localStorage.getItem(KEY);
    if (saved) state = UmberPlay.sanitize(JSON.parse(saved), data);
  } catch (e) {
    state = UmberPlay.sanitize(null, data);
  }
  const BASE_NOTE = "Showing the base palette. Your changes are kept.";
  let showingBase = false, snapshot = null;
  const history = [];

  function save() {
    try {
      localStorage.setItem(KEY, JSON.stringify(state));
    } catch (e) {
      // Storage is off or full: the page still works, changes just do not survive a reload.
    }
  }

  function signed(n) {
    return n > 0 ? "+" + n : n < 0 ? "−" + -n : "0";
  }

  // The base value struck through, then the new one; or just the base value.
  function showChange(el, baseText, text) {
    el.textContent = "";
    if (text !== baseText) {
      const was = doc.createElement("s");
      was.className = "was";
      was.textContent = baseText;
      el.append(was, text);
    } else {
      el.textContent = baseText;
    }
  }

  function controlRow(at) {
    return panel.querySelector('[data-color="' + at + '"]') || panel.querySelector('[data-role="' + at + '"]')
      || panel.querySelector('[data-at="' + at + '"]');
  }

  // 5. Everything on the page from the state: variables, controls, table, states, findings, the text.
  function apply() {
    const st = showingBase ? EMPTY : state;
    const r = U.resolve(base, st, data);
    const style = rootEl.style;
    names.forEach((n) => style.setProperty("--" + n, r.colors[n]));
    Object.keys(r.roles).forEach((k) => style.setProperty("--" + k.replace(".", "-"), "var(--" + r.roles[k] + ")"));
    Object.keys(r.blends).forEach((v) => style.setProperty(v, r.blends[v]));

    panel.querySelectorAll(".pc").forEach((row) => {
      const n = row.dataset.color, c = st.colors[n] || {};
      row.querySelector('input[type="color"]').value = r.colors[n].toLowerCase();
      row.querySelector('[data-k="dl"]').value = c.dl || 0;
      row.querySelector('[data-v="dl"]').textContent = signed(c.dl || 0);
      row.querySelector('[data-k="dc"]').value = c.dc || 0;
      row.querySelector('[data-v="dc"]').textContent = signed(c.dc || 0);
      const field = row.querySelector('[data-k="hex"]');
      if (doc.activeElement !== field) {
        field.value = r.colors[n];
        field.removeAttribute("aria-invalid");
        field.classList.remove("error");
      }
      row.classList.toggle("changed", n in st.colors);
    });
    panel.querySelectorAll(".pr").forEach((row) => {
      const key = row.dataset.role;
      row.querySelector("select").selectedIndex = names.indexOf(r.roles[key]);
      row.classList.toggle("changed", key in st.roles);
    });
    panel.querySelectorAll("[data-tint]").forEach((input) => {
      const v = Math.round(r.tints[input.dataset.tint] * 100);
      input.value = v;
      input.nextElementSibling.textContent = v + " %";
    });
    const counts = { colors: Object.keys(st.colors).length, tints: Object.keys(st.tints).length };
    Object.keys(data.roles).forEach((c) => { counts[c] = Object.keys(st.roles).filter((k) => k.startsWith(c + ".")).length; });
    panel.querySelectorAll("[data-count]").forEach((el) => {
      const k = el.dataset.count;
      const total = k === "colors" ? names.length + " colors" : k === "tints" ? "3 sliders" : Object.keys(data.roles[k]).length + " roles";
      el.textContent = counts[k] ? counts[k] + " changed" : total;
    });

    rows.forEach((row) => {
      showChange(row.hex, row.baseHex, r.colors[row.name]);
      if (row.ratio) showChange(row.ratio, row.baseRatio, ratioText(r, row.name));
      if (row.roles) row.roles.textContent = rolesText(r, row.name);
    });
    states.forEach((s) => showChange(s.small, s.baseText, stateText(r, s.spec)));

    // One message per control and level, under the control whose change caused it; each section counts its own.
    const findings = U.evaluate(r, data);
    panel.querySelectorAll(".pms, .pm-list").forEach((el) => { el.textContent = ""; });
    const fallback = panel.querySelector(".pm-list"), inSection = new Map();
    U.summarize(findings, data).forEach((f) => {
      const row = controlRow(f.at);
      const box = (row && row.querySelector(".pms")) || fallback;
      const message = doc.createElement("div");
      message.className = "pm " + (f.level === "floor" ? "error" : "warning");
      message.textContent = f.text;
      box.append(message);
      const section = box.closest(".sec");
      inSection.set(section, (inSection.get(section) || 0) + f.count);
    });
    panel.querySelectorAll("[data-count]").forEach((el) => {
      const n = inSection.get(el.closest(".sec")) || 0;
      if (n) el.textContent += " \u00b7 " + n + (n === 1 ? " finding" : " findings");
    });
    const changes = counts.colors + counts.tints + Object.keys(st.roles).length;
    const floors = findings.filter((f) => f.level === "floor").length;
    count.textContent = showingBase ? "Base palette shown" : changes + (changes === 1 ? " change" : " changes") + " · " + floors + " below a floor · "
      + (findings.length - floors) + " away from Umber Calm";
    out.textContent = U.toText(base, st, r, findings, data);
    undoButton.disabled = showingBase || !history.length;
    if (!showingBase) save();
  }

  // 6. Every edit: a snapshot when it starts, an undo step when it ends (a slider drag is one step).
  function begin() {
    if (snapshot === null) snapshot = JSON.stringify(state);
  }

  function commit() {
    if (snapshot !== null && snapshot !== JSON.stringify(state)) {
      history.push(JSON.parse(snapshot));
      if (history.length > 100) history.shift();
    }
    snapshot = null;
    undoButton.disabled = showingBase || !history.length;
  }

  function edit(change) {
    begin();
    const next = JSON.parse(JSON.stringify(state));
    change(next);
    state = UmberPlay.sanitize(next, data);
    status.textContent = "";
    apply();
  }

  function colorEdit(row, el) {
    const n = row.dataset.color;
    const k = el.dataset.k;
    if (el.type === "color") {
      const hex = el.value.toUpperCase();
      edit((s) => { s.colors[n] = { hex }; });
    } else if (k === "hex") {
      const rgb = U.parseHex(el.value);
      const hex = rgb ? U.toHex(rgb) : null;
      el.classList.toggle("error", !hex);
      if (!hex) {
        el.setAttribute("aria-invalid", "true");
        return;
      }
      el.removeAttribute("aria-invalid");
      edit((s) => { s.colors[n] = { hex }; });
    } else if (k === "dl" || k === "dc") {
      const v = Number(el.value);
      edit((s) => { s.colors[n] = Object.assign({}, s.colors[n], { [k]: v }); });
    }
  }

  panel.addEventListener("input", (e) => {
    const el = e.target;
    if (el.id === "play-view") return;
    const colorRow = el.closest("[data-color]"), roleRow = el.closest("[data-role]");
    if (colorRow) {
      colorEdit(colorRow, el);
    } else if (roleRow) {
      const name = names[el.selectedIndex];
      edit((s) => { s.roles[roleRow.dataset.role] = name; });
    } else if (el.dataset.tint) {
      const v = Number(el.value) / 100;
      edit((s) => { s.tints[el.dataset.tint] = v; });
    }
  });
  panel.addEventListener("change", (e) => {
    if (e.target.id === "play-view") {
      // 8. View as: the demo window, the terminal colors and the tinted backgrounds; the panel and the table stay.
      doc.querySelectorAll(".win, #terminal .two").forEach((el) => {
        el.style.filter = e.target.value ? "url(#cvd-" + e.target.value + ")" : "";
      });
      return;
    }
    commit();
  });
  panel.addEventListener("click", (e) => {
    const el = e.target.closest("button");
    if (!el) return;
    if (el.dataset.k === "reset") {
      const n = el.closest("[data-color]").dataset.color;
      edit((s) => { delete s.colors[n]; });
      commit();
    } else if (el.id === "play-reset") {
      // 10. Reset all.
      edit((s) => { s.colors = {}; s.roles = {}; s.tints = {}; });
      commit();
    } else if (el.id === "play-undo") {
      // 9. Undo: one step back.
      if (!history.length) return;
      state = history.pop();
      snapshot = null;
      apply();
    } else if (el.id === "play-base") {
      // 7. Show base: the base while pressed; the changes stay saved and the controls wait.
      showingBase = !showingBase;
      el.setAttribute("aria-pressed", String(showingBase));
      el.textContent = showingBase ? "Show my changes" : "Show base";
      status.textContent = showingBase ? BASE_NOTE : "Showing your changes.";
      panel.querySelectorAll(".sec input, .sec select, .sec button, #play-reset, #play-copy").forEach((c) => { c.disabled = showingBase; });
      apply();
    } else if (el.id === "play-copy") {
      copy();
    }
  });

  // 11. Copy as text: the clipboard when the browser allows it, otherwise the text is selected for the visitor.
  async function copy() {
    let copied = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        // A browser may leave the request pending (no focus, a permission prompt): after 1.5 s, select instead.
        const written = navigator.clipboard.writeText(out.textContent).then(() => true, () => false);
        copied = await Promise.race([written, new Promise((done) => setTimeout(() => done(false), 1500))]);
      }
    } catch (e) {
      copied = false;
    }
    if (!copied) {
      out.closest("details").open = true;
      const range = doc.createRange();
      range.selectNodeContents(out);
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
    status.textContent = copied ? "Copied." : "Select the text above and copy it.";
  }

  // 4. Show the panel, then paint the state.
  // Beside the page there is room for the colors; on a narrow screen they would fill it before the first table.
  if (matchMedia("(max-width: 1099px)").matches) panel.querySelector("details.sec").open = false;
  panel.hidden = false;
  doc.body.classList.add("play");
  apply();
})();
