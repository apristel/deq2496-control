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
