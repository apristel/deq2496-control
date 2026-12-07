"""
High-level, thread-safe client for one DEQ2496. Both the desktop UI and the
network API go through this class, so every safety check lives in one place.
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from . import protocol as P
from .params import BY_ADDRESS, DISPLAY_VIEWS, PARAMS, Param
from .transport import Transport

Listener = Callable[[str, dict], None]


class DeviceError(Exception):
    pass


class FlashCancelled(Exception):
    pass


@dataclass
class Identity:
    text: str
    device_id: int

    @property
    def bootloader(self) -> bool:
        return "BOOT" in self.text.upper()

    @property
    def version(self) -> str:
        t = self.text.strip()
        return t.split("V", 1)[-1].strip() if " V" in t else t


class DeviceClient:
    def __init__(self, transport: Transport | None = None, device_id: int = 0):
        self.transport = transport
        self.device_id = device_id
        self.lrmode = 0                    # 0 dual mono, 1 stereo (byte 2 of 0x22)
        self.identity: Identity | None = None
        self.values: dict[str, int] = {}   # last known raw value per param key
        self.value_source: dict[str, str] = {}
        self._listeners: list[Listener] = []
        self._waiters: list[tuple[int, threading.Event, list]] = []
        self._wlock = threading.Lock()
        self._req_lock = threading.RLock()  # one request/response at a time
        self._nrpn = {"msb": None, "lsb": None, "hi": None}
        self._pending: dict[str, int] = {}
        self._pend_cv = threading.Condition()
        self._sender: threading.Thread | None = None
        self._running = False
        self.flashing = False

    # ------------------------------------------------------------ plumbing
    def add_listener(self, fn: Listener):
        self._listeners.append(fn)

    def remove_listener(self, fn: Listener):
        if fn in self._listeners:
            self._listeners.remove(fn)

    def _emit(self, kind: str, **payload):
        for fn in list(self._listeners):
            try:
                fn(kind, payload)
            except Exception:
                import traceback
                traceback.print_exc()

    @property
    def connected(self) -> bool:
        return bool(self.transport and self.transport.is_open)

    def connect(self, transport: Transport | None = None):
        if transport is not None:
            self.disconnect()
            self.transport = transport
        if not self.transport:
            raise DeviceError("no transport")
        self.transport.set_receiver(self._on_midi)
        self.transport.open()
        self._running = True
        self._sender = threading.Thread(target=self._send_loop, daemon=True, name="param-sender")
        self._sender.start()
        self._emit("connection", connected=True, port=self.transport.name)

    def disconnect(self):
        self._running = False
        with self._pend_cv:
            self._pend_cv.notify_all()
        if self.transport:
            try:
                self.transport.close()
            finally:
                self.transport.set_receiver(None)
        self.identity = None
        self._emit("connection", connected=False, port="")

    def send_raw(self, msg: bytes):
        """Every outgoing byte passes through here; flash writes are re-checked."""
        if not self.connected:
            raise DeviceError("not connected")
        msg = bytes(msg)
        P.check_flash_message_safe(msg)   # raises on anything touching the bootloader
        self.transport.send(msg)
        self._emit("midi_out", data=msg.hex(" "))

    def _on_midi(self, msg: bytes):
        self._emit("midi_in", data=msg.hex(" "))
        if msg and msg[0] == 0xF0:
            p = P.parse(msg)
            if not p:
                return
            with self._wlock:
                for w in list(self._waiters):
                    cmd, ev, box = w
                    if cmd == p.command and not ev.is_set():
                        box.append(p)
                        ev.set()
                        self._waiters.remove(w)
                        break
            if p.command == P.CMD_WRITE_VALUE:
                self._apply_incoming_value(p.data)
            elif p.command == P.CMD_IDENTIFY_RESP:
                pass
            elif p.command not in (P.CMD_SCREEN_RESP, P.CMD_WRITE_PRESET, P.CMD_WRITE_FLASH_RESP):
                self._emit("sysex_in", command=p.command, data=p.data.hex(" "))
        elif msg and msg[0] & 0xF0 == 0xB0 and len(msg) >= 3:
            self._on_cc(msg[1], msg[2])
        elif msg and msg[0] & 0xF0 == 0xC0 and len(msg) >= 2:
            self._emit("program", number=msg[1], source="device")

    def _apply_incoming_value(self, d: bytes):
        if len(d) < 5:
            return
        mod, off, ln = d[0], d[2], d[3]
        val = d[4] if ln == 1 or len(d) < 6 else P.from14(d[4], d[5])
        prm = BY_ADDRESS.get((mod, off))
        if prm:
            self._set_cache(prm.key, val, "device")

    def _on_cc(self, cc: int, val: int):
        n = self._nrpn
        if cc == 99:
            n["msb"] = val
        elif cc == 98:
            n["lsb"] = val
        elif cc == 6:
            n["hi"] = val
        elif cc == 38 and n["msb"] is not None and n["lsb"] is not None:
            prm = BY_ADDRESS.get((n["msb"], n["lsb"]))
            if prm:
                v = val if prm.length == 1 or n["hi"] is None else P.from14(n["hi"], val)
                if prm.length == 1 and n["hi"] not in (None, 0):
                    v = val
                self._set_cache(prm.key, v, "device")
        elif 1 <= cc <= 31:            # direct mode GEQ left
            self._set_cache(f"geq.gain.{cc}.L", val, "device")
        elif 33 <= cc <= 63:
            self._set_cache(f"geq.gain.{cc - 32}.R", val, "device")

    def _set_cache(self, key: str, val: int, source: str):
        self.values[key] = val
        self.value_source[key] = source
        self._emit("param", key=key, value=val, display=PARAMS[key].display(val), source=source)

    def _wait_for(self, cmd: int):
        ev, box = threading.Event(), []
        with self._wlock:
            self._waiters.append((cmd, ev, box))
        return ev, box

    def _cancel_wait(self, ev):
        with self._wlock:
            self._waiters = [w for w in self._waiters if w[1] is not ev]

    def request(self, msg: bytes, expect: int, timeout: float = 2.0) -> P.SysEx:
        with self._req_lock:
            ev, box = self._wait_for(expect)
            self.send_raw(msg)
            if not ev.wait(timeout):
                self._cancel_wait(ev)
                raise TimeoutError(f"no {P.COMMAND_NAMES.get(expect, hex(expect))} reply within {timeout:.1f}s")
            return box[0]

    # ------------------------------------------------------------ queries
    def identify(self, timeout: float = 1.5) -> Identity:
        r = self.request(P.build(P.CMD_IDENTIFY, b"", self.device_id), P.CMD_IDENTIFY_RESP, timeout)
        text = bytes(b for b in r.data if b).decode("ascii", "replace")
        self.identity = Identity(text, r.device_id)
        self._emit("identity", text=text, device_id=r.device_id, bootloader=self.identity.bootloader)
        return self.identity

    def discover(self, timeout: float = 1.5) -> Identity:
        """Identify using the broadcast ID and adopt whatever ID the unit answers with."""
        r = self.request(P.build(P.CMD_IDENTIFY, b"", P.DEVICE_ANY), P.CMD_IDENTIFY_RESP, timeout)
        self.device_id = r.device_id if r.device_id != P.DEVICE_ANY else self.device_id
        text = bytes(b for b in r.data if b).decode("ascii", "replace")
        self.identity = Identity(text, self.device_id)
        self._emit("identity", text=text, device_id=self.device_id, bootloader=self.identity.bootloader)
        return self.identity

    def screenshot(self, timeout: float = 4.0) -> list[list[int]]:
        r = self.request(P.build(P.CMD_GET_SCREEN, b"", self.device_id), P.CMD_SCREEN_RESP, timeout)
        rows = P.decode_screen(r.data)
        self._emit("screen", rows=rows)
        return rows

    def _write_shared_setting(self, key: str, value: int):
        for mode in (0, 1):
            self._send_param(PARAMS[key], value, lrmode=mode)
        self._set_cache(key, value, "app")
        time.sleep(0.05)

    def show_display(self, view: str, rta_level: int | None = None) -> list[list[int]]:
        """Select a display, optionally set its RTA scale, and capture it once."""
        if view not in DISPLAY_VIEWS:
            raise ValueError(f"Unknown display view {view!r}")
        if not self.connected or (self.identity and self.identity.bootloader):
            raise DeviceError("Connect to the DEQ2496 in normal mode to choose a display.")
        group, _, module, page, source = DISPLAY_VIEWS[view]
        prefix = "rta" if group == "RTA" else "meter"
        if rta_level is not None and (prefix != "rta" or type(rta_level) is not int or not 0 <= rta_level <= 12):
            raise ValueError("Choose an RTA view and a display level from 0 to 12.")
        with self._req_lock:
            self._write_shared_setting("menu.select", module)
            if rta_level is not None:
                self._write_shared_setting("rta.autolevel", 0)
                rta_source = self.values.get("io.rta_input")
                if rta_source != 3:
                    self._write_shared_setting("rta.upper", rta_level)
                if rta_source in (None, 3):
                    self._write_shared_setting("rta.upper_mic", rta_level)
            self._write_shared_setting(f"{prefix}.page", page)
            if source is not None:
                self._write_shared_setting("meter.source", source)
            return self.screenshot()

    def read_bypass_status(self) -> dict:
        """Open the bypass menu and take one LCD reading."""
        with self._req_lock:
            self._send_param(PARAMS["menu.select"], 7, lrmode=1)
            time.sleep(0.15)
            return P.bypass_status_from_lcd(self.screenshot())

    def set_stereo_bypass(self, enabled: bool, module: str | None = None) -> dict:
        """Set one module or the relay in Stereo Link and verify its LCD state."""
        if module is not None and module not in P.BYPASS_MODULES:
            raise ValueError("Unknown bypass module")

        def get_state(status):
            return status["active"] if module is None else status["modules"].get(module)

        with self._req_lock:
            status = self.read_bypass_status()
            current = get_state(status)
            if module is not None and status["active"] is True:
                raise DeviceError("Turn whole-unit bypass off before changing a module.")
            if current is None:
                raise DeviceError("Stereo Link bypass status is unavailable. Check the BYPASS display on the unit.")
            keys = [f"byp.{module or 'relay'}.{side}" for side in ("L", "R")]
            if current != enabled:
                for key in keys:
                    self._send_param(PARAMS[key], int(enabled), lrmode=1)
                time.sleep(0.15)
                status = P.bypass_status_from_lcd(self.screenshot())
                if get_state(status) != enabled:
                    raise DeviceError("The unit did not confirm the requested bypass state.")
            for key in keys:
                self._set_cache(key, int(enabled), "device")
            return status

    def read_preset(self, slot: int, timeout: float = 3.0) -> P.Preset:
        r = self.request(P.build(P.CMD_READ_PRESET, bytes([slot]), self.device_id), P.CMD_WRITE_PRESET, timeout)
        return P.parse_preset(r)

    # ------------------------------------------------------------ writes (normal operation)
    def set_param(self, key: str, raw: int, immediate: bool = False):
        """Queue a 0x22 write. Rapid changes to the same key are coalesced."""
        prm = PARAMS[key]
        raw = prm.clamp(raw)
        self._set_cache(key, raw, "app")
        if immediate:
            self._send_param(prm, raw)
            return
        with self._pend_cv:
            self._pending[key] = raw
            self._pend_cv.notify()

    def set_stereo_params(self, values: dict[str, int]) -> dict[str, int]:
        """Apply the same values to paired controls in the hardware's current channel mode."""
        changes = []
        for key, raw in values.items():
            left = PARAMS.get(f"{key}.L")
            right = PARAMS.get(f"{key}.R")
            if not left or not right or left.danger or right.danger:
                raise ValueError(f"{key} is not a writable stereo pair")
            value = left.clamp(int(raw))
            changes.append((left, right, value))

        updated = {}
        with self._req_lock:
            for left, right, value in changes:
                # The mode byte addresses the current edit mode. Match either mode
                # without changing the hardware's channel configuration.
                for lrmode in (0, 1):
                    for prm in (left, right):
                        self._send_param(prm, value, lrmode=lrmode)
                for prm in (left, right):
                    self._set_cache(prm.key, value, "app")
                    updated[prm.key] = value
                if len(changes) > 1:
                    time.sleep(0.01)
        return updated

    def apply_module_preset(self, module: str, name: str) -> str:
        from .module_presets import MODULE_PRESETS

        preset = MODULE_PRESETS.get(module, {}).get(name)
        if preset is None:
            raise ValueError("Unknown module preset")
        if not self.connected or (self.identity and self.identity.bootloader):
            raise DeviceError("Connect to the DEQ2496 in normal mode before applying a preset.")
        with self._req_lock:
            for key, value in preset["values"].items():
                if key in PARAMS:
                    self._write_shared_setting(key, value)
                else:
                    self.set_stereo_params({key: value})
        return preset["name"]

    def _send_param(self, prm: Param, raw: int, *, lrmode: int | None = None):
        val = bytes([raw]) if prm.length == 1 else P.to14(raw)
        lr = (self.lrmode if prm.module <= 7 else 0) if lrmode is None else lrmode
        self.send_raw(P.build(P.CMD_WRITE_VALUE, bytes([prm.module, lr, prm.offset, prm.length]) + val,
                              self.device_id))
        if prm.key == "util.midi_ch":
            self.device_id = raw
            self._emit("device_id", device_id=raw)

    def _send_loop(self):
        while self._running:
            with self._pend_cv:
                while self._running and not self._pending:
                    self._pend_cv.wait(0.5)
                if not self._running:
                    return
                key, raw = next(iter(self._pending.items()))
                del self._pending[key]
            if self.flashing:
                continue
            try:
                with self._req_lock:
                    self._send_param(PARAMS[key], raw)
            except Exception as e:
                self._emit("error", message=f"{key}: {e}")
            time.sleep(0.004)

    def program_change(self, number: int):
        """Recall preset 1-64 (0 = initial data) via MIDI program change."""
        if not 0 <= number <= 64:
            raise ValueError("preset 0-64")
        self.send_raw(bytes([0xC0 | (self.device_id & 0x0F), number]))
        self._emit("program", number=number, source="app")

    def write_preset(self, preset: P.Preset, slot: int):
        if not 0 <= slot <= 64:
            raise ValueError("slot 0-64")
        self.send_raw(P.preset_message(preset, slot, self.device_id))

    def set_lcd_message(self, text: str):
        self.send_raw(P.lcd_message(text, self.device_id))

    # ------------------------------------------------------------ flashing
    def flash(self, messages: list[bytes], progress: Callable[[int, int, str], None] | None = None,
              cancel: threading.Event | None = None, delay: float = 0.03, ack_timeout: float = 10.0,
              require_bootloader: bool = True):
        """Send 0x34 messages, waiting for the unit's 0x35 ack after each 4 KiB block.
        Every message is re-validated; nothing below 0x4000 can be sent."""
        if not self.connected:
            raise DeviceError("not connected")
        # validate everything before the first byte goes out
        decoded = [P.check_flash_message_safe(m) for m in messages]
        if any(d is None for d in decoded):
            raise DeviceError("flash list contains non-flash messages")
        if require_bootloader:
            ident = self.identify()
            if not ident.bootloader:
                raise DeviceError("the unit is not in bootloader mode (power on while holding UTILITY)")
        total = sum(1 for d in decoded if d.num != P.MSG_BLOCK)
        done = 0
        self.flashing = True
        self._emit("flash", state="start", total=total)
        try:
            with self._req_lock:
                for msg, sb in zip(messages, decoded):
                    if cancel is not None and cancel.is_set():
                        raise FlashCancelled("cancelled (the last block was not written; the bootloader is untouched)")
                    if sb.num == P.MSG_BLOCK:
                        self.send_raw(msg)
                        time.sleep(delay)
                        continue
                    if sb.num & 0xF == 15:
                        ev, box = self._wait_for(P.CMD_WRITE_FLASH_RESP)
                        self.send_raw(msg)
                        if not ev.wait(ack_timeout):
                            self._cancel_wait(ev)
                            raise DeviceError(f"no acknowledgement for block 0x{(sb.num >> 4) << 12:05X}")
                        r = box[0]
                        status = r.data[2] if len(r.data) >= 3 else 0
                        if status != 0:
                            why = {1: "missing sub-block", 2: "flash erase failed", 3: "flash write failed"}
                            raise DeviceError(f"unit reported {why.get(status, status)} at block "
                                              f"0x{(sb.num >> 4) << 12:05X}")
                    else:
                        self.send_raw(msg)
                        time.sleep(delay)
                    done += 1
                    if progress:
                        progress(done, total, f"0x{sb.address:05X}")
                    self._emit("flash", state="progress", done=done, total=total, address=sb.address)
            self._emit("flash", state="done", total=total)
        except Exception as e:
            self._emit("flash", state="error", message=str(e))
            raise
        finally:
            self.flashing = False

    # ------------------------------------------------------------ state file
    def save_state(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w") as f:
            json.dump({"device_id": self.device_id, "lrmode": self.lrmode, "values": self.values}, f, indent=1)

    def load_state(self, path: str):
        try:
            with open(path) as f:
                d: dict[str, Any] = json.load(f)
        except (OSError, ValueError):
            return
        self.device_id = int(d.get("device_id", self.device_id))
        self.lrmode = int(d.get("lrmode", 0))
        self.values.update({k: int(v) for k, v in d.get("values", {}).items() if k in PARAMS})
