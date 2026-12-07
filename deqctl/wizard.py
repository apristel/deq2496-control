"""
Setup wizard: asks plain-language questions about how the DEQ2496 will be used
and turns the answers into a list of parameter changes (a "plan") that the user
reviews before anything is sent. Shared by the desktop app and the web UI.

Each question is JSON-friendly so a web or Android client can render it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .params import DYN_RATIO, PARAMS

# ------------------------------------------------------------------ questions

PURPOSES = [
    ("hifi", "Home listening (hi-fi, music room)",
     "Even out how your room colours the sound, protect your speakers, keep it natural."),
    ("sub", "Home theatre / adding a subwoofer",
     "Tame room boom, line up speakers at different distances."),
    ("live", "Live sound / PA with microphones",
     "Stop feedback howls, cut stage rumble, keep levels safe."),
    ("studio", "Studio monitors / mixing",
     "Flat, honest sound and a safety limiter. Nothing that colours your mixes."),
    ("voice", "Voice: podcast, streaming, broadcast",
     "Clear, even, punchy voice: rumble cut, presence, gentle compression."),
    ("ham", "Ham radio transmit audio (SSB / eSSB)",
     "Shape mic audio to the transmit bandwidth, add punch and keep peaks under control."),
    ("measure", "Measuring only (RTA / level meter)",
     "Use it as a real-time analyser and meter. Audio stays untouched."),
]

QUESTIONS = [
    {"id": "purpose", "text": "What will you mainly use the DEQ2496 for?", "kind": "choice",
     "choices": [{"value": v, "label": l, "help": h} for v, l, h in PURPOSES]},
    {"id": "input", "text": "How is the sound coming in?", "kind": "choice",
     "help": "Look at which sockets on the back of the unit are plugged in.",
     "choices": [{"value": "analog", "label": "Analog (XLR / jack cables)"},
                 {"value": "optical", "label": "Digital optical (TOSLINK)"},
                 {"value": "aes", "label": "Digital XLR (AES/EBU or S/PDIF)"},
                 {"value": "keep", "label": "Not sure / leave as it is"}]},
    {"id": "start_flat", "text": "Start from a clean slate?", "kind": "bool", "default": True,
     "help": "Sets all 31 graphic EQ sliders to 0 and switches off any parametric EQ filters first, so "
             "old settings don't stack up with the new ones.",
     "show_if": {"purpose": ["hifi", "sub", "live", "studio", "voice", "ham"]}},
    {"id": "tone", "text": "How would you like it to sound?", "kind": "choice",
     "show_if": {"purpose": ["hifi", "sub"]},
     "choices": [{"value": "neutral", "label": "Neutral (no change)"},
                 {"value": "warm", "label": "A little warmer (more bass, softer treble)"},
                 {"value": "bright", "label": "A little brighter (more detail and air)"},
                 {"value": "loudness", "label": "Fuller at low volume (late-night listening)"}]},
    {"id": "rumble", "text": "Cut very deep rumble you can't really hear (below 25-30 Hz)?", "kind": "bool",
     "default": True, "show_if": {"purpose": ["hifi", "sub", "studio"]},
     "help": "Saves amplifier power and keeps woofers from flapping on records or wind noise."},
    {"id": "voice_type", "text": "Whose voice is it mostly?", "kind": "choice",
     "show_if": {"purpose": ["voice", "ham"]},
     "choices": [{"value": "low", "label": "Deeper voice"}, {"value": "high", "label": "Higher voice"}]},
    {"id": "ssb", "text": "Which transmit bandwidth?", "kind": "choice", "show_if": {"purpose": ["ham"]},
     "choices": [{"value": "ssb", "label": "Standard SSB (about 100 Hz - 2.9 kHz)"},
                 {"value": "essb", "label": "Wide eSSB (about 50 Hz - 4 kHz)"}]},
    {"id": "compress", "text": "How much should loud and quiet parts be evened out?", "kind": "choice",
     "show_if": {"purpose": ["hifi", "sub", "live", "voice", "ham"]},
     "choices": [{"value": "none", "label": "Not at all"},
                 {"value": "light", "label": "A little (barely noticeable)"},
                 {"value": "medium", "label": "Noticeably (easier background listening, clearer voice)"},
                 {"value": "heavy", "label": "A lot (broadcast-style punch)"}]},
    {"id": "limiter", "text": "Add a safety limiter to protect speakers and amps from sudden peaks?",
     "kind": "bool", "default": True, "show_if": {"purpose": ["hifi", "sub", "live", "studio", "voice", "ham"]}},
    {"id": "feedback", "text": "Turn on the automatic feedback destroyer (stops microphone howling)?",
     "kind": "bool", "default": True, "show_if": {"purpose": ["live"]}},
    {"id": "distance", "text": "Are the left and right speakers different distances from where you sit?",
     "kind": "distance", "show_if": {"purpose": ["hifi", "sub", "studio"]},
     "help": "Measure from your ears to each speaker. Leave both the same if they're equal. "
             "The nearer speaker gets delayed so both arrive together."},
    {"id": "mic", "text": "Do you have a measurement microphone plugged into the RTA input?", "kind": "choice",
     "choices": [{"value": "no", "label": "No"},
                 {"value": "phantom", "label": "Yes, it needs phantom power (most measurement mics, e.g. ECM8000)"},
                 {"value": "nophantom", "label": "Yes, it does not need phantom power"}]},
]


def visible_questions(answers: dict) -> list[dict]:
    out = []
    for q in QUESTIONS:
        cond = q.get("show_if")
        if cond and not all(answers.get(k) in v for k, v in cond.items()):
            continue
        out.append(q)
    return out


# ------------------------------------------------------------------ value helpers (dB/Hz -> raw)

def r_freq(hz: float) -> int:
    return max(0, min(600, round(60 * math.log2(hz / 20))))


def r_peq_gain(db: float) -> int:
    return round((15 - db) / 0.5) if db >= -15 else min(105, round(60 + (-15 - db)))


def r_gain15(db: float) -> int:
    return max(0, min(60, round((15 - db) / 0.5)))


def r_mgain(db: float) -> int:
    return max(0, min(60, round((db + 15) / 0.5)))


def r_attack(ms: float) -> int:
    return max(0, min(200, round(200 * math.log(max(ms, 0.1) / 0.1) / math.log(2000))))


def r_release(ms: float) -> int:
    return max(0, min(255, round(255 * math.log(max(ms, 20) / 20) / math.log(200))))


PEQ_BW = {"1/10": 5, "1/6": 7, "1/3": 10, "1/2": 12, "2/3": 13, "1": 14, "1.5": 16, "2": 17}
PEQ_LS12, PEQ_HS12, PEQ_LC, PEQ_HC = 26, 28, 29, 30
PEQ_LS6, PEQ_HS6 = 25, 27


@dataclass
class Step:
    key: str
    value: int
    why: str

    @property
    def label(self) -> str:
        p = PARAMS[self.key]
        ch = {"L": " (left)", "R": " (right)"}.get(p.channel, "")
        grp = p.group.split()[0] if p.group else ""
        return f"{grp} · {p.label}{ch}"

    def to_json(self):
        p = PARAMS[self.key]
        return {"key": self.key, "value": self.value, "display": p.display(self.value),
                "label": self.label, "why": self.why}


@dataclass
class Plan:
    title: str
    summary: str
    steps: list[Step] = field(default_factory=list)
    manual: list[str] = field(default_factory=list)   # things the user does on the unit itself

    def to_json(self):
        return {"title": self.title, "summary": self.summary,
                "steps": [s.to_json() for s in self.steps], "manual": self.manual}


class _Builder:
    def __init__(self):
        self.steps: dict[str, Step] = {}
        self.manual: list[str] = []
        self.peq_next = {"L": 1, "R": 1}

    def set(self, key, value, why):
        self.steps[key] = Step(key, PARAMS[key].clamp(value), why)

    def both(self, base, value, why):
        for ch in ("L", "R"):
            self.set(f"{base}.{ch}", value, why)

    def peq(self, hz, db, bw, why):
        """Add one parametric filter on both channels (next free slot)."""
        for ch in ("L", "R"):
            n = self.peq_next[ch]
            if n > 10:
                return
            self.set(f"peq.mode.{n}.{ch}", 1, why)
            self.set(f"peq.freq.{n}.{ch}", r_freq(hz), why)
            self.set(f"peq.gain.{n}.{ch}", r_peq_gain(db), why)
            self.set(f"peq.bw.{n}.{ch}", bw, why)
            self.peq_next[ch] = n + 1

    def bypass(self, mod, on, why):
        self.both(f"byp.{mod}", 1 if on else 0, why)


def build_plan(a: dict) -> Plan:
    purpose = a.get("purpose", "hifi")
    b = _Builder()
    title = dict((v, l) for v, l, _ in PURPOSES).get(purpose, purpose)

    # ---- input
    inp = a.get("input", "keep")
    if inp != "keep":
        b.set("io.input", {"analog": 0, "optical": 1, "aes": 3}[inp], "Where your sound comes in")
        if inp != "analog":
            b.manual.append("Digital input: on the unit, press I/O and check the CLOCK setting follows the "
                            "digital input, so the sound doesn't click or drop out.")

    # ---- clean slate
    if a.get("start_flat", True) and purpose != "measure":
        for i in range(1, 32):
            b.both(f"geq.gain.{i}", 30, "Clean slate: graphic EQ flat")
        for n in range(1, 11):
            b.both(f"peq.mode.{n}", 0, "Clean slate: parametric filters off")

    # ---- purpose specifics
    comp = a.get("compress", "none")
    if purpose in ("hifi", "sub", "studio"):
        if a.get("rumble", True):
            b.peq(25 if purpose != "studio" else 20, 0, PEQ_LC, "Cut sub-audible rumble")
        tone = a.get("tone", "neutral")
        if tone == "warm":
            b.peq(120, 2.0, PEQ_LS12, "Warmer: gentle bass lift")
            b.peq(8000, -1.5, PEQ_HS6, "Warmer: slightly softer treble")
        elif tone == "bright":
            b.peq(10000, 2.0, PEQ_HS6, "Brighter: a little more air and detail")
        elif tone == "loudness":
            b.peq(80, 4.0, PEQ_LS12, "Fuller at low volume: bass lift")
            b.peq(12000, 2.0, PEQ_HS6, "Fuller at low volume: treble lift")
        b.bypass("peq", False, "Parametric EQ active")
        b.bypass("geq", False, "Graphic EQ active")
        if purpose == "sub":
            b.manual.append("Subwoofer: room boom is usually one or two bass notes. Use the RTA with a measurement "
                            "mic to find the tallest bar below 150 Hz, then cut it with a narrow PEQ filter "
                            "(PEQ page: frequency of the peak, about -6 dB, bandwidth 1/6 oct).")
        if purpose == "studio":
            comp = "none"

    elif purpose == "live":
        b.peq(80, 0, PEQ_LC, "Cut stage rumble and handling noise below 80 Hz")
        b.bypass("peq", False, "Parametric EQ active")
        if a.get("feedback", True):
            b.both("fbd.active", 1, "Feedback destroyer on")
            b.set("fbd.depth", 81, "Cuts up to -36 dB on a howling note")
            b.manual.append("Feedback destroyer: the filters it sets appear on the PEQ page as AUTO / SNGL. "
                            "For best results, raise the mic gain slowly during soundcheck until it rings, "
                            "and let the FBD catch each ring.")

    elif purpose in ("voice", "ham"):
        low = a.get("voice_type", "low") == "low"
        if purpose == "ham":
            essb = a.get("ssb", "ssb") == "essb"
            b.peq(50 if essb else 100, 0, PEQ_LC, "Remove sound below the transmit bandwidth")
            b.peq(4000 if essb else 2900, 0, PEQ_HC, "Remove sound above the transmit bandwidth")
            b.peq(2200 if essb else 1800, 3.0, PEQ_BW["1"], "Presence: helps the voice cut through")
            b.peq(300 if low else 400, -2.0, PEQ_BW["1"], "Less muddiness")
            b.manual.append("Set your radio's mic gain and ALC so the DEQ2496's limiter, not the radio, "
                            "does the peak control. Check on the radio that ALC barely moves.")
        else:
            b.peq(80 if low else 100, 0, PEQ_LC, "Cut rumble, desk thumps and plosive pops")
            b.peq(250 if low else 350, -2.0, PEQ_BW["1"], "Less boxiness / muddiness")
            b.peq(3500, 2.5, PEQ_BW["1"], "Presence: clearer, more understandable voice")
            b.peq(7000, -2.0, PEQ_BW["1/3"], "Soften harsh 's' sounds")
        b.bypass("peq", False, "Parametric EQ active")
        if comp == "none":
            comp = "medium"

    elif purpose == "measure":
        b.set("menu.select", 9, "Show the analyser on the unit")
        b.set("rta.channel", 2, "Analyse left + right")
        b.set("rta.rate", 1, "Medium speed: steady but responsive")
        b.set("rta.peak", 2, "Show peaks for a moment")

    # ---- dynamics
    if purpose != "measure":
        if comp != "none":
            thr, ratio, mk = {"light": (20, "1:1.5", 1.5), "medium": (24, "1:2.5", 3.0),
                              "heavy": (28, "1:4", 5.0)}[comp]
            b.both("dyn.mode", 1, "Compressor")
            b.both("dyn.thresh", thr, f"Compressor starts working at -{thr} dB")
            b.both("dyn.ratio", DYN_RATIO.index(ratio), f"Strength {ratio}")
            b.both("dyn.attack", r_attack(10 if purpose in ("voice", "ham") else 30), "How fast it reacts")
            b.both("dyn.release", r_release(200 if purpose in ("voice", "ham") else 400), "How fast it lets go")
            b.both("dyn.knee", 10, "Smooth, gentle onset")
            b.both("dyn.mgain", r_mgain(mk), "Bring the level back up after compressing")
            b.bypass("dyn", False, "Dynamics active")
        if a.get("limiter", True):
            b.both("dyn.lim_thresh", 10 if purpose in ("live", "voice", "ham") else 5,
                   "Safety ceiling just below full scale")
            b.both("dyn.lim_hold", r_attack(5), "Short hold")
            b.both("dyn.lim_release", r_release(150), "Quick, smooth recovery")
            b.bypass("limit", False, "Limiter active")
            b.bypass("dyn", False, "Dynamics active")

    # ---- speaker distance
    d = a.get("distance") or {}
    try:
        dl, dr = float(d.get("left", 0)), float(d.get("right", 0))
        unit = d.get("unit", "ft")
    except (TypeError, ValueError):
        dl = dr = 0
        unit = "ft"
    if dl > 0 and dr > 0 and abs(dl - dr) > 0.05:
        speed = 1125.0 if unit == "ft" else 343.0       # per second
        ms = abs(dl - dr) / speed * 1000
        near = "L" if dl < dr else "R"
        far = "R" if near == "L" else "L"
        b.set("io.delay_path", 0, "Delay the main outputs")
        b.set("io.delay_unit", 0, "Show delay in milliseconds")
        b.set(f"io.delay.{near}", round(ms / 0.02), f"Nearer speaker waits {ms:.2f} ms so both arrive together")
        b.set(f"io.delay.{far}", 0, "Farther speaker: no delay")

    # ---- measurement mic
    mic = a.get("mic", "no")
    if mic != "no":
        b.set("rta.phantom", 1 if mic == "phantom" else 0, "Power for the measurement mic")
        b.set("rta.sens", 1, "Mic level input")
        b.set("io.rta_input", 3, "Analyser listens to the RTA mic")
        if purpose in ("hifi", "sub", "studio"):
            b.manual.append("Room correction (AUTO EQ): put the mic where you sit, at ear height. On the unit "
                            "press RTA, go to the AUTO EQ page and start it. It plays pink noise and adjusts "
                            "the 31-band graphic EQ to flatten your room. Start with the volume low!")

    summary = {
        "hifi": "Natural, protected sound for music listening.",
        "sub": "Controlled bass and properly timed speakers.",
        "live": "Feedback control, rumble cut and a safety limiter for microphones on a PA.",
        "studio": "Flat and honest: only rumble cut and a safety limiter.",
        "voice": "A clear, even, broadcast-style voice chain.",
        "ham": "Transmit audio shaped to the SSB bandwidth with punch and peak control.",
        "measure": "Analyser and meters set up; audio processing unchanged.",
    }.get(purpose, "")
    b.manual.append("When you're happy, save it as a preset so you can always get back to it: on the unit press "
                    "MEMORY, choose a free slot and STORE.")
    return Plan(title, summary, list(b.steps.values()), b.manual)


def summarize(steps: list[Step]) -> list[dict]:
    """Rows for display: bulk 'clean slate' changes are folded into one line each."""
    rows, flat, off = [], 0, 0
    by_key = {s.key: s for s in steps}
    for s in steps:
        if s.key.endswith(".R"):
            twin = by_key.get(s.key[:-1] + "L")
            if twin and twin.value == s.value:
                continue          # shown on the left row as "both"
        if "Clean slate" in s.why and s.key.startswith("geq.gain."):
            flat += 1
        elif "Clean slate" in s.why and s.key.startswith("peq.mode.") and s.value == 0:
            off += 1
        else:
            r = s.to_json()
            twin = by_key.get(s.key[:-1] + "R") if s.key.endswith(".L") else None
            if twin and twin.value == s.value:
                r["label"] = r["label"].replace(" (left)", " (both)")
            rows.append(r)
    if off:
        rows.insert(0, {"key": "peq.mode.*", "label": "PEQ · other filters (both channels)", "display": "Off",
                        "why": "Clean slate: parametric filters off", "value": 0})
    if flat:
        rows.insert(0, {"key": "geq.gain.*", "label": "GEQ · all 31 bands (both channels)", "display": "0.0 dB",
                        "why": "Clean slate: graphic EQ flat", "value": 30})
    return rows


def apply_plan(client, plan: Plan, snapshot: bool = True, progress=None, delay: float = 0.01):
    """Send a plan. Returns an undo record: the edit-buffer snapshot (if it could be read)
    and the previously known values of every key that was changed."""
    import time
    undo = {"preset": None, "values": {s.key: client.values.get(s.key) for s in plan.steps}}
    if snapshot:
        try:
            undo["preset"] = client.read_preset(0, timeout=2.0)
        except Exception:
            undo["preset"] = None
    for i, s in enumerate(plan.steps):
        client.set_param(s.key, s.value, immediate=True)
        if progress:
            progress(i + 1, len(plan.steps))
        time.sleep(delay)
    return undo


def undo_plan(client, undo: dict):
    """Put things back: restore the edit-buffer snapshot if there is one, otherwise
    re-send the values the app knew before."""
    if undo.get("preset") is not None:
        client.write_preset(undo["preset"], 0)
        return "edit buffer restored from the snapshot"
    n = 0
    for k, v in undo.get("values", {}).items():
        if v is not None:
            client.set_param(k, v, immediate=True)
            n += 1
    return f"{n} known values re-sent"
