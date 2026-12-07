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
import mimetypes
import os
import secrets
import socket
import threading
import time
from http import HTTPStatus

from . import __version__
from . import protocol as P
from .device import DeviceClient
from .params import PARAMS, schema

API_VERSION = 1
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
HELP_MD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "HELP.md")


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
    def __init__(self, client: DeviceClient, host: str = "0.0.0.0", port: int = 8765, token: str | None = None,
                 serve_web: bool = True, manage_connection: bool = False, poll_screen: bool = False):
        """serve_web: also serve the browser UI over plain HTTP on the same port.
        manage_connection: let clients pick MIDI ports / connect (headless server).
        poll_screen: allow connected clients to opt in to periodic LCD grabs (headless server)."""
        self.client = client
        self.serve_web, self.manage_connection, self.poll_screen = serve_web, manage_connection, poll_screen
        self.live = {"on": not poll_screen, "interval": 2.0}
        self._undo = None
        self.host, self.port = host, port
        self.token = token or f"{secrets.randbelow(10 ** 6):06d}"
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server = None
        self._clients: set = set()
        self._code_task = None
        self._code_requesters = set()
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
                t = getattr(self, "_poll_task", None)
                if t:
                    t.cancel()
                if self._code_task and not self._code_task.done():
                    self._code_task.cancel()
                    await asyncio.gather(self._code_task, return_exceptions=True)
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
        self._code_lock = asyncio.Lock()

        async def main():
            try:
                self._server = await serve(self._handler, self.host, self.port,
                                           process_request=self._http, max_size=2 ** 20)
            except OSError as e:
                self.error = str(e)
            else:
                if self.poll_screen:
                    self._poll_task = asyncio.ensure_future(self._poller())
            self._started.set()

        self._loop.run_until_complete(main())
        if not self.error:
            self._loop.run_forever()

    # ------------------------------------------------------------ plain HTTP discovery
    def _http(self, connection, request):
        if request.headers.get("Upgrade", "").lower() == "websocket":
            return None
        path = request.path.split("?", 1)[0]
        if path.rstrip("/") == "/info":
            resp = connection.respond(HTTPStatus.OK, json.dumps(self._info(public=True)))
            resp.headers["Content-Type"] = "application/json"
            return resp
        if not self.serve_web:
            return connection.respond(HTTPStatus.NOT_FOUND, "not found")
        if path == "/help.md":
            fn = HELP_MD
        else:
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            fn = os.path.normpath(os.path.join(WEB_DIR, name))
            if not fn.startswith(WEB_DIR + os.sep):
                return connection.respond(HTTPStatus.FORBIDDEN, "forbidden")
        if not os.path.isfile(fn):
            return connection.respond(HTTPStatus.NOT_FOUND, "not found")
        with open(fn, encoding="utf-8") as f:
            resp = connection.respond(HTTPStatus.OK, f.read())
        ctype = mimetypes.guess_type(fn)[0] or "text/plain"
        if fn.endswith(".md"):
            ctype = "text/markdown"
        resp.headers["Content-Type"] = ctype + "; charset=utf-8"
        resp.headers["Cache-Control"] = "no-cache"
        return resp

    def _info(self, public: bool = False) -> dict:
        c = self.client
        d = {
            "service": "deq2496-control", "api": API_VERSION, "app_version": __version__,
            "connected": c.connected, "port": c.transport.name if c.transport else "",
            "identity": c.identity.text if c.identity else None,
        }
        if not public:
            d.update(device_id=c.device_id, lrmode=c.lrmode, bootloader=bool(c.identity and c.identity.bootloader),
                     manage_connection=self.manage_connection, live=self.live, can_undo=self._undo is not None)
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
                if not authed and cmd == "show_code":
                    await ws.send(json.dumps({"id": rid, **await self._show_code(ws)}))
                    continue
                if not authed:
                    if cmd == "auth" and secrets.compare_digest(str(msg.get("token", "")), self.token):
                        authed = True
                        if self.showing_code and (ws in self._code_requesters or msg.get("manual") is True):
                            self._code_paired.set()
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

    SHOW_CODE_SECONDS = 60
    SHOW_CODE_REFRESH = 1.5

    @property
    def showing_code(self) -> bool:
        return self._code_task is not None and not self._code_task.done()

    async def _show_code(self, ws) -> dict:
        """Show the code on the unit's LCD without writing it to flash."""
        async with self._code_lock:
            if self.showing_code:
                self._code_requesters.add(ws)
                return {"ok": True, "result": "already showing on the unit"}
            c = self.client
            if not c.connected or c.flashing or (c.identity and c.identity.bootloader):
                return {"ok": False, "error": "the DEQ2496 isn't connected, so the code can't be shown on it"}
            text = f"PAIRING CODE: {self.token}"
            try:
                await asyncio.to_thread(c.set_lcd_message, text)
            except Exception:
                return {"ok": False, "error": "could not show the pairing code on the DEQ2496"}
            self._code_requesters = {ws}
            self._code_paired = asyncio.Event()
            self._code_task = asyncio.create_task(self._code_loop(text))
            return {"ok": True, "result": f"showing on the unit for up to {self.SHOW_CODE_SECONDS} s"}

    async def _code_loop(self, text):
        c = self.client
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.SHOW_CODE_SECONDS
        try:
            while not self._code_paired.is_set():
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                try:
                    await asyncio.wait_for(self._code_paired.wait(), min(remaining, self.SHOW_CODE_REFRESH))
                except asyncio.TimeoutError:
                    if loop.time() < deadline and c.connected and not c.flashing:
                        try:
                            await asyncio.to_thread(c.set_lcd_message, text)
                        except Exception:
                            pass
            if c.connected and not c.flashing:
                try:
                    message = "PAIRED" if self._code_paired.is_set() else "PAIRING TIMED OUT"
                    await asyncio.to_thread(c.set_lcd_message, message)
                except Exception:
                    pass
        finally:
            self._code_requesters.clear()

    async def _dispatch(self, cmd: str, msg: dict):
        c = self.client
        run = asyncio.to_thread
        if self.showing_code and (
            cmd in ("screenshot", "show_display", "bypass_status", "stereo_bypass", "lcd_message")
            or (cmd == "set_param" and msg.get("key") == "menu.select")
        ):
            raise RuntimeError("The unit is showing a pairing code. Try again after pairing or when the minute is up.")
        if cmd == "info":
            return self._info()
        if cmd == "schema":
            return schema()
        if cmd == "formats":
            keys, tables = {}, {}
            for p in PARAMS.values():
                if p.choices or p.hi - p.lo > 1000:
                    continue
                fid = f"{p.module}:{p.label}:{p.lo}:{p.hi}"
                keys[p.key] = fid
                if fid not in tables:
                    tables[fid] = [p.display(v) for v in range(p.lo, p.hi + 1)]
            return {"keys": keys, "tables": tables}
        if cmd in ("eq_profiles", "geq_profiles"):
            from .eq_profiles import CATALOG
            return CATALOG if cmd == "eq_profiles" else CATALOG["geq"]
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
        if cmd == "module_presets":
            from .module_presets import public_presets
            return public_presets()
        if cmd == "apply_module_preset":
            return await run(c.apply_module_preset, msg["module"], msg["preset"])
        if cmd == "set_stereo_params":
            values = msg["values"]
            if not isinstance(values, dict):
                raise ValueError("values must contain stereo parameter names and values")
            return await run(c.set_stereo_params, values)
        if cmd == "program":
            await run(c.program_change, int(msg["number"]))
            return True
        if cmd == "display_views":
            from .params import DISPLAY_VIEWS
            return [{"id": name, "group": view[0], "label": view[1]} for name, view in DISPLAY_VIEWS.items()]
        if cmd in ("screenshot", "show_display"):
            rows = await run(c.show_display, msg["view"], msg.get("rta_level")) if cmd == "show_display" \
                else await run(c.screenshot)
            return {"width": 320, "height": 80, "format": "1bpp-msb-first, 1=dark", "data": pack_rows(rows)}
        if cmd == "bypass_status":
            return await run(c.read_bypass_status)
        if cmd == "stereo_bypass":
            active = msg.get("active")
            if not isinstance(active, bool):
                raise ValueError("active must be true or false")
            return await run(c.set_stereo_bypass, active, msg.get("module"))
        if cmd == "lcd_message":
            await run(c.set_lcd_message, str(msg["text"])[:60])
            return True
        if cmd == "wizard_questions":
            from . import wizard
            return wizard.visible_questions(msg.get("answers") or {})
        if cmd == "wizard_plan":
            from . import wizard
            plan = wizard.build_plan(msg.get("answers") or {})
            return {**plan.to_json(), "rows": wizard.summarize(plan.steps)}
        if cmd == "wizard_apply":
            from . import wizard
            plan = wizard.build_plan(msg.get("answers") or {})
            if not plan.steps:
                return {"applied": 0, "snapshot": False}
            self._undo = await run(wizard.apply_plan, c, plan)
            return {"applied": len(plan.steps), "snapshot": self._undo.get("preset") is not None}
        if cmd == "wizard_undo":
            from . import wizard
            if not self._undo:
                raise ValueError("nothing to undo")
            r = await run(wizard.undo_plan, c, self._undo)
            self._undo = None
            return r
        if cmd == "live":
            self.live["on"] = bool(msg.get("on", self.live["on"]))
            self.live["interval"] = max(1.0, float(msg.get("interval", self.live["interval"])))
            return self.live
        if cmd == "lrmode":
            c.lrmode = 1 if msg.get("stereo") else 0
            return c.lrmode
        if cmd in ("ports", "connect", "disconnect"):
            if not self.manage_connection:
                raise PermissionError("the MIDI connection is managed in the PC app")
            from .transport import MidiTransport, SimTransport, guess_ports, list_ports
            if cmd == "ports":
                ins, outs = list_ports()
                gi, go = guess_ports(ins, outs)
                return {"inputs": ins, "outputs": outs, "guess": [gi, go]}
            if cmd == "disconnect":
                await run(c.disconnect)
                return True
            if msg.get("sim"):
                tr = SimTransport()
            else:
                ins, outs = list_ports()
                gi, go = guess_ports(ins, outs)
                tr = MidiTransport(msg.get("in") or gi, msg.get("out") or go)
            c.device_id = int(msg.get("device_id", c.device_id))
            await run(c.connect, tr)
            ident = await run(c.discover)
            return {"text": ident.text, "device_id": ident.device_id, "bootloader": ident.bootloader}
        if cmd in ("flash", "write_flash", "send_syx", "raw"):
            raise PermissionError("flashing and raw SysEx are only available on the PC")
        raise ValueError(f"unknown command {cmd!r}")

    async def _poller(self):
        while True:
            await asyncio.sleep(self.live["interval"] if self.live["on"] else 1.0)
            c = self.client
            if not (self.live["on"] and self._clients and c.connected and not c.flashing
                    and c.identity and not c.identity.bootloader and not self.showing_code):
                continue
            try:
                await asyncio.to_thread(c.screenshot)
            except Exception:
                await asyncio.sleep(2)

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
