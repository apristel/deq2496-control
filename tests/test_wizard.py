import itertools
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from deqctl import wizard as W                       # noqa: E402
from deqctl.device import DeviceClient               # noqa: E402
from deqctl.params import PARAMS                     # noqa: E402
from deqctl.simulator import SimulatedDEQ2496        # noqa: E402
from deqctl.transport import SimTransport            # noqa: E402


def test_every_purpose_builds_valid_plan():
    for purpose, _, _ in W.PURPOSES:
        for comp, mic, inp in itertools.product(["none", "heavy"], ["no", "phantom"], ["keep", "optical"]):
            a = {"purpose": purpose, "compress": comp, "mic": mic, "input": inp, "tone": "warm",
                 "distance": {"left": 9, "right": 11, "unit": "ft"}, "ssb": "essb", "start_flat": True}
            plan = W.build_plan(a)
            assert plan.steps or purpose == "measure"
            for s in plan.steps:
                p = PARAMS[s.key]
                assert p.lo <= s.value <= p.hi, (purpose, s.key, s.value)
                assert s.why
            assert all(q["id"] for q in W.visible_questions(a))


def test_values_are_what_they_say():
    assert PARAMS["peq.freq.1.L"].display(W.r_freq(1000)).startswith("1.0")
    assert PARAMS["peq.gain.1.L"].display(W.r_peq_gain(-6)) == "-6.0 dB"
    assert PARAMS["peq.gain.1.L"].display(W.r_peq_gain(-30)) == "-30.0 dB"
    assert PARAMS["peq.bw.1.L"].display(W.PEQ_LC) == "Low cut"
    assert PARAMS["peq.bw.1.L"].display(W.PEQ_BW["1"]) == "~1 oct"
    assert PARAMS["dyn.attack.L"].display(W.r_attack(10)) in ("~9.9 ms", "~10 ms", "~11 ms")
    assert PARAMS["dyn.release.L"].display(W.r_release(200)).startswith("~20")
    plan = W.build_plan({"purpose": "hifi", "distance": {"left": 10, "right": 12.25, "unit": "ft"}})
    d = [s for s in plan.steps if s.key == "io.delay.L"][0]
    assert abs(d.value * 0.02 - 2.0) < 0.03          # 2.25 ft ≈ 2.0 ms on the nearer (left) speaker


def test_apply_and_undo_on_simulator():
    sim = SimulatedDEQ2496()
    c = DeviceClient()
    c.connect(SimTransport(sim, realtime=False))
    before = dict(sim.presets)
    plan = W.build_plan({"purpose": "ham", "ssb": "ssb", "compress": "medium", "limiter": True, "start_flat": True})
    undo = W.apply_plan(c, plan, delay=0)
    for s in plan.steps:
        assert sim.values[s.key] == s.value
    assert undo["preset"] is not None
    W.undo_plan(c, undo)
    import time
    time.sleep(0.1)
    assert sim.presets[0] == before[0]


def test_beginner_plan_keeps_existing_settings():
    plan = W.build_plan({"purpose": "hifi", "speakers": "compact", "subwoofer": "none", "tone": "warm"})
    assert not plan.steps
    assert any("8,000 Hz" in tip for tip in plan.guidance)
    assert any("Small speakers" in tip for tip in plan.guidance)
    assert all("120 Hz" not in tip for tip in plan.guidance)

    fresh = W.build_plan({"purpose": "hifi", "speakers": "tower", "subwoofer": "none", "tone": "warm",
                          "start_flat": True})
    values = {step.key: step.value for step in fresh.steps}
    assert values["geq.gain.1.L"] == 30
    assert values["peq.freq.1.L"] == W.r_freq(120)
    assert values["peq.mode.3.L"] == 0


def test_live_mix_keeps_bass_and_feedback_settings():
    answers = {"purpose": "live", "speakers": "pa", "signal_path": "pa_main", "start_flat": True,
               "rumble": True, "feedback": True}
    assert "feedback" not in {q["id"] for q in W.visible_questions(answers)}
    mixed = {step.key: step.value for step in W.build_plan(answers).steps}
    assert mixed["peq.mode.1.L"] == 0
    assert "fbd.active.L" not in mixed

    answers["signal_path"] = "pa_voice"
    assert "feedback" in {q["id"] for q in W.visible_questions(answers)}
    vocals = {step.key: step.value for step in W.build_plan(answers).steps}
    assert vocals["peq.freq.1.L"] == W.r_freq(80)
    assert vocals["fbd.active.L"] == 1


def test_receiver_owns_surround_setup_and_mic_power_is_explicit():
    answers = {"purpose": "sub", "speakers": "surround", "signal_path": "receiver", "subwoofer": "managed",
               "tone": "dialogue", "distance": {"left": 2, "right": 4, "unit": "m"}}
    assert "distance" not in {q["id"] for q in W.visible_questions(answers)}
    plan = W.build_plan(answers)
    assert not plan.steps
    assert any("separate center speaker" in tip for tip in plan.guidance)

    answers["mic"] = "nophantom"
    plan = W.build_plan(answers)
    assert {step.key: step.value for step in plan.steps} == {"rta.phantom": 0, "rta.sens": 1, "io.rta_input": 3}
    assert any("100 Hz" in task for task in plan.manual)

    answers["mic"] = "phantom"
    assert W.build_plan(answers).steps[0].value == 1


def test_home_theater_front_pre_outs_and_phantom_center():
    answers = {"purpose": "sub", "signal_path": "avr_front", "subwoofer": "managed",
               "tone": "dialogue", "center": "phantom"}
    questions = {q["id"] for q in W.visible_questions(answers)}
    assert "center" in questions
    assert "distance" not in questions
    plan = W.build_plan(answers)
    assert any("line-level pre-outs" in tip for tip in plan.guidance)
    assert any("250 Hz" in tip for tip in plan.guidance)
    assert not plan.steps

    answers["start_flat"] = True
    changes = {step.key: step.value for step in W.build_plan(answers).steps}
    assert changes["peq.freq.1.L"] == W.r_freq(250)
    assert "io.delay.L" not in changes
    answers["center"] = "separate"
    assert not any(step.key.startswith("peq.freq.") for step in W.build_plan(answers).steps)


def test_bose_speaker_eq_stays_in_the_chain_and_avoids_an_extra_bass_boost():
    answers = {"purpose": "hifi", "signal_path": "stereo", "speaker_eq": "bose901", "tone": "warm"}
    assert "speaker_eq" in {q["id"] for q in W.visible_questions(answers)}
    plan = W.build_plan(answers)
    assert not plan.steps
    assert any("Bose equalizer still engaged" in tip for tip in plan.guidance)
    assert any("8,000 Hz" in tip for tip in plan.guidance)
    assert not any("120 Hz" in tip for tip in plan.guidance)
    answers["start_flat"] = True
    steps = {step.key: step.value for step in W.build_plan(answers).steps}
    assert steps["peq.freq.1.L"] == W.r_freq(8000)
    assert steps["peq.mode.2.L"] == 0
