"""
Command-line helpers (read-only unless stated):

  python -m deqctl.cli ports
  python -m deqctl.cli identify            [--in NAME --out NAME --id N]
  python -m deqctl.cli screenshot out.png
  python -m deqctl.cli presets backup.syx
  python -m deqctl.cli selftest            (no hardware: runs against the simulator)
"""
from __future__ import annotations

import argparse
import sys
import time

from . import protocol as P
from .device import DeviceClient
from .transport import MidiTransport, SimTransport, guess_ports, list_ports


def open_client(a) -> DeviceClient:
    if a.sim:
        tr = SimTransport()
    else:
        ins, outs = list_ports()
        gi, go = guess_ports(ins, outs)
        tr = MidiTransport(a.port_in or gi, a.port_out or go)
    c = DeviceClient(device_id=a.id)
    c.connect(tr)
    print(f"port: {tr.name}")
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(prog="deqctl")
    ap.add_argument("cmd", choices=["ports", "identify", "screenshot", "presets", "selftest"])
    ap.add_argument("path", nargs="?")
    ap.add_argument("--in", dest="port_in")
    ap.add_argument("--out", dest="port_out")
    ap.add_argument("--id", type=int, default=0)
    ap.add_argument("--sim", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "ports":
        ins, outs = list_ports()
        print("inputs: ", ins)
        print("outputs:", outs)
        print("guess:  ", guess_ports(ins, outs))
        return 0
    if a.cmd == "selftest":
        a.sim = True
    c = open_client(a)
    try:
        ident = c.discover()
        print(f"identity: {ident.text!r}  device id {ident.device_id}  bootloader={ident.bootloader}")
        if a.cmd in ("screenshot", "selftest"):
            t = time.time()
            rows = c.screenshot()
            print(f"screenshot: {sum(map(sum, rows))} dark pixels in {time.time() - t:.2f}s")
            if a.path:
                from .logo import rows_to_image
                rows_to_image(rows, scale=3).save(a.path)
                print(f"saved {a.path}")
        if a.cmd in ("presets", "selftest"):
            found = []
            for i in range(65):
                try:
                    found.append(c.read_preset(i, timeout=1.2 if i == 0 else 0.6))
                except TimeoutError:
                    pass
            print(f"presets: {[(p.slot, p.title, p.length) for p in found]}")
            if a.path and a.cmd == "presets":
                with open(a.path, "wb") as f:
                    for p in found:
                        f.write(p.raw)
                print(f"saved {a.path}")
    finally:
        c.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
