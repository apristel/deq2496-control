import os
import sys
import threading
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from deqctl import protocol as P                     # noqa: E402
from deqctl.device import DeviceClient, DeviceError   # noqa: E402
from deqctl.params import PARAMS                       # noqa: E402
from deqctl.simulator import SimulatedDEQ2496          # noqa: E402
from deqctl.transport import SimTransport, list_ports              # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def client(bootloader=False):
    sim = SimulatedDEQ2496(bootloader=bootloader)
    c = DeviceClient()
    c.connect(SimTransport(sim, realtime=False))
    return c, sim



@pytest.mark.parametrize("failed_port", ["MidiIn", "MidiOut"])
def test_list_ports_without_midi_backend(monkeypatch, failed_port):
    class MidiSystemError(Exception):
        pass

    def unavailable():
        raise MidiSystemError("MIDI sequencer unavailable")

    closed = []
    rtmidi = SimpleNamespace(
        MidiIn=lambda: SimpleNamespace(delete=lambda: closed.append("MidiIn")),
        MidiOut=lambda: SimpleNamespace(delete=lambda: closed.append("MidiOut")),
        SystemError=MidiSystemError,
    )
    setattr(rtmidi, failed_port, unavailable)
    monkeypatch.setitem(sys.modules, "rtmidi", rtmidi)

    assert list_ports() == ([], [])
    assert closed == (["MidiIn"] if failed_port == "MidiOut" else [])


def test_seven_eight_roundtrip():
    data = bytes(range(256)) * 3
    enc = P.seven_eight_encode(data)
    assert all(b < 0x80 for b in enc)
    assert P.seven_eight_decode(enc)[:len(data)] == data


def test_refuses_bootloader():
    with pytest.raises(P.UnsafeFlashError):
        P.encode_flash(b"\0" * 4096, 0x3000)
    with pytest.raises(P.UnsafeFlashError):
        P.pack_subblock(0x3F, b"\0" * 256)
    # hand-craft a bootloader write by bypassing pack_subblock and make sure the gate catches it
    body = bytes([0x00, 0x10, P.checksum_tz(b"\0" * 256)]) + b"\0" * 256
    evil = P.build(P.CMD_WRITE_FLASH, P.seven_eight_encode(P.xor(P.KEY_FW_BLOCK, body)))
    with pytest.raises(P.UnsafeFlashError):
        P.check_flash_message_safe(evil)
    c, sim = client(bootloader=True)
    with pytest.raises(P.UnsafeFlashError):
        c.send_raw(evil)
    assert sim.violations == []


def test_logo_encode_matches_flashed_raw():
    """The .raw that was successfully flashed to Adam's unit must be reproduced from the PNG."""
    from PIL import Image
    from deqctl.logo import image_to_rows
    raw_path = "/mnt/project-files/deq2496/bootscreens/bootlogo-3-eq-bars.raw"
    if not os.path.exists(raw_path):
        pytest.skip("project raw not available")
    rows = image_to_rows(Image.open(os.path.join(ROOT, "assets/bootlogos/bootlogo-3-eq-bars.png")))
    assert P.logo_from_rows(rows) == open(raw_path, "rb").read()


def test_identify_and_screen():
    c, sim = client()
    ident = c.identify()
    assert ident.text == "DEQ2496 V 2.5" and not ident.bootloader
    rows = c.screenshot()
    assert len(rows) == 80 and len(rows[0]) == 320
    assert rows == [r[:320] for r in sim.render()][:79] + [rows[79]]  # last row short (2.5 bug)


def test_param_write_reaches_sim():
    c, sim = client()
    c.set_param("peq.freq.3.R", 457, immediate=True)
    c.set_param("geq.gain.17.L", 12, immediate=True)
    assert sim.values["peq.freq.3.R"] == 457
    assert sim.values["geq.gain.17.L"] == 12
    # coalesced background sending
    for v in range(0, 60):
        c.set_param("geq.gain.1.R", v)
    import time
    time.sleep(0.3)
    assert sim.values["geq.gain.1.R"] == 59


def test_incoming_knob_updates_cache():
    c, sim = client()
    got = threading.Event()
    c.add_listener(lambda k, p: got.set() if k == "param" and p["key"] == "dyn.lim_thresh.L" else None)
    sim.turn("dyn.lim_thresh.L", 123)
    assert got.wait(2)
    assert c.values["dyn.lim_thresh.L"] == 123


def test_presets():
    c, sim = client()
    p0 = c.read_preset(0)
    assert p0.length == 337 and p0.title == "INITIAL DATA"
    with pytest.raises(TimeoutError):
        c.read_preset(5, timeout=0.3)
    c.write_preset(p0, 7)
    import time
    time.sleep(0.1)
    assert sim.presets[7] == sim.presets[0]


def test_logo_flash_end_to_end():
    c, sim = client(bootloader=True)
    rows = [[(x // 8 + y // 8) % 2 for x in range(320)] for y in range(80)]
    logo = P.logo_from_rows(rows)
    msgs = P.encode_flash(logo, P.LOGO_ADDRESS, ("FLASHING LOGO", "LOGO DONE"))
    prog = []
    c.flash(msgs, progress=lambda d, t, a: prog.append(d), delay=0)
    assert sim.violations == []
    assert sim.logo_rows() == rows
    assert prog[-1] == 16
    assert sim.lcd_text == "LOGO DONE"


def test_flash_needs_bootloader():
    c, sim = client(bootloader=False)
    msgs = P.encode_flash(b"\0" * 3200, P.LOGO_ADDRESS)
    with pytest.raises(DeviceError):
        c.flash(msgs, delay=0)


def test_inspect_syx_roundtrip():
    app = bytes((i * 7) & 0xFF for i in range(0x3000))
    msgs = P.encode_flash(app, 0x4000, ("START", "END"))
    info, allm = P.inspect_syx(b"".join(msgs))
    assert info.checksum_errors == 0 and not info.touches_bootloader
    assert info.ranges == [(0x4000, 0x7000)]
    assert P.xor(P.KEY_FW_APP, b"".join(info.blocks[b] for b in (4, 5, 6))) == app
    assert [t for _, t in info.messages] == ["START", "END"]


def test_param_table_sane():
    seen = set()
    for p in PARAMS.values():
        assert (p.module, p.offset) not in seen, p.key
        seen.add((p.module, p.offset))
        assert p.lo <= p.default <= p.hi, p.key
        if p.choices:
            assert len(p.choices) == p.hi - p.lo + 1, p.key
        assert p.display(p.lo) and p.display(p.hi)
    assert PARAMS["peq.freq.10.R"].offset == 61
    assert PARAMS["deq.release.3.R"].offset == 43
    assert PARAMS["geq.gain.31.R"].offset == 64
