from __future__ import annotations

import os
import sys

from PySide6.QtCore import QObject, QSettings, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
                               QStackedWidget, QTextBrowser, QVBoxLayout, QWidget)

from .. import __version__
from ..device import DeviceClient
from ..params import PARAMS
from . import pages, theme
from .widgets import BandSlider, LcdView, ParamControl, confirm, error, run_bg


def set_status(label, kind: str):
    label.setStyleSheet(f"color: {theme.OK if kind == 'ok' else theme.DANGER}; font-weight: 600;")


class Bridge(QObject):
    """Carries DeviceClient events (from MIDI threads) onto the UI thread."""
    event = Signal(str, dict)
    progress = Signal(str, int)
    flash = Signal(dict)
    clients = Signal(int)


def state_path() -> str:
    base = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation) or os.path.expanduser("~")
    return os.path.join(base, "state.json")


def app_icon() -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(theme.BG))
    p.setPen(QColor(theme.ORANGE))
    p.drawRoundedRect(2, 2, 60, 60, 12, 12)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(theme.ORANGE))
    for i, h in enumerate((18, 34, 26, 44, 30, 22)):
        p.drawRect(9 + i * 8, 54 - h, 6, h)
    p.end()
    return QIcon(pm)


class HelpPage(pages.Page):
    title = "HELP"

    def __init__(self, app):
        super().__init__(app)
        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        path = os.path.join(os.path.dirname(pages.ASSETS), "docs", "HELP.md")
        try:
            text = open(path, encoding="utf-8").read()
        except OSError:
            text = "# Help\n\nHELP.md was not found next to the app."
        view.setMarkdown(text)
        view.document().setDefaultStyleSheet(
            f"h1,h2,h3 {{ color: {theme.ORANGE}; }} code {{ color: {theme.ORANGE_HI}; }} a {{ color: {theme.ORANGE_HI}; }}")
        view.setMarkdown(text)
        view.setStyleSheet(f"QTextBrowser {{ background: {theme.PANEL}; border: 1px solid {theme.ORANGE_DEEP};"
                           f" border-radius: 8px; padding: 12px; font-size: 11pt; }}")
        self.view = view
        self.outer.addWidget(view, 1)

    def show_section(self, anchor: str):
        self.view.scrollToAnchor(anchor)


class MainWindow(QMainWindow):
    NAV = [
        ("DEVICE", pages.HomePage), ("DISPLAY", pages.DisplayPage), ("SETUP WIZARD", pages.WizardPage), ("GEQ", pages.GeqPage), ("PEQ", pages.PeqPage), ("DEQ", pages.DeqPage),
        ("WIDTH", pages.WidthPage), ("DYNAMICS", pages.DynPage), ("I/O", pages.IoPage),
        ("FBD", pages.FbdPage), ("BYPASS", pages.BypassPage), ("RTA", pages.RtaPage),
        ("METER", pages.MeterPage), ("MEMORY", pages.MemoryPage), ("UTILITY", pages.UtilityPage),
        ("PRESETS", pages.PresetsPage), ("BOOT LOGO", pages.LogoPage), ("FIRMWARE", pages.FirmwarePage),
        ("REMOTE", pages.RemotePage), ("MIDI LAB", pages.LabPage), ("HELP", HelpPage),
    ]

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"DEQ2496 Control {__version__}")
        self.setWindowIcon(app_icon())
        self.settings = QSettings("PristelAudio", "DEQ2496Control")
        self.client = DeviceClient()
        self.client.load_state(state_path())
        self.bridge = Bridge()
        self.client.add_listener(self._from_client)
        self.bridge.event.connect(self._on_event)
        self.bridge.flash.connect(lambda p: None)
        self.controls: dict[str, list] = {}
        self.stereo_controls = {}
        self._stereo_pending = {}
        self._stereo_timer = QTimer(self)
        self._stereo_timer.setSingleShot(True)
        self._stereo_timer.timeout.connect(self._flush_stereo)
        self._live_hold = 0
        self._shot_busy = False
        self.last_rows = None

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- header: brand, live LCD, status
        header = QWidget()
        header.setObjectName("header")
        header.setAttribute(Qt.WA_StyledBackground, True)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 10, 16, 10)
        brand = QVBoxLayout()
        t = QLabel("ULTRACURVE PRO")
        t.setObjectName("h1")
        st = QLabel("DEQ2496 CONTROL")
        st.setObjectName("h2")
        brand.addWidget(t)
        brand.addWidget(st)
        self.conn_label = QLabel("● Not connected")
        self.conn_label.setObjectName("status_bad")
        brand.addWidget(self.conn_label)
        brand.addStretch(1)
        hl.addLayout(brand)
        hl.addStretch(1)
        self.lcd = LcdView(scale=1.6)
        self.lcd.caption = "OFFLINE"
        self.lcd.setFixedSize(540, 150)
        hl.addWidget(self.lcd)
        live = QVBoxLayout()
        from PySide6.QtWidgets import QCheckBox, QComboBox
        self.live = QCheckBox("Live screen")
        self.live.setChecked(self.settings.value("live", "true") == "true")
        self.live.toggled.connect(lambda on: self.settings.setValue("live", "true" if on else "false"))
        self.rate = QComboBox()
        self.rate.addItems(["1 s", "2 s", "5 s"])
        self.rate.setCurrentText(self.settings.value("live_rate", "2 s"))
        self.rate.currentTextChanged.connect(self._rate)
        live.addWidget(self.live)
        live.addWidget(self.rate)
        live.addWidget(pages.dim("A full screen takes\n~1.2 s over MIDI"))
        live.addStretch(1)
        hl.addLayout(live)
        outer.addWidget(header)

        body = QHBoxLayout()
        body.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(170)
        self.stack = QStackedWidget()
        self.pages = {}
        for name, cls in self.NAV:
            pg = cls(self)
            self.pages[name] = pg
            self.stack.addWidget(pg)
            self.nav.addItem(QListWidgetItem(name))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)
        body.addWidget(self.nav)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)
        self.statusBar().showMessage("Ready. Pick your MIDI ports on the DEVICE page and press Connect.")

        self.bridge.progress.connect(self._progress)
        self.bridge.clients.connect(self.pages["REMOTE"].on_clients)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_screen)
        self._rate(self.rate.currentText())
        self.resize(1360, 900)
        # show cached values
        for k, v in self.client.values.items():
            self._update_controls(k, v)
        self.pages["DEVICE"].dev_id.setValue(self.client.device_id)
        if self.client.lrmode:
            self.pages["DEVICE"].stereo.setChecked(True)

    # ------------------------------------------------------------ registry
    def register(self, ctl):
        self.controls.setdefault(ctl.prm.key, []).append(ctl)
        ctl.changed.connect(self.set_param)

    def register_stereo(self, ctl):
        base = ctl.prm.key[:-2]
        self.stereo_controls.setdefault(base, []).append(ctl)
        ctl.changed.connect(lambda _, raw: self._queue_stereo(base, raw))
        self._refresh_stereo(base)

    def _queue_stereo(self, base, value):
        self._stereo_pending[base] = value
        self._stereo_timer.start(40)

    def _flush_stereo(self):
        pending, self._stereo_pending = self._stereo_pending, {}
        if pending:
            self.apply_stereo(pending)

    def _refresh_stereo(self, base):
        for ctl in self.stereo_controls.get(base, []):
            left = self.client.values.get(base + ".L", ctl.prm.default)
            right = self.client.values.get(base + ".R", ctl.prm.default)
            ctl.set_stereo_values(left, right)

    def _update_controls(self, key, value):
        for c in self.controls.get(key, []):
            c.set_value(value)
        if key.endswith((".L", ".R")):
            self._refresh_stereo(key[:-2])

    def apply_stereo(self, values, on_done=None):
        for base in values:
            self._stereo_pending.pop(base, None)
        if not self.client.connected:
            for base, raw in values.items():
                for side in ("L", "R"):
                    self.set_param(f"{base}.{side}", raw)
            return
        run_bg(self.client.set_stereo_params, values, on_done=on_done, on_error=lambda msg: error(self, msg))

    # ------------------------------------------------------------ actions
    def status(self, text: str):
        self.statusBar().showMessage(text, 8000)

    def require_connection(self) -> bool:
        if self.client.connected:
            return True
        error(self, "Connect to the DEQ2496 first (DEVICE page).")
        return False

    def set_param(self, key: str, raw: int):
        prm = PARAMS[key]
        if prm.danger and self.client.connected:
            if not confirm(self, "Are you sure?", f"{prm.label} → {prm.display(raw)}\n\n{prm.danger}"):
                self._update_controls(key, self.client.values.get(key, prm.default))
                return
        if not self.client.connected:
            self._update_controls(key, raw)
            self.client.values[key] = raw
            self.status("Not connected: change kept locally and not sent")
            return
        self.client.set_param(key, raw)
        if key == "util.midi_ch":
            self.pages["DEVICE"].dev_id.setValue(raw)

    def set_lrmode(self, mode: int):
        self.client.lrmode = mode

    def program_change(self, n: int):
        if self.require_connection():
            self.client.program_change(n)
            self.status(f"Recalled {'initial data' if n == 0 else f'preset {n}'}")

    def connect_device(self, port_in: str, port_out: str, dev_id: int, simulate: bool):
        from ..transport import MidiTransport, SimTransport
        self.client.device_id = dev_id
        if simulate:
            tr = SimTransport()
            tr.sim.device_id = dev_id
        else:
            if not port_in or not port_out:
                error(self, "No MIDI ports found. Plug in the interface and press Refresh ports, "
                            "or tick 'Use simulator'.")
                return
            tr = MidiTransport(port_in, port_out)
            self.settings.setValue("port_in", port_in)
            self.settings.setValue("port_out", port_out)
        try:
            self.client.connect(tr)
        except Exception as e:
            error(self, f"Could not open the MIDI ports: {e}\n\nClose other MIDI programs (e.g. MIDI-OX) and retry.")
            return

        def ok(ident):
            self.status(f"Connected: {ident.text}")
            self.grab_screen()

        def bad(msg):
            self.pages["DEVICE"].ident.setText(
                "Ports open, but the DEQ2496 did not answer. Check both MIDI cables, the device ID, "
                "and that MIDI + SysEx receive are on (UTILITY on the unit).")

        run_bg(self.client.discover, on_done=ok, on_error=bad)

    def disconnect_device(self):
        self.client.save_state(state_path())
        self.client.disconnect()

    def grab_screen(self):
        if not self.client.connected or self._shot_busy or self.client.flashing:
            return
        self._shot_busy = True

        def ok(rows):
            self._shot_busy = False

        def bad(msg):
            self._shot_busy = False
            self.lcd.caption = "NO SCREEN REPLY"
            self.lcd.update()

        run_bg(self.client.screenshot, on_done=ok, on_error=bad)

    def lcd_png(self) -> QImage:
        from .widgets import rows_to_qimage
        img = QImage(320, 80, QImage.Format_ARGB32)
        img.fill(QColor(theme.LCD_BG))
        p = QPainter(img)
        if self.last_rows:
            p.drawImage(0, 0, rows_to_qimage(self.last_rows))
        p.end()
        return img.scaled(960, 240, Qt.IgnoreAspectRatio, Qt.FastTransformation)

    def live_hold(self, on: bool):
        self._live_hold += 1 if on else -1
        self._live_hold = max(0, self._live_hold)

    def _rate(self, text):
        self.settings.setValue("live_rate", text)
        self.timer.start(int(text.split()[0]) * 1000)

    def _poll_screen(self):
        remote = self.pages["REMOTE"].server
        if remote is not None and remote.showing_code:
            return
        if self.live.isChecked() and self.client.connected and not self._live_hold \
                and self.client.identity and not self.client.identity.bootloader:
            self.grab_screen()

    # ------------------------------------------------------------ events
    def _from_client(self, kind, payload):
        if kind == "flash":
            self.bridge.flash.emit(payload)
        self.bridge.event.emit(kind, payload)

    def _on_event(self, kind, p):
        if kind == "param":
            self._update_controls(p["key"], p["value"])
            if p["key"] in ("rta.upper", "rta.upper_mic", "io.rta_input"):
                self.pages["DISPLAY"].sync_level()
            if p.get("source") == "device":
                self.status(f"From unit: {PARAMS[p['key']].label} {PARAMS[p['key']].channel} = {p['display']}")
        elif kind == "screen":
            self.last_rows = p["rows"]
            self.lcd.set_rows(p["rows"])
            self.pages["DEVICE"].big_lcd.set_rows(p["rows"])
            self.pages["DISPLAY"].preview.set_rows(p["rows"])
        elif kind == "identity":
            mode = "BOOTLOADER" if p["bootloader"] else "running"
            txt = f"● {p['text']}  ·  ID {p['device_id']}  ·  {mode}"
            self.conn_label.setText(txt)
            set_status(self.conn_label, "ok")
            d = self.pages["DEVICE"]
            d.ident.setText(f"Connected to {p['text']} (device ID {p['device_id']}, MIDI channel "
                            f"{p['device_id'] + 1}){' — in BOOTLOADER mode' if p['bootloader'] else ''}")
            set_status(d.ident, "ok")
            d.dev_id.setValue(p["device_id"])
            if p["bootloader"]:
                self.lcd.caption = "BOOTLOADER MODE"
                self.lcd.set_rows(None)
        elif kind == "connection":
            d = self.pages["DEVICE"]
            d.connect_btn.setText("Disconnect" if p["connected"] else "Connect")
            if not p["connected"]:
                self.conn_label.setText("● Not connected")
                set_status(self.conn_label, "bad")
                d.ident.setText("Not connected")
                set_status(d.ident, "bad")
                self.lcd.caption = "OFFLINE"
                self.lcd.set_rows(None)
            else:
                self.conn_label.setText(f"● Port open: {p['port']}")
        elif kind == "midi_in":
            self.pages["MIDI LAB"].on_midi("in", p["data"])
        elif kind == "midi_out":
            self.pages["MIDI LAB"].on_midi("out", p["data"])
        elif kind == "error":
            self.status("Error: " + p["message"])
        elif kind == "device_id":
            self.pages["DEVICE"].dev_id.setValue(p["device_id"])

    def _progress(self, what, n):
        if what == "presets":
            self.pages["PRESETS"].on_progress(n)
        elif what == "wizard":
            self.pages["SETUP WIZARD"].on_progress(n)

    def closeEvent(self, e):
        try:
            self.client.save_state(state_path())
            srv = self.pages["REMOTE"].server
            if srv:
                srv.stop()
            self.client.disconnect()
        finally:
            super().closeEvent(e)


def main(argv=None):
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv or sys.argv)
    app.setApplicationName("DEQ2496Control")
    app.setOrganizationName("PristelAudio")
    app.setStyle("Fusion")
    app.setStyleSheet(theme.QSS)
    w = MainWindow()
    w.show()
    if "--simulate" in (argv or sys.argv):
        d = w.pages["DEVICE"]
        d.sim.setChecked(True)
        d.toggle()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
