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
const S = { schema: [], byKey: {}, values: {}, info: {}, ctl: {} };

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

async function auth(code) {
  try {
    const info = await rpc("auth", { token: code });
    localStorage.setItem("deq-code", code);
    authed = true;
    $("#login").classList.add("hidden");
    S.info = info;
    S.schema = await rpc("schema");
    S.byKey = Object.fromEntries(S.schema.map(p => [p.key, p]));
    S.values = await rpc("values");
    S.fmt = await rpc("formats");
    showInfo();
    buildNav();
    go(location.hash.slice(1) || "device");
    $("#live").checked = info.live ? info.live.on : true;
  } catch (e) {
    $("#login").classList.remove("hidden");
    $("#loginErr").textContent = code ? "That code didn't work." : "";
  }
}
$("#showCode").onclick = () => rpc("show_code").then(() => {
  $("#loginErr").textContent = ""; toast("Look at the DEQ2496's screen: the code stays up for a minute or until you connect", 6000);
}).catch(e => { $("#loginErr").textContent = e.message; });
$("#codeBtn").onclick = () => auth($("#code").value.trim());
$("#code").addEventListener("keydown", e => e.key === "Enter" && auth($("#code").value.trim()));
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

function control(key, { compact = false } = {}) {
  const p = S.byKey[key]; if (!p) return h("span");
  const cur = S.values[key] ?? p.default;
  let el, upd;
  if (p.choices) {
    el = h("select", { title: key, onchange: e => send(key, p.min + e.target.selectedIndex) },
      p.choices.map(c => h("option", {}, c)));
    el.selectedIndex = cur - p.min;
    upd = v => { el.selectedIndex = v - p.min; };
    el = h("div", { class: "ctl" }, el);
  } else {
    const val = h("span", { class: "val" }, "");
    const r = h("input", { type: "range", min: p.min, max: p.max, value: cur, title: key });
    r.oninput = () => { send(key, +r.value); val.textContent = localDisplay(p, +r.value); };
    r.ondblclick = () => { r.value = p.default; send(key, p.default); };
    upd = (v, disp) => { if (document.activeElement !== r) r.value = v; val.textContent = disp || localDisplay(p, v); };
    rpcDisplay(key, cur, val);
    el = compact ? h("div", {}, r, val) : h("div", { class: "ctl" }, r, val);
  }
  (S.ctl[key] = S.ctl[key] || []).push(upd);
  return el;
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
  ["device", "DEVICE"], ["wizard", "SETUP WIZARD"], ["geq", "GEQ"], ["peq", "PEQ"], ["deq", "DEQ"],
  ["width", "WIDTH"], ["dyn", "DYNAMICS"], ["io", "I/O"], ["fbd", "FBD"], ["byp", "BYPASS"], ["rta", "RTA"],
  ["meter", "METER"], ["mem", "MEMORY"], ["util", "UTILITY"], ["presets", "PRESETS"], ["help", "HELP"],
];
const MENU = { geq: 0, peq: 1, deq: 2, width: 3, dyn: 4, io: 5, fbd: 6, byp: 7, util: 8, rta: 9, mem: 11, meter: 12 };
const SUBS = {
  width: "Stereo image: asymmetry, width, rotation, bass trim and shuffle.",
  dyn: "Compressor / expander and limiter, per channel.",
  io: "Inputs, clock, digital output, dither and delay.",
  util: "Settings marked ⚠ can stop the unit listening to MIDI; you'll be asked first.",
  byp: "Bypass individual modules per channel, or the hardware relay.",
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
  if (id in MENU) head.append(h("button", { onclick: () => send("menu.select", MENU[id]) }, "Show on unit"));
  main.append(head);
  if (SUBS[id]) main.append(h("div", { class: "sub" }, SUBS[id]));
  ({ device: pageDevice, wizard: pageWizard, geq: pageGeq, peq: () => pageBank("peq", 10,
      [["mode", "Mode"], ["freq", "Frequency"], ["gain", "Gain"], ["bw", "Bandwidth / type"]]),
     deq: () => pageBank("deq", 3, [["filter", "Filter type"], ["freq", "Frequency"], ["bw", "Bandwidth"],
      ["thresh", "Threshold"], ["ratio", "Ratio"], ["attack", "Attack"], ["release", "Release"], ["mgain", "Make-up gain"]]),
     presets: pagePresets, help: pageHelp }[id] || (() => pageModule(id)))(main);
}

function pageModule(prefix) {
  const main = $("#main");
  const ps = S.schema.filter(p => p.key.startsWith(prefix + "."));
  const lr = ps.some(p => p.channel);
  const grid = h("div", { class: "grid" + (lr ? "" : " single") });
  if (lr) grid.append(h("div"), h("div", { class: "colh" }, "LEFT"), h("div", { class: "colh" }, "RIGHT"));
  const done = new Set();
  for (const p of ps) {
    if (done.has(p.key)) continue;
    if (p.channel) {
      const base = p.key.replace(/\.[LR]$/, "");
      grid.append(h("div", { class: "lab" }, p.label), control(base + ".L"), control(base + ".R"));
      done.add(base + ".L"); done.add(base + ".R");
    } else {
      grid.append(h("div", { class: "lab" }, p.label + (p.danger ? " ⚠" : "")), control(p.key));
      if (lr) grid.append(h("div"));
      done.add(p.key);
    }
  }
  main.append(h("div", { class: "box" }, grid));
}

function tabs(names, render) {
  const bar = h("div", { class: "tabs" }), body = h("div", { class: "box", style: "margin-top:0" });
  names.forEach((n, i) => bar.append(h("button", { onclick: e => { bar.querySelectorAll("button").forEach(b => b.classList.remove("sel")); e.target.classList.add("sel"); body.innerHTML = ""; render(i, body); } }, n)));
  bar.firstChild.classList.add("sel"); render(0, body);
  return [bar, body];
}

function pageGeq(main) {
  main.append(h("div", { class: "sub" }, "31 bands per channel, ±15 dB. Double-click a fader to reset it."));
  main.append(h("div", { class: "box grid" }, h("div", { class: "lab" }, "GEQ mode"), control("geq.mode"), h("div"),
    h("div", { class: "lab" }, "Gain offset"), control("geq.offset.L"), control("geq.offset.R")));
  main.append(...tabs(["LEFT", "RIGHT"], (i, body) => {
    const ch = i ? "R" : "L", row = h("div", { class: "geq" });
    for (let b = 1; b <= 31; b++) {
      const key = `geq.gain.${b}.${ch}`, p = S.byKey[key], cur = S.values[key] ?? 30;
      const v = h("div", { class: "v" }, localDisplay(p, cur).replace(" dB", ""));
      const r = h("input", { type: "range", min: 0, max: 60, value: 60 - cur, title: key });
      r.oninput = () => { const raw = 60 - r.value; v.textContent = localDisplay(p, raw).replace(" dB", ""); send(key, raw); };
      r.ondblclick = () => { r.value = 30; r.oninput(); };
      (S.ctl[key] = S.ctl[key] || []).push(x => { r.value = 60 - x; v.textContent = localDisplay(p, x).replace(" dB", ""); });
      row.append(h("div", { class: "band" }, v, r, h("div", { class: "f" }, p.label.replace(" Hz", ""))));
    }
    const other = ch === "L" ? "R" : "L";
    body.append(row, h("div", { class: "row" },
      h("button", { onclick: () => { for (let b = 1; b <= 31; b++) send(`geq.gain.${b}.${ch}`, 30); go("geq"); } }, "Flat"),
      h("button", { onclick: () => { for (let b = 1; b <= 31; b++) send(`geq.gain.${b}.${other}`, S.values[`geq.gain.${b}.${ch}`] ?? 30); toast(`Copied ${ch} → ${other}`); } }, `Copy ${ch} → ${other}`)));
  }));
}

function pageBank(prefix, count, rows) {
  const main = $("#main");
  main.append(...tabs(["LEFT", "RIGHT"], (i, body) => {
    const ch = i ? "R" : "L";
    const t = h("table", {}, h("tr", {}, h("th"), ...Array.from({ length: count }, (_, n) => h("th", {}, n + 1))));
    for (const [name, label] of rows)
      t.append(h("tr", {}, h("td", {}, label), ...Array.from({ length: count }, (_, n) =>
        h("td", {}, control(`${prefix}.${name}.${n + 1}.${ch}`, { compact: true })))));
    body.append(h("div", { class: "bank" }, t));
  }));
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
  main.append(h("div", { class: "sub" }, "Answer a few questions. You'll see every change before anything is sent, and you can undo it afterwards."));
  const left = h("div"), right = h("div");
  main.append(h("div", { class: "wiz" }, left, right));
  const render = async () => {
    const qs = await rpc("wizard_questions", { answers });
    left.innerHTML = "";
    for (const q of qs) {
      const box = h("div", { class: "q" }, h("div", { class: "qt" }, q.text));
      if (q.help) box.append(h("div", { class: "help", style: "margin-left:0" }, q.help));
      if (q.kind === "choice") {
        if (!(q.id in answers)) answers[q.id] = q.choices[0].value;
        for (const c of q.choices) {
          box.append(h("label", {}, h("input", { type: "radio", name: q.id, checked: answers[q.id] === c.value,
            onchange: () => { answers[q.id] = c.value; q.id === "purpose" ? render() : plan(); } }), " ", c.label));
          if (c.help) box.append(h("div", { class: "help" }, c.help));
        }
      } else if (q.kind === "bool") {
        if (!(q.id in answers)) answers[q.id] = !!q.default;
        box.append(h("div", { class: "row" }, ...[["Yes", true], ["No", false]].map(([l, v]) =>
          h("label", {}, h("input", { type: "radio", name: q.id, checked: answers[q.id] === v, onchange: () => { answers[q.id] = v; plan(); } }), " ", l))));
      } else if (q.kind === "distance") {
        const d = answers.distance = answers.distance || { left: 0, right: 0, unit: "ft" };
        const inp = side => h("input", { type: "number", step: "0.1", min: 0, value: d[side] || "", style: "width:80px", placeholder: "e.g. 9.5", oninput: e => { d[side] = +e.target.value || 0; plan(); } });
        const u = h("select", { onchange: e => { d.unit = e.target.value; plan(); } }, h("option", {}, "ft"), h("option", {}, "m")); u.value = d.unit;
        box.append(h("div", { class: "row" }, "Left", inp("left"), "Right", inp("right"), u));
      }
      left.append(box);
    }
    plan();
  };
  const plan = async () => {
    const p = await rpc("wizard_plan", { answers });
    right.innerHTML = "";
    const tbl = h("table", { class: "plan" }, h("tr", {}, h("th", {}, "Setting"), h("th", {}, "New value"), h("th", {}, "Why")));
    for (const r of p.rows) tbl.append(h("tr", {}, h("td", {}, r.label), h("td", {}, r.display), h("td", {}, r.why)));
    const applyBtn = h("button", { class: "primary", onclick: async () => {
      if (!confirm(`Send ${p.steps.length} changes to the DEQ2496? The current settings are read first so you can undo.`)) return;
      applyBtn.disabled = true; applyBtn.textContent = "Applying…";
      try { const r = await rpc("wizard_apply", { answers }); toast(`Applied ${r.applied} changes${r.snapshot ? " (undo available)" : ""}`, 4000); S.info.can_undo = true; plan(); }
      catch (e) { toast(e.message, 5000); applyBtn.disabled = false; applyBtn.textContent = "Apply to unit"; }
    } }, "Apply to unit");
    const undoBtn = h("button", { disabled: !S.info.can_undo, onclick: async () => {
      if (!confirm("Put the unit back the way it was before the wizard?")) return;
      try { toast("Undo: " + await rpc("wizard_undo"), 4000); S.info.can_undo = false; plan(); } catch (e) { toast(e.message); }
    } }, "Undo wizard");
    right.append(h("div", { class: "box" }, h("h3", {}, `${p.title}`), h("div", { class: "sub" }, `${p.summary} (${p.steps.length} changes)`),
      tbl, h("h3", { style: "margin-top:14px" }, "Then, on the unit itself"),
      h("ul", { class: "manual" }, p.manual.map(m => h("li", {}, m))),
      h("div", { class: "row", style: "justify-content:space-between" }, undoBtn, applyBtn)));
  };
  render();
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
