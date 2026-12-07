from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
                               QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QPushButton,
                               QRadioButton, QScrollArea, QSlider, QSpinBox, QTableWidget, QTableWidgetItem,
                               QTabWidget, QVBoxLayout, QWidget)

from .. import protocol as P
from ..params import GEQ_BANDS, MODULES, PARAMS, params_in
from .widgets import BandSlider, LcdView, ParamControl, confirm, error, run_bg

from . import theme
STATUS = {"ok": f"color: {theme.OK}; font-weight: 600;", "bad": f"color: {theme.DANGER}; font-weight: 600;"}
ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets")


def h1(text):
    l = QLabel(text)
    l.setObjectName("h1")
    return l


def dim(text):
    l = QLabel(text)
    l.setObjectName("dim")
    l.setWordWrap(True)
    return l


def scroll(widget):
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setWidget(widget)
    return s


class Page(QWidget):
    title = ""
    subtitle = ""

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(18, 14, 18, 14)
        self.outer.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(h1(self.title))
        head.addStretch(1)
        self.head = head
        self.outer.addLayout(head)
        if self.subtitle:
            self.outer.addWidget(dim(self.subtitle))

    def ctl(self, key, label=None, compact=False):
        c = ParamControl(PARAMS[key], label, compact)
        self.app.register(c)
        return c

    def show_on_unit(self, module: int):
        b = QPushButton("Show on unit")
        b.setToolTip("Switch the DEQ2496's own screen to this menu")
        b.clicked.connect(lambda: self.app.set_param("menu.select", module))
        self.head.addWidget(b)


# ====================================================================== generic module pages

class ModulePage(Page):
    """Builds rows from the parameter table. Left/right pairs share a row."""

    prefix = ""
    module = 0
    skip: tuple = ()

    def __init__(self, app):
        super().__init__(app)
        if self.module != 127:
            self.show_on_unit(self.module)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(4)
        has_lr = any(p.channel for p in params_in(self.prefix))
        if has_lr:
            for col, t in ((1, "LEFT"), (2, "RIGHT")):
                l = QLabel(t)
                l.setObjectName("h2")
                grid.addWidget(l, 0, col)
        row = 1
        done = set()
        for p in params_in(self.prefix):
            if p.key in done or any(p.key.startswith(s) for s in self.skip):
                continue
            if p.channel:
                base = p.key.rsplit(".", 1)[0]
                l, r = PARAMS.get(base + ".L"), PARAMS.get(base + ".R")
                lab = QLabel(p.label)
                grid.addWidget(lab, row, 0)
                for col, q in ((1, l), (2, r)):
                    if q:
                        grid.addWidget(self.ctl(q.key, ""), row, col)
                        done.add(q.key)
            else:
                c = self.ctl(p.key)
                grid.addWidget(c, row, 0, 1, 3 if has_lr else 1)
                done.add(p.key)
            row += 1
        grid.setRowStretch(row, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        self.outer.addWidget(scroll(body), 1)


class WidthPage(ModulePage):
    title, prefix, module = "STEREO WIDTH", "width.", 3
    subtitle = "Stereo image: asymmetry, width, rotation, bass trim and shuffle."


class DynPage(ModulePage):
    title, prefix, module = "DYNAMICS", "dyn.", 4
    subtitle = "Compressor / expander and limiter, per channel."


class IoPage(ModulePage):
    title, prefix, module = "I/O", "io.", 5
    subtitle = "Inputs, clock, digital output, dither and delay. Labels marked in tooltips are estimated."


class FbdPage(ModulePage):
    title, prefix, module = "FEEDBACK DESTROYER", "fbd.", 6


class BypassPage(ModulePage):
    title, prefix, module = "BYPASS", "byp.", 7
    subtitle = "Bypass individual modules per channel, or the hardware relay."


class UtilityPage(ModulePage):
    title, prefix, module = "UTILITY", "util.", 8
    subtitle = ("Settings marked ⚠ can stop the unit listening to this app (it will ask first). "
                "If that happens, re-enable MIDI / SysEx on the unit under UTILITY.")


class RtaPage(ModulePage):
    title, prefix, module = "RTA", "rta.", 9


class MeterPage(ModulePage):
    title, prefix, module = "METER", "meter.", 12


class MemoryPage(ModulePage):
    title, prefix, module = "MEMORY", "mem.", 11
    subtitle = "The unit's MEMORY page settings. Preset backup and restore live on the Presets page."


# ====================================================================== GEQ

class GeqPage(Page):
    title = "GRAPHIC EQ"
    subtitle = "31 bands per channel, ±15 dB. Double-click a fader to reset it to 0 dB."

    def __init__(self, app):
        super().__init__(app)
        self.show_on_unit(0)
        top = QHBoxLayout()
        top.addWidget(self.ctl("geq.mode"))
        top.addWidget(self.ctl("geq.offset.L"))
        top.addWidget(self.ctl("geq.offset.R"))
        self.outer.addLayout(top)
        tabs = QTabWidget()
        for ch in ("L", "R"):
            w = QWidget()
            v = QVBoxLayout(w)
            bands = QHBoxLayout()
            bands.setSpacing(2)
            for i in range(31):
                s = BandSlider(PARAMS[f"geq.gain.{i + 1}.{ch}"])
                self.app.register(s)
                bands.addWidget(s)
            v.addLayout(bands, 1)
            tools = QHBoxLayout()
            flat = QPushButton("Flat")
            flat.clicked.connect(lambda _=False, c=ch: self.flat(c))
            other = "R" if ch == "L" else "L"
            copy = QPushButton(f"Copy {ch} → {other}")
            copy.clicked.connect(lambda _=False, a=ch, b=other: self.copy(a, b))
            tools.addWidget(flat)
            tools.addWidget(copy)
            tools.addStretch(1)
            v.addLayout(tools)
            tabs.addTab(w, "LEFT" if ch == "L" else "RIGHT")
        self.outer.addWidget(tabs, 1)

    def flat(self, ch):
        for i in range(31):
            self.app.set_param(f"geq.gain.{i + 1}.{ch}", 30)

    def copy(self, a, b):
        for i in range(31):
            v = self.app.client.values.get(f"geq.gain.{i + 1}.{a}", 30)
            self.app.set_param(f"geq.gain.{i + 1}.{b}", v)


# ====================================================================== PEQ / DEQ

class FilterBankPage(Page):
    prefix = ""
    count = 10
    rows: list = []
    module = 1

    def __init__(self, app):
        super().__init__(app)
        self.show_on_unit(self.module)
        tabs = QTabWidget()
        for ch in ("L", "R"):
            body = QWidget()
            g = QGridLayout(body)
            g.setHorizontalSpacing(10)
            for col in range(self.count):
                t = QLabel(f"{col + 1}")
                t.setObjectName("h2")
                t.setAlignment(Qt.AlignCenter)
                g.addWidget(t, 0, col + 1)
            for r, (name, label) in enumerate(self.rows, start=1):
                lab = QLabel(label)
                g.addWidget(lab, r, 0)
                for col in range(self.count):
                    key = f"{self.prefix}.{name}.{col + 1}.{ch}"
                    c = self.ctl(key, "", compact=True)
                    if isinstance(c.w, QSlider):
                        c.w.setMinimumWidth(70)
                        c.value.setMinimumWidth(0)
                        c.value.setAlignment(Qt.AlignCenter)
                    else:
                        c.w.setMinimumWidth(70)
                    g.addWidget(c, r, col + 1)
            g.setRowStretch(len(self.rows) + 1, 1)
            tabs.addTab(scroll(body), "LEFT" if ch == "L" else "RIGHT")
        self.outer.addWidget(tabs, 1)
        extra = QHBoxLayout()
        for p in params_in(self.prefix + "."):
            if not p.channel:
                extra.addWidget(self.ctl(p.key))
        self.outer.addLayout(extra)


class PeqPage(FilterBankPage):
    title = "PARAMETRIC EQ"
    subtitle = "10 fully parametric filters per channel. Frequency in 1/60-octave steps; gain +15 to -60 dB."
    prefix, count, module = "peq", 10, 1
    rows = [("mode", "Mode"), ("freq", "Frequency"), ("gain", "Gain"), ("bw", "Bandwidth / type")]


class DeqPage(FilterBankPage):
    title = "DYNAMIC EQ"
    subtitle = "3 dynamic EQ bands per channel."
    prefix, count, module = "deq", 3, 2
    rows = [("filter", "Filter type"), ("freq", "Frequency"), ("bw", "Bandwidth"), ("thresh", "Threshold"),
            ("ratio", "Ratio"), ("attack", "Attack"), ("release", "Release"), ("mgain", "Make-up gain")]


# ====================================================================== HOME / CONNECTION

class HomePage(Page):
    title = "DEVICE"
    subtitle = "Connect to the DEQ2496 through your MIDI interface (MIDI OUT → unit IN, unit OUT → MIDI IN)."

    def __init__(self, app):
        super().__init__(app)
        conn = QGroupBox("CONNECTION")
        g = QGridLayout(conn)
        self.in_box, self.out_box = QComboBox(), QComboBox()
        self.in_box.setMinimumWidth(240)
        self.out_box.setMinimumWidth(240)
        self.refresh_btn = QPushButton("Refresh ports")
        self.refresh_btn.clicked.connect(self.refresh_ports)
        self.dev_id = QSpinBox()
        self.dev_id.setRange(0, 15)
        self.dev_id.setPrefix("ID ")
        self.dev_id.setToolTip("Device ID = the unit's MIDI channel minus 1 (channel 1 = ID 0)")
        self.sim = QCheckBox("Use simulator (no hardware)")
        self.connect_btn = QPushButton("Connect")
        self.connect_btn.setObjectName("primary")
        self.connect_btn.clicked.connect(self.toggle)
        g.addWidget(QLabel("MIDI in (from unit)"), 0, 0)
        g.addWidget(self.in_box, 0, 1)
        g.addWidget(QLabel("MIDI out (to unit)"), 1, 0)
        g.addWidget(self.out_box, 1, 1)
        g.addWidget(self.refresh_btn, 0, 2)
        g.addWidget(self.dev_id, 1, 2)
        g.addWidget(self.sim, 2, 1)
        g.addWidget(self.connect_btn, 2, 2)
        self.ident = QLabel("Not connected")
        self.ident.setObjectName("status_bad")
        g.addWidget(self.ident, 3, 0, 1, 3)
        self.outer.addWidget(conn)

        unit = QGroupBox("UNIT")
        u = QGridLayout(unit)
        u.addWidget(QLabel("Channel mode for edits"), 0, 0)
        self.dual = QRadioButton("Dual mono")
        self.stereo = QRadioButton("Stereo (linked)")
        self.dual.setChecked(True)
        self.dual.toggled.connect(lambda on: self.app.set_lrmode(0 if on else 1))
        u.addWidget(self.dual, 0, 1)
        u.addWidget(self.stereo, 0, 2)
        u.addWidget(QLabel("Recall preset"), 1, 0)
        self.preset = QSpinBox()
        self.preset.setRange(0, 64)
        self.preset.setSpecialValueText("Initial data")
        u.addWidget(self.preset, 1, 1)
        rec = QPushButton("Recall")
        rec.clicked.connect(lambda: self.app.program_change(self.preset.value()))
        u.addWidget(rec, 1, 2)
        u.addWidget(QLabel("Show menu on unit"), 2, 0)
        menus = QHBoxLayout()
        for mod in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12):
            b = QPushButton(MODULES[mod])
            b.setObjectName("nav_small")
            b.clicked.connect(lambda _=False, m=mod: self.app.set_param("menu.select", m))
            menus.addWidget(b)
        menus.addStretch(1)
        u.addLayout(menus, 2, 1, 1, 3)
        self.outer.addWidget(unit)

        shot = QGroupBox("SCREEN")
        s = QHBoxLayout(shot)
        self.big_lcd = LcdView(scale=3)
        self.big_lcd.caption = "CONNECT TO SEE THE UNIT'S SCREEN"
        s.addWidget(self.big_lcd, 1)
        side = QVBoxLayout()
        grab = QPushButton("Grab screen")
        grab.clicked.connect(self.app.grab_screen)
        save = QPushButton("Save as PNG…")
        save.clicked.connect(self.save_png)
        copy = QPushButton("Copy")
        copy.clicked.connect(self.copy_png)
        side.addWidget(grab)
        side.addWidget(save)
        side.addWidget(copy)
        side.addStretch(1)
        s.addLayout(side)
        self.outer.addWidget(shot, 1)
        self.refresh_ports()

    def refresh_ports(self):
        from ..transport import guess_ports, list_ports
        ins, outs = list_ports()
        keep_in, keep_out = self.app.settings.value("port_in", ""), self.app.settings.value("port_out", "")
        self.in_box.clear()
        self.out_box.clear()
        self.in_box.addItems(ins)
        self.out_box.addItems(outs)
        gi, go = guess_ports(ins, outs)
        self.in_box.setCurrentText(keep_in if keep_in in ins else (gi or ""))
        self.out_box.setCurrentText(keep_out if keep_out in outs else (go or ""))
        if not ins and not outs:
            self.sim.setChecked(True)

    def toggle(self):
        if self.app.client.connected:
            self.app.disconnect_device()
        else:
            self.app.connect_device(self.in_box.currentText(), self.out_box.currentText(),
                                    self.dev_id.value(), self.sim.isChecked())

    def save_png(self):
        img = self.big_lcd.image()
        if img is None:
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Save screenshot", f"deq2496-{time.strftime('%Y%m%d-%H%M%S')}.png",
                                            "PNG (*.png)")
        if fn:
            self.app.lcd_png().save(fn)

    def copy_png(self):
        if self.big_lcd.image() is not None:
            QGuiApplication.clipboard().setImage(self.app.lcd_png())


# ====================================================================== PRESETS

class PresetsPage(Page):
    title = "PRESETS"
    subtitle = ("Back up and restore presets as .syx files. Slot 0 is the current edit buffer. "
                "Firmware 2.5 cuts preset names to 10 characters when reading.")

    def __init__(self, app):
        super().__init__(app)
        bar = QHBoxLayout()
        self.scan_btn = QPushButton("Read all from unit")
        self.scan_btn.setObjectName("primary")
        self.scan_btn.clicked.connect(self.scan)
        self.backup_btn = QPushButton("Save backup (.syx)…")
        self.backup_btn.clicked.connect(self.save_backup)
        self.load_btn = QPushButton("Open backup…")
        self.load_btn.clicked.connect(self.open_backup)
        for b in (self.scan_btn, self.backup_btn, self.load_btn):
            bar.addWidget(b)
        bar.addStretch(1)
        self.outer.addLayout(bar)
        self.table = QTableWidget(65, 4)
        self.table.setHorizontalHeaderLabels(["Slot", "Name", "Size", "Source"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        for i in range(65):
            self.table.setItem(i, 0, QTableWidgetItem("Edit buffer" if i == 0 else str(i)))
        self.outer.addWidget(self.table, 1)
        act = QHBoxLayout()
        recall = QPushButton("Recall selected on unit")
        recall.clicked.connect(self.recall)
        write = QPushButton("Write selected to slot…")
        write.setObjectName("danger")
        write.clicked.connect(self.write_to_slot)
        self.slot = QSpinBox()
        self.slot.setRange(0, 64)
        self.slot.setSpecialValueText("Edit buffer")
        act.addWidget(recall)
        act.addStretch(1)
        act.addWidget(QLabel("Target"))
        act.addWidget(self.slot)
        act.addWidget(write)
        self.outer.addLayout(act)
        self.progress = QProgressBar()
        self.progress.setRange(0, 65)
        self.progress.hide()
        self.outer.addWidget(self.progress)
        self.presets: dict[int, P.Preset] = {}
        self.sources: dict[int, str] = {}

    def _show(self):
        for i in range(65):
            p = self.presets.get(i)
            self.table.setItem(i, 1, QTableWidgetItem(p.title if p else ""))
            self.table.setItem(i, 2, QTableWidgetItem(f"{p.length} B" if p else "—"))
            self.table.setItem(i, 3, QTableWidgetItem(self.sources.get(i, "")))

    def scan(self):
        if not self.app.require_connection():
            return
        self.scan_btn.setEnabled(False)
        self.progress.show()
        self.app.live_hold(True)

        def work():
            out = {}
            for i in range(65):
                try:
                    out[i] = self.app.client.read_preset(i, timeout=1.5 if i == 0 else 1.0)
                except TimeoutError:
                    pass
                self.app.bridge.progress.emit("presets", i + 1)
            return out

        def done(res):
            self.scan_btn.setEnabled(True)
            self.progress.hide()
            self.app.live_hold(False)
            self.presets = res
            self.sources = {i: "unit" for i in res}
            self._show()
            self.app.status(f"Read {len(res)} preset(s) from the unit")

        def fail(msg):
            self.scan_btn.setEnabled(True)
            self.progress.hide()
            self.app.live_hold(False)
            error(self, msg)

        run_bg(work, on_done=done, on_error=fail)

    def on_progress(self, n):
        self.progress.setValue(n)

    def save_backup(self):
        if not self.presets:
            error(self, "Nothing to save yet. Read the presets from the unit first.")
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Save preset backup",
                                            f"deq2496-presets-{time.strftime('%Y%m%d-%H%M')}.syx", "SysEx (*.syx)")
        if fn:
            with open(fn, "wb") as f:
                for i in sorted(self.presets):
                    f.write(self.presets[i].raw)
            self.app.status(f"Saved {len(self.presets)} preset(s) to {fn}")

    def open_backup(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Open preset backup", "", "SysEx (*.syx);;All files (*)")
        if not fn:
            return
        raw = open(fn, "rb").read()
        n = 0
        for m in P.iter_sysex(raw):
            p = P.parse(m)
            if p and p.command == P.CMD_WRITE_PRESET:
                pr = P.parse_preset(p)
                self.presets[pr.slot] = pr
                self.sources[pr.slot] = os.path.basename(fn)
                n += 1
        self._show()
        self.app.status(f"Loaded {n} preset(s) from {fn}")

    def _selected(self):
        r = self.table.currentRow()
        return r if r >= 0 else None

    def recall(self):
        r = self._selected()
        if r is not None and self.app.require_connection():
            self.app.program_change(r)

    def write_to_slot(self):
        r = self._selected()
        if r is None or r not in self.presets:
            error(self, "Select a preset that has data (read from the unit or opened from a file).")
            return
        target = self.slot.value()
        what = "the edit buffer" if target == 0 else f"preset slot {target}"
        if not confirm(self, "Write preset", f"Overwrite {what} on the DEQ2496 with “{self.presets[r].title}”?"):
            return
        if self.app.require_connection():
            try:
                self.app.client.write_preset(self.presets[r], target)
                self.app.status(f"Wrote preset to {what}")
            except Exception as e:
                error(self, str(e))


# ====================================================================== FLASH: shared dialog

class FlashDialog(QDialog):
    def __init__(self, app, messages: list[bytes], what: str, summary: str):
        super().__init__(app)
        self.app, self.messages = app, messages
        self.setWindowTitle(f"Flash {what}")
        self.setMinimumWidth(560)
        self.cancel_ev = threading.Event()
        self.running = False
        v = QVBoxLayout(self)
        v.addWidget(h1(f"FLASH {what.upper()}"))
        v.addWidget(dim(summary))
        steps = QLabel(
            "1. Power the DEQ2496 off.\n"
            "2. Hold UTILITY and switch it on. Keep holding until the screen says BOOTLOADER.\n"
            "3. Wait here until the bootloader is detected, then press Start.\n"
            "After it finishes, power-cycle the unit normally.")
        steps.setWordWrap(True)
        v.addWidget(steps)
        self.state = QLabel("Looking for the bootloader…")
        self.state.setObjectName("status_bad")
        v.addWidget(self.state)
        self.ack = QCheckBox("I understand this rewrites part of the unit's flash memory. "
                             "(The bootloader is never touched, so it can always be redone.)")
        self.ack.setChecked(False)
        v.addWidget(self.ack)
        row = QHBoxLayout()
        row.addWidget(QLabel("Pause between messages"))
        self.delay = QSpinBox()
        self.delay.setRange(0, 300)
        self.delay.setValue(30)
        self.delay.setSuffix(" ms")
        self.delay.setToolTip("Raise this if the unit misses blocks (some USB-MIDI adapters need 60-120 ms)")
        row.addWidget(self.delay)
        row.addStretch(1)
        v.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setRange(0, max(1, sum(1 for m in messages if P.decode_flash_message(m).num != P.MSG_BLOCK)))
        v.addWidget(self.bar)
        self.log = QPlainTextEdit()
        self.log.setObjectName("mono")
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(120)
        v.addWidget(self.log)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.start = QPushButton("Start")
        self.start.setObjectName("primary")
        self.start.setEnabled(False)
        self.start.clicked.connect(self.go)
        self.close_btn = QPushButton("Cancel")
        self.close_btn.clicked.connect(self.cancel)
        btns.addWidget(self.close_btn)
        btns.addWidget(self.start)
        v.addLayout(btns)
        self.boot = False
        self.ack.toggled.connect(self._update)
        self.app.live_hold(True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1500)
        self._polling = False
        self.poll()
        self.app.bridge.flash.connect(self._flash_event)

    def _update(self):
        self.start.setEnabled(self.boot and self.ack.isChecked() and not self.running)

    def poll(self):
        if self._polling or self.running or not self.app.client.connected:
            return
        self._polling = True

        def ok(ident):
            self._polling = False
            self.boot = ident.bootloader
            self.state.setText(("Bootloader detected: " if self.boot else "Unit is running normally: ") + ident.text
                               + ("" if self.boot else "  (power on holding UTILITY)"))
            self.state.setStyleSheet(STATUS["ok"])
            self._update()

        def bad(msg):
            self._polling = False
            self.boot = False
            self.state.setText("No answer from the unit (it may be booting)…")
            self._update()

        run_bg(self.app.client.identify, 1.0, on_done=ok, on_error=bad)

    def go(self):
        self.running = True
        self.timer.stop()
        self._update()
        self.ack.setEnabled(False)
        self.close_btn.setText("Stop")
        delay = self.delay.value() / 1000

        def work():
            self.app.client.flash(self.messages, cancel=self.cancel_ev, delay=delay)

        def ok(_):
            self.running = False
            self.state.setText("Done. Power-cycle the DEQ2496 to start it normally.")
            self.state.setStyleSheet(STATUS["ok"])
            self.close_btn.setText("Close")

        def bad(msg):
            self.running = False
            self.state.setText(f"Stopped: {msg}")
            self.close_btn.setText("Close")
            self.log.appendPlainText("The bootloader is untouched. Power-cycle with UTILITY held and try again.")

        run_bg(work, on_done=ok, on_error=bad)

    def _flash_event(self, payload: dict):
        st = payload.get("state")
        if st == "progress":
            self.bar.setValue(payload["done"])
            if payload["done"] % 16 == 0:
                self.log.appendPlainText(f"block 0x{payload['address'] & ~0xFFF:05X} written and acknowledged")
        elif st == "error":
            self.log.appendPlainText("ERROR: " + payload.get("message", ""))
        elif st == "done":
            self.log.appendPlainText("All blocks written.")

    def cancel(self):
        if self.running:
            self.cancel_ev.set()
            return
        self.reject()

    def done(self, r):
        self.timer.stop()
        try:
            self.app.bridge.flash.disconnect(self._flash_event)
        except Exception:
            pass
        self.app.live_hold(False)
        super().done(r)


# ====================================================================== FLASH: boot logo

class LogoPage(Page):
    title = "BOOT LOGO"
    subtitle = ("Design the 320×80 picture the unit shows while it starts. Black pixels are drawn. "
                "Only the logo area (0x7E000) is written.")

    def __init__(self, app):
        super().__init__(app)
        from PIL import Image
        self.Image = Image
        self.src = None
        self.rows = None
        lay = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("Designs"))
        self.gallery = QListWidget()
        self.gallery.setMaximumWidth(260)
        from PySide6.QtCore import QSize
        self.gallery.setIconSize(QSize(160, 40))
        logos = os.path.join(ASSETS, "bootlogos")
        for f in sorted(os.listdir(logos)) if os.path.isdir(logos) else []:
            if f.lower().endswith(".png"):
                it = QListWidgetItem(f.replace("bootlogo-", "").replace(".png", "").replace("-", " ").title())
                it.setData(Qt.UserRole, os.path.join(logos, f))
                from .widgets import pixmap_from_pil
                from PySide6.QtGui import QIcon
                th = Image.open(os.path.join(logos, f)).convert("L").resize((160, 40))
                it.setIcon(QIcon(pixmap_from_pil(th)))
                self.gallery.addItem(it)
        self.gallery.currentItemChanged.connect(lambda it, _: it and self.load(it.data(Qt.UserRole)))
        left.addWidget(self.gallery, 1)
        openb = QPushButton("Open image…")
        openb.clicked.connect(self.open)
        left.addWidget(openb)
        lay.addLayout(left)
        right = QVBoxLayout()
        self.preview = LcdView(scale=3)
        self.preview.caption = "PICK A DESIGN OR OPEN AN IMAGE"
        right.addWidget(self.preview, 1)
        opts = QGroupBox("CONVERSION")
        o = QGridLayout(opts)
        self.fit = QComboBox()
        self.fit.addItems(["fit", "fill", "stretch"])
        self.thr = QSlider(Qt.Horizontal)
        self.thr.setRange(1, 254)
        self.thr.setValue(128)
        self.inv = QCheckBox("Invert")
        self.dith = QCheckBox("Dither (photos)")
        for w in (self.fit,):
            w.currentIndexChanged.connect(self.render)
        self.thr.valueChanged.connect(self.render)
        self.inv.toggled.connect(self.render)
        self.dith.toggled.connect(self.render)
        o.addWidget(QLabel("Scaling"), 0, 0)
        o.addWidget(self.fit, 0, 1)
        o.addWidget(QLabel("Threshold"), 1, 0)
        o.addWidget(self.thr, 1, 1)
        o.addWidget(self.inv, 0, 2)
        o.addWidget(self.dith, 1, 2)
        right.addWidget(opts)
        msg = QHBoxLayout()
        msg.addWidget(QLabel("LCD text while flashing"))
        self.msg1 = QLineEdit("FLASHING BOOT LOGO")
        self.msg2 = QLineEdit("NEW LOGO FLASHED - POWER CYCLE")
        msg.addWidget(self.msg1)
        msg.addWidget(self.msg2)
        right.addLayout(msg)
        act = QHBoxLayout()
        savep = QPushButton("Save PNG…")
        savep.clicked.connect(self.save_png)
        saves = QPushButton("Save .syx…")
        saves.clicked.connect(self.save_syx)
        flash = QPushButton("Flash to unit…")
        flash.setObjectName("primary")
        flash.clicked.connect(self.flash)
        act.addWidget(savep)
        act.addWidget(saves)
        act.addStretch(1)
        act.addWidget(flash)
        right.addLayout(act)
        lay.addLayout(right, 1)
        self.outer.addLayout(lay, 1)

    def load(self, path):
        try:
            self.src = self.Image.open(path)
            self.src.load()
        except Exception as e:
            error(self, f"Could not open image: {e}")
            return
        self.render()

    def open(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Open image", "", "Images (*.png *.bmp *.jpg *.jpeg *.gif)")
        if fn:
            self.gallery.clearSelection()
            self.load(fn)

    def render(self):
        if self.src is None:
            return
        from ..logo import image_to_rows
        self.rows = image_to_rows(self.src, fit=self.fit.currentText(), threshold=self.thr.value(),
                                  invert=self.inv.isChecked(), dither=self.dith.isChecked())
        self.preview.set_rows(self.rows)

    def _messages(self):
        return P.encode_flash(P.logo_from_rows(self.rows), P.LOGO_ADDRESS,
                              (self.msg1.text().strip(), self.msg2.text().strip()), self.app.client.device_id)

    def save_png(self):
        if not self.rows:
            return
        from ..logo import rows_to_image
        fn, _ = QFileDialog.getSaveFileName(self, "Save logo", "bootlogo.png", "PNG (*.png)")
        if fn:
            rows_to_image(self.rows).convert("1").save(fn)

    def save_syx(self):
        if not self.rows:
            return
        fn, _ = QFileDialog.getSaveFileName(self, "Save logo SysEx", "bootlogo.syx", "SysEx (*.syx)")
        if fn:
            with open(fn, "wb") as f:
                f.write(b"".join(self._messages()))
            self.app.status(f"Wrote {fn}")

    def flash(self):
        if not self.rows:
            error(self, "Pick a design or open an image first.")
            return
        if not self.app.require_connection():
            return
        FlashDialog(self.app, self._messages(), "boot logo",
                    "Writes one 4 KB block at 0x7E000 (the logo area). The original Behringer logo is not "
                    "in any official firmware file, so keep a copy of anything you want back.").exec()


# ====================================================================== FLASH: firmware .syx

class FirmwarePage(Page):
    title = "FIRMWARE"
    subtitle = ("Inspect and send firmware .syx files (e.g. the official DEQ2496 2.5 update). Files are fully "
                "decoded first; anything that would write the bootloader (0x0000-0x3FFF) is refused.")

    def __init__(self, app):
        super().__init__(app)
        bar = QHBoxLayout()
        openb = QPushButton("Open .syx…")
        openb.setObjectName("primary")
        openb.clicked.connect(self.open)
        self.export = QPushButton("Export decoded image…")
        self.export.setEnabled(False)
        self.export.clicked.connect(self.export_bin)
        self.send = QPushButton("Send to unit…")
        self.send.setEnabled(False)
        self.send.clicked.connect(self.flash)
        bar.addWidget(openb)
        bar.addWidget(self.export)
        bar.addStretch(1)
        bar.addWidget(self.send)
        self.outer.addLayout(bar)
        self.info = QPlainTextEdit()
        self.info.setObjectName("mono")
        self.info.setReadOnly(True)
        self.outer.addWidget(self.info, 1)
        lcd = QGroupBox("LCD MESSAGE TEST")
        l = QHBoxLayout(lcd)
        self.msg = QLineEdit("HELLO FROM DEQ2496 CONTROL")
        b = QPushButton("Show on unit")
        b.setToolTip("Sends the firmware-update 'message' block (0xFF00). Nothing is written to flash.")
        b.clicked.connect(self.lcd)
        l.addWidget(self.msg, 1)
        l.addWidget(b)
        self.outer.addWidget(lcd)
        self.fw = None
        self.msgs = []

    def open(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Open firmware", "", "SysEx (*.syx);;All files (*)")
        if not fn:
            return
        raw = open(fn, "rb").read()
        info, msgs = P.inspect_syx(raw)
        self.fw, self.msgs, self.name = info, msgs, os.path.basename(fn)
        import hashlib
        text = [f"{self.name}  ({len(raw):,} bytes, sha256 {hashlib.sha256(raw).hexdigest()[:16]}…)", "",
                info.summary()]
        if 4 in info.blocks:
            app = P.xor(P.KEY_FW_APP, info.blocks[4])
            sig = app[0x1C:0x20]
            text.append(f"\nApplication header signature: {sig!r}")
        bad = info.touches_bootloader or info.checksum_errors or info.incomplete_blocks or not info.blocks
        if info.other_messages:
            text.append(f"\n{info.other_messages} non-flash SysEx message(s) in the file will be skipped.")
        self.info.setPlainText("\n".join(text))
        self.send.setEnabled(not bad)
        self.export.setEnabled(bool(info.blocks))

    def export_bin(self):
        fn, _ = QFileDialog.getSaveFileName(self, "Export flash image", "flash.bin", "Binary (*.bin)")
        if fn:
            img = bytearray(b"\xFF" * P.FLASH_SIZE)
            for b, d in self.fw.blocks.items():
                img[b << 12:(b + 1) << 12] = d
            open(fn, "wb").write(img)

    def flash(self):
        if not self.app.require_connection():
            return
        flash_msgs = [m for m in self.msgs if P.decode_flash_message(m)]
        try:
            for m in flash_msgs:
                P.check_flash_message_safe(m)
        except P.UnsafeFlashError as e:
            error(self, f"Refusing to send this file: {e}")
            return
        FlashDialog(self.app, flash_msgs, "firmware", self.fw.summary() +
                    "\n\nAn application update takes about 5 minutes. If it is interrupted, just run it again "
                    "from the bootloader.").exec()

    def lcd(self):
        if self.app.require_connection():
            try:
                self.app.client.set_lcd_message(self.msg.text())
            except Exception as e:
                error(self, str(e))


# ====================================================================== REMOTE API

class RemotePage(Page):
    title = "REMOTE"
    subtitle = ("Let a phone or tablet on your network control the unit through this PC. "
                "Remote clients can change parameters and recall presets, but can never flash.")

    def __init__(self, app):
        super().__init__(app)
        box = QGroupBox("NETWORK API")
        g = QGridLayout(box)
        self.enable = QPushButton("Start server")
        self.enable.setCheckable(True)
        self.enable.toggled.connect(self.toggle)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(app.settings.value("api_port", 8765)))
        self.code = QLabel("—")
        self.code.setObjectName("h1")
        self.addr = QLabel("—")
        self.addr.setObjectName("value")
        self.addr.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.clients = QLabel("0 clients")
        newcode = QPushButton("New code")
        newcode.clicked.connect(self.new_code)
        g.addWidget(QLabel("Port"), 0, 0)
        g.addWidget(self.port, 0, 1)
        g.addWidget(self.enable, 0, 2)
        g.addWidget(QLabel("Pairing code"), 1, 0)
        g.addWidget(self.code, 1, 1)
        g.addWidget(newcode, 1, 2)
        g.addWidget(QLabel("Address"), 2, 0)
        g.addWidget(self.addr, 2, 1, 1, 2)
        g.addWidget(self.clients, 3, 1)
        self.outer.addWidget(box)
        self.outer.addWidget(dim("Protocol: WebSocket at ws://<address>:<port>, JSON messages. "
                                 "See docs/API.md in the app folder. Windows Firewall will ask to allow "
                                 "the app the first time the server starts."))
        self.outer.addStretch(1)
        self.server = None

    def toggle(self, on):
        from ..api_server import ApiServer, local_ips
        if on:
            self.server = ApiServer(self.app.client, port=self.port.value(),
                                    token=self.app.settings.value("api_token") or None)
            self.server.on_clients_changed = lambda n: self.app.bridge.clients.emit(n)
            try:
                self.server.start()
            except OSError as e:
                error(self, f"Could not start the server: {e}")
                self.enable.setChecked(False)
                return
            self.app.settings.setValue("api_token", self.server.token)
            self.app.settings.setValue("api_port", self.port.value())
            self.code.setText(self.server.token)
            self.addr.setText("   ".join(f"ws://{ip}:{self.port.value()}" for ip in local_ips()) or "(no network)")
            self.enable.setText("Stop server")
            self.port.setEnabled(False)
        else:
            if self.server:
                self.server.stop()
            self.server = None
            self.enable.setText("Start server")
            self.port.setEnabled(True)
            self.addr.setText("—")

    def new_code(self):
        import secrets
        tok = f"{secrets.randbelow(10 ** 6):06d}"
        self.app.settings.setValue("api_token", tok)
        if self.server:
            self.server.token = tok
        self.code.setText(tok)

    def on_clients(self, n):
        self.clients.setText(f"{n} client{'s' if n != 1 else ''} connected")


# ====================================================================== LAB

class LabPage(Page):
    title = "MIDI LAB"
    subtitle = ("MIDI monitor, raw SysEx sender and an edit-buffer diff tool for mapping the preset format. "
                "Raw sends pass the same bootloader guard as everything else.")

    def __init__(self, app):
        super().__init__(app)
        tabs = QTabWidget()
        mon = QWidget()
        mv = QVBoxLayout(mon)
        self.log = QPlainTextEdit()
        self.log.setObjectName("mono")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        mv.addWidget(self.log, 1)
        row = QHBoxLayout()
        self.show_out = QCheckBox("Show outgoing")
        self.show_out.setChecked(True)
        self.pause = QCheckBox("Pause")
        clear = QPushButton("Clear")
        clear.clicked.connect(self.log.clear)
        row.addWidget(self.show_out)
        row.addWidget(self.pause)
        row.addStretch(1)
        row.addWidget(clear)
        mv.addLayout(row)
        send = QHBoxLayout()
        self.raw = QLineEdit("F0 00 20 32 00 12 01 F7")
        sb = QPushButton("Send")
        sb.clicked.connect(self.send_raw)
        send.addWidget(QLabel("Raw"))
        send.addWidget(self.raw, 1)
        send.addWidget(sb)
        mv.addLayout(send)
        tabs.addTab(mon, "MONITOR")

        diff = QWidget()
        dv = QVBoxLayout(diff)
        dv.addWidget(dim("Read the edit buffer, change one thing on the unit (or in this app), read it again: "
                         "the bytes that changed show where that setting lives in a preset."))
        b = QHBoxLayout()
        self.a_btn = QPushButton("Read A")
        self.b_btn = QPushButton("Read B")
        self.a_btn.clicked.connect(lambda: self.snap("A"))
        self.b_btn.clicked.connect(lambda: self.snap("B"))
        b.addWidget(self.a_btn)
        b.addWidget(self.b_btn)
        b.addStretch(1)
        dv.addLayout(b)
        self.diff_out = QPlainTextEdit()
        self.diff_out.setObjectName("mono")
        self.diff_out.setReadOnly(True)
        dv.addWidget(self.diff_out, 1)
        tabs.addTab(diff, "PRESET DIFF")
        self.outer.addWidget(tabs, 1)
        self.snaps = {}

    def on_midi(self, direction, hexdata):
        if self.pause.isChecked() or (direction == "out" and not self.show_out.isChecked()):
            return
        short = hexdata if len(hexdata) < 150 else hexdata[:140] + f" … ({(len(hexdata) + 1) // 3} bytes)"
        name = ""
        b = bytes.fromhex(hexdata.replace(" ", "")[:16]) if hexdata else b""
        if len(b) >= 7 and b[0] == 0xF0:
            name = P.COMMAND_NAMES.get(b[6], "")
        self.log.appendPlainText(f"{time.strftime('%H:%M:%S')} {'→' if direction == 'out' else '←'} "
                                 f"{name:<14} {short}")

    def send_raw(self):
        if not self.app.require_connection():
            return
        try:
            data = bytes.fromhex(self.raw.text().replace(",", " ").replace("0x", ""))
            self.app.client.send_raw(data)
        except Exception as e:
            error(self, str(e))

    def snap(self, which):
        if not self.app.require_connection():
            return

        def ok(p):
            self.snaps[which] = p
            self.diff_out.appendPlainText(f"{which}: {p.length} bytes")
            if "A" in self.snaps and "B" in self.snaps:
                a, b = self.snaps["A"].data, self.snaps["B"].data
                diffs = [(i, a[i] if i < len(a) else None, b[i] if i < len(b) else None)
                         for i in range(max(len(a), len(b))) if (a[i:i + 1] != b[i:i + 1])]
                self.diff_out.appendPlainText(f"{len(diffs)} byte(s) differ:")
                for i, x, y in diffs[:200]:
                    self.diff_out.appendPlainText(f"  offset {i:4d} (0x{i:03X}): {x} -> {y}")

        run_bg(self.app.client.read_preset, 0, on_done=ok, on_error=lambda m: error(self, m))


# ====================================================================== SETUP WIZARD

class WizardPage(Page):
    title = "SETUP WIZARD"
    subtitle = ("Answer a few questions about how you use the DEQ2496. You'll see every change before "
                "anything is sent, and you can undo it afterwards.")

    def __init__(self, app):
        super().__init__(app)
        from .. import wizard as W
        self.W = W
        self.answers: dict = {"purpose": "hifi"}
        self.undo = None
        self.plan = None
        body = QHBoxLayout()
        self.form_host = QWidget()
        self.form = QVBoxLayout(self.form_host)
        self.form.setAlignment(Qt.AlignTop)
        left = scroll(self.form_host)
        left.setMinimumWidth(520)
        body.addWidget(left, 1)
        right = QVBoxLayout()
        self.plan_title = QLabel("")
        self.plan_title.setObjectName("h2")
        self.plan_title.setWordWrap(True)
        right.addWidget(self.plan_title)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Setting", "New value", "Why"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self.table, 2)
        self.manual = QPlainTextEdit()
        self.manual.setReadOnly(True)
        self.manual.setMaximumHeight(170)
        right.addWidget(QLabel("Then, on the unit itself:"))
        right.addWidget(self.manual, 1)
        self.bar = QProgressBar()
        self.bar.hide()
        right.addWidget(self.bar)
        act = QHBoxLayout()
        self.undo_btn = QPushButton("Undo wizard")
        self.undo_btn.setEnabled(False)
        self.undo_btn.clicked.connect(self.do_undo)
        self.apply_btn = QPushButton("Apply to unit")
        self.apply_btn.setObjectName("primary")
        self.apply_btn.clicked.connect(self.do_apply)
        act.addWidget(self.undo_btn)
        act.addStretch(1)
        act.addWidget(self.apply_btn)
        right.addLayout(act)
        body.addLayout(right, 1)
        self.outer.addLayout(body, 1)
        self.rebuild()

    # -- form
    def rebuild(self):
        while self.form.count():
            it = self.form.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for q in self.W.visible_questions(self.answers):
            box = QGroupBox()
            v = QVBoxLayout(box)
            t = QLabel(q["text"])
            t.setObjectName("h2")
            t.setWordWrap(True)
            v.addWidget(t)
            if q.get("help"):
                v.addWidget(dim(q["help"]))
            qid = q["id"]
            if q["kind"] == "choice":
                cur = self.answers.setdefault(qid, q["choices"][0]["value"])
                for ch in q["choices"]:
                    rb = QRadioButton(ch["label"])
                    rb.setChecked(ch["value"] == cur)
                    rb.toggled.connect(lambda on, qid=qid, val=ch["value"]: on and self.answer(qid, val))
                    v.addWidget(rb)
                    if ch.get("help"):
                        h = dim("      " + ch["help"])
                        v.addWidget(h)
            elif q["kind"] == "bool":
                cur = self.answers.setdefault(qid, q.get("default", False))
                row = QHBoxLayout()
                for label, val in (("Yes", True), ("No", False)):
                    rb = QRadioButton(label)
                    rb.setChecked(cur == val)
                    rb.toggled.connect(lambda on, qid=qid, val=val: on and self.answer(qid, val))
                    row.addWidget(rb)
                row.addStretch(1)
                v.addLayout(row)
            elif q["kind"] == "distance":
                cur = self.answers.setdefault(qid, {"left": 0, "right": 0, "unit": "ft"})
                row = QHBoxLayout()
                for side in ("left", "right"):
                    row.addWidget(QLabel(side.title()))
                    sp = QLineEdit(str(cur[side] or ""))
                    sp.setPlaceholderText("e.g. 9.5")
                    sp.setMaximumWidth(80)
                    sp.textChanged.connect(lambda t, s=side: self._dist(s, t))
                    row.addWidget(sp)
                unit = QComboBox()
                unit.addItems(["ft", "m"])
                unit.setCurrentText(cur["unit"])
                unit.currentTextChanged.connect(lambda t: self._dist("unit", t))
                row.addWidget(unit)
                row.addStretch(1)
                v.addLayout(row)
            self.form.addWidget(box)
        self.form.addStretch(1)
        self.preview()

    def _dist(self, field, text):
        d = self.answers.setdefault("distance", {"left": 0, "right": 0, "unit": "ft"})
        if field == "unit":
            d["unit"] = text
        else:
            try:
                d[field] = float(text) if text.strip() else 0
            except ValueError:
                return
        self.preview()

    def answer(self, qid, val):
        changed = self.answers.get(qid) != val
        self.answers[qid] = val
        if qid == "purpose" and changed:
            QTimer.singleShot(0, self.rebuild)
        else:
            self.preview()

    # -- plan
    def preview(self):
        self.plan = self.W.build_plan(self.answers)
        self.plan_title.setText(f"{self.plan.title}: {self.plan.summary}  ({len(self.plan.steps)} changes)")
        steps = self.plan.steps
        # collapse the 62 "flat" GEQ rows for readability
        rows = [(r["label"], r["display"], r["why"]) for r in self.W.summarize(steps)]
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, t in enumerate(r):
                self.table.setItem(i, j, QTableWidgetItem(t))
        self.table.resizeColumnsToContents()
        self.manual.setPlainText("\n\n".join("• " + m for m in self.plan.manual))

    def do_apply(self):
        if not self.app.require_connection() or not self.plan:
            return
        if not confirm(self, "Apply setup", f"Send {len(self.plan.steps)} changes to the DEQ2496?\n\n"
                       "The current settings are read first so you can undo.", danger=False):
            return
        self.apply_btn.setEnabled(False)
        self.bar.setRange(0, len(self.plan.steps))
        self.bar.show()
        self.app.live_hold(True)
        plan = self.plan

        def work():
            return self.W.apply_plan(self.app.client, plan,
                                     progress=lambda d, t: self.app.bridge.progress.emit("wizard", d))

        def ok(undo):
            self.undo = undo
            self.apply_btn.setEnabled(True)
            self.undo_btn.setEnabled(True)
            self.bar.hide()
            self.app.live_hold(False)
            snap = "with a snapshot for undo" if undo.get("preset") is not None else \
                "(the unit didn't return a snapshot; undo will re-send previously known values)"
            self.app.status(f"Wizard applied {len(plan.steps)} changes {snap}")
            self.app.grab_screen()

        def bad(msg):
            self.apply_btn.setEnabled(True)
            self.bar.hide()
            self.app.live_hold(False)
            error(self, msg)

        run_bg(work, on_done=ok, on_error=bad)

    def on_progress(self, n):
        self.bar.setValue(n)

    def do_undo(self):
        if not self.undo or not self.app.require_connection():
            return
        if confirm(self, "Undo", "Put the unit back the way it was before the wizard?", danger=False):
            try:
                msg = self.W.undo_plan(self.app.client, self.undo)
                self.app.status("Undo: " + msg)
                self.undo_btn.setEnabled(False)
            except Exception as e:
                error(self, str(e))
