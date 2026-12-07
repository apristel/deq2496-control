"""
Headless server: runs on a machine with the MIDI interface attached (e.g. a Linux
box) and serves the web UI + API to any browser on the network.

  python -m deqctl.headless                 # auto-picks the UM-ONE, port 8765
  python -m deqctl.headless --sim           # simulator, no hardware
  python -m deqctl.headless --port 8080 --in "UM-ONE:UM-ONE MIDI 1 20:0" --out "..."

The pairing code is printed at start and kept in ~/.config/deq2496-control/token.
Flashing is not available from the web UI.
"""
from __future__ import annotations

import argparse
import os
import secrets
import signal
import sys
import threading
import time

from .api_server import ApiServer, local_ips
from .device import DeviceClient
from .transport import MidiTransport, SimTransport, guess_ports, list_ports

CONF = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "deq2496-control")


def load_token(fresh: bool, chosen: str | None = None) -> str:
    os.makedirs(CONF, exist_ok=True)
    fn = os.path.join(CONF, "token")
    if chosen:
        with open(fn, "w") as f:
            f.write(chosen)
        os.chmod(fn, 0o600)
        return chosen
    if not fresh and os.path.exists(fn):
        t = open(fn).read().strip()
        if t:
            return t
    t = f"{secrets.randbelow(10 ** 6):06d}"
    with open(fn, "w") as f:
        f.write(t)
    os.chmod(fn, 0o600)
    return t


def main(argv=None):
    ap = argparse.ArgumentParser(prog="deqctl.headless")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--sim", action="store_true", help="use the simulator instead of MIDI")
    ap.add_argument("--in", dest="port_in")
    ap.add_argument("--out", dest="port_out")
    ap.add_argument("--id", type=int, default=0)
    ap.add_argument("--new-code", action="store_true", help="generate a new random pairing code")
    ap.add_argument("--set-code", metavar="CODE", help="choose your own pairing code (4-12 digits) and exit")
    ap.add_argument("--show-code", action="store_true", help="print the current pairing code and exit")
    a = ap.parse_args(argv)

    if a.set_code is not None:
        if not (a.set_code.isdigit() and 4 <= len(a.set_code) <= 12):
            print("The code must be 4 to 12 digits.")
            return 2
        load_token(False, a.set_code)
        print(f"Pairing code set to {a.set_code}. Restart the server to use it:"
              f"  systemctl --user restart deq2496-control")
        return 0
    if a.show_code:
        print(f"Pairing code: {load_token(a.new_code)}")
        return 0

    client = DeviceClient(device_id=a.id)
    state = os.path.join(CONF, "state.json")
    client.load_state(state)
    srv = ApiServer(client, a.host, a.port, token=load_token(a.new_code),
                    serve_web=True, manage_connection=True, poll_screen=True)
    srv.start()
    print(f"DEQ2496 Control server on port {a.port}")
    for ip in local_ips() or ["127.0.0.1"]:
        print(f"  open  http://{ip}:{a.port}/")
    print(f"  pairing code: {srv.token}")
    sys.stdout.flush()

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    last_try = 0.0
    while not stop.is_set():
        # keep a connection up: reconnect if the interface was unplugged or not there at start
        if not client.connected and time.time() - last_try > 5:
            last_try = time.time()
            try:
                if a.sim:
                    tr = SimTransport()
                else:
                    ins, outs = list_ports()
                    gi, go = guess_ports(ins, outs, strict=True)
                    pin, pout = a.port_in or gi, a.port_out or go
                    if not pin or not pout:
                        raise IOError("no UM-ONE found (use --in/--out for another interface)")
                    tr = MidiTransport(pin, pout)
                client.connect(tr)
                ident = client.discover()
                print(f"connected: {tr.name} -> {ident.text} (id {ident.device_id})")
            except Exception as e:
                if client.connected:
                    client.disconnect()
                print(f"waiting for the DEQ2496: {e}")
            sys.stdout.flush()
        elif client.connected and not a.sim and time.time() - last_try > 30:
            # detect an unplugged interface
            last_try = time.time()
            ins, outs = list_ports()
            tr = client.transport
            if isinstance(tr, MidiTransport) and (tr.in_name not in ins or tr.out_name not in outs):
                print("MIDI interface gone; will reconnect")
                client.disconnect()
        stop.wait(1.0)
        if int(time.time()) % 60 == 0:
            client.save_state(state)
    client.save_state(state)
    srv.stop()
    client.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
