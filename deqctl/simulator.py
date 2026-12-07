"""
A virtual DEQ2496 that speaks the same SysEx as the real unit. Used for tests,
for demoing the UI without hardware, and as a dry-run target before flashing.
"""
from __future__ import annotations

import random
import threading

from . import protocol as P
from .params import BY_ADDRESS, MODULES, PARAMS


class SimulatedDEQ2496:
    def __init__(self, device_id: int = 0, bootloader: bool = False):
        self.device_id = device_id
        self.bootloader = bootloader
        self.emit = lambda msg: None
        self.values: dict[str, int] = {k: p.default for k, p in PARAMS.items()}
        self.flash = bytearray(b"\xFF" * P.FLASH_SIZE)
        self._pending: dict[int, bytes] = {}
        self.violations: list[str] = []
        self.lcd_text = ""
        self.menu = "GEQ"
        self.last_change = ""
        self.program = 0
        self.log: list[bytes] = []
        self._lock = threading.Lock()
        rnd = random.Random(2496)
        body = bytes(rnd.randrange(0, 128) for _ in range(337))
        # real unit (fw 2.5): slot 0 = 349-byte record titled "INITIAL DATA"
        self.presets: dict[int, bytes] = {0: body + b"INITIAL DATA"}
        # a demo logo so "flash then look" works
        self.flash[P.LOGO_ADDRESS:P.LOGO_ADDRESS + 3200] = bytes(3200)

    # -------------------------------------------------- MIDI in
    def receive(self, msg: bytes):
        with self._lock:
            self.log.append(msg)
            if msg[0] & 0xF0 == 0xC0:       # program change
                self.program = msg[1]
                self.last_change = f"PRESET {msg[1]}"
                return
            if msg[0] & 0xF0 == 0xB0:
                return
            p = P.parse(msg)
            if not p or p.model not in (P.MODEL_DEQ2496, 0x7F):
                return
            if p.device_id not in (self.device_id, P.DEVICE_ANY):
                return
            self._handle(p)

    def _reply(self, cmd: int, data: bytes = b""):
        self.emit(P.build(cmd, data, self.device_id))

    def _handle(self, p: P.SysEx):
        c = p.command
        if c == P.CMD_IDENTIFY:
            name = b"DEQ2496V2 BOOTLOAD" if self.bootloader else b"DEQ2496 V 2.5"
            self._reply(P.CMD_IDENTIFY_RESP, name + b"\x00")
        elif c == P.CMD_WRITE_FLASH:
            self._flash_write(p)
        elif self.bootloader:
            return
        elif c == P.CMD_GET_SCREEN:
            self._reply(P.CMD_SCREEN_RESP, P.encode_screen(self.render())[:-7])  # 2.5 bug: 7 short
        elif c == P.CMD_READ_PRESET:
            slot = p.data[0] if p.data else 0
            body = self.presets.get(slot)
            if body is not None:
                n = len(body) - 12
                self._reply(P.CMD_WRITE_PRESET, bytes([slot]) + P.to14(n) + body)
        elif c == P.CMD_WRITE_PRESET:
            slot = p.data[0]
            if slot <= 64:
                self.presets[slot] = bytes(p.data[3:])
                self.last_change = f"PRESET {slot} STORED" if slot else "EDIT BUFFER LOADED"
        elif c == P.CMD_WRITE_VALUE:
            mod, _lr, off, ln = p.data[0], p.data[1], p.data[2], p.data[3]
            val = p.data[4] if ln == 1 else P.from14(p.data[4], p.data[5])
            prm = BY_ADDRESS.get((mod, off))
            if prm:
                self.values[prm.key] = val
                self.last_change = f"{prm.label} {prm.channel}  {prm.display(val)}".strip()
                if prm.key == "menu.select":
                    self.menu = prm.display(val)
                elif prm.module in MODULES and prm.module != 127:
                    self.menu = MODULES[prm.module]
                if prm.key == "util.midi_ch":
                    self.device_id = val
        elif c == P.CMD_SET_MIDI_CHANNEL:
            self.device_id = p.data[0] & 0x7F

    def _flash_write(self, p: P.SysEx):
        sb = P.decode_flash_message(p.raw)
        if sb is None:
            return
        if sb.num == P.MSG_BLOCK:
            self.lcd_text = sb.payload.split(b"\0")[0].decode("latin-1")
            return
        blk, sub = sb.num >> 4, sb.num & 0xF
        if sb.num < P.BOOTLOADER_SUBBLOCK_END:
            self.violations.append(f"bootloader sub-block 0x{sb.num:04X}")
        if not sb.checksum_ok:
            self.violations.append(f"checksum 0x{sb.num:04X}")
        self._pending[sub] = sb.payload
        if sub == 15:
            status = 0
            if len(self._pending) != 16:
                status = 1
            elif blk < 4:
                status = 2   # pretend it refused; the real unit would not!
            else:
                data = P.block_coder(blk, b"".join(self._pending[i] for i in range(16)))
                self.flash[blk << 12:(blk + 1) << 12] = data
                self.lcd_text = f"BLOCK {blk:02X} OK"
            self._pending.clear()
            self._reply(P.CMD_WRITE_FLASH_RESP, P.to14(sb.num) + bytes([status]))

    # -------------------------------------------------- front panel
    def turn(self, key: str, value: int):
        """Simulate someone turning a knob on the unit: it transmits 0x22."""
        prm = PARAMS[key]
        self.values[key] = value
        data = bytes([prm.module, 0, prm.offset, prm.length]) + (
            bytes([value]) if prm.length == 1 else P.to14(value))
        self._reply(P.CMD_WRITE_VALUE, data)

    def logo_rows(self):
        return P.rows_from_logo(bytes(self.flash[P.LOGO_ADDRESS:P.LOGO_ADDRESS + 3200]))

    def render(self) -> list[list[int]]:
        from PIL import Image, ImageDraw
        img = Image.new("1", (P.LCD_W, P.LCD_H), 0)
        d = ImageDraw.Draw(img)
        if self.bootloader:
            d.text((4, 4), "DEQ2496V2 BOOTLOADER V2.2", fill=1)
            d.text((4, 30), self.lcd_text or "WAITING FOR DATA", fill=1)
        else:
            d.rectangle((0, 0, 319, 11), fill=1)
            d.text((3, 0), f"{self.menu}", fill=0)
            d.text((250, 0), "SIMULATOR", fill=0)
            d.text((4, 20), self.last_change or "DEQ2496 V 2.5", fill=1)
            # little GEQ display
            for i in range(31):
                g = 30 - self.values.get(f"geq.gain.{i + 1}.L", 30)
                x = 8 + i * 10
                y0 = 58
                d.rectangle((x, min(y0, y0 - g), x + 6, max(y0, y0 - g)), fill=1)
            d.line((4, 58, 316, 58), fill=1)
            if self.lcd_text:
                d.text((4, 66), self.lcd_text, fill=1)
        px = img.load()
        return [[1 if px[x, y] else 0 for x in range(P.LCD_W)] for y in range(P.LCD_H)]
