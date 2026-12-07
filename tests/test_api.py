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
                r = await call(cmd="screenshot")
                assert r["ok"] and len(r["result"]["data"]) > 4000
                assert (await call(cmd="info"))["result"]["live"]["on"] is False
                async with connect("ws://127.0.0.1:18766/ws") as ws2:   # unpaired client
                    await ws2.send(json.dumps({"id": 1, "cmd": "show_code"}))
                    assert json.loads(await ws2.recv())["ok"]
                    await ws2.send(json.dumps({"id": 2, "cmd": "values"}))
                    assert not json.loads(await ws2.recv())["ok"]
                    await asyncio.sleep(0.3)
                    assert c.transport.sim.lcd_text == "PAIRING CODE: 654321"
                    await asyncio.sleep(srv.SHOW_CODE_REFRESH + 0.5)     # still being shown
                    c.transport.sim.lcd_text = ""
                    await asyncio.sleep(srv.SHOW_CODE_REFRESH + 0.5)
                    assert c.transport.sim.lcd_text == "PAIRING CODE: 654321"
                    await ws2.send(json.dumps({"id": 3, "cmd": "auth", "token": "654321"}))
                    assert json.loads(await ws2.recv())["ok"]
                    await asyncio.sleep(0.5)
                    assert c.transport.sim.lcd_text == "PAIRED"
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
