from deqctl.transport import guess_ports

LINUX = ["Midi Through:Midi Through Port-0 14:0", "XR18:XR18 MIDI 1 24:0"]
UM = "UM-ONE:UM-ONE MIDI 1 28:0"


def test_prefers_um_one():
    assert guess_ports(LINUX + [UM], LINUX + [UM]) == (UM, UM)
    assert guess_ports(LINUX + [UM], LINUX + [UM], strict=True) == (UM, UM)


def test_never_picks_midi_through():
    gi, go = guess_ports(LINUX, LINUX)
    assert "Through" not in gi and "Through" not in go


def test_strict_does_not_fall_back_to_other_devices():
    assert guess_ports(LINUX, LINUX, strict=True) == (None, None)
    assert guess_ports([], [], strict=True) == (None, None)
