# Remote API (for the Android app)

The PC app can expose the DEQ2496 on your local network so a phone or tablet can control it.
Start it on the **REMOTE** page. The PC keeps the only MIDI connection; remote clients talk to the PC.

```
Android app  ──Wi-Fi / WebSocket──▶  DEQ2496 Control (PC)  ──USB-MIDI──▶  DEQ2496
```

## Connection

* Transport: WebSocket, `ws://<pc-ip>:8765` (port configurable), text frames, one JSON object per frame.
* Discovery: `GET http://<pc-ip>:8765/info` returns public info (`service`, `api`, `app_version`, `connected`, `identity`).
* Pairing: the first message must be `{"cmd":"auth","token":"123456"}` with the 6-digit code shown on the PC.
  Wrong codes are answered after a 1 s delay. "New code" on the PC invalidates old ones for new connections.

## Requests and replies

Every request may carry an `id`; the reply echoes it:

```json
→ {"id": 7, "cmd": "set_param", "key": "geq.gain.17.L", "value": 24}
← {"id": 7, "ok": true, "result": {"key": "geq.gain.17.L", "value": 24, "display": "+3.0 dB"}}
← {"id": 8, "ok": false, "error": "unknown parameter foo"}
```

| cmd | fields | result |
|---|---|---|
| `auth` | `token` | same as `info` |
| `info` | | `connected`, `port`, `identity`, `device_id`, `lrmode`, `bootloader` |
| `schema` | | list of every parameter: `key`, `module`, `offset`, `label`, `min`, `max`, `length`, `choices`, `group`, `channel`, `index`, `default`, `danger` |
| `values` | | `{key: raw}` last known raw values (sent by any client or reported by the unit) |
| `identify` | | `text`, `bootloader`, `device_id` |
| `set_param` | `key`, `value` (raw int), `confirm` (needed for `danger` params) | `key`, `value`, `display` |
| `set_params` | `values: {key: raw}` (danger params are skipped) | `true` |
| `eq_profiles` | | Starter curves grouped by `geq`, `peq` and `deq`. Each has `name`, `description`, `preview`, and stereo parameter `values`. Imported curves include a `source` URL. |
| `module_presets` | | Starter presets grouped by `width`, `fbd` and `dyn` |
| `apply_module_preset` | `module`, `preset` ID | Applies the selected starter settings and returns its name |
| `set_stereo_params` | `values: {base_key: raw}`, e.g. `{"geq.gain.1": 30}` | Both channel keys and their new raw values |
| `program` | `number` 0-64 | `true` |
| `display_views` | | List of RTA and meter views with `id`, `group` and `label` |
| `show_display` | `view` ID, optional `rta_level` (0–12, each step is −5 dB) for RTA views | Selects the view on the unit and returns one snapshot in the same format as `screenshot` |
| `screenshot` | | `width` 320, `height` 80, `data`: base64 of 3200 bytes, 1 bit per pixel, MSB = leftmost, 1 = dark pixel |
| `bypass_status` | | `active` is whole-unit bypass from one LCD capture (`null` for an unrecognized display). `modules` gives the visible Stereo Link module bypass states. |
| `stereo_bypass` | `active` (boolean), optional `module` (geq, peq, deq, dyn, width, limit) | Same as `bypass_status`, verified after setting both channels. Omit `module` to control the whole unit. |
| `lcd_message` | `text` | `true` (shows text on the unit, writes nothing) |

| `formats` | | `keys: {key: fid}`, `tables: {fid: [display strings for min..max]}` (numeric params) |
| `wizard_questions` | `answers` | questions visible for these answers, with optional section headings and a refresh flag |
| `wizard_plan` | `answers` | `title`, `summary`, `steps` [{key, value, display, label, why}], `rows` (folded), `guidance` (setup and listening tips), `manual` (tasks on the unit) |
| `wizard_apply` | `answers` | `applied`, `snapshot` (edit buffer read first for undo) |
| `wizard_undo` | | text |
| `live` | `on`, `interval` | server-side LCD polling (headless server) |
| `lrmode` | `stereo` | channel mode byte used for writes |
| `ports` / `connect` / `disconnect` | `in`, `out`, `device_id`, `sim` | headless server only |

The same port serves the browser UI over plain HTTP (`/`, `/app.js`, `/style.css`, `/help.md`);
the WebSocket lives at `/ws` (any path with an Upgrade header works).

`flash`, raw SysEx and anything else that writes flash are refused by design.

## Events (pushed to every authenticated client)

```json
{"event": "param", "key": "peq.gain.3.L", "value": 40, "display": "-5.0 dB", "source": "device|app"}
{"event": "screen", "data": "<base64 3200 bytes>"}
{"event": "identity", "text": "DEQ2496 V 2.5", "device_id": 0, "bootloader": false}
{"event": "connection", "connected": true, "port": "UM-ONE 0 / UM-ONE 1"}
{"event": "program", "number": 3, "source": "app"}
{"event": "flash", "state": "progress", "done": 5, "total": 16, "address": 516096}
```

`screen` events arrive whenever the PC grabs the LCD (the PC's live screen setting). A phone UI can
draw the same orange LCD from them without asking.

## Parameter keys

Keys are stable: `<module>.<name>[.<band>].<L|R>`, e.g. `geq.gain.1.L` (20 Hz, left),
`peq.freq.10.R`, `dyn.lim_thresh.L`, `util.contrast`, `menu.select`. Raw values follow Behringer's
"DEQ2496 MIDI SysEx Implementation" table; `display` strings are computed on the PC so the phone
does not need the formulas. Use `schema` to build the UI dynamically.
