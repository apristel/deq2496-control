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
                 "distance": {"left": 9, "right": 11, "unit": "ft"}, "ssb": "essb"}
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
    plan = W.build_plan({"purpose": "ham", "ssb": "ssb", "compress": "medium", "limiter": True})
    undo = W.apply_plan(c, plan, delay=0)
    for s in plan.steps:
        assert sim.values[s.key] == s.value
    assert undo["preset"] is not None
    W.undo_plan(c, undo)
    import time
    time.sleep(0.1)
    assert sim.presets[0] == before[0]
