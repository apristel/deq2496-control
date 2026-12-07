"""
DEQ2496 (V2 hardware) SysEx protocol: message framing, 7/8 coding, the
firmware-write ciphers, screenshot and boot-logo conversion.

Sources: Behringer "DEQ2496 MIDI SysEx Implementation" V1.4 (2004) and the
reverse engineering by Malvineous in behringerctl (GPL-3.0), re-implemented here.

SAFETY: flash addresses 0x00000-0x03FFF hold the bootloader. Nothing in this
module will encode, or let through, a write to that range.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .params import BYPASS_MODULES

MFR = bytes([0x00, 0x20, 0x32])  # Behringer
MODEL_DEQ2496 = 0x12
DEVICE_ANY = 0x7F

# Commands
CMD_IDENTIFY = 0x01
CMD_IDENTIFY_RESP = 0x02
CMD_WRITE_PRESET = 0x20
CMD_WRITE_MODULE_PRESET = 0x21
CMD_WRITE_VALUE = 0x22
CMD_SET_MIDI_CHANNEL = 0x24
CMD_WRITE_FLASH = 0x34
CMD_WRITE_FLASH_RESP = 0x35
CMD_SCREEN_RESP = 0x36
CMD_READ_PRESET = 0x60
CMD_READ_MODULE_PRESET = 0x61
CMD_GET_SCREEN = 0x76

COMMAND_NAMES = {
    0x01: "identify", 0x02: "identify-response", 0x20: "preset", 0x21: "module-preset",
    0x22: "write-value", 0x24: "set-midi-channel", 0x34: "write-flash",
    0x35: "flash-ack", 0x36: "screen-dump", 0x60: "read-preset",
    0x61: "read-module-preset", 0x76: "get-screen",
}

FLASH_SIZE = 0x80000
BOOTLOADER_END = 0x4000            # never write below this
BOOTLOADER_SUBBLOCK_END = (BOOTLOADER_END >> 12) << 4   # 0x40
LOGO_ADDRESS = 0x7E000
LOGO_W, LOGO_H = 320, 80
LCD_W, LCD_H = 320, 80
MSG_BLOCK = 0xFF00

KEY_FW_BLOCK = b"TZ'04"  # V2 hardware (V1 uses TZ'02)
KEY_FW_APP = b"- ORIGINAL BEHRINGER CODE - COPYRIGHT 2004 - BGER/TZ - \x00"

FLASH_REGIONS = [
    (0x00000, 0x04000, "Bootloader (never written)"),
    (0x04000, 0x74000, "Application"),
    (0x74000, 0x7C000, "User presets"),
    (0x7C000, 0x7E000, "Scratch"),
    (0x7E000, 0x80000, "Boot logo"),
]


class UnsafeFlashError(Exception):
    """Raised for anything that would touch the bootloader."""


def region_name(addr: int) -> str:
    for lo, hi, name in FLASH_REGIONS:
        if lo <= addr < hi:
            return name
    return "outside flash"


# ---------------------------------------------------------------- framing

def build(command: int, data=b"", device_id: int = 0, model: int = MODEL_DEQ2496) -> bytes:
    data = bytes(data)
    if any(b > 0x7F for b in data):
        raise ValueError("SysEx data bytes must be 7-bit")
    return b"\xF0" + MFR + bytes([device_id & 0x7F, model & 0x7F, command & 0x7F]) + data + b"\xF7"


@dataclass
class SysEx:
    device_id: int
    model: int
    command: int
    data: bytes
    raw: bytes = field(repr=False, default=b"")

    @property
    def name(self) -> str:
        return COMMAND_NAMES.get(self.command, f"0x{self.command:02X}")


def parse(msg: bytes) -> SysEx | None:
    msg = bytes(msg)
    if len(msg) < 8 or msg[0] != 0xF0 or msg[-1] != 0xF7 or msg[1:4] != MFR:
        return None
    return SysEx(msg[4], msg[5], msg[6], msg[7:-1], msg)


def iter_sysex(raw: bytes):
    """Yield complete F0..F7 messages from a byte stream (e.g. a .syx file)."""
    i = 0
    while True:
        s = raw.find(b"\xF0", i)
        if s < 0:
            return
        e = raw.find(b"\xF7", s)
        if e < 0:
            return
        yield raw[s:e + 1]
        i = e + 1


class SysExAssembler:
    """Joins SysEx that the Windows MIDI driver delivers in ~1 KB pieces."""

    MAX = 64 * 1024

    def __init__(self):
        self.buf: bytearray | None = None

    def feed(self, chunk) -> list[bytes]:
        out = []
        for b in bytes(chunk):
            if b == 0xF0:
                self.buf = bytearray([b])
            elif self.buf is not None:
                if b >= 0xF8:          # realtime bytes may be interleaved
                    continue
                if b & 0x80 and b != 0xF7:
                    self.buf = None    # aborted sysex
                    continue
                self.buf.append(b)
                if b == 0xF7:
                    out.append(bytes(self.buf))
                    self.buf = None
                elif len(self.buf) > self.MAX:
                    self.buf = None
        return out


# ---------------------------------------------------------------- 7-bit helpers

def to14(value: int) -> bytes:
    """Two-byte value as sent in 0x22/0x35 messages: 7-bit MSB, 7-bit LSB."""
    value = int(value)
    if not 0 <= value < 0x4000:
        raise ValueError("value out of 14-bit range")
    return bytes([(value >> 7) & 0x7F, value & 0x7F])


def from14(hi: int, lo: int) -> int:
    return ((hi & 0x7F) << 7) | (lo & 0x7F)


def seven_eight_encode(d: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(d), 7):
        hi = 0
        for j in range(7):
            v = d[i + j] if i + j < len(d) else 0
            out.append(v & 0x7F)
            hi = (hi << 1) | (v >> 7)
        out.append(hi)
    return bytes(out)


def seven_eight_decode(d: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(d) - len(d) % 8, 8):
        hi = d[i + 7]
        for j in range(7):
            out.append(d[i + j] | ((hi << j << 1) & 0x80))
    return bytes(out)


def xor(key: bytes, data: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def checksum_tz(data: bytes) -> int:
    crc = 0
    for b in data:
        for _ in range(8):
            if not ((b ^ crc) & 1):
                crc ^= 0x19
            b >>= 1
            crc = ((crc & 1) << 7) | (crc >> 1)
    return crc ^ 0xBF


def block_coder(block_num: int, data: bytes) -> bytes:
    """Cipher applied to a whole 4 KiB block (16-bit LFSR keyed by block number). Symmetric."""
    data = bytearray(data)
    key = block_num or 0x545A
    for pos in range(0, len(data), 2):
        key ^= ((key & 1) << 15) | ((key & 1) << 2) | (key & 1)
        key >>= 1
        data[pos] ^= key & 0xFF
        if pos + 1 < len(data):
            data[pos + 1] ^= key >> 8
    return bytes(data)


# ---------------------------------------------------------------- firmware messages

def pack_subblock(num: int, payload: bytes, device_id: int = 0) -> bytes:
    if len(payload) != 256:
        raise ValueError("sub-block payload must be 256 bytes")
    if num != MSG_BLOCK and num < BOOTLOADER_SUBBLOCK_END:
        raise UnsafeFlashError(f"refusing sub-block 0x{num:04X}: bootloader area")
    body = bytes([num >> 8, num & 0xFF, checksum_tz(payload)]) + payload
    return build(CMD_WRITE_FLASH, seven_eight_encode(xor(KEY_FW_BLOCK, body)), device_id)


def lcd_message(text: str, device_id: int = 0) -> bytes:
    """0x34 with block 0xFF00: shows text on the LCD. Writes nothing to flash."""
    data = text.encode("latin-1", "replace")[:255].ljust(256, b"\0")
    return pack_subblock(MSG_BLOCK, data, device_id)


@dataclass
class FlashSubblock:
    num: int            # 0xFF00 for LCD text
    checksum_ok: bool
    payload: bytes

    @property
    def address(self) -> int | None:
        return None if self.num == MSG_BLOCK else (self.num >> 4) << 12 | (self.num & 0xF) << 8


def decode_flash_message(msg: bytes) -> FlashSubblock | None:
    p = parse(msg)
    if not p or p.command != CMD_WRITE_FLASH:
        return None
    d = xor(KEY_FW_BLOCK, seven_eight_decode(p.data))
    if len(d) < 3 + 256:
        return None
    num, ck, payload = (d[0] << 8) | d[1], d[2], d[3:3 + 256]
    return FlashSubblock(num, checksum_tz(payload) == ck, payload)


def check_flash_message_safe(msg: bytes) -> FlashSubblock | None:
    """Final gate before any byte goes to the unit. Returns the decoded
    sub-block for 0x34 messages, None for other messages; raises if unsafe."""
    p = parse(msg)
    if p is None or p.command != CMD_WRITE_FLASH:
        return None
    sb = decode_flash_message(msg)
    if sb is None:
        raise UnsafeFlashError("malformed flash write message")
    if sb.num != MSG_BLOCK and sb.num < BOOTLOADER_SUBBLOCK_END:
        raise UnsafeFlashError(f"flash write to 0x{sb.address:05X} is inside the bootloader")
    if sb.num != MSG_BLOCK and (sb.num >> 4) << 12 >= FLASH_SIZE:
        raise UnsafeFlashError("flash write past end of chip")
    if not sb.checksum_ok:
        raise UnsafeFlashError(f"bad checksum in sub-block 0x{sb.num:04X}")
    return sb


def encode_flash(data: bytes, address: int, messages: tuple[str, str] | list = (),
                 device_id: int = 0) -> list[bytes]:
    """Encode data for a 4 KiB-aligned flash address into a list of 0x34 SysEx messages.
    messages: optional (start_text, end_text) for the LCD."""
    if address < BOOTLOADER_END:
        raise UnsafeFlashError("0x0000-0x3FFF is the bootloader; refusing")
    if address % 0x1000:
        raise ValueError("address must be 4 KiB aligned")
    data = bytes(data)
    if address == 0x4000:
        data = xor(KEY_FW_APP, data)
    data += b"\xFF" * (-len(data) % 0x1000)
    if address + len(data) > FLASH_SIZE:
        raise ValueError("data runs past end of flash")
    out = []
    msgs = list(messages) + ["", ""]
    if msgs[0]:
        out.append(lcd_message(msgs[0], device_id))
    for i in range(len(data) >> 12):
        blk = (address >> 12) + i
        enc = block_coder(blk, data[i << 12:(i + 1) << 12])
        for s in range(16):
            out.append(pack_subblock((blk << 4) | s, enc[s << 8:(s + 1) << 8], device_id))
    if msgs[1]:
        out.append(lcd_message(msgs[1], device_id))
    return out


@dataclass
class FirmwareInfo:
    blocks: dict[int, bytes]          # 4 KiB block index -> decoded (flash-content) bytes
    messages: list[tuple[int, str]]   # (sub-block position, text)
    subblock_count: int
    checksum_errors: int
    incomplete_blocks: list[int]
    other_messages: int

    @property
    def touches_bootloader(self) -> bool:
        return any(b < (BOOTLOADER_END >> 12) for b in self.blocks) or any(
            b < (BOOTLOADER_END >> 12) for b in self.incomplete_blocks)

    @property
    def ranges(self) -> list[tuple[int, int]]:
        r = []
        for b in sorted(self.blocks):
            a = b << 12
            if r and r[-1][1] == a:
                r[-1] = (r[-1][0], a + 0x1000)
            else:
                r.append((a, a + 0x1000))
        return r

    def summary(self) -> str:
        lines = [f"{self.subblock_count} flash sub-blocks, {len(self.blocks)} complete 4 KiB blocks, "
                 f"{self.checksum_errors} checksum errors"]
        for lo, hi in self.ranges:
            lines.append(f"  0x{lo:05X}-0x{hi - 1:05X}  {region_name(lo)}")
        if self.incomplete_blocks:
            lines.append("  incomplete blocks: " + ", ".join(f"0x{b << 12:05X}" for b in self.incomplete_blocks))
        if self.messages:
            lines.append("LCD messages: " + "; ".join(f'"{t}"' for _, t in self.messages))
        if self.touches_bootloader:
            lines.append("!! THIS FILE WRITES THE BOOTLOADER AREA. It will not be sent.")
        return "\n".join(lines)


def inspect_syx(raw: bytes) -> tuple[FirmwareInfo, list[bytes]]:
    """Decode a .syx file. Returns info plus the list of SysEx messages in file order."""
    sub: dict[int, bytes] = {}
    msgs, bad, other, allmsgs = [], 0, 0, []
    for m in iter_sysex(raw):
        allmsgs.append(m)
        sb = decode_flash_message(m)
        if sb is None:
            other += 1
            continue
        if sb.num == MSG_BLOCK:
            msgs.append((len(sub), sb.payload.split(b"\0")[0].decode("latin-1")))
            continue
        if not sb.checksum_ok:
            bad += 1
        sub[sb.num] = sb.payload
    blocks, incomplete = {}, []
    for blk in sorted({n >> 4 for n in sub}):
        parts = [sub.get((blk << 4) | s) for s in range(16)]
        if None in parts:
            incomplete.append(blk)
            continue
        blocks[blk] = block_coder(blk, b"".join(parts))
    return FirmwareInfo(blocks, msgs, len(sub), bad, incomplete, other), allmsgs


def stereo_bypass_from_lcd(rows: list[list[int]]) -> bool | None:
    """Read the two Stereo Link BYPASS ALL buttons from a 320×80 LCD capture.

    This layout was verified on firmware 2.5. Other screens or layouts are unknown.
    """
    def pixels(x: int, y: int, width: int, height: int) -> tuple[int, ...]:
        return tuple(int("".join(map(str, row[x:x + width])), 2) for row in rows[y:y + height])

    if len(rows) != 80 or any(len(row) != 320 for row in rows):
        return None
    # The screen title is BYP 1. Both right-side buttons say BYPASS ALL.
    if pixels(4, 4, 33, 7) != (0x180E7E603, 0x19E67E679, 0x19E73CE7C, 0x19E799E7C,
                                 0x180FC3E79, 0x19E7E7E03, 0x19E7E7E7F):
        return None
    label = (0x79178E3CF, 0x44A451410, 0x78479F38E, 0x444411041, 0x78441179E)
    all_label = (0x0E410000, 0x11410000, 0x1F410000, 0x11410000, 0x117DF000)
    for active in (False, True):
        mask = (1 << 35) - 1 if active else 0
        if all(pixels(282, y + dy, 35, 5) == tuple(line ^ mask for line in expected)
               for y in (6, 58) for dy, expected in ((0, label), (9, all_label))):
            return active
    return None


def bypass_status_from_lcd(rows: list[list[int]]) -> dict:
    """Report the Stereo Link relay and visible module states from one capture."""
    active = stereo_bypass_from_lcd(rows)
    modules = {}
    if active is False:
        # The 2.5 Stereo Link display draws a cross inside a bypassed module's box.
        # Read the top two diagonals and both borders, clear of the text and icons.
        for x, module in zip(range(48, 239, 38), BYPASS_MODULES):
            edge = tuple(int("".join(map(str, rows[y][x:x + 32])), 2) for y in (20, 21, 22, 51))
            if edge == (0xFFFFFFFF, 0x80000001, 0x80000001, 0xFFFFFFFF):
                modules[module] = False
            elif edge == (0xFFFFFFFF, 0xE0000007, 0xF000000F, 0xFFFFFFFF):
                modules[module] = True
    return {"active": active, "modules": modules}


# ---------------------------------------------------------------- LCD screenshot

SCREEN_BYTES_PER_ROW = 46   # 46 * 7 = 322 pixels, 320 used


def decode_screen(data: bytes) -> list[list[int]]:
    """0x36 payload -> 80 rows of 320 pixels (1 = dark pixel). Firmware 2.5 sends
    7 bytes short; missing pixels are left blank."""
    rows = []
    for y in range(LCD_H):
        row = []
        for xb in range(SCREEN_BYTES_PER_ROW):
            i = y * SCREEN_BYTES_PER_ROW + xb
            d = data[i] if i < len(data) else 0
            for bit in range(7):
                row.append((d >> (6 - bit)) & 1)
        rows.append(row[:LCD_W])
    return rows


def encode_screen(rows: list[list[int]]) -> bytes:
    out = bytearray()
    for y in range(LCD_H):
        row = list(rows[y]) + [0, 0]
        for xb in range(SCREEN_BYTES_PER_ROW):
            v = 0
            for bit in range(7):
                v = (v << 1) | (row[xb * 7 + bit] & 1)
            out.append(v)
    return bytes(out)


# ---------------------------------------------------------------- boot logo

def logo_from_rows(rows: list[list[int]]) -> bytes:
    """80x320 pixels (1 = drawn/dark) -> 3200-byte flash image. Confirmed on
    Adam's unit: set bit = drawn pixel, MSB = leftmost."""
    out = bytearray(LOGO_W * LOGO_H // 8)
    for y in range(LOGO_H):
        for x in range(LOGO_W):
            if rows[y][x]:
                out[y * 40 + x // 8] |= 0x80 >> (x % 8)
    return bytes(out)


def rows_from_logo(raw: bytes) -> list[list[int]]:
    return [[(raw[y * 40 + x // 8] >> (7 - x % 8)) & 1 for x in range(LOGO_W)] for y in range(LOGO_H)]


# ---------------------------------------------------------------- presets

@dataclass
class Preset:
    slot: int
    data: bytes        # the bytes after the length field, as the unit sent them (7-bit)
    length: int
    raw: bytes         # the complete 0x20 message

    @property
    def title(self) -> str:
        tail = self.data[self.length:] if self.length <= len(self.data) else b""
        return bytes(b for b in tail if 32 <= b < 127).decode("ascii").strip()

    @property
    def empty(self) -> bool:
        return self.length == 0


def parse_preset(p: SysEx) -> Preset:
    d = p.data
    slot = d[0] if d else 0
    length = from14(d[1], d[2]) if len(d) >= 3 else 0
    return Preset(slot, bytes(d[3:]), length, p.raw)


def preset_message(preset: Preset, slot: int, device_id: int = 0) -> bytes:
    """Re-target a preset dump to another slot (0 = edit buffer)."""
    p = parse(preset.raw)
    if p is None or p.command != CMD_WRITE_PRESET:
        raise ValueError("not a preset dump")
    return build(CMD_WRITE_PRESET, bytes([slot & 0x7F]) + p.data[1:], device_id)
