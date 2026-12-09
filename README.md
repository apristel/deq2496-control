# DEQ2496 Control

A Windows desktop app for the **Behringer Ultracurve Pro DEQ2496** (V2 hardware, firmware 2.x), in an
orange-on-black look that matches the unit's LCD.

* **Setup wizard**: answer a few plain questions (hi-fi, subwoofer, live PA, studio, voice, ham radio SSB/eSSB,
  measuring) and get a reviewed list of changes, applied in one go with an undo snapshot.
* **Web UI / headless server**: run `python -m deqctl.headless` on any machine with the MIDI interface
  (e.g. a Linux box) and control the unit from any browser or phone on your network. The desktop app's
  REMOTE page serves the same web UI.
* **Every parameter Behringer exposes over MIDI**: GEQ (31 bands × 2), PEQ (10 filters × 2), DEQ, stereo width,
  dynamics and limiter, I/O and delay, feedback destroyer, bypass, RTA, meters, memory and utility settings.
  Changes made on the unit's front panel come back into the app when the unit sends them.
* **Live LCD mirror** of the unit's screen, plus save/copy screenshots and remote menu navigation.
* **Presets**: read all 64 slots + edit buffer, back up and restore as `.syx`, recall by program change.
* **Boot logo studio**: six bundled designs or any image, live preview, flash via the bootloader.
* **Firmware tool**: decode/inspect official `.syx` updates and send them with per-block acknowledgement.
* **Remote API**: WebSocket + JSON on the LAN for a future Android app (see `docs/API.md`).
* **MIDI lab**: monitor, raw SysEx, preset-diff tool for mapping the preset format.
* **Simulator**: a virtual DEQ2496 so everything can be tried without hardware.
* **Help**: plain-language guide to every DEQ2496 feature (`docs/HELP.md`, also inside the app).

## Screenshots

All captured against the built-in simulator.

![Graphic EQ](docs/screenshots/geq.png)

| Setup wizard | Parametric EQ |
|---|---|
| ![Setup wizard](docs/screenshots/setup-wizard.png) | ![Parametric EQ](docs/screenshots/peq.png) |
| **Dynamics** | **Presets** |
| ![Dynamics](docs/screenshots/dynamics.png) | ![Presets](docs/screenshots/presets.png) |
| **Boot logo studio** | **MIDI lab** |
| ![Boot logo studio](docs/screenshots/boot-logo.png) | ![MIDI lab](docs/screenshots/midi-lab.png) |

Web UI (served by the headless server or the REMOTE page), in a desktop browser and on a phone:

| Desktop browser | Phone |
|---|---|
| ![Web UI](docs/screenshots/web-desktop.png) | <img src="docs/screenshots/web-phone.png" alt="Web UI on a phone" width="300"> |

## Safety

Flash addresses `0x0000-0x3FFF` hold the bootloader, the only thing that can't be recovered over MIDI.
The encoder refuses that range, and every outgoing message passes a second check in
`DeviceClient.send_raw` that decodes flash writes and blocks anything below `0x4000`. Flashing also requires
the unit to identify as being in bootloader mode, and waits for the unit's acknowledgement after each 4 KB block.
The network API cannot flash at all.

## Run

Windows, Python 3.11+:

```
run.bat                 # first run creates .venv and installs requirements
run.bat --simulate      # start connected to the simulator
build.ps1               # stand-alone dist\DEQ2496Control\DEQ2496Control.exe (PyInstaller)
python -m deqctl.headless [--sim] [--port 8765]   # web server, no desktop UI (Linux: ./install-linux.sh)
python -m deqctl.cli ports | identify | screenshot shot.png | presets backup.syx | selftest
python -m pytest tests
```

## Layout

```
deqctl/protocol.py    SysEx framing, 7/8 coding, firmware ciphers, screenshot and logo formats
deqctl/params.py      parameter map (Behringer "DEQ2496 MIDI SysEx Implementation" V1.4)
deqctl/transport.py   python-rtmidi transport (re-joins Windows' 1 KB SysEx chunks), simulator transport
deqctl/device.py      thread-safe client used by the UI and the API; all safety checks live here
deqctl/simulator.py   virtual DEQ2496
deqctl/api_server.py  LAN WebSocket API + web UI host
deqctl/headless.py    headless server (auto-reconnects to the interface)
deqctl/wizard.py      setup wizard: questions -> reviewed plan -> apply / undo
deqctl/web/           browser UI (vanilla JS, mobile-friendly)
deqctl/gui/           PySide6 UI
```

## Credits

Firmware-update protocol and ciphers reverse-engineered by Adam Nielsen (Malvineous) in
[behringerctl](https://github.com/Malvineous/behringerctl) (GPL-3.0); this is an independent Python
re-implementation, so this project is GPL-3.0 as well. Parameter map from Behringer's official
MIDI SysEx implementation document (2004).
