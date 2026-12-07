"""Starter settings for the stereo image, feedback filters, and dynamics."""

from .eq_profiles import raw_time
from .params import DYN_RATIO


def compression(threshold, ratio, attack, release):
    return {
        "dyn.mode": 1,
        "dyn.thresh": -threshold,
        "dyn.ratio": DYN_RATIO.index(ratio),
        "dyn.attack": raw_time(attack, 0.1, 200, 200),
        "dyn.release": raw_time(release, 20, 4000, 255),
        "dyn.knee": 10,
        "dyn.mgain": 30,
        "byp.dyn": 0,
    }


MODULE_PRESETS = {
    "width": {
        "natural": {
            "name": "Natural stereo",
            "description": "Use the original stereo width and center the image.",
            "preview": "Width 1.0. Centers asymmetry and rotation, with bass trim at 0 dB and shuffle at 1.0.",
            "values": {"width.width": 10, "width.asym": 90, "width.rotation": 90,
                       "width.basstrim": 30, "width.shuffle": 10, "byp.width": 0},
        },
        "narrow": {
            "name": "Bring the speakers closer together",
            "description": "Pull the left and right images slightly toward the center.",
            "preview": "Width 0.8. Other image controls keep their current settings.",
            "values": {"width.width": 8, "byp.width": 0},
        },
        "wide": {
            "name": "Widen a little",
            "description": "Spread the left and right images a little farther apart.",
            "preview": "Width 1.2. Other image controls keep their current settings.",
            "values": {"width.width": 12, "byp.width": 0},
        },
    },
    "fbd": {
        "stop": {
            "name": "Stop feedback search",
            "description": "Turn off automatic feedback searching.",
            "preview": "Stops searching on both channels. Existing filter cuts can remain in the signal path.",
            "values": {"fbd.active": 0},
        },
        "moving-mic": {
            "name": "Moving vocal microphone",
            "description": "Use on a live vocal feed where a handheld mic moves around.",
            "preview": "Replaces PEQ/FBD slot 10 on both channels with a tracking feedback filter (AUTO).",
            "values": {"peq.mode.10": 2, "fbd.depth": 63, "fbd.active": 1},
        },
        "fixed-mic": {
            "name": "Fixed microphone",
            "description": "Use on a dedicated mic feed for a mic that stays on its stand.",
            "preview": "Replaces PEQ/FBD slot 10 on both channels with a filter that locks to one frequency (SNGL).",
            "values": {"peq.mode.10": 3, "fbd.depth": 63, "fbd.active": 1},
        },
    },
    "dyn": {
        "music": {
            "name": "Gentle music compression",
            "description": "Take the edge off loud peaks while leaving most of the track alone.",
            "preview": "Threshold −18 dB, ratio 1:1.5, with 0 dB make-up gain. Lower the threshold if peaks never trigger it.",
            "values": compression(-18, "1:1.5", 20, 200),
        },
        "voice": {
            "name": "Steadier speech",
            "description": "Even out louder words in speech or podcasts.",
            "preview": "Threshold −24 dB, ratio 1:2.5, with 0 dB make-up gain. Check the gain-reduction meter while speaking.",
            "values": compression(-24, "1:2.5", 10, 150),
        },
        "limiter": {
            "name": "Limiter only",
            "description": "Skip compression and catch peaks at a lower digital ceiling.",
            "preview": "Bypasses the compressor or expander and sets the limiter ceiling to −3 dB on both channels.",
            "values": {"byp.dyn": 1, "dyn.lim_thresh": 30, "byp.limit": 0},
        },
    },
}


def public_presets():
    return {module: [{"id": key, **{k: v for k, v in preset.items() if k != "values"}}
                     for key, preset in presets.items()]
            for module, presets in MODULE_PRESETS.items()}
