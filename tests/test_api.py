import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from deqctl.api_server import ApiServer          # noqa: E402
from deqctl.device import DeviceClient            # noqa: E402
from deqctl.simulator import SimulatedDEQ2496     # noqa: E402
from deqctl.transport import SimTransport         # noqa: E402


def test_api_roundtrip():
    from websockets.asyncio.client import connect
    sim = SimulatedDEQ2496()
    c = DeviceClient()
    c.connect(SimTransport(sim, realtime=False))
    srv = ApiServer(c, "127.0.0.1", 18765, token="123456")
    srv.start()
    try:
        async def go():
            async with connect("ws://127.0.0.1:18765") as ws:
                await ws.send(json.dumps({"id": 1, "cmd": "info"}))
                r = json.loads(await ws.recv())
                assert not r["ok"]
                await ws.send(json.dumps({"id": 2, "cmd": "auth", "token": "123456"}))
                r = json.loads(await ws.recv())
                assert r["ok"] and r["result"]["connected"]
                await ws.send(json.dumps({"id": 3, "cmd": "set_param", "key": "geq.gain.5.L", "value": 10}))
                # an event and the reply arrive; collect until the reply
                while True:
                    r = json.loads(await ws.recv())
                    if r.get("id") == 3:
                        break
                assert r["ok"] and r["result"]["display"] == "+10.0 dB"
                await ws.send(json.dumps({"id": 4, "cmd": "set_param", "key": "util.rx_sysex", "value": 0}))
                while True:
                    r = json.loads(await ws.recv())
                    if r.get("id") == 4:
                        break
                assert not r["ok"]
                await ws.send(json.dumps({"id": 5, "cmd": "flash"}))
                while True:
                    r = json.loads(await ws.recv())
                    if r.get("id") == 5:
                        break
                assert not r["ok"]
                await ws.send(json.dumps({"id": 6, "cmd": "screenshot"}))
                while True:
                    r = json.loads(await ws.recv())
                    if r.get("id") == 6:
                        break
                assert r["ok"] and len(r["result"]["data"]) > 4000
        asyncio.run(go())
        import time
        time.sleep(0.2)
        assert sim.values["geq.gain.5.L"] == 10
        assert sim.values["util.rx_sysex"] == 1
    finally:
        srv.stop()


def test_headless_web_and_wizard():
    import urllib.request
    from websockets.asyncio.client import connect
    c = DeviceClient()
    srv = ApiServer(c, "127.0.0.1", 18766, token="654321", manage_connection=True, poll_screen=True)
    srv.start()
    try:
        html = urllib.request.urlopen("http://127.0.0.1:18766/").read().decode()
        assert "DEQ2496 Control" in html
        assert urllib.request.urlopen("http://127.0.0.1:18766/help.md").read().startswith(b"# DEQ2496")
        try:
            urllib.request.urlopen("http://127.0.0.1:18766/../api_server.py")
            assert False, "path traversal"
        except Exception:
            pass

        async def go():
            async with connect("ws://127.0.0.1:18766/ws") as ws:
                async def call(**m):
                    m["id"] = call.n = getattr(call, "n", 0) + 1
                    await ws.send(json.dumps(m))
                    while True:
                        r = json.loads(await ws.recv())
                        if r.get("id") == m["id"]:
                            return r
                r = await call(cmd="show_code")          # before connecting: refused
                assert not r["ok"]
                r = await call(cmd="auth", token="654321")
                assert r["ok"] and r["result"]["live"]["on"] is False
                r = await call(cmd="connect", sim=True)
                assert r["ok"] and r["result"]["text"] == "DEQ2496 V 2.5"
                display_views = (await call(cmd="display_views"))["result"]
                assert {view["group"] for view in display_views} == {"RTA", "Meters"}
                assert len(display_views) == 8
                from deqctl import protocol as P
                sim = c.transport.sim
                start = len(sim.log)
                r = await call(cmd="show_display", view="meter-output")
                assert r["ok"] and (r["result"]["width"], r["result"]["height"]) == (320, 80)
                assert sim.values["menu.select"] == 12
                assert sim.values["meter.page"] == 1
                assert sim.values["meter.source"] == 1
                assert sum(P.parse(msg).command == P.CMD_GET_SCREEN for msg in sim.log[start:]) == 1
                assert not (await call(cmd="show_display", view="not-a-display"))["ok"]
                c.values["io.rta_input"] = 3
                r = await call(cmd="show_display", view="rta-full", rta_level=5)
                assert r["ok"] and sim.values["rta.page"] == 3
                assert sim.values["rta.upper_mic"] == 5 and sim.values["rta.upper"] == 0
                assert sim.values["meter.source"] == 1
                assert not (await call(cmd="show_display", view="meter-output", rta_level=5))["ok"]
                presets = (await call(cmd="module_presets"))["result"]
                assert set(presets) == {"width", "fbd", "dyn"}
                for module, preset, expected in (
                    ("width", "wide", {"width.width": 12}),
                    ("fbd", "moving-mic", {"peq.mode.10.L": 2, "peq.mode.10.R": 2, "fbd.active.L": 1}),
                    ("dyn", "limiter", {"byp.dyn.L": 1, "byp.dyn.R": 1, "dyn.lim_thresh.L": 30}),
                ):
                    assert (await call(cmd="apply_module_preset", module=module, preset=preset))["ok"]
                    assert all(sim.values[k] == v for k, v in expected.items())
                profiles = (await call(cmd="eq_profiles"))["result"]
                assert set(profiles) == {"geq", "peq", "deq"}
                imported = [p for p in profiles["geq"] if "source" in p]
                assert len(imported) == 15
                assert all(len(p["values"]) == 31 for p in imported)
                geq_rock = next(p for p in imported if p["name"] == "Rock")
                assert geq_rock["source"].endswith("/rock/")
                assert geq_rock["values"]["geq.gain.1"] == 20       # 20 Hz holds the 32 Hz anchor at +5 dB
                assert geq_rock["values"]["geq.gain.4"] == 21       # 40 Hz interpolates to +4.5 dB
                assert geq_rock["values"]["geq.gain.9"] == 24       # the 125 Hz anchor is +3 dB
                assert geq_rock["values"]["geq.gain.18"] == 32      # the 1 kHz anchor is -1 dB
                assert geq_rock["values"]["geq.gain.31"] == 22      # 20 kHz holds the 16 kHz anchor at +4 dB
                rock = next(p for p in profiles["peq"] if p["name"] == "Rock")
                assert rock["values"]["peq.mode.1"] == 1
                assert rock["values"]["peq.mode.10"] == 0
                bass = next(p for p in profiles["deq"] if p["name"] == "Tame deep bass peaks")
                assert bass["values"]["deq.mgain.1"] == 34
                assert bass["values"]["deq.mgain.2"] == 30
                assert all(f"{key}.{side}" in c.values or f"{key}.{side}" in c.transport.sim.values
                           for bank in profiles.values() for profile in bank for key in profile["values"]
                           for side in ("L", "R"))
                r = await call(cmd="set_stereo_params", values={"geq.gain.5": 26, "io.delay": 25})
                assert r["result"] == {"geq.gain.5.L": 26, "geq.gain.5.R": 26, "io.delay.L": 25, "io.delay.R": 25}
                r = await call(cmd="set_stereo_params", values={"geq.gain.5": 20, "util.rx_sysex": 0})
                assert not r["ok"]
                assert c.values["geq.gain.5.L"] == c.values["geq.gain.5.R"] == 26
                r = await call(cmd="screenshot")
                assert r["ok"] and len(r["result"]["data"]) > 4000
                assert (await call(cmd="info"))["result"]["live"]["on"] is False
                assert srv.SHOW_CODE_SECONDS == 60
                srv.SHOW_CODE_REFRESH = 0.2
                async with connect("ws://127.0.0.1:18766/ws") as ws2:
                    await ws2.send(json.dumps({"id": 1, "cmd": "show_code"}))
                    assert json.loads(await ws2.recv())["ok"]
                    assert sim.lcd_text == "PAIRING CODE: 654321"
                    assert not (await call(cmd="screenshot"))["ok"]
                    async with connect("ws://127.0.0.1:18766/ws") as reconnecting:
                        await reconnecting.send(json.dumps({"id": 1, "cmd": "auth", "token": "654321"}))
                        assert json.loads(await reconnecting.recv())["ok"]
                        assert sim.lcd_text == "PAIRING CODE: 654321"
                    sim.lcd_text = ""
                    await asyncio.sleep(0.5)
                    assert sim.lcd_text == "PAIRING CODE: 654321"
                    await ws2.send(json.dumps({"id": 2, "cmd": "auth", "token": "654321"}))
                    assert json.loads(await ws2.recv())["ok"]
                    await asyncio.sleep(0.3)
                    assert sim.lcd_text == "PAIRED"
                srv.SHOW_CODE_SECONDS = 0.6
                async with connect("ws://127.0.0.1:18766/ws") as ws3:
                    await ws3.send(json.dumps({"id": 1, "cmd": "show_code"}))
                    assert json.loads(await ws3.recv())["ok"]
                    await asyncio.sleep(0.4)
                    assert sim.lcd_text == "PAIRING CODE: 654321"
                    await asyncio.sleep(0.55)
                    assert sim.lcd_text == "PAIRING TIMED OUT"
                f = (await call(cmd="formats"))["result"]
                assert f["tables"][f["keys"]["peq.gain.1.L"]][0] == "+15.0 dB"
                ans = {"purpose": "voice", "compress": "medium"}
                plan = (await call(cmd="wizard_plan", answers=ans))["result"]
                assert plan["steps"] and plan["rows"]
                r = await call(cmd="wizard_apply", answers=ans)
                assert r["ok"] and r["result"]["snapshot"]
                assert c.values["dyn.mode.L"] == 1
                r = await call(cmd="wizard_undo")
                assert r["ok"]
        asyncio.run(go())
    finally:
        srv.stop()
        c.disconnect()
