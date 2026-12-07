"""Stereo starting points for GEQ, PEQ and Dynamic EQ."""

import math
from bisect import bisect_right

from .params import DEQ_BW, GEQ_BANDS, PARAMS, PEQ_BW


EQ_MASTERS_URL = "https://eqmasters.net/equalizer-settings/"
EQ_MASTERS_FREQUENCIES = (32, 64, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)

# Frequency/gain measurements from the linked EQ Masters preset tables, in dB.
EQ_MASTERS_CURVES = (
    ("bass-boost", "Bass Boost",
     "Emphasize sub-bass and kick with a raised low shelf.",
     (8, 7, 5, 3, 1, 0, 0, 0, 0, 0)),
    ("treble-boost", "Treble Boost",
     "Brighten the upper mids and treble while keeping the bass flat.",
     (0, 0, 0, 0, 0, 1, 3, 5, 6, 7)),
    ("rock", "Rock",
     "Bring out the bottom end and upper detail with a slight midrange dip.",
     (5, 4, 3, 1, -1, -1, 1, 3, 4, 4)),
    ("pop", "Pop",
     "Lift the bass and the vocal presence range.",
     (2, 3, 2, 0, 0, 2, 3, 3, 2, 1)),
    ("hip-hop", "Hip-Hop / Rap",
     "Emphasize sub-bass and high detail with a modest midrange cut.",
     (6, 5, 3, 2, -1, -1, 1, 0, 2, 3)),
    ("electronic", "EDM / Electronic",
     "Lift deep bass and bright synth detail while pulling back the lower mids.",
     (5, 4, 1, 0, -2, 1, 0, 2, 4, 5)),
    ("jazz", "Jazz",
     "Add low-end body and lift the upper detail around a small midrange dip.",
     (3, 2, 1, 2, 0, -1, 0, 1, 2, 3)),
    ("classical", "Classical",
     "Raise the bass and air at the edges while keeping the midrange flat.",
     (3, 2, 1, 0, 0, 0, 0, 1, 2, 3)),
    ("metal", "Metal",
     "Add low-end weight and treble bite with a deeper cut in the lower mids.",
     (6, 5, 3, 0, -3, -2, 2, 5, 6, 5)),
    ("vocals", "Vocals",
     "Bring voices forward through the mids and reduce deep bass.",
     (-3, -2, -1, 1, 3, 4, 4, 3, 1, 0)),
    ("podcast", "Podcasts / Speech",
     "Reduce low rumble and top-end hiss while pushing speech forward.",
     (-6, -4, -2, 1, 3, 4, 4, 2, -1, -3)),
    ("gaming", "Gaming",
     "Lift upper mids for detail and add weight at the low end.",
     (4, 3, 1, -1, -1, 1, 3, 5, 4, 2)),
    ("movies", "Movies",
     "Raise deep bass and the frequencies that carry dialogue.",
     (5, 4, 2, 0, 1, 3, 3, 2, 2, 3)),
    ("acoustic", "Acoustic",
     "Add body and presence across a broad range.",
     (3, 3, 2, 1, 1, 2, 3, 3, 3, 2)),
    ("laptop-speakers", "Laptop Speakers",
     "Lift bass harmonics and lower mids while leaving the deepest bass alone.",
     (0, 0, 4, 5, 3, 1, 0, 1, 2, 2)),
)


def resample_geq(frequencies, gains):
    """Interpolate onto the DEQ2496's band centers and round to the nearest half dB."""
    anchors = tuple(math.log2(hz) for hz in frequencies)
    result = {}
    for index, label in enumerate(GEQ_BANDS, 1):
        hz = float(label[:-1]) * 1000 if label.endswith("k") else float(label)
        position = math.log2(hz)
        upper = bisect_right(anchors, position)
        if upper == 0:
            gain = gains[0]
        elif upper == len(anchors):
            gain = gains[-1]
        else:
            lo, hi = anchors[upper - 1:upper + 1]
            offset = (position - lo) / (hi - lo)
            gain = gains[upper - 1] + offset * (gains[upper] - gains[upper - 1])
        db = round(gain * 2) / 2
        if db:
            result[index] = db
    return result


GEQ_PROFILES = [
    {"name": "Flat", "description": "Start with all graphic EQ bands at 0 dB.", "bands": {}},
    *({"name": name, "description": description, "source": EQ_MASTERS_URL + slug + "/",
       "bands": resample_geq(EQ_MASTERS_FREQUENCIES, gains)}
      for slug, name, description, gains in EQ_MASTERS_CURVES),
    {"name": "Country", "description": "Keep vocals and strings forward and reduce boxiness.",
     "bands": {11: -0.5, 13: -1, 19: 0.5, 22: 1, 25: 0.5}},
]


def geq_values(profile):
    """Convert the previewed dB values to writable GEQ pairs."""
    bands = profile["bands"]
    return {f"geq.gain.{band}": round(30 - 2 * bands.get(band, 0))
            for band in range(1, len(GEQ_BANDS) + 1)}


def geq_preview(profile):
    return [f"{GEQ_BANDS[band - 1]} Hz {db:+g} dB" for band, db in profile["bands"].items()]


# (frequency in Hz, gain in dB, bandwidth in octaves)
PEQ_PROFILES = (
    ("Flat", "Turn off the ten parametric filters on each channel.", ()),
    ("Rock", "Clear up low guitar buildup and add a little presence.",
     ((315, -1.5, "1"), (2500, 1, "1"))),
    ("Country", "Reduce boxiness and bring out the detail in strings and voices.",
     ((250, -1, "1"), (3200, 1, "1"))),
    ("Pop", "A modest bass lift and clearer lower mids.",
     ((80, 1, "1"), (350, -1, "1"), (6500, 0.5, "1"))),
    ("Hip-hop / Rap", "Add a little weight to the beat and space around the vocal.",
     ((70, 1, "1"), (290, -1, "1"), (3000, 1, "1"))),
    ("Jazz", "Clean up warm lower mids and lightly lift cymbal detail.",
     ((220, -0.5, "1"), (8000, 0.5, "1"))),
    ("Classical", "Start almost flat with a small cut around 300 Hz.",
     ((300, -0.5, "1"),)),
    ("Acoustic", "Soften boxiness and bring out voice and string detail.",
     ((240, -1, "1"), (2800, 0.5, "1"))),
)

# (frequency in Hz, gain in dB, bandwidth in octaves, threshold in dB,
#  attack and release in ms). Each uses a gentle 1:2 ratio.
DEQ_PROFILES = (
    ("Neutral", "Set all three dynamic bands to 0 dB.", None),
    ("Tame deep bass peaks", "For kick drums or bass notes that jump out on loud hits.",
     (75, -2, "1", -45, 20, 200)),
    ("Control room boom", "Reduce loud notes near 125 Hz. Move the band to the note that sticks out in your room.",
     (125, -2, "1/2", -45, 20, 220)),
    ("Soften harsh guitars", "Reduce upper-mid bite only when it gets loud.",
     (3200, -2, "1", -42, 8, 130)),
    ("Tame sharp S sounds", "Reduce loud sibilants without turning down the treble all the time.",
     (6500, -2, "1", -42, 5, 100)),
    ("Smooth cymbal peaks", "Take the edge off loud cymbals while keeping quieter detail.",
     (9000, -1.5, "1", -42, 8, 130)),
)


def raw_frequency(hz):
    return round(60 * math.log2(hz / 20))


def raw_time(ms, minimum, maximum, steps):
    return round(steps * math.log(ms / minimum) / math.log(maximum / minimum))


def peq_profile(name, description, filters):
    values = {f"peq.mode.{n}": 0 for n in range(1 + len(filters), 11)}
    preview = []
    for n, (hz, gain, width) in enumerate(filters, 1):
        freq = raw_frequency(hz)
        values.update({f"peq.gain.{n}": 30 - round(2 * gain), f"peq.freq.{n}": freq,
                       f"peq.bw.{n}": PEQ_BW.index(f"~{width} oct"), f"peq.mode.{n}": 1})
        preview.append(f"{PARAMS[f'peq.freq.{n}.L'].display(freq)} {gain:+g} dB · {width} oct")
    return {"name": name, "description": description, "preview": preview, "values": values}


def deq_profile(name, description, band):
    values = {f"deq.mgain.{n}": 30 for n in (1, 2, 3)}
    preview = []
    if band:
        hz, gain, width, threshold, attack, release = band
        freq = raw_frequency(hz)
        values = {"deq.mgain.2": 30, "deq.mgain.3": 30, "deq.filter.1": 4,
                  "deq.freq.1": freq, "deq.bw.1": DEQ_BW.index(f"~{width} oct"),
                  "deq.thresh.1": -threshold, "deq.ratio.1": 0,
                  "deq.attack.1": raw_time(attack, 0.1, 200, 200),
                  "deq.release.1": raw_time(release, 20, 4000, 255),
                  "deq.mgain.1": 30 - round(2 * gain)}
        preview = [f"{PARAMS['deq.freq.1.L'].display(freq)} · {width} oct · {gain:+g} dB",
                   f"Threshold {threshold} dB · ratio 1:2", f"Attack about {attack} ms · release about {release} ms"]
    return {"name": name, "description": description, "preview": preview, "values": values}


CATALOG = {
    "geq": [{"name": p["name"], "description": p["description"], "preview": geq_preview(p),
             "values": geq_values(p), **({"source": p["source"]} if "source" in p else {})}
            for p in GEQ_PROFILES],
    "peq": [peq_profile(*entry) for entry in PEQ_PROFILES],
    "deq": [deq_profile(*entry) for entry in DEQ_PROFILES],
}
