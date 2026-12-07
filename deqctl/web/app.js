// DEQ2496 Control web UI. Talks to the server's WebSocket API (docs/API.md).
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const h = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (v !== undefined && v !== null && v !== false) e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined) e.append(k.nodeType ? k : document.createTextNode(k));
  return e;
};

// ------------------------------------------------------------------ connection
let ws, nextId = 1, pending = {}, authed = false;
const S = { schema: [], byKey: {}, values: {}, info: {}, ctl: {}, eqProfiles: {}, modulePresets: {} };

function toast(msg, ms = 2500) {
  const t = $("#toast"); t.textContent = msg; t.style.display = "block";
  clearTimeout(toast.t); toast.t = setTimeout(() => t.style.display = "none", ms);
}

function rpc(cmd, args = {}) {
  return new Promise((res, rej) => {
    if (!ws || ws.readyState !== 1) return rej(new Error("not connected to server"));
    const id = nextId++;
    pending[id] = { res, rej };
    ws.send(JSON.stringify({ id, cmd, ...args }));
  });
}

function connectWs() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  ws = new WebSocket(`${proto}//${location.host}/ws`);
  ws.onopen = () => auth(localStorage.getItem("deq-code") || "");
  ws.onclose = () => { authed = false; setStatus("● Server offline, retrying…", false); setTimeout(connectWs, 2000); };
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.event) return onEvent(m);
    const p = pending[m.id]; delete pending[m.id];
    if (p) m.ok ? p.res(m.result) : p.rej(new Error(m.error));
  };
}

async function auth(code, manual = false) {
  try {
    const info = await rpc("auth", { token: code, manual });
    localStorage.setItem("deq-code", code);
    authed = true;
    $("#login").classList.add("hidden");
    S.info = info;
    S.schema = await rpc("schema");
    S.byKey = Object.fromEntries(S.schema.map(p => [p.key, p]));
    S.values = await rpc("values");
    S.fmt = await rpc("formats");
    [S.eqProfiles, S.modulePresets] = await Promise.all([rpc("eq_profiles"), rpc("module_presets")]);
    showInfo();
    buildNav();
    go(location.hash.slice(1) || "device");
    $("#live").checked = info.live?.on ?? false;
  } catch (e) {
    $("#login").classList.remove("hidden");
    $("#loginErr").textContent = code ? "That code didn't work." : "";
  }
}
$("#showCode").onclick = () => rpc("show_code").then(() => {
  $("#loginErr").textContent = ""; toast("Look at the DEQ2496's screen: the code stays up for a minute or until you connect", 6000);
}).catch(e => { $("#loginErr").textContent = e.message; });
$("#codeBtn").onclick = () => auth($("#code").value.trim(), true);
$("#code").addEventListener("keydown", e => e.key === "Enter" && auth($("#code").value.trim(), true));
$("#live").onchange = (e) => rpc("live", { on: e.target.checked }).catch(() => {});
$("#menuBtn").onclick = () => $("#nav").classList.toggle("open");

function setStatus(text, ok) { const s = $("#status"); s.textContent = text; s.className = ok ? "ok" : "bad"; }
function showInfo() {
  const i = S.info;
  if (!i.connected) setStatus("● Unit not connected", false);
  else setStatus(`● ${i.identity || "connected"}${i.bootloader ? " · BOOTLOADER" : ""}`, true);
}

function onEvent(m) {
  if (m.event === "param") { S.values[m.key] = m.value; (S.ctl[m.key] || []).forEach(f => f(m.value)); }
  else if (m.event === "screen") drawLcd(m.data);
  else if (m.event === "identity") { S.info.identity = m.text; S.info.connected = true; S.info.bootloader = m.bootloader; showInfo(); }
  else if (m.event === "connection") { S.info.connected = m.connected; if (!m.connected) S.info.identity = null; showInfo(); }
  else if (m.event === "error") toast(m.message);
}

// ------------------------------------------------------------------ LCD
const lcd = $("#lcd"), g = lcd.getContext("2d");
function drawLcd(b64) {
  const bin = atob(b64), img = g.createImageData(320, 80), d = img.data;
  for (let i = 0; i < 3200; i++) {
    const byte = bin.charCodeAt(i);
    for (let b = 0; b < 8; b++) {
      if (byte & (0x80 >> b)) { const p = (i * 8 + b) * 4; d[p] = 0x2A; d[p + 1] = 0x12; d[p + 2] = 0; d[p + 3] = 255; }
    }
  }
  g.clearRect(0, 0, 320, 80); g.putImageData(img, 0, 0);
  copyLcdToDisplay();
}

function copyLcdToDisplay() {
  const preview = $("#display-lcd");
  if (preview) {
    const ctx = preview.getContext("2d");
    ctx.clearRect(0, 0, 320, 80);
    ctx.drawImage(lcd, 0, 0);
  }
}
lcd.onclick = () => rpc("screenshot").then(r => drawLcd(r.data)).catch(e => toast(e.message));

// ------------------------------------------------------------------ parameter controls
const throttle = {};
function send(key, value) {
  S.values[key] = value;
  const p = S.byKey[key];
  if (p.danger && !confirm(`${p.label}\n\n${p.danger}\n\nSend it anyway?`)) { (S.ctl[key] || []).forEach(f => f(S.values[key])); return; }
  clearTimeout(throttle[key]);
  throttle[key] = setTimeout(() => rpc("set_param", { key, value, confirm: !!p.danger })
    .then(r => (S.ctl[key] || []).forEach(f => f(r.value, r.display)))
    .catch(e => toast(e.message)), 40);
}

function fmt(p, v) {
  if (p.choices) return p.choices[v - p.min] ?? String(v);
  return null;   // numeric display comes from the server
}

async function applyStereo(values) {
  for (const key of Object.keys(values)) clearTimeout(throttle[`stereo:${key}`]);
  const updated = await rpc("set_stereo_params", { values });
  Object.assign(S.values, updated);
  for (const [key, value] of Object.entries(updated))
    (S.ctl[key] || []).forEach(fn => fn(value));
}

function editChannel(base, channel, value) {
  if (channel !== "S") return send(`${base}.${channel}`, value);
  const id = `stereo:${base}`;
  clearTimeout(throttle[id]);
  throttle[id] = setTimeout(() => applyStereo({ [base]: value }).catch(e => toast(e.message)), 40);
}

function trackControl(keys, el, update) {
  for (const key of keys) {
    S.ctl[key] = (S.ctl[key] || []).filter(fn => !fn.element || fn.element.isConnected);
    const fn = (value, display) => { if (el.isConnected) update(value, display); };
    fn.element = el;
    S.ctl[key].push(fn);
  }
}

function control(key, { compact = false, stereo = false } = {}) {
  const p = S.byKey[key];
  if (!p) return h("span");
  const base = stereo ? key.slice(0, -2) : null;
  const keys = stereo ? [key, `${base}.R`] : [key];
  const values = () => keys.map(k => S.values[k] ?? p.default);
  const edit = value => stereo ? editChannel(base, "S", value) : send(key, value);
  let el, sync;
  if (p.choices) {
    el = h("select", { title: key, onchange: e => edit(p.min + e.target.selectedIndex) },
      p.choices.map(c => h("option", {}, c)));
    if (stereo) el.append(h("option", { disabled: true }, "Mixed L/R"));
    const select = el;
    sync = override => {
      const [left, right = left] = values();
      select.selectedIndex = stereo && left !== right ? p.choices.length : (stereo ? left : override ?? left) - p.min;
    };
    el = h("div", { class: "ctl" }, select);
  } else {
    const val = h("span", { class: "val" });
    const r = h("input", { type: "range", min: p.min, max: p.max, value: values()[0], title: key });
    r.oninput = () => { edit(+r.value); val.textContent = localDisplay(p, +r.value); };
    r.ondblclick = () => { r.value = p.default; r.oninput(); };
    sync = (override, display) => {
      const [left, right = left] = values();
      const value = stereo ? left : override ?? left;
      if (document.activeElement !== r) r.value = value;
      val.textContent = stereo && left !== right ? "Mixed L/R" : display || localDisplay(p, value);
    };
    el = compact ? h("div", {}, r, val) : h("div", { class: "ctl" }, r, val);
  }
  sync();
  trackControl(keys, el, sync);
  return el;
}

function channelControl(base, channel, options = {}) {
  return control(`${base}.${channel === "S" ? "L" : channel}`, { ...options, stereo: channel === "S" });
}

// numeric labels come from the server's format tables (same formulas as the PC app)
function rpcDisplay(key, v, el) { el.textContent = localDisplay(S.byKey[key], v); }
function localDisplay(p, v) {
  const k = p.key;
  const fid = S.fmt && S.fmt.keys[k];
  if (fid) return S.fmt.tables[fid][v - p.min] ?? String(v);
  const db = x => (x > 0 ? "+" : "") + x.toFixed(1) + " dB";
  if (k.startsWith("geq.gain") || k.startsWith("geq.offset") || k === "io.gain_offset") return db(15 - v * 0.5);
  if (k.startsWith("peq.gain")) return db(v <= 60 ? 15 - v * 0.5 : -15 - (v - 60));
  if (k.includes(".freq") && p.max === 600) { const f = 20 * 2 ** (v / 60); return f >= 1000 ? (f / 1000).toFixed(2) + " kHz" : f.toFixed(1) + " Hz"; }
  if (k.includes("mgain")) return db(-15 + v * 0.5);
  if (k.includes("thresh") && !k.includes("lim")) return v ? `-${v} dB` : "0 dB";
  if (k.includes("lim_thresh")) return (-v / 10).toFixed(1) + " dB";
  if (k.startsWith("io.delay.")) return (v * 0.02).toFixed(2) + " ms";
  return String(v);
}

// ------------------------------------------------------------------ pages
const PAGES = [
  ["device", "DEVICE"], ["display", "DISPLAY"], ["wizard", "SETUP WIZARD"], ["geq", "GEQ"], ["peq", "PEQ"], ["deq", "DEQ"],
  ["width", "WIDTH"], ["dyn", "DYNAMICS"], ["io", "I/O"], ["fbd", "FBD"], ["byp", "BYPASS"], ["rta", "RTA"],
  ["meter", "METER"], ["mem", "MEMORY"], ["util", "UTILITY"], ["presets", "PRESETS"], ["help", "HELP"],
];
const MENU = { geq: 0, peq: 1, deq: 2, width: 3, dyn: 4, io: 5, fbd: 6, byp: 7, util: 8, rta: 9, mem: 11, meter: 12 };
const SUBS = {
  width: "Stereo image: asymmetry, width, rotation, bass trim and shuffle.",
  dyn: "Compressor / expander and limiter, per channel.",
  io: "Inputs, clock, digital output, dither and delay.",
  util: "Settings marked ⚠ can stop the unit listening to MIDI; you'll be asked first.",
};

function buildNav() {
  const nav = $("#nav"); nav.innerHTML = "";
  for (const [id, label] of PAGES) nav.append(h("a", { "data-id": id, onclick: () => go(id) }, label));
}

function go(id) {
  location.hash = id;
  S.ctl = {};
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("sel", a.dataset.id === id));
  $("#nav").classList.remove("open");
  const main = $("#main"); main.innerHTML = "";
  const label = (PAGES.find(p => p[0] === id) || [id, id])[1];
  const head = h("div", { class: "pagehead" }, h("div", { class: "h1" }, label));
  if (id in MENU && id !== "byp") head.append(h("button", { onclick: () => send("menu.select", MENU[id]) }, "Show on unit"));
  main.append(head);
  if (SUBS[id]) main.append(h("div", { class: "sub" }, SUBS[id]));
  ({ device: pageDevice, display: pageDisplay, wizard: pageWizard, geq: pageGeq, peq: () => pageBank("peq", 10,
      [["mode", "Mode"], ["freq", "Frequency"], ["gain", "Gain"], ["bw", "Bandwidth / type"]]),
     deq: () => pageBank("deq", 3, [["filter", "Filter type"], ["freq", "Frequency"], ["bw", "Bandwidth"],
      ["thresh", "Threshold"], ["ratio", "Ratio"], ["attack", "Attack"], ["release", "Release"], ["mgain", "Make-up gain"]]),
     byp: pageBypass, presets: pagePresets, help: pageHelp }[id] || (() => pageModule(id)))(main);
}

const CHANNELS = ["L", "S", "R"];
const CHANNEL_TABS = ["LEFT", "STEREO", "RIGHT"];

function modulePresetPicker(prefix) {
  const presets = S.modulePresets[prefix];
  const select = h("select", { "aria-label": "Starting preset" }, presets.map(p => h("option", {}, p.name)));
  const description = h("div", { class: "sub" });
  const preview = h("div", { class: "eq-preview" });
  const apply = h("button", { class: "primary", onclick: async () => {
    const preset = presets[select.selectedIndex];
    select.disabled = apply.disabled = true;
    try {
      await rpc("apply_module_preset", { module: prefix, preset: preset.id });
      toast(`Applied ${preset.name}.`);
    } catch (error) {
      toast(error.message);
    } finally {
      select.disabled = apply.disabled = false;
    }
  } }, "Apply preset");

  function showPreset() {
    const preset = presets[select.selectedIndex];
    description.textContent = preset.description;
    preview.textContent = preset.preview;
  }

  select.addEventListener("change", showPreset);
  showPreset();
  return h("div", { class: "box" }, h("h3", {}, "Starting presets"), h("div", { class: "row" }, select, apply),
    description, preview);
}

const MODULE_SWITCHES = {
  geq: [["geq", "Graphic EQ"]],
  peq: [["peq", "Parametric EQ"]],
  deq: [["deq", "Dynamic EQ"]],
  width: [["width", "Stereo width"]],
  dyn: [["dyn", "Dynamics"], ["limit", "Limiter settings"]],
  fbd: [["search", "Feedback search"], ["peq", "Shared PEQ and feedback filters"]],
};

function moduleSwitches(prefix) {
  const status = h("div", { class: "sub", role: "status" });
  const settings = h("div", { class: "bypass-settings" });
  const controls = [];
  let busy = false;

  function showStates(states) {
    for (const { module, enabled, button } of controls) {
      const active = states[module];
      if (typeof active === "boolean") button.setAttribute("aria-pressed", String(active === enabled));
      else if (active === null) button.removeAttribute("aria-pressed");
    }
  }

  async function update(module, enabled) {
    busy = true;
    read.disabled = true;
    for (const { button } of controls) button.disabled = true;
    status.textContent = "Checking the DEQ2496…";
    try {
      if (module === "search") {
        await applyStereo({ "fbd.active": Number(enabled) });
        showStates({ search: enabled });
        status.textContent = enabled ? "Feedback search on." : "Feedback search off. Existing cuts can remain.";
      } else {
        const state = module ? await rpc("stereo_bypass", { module, active: !enabled }) : await rpc("bypass_status");
        const states = Object.fromEntries(MODULE_SWITCHES[prefix].filter(([id]) => id !== "search")
          .map(([id]) => [id, typeof state.modules[id] === "boolean" ? !state.modules[id] : null]));
        showStates(states);
        status.textContent = state.active === true ? "Whole-unit bypass is on." :
          state.active === null ? "Check the unit’s BYPASS display in Dual Mono." : "Verified on the unit.";
      }
    } catch (error) {
      if (module) showStates({ [module]: null });
      status.textContent = error.message;
    } finally {
      busy = false;
      read.disabled = false;
      for (const { button } of controls) button.disabled = false;
    }
  }

  for (const [module, label] of MODULE_SWITCHES[prefix]) {
    const group = h("div", { class: "bypass-actions", role: "group", "aria-label": label });
    for (const [enabled, text] of [[true, "On"], [false, "Off"]]) {
      const button = h("button", { type: "button", title: `${label} ${text.toLowerCase()}`,
        onclick: () => { if (!busy) update(module, enabled); } }, text);
      controls.push({ module, enabled, button });
      group.append(button);
    }
    settings.append(h("div", { class: "bypass-setting" }, h("strong", {}, label), group));
  }
  const read = h("button", { type: "button", onclick: () => { if (!busy) update(); } }, "Read bypass from unit");
  if (prefix === "fbd") {
    trackControl(["fbd.active.L", "fbd.active.R"], settings, () => {
      const left = S.values["fbd.active.L"], right = S.values["fbd.active.R"];
      showStates({ search: left !== undefined && left === right ? Boolean(left) : null });
    });
  }
  const note = prefix === "fbd" ? "Search off stops detecting new feedback. Turn the shared filters off to skip existing feedback cuts and Parametric EQ." :
    prefix === "dyn" ? "Dynamics switches the compressor or expander. The limiter has a separate switch." :
    prefix === "peq" ? "This also switches any feedback cuts in the shared PEQ slots." : "";
  return h("div", { class: "box" }, settings, note ? h("p", { class: "sub" }, note) : null, status, read);
}

function pageModule(prefix, main = $("#main"), filter = () => true) {
  if (MODULE_SWITCHES[prefix]) main.append(moduleSwitches(prefix));
  if (S.modulePresets[prefix]) main.append(modulePresetPicker(prefix));
  const params = S.schema.filter(p => p.key.startsWith(prefix + ".") && filter(p));
  const paired = params.filter(p => p.channel === "L" && params.some(other => other.key === p.key.slice(0, -1) + "R"));
  const pairedKeys = new Set(paired.flatMap(p => [p.key, p.key.slice(0, -1) + "R"]));
  const shared = params.filter(p => !pairedKeys.has(p.key));
  if (shared.length) {
    const grid = h("div", { class: "box grid single" });
    for (const p of shared) grid.append(h("div", { class: "lab" }, p.label + (p.danger ? " ⚠" : "")), control(p.key));
    main.append(grid);
  }
  if (paired.length) {
    main.append(...tabs(CHANNEL_TABS, (i, body) => {
      const grid = h("div", { class: "grid single" });
      for (const p of paired) grid.append(h("div", { class: "lab" }, p.label.replace(/ L$/, "")),
        channelControl(p.key.slice(0, -2), CHANNELS[i]));
      body.append(grid);
    }));
  }
}

function pageBypass(main) {
  const status = h("div", { class: "sub", role: "status" }, "Choose a setting or read the current state from the unit.");
  const read = h("button", { onclick: () => update("bypass_status") }, "Read from unit");
  const settings = h("div", { class: "bypass-settings" });
  const controls = [];
  let current = null;
  let busy = false;

  for (const [module, label] of [
    [null, "Whole unit"], ["geq", "Graphic EQ"], ["peq", "Parametric EQ"], ["deq", "Dynamic EQ"],
    ["dyn", "Dynamics"], ["width", "Stereo Width"], ["limit", "Limiter"]
  ]) {
    const group = h("div", { class: "bypass-actions", role: "group", "aria-label": label });
    for (const [active, title] of [[false, "Bypass off"], [true, "Bypass on"]]) {
      const button = h("button", { type: "button", onclick: () => update("stereo_bypass",
        module === null ? { active } : { active, module }) }, title);
      controls.push({ module, active, button });
      group.append(button);
    }
    settings.append(h("div", { class: "bypass-setting" }, h("strong", {}, label), group));
  }

  function showState() {
    read.disabled = busy;
    for (const { module, active, button } of controls) {
      const value = module === null ? current?.active : current?.modules?.[module];
      button.disabled = busy || (module !== null && current?.active === true) || current?.active === null;
      if (typeof value === "boolean") button.setAttribute("aria-pressed", String(value === active));
      else button.removeAttribute("aria-pressed");
    }
  }

  async function update(cmd, fields) {
    if (busy) return;
    busy = true;
    showState();
    status.textContent = "Checking the DEQ2496…";
    try {
      current = await rpc(cmd, fields);
      status.textContent = current.active === null ? "Check the unit’s display or use the Left and Right tabs in Dual Mono." :
        current.active ? "Whole-unit bypass is on. Turn it off to compare individual modules." :
          "Current settings verified from the DEQ2496 display.";
    } catch (error) {
      current = null;
      status.textContent = error.message;
    } finally {
      busy = false;
      showState();
    }
  }

  const modules = S.schema.filter(p => p.key.startsWith("byp.") && p.channel === "L" && !p.key.startsWith("byp.width."));
  main.append(...tabs(CHANNEL_TABS, (i, body) => {
    const ch = CHANNELS[i];
    if (ch === "S") {
      body.append(status, settings, read);
    } else {
      const grid = h("div", { class: "grid single" });
      for (const p of modules) grid.append(h("div", { class: "lab" }, p.label.replace(/ L$/, "")),
        channelControl(p.key.slice(0, -2), ch));
      body.append(grid);
    }
  }, 1));
}

function tabs(names, render, selected = 0) {
  const bar = h("div", { class: "tabs" }), body = h("div", { class: "box", style: "margin-top:0" });
  names.forEach((n, i) => bar.append(h("button", { onclick: e => {
    bar.querySelectorAll("button").forEach(b => b.classList.remove("sel"));
    e.target.classList.add("sel");
    body.replaceChildren();
    render(i, body);
  } }, n)));
  bar.children[selected].classList.add("sel");
  render(selected, body);
  return [bar, body];
}

const EQ_PROFILE_REPLACE = {
  geq: "This replaces all 31 Graphic EQ bands on each side.",
  peq: "This replaces the Parametric EQ filter setup on both sides, including any filters used for feedback.",
  deq: "This replaces the active Dynamic EQ filters on both sides.",
};

function eqProfiles(prefix) {
  const profiles = S.eqProfiles[prefix];
  const select = h("select", { "aria-label": "EQ starting curve" },
    profiles.map(({ name }) => h("option", {}, name)));
  const description = h("div", { class: "sub" });
  const preview = h("div", { class: "eq-preview" });
  const source = h("div", { class: "sub" });
  let busy = false;
  const apply = h("button", { class: "primary", onclick: async () => {
    if (busy) return;
    const profile = profiles[select.selectedIndex];
    if (!confirm(`Apply ${profile.name} to both channels? ${EQ_PROFILE_REPLACE[prefix]}`)) return;
    busy = select.disabled = apply.disabled = true;
    try {
      await applyStereo(profile.values);
      toast(`Applied ${profile.name} to both channels.`);
    } catch (error) {
      toast(error.message);
    } finally {
      busy = select.disabled = apply.disabled = false;
    }
  } }, "Apply to both");

  function showPreview() {
    const profile = profiles[select.selectedIndex];
    description.textContent = profile.description;
    preview.replaceChildren(...profile.preview.map(change => h("span", {}, change)));
    source.replaceChildren();
    source.hidden = !profile.source;
    if (profile.source)
      source.append(h("a", { href: profile.source, target: "_blank", rel: "noopener noreferrer" }, "EQ Masters source"),
        " · 10 bands mapped to 31");
  }
  select.addEventListener("change", showPreview);
  showPreview();
  return h("div", { class: "box" }, h("h3", {}, "EQ starting curves"),
    h("div", { class: "row" }, select, apply), description, preview, source,
    prefix === "deq" ? h("div", { class: "sub" },
      "Use the unit’s gain-reduction meter. Lower the threshold if loud notes never trigger it.") : null);
}

function pageGeq(main) {
  main.append(moduleSwitches("geq"), eqProfiles("geq"), h("div", { class: "sub" }, "Double-click a band to reset it to 0 dB."));
  main.append(h("div", { class: "box grid single" }, h("div", { class: "lab" }, "GEQ mode"), control("geq.mode")));
  main.append(...tabs(CHANNEL_TABS, (i, body) => {
    const ch = CHANNELS[i], row = h("div", { class: "geq" });
    for (let b = 1; b <= 31; b++) {
      const base = `geq.gain.${b}`, key = `${base}.${ch === "S" ? "L" : ch}`, p = S.byKey[key];
      const v = h("div", { class: "v" });
      const r = h("input", { type: "range", min: 0, max: 60, "aria-label": p.label });
      const sync = () => {
        const raw = S.values[key] ?? 30;
        const right = S.values[`${base}.R`] ?? 30;
        if (document.activeElement !== r) r.value = 60 - raw;
        v.textContent = ch === "S" && raw !== right ? "L/R" : localDisplay(p, raw).replace(" dB", "");
        v.title = ch === "S" && raw !== right ? `Left ${localDisplay(p, raw)}, right ${localDisplay(p, right)}` : "";
      };
      r.oninput = () => {
        const raw = 60 - r.value;
        v.textContent = localDisplay(p, raw).replace(" dB", "");
        editChannel(base, ch, raw);
      };
      r.ondblclick = () => { r.value = 30; r.oninput(); };
      sync();
      trackControl(ch === "S" ? [key, `${base}.R`] : [key], r, sync);
      row.append(h("div", { class: "band" }, v, r, h("div", { class: "f" }, p.label.replace(" Hz", ""))));
    }
    const flat = h("button", { onclick: () => {
      if (ch === "S") {
        applyStereo(Object.fromEntries(Array.from({ length: 31 }, (_, i) => [`geq.gain.${i + 1}`, 30])))
          .catch(e => toast(e.message));
      } else {
        for (let b = 1; b <= 31; b++) send(`geq.gain.${b}.${ch}`, 30);
        go("geq");
      }
    } }, "Flat");
    const actions = h("div", { class: "row" }, flat);
    if (ch !== "S") {
      const other = ch === "L" ? "R" : "L";
      actions.append(h("button", { onclick: () => {
        for (let b = 1; b <= 31; b++) send(`geq.gain.${b}.${other}`, S.values[`geq.gain.${b}.${ch}`] ?? 30);
        toast(`Copied ${ch} → ${other}`);
      } }, `Copy ${ch} → ${other}`));
    }
    body.append(h("div", { class: "grid single" }, h("div", { class: "lab" }, "Gain offset"), channelControl("geq.offset", ch)),
      row, actions);
  }));
}

function pageBank(prefix, count, rows) {
  const main = $("#main");
  main.append(moduleSwitches(prefix), eqProfiles(prefix));
  main.append(...tabs(CHANNEL_TABS, (i, body) => {
    const t = h("table", {}, h("tr", {}, h("th"), ...Array.from({ length: count }, (_, n) => h("th", {}, n + 1))));
    for (const [name, label] of rows)
      t.append(h("tr", {}, h("td", {}, label), ...Array.from({ length: count }, (_, n) =>
        h("td", {}, channelControl(`${prefix}.${name}.${n + 1}`, CHANNELS[i], { compact: true })))));
    body.append(h("div", { class: "bank" }, t));
  }));
}

async function pageDisplay(main) {
  const canvas = h("canvas", { id: "display-lcd", width: 320, height: 80, role: "img",
    "aria-label": "DEQ2496 LCD snapshot" });
  const status = h("div", { class: "sub", role: "status" }, "Choose a view to show on the unit.");
  const refresh = h("button", { onclick: () => capture() }, "Refresh snapshot");
  const controls = h("div", { class: "display-views" });
  main.append(controls, h("div", { class: "box" }, canvas, h("div", { class: "display-snapshot" }, status, refresh)));
  copyLcdToDisplay();
  let busy = false;
  let selected = null;
  const buttons = new Map();

  const readout = h("output", { for: "rta-display-level", class: "val" });
  const range = h("input", { id: "rta-display-level", type: "range", min: 0, max: 12,
    oninput: e => { readout.textContent = `${-5 * +e.target.value} dB`; },
    onchange: e => capture(selected?.group === "RTA" ? selected : buttons.get("rta-spectrum")?.view, +e.target.value) });
  range.disabled = true;
  function syncScale() {
    const source = S.values["io.rta_input"];
    const main = S.values["rta.upper"], mic = S.values["rta.upper_mic"];
    const level = source === 3 ? mic : source !== undefined || main === mic ? main : undefined;
    if (document.activeElement !== range) range.value = level ?? 6;
    readout.textContent = level === undefined ? "—" : `${-5 * level} dB`;
  }
  syncScale();
  trackControl(["rta.upper", "rta.upper_mic", "io.rta_input"], range, syncScale);
  const levelControl = h("div", { class: "rta-display-level" },
    h("label", { for: "rta-display-level" }, "RTA display level (MAX)"),
    h("div", { class: "row" }, range, readout),
    h("div", { class: "sub" }, "Move right to make quieter signals easier to see."));

  async function capture(view, level) {
    if (busy) return;
    busy = true;
    refresh.disabled = range.disabled = true;
    for (const { button } of buttons.values()) button.disabled = true;
    status.textContent = "Reading the DEQ2496 display…";
    try {
      const result = view ? await rpc("show_display", { view: view.id, rta_level: level }) : await rpc("screenshot");
      if (view) selected = view;
      if (level !== undefined) readout.textContent = `${-5 * level} dB`;
      drawLcd(result.data);
      status.textContent = view ? `${view.label} · Snapshot updated` : "Snapshot updated";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      busy = false;
      refresh.disabled = false;
      range.disabled = !buttons.has("rta-spectrum");
      for (const [id, { button }] of buttons) {
        button.disabled = false;
        button.setAttribute("aria-pressed", String(id === selected?.id));
      }
    }
  }

  try {
    const views = await rpc("display_views");
    for (const group of new Set(views.map(view => view.group))) {
      const row = h("div", { class: "row" });
      for (const view of views.filter(v => v.group === group)) {
        const button = h("button", { onclick: () => capture(view), "aria-pressed": "false" }, view.label);
        button.disabled = busy;
        buttons.set(view.id, { view, button });
        row.append(button);
      }
      controls.append(h("div", { class: "box" }, h("h3", {}, group), row, group === "RTA" ? levelControl : null));
    }
    range.disabled = busy || !buttons.has("rta-spectrum");
  } catch (error) {
    status.textContent = error.message;
  }
}

async function pageDevice(main) {
  const i = S.info;
  const box = h("div", { class: "box" }, h("h3", {}, "UNIT"),
    h("div", {}, i.connected ? `Connected: ${i.identity} (device ID ${i.device_id}, MIDI channel ${i.device_id + 1}) via ${i.port}` : "The unit is not connected."));
  main.append(box);
  if (i.manage_connection) {
    const conn = h("div", { class: "box" }, h("h3", {}, "MIDI CONNECTION"));
    main.append(conn);
    try {
      const ports = await rpc("ports");
      const si = h("select", {}, ports.inputs.map(p => h("option", {}, p)));
      const so = h("select", {}, ports.outputs.map(p => h("option", {}, p)));
      if (ports.guess[0]) si.value = ports.guess[0];
      if (ports.guess[1]) so.value = ports.guess[1];
      const id = h("input", { type: "number", min: 0, max: 15, value: i.device_id ?? 0, style: "width:70px" });
      const sim = h("input", { type: "checkbox" });
      conn.append(h("div", { class: "grid single" },
        h("div", {}, "MIDI in (from unit)"), si, h("div", {}, "MIDI out (to unit)"), so,
        h("div", {}, "Device ID"), id, h("div", {}, "Simulator"), h("label", {}, sim, " use the simulator (no hardware)")),
        h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "primary", onclick: async () => {
          try { const r = await rpc("connect", { in: si.value, out: so.value, device_id: +id.value, sim: sim.checked });
                toast("Connected: " + r.text); S.info = await rpc("info"); showInfo(); go("device"); }
          catch (e) { toast(e.message, 5000); }
        } }, "Connect")));
    } catch (e) { conn.append(h("div", {}, e.message)); }
  }
  const unit = h("div", { class: "box" }, h("h3", {}, "CONTROL"));
  const mono = h("input", { type: "radio", name: "lr", checked: !i.lrmode, onchange: () => rpc("lrmode", { stereo: false }) });
  const st = h("input", { type: "radio", name: "lr", checked: !!i.lrmode, onchange: () => rpc("lrmode", { stereo: true }) });
  const pr = h("input", { type: "number", min: 0, max: 64, value: 1, style: "width:70px" });
  unit.append(h("div", { class: "grid single" },
    h("div", {}, "Channel mode for edits"), h("div", {}, h("label", {}, mono, " Dual mono "), h("label", {}, st, " Stereo (linked)")),
    h("div", {}, "Recall preset"), h("div", { class: "row" }, pr, h("button", { onclick: () => rpc("program", { number: +pr.value }).then(() => toast("Recalled")).catch(e => toast(e.message)) }, "Recall"))),
    h("div", { class: "row", style: "margin-top:10px" }, "Show on unit:",
      ...Object.entries(MENU).map(([k, m]) => h("button", { class: "small", onclick: () => send("menu.select", m) }, PAGES.find(p => p[0] === k)[1]))));
  main.append(unit);
}

function pagePresets(main) {
  main.append(h("div", { class: "sub" }, "Recall a preset stored on the unit. Backups and restores are done in the PC app."));
  const grid = h("div", { class: "row" });
  for (let n = 0; n <= 64; n++) grid.append(h("button", { class: "small", onclick: () => rpc("program", { number: n }).then(() => toast(n ? `Preset ${n}` : "Initial data")).catch(e => toast(e.message)) }, n ? String(n) : "Initial"));
  main.append(h("div", { class: "box" }, grid));
}

// ------------------------------------------------------------------ wizard
let answers = { purpose: "hifi" };
async function pageWizard(main) {
  main.append(h("div", { class: "sub" }, "Tell us what you use, then review your setup guide and any settings before sending them."));
  const left = h("div"), right = h("div");
  main.append(h("div", { class: "wiz" }, left, right));
  let questionRequest = 0, planRequest = 0, busy = false;

  function invalidatePlan() {
    planRequest++;
    right.querySelectorAll("button").forEach(button => { button.disabled = true; });
  }

  function choose(q, value) {
    answers[q.id] = value;
    (q.refresh ? render() : plan()).catch(e => toast(e.message));
  }

  async function render() {
    const request = ++questionRequest;
    invalidatePlan();
    left.querySelectorAll("fieldset").forEach(group => { group.disabled = true; });
    const qs = await rpc("wizard_questions", { answers }).catch(error => {
      left.querySelectorAll("fieldset").forEach(group => { group.disabled = false; });
      throw error;
    });
    if (request !== questionRequest) return;
    left.replaceChildren();
    let section;
    for (const q of qs) {
      if (q.section && section !== q.section) {
        section = q.section;
        left.append(h("h3", {}, section));
      }
      const box = h("fieldset", { class: "q" }, h("legend", { class: "qt" }, q.text));
      if (q.help) box.append(h("div", { class: "help", style: "margin-left:0" }, q.help));
      if (q.kind === "choice" || q.kind === "bool") {
        const choices = q.choices || [{ label: "Yes", value: true }, { label: "No", value: false }];
        if (!choices.some(c => c.value === answers[q.id])) answers[q.id] = q.default ?? choices[0].value;
        for (const c of choices) {
          box.append(h("label", {}, h("input", { type: "radio", name: q.id, checked: answers[q.id] === c.value,
            onchange: () => choose(q, c.value) }), " ", c.label));
          if (c.help) box.append(h("div", { class: "help" }, c.help));
        }
      } else if (q.kind === "distance") {
        const d = answers.distance ||= { left: 0, right: 0, unit: "ft" };
        const refresh = () => plan().catch(e => toast(e.message));
        const distance = (side, label) => h("label", {}, label, " ", h("input", {
          type: "number", step: "0.1", min: 0, value: d[side] || "", style: "width:80px",
          placeholder: "e.g. 9.5", oninput: e => { d[side] = +e.target.value || 0; refresh(); }
        }));
        const unit = h("select", { "aria-label": "Distance unit", onchange: e => { d.unit = e.target.value; refresh(); } },
          h("option", {}, "ft"), h("option", {}, "m"));
        unit.value = d.unit;
        box.append(h("div", { class: "row" }, distance("left", "Left"), distance("right", "Right"), unit));
      }
      left.append(box);
    }
    await plan();
  }

  async function plan() {
    invalidatePlan();
    const request = planRequest;
    const reviewedAnswers = JSON.parse(JSON.stringify(answers));
    const p = await rpc("wizard_plan", { answers: reviewedAnswers });
    if (request !== planRequest) return;
    const applyBtn = h("button", { class: "primary", disabled: busy || !p.steps.length, onclick: async () => {
      if (busy || request !== planRequest ||
          !confirm(`Send ${p.steps.length} changes to the DEQ2496? The current settings are read first so you can undo.`)) return;
      busy = true;
      invalidatePlan();
      applyBtn.textContent = "Applying…";
      try {
        const r = await rpc("wizard_apply", { answers: reviewedAnswers });
        toast(`Applied ${r.applied} changes${r.snapshot ? " (undo available)" : ""}`, 4000);
        S.info.can_undo = true;
      } catch (e) {
        toast(e.message, 5000);
      } finally {
        busy = false;
        plan().catch(e => toast(e.message));
      }
    } }, "Apply to unit");
    const undoBtn = h("button", { disabled: busy || !S.info.can_undo, onclick: async () => {
      if (busy || !confirm("Put the unit back the way it was before the wizard?")) return;
      busy = true;
      invalidatePlan();
      try {
        toast("Undo: " + await rpc("wizard_undo"), 4000);
        S.info.can_undo = false;
      } catch (e) {
        toast(e.message);
      } finally {
        busy = false;
        plan().catch(e => toast(e.message));
      }
    } }, "Undo wizard");

    const content = h("div", { class: "box" }, h("h3", {}, p.title), h("div", { class: "sub" }, p.summary));
    function appendList(title, items) {
      if (items?.length) content.append(h("h3", {}, title), h("ul", { class: "manual" }, items.map(m => h("li", {}, m))));
    }
    appendList("Start here", p.guidance);
    if (p.steps.length) {
      const table = h("table", { class: "plan" }, h("tr", {}, h("th", {}, "Setting"), h("th", {}, "New value"), h("th", {}, "Why")));
      for (const r of p.rows) table.append(h("tr", {}, h("td", {}, r.label), h("td", {}, r.display), h("td", {}, r.why)));
      content.append(h("details", {}, h("summary", {}, `Settings to send (${p.steps.length})`), table));
    }
    appendList("On the unit", p.manual);
    content.append(h("div", { class: "row", style: "justify-content:space-between" }, undoBtn, applyBtn));
    right.replaceChildren(content);
  }

  await render().catch(e => toast(e.message));
}

// ------------------------------------------------------------------ help (tiny markdown renderer)
async function pageHelp(main) {
  const md = await (await fetch("help.md")).text();
  const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
  const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\*(.+?)\*/g, "<i>$1</i>").replace(/`(.+?)`/g, "<code>$1</code>");
  let html = "", list = null, para = [];
  const flush = () => { if (para.length) { html += `<p>${inline(para.join(" "))}</p>`; para = []; } if (list) { html += `</${list}>`; list = null; } };
  for (const line of md.split("\n")) {
    let m;
    if ((m = line.match(/^(#{1,3}) (.*)/))) { flush(); html += `<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`; }
    else if (/^---\s*$/.test(line)) { flush(); html += "<hr>"; }
    else if ((m = line.match(/^\s*[-*] (.*)/)) || (m = line.match(/^\s*\d+\. (.*)/))) {
      const kind = /^\s*\d+\./.test(line) ? "ol" : "ul";
      if (para.length) { html += `<p>${inline(para.join(" "))}</p>`; para = []; }
      if (list !== kind) { if (list) html += `</${list}>`; html += `<${kind}>`; list = kind; }
      html += `<li>${inline(m[1])}</li>`;
    } else if (!line.trim()) flush();
    else { if (list) { html += `</${list}>`; list = null; } para.push(line.trim()); }
  }
  flush();
  main.innerHTML = "";
  main.append(h("div", { class: "box help-doc" }));
  main.lastChild.innerHTML = html;
}

connectWs();
