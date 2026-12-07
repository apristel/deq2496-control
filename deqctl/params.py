"""
Parameter map for SysEx 0x22 "write single value" (and NRPN), transcribed from
Behringer's "DEQ2496 MIDI SysEx Implementation" V1.4.

Each Param has a stable string key, used by the GUI, the state file and the
network API (so an Android client addresses parameters the same way).

Display formulas follow the official table. Where the table only gives the end
points of a list (bandwidths, ratios, log times) the labels are best estimates
and are marked with "~".
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable

MODULES = {
    0: "GEQ", 1: "PEQ", 2: "DEQ", 3: "WIDTH", 4: "DYN", 5: "I/O", 6: "FBD",
    7: "BYPASS", 8: "UTILITY", 9: "RTA", 11: "MEMORY", 12: "METER", 127: "MENU",
}

# group, label, module, page, optional meter source
DISPLAY_VIEWS = {
    "rta-spectrum": ("RTA", "Spectrum", 9, 1, None),
    "rta-rate-peak": ("RTA", "Rate and peak", 9, 2, None),
    "rta-full": ("RTA", "Full-screen spectrum", 9, 3, None),
    "meter-input": ("Meters", "Input peak / RMS", 12, 1, 0),
    "meter-output": ("Meters", "Output peak / RMS", 12, 1, 1),
    "meter-digital": ("Meters", "Digital / Aux peak / RMS", 12, 1, 2),
    "meter-spl": ("Meters", "SPL meter", 12, 2, None),
    "meter-vu": ("Meters", "VU meter", 12, 3, None),
}

BYPASS_MODULES = ("geq", "peq", "deq", "dyn", "width", "limit")

GEQ_BANDS = ["20", "25", "31.5", "40", "50", "63", "80", "100", "125", "160", "200", "250",
             "315", "400", "500", "630", "800", "1k", "1.25k", "1.6k", "2k", "2.5k", "3.15k",
             "4k", "5k", "6.3k", "8k", "10k", "12.5k", "16k", "20k"]


# ------------------------------------------------------------------ formatters

def fmt_db(v: float) -> str:
    return f"{v:+.1f} dB" if v else "0.0 dB"


def gain15(raw: int) -> str:          # 0..60 -> +15..-15 dB
    return fmt_db(15 - raw * 0.5)


def peq_gain(raw: int) -> str:        # 0..105 -> +15..-15 (0.5) then -16..-60 (1)
    return fmt_db(15 - raw * 0.5 if raw <= 60 else -15 - (raw - 60))


def freq600(raw: int) -> str:         # 1/60 octave from 20 Hz
    f = 20 * 2 ** (raw / 60)
    return f"{f / 1000:.2f} kHz" if f >= 1000 else f"{f:.1f} Hz"


def freq_rta(raw: int) -> str:        # 1/6 octave from 20 Hz
    f = 20 * 2 ** (raw / 6)
    return f"{f / 1000:.2f} kHz" if f >= 1000 else f"{f:.0f} Hz"


def neg_db(raw: int) -> str:
    return f"-{raw} dB" if raw else "0 dB"


def log_ms(lo: float, hi: float, steps: int):
    def f(raw: int) -> str:
        if raw == 0 and lo == 0:
            return "0 ms"
        a = max(lo, 0.1)
        v = a * (hi / a) ** (raw / steps)
        return f"~{v:.0f} ms" if v >= 10 else f"~{v:.1f} ms"
    return f


def linear(scale: float, offset: float, unit: str, digits: int = 1):
    return lambda raw: f"{raw * scale + offset:.{digits}f}{unit}"


BW25 = ["1/60", "1/30", "1/20", "1/15", "1/12", "1/10", "1/8", "1/6", "1/5", "1/4", "1/3",
        "1/2.5", "1/2", "2/3", "1", "1.33", "1.5", "2", "2.5", "3", "4", "5", "6", "8", "10"]
PEQ_BW = [f"~{b} oct" for b in BW25] + ["Low shelf 6", "Low shelf 12", "High shelf 6",
                                         "High shelf 12", "Low cut", "High cut"]
DEQ_BW = [f"~{b} oct" for b in ["1/60", "1/30", "1/20", "1/15", "1/12", "1/10", "1/8", "1/6",
                                 "1/5", "1/4", "1/3", "1/2", "2/3", "1", "1.5", "2", "3", "4", "6", "10"]]
DYN_RATIO = ["1:1.1", "1:1.2", "1:1.3", "1:1.5", "1:1.7", "1:2", "1:2.5", "1:3", "1:3.5", "1:4",
             "1:5", "1:6", "1:8", "1:10", "1:20", "1:100"]
DEQ_RATIO = ["1:2", "1:2.5", "1:3", "1:3.5", "1:4", "1:5", "1:6", "1:8", "1:10", "1:20", "1:100"]
OFF_ON = ["Off", "On"]


# ------------------------------------------------------------------ model

@dataclass
class Param:
    key: str
    module: int
    offset: int
    label: str
    lo: int
    hi: int
    length: int = 1
    choices: list[str] | None = None
    fmt: Callable[[int], str] | None = None
    group: str = ""
    channel: str = ""          # "L", "R" or ""
    index: int | None = None   # band / filter number (0-based)
    default: int | None = None
    danger: str = ""           # non-empty: GUI must confirm (could cut off MIDI control)
    extra: dict = field(default_factory=dict)

    def display(self, raw: int | None) -> str:
        if raw is None:
            return "?"
        if self.choices:
            i = raw - self.lo
            return self.choices[i] if 0 <= i < len(self.choices) else str(raw)
        if self.fmt:
            return self.fmt(raw)
        return str(raw)

    def clamp(self, raw: int) -> int:
        return max(self.lo, min(self.hi, int(raw)))

    def to_json(self) -> dict:
        return {
            "key": self.key, "module": self.module, "module_name": MODULES.get(self.module, ""),
            "offset": self.offset, "label": self.label, "min": self.lo, "max": self.hi,
            "length": self.length, "choices": self.choices, "group": self.group,
            "channel": self.channel, "index": self.index, "default": self.default,
            "danger": self.danger,
        }


PARAMS: dict[str, Param] = {}
BY_ADDRESS: dict[tuple[int, int], Param] = {}


def _add(p: Param):
    if p.default is None:
        p.default = p.lo
    if p.key.endswith(".page") and not p.choices:
        p.choices = [f"Page {i}" for i in range(p.lo, p.hi + 1)]
    PARAMS[p.key] = p
    BY_ADDRESS[(p.module, p.offset)] = p
    # 2-byte values occupy two offsets; map the second one too for NRPN decoding
    return p


def _lr(module, key, label, off_l, off_r, lo, hi, step=1, n=1, **kw):
    """Add a left/right pair (or n of them with `step` stride)."""
    for i in range(n):
        for ch, base in (("L", off_l), ("R", off_r)):
            idx = i if n > 1 else None
            k = f"{key}.{i + 1}.{ch}" if n > 1 else f"{key}.{ch}"
            lab = f"{label} {i + 1}" if n > 1 else label
            _add(Param(k, module, base + i * step, lab, lo, hi, channel=ch, index=idx, **kw))


def _build():
    # ---------------- GEQ (module 0)
    _add(Param("geq.mode", 0, 1, "GEQ mode", 0, 1, choices=["Uncorrected", "True response"], group="GEQ"))
    _add(Param("geq.freq", 0, 2, "Selected band", 0, 30, choices=[f"{b} Hz" for b in GEQ_BANDS], group="GEQ"))
    for i, b in enumerate(GEQ_BANDS):
        _add(Param(f"geq.gain.{i + 1}.L", 0, 3 + i, f"{b} Hz", 0, 60, fmt=gain15, group="GEQ L",
                   channel="L", index=i, default=30))
        _add(Param(f"geq.gain.{i + 1}.R", 0, 34 + i, f"{b} Hz", 0, 60, fmt=gain15, group="GEQ R",
                   channel="R", index=i, default=30))
    _add(Param("geq.offset.L", 0, 65, "Gain offset L", 0, 60, fmt=gain15, group="GEQ", channel="L", default=30))
    _add(Param("geq.offset.R", 0, 66, "Gain offset R", 0, 60, fmt=gain15, group="GEQ", channel="R", default=30))

    # ---------------- PEQ (module 1)
    g = "PEQ"
    _add(Param("peq.page", 1, 0, "Page on unit", 1, 2, group=g))
    _add(Param("peq.select", 1, 2, "Selected filter", 0, 19,
               choices=[f"L{i}" for i in range(1, 11)] + [f"R{i}" for i in range(1, 11)], group=g))
    _lr(1, "peq.bw", "Bandwidth", 3, 13, 0, 30, n=10, choices=PEQ_BW, group=g, default=14)
    _lr(1, "peq.freq", "Frequency", 23, 43, 0, 600, step=2, n=10, length=2, fmt=freq600, group=g, default=300)
    _lr(1, "peq.gain", "Gain", 63, 73, 0, 105, n=10, fmt=peq_gain, group=g, default=30)
    _lr(1, "peq.mode", "Mode", 83, 93, 0, 4, n=10, choices=["Off", "Param", "Auto", "Single", "Lock"], group=g)

    # ---------------- DEQ (module 2)
    g = "DEQ"
    _add(Param("deq.page", 2, 0, "Page on unit", 1, 3, group=g))
    _add(Param("deq.select", 2, 2, "Selected band", 0, 5,
               choices=["L1", "L2", "L3", "R1", "R2", "R3"], group=g))
    _lr(2, "deq.mgain", "Make-up gain", 3, 6, 0, 60, n=3, fmt=gain15, group=g, default=30)
    _lr(2, "deq.thresh", "Threshold", 9, 12, 0, 60, n=3, fmt=neg_db, group=g)
    _lr(2, "deq.ratio", "Ratio", 15, 18, 0, 10, n=3, choices=DEQ_RATIO, group=g)
    _lr(2, "deq.attack", "Attack", 21, 27, 0, 200, step=2, n=3, length=2, fmt=log_ms(0, 200, 200), group=g)
    _lr(2, "deq.release", "Release", 33, 39, 0, 255, step=2, n=3, length=2, fmt=log_ms(20, 4000, 255), group=g)
    _lr(2, "deq.filter", "Filter type", 45, 48, 0, 4, n=3, choices=["Low shelf 6", "Low shelf 12", "High shelf 6",
                                                                     "High shelf 12", "Band pass"], group=g)
    _lr(2, "deq.freq", "Frequency", 51, 57, 0, 600, step=2, n=3, length=2, fmt=freq600, group=g, default=300)
    _lr(2, "deq.bw", "Bandwidth", 63, 66, 0, 19, n=3, choices=DEQ_BW, group=g)
    _add(Param("deq.send_levels", 2, 127, "Send DEQ levels over MIDI", 0, 1, choices=OFF_ON, group=g))

    # ---------------- WIDTH (module 3)
    g = "WIDTH"
    _add(Param("width.page", 3, 0, "Page on unit", 1, 2, group=g))
    _add(Param("width.asym", 3, 2, "Asymmetry", 0, 180, length=2, fmt=lambda r: f"{r - 90:+d}°", group=g, default=90))
    _add(Param("width.width", 3, 4, "Stereo width", 0, 30, fmt=linear(0.1, 0, ""), group=g, default=10))
    _add(Param("width.rotation", 3, 5, "Rotation", 0, 90, fmt=lambda r: f"{r - 45:+d}°", group=g, default=45))
    _add(Param("width.basstrim", 3, 6, "Bass trim", 24, 36, fmt=lambda r: fmt_db((r - 30) * 0.5), group=g, default=30))
    _add(Param("width.freq", 3, 7, "Shuffle frequency", 0, 105, fmt=lambda r: f"{350 + r * 10} Hz", group=g))
    _add(Param("width.shuffle", 3, 8, "Shuffle", 10, 30, fmt=linear(0.1, 0, ""), group=g, default=10))

    # ---------------- DYN (module 4)
    g = "DYN"
    _add(Param("dyn.page", 4, 0, "Page on unit", 1, 3, group=g))
    _add(Param("dyn.channel", 4, 2, "Selected channel", 0, 1, choices=["Left", "Right"], group=g))
    _lr(4, "dyn.mode", "Mode", 3, 4, 0, 1, choices=["Expander", "Compressor"], group=g, default=1)
    _lr(4, "dyn.mgain", "Make-up gain", 5, 6, 0, 60, fmt=lambda r: fmt_db(-15 + r * 0.5), group=g, default=30)
    _lr(4, "dyn.thresh", "Threshold", 7, 8, 0, 60, fmt=neg_db, group=g)
    _lr(4, "dyn.ratio", "Ratio", 9, 10, 0, 15, choices=DYN_RATIO, group=g)
    _lr(4, "dyn.attack", "Attack", 11, 13, 0, 200, length=2, fmt=log_ms(0, 200, 200), group=g)
    _lr(4, "dyn.release", "Release", 15, 17, 0, 255, length=2, fmt=log_ms(20, 4000, 255), group=g)
    _lr(4, "dyn.knee", "Knee (comp)", 19, 20, 0, 30, fmt=lambda r: f"{r} dB", group=g)
    _lr(4, "dyn.lim_hold", "Limiter hold", 21, 23, 0, 200, length=2, fmt=log_ms(0, 1000, 200), group=g)
    _lr(4, "dyn.lim_thresh", "Limiter threshold", 25, 27, 0, 240, length=2,
        fmt=lambda r: f"{-r / 10:.1f} dB", group=g)
    _lr(4, "dyn.lim_release", "Limiter release", 29, 31, 0, 255, length=2, fmt=log_ms(20, 4000, 255), group=g)
    _add(Param("dyn.send_levels", 4, 127, "Send DYN levels over MIDI", 0, 1, choices=OFF_ON, group=g))

    # ---------------- I/O (module 5)
    g = "I/O"
    _add(Param("io.page", 5, 0, "Page on unit", 1, 4, group=g))
    _add(Param("io.input", 5, 1, "Input", 0, 3, choices=["Main in (analog)", "Digital in (optical)",
                                                       "Aux in", "Digital in (XLR)"], group=g,
               extra={"note": "middle labels estimated"}))
    _add(Param("io.aux_out", 5, 2, "Aux / digital out source", 0, 3,
               choices=["Input", "Behind GEQ", "Behind DYN", "Behind width"], group=g,
               extra={"note": "middle labels estimated"}))
    _add(Param("io.rta_input", 5, 3, "RTA input", 0, 3, choices=["Input", "Output", "Aux in", "RTA/mic"], group=g,
               extra={"note": "middle labels estimated"}))
    _add(Param("io.clock", 5, 4, "Clock / sample rate", 0, 6,
               choices=["44.1 kHz", "48 kHz", "88.2 kHz", "96 kHz", "Digital in", "Aux in", "Opt in"], group=g,
               extra={"note": "middle labels estimated"}))
    _add(Param("io.gain_offset", 5, 5, "EQ gain offset", 0, 60, fmt=gain15, group=g, default=30))
    _add(Param("io.dig_protocol", 5, 6, "Digital protocol", 0, 1, choices=["S/PDIF", "AES3"], group=g))
    _add(Param("io.noiseshaper", 5, 7, "Noise shaper", 0, 1, choices=OFF_ON, group=g))
    _add(Param("io.dither", 5, 8, "Dither", 0, 3, choices=["Off", "24 bit", "20 bit", "16 bit"], group=g))
    _add(Param("io.delay_path", 5, 9, "Delay path", 0, 1, choices=["Main", "Aux"], group=g))
    _add(Param("io.delay_unit", 5, 10, "Delay unit", 0, 2, choices=["ms", "feet", "metres"], group=g))
    _lr(5, "io.delay", "Delay", 11, 13, 0, 15000, length=2, fmt=lambda r: f"{r * 0.02:.2f} ms", group=g)
    _add(Param("io.temperature", 5, 15, "Temperature", 0, 400, length=2,
               fmt=lambda r: f"{r / 10:.1f} °C", group=g, default=200))
    _add(Param("io.noise_gain", 5, 17, "Noise generator", 0, 60, fmt=lambda r: f"{r - 60} dB", group=g))
    _add(Param("io.send_samplerate", 5, 127, "Send sample rate over MIDI", 0, 1, choices=OFF_ON, group=g))

    # ---------------- FBD (module 6)
    g = "FBD"
    _add(Param("fbd.page", 6, 0, "Page on unit", 1, 3, group=g))
    _add(Param("fbd.select", 6, 1, "Selected filter", 0, 19,
               choices=[f"L{i}" for i in range(1, 11)] + [f"R{i}" for i in range(1, 11)], group=g))
    _add(Param("fbd.depth", 6, 2, "Max depth", 63, 105, fmt=lambda r: f"{-(r - 45)} dB", group=g, default=63))
    _add(Param("fbd.sens", 6, 3, "Sensitivity", 30, 90, fmt=lambda r: f"-{r / 10:.1f} dB", group=g, default=30))
    _add(Param("fbd.thresh", 6, 4, "Threshold", 30, 85, fmt=lambda r: f"step {r - 30}", group=g, default=30))
    _lr(6, "fbd.active", "Active", 5, 6, 0, 1, choices=OFF_ON, group=g)

    # ---------------- BYPASS (module 7)
    g = "BYPASS"
    bypass_mods = [module.upper() for module in BYPASS_MODULES]
    _add(Param("byp.select", 7, 0, "Selected module", 0, 5, choices=bypass_mods, group=g))
    for i, m in enumerate(bypass_mods):
        _add(Param(f"byp.{m.lower()}.L", 7, 1 + i, f"Bypass {m} L", 0, 1, choices=OFF_ON, group=g, channel="L", index=i))
        _add(Param(f"byp.{m.lower()}.R", 7, 7 + i, f"Bypass {m} R", 0, 1, choices=OFF_ON, group=g, channel="R", index=i))
    _lr(7, "byp.relay", "Hardware bypass relay", 17, 18, 0, 1, choices=OFF_ON, group=g)

    # ---------------- UTILITY (module 8)
    g = "UTILITY"
    cut = "This can stop the unit listening to this app."
    _add(Param("util.page", 8, 0, "Page on unit", 1, 2, group=g))
    _add(Param("util.contrast", 8, 1, "LCD contrast", 0, 15, group=g, default=8))
    _add(Param("util.msgbox", 8, 2, "Show message boxes", 0, 1, choices=OFF_ON, group=g, default=1))
    _add(Param("util.midi", 8, 3, "MIDI", 0, 1, choices=OFF_ON, group=g, default=1, danger=cut))
    _add(Param("util.midi_ch", 8, 4, "MIDI channel", 0, 15, choices=[str(i) for i in range(1, 17)], group=g,
               danger="Changes the device ID; the app switches to the new ID."))
    _add(Param("util.tx_cc", 8, 5, "Send control change", 0, 1, choices=OFF_ON, group=g))
    _add(Param("util.tx_pc", 8, 6, "Send program change", 0, 1, choices=OFF_ON, group=g))
    _add(Param("util.tx_sysex", 8, 7, "Send SysEx", 0, 1, choices=OFF_ON, group=g, default=1))
    _add(Param("util.rx_cc", 8, 8, "Receive control change", 0, 1, choices=OFF_ON, group=g, default=1))
    _add(Param("util.rx_pc", 8, 9, "Receive program change", 0, 1, choices=OFF_ON, group=g, default=1))
    _add(Param("util.rx_sysex", 8, 10, "Receive SysEx", 0, 1, choices=OFF_ON, group=g, default=1, danger=cut))
    _add(Param("util.cc_mode", 8, 11, "Control change mode", 0, 1, choices=["Direct", "NRPN"], group=g))

    # ---------------- RTA (module 9)
    g = "RTA"
    _add(Param("rta.page", 9, 0, "Page on unit", 1, 3, group=g))
    _add(Param("rta.channel", 9, 1, "RTA channel", 0, 2, choices=["Left", "Right", "Left+Right"], group=g))
    _add(Param("rta.upper", 9, 2, "Upper level", 0, 12, fmt=lambda r: neg_db(r * 5), group=g))
    _add(Param("rta.upper_mic", 9, 3, "Upper level (RTA/mic)", 0, 12, fmt=lambda r: neg_db(r * 5), group=g))
    _add(Param("rta.range", 9, 4, "Range", 0, 3, choices=["15 dB", "30 dB", "60 dB", "90 dB"], group=g))
    _add(Param("rta.freq", 9, 5, "Cursor frequency", 0, 60, fmt=freq_rta, group=g))
    _add(Param("rta.noisecorr", 9, 6, "Noise correction", 0, 1, choices=OFF_ON, group=g))
    _add(Param("rta.sens", 9, 7, "Input sensitivity", 0, 1, choices=["Line", "Mic"], group=g))
    _add(Param("rta.autolevel", 9, 8, "Auto level", 0, 1, choices=OFF_ON, group=g))
    _add(Param("rta.rate", 9, 9, "Rate", 0, 3, choices=["Fast", "Mid", "Slow", "Average"], group=g))
    _add(Param("rta.peak", 9, 10, "Peak", 0, 4, choices=["Off", "Fast", "Mid", "Slow", "Hold"], group=g))
    _add(Param("rta.line_sens", 9, 11, "Line sensitivity", 0, 72, fmt=lambda r: f"{-14 + r * 0.5:+.1f} dBu", group=g))
    _add(Param("rta.mic_sens", 9, 12, "Mic sensitivity", 0, 72, fmt=lambda r: f"{-42 + r * 0.5:+.1f} dBV/Pa", group=g))
    _add(Param("rta.phantom", 9, 13, "RTA mic phantom power", 0, 1, choices=OFF_ON, group=g))
    _add(Param("rta.send_values", 9, 127, "Send RTA values over MIDI", 0, 1, choices=OFF_ON, group=g))

    # ---------------- MEMORY (module 11)
    g = "MEMORY"
    _add(Param("mem.page", 11, 0, "Page on unit", 1, 2, group=g))
    _add(Param("mem.source", 11, 1, "Source for new channel mode", 0, 2, choices=["Left", "Right", "Stereo"], group=g))
    _add(Param("mem.preset", 11, 2, "Preset number", 0, 64,
               choices=["Initial data"] + [str(i) for i in range(1, 65)], group=g))
    _add(Param("mem.module", 11, 3, "Module", 0, 5, choices=["GEQ", "PEQ", "DEQ", "WIDTH", "DYN", "I/O"], group=g))
    _add(Param("mem.compare_module", 11, 4, "Compare module", 0, 1, choices=OFF_ON, group=g))
    _add(Param("mem.compare_all", 11, 5, "Compare all", 0, 1, choices=OFF_ON, group=g))
    _add(Param("mem.geq_recall", 11, 6, "GEQ recall mode", 0, 2, choices=["Copy", "Add", "Subtract"], group=g))

    # ---------------- METER (module 12)
    g = "METER"
    _add(Param("meter.page", 12, 0, "Page on unit", 1, 3, choices=["Peak/RMS", "SPL", "VU meter"], group=g))
    _add(Param("meter.source", 12, 1, "Source", 0, 2, choices=["Input", "Output", "Digital out"], group=g))
    _add(Param("meter.spl_weight", 12, 2, "SPL weighting", 0, 2, choices=["Off", "dB(A)", "dB(C)"], group=g))
    _add(Param("meter.send_values", 12, 127, "Send meter values over MIDI", 0, 1, choices=OFF_ON, group=g))

    # ---------------- MENU (127)
    menus = [MODULES.get(i, "(10)") for i in range(13)]
    _add(Param("menu.select", 127, 0, "Show menu on unit", 0, 12, choices=menus, group="MENU"))


_build()


def params_in(prefix: str) -> list[Param]:
    return [p for p in PARAMS.values() if p.key.startswith(prefix)]


def schema() -> list[dict]:
    return [p.to_json() for p in PARAMS.values()]
