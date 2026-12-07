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
    ("hifi", "Music at home", "Get the balance you want from records, streaming or CDs."),
    ("sub", "Home theater and TV", "Make dialogue easier to hear or get bass under control."),
    ("live", "Live band or small PA", "Get clear vocals and deal with stage rumble or mic feedback."),
    ("studio", "Studio monitors and mixing", "Set up a reliable listening position for making mixes."),
    ("voice", "Podcast, streaming or spoken voice", "Reduce mic rumble and even out a voice."),
    ("ham", "Ham radio transmit audio (SSB / eSSB)", "Shape voice to fit your transmit bandwidth."),
    ("measure", "Measure sound or check levels", "See what is happening with the built-in analyzer."),
]

LISTENING = ["hifi", "sub", "studio"]
SPEAKER_USES = [*LISTENING, "live"]
EQ_USES = [*SPEAKER_USES, "voice", "ham"]


def _choices(*items):
    return [dict(value=value, label=label, **({"help": help_text[0]} if help_text else {}))
            for value, label, *help_text in items]


QUESTIONS = [
    {"id": "purpose", "section": "Your setup", "text": "What are you setting up?", "kind": "choice",
     "refresh": True, "choices": _choices(*PURPOSES)},
    {"id": "speakers", "text": "What speakers are on this sound system?", "kind": "choice",
     "help": "Pick the closest match. The DEQ2496 goes before a power amp or powered speakers.",
     "show_if": {"purpose": SPEAKER_USES},
     "choices": _choices(("unknown", "Not sure"),
                         ("compact", "Small or bookshelf speakers"),
                         ("tower", "Floorstanding speakers"),
                         ("monitors", "Nearfield studio monitors"),
                         ("pa", "PA speakers or stage monitors"),
                         ("surround", "Soundbar or surround-sound system"))},
    {"id": "speaker_eq", "text": "Does this speaker pair use its own equalizer or processor?", "kind": "choice",
     "show_if": {"purpose": SPEAKER_USES},
     "help": "Some speakers depend on a separate box to shape their sound or protect their drivers.",
     "choices": _choices(("unknown", "None / not sure"),
                         ("bose901", "Bose 901 with its active equalizer"),
                         ("dedicated", "A different speaker-specific EQ or processor"))},
    {"id": "subwoofer", "text": "How is your subwoofer connected?", "kind": "choice",
     "help": "The crossover sends bass to the sub and, in many systems, keeps that bass out of the main speakers.",
     "show_if": {"purpose": SPEAKER_USES},
     "choices": _choices(("unknown", "Not sure"),
                         ("none", "I don't have a subwoofer"),
                         ("managed", "My receiver, mixer or speaker processor handles it"),
                         ("separate", "The sub has its own input or built-in crossover"))},
    {"id": "signal_path", "text": "Which signal runs through the DEQ2496?", "kind": "choice",
     "help": "Follow the cables from the DEQ2496 outputs. It processes two channels.",
     "show_if": {"purpose": SPEAKER_USES}, "refresh": True,
     "choices": _choices(("unknown", "Not sure"),
                         ("stereo", "A stereo speaker pair fed by a mixer or other source"),
                         ("avr_front", "AV receiver front L/R pre-outs to a separate amp or powered speakers"),
                         ("receiver", "A stereo digital feed from a TV or source"),
                         ("pa_main", "The whole PA mix, with instruments and voices"),
                         ("pa_voice", "A dedicated vocal mic feed or vocal group"))},
    {"id": "center", "text": "Where does movie dialogue usually come from?", "kind": "choice",
     "show_if": {"purpose": ["sub"], "signal_path": ["stereo", "avr_front"]},
     "choices": _choices(("unknown", "Not sure"),
                         ("separate", "A separate center speaker"),
                         ("phantom", "The front left/right speakers (no separate center)"))},
    {"id": "input", "text": "Which DEQ2496 input is carrying the audio?", "kind": "choice",
     "show_if": {"purpose": EQ_USES},
     "help": "Choose the socket in use. Leaving it alone keeps your current input selection.",
     "choices": _choices(("keep", "Keep the current input / not sure"),
                         ("analog", "Analog MAIN IN (left/right XLR)"),
                         ("optical", "Digital optical (TOSLINK)"),
                         ("aes", "Digital XLR (AES/EBU)"))},

    {"id": "tone", "section": "What you want to improve", "text": "What would you like to hear?", "kind": "choice",
     "show_if": {"purpose": ["hifi", "sub"]},
     "choices": _choices(("neutral", "Start with the sound I already have"),
                         ("boomy", "Bass that sounds less boomy"),
                         ("dialogue", "Clearer dialogue or vocals"),
                         ("harsh", "Softer, less tiring treble"),
                         ("warm", "A little more warmth"),
                         ("bright", "A little more brightness"),
                         ("loudness", "Fuller sound at low volume"))},
    {"id": "voice_type", "section": "What you want to improve", "text": "Whose voice is it mostly?",
     "kind": "choice", "show_if": {"purpose": ["voice", "ham"]},
     "choices": _choices(("low", "Deeper voice"), ("high", "Higher voice"))},
    {"id": "ssb", "text": "Which transmit bandwidth does your radio support?", "kind": "choice",
     "show_if": {"purpose": ["ham"]},
     "choices": _choices(("ssb", "Standard SSB (about 100 Hz to 2.9 kHz)"),
                         ("essb", "Wide eSSB (about 50 Hz to 4 kHz)"))},
    {"id": "start_flat", "section": "What you want to improve", "text": "Replace existing graphic and parametric EQ with a fresh starting point?",
     "kind": "bool", "default": False, "show_if": {"purpose": EQ_USES},
     "help": "Choose Yes to zero the 31 graphic EQ sliders and replace the numbered parametric EQ filters. "
             "Choose No to keep your current EQ and see the suggested adjustments in the guide."},
    {"id": "rumble", "text": "Reduce deep noise from turntables, handling or the stage?", "kind": "bool",
     "default": False, "show_if": {"purpose": ["hifi", "studio", "live"]},
     "help": "A low cut rolls off the lowest frequencies. It also reduces any wanted bass below its cutoff."},
    {"id": "compress", "text": "Should loud parts be brought closer to quiet parts?", "kind": "choice",
     "show_if": {"purpose": ["hifi", "sub", "live", "voice", "ham"]},
     "help": "A compressor turns down sound above its threshold. More compression makes levels steadier.",
     "choices": _choices(("none", "Keep my current dynamics"),
                         ("light", "A little (gentler peaks)"),
                         ("medium", "A noticeable amount (steadier voice or late-night listening)"),
                         ("heavy", "A lot (broadcast-style voice)"))},
    {"id": "limiter", "text": "Set a lower peak ceiling inside the DEQ2496?", "kind": "bool",
     "default": False, "show_if": {"purpose": EQ_USES},
     "help": "A limiter catches peaks at the selected level. Amplifier gain and speaker limits determine "
             "how loud the speakers get."},
    {"id": "feedback", "text": "Help control mic squeals on this vocal feed?", "kind": "bool", "default": False,
     "show_if": {"purpose": ["live"], "signal_path": ["pa_voice"]},
     "help": "The Feedback Destroyer (FBD) can cut narrow peaks when you assign filters on the unit."},
    {"id": "distance", "section": "Optional measurements", "text": "How far away are the two main speakers?",
     "kind": "distance", "show_if": {"purpose": LISTENING, "signal_path": ["stereo"]},
     "help": "Measure from your usual listening spot to each speaker to delay the nearer one. "
             "Leave blank if the distances are equal or another device already sets speaker distances."},
    {"id": "mic", "section": "Optional measurements", "text": "Is a measurement mic connected to RTA/MIC?",
     "kind": "choice", "show_if": {"purpose": [*SPEAKER_USES, "measure"]},
     "help": "RTA shows how much energy is in each frequency range. Check your mic's power spec first.",
     "choices": _choices(("no", "No / not sure (keep current settings)"),
                         ("nophantom", "Yes, it doesn't need phantom power"),
                         ("phantom", "Yes, it supports the DEQ2496's +15 V phantom power"))},
]


def visible_questions(answers: dict) -> list[dict]:
    answers = {"purpose": "hifi", **answers}
    out = []
    for q in QUESTIONS:
        cond = q.get("show_if")
        if cond and not all(answers.get(k) in v for k, v in cond.items()):
            continue
        if q["id"] == "signal_path":
            paths = {"unknown", "pa_main", "pa_voice"} if answers.get("purpose") == "live" else {
                "unknown", "stereo", "avr_front", "receiver"
            }
            q = {**q, "choices": [c for c in q["choices"] if c["value"] in paths]}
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
    manual: list[str] = field(default_factory=list)
    guidance: list[str] = field(default_factory=list)

    def to_json(self):
        return {"title": self.title, "summary": self.summary,
                "steps": [s.to_json() for s in self.steps], "manual": self.manual,
                "guidance": self.guidance}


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


PURPOSE_GUIDANCE = {
    "hifi": "Play a familiar track at your usual volume. Use one small change at a time and compare at the same volume.",
    "sub": "Play a familiar scene at your usual volume. Check where the dialogue and bass are coming from "
           "before choosing an adjustment.",
    "live": "Start with mixer gains and speaker placement. Keep PA speakers in front of open vocal mics and "
            "lower the affected mic if you hear ringing.",
    "studio": "Match speaker height and distance, then compare a familiar reference mix at your normal working level.",
    "voice": "Get close to the mic, use a pop filter and leave room on the input meter for your loudest words.",
    "ham": "Check the radio's transmit bandwidth and monitor your voice using your radio's recommended test procedure.",
    "measure": "The real-time analyzer (RTA) displays how loud each band is. Use the main input to check the signal "
               "itself, or a measurement microphone to check how it sounds in the room.",
}

SPEAKER_GUIDANCE = {
    "compact": "Small speakers can run out of travel on deep bass. If they strain, reduce the bass or use a sub "
               "with a crossover that also filters bass out of the main speakers.",
    "tower": "If bass sounds heavy, try moving the speakers away from corners and comparing from the same seat.",
    "monitors": "Aim the monitors toward your ears and set both to the same gain. Reflections off a desk can color voices.",
    "pa": "Use the loudspeaker maker's recommended processing and crossover settings, especially with a separate power amp.",
    "surround": "Keep channel levels, speaker distances and bass management in the receiver or soundbar. "
                "The DEQ2496 only affects the channels that actually pass through it.",
}

SUB_GUIDANCE = {
    "managed": "Keep the existing crossover and subwoofer timing in the device that manages the sub. "
               "Check the sub level there before using EQ to compensate.",
    "separate": "Set the sub's level and crossover where it is connected. Its crossover may only filter the sub, "
                "so check whether the main speakers still get full bass.",
}

TONE_GUIDANCE = {
    "boomy": "Try a different seat or sub position first. If the same bass note still sticks out, measure that peak "
             "and try a small, narrow cut in parametric EQ (PEQ). A dip that moves when you move is a poor target for boosting.",
    "dialogue": "Listen for boxy or muffled voices first. A small cut to the lower mids can help when "
                "the voices actually pass through the DEQ2496.",
    "loudness": "Try the low-volume preset at your actual listening level. "
                "Turn it back off before listening loudly if the bass sounds overloaded.",
}


def build_plan(a: dict) -> Plan:
    purpose = a.get("purpose", "hifi")
    title = next((label for value, label, _ in PURPOSES if value == purpose), purpose)
    b = _Builder()
    guide = [PURPOSE_GUIDANCE[purpose]] if purpose in PURPOSE_GUIDANCE else []
    speakers = a.get("speakers")
    subwoofer = a.get("subwoofer")
    speaker_eq = a.get("speaker_eq")
    path = a.get("signal_path")
    tone = a.get("tone", "neutral")
    center = a.get("center", "unknown")
    if purpose in SPEAKER_USES:
        if speakers in SPEAKER_GUIDANCE:
            guide.append(SPEAKER_GUIDANCE[speakers])
        if speaker_eq == "bose901":
            guide.append("Keep the correct Bose 901 active equalizer in the line-level path to the power amp. "
                         "Compare DEQ bypass with the Bose equalizer still engaged. Start with the DEQ flat "
                         "and keep the level low when testing.")
            guide.append("Power down the amp before swapping speakers. When testing ordinary speakers, take the "
                         "Bose equalizer out of their signal path and start with a flat DEQ.")
        elif speaker_eq == "dedicated":
            guide.append("Keep the speaker maker's tuning, crossover and protection in the signal path. "
                         "Compare small DEQ changes with that processing still active.")
        if subwoofer in SUB_GUIDANCE:
            guide.append(SUB_GUIDANCE[subwoofer])
        elif subwoofer == "unknown" and purpose == "sub":
            guide.append("Trace the subwoofer cable to see which device controls its level and crossover.")
        if path == "avr_front":
            guide.append("Connect the receiver's front left/right line-level pre-outs to the DEQ2496 MAIN IN. "
                         "Send MAIN OUT to a separate power amp or powered speakers. The receiver's amplified "
                         "speaker terminals cannot feed MAIN IN.")
            guide.append("Use PEQ to tame a measured peak or adjust the front speakers' tonal balance. "
                         "After changing EQ, recheck front-channel levels and distances in the receiver using "
                         "its calibration procedure. Its center, surround and separate sub outputs are outside this EQ path.")
        elif path == "receiver":
            guide.append("Check that the DEQ2496 is getting two-channel PCM on a digital connection. "
                         "Use the receiver for decoding surround formats and setting speaker distances.")
        elif path == "pa_main" and purpose == "live":
            guide.append("Use the mixer's low cut on individual vocal channels to keep kick and bass in the PA mix.")
    if purpose == "sub" and tone == "dialogue":
        if center == "separate" and path in ("stereo", "avr_front"):
            guide.append("A separate center speaker carries most movie dialogue. Adjust its level or dialogue "
                         "mode in the receiver. The DEQ2496 can still refine the tonal balance of the front L/R pair.")
        elif center == "phantom" and path in ("stereo", "avr_front"):
            guide.append("When the front pair creates the center image, its EQ also affects dialogue. "
                         "Try a small lower-mid cut if voices sound boxy, then compare against bypass.")
        else:
            guide.append("Find which speaker plays dialogue. Adjust a separate center speaker in the receiver, "
                         "or choose the front-pair option here if you hear dialogue from left and right only.")
    elif purpose in ("hifi", "sub") and tone in TONE_GUIDANCE:
        guide.append(TONE_GUIDANCE[tone])

    inp = a.get("input", "keep")
    inputs = {"analog": 0, "optical": 1, "aes": 3}
    if purpose != "measure" and inp in inputs:
        b.set("io.input", inputs[inp], "Select the socket that carries the audio")

    # Propose a small number of filters. A fresh EQ is the user's permission
    # to write over the numbered slots.
    filters = []
    if purpose in ("hifi", "studio") and a.get("rumble"):
        if subwoofer in ("none", "managed"):
            filters.append((25, 0, PEQ_LC, "Roll off deep record or stand rumble below 25 Hz"))
        else:
            guide.append("Check which signal feeds the sub before applying a low cut. It could remove wanted bass.")
    if purpose in ("hifi", "sub"):
        bass_lift = speaker_eq != "bose901" and (speakers != "compact" or subwoofer == "managed")
        if tone == "warm":
            if bass_lift:
                filters.append((120, 1, PEQ_LS12, "Gently lift the bass for warmth"))
            filters.append((8000, -1.5, PEQ_HS6, "Soften the top end for warmth"))
        elif tone == "bright":
            filters.append((8000, 1.5, PEQ_HS6, "Lift the highest frequencies slightly"))
        elif tone == "dialogue" and ((purpose == "hifi" and path == "stereo") or
                                     (purpose == "sub" and path in ("stereo", "avr_front") and center == "phantom")):
            filters.append((250, -1.5, PEQ_BW["1"], "Reduce boxiness in dialogue carried by the front pair"))
        elif tone == "harsh":
            filters.append((6000, -1.5, PEQ_HS6, "Soften bright cymbals and sharp consonants"))
        elif tone == "loudness":
            if bass_lift:
                filters.append((100, 2, PEQ_LS12, "Restore a little bass at low volume"))
            filters.append((10000, 1, PEQ_HS6, "Restore a little treble at low volume"))
        if not bass_lift and tone in ("warm", "loudness"):
            if speaker_eq == "bose901":
                guide.append("Start without an extra bass boost. The Bose equalizer already shapes the bass for these speakers.")
            else:
                guide.append("Try the softer balance first. A bass boost can use up a small speaker's headroom quickly.")
    elif purpose == "live":
        if a.get("rumble") and path == "pa_voice":
            filters.append((80, 0, PEQ_LC, "Roll off mic handling and stage rumble on the vocal feed"))
        elif a.get("rumble") and path != "pa_main":
            guide.append("For stage rumble, use the mixer's low cut on the affected mic channel.")
        if a.get("feedback") and path == "pa_voice":
            b.both("fbd.active", 1, "Enable feedback suppression on the dedicated vocal feed")
            b.manual.append("On the FBD page, assign an unused filter to AUTO for moving mics or SNGL for a fixed mic. "
                            "Check the result at a comfortable soundcheck level.")
    elif purpose == "ham":
        essb = a.get("ssb") == "essb"
        low_hz, high_hz = (50, 4000) if essb else (100, 2900)
        filters.extend([(low_hz, 0, PEQ_LC, "Roll off lows below the transmit band"),
                        (high_hz, 0, PEQ_HC, "Roll off highs above the transmit band")])
    elif purpose == "voice":
        hz = 100 if a.get("voice_type") == "high" else 80
        filters.extend([(hz, 0, PEQ_LC, "Roll off desk thumps and mic rumble"),
                        (300, -1.5, PEQ_BW["1"], "Make a boxy voice sound clearer")])
    elif purpose == "measure":
        b.set("menu.select", 9, "Show the real-time analyzer")
        b.set("rta.channel", 2, "Show the left and right signal together")
        b.set("rta.rate", 1, "Use a steady, readable update speed")
        b.set("rta.peak", 2, "Hold peaks briefly so you can see them")

    if purpose in EQ_USES and a.get("start_flat") is True:
        for i in range(1, 32):
            b.both(f"geq.gain.{i}", 30, "Clean slate: graphic EQ flat")
        for n in range(1, 11):
            b.both(f"peq.mode.{n}", 0, "Clean slate: parametric filters off")
        for hz, db, shape, why in filters:
            b.peq(hz, db, shape, why)
        b.bypass("peq", False, "Turn on the PEQ module so these filters are heard")
        b.bypass("geq", False, "Leave the graphic EQ ready for adjustment")
    elif filters:
        for hz, db, shape, why in filters:
            shape_name = PARAMS["peq.bw.1.L"].display(shape)
            setting = f"{shape_name} at {hz:,} Hz"
            if db:
                setting += f", {db:+g} dB"
            guide.append(f"To try this by hand, use an unused PEQ filter. {setting}. {why}.")
    if purpose in EQ_USES and a.get("start_flat") is not True and not filters:
        guide.append("Graphic EQ (GEQ) has fixed sliders for broad shaping. Parametric EQ (PEQ) lets you "
                     "choose the exact frequency and how wide an area to change.")

    comp = a.get("compress", "none")
    if purpose in ("hifi", "sub", "live", "voice", "ham") and comp in ("light", "medium", "heavy"):
        thr, ratio = {"light": (18, "1:1.5"), "medium": (22, "1:2.5"), "heavy": (26, "1:4")}[comp]
        is_voice = purpose in ("ham", "voice") or path == "pa_voice"
        b.both("dyn.mode", 1, "Use compression to tame louder parts")
        b.both("dyn.thresh", thr, f"Start reducing peaks above -{thr} dB")
        b.both("dyn.ratio", DYN_RATIO.index(ratio), "Set how much a peak is reduced above the threshold")
        b.both("dyn.attack", r_attack(10 if is_voice else 30), "How quickly compression kicks in")
        b.both("dyn.release", r_release(200 if is_voice else 400), "How quickly normal level returns")
        b.both("dyn.knee", 10, "Ease into compression near the threshold")
        b.both("dyn.mgain", r_mgain(0), "Leave output gain at unity for the first comparison")
        b.bypass("dyn", False, "Turn on the compressor")
        guide.append("Watch the gain-reduction meter on the loudest parts. If the change sounds too strong, "
                     "raise the threshold toward 0 dB so less of the signal is compressed.")
    if purpose in EQ_USES and a.get("limiter"):
        b.both("dyn.lim_thresh", 30, "Catch digital peaks at -3 dB relative to full scale")
        b.both("dyn.lim_hold", round(200 * math.log(5 / 0.1) / math.log(1000 / 0.1)),
               "Hold the peak reduction for about 5 ms")
        b.both("dyn.lim_release", r_release(150), "Recover smoothly after a peak")
        b.bypass("limit", False, "Use the selected limiter ceiling")
        guide.append("The digital limiter cannot tell how much power your amplifier is sending to the speakers. "
                     "Set amplifier and speaker limits using their own specifications.")

    # Older clients omitted signal_path. A supplied distance was their opt-in.
    if (purpose in LISTENING and path == "stereo") or (purpose in ("hifi", "studio") and path is None):
        d = a.get("distance")
        if isinstance(d, dict):
            try:
                dl, dr = float(d.get("left", 0)), float(d.get("right", 0))
            except (TypeError, ValueError, OverflowError):
                dl = dr = 0
            unit = d.get("unit", "ft")
            if all(math.isfinite(x) and x > 0 for x in (dl, dr)) and dl != dr and unit in ("ft", "m"):
                speed = 1125.0 if unit == "ft" else 343.0
                ms = abs(dl - dr) / speed * 1000
                near, far = ("L", "R") if dl < dr else ("R", "L")
                if 0.02 <= ms <= 300:
                    b.set("io.delay_path", 0, "Apply timing to the main stereo outputs")
                    b.set("io.delay_unit", 0, "Show delay in milliseconds")
                    b.set(f"io.delay.{near}", round(ms / 0.02),
                          f"Delay the nearer speaker by {ms:.2f} ms so sound reaches this seat together")
                    b.set(f"io.delay.{far}", 0, "The farther speaker keeps zero delay")
                elif ms > 300:
                    guide.append("The distance difference exceeds the available delay. Check the numbers and units.")

    mic = a.get("mic", "no")
    if purpose in (*SPEAKER_USES, "measure") and mic in ("nophantom", "phantom"):
        b.set("rta.phantom", int(mic == "phantom"), "Set +15 V mic power to match your answer")
        b.set("rta.sens", 1, "Set the analyzer input to microphone level")
        b.set("io.rta_input", 3, "Measure sound from the RTA mic")
        if purpose in LISTENING:
            b.manual.append("To try Auto EQ, save a baseline preset first. Put the measurement mic at ear height. "
                            "Open RTA page 1 and select AEQ. Start with low playback volume and exclude bands "
                            "below about 100 Hz. Review the graphic EQ curve before keeping it.")
    elif purpose in LISTENING:
        guide.append("For room correction, use a compatible measurement mic at your listening spot. "
                     "Without a measurement, start with placement or small changes by ear.")

    if b.steps and purpose != "measure":
        b.manual.append("Listen at low volume after applying. If you like the result, use MEMORY to store it in a free preset slot.")
    summary = ("Review what will be sent to the DEQ2496, then try the listening and setup steps."
               if b.steps else "Your answers give you a setup guide. There are currently no settings to send.")
    return Plan(title, summary, list(b.steps.values()), b.manual, guide)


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
