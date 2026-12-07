"""
MIDI transports. MidiTransport talks to a real interface through python-rtmidi;
SimTransport talks to the built-in virtual DEQ2496 (deqctl.simulator).

A transport delivers raw MIDI messages (bytes) to a single receiver callback.
SysEx that the Windows MME driver splits into ~1 KB pieces is re-joined here.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from .protocol import SysExAssembler

Receiver = Callable[[bytes], None]


class Transport:
    name = "none"

    def __init__(self):
        self._rx: Receiver | None = None

    def set_receiver(self, cb: Receiver | None):
        self._rx = cb

    def _deliver(self, msg: bytes):
        if self._rx:
            try:
                self._rx(msg)
            except Exception:  # never let a UI error kill the MIDI thread
                import traceback
                traceback.print_exc()

    def open(self):
        pass

    def close(self):
        pass

    def send(self, msg: bytes):
        raise NotImplementedError

    @property
    def is_open(self) -> bool:
        return False


def list_ports() -> tuple[list[str], list[str]]:
    """Return input and output names, or empty lists when MIDI is unavailable."""
    try:
        import rtmidi
    except ImportError:
        return [], []

    mi = mo = None
    try:
        mi = rtmidi.MidiIn()
        mo = rtmidi.MidiOut()
        return mi.get_ports(), mo.get_ports()
    except rtmidi.SystemError:
        return [], []
    finally:
        if mi is not None:
            mi.delete()
        if mo is not None:
            mo.delete()


def guess_ports(ins: list[str], outs: list[str], strict: bool = False) -> tuple[str | None, str | None]:
    """Prefer a Roland UM-ONE (the unit's interface), else the first non-software port.

    strict=True (unattended/headless use) only ever picks a UM-ONE / UM-1, so a server
    never starts probing some other MIDI device on the box (e.g. a mixer); use --in/--out
    for any other interface. Software loopback ports ("Midi Through") are never guessed.
    """
    def usable(n):
        low = n.lower()
        return "microsoft" not in low and "midi through" not in low

    def pick(names):
        names = [n for n in names if usable(n)]
        keys = ("UM-ONE", "UM-1") if strict else ("UM-ONE", "UM-1", "USB MIDI", "MIDI")
        for key in keys:
            for n in names:
                if key.lower() in n.lower():
                    return n
        if strict:
            return None
        return names[0] if names else None
    return pick(ins), pick(outs)


class MidiTransport(Transport):
    def __init__(self, in_name: str, out_name: str):
        super().__init__()
        self.in_name, self.out_name = in_name, out_name
        self.name = f"{in_name} / {out_name}"
        self._in = self._out = None
        self._asm = SysExAssembler()
        self._lock = threading.Lock()

    def open(self):
        import rtmidi
        ins, outs = list_ports()
        if self.in_name not in ins or self.out_name not in outs:
            raise IOError(f"MIDI port not found (in: {self.in_name!r}, out: {self.out_name!r})")
        self._in = rtmidi.MidiIn(queue_size_limit=4096)
        try:  # larger SysEx buffers on Windows MME (python-rtmidi >= 1.5)
            self._in.set_buffer_size(8192, 8)
        except Exception:
            pass
        self._in.ignore_types(sysex=False, timing=True, active_sense=True)
        self._in.open_port(ins.index(self.in_name))
        self._in.set_callback(self._on_rtmidi)
        self._out = rtmidi.MidiOut()
        self._out.open_port(outs.index(self.out_name))

    def _on_rtmidi(self, event, _data=None):
        data, _dt = event
        if not data:
            return
        if data[0] == 0xF0 or (self._asm.buf is not None and data[0] < 0x80) or data[-1] == 0xF7:
            for m in self._asm.feed(data):
                self._deliver(m)
        else:
            self._deliver(bytes(data))

    def send(self, msg: bytes):
        if not self._out:
            raise IOError("MIDI output not open")
        with self._lock:
            self._out.send_message(list(msg))

    def close(self):
        for p in (self._in, self._out):
            if p is not None:
                try:
                    p.close_port()
                    p.delete()
                except Exception:
                    pass
        self._in = self._out = None

    @property
    def is_open(self) -> bool:
        return self._out is not None


class SimTransport(Transport):
    """Loopback to a simulated unit. Emulates 31.25 kbaud wire time and the
    Windows 1 KB SysEx chunking so the real code paths get exercised."""

    def __init__(self, sim=None, realtime: bool = True):
        super().__init__()
        from .simulator import SimulatedDEQ2496
        self.sim = sim or SimulatedDEQ2496()
        self.realtime = realtime
        self.name = "Simulated DEQ2496"
        self._open = False
        self._asm = SysExAssembler()
        self._q: list[bytes] = []
        self._cv = threading.Condition()
        self._thread: threading.Thread | None = None

    def open(self):
        self._open = True
        self.sim.emit = self._from_device
        self._thread = threading.Thread(target=self._pump, daemon=True, name="sim-midi")
        self._thread.start()

    def _from_device(self, msg: bytes):
        with self._cv:
            self._q.append(msg)
            self._cv.notify()

    def _pump(self):
        while self._open:
            with self._cv:
                while self._open and not self._q:
                    self._cv.wait(0.2)
                if not self._open:
                    return
                msg = self._q.pop(0)
            if self.realtime:
                time.sleep(len(msg) / 3125)
            for i in range(0, len(msg), 1024):   # mimic driver chunking
                for m in self._asm.feed(msg[i:i + 1024]):
                    self._deliver(m)

    def send(self, msg: bytes):
        if not self._open:
            raise IOError("not open")
        if self.realtime:
            time.sleep(len(msg) / 3125)
        self.sim.receive(bytes(msg))

    def close(self):
        self._open = False
        with self._cv:
            self._cv.notify_all()

    @property
    def is_open(self) -> bool:
        return self._open
