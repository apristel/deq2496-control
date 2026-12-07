"""
LAN remote-control API (WebSocket + JSON) so a phone app can drive the unit
through this PC's MIDI interface. See docs/API.md for the protocol.

Safety: the API can change parameters and recall presets, but it can never
flash firmware or logos. Clients must send the pairing code shown in the PC app.
"""
from __future__ import annotations

import asyncio
import base64
import json
import secrets
import socket
import threading
from http import HTTPStatus

from . import __version__
from . import protocol as P
from .device import DeviceClient
from .params import PARAMS, schema

API_VERSION = 1


def pack_rows(rows) -> str:
    return base64.b64encode(P.logo_from_rows(rows)).decode()


def local_ips() -> list[str]:
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(i for i in ips if not i.startswith("127."))


class ApiServer:
    def __init__(self, client: DeviceClient, host: str = "0.0.0.0", port: int = 8765, token: str | None = None):
        self.client = client
        self.host, self.port = host, port
        self.token = token or f"{secrets.randbelow(10 ** 6):06d}"
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server = None
        self._clients: set = set()
        self._started = threading.Event()
        self.error: str | None = None
        self.on_clients_changed = lambda n: None

    # ------------------------------------------------------------ lifecycle
    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self):
        if self._thread:
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="api-server")
        self._thread.start()
        self._started.wait(5)
        if self.error:
            self._thread = None
            raise OSError(self.error)
        self.client.add_listener(self._on_event)

    def stop(self):
        self.client.remove_listener(self._on_event)
        if self._loop and self._server:
            async def _close():
                self._server.close()
                await self._server.wait_closed()
            fut = asyncio.run_coroutine_threadsafe(_close(), self._loop)
            try:
                fut.result(5)
            except Exception:
                pass
            self._loop.call_soon_threadsafe(self._loop.stop)
        self._server = None
        self._thread = None
        self._clients.clear()

    def _run(self):
        from websockets.asyncio.server import serve
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        async def main():
            try:
                self._server = await serve(self._handler, self.host, self.port,
                                           process_request=self._http, max_size=2 ** 20)
            except OSError as e:
                self.error = str(e)
            self._started.set()

        self._loop.run_until_complete(main())
        if not self.error:
            self._loop.run_forever()

    # ------------------------------------------------------------ plain HTTP discovery
    def _http(self, connection, request):
        if request.path.rstrip("/") in ("/info", ""):
            if request.headers.get("Upgrade", "").lower() == "websocket":
                return None
            body = json.dumps(self._info(public=True)).encode()
            resp = connection.respond(HTTPStatus.OK, body.decode())
            resp.headers["Content-Type"] = "application/json"
            return resp
        return None

    def _info(self, public: bool = False) -> dict:
        c = self.client
        d = {
            "service": "deq2496-control", "api": API_VERSION, "app_version": __version__,
            "connected": c.connected, "port": c.transport.name if c.transport else "",
            "identity": c.identity.text if c.identity else None,
        }
        if not public:
            d.update(device_id=c.device_id, lrmode=c.lrmode, bootloader=bool(c.identity and c.identity.bootloader))
        return d

    # ------------------------------------------------------------ websocket
    async def _handler(self, ws):
        authed = False
        try:
            async for text in ws:
                try:
                    msg = json.loads(text)
                except ValueError:
                    await ws.send(json.dumps({"ok": False, "error": "invalid JSON"}))
                    continue
                rid, cmd = msg.get("id"), msg.get("cmd")
                if not authed:
                    if cmd == "auth" and secrets.compare_digest(str(msg.get("token", "")), self.token):
                        authed = True
                        self._clients.add(ws)
                        self.on_clients_changed(len(self._clients))
                        await ws.send(json.dumps({"id": rid, "ok": True, "result": self._info()}))
                    else:
                        await ws.send(json.dumps({"id": rid, "ok": False, "error": "auth required"}))
                        await asyncio.sleep(1.0)  # slow down guessing
                    continue
                try:
                    result = await self._dispatch(cmd, msg)
                    await ws.send(json.dumps({"id": rid, "ok": True, "result": result}))
                except Exception as e:
                    await ws.send(json.dumps({"id": rid, "ok": False, "error": str(e)}))
        finally:
            if ws in self._clients:
                self._clients.discard(ws)
                self.on_clients_changed(len(self._clients))

    async def _dispatch(self, cmd: str, msg: dict):
        c = self.client
        run = asyncio.to_thread
        if cmd == "info":
            return self._info()
        if cmd == "schema":
            return schema()
        if cmd == "values":
            return c.values
        if cmd == "identify":
            i = await run(c.identify)
            return {"text": i.text, "bootloader": i.bootloader, "device_id": i.device_id}
        if cmd == "set_param":
            key = msg["key"]
            if key not in PARAMS:
                raise KeyError(f"unknown parameter {key}")
            if PARAMS[key].danger and not msg.get("confirm"):
                raise PermissionError(f"{key}: {PARAMS[key].danger} Send confirm=true to proceed.")
            await run(c.set_param, key, int(msg["value"]))
            return {"key": key, "value": c.values[key], "display": PARAMS[key].display(c.values[key])}
        if cmd == "set_params":
            for k, v in msg["values"].items():
                if k in PARAMS and not PARAMS[k].danger:
                    await run(c.set_param, k, int(v))
            return True
        if cmd == "program":
            await run(c.program_change, int(msg["number"]))
            return True
        if cmd == "screenshot":
            rows = await run(c.screenshot)
            return {"width": 320, "height": 80, "format": "1bpp-msb-first, 1=dark", "data": pack_rows(rows)}
        if cmd == "lcd_message":
            await run(c.set_lcd_message, str(msg["text"])[:60])
            return True
        if cmd in ("flash", "write_flash", "send_syx", "raw"):
            raise PermissionError("flashing and raw SysEx are only available on the PC")
        raise ValueError(f"unknown command {cmd!r}")

    # ------------------------------------------------------------ events -> clients
    def _on_event(self, kind: str, payload: dict):
        if kind in ("midi_in", "midi_out") or not self._clients or not self._loop:
            return
        if kind == "screen":
            payload = {"data": pack_rows(payload["rows"])}
        text = json.dumps({"event": kind, **payload})
        self._loop.call_soon_threadsafe(self._broadcast, text)

    def _broadcast(self, text: str):
        for ws in list(self._clients):
            asyncio.ensure_future(self._safe_send(ws, text))

    @staticmethod
    async def _safe_send(ws, text):
        try:
            await ws.send(text)
        except Exception:
            pass
