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
from ..eq_profiles import CATALOG
from ..module_presets import MODULE_PRESETS
from ..params import BYPASS_MODULES, DISPLAY_VIEWS, GEQ_BANDS, MODULES, PARAMS, params_in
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

    def channel_ctl(self, base, channel, label=None, compact=False):
        if channel != "S":
            return self.ctl(f"{base}.{channel}", label, compact)
        ctl = ParamControl(PARAMS[f"{base}.L"], label, compact=compact)
        self.app.register_stereo(ctl)
        return ctl

    def add_eq_profiles(self, prefix):
        profiles = CATALOG[prefix]
        replace = {
            "geq": "This replaces all 31 Graphic EQ bands on each side.",
            "peq": "This replaces the Parametric EQ filter setup on both sides, including any filters used for feedback.",
            "deq": "This replaces the active Dynamic EQ filters on both sides.",
        }
        profile = QComboBox()
        profile.addItems([p["name"] for p in profiles])
        preview = dim("")
        source = dim("")
        source.setOpenExternalLinks(True)
        apply = QPushButton("Apply to both")
        row = QHBoxLayout()
        row.addWidget(QLabel("EQ starting curve"))
        row.addWidget(profile)
        row.addWidget(apply)
        row.addStretch(1)
        self.outer.addLayout(row)
        self.outer.addWidget(preview)
        self.outer.addWidget(source)

        def show_curve(index):
            curve = profiles[index]
            detail = " · ".join(curve["preview"])
            hint = ("Use the gain-reduction meter. Lower the threshold if loud notes never trigger it."
                    if prefix == "deq" else "")
            preview.setText("\n".join(part for part in (curve["description"], detail, hint) if part))
            url = curve.get("source")
            source.setVisible(bool(url))
            if url:
                source.setText(f'<a href="{url}">EQ Masters source</a> · 10 bands mapped to 31')

        def apply_curve():
            if not self.app.require_connection():
                return
            curve = profiles[profile.currentIndex()]
            if confirm(self, "Apply starting curve", f"Apply {curve['name']} to both channels? {replace[prefix]}",
                       danger=False):
                self.app.apply_stereo(curve["values"], lambda _: self.app.status(f"Applied {curve['name']} to both channels"))

        profile.currentIndexChanged.connect(show_curve)
        apply.clicked.connect(apply_curve)
        show_curve(0)

    def add_module_switches(self, prefix):
        modules = {
            "geq": (("geq", "Graphic EQ"),),
            "peq": (("peq", "Parametric EQ"),),
            "deq": (("deq", "Dynamic EQ"),),
            "width": (("width", "Stereo width"),),
            "dyn": (("dyn", "Dynamics"), ("limit", "Limiter settings")),
            "fbd": (("search", "Feedback search"), ("peq", "Shared PEQ and feedback filters")),
        }[prefix]
        box = QGroupBox()
        layout = QGridLayout(box)
        buttons = {}
        known = {}
        status = dim("")
        read = QPushButton("Read bypass from unit")

        def reflect(busy=False):
            read.setDisabled(busy)
            for (module, enabled), button in buttons.items():
                button.setDisabled(busy)
                button.setChecked(known.get(module) is enabled)

        def command(module=None, enabled=None):
            if not self.app.require_connection():
                reflect()
                return
            reflect(True)
            status.setText("Checking the DEQ2496…")

            def verified(result):
                for identifier, _ in modules:
                    if identifier != "search":
                        bypassed = result["modules"].get(identifier)
                        known[identifier] = None if bypassed is None else not bypassed
                if result["active"] is True:
                    status.setText("Whole-unit bypass is on.")
                elif result["active"] is None:
                    status.setText("Check the unit’s BYPASS display in Dual Mono.")
                else:
                    status.setText("Verified on the unit.")
                reflect()

            def feedback_sent(_result):
                known["search"] = enabled
                status.setText("Feedback search on." if enabled else "Feedback search off. Existing cuts can remain.")
                reflect()

            def failed(message):
                if module:
                    known.pop(module, None)
                status.setText(message)
                reflect()

            if module == "search":
                run_bg(self.app.client.set_stereo_params, {"fbd.active": int(enabled)},
                       on_done=feedback_sent, on_error=failed)
            elif module:
                run_bg(self.app.client.set_stereo_bypass, not enabled, module, on_done=verified, on_error=failed)
            else:
                run_bg(self.app.client.read_bypass_status, on_done=verified, on_error=failed)

        for row, (module, label) in enumerate(modules):
            layout.addWidget(QLabel(label), row, 0)
            for column, enabled in enumerate((True, False), 1):
                button = QPushButton("On" if enabled else "Off")
                button.setAccessibleName(f"{label} {'on' if enabled else 'off'}")
                button.setCheckable(True)
                button.clicked.connect(lambda _, m=module, state=enabled: command(m, state))
                layout.addWidget(button, row, column)
                buttons[module, enabled] = button
        note_row = len(modules)
        if prefix == "fbd":
            layout.addWidget(dim("Search off stops detecting new feedback. Turn the shared filters off to skip "
                                 "existing feedback cuts and Parametric EQ."), note_row, 0, 1, 3)
        elif prefix == "dyn":
            layout.addWidget(dim("Dynamics switches the compressor or expander. The limiter has a separate switch."),
                             note_row, 0, 1, 3)
        elif prefix == "peq":
            layout.addWidget(dim("This also switches any feedback cuts in the shared PEQ slots."),
                             note_row, 0, 1, 3)
        layout.addWidget(status, note_row + 1, 0, 1, 3)
        read.clicked.connect(lambda _: command())
        layout.addWidget(read, note_row + 2, 0, 1, 3, Qt.AlignLeft)
        self.outer.addWidget(box)

    def add_module_presets(self, module):
        presets = list(MODULE_PRESETS[module].items())
        select = QComboBox()
        select.addItems([preset["name"] for _, preset in presets])
        preview = dim("")
        apply = QPushButton("Apply preset")
        row = QHBoxLayout()
        row.addWidget(QLabel("Starting preset"))
        row.addWidget(select)
        row.addWidget(apply)
        row.addStretch(1)
        self.outer.addLayout(row)
        self.outer.addWidget(preview)

        def show(index):
            preset = presets[index][1]
            preview.setText(preset["description"] + "\n" + preset["preview"])

        def apply_preset():
            if not self.app.require_connection():
                return
            select.setEnabled(False)
            apply.setEnabled(False)

            def finish():
                select.setEnabled(True)
                apply.setEnabled(True)

            def done(name):
                finish()
                self.app.status(f"Applied {name}.")

            def failed(message):
                finish()
                error(self, message)

            run_bg(self.app.client.apply_module_preset, module, presets[select.currentIndex()][0],
                   on_done=done, on_error=failed)

        select.currentIndexChanged.connect(show)
        apply.clicked.connect(apply_preset)
        show(0)

    def show_on_unit(self, module: int):
        b = QPushButton("Show on unit")
        b.setToolTip("Switch the DEQ2496's own screen to this menu")
        b.clicked.connect(lambda: self.app.set_param("menu.select", module))
        self.head.addWidget(b)


# ====================================================================== generic module pages

CHANNEL_TABS = (("L", "LEFT"), ("S", "STEREO"), ("R", "RIGHT"))


class ModulePage(Page):
    """Show shared controls above tabs for paired parameters."""

    prefix = ""
    module = 0
    skip: tuple = ()
    default_channel = 0

    def __init__(self, app):
        super().__init__(app)
        if self.module != 127:
            self.show_on_unit(self.module)
        module = self.prefix.rstrip(".")
        if module in MODULE_PRESETS:
            self.add_module_switches(module)
            self.add_module_presets(module)
        params = [p for p in params_in(self.prefix) if not any(p.key.startswith(k) for k in self.skip)]
        keys = {p.key for p in params}
        paired = [p for p in params if p.channel == "L" and p.key[:-1] + "R" in keys]
        paired_keys = {p.key[:-1] + side for p in paired for side in ("L", "R")}
        common = QWidget()
        layout = QVBoxLayout(common)
        for p in params:
            if p.key not in paired_keys:
                layout.addWidget(self.ctl(p.key))
        layout.addStretch(1)
        if not paired:
            self.outer.addWidget(scroll(common), 1)
            return
        if layout.count() > 1:
            self.outer.addWidget(common)
        tabs = QTabWidget()
        for channel, label in CHANNEL_TABS:
            tabs.addTab(self.channel_panel(paired, channel), label)
        tabs.setCurrentIndex(self.default_channel)
        self.outer.addWidget(tabs, 1)

    def channel_panel(self, paired, channel):
        body = QWidget()
        layout = QVBoxLayout(body)
        for p in paired:
            layout.addWidget(self.channel_ctl(p.key[:-2], channel, p.label.removesuffix(" L")))
        layout.addStretch(1)
        return scroll(body)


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
    default_channel = 1

    def channel_panel(self, paired, channel):
        if channel != "S":
            return super().channel_panel([p for p in paired if not p.key.startswith("byp.width.")], channel)
        body = QWidget()
        layout = QVBoxLayout(body)
        status = dim("Choose a setting or read the current state from the unit.")
        layout.addWidget(status)
        grid = QGridLayout()
        layout.addLayout(grid)
        buttons = []
        current = None

        def set_buttons(busy=False):
            read.setDisabled(busy)
            for module, active, button in buttons:
                value = None if current is None else (current["active"] if module is None
                                                       else current["modules"].get(module))
                button.setChecked(value is active)
                button.setDisabled(busy or (current is not None and current["active"] is None)
                                   or (module is not None and current is not None and current["active"] is True))

        def update(module=None, active=None):
            if not self.app.require_connection():
                set_buttons()
                return
            set_buttons(True)
            status.setText("Checking the DEQ2496…")

            def ok(result):
                nonlocal current
                current = result
                if current["active"] is None:
                    status.setText("Use the Left and Right tabs in Dual Mono.")
                elif current["active"]:
                    status.setText("Whole-unit bypass is on. Turn it off to compare individual modules.")
                else:
                    status.setText("Current settings verified from the DEQ2496 display.")
                set_buttons()

            def failed(message):
                nonlocal current
                current = None
                status.setText(message)
                set_buttons()

            if active is None:
                run_bg(self.app.client.read_bypass_status, on_done=ok, on_error=failed)
            else:
                run_bg(self.app.client.set_stereo_bypass, active, module, on_done=ok, on_error=failed)

        labels = ("Graphic EQ", "Parametric EQ", "Dynamic EQ", "Dynamics", "Stereo Width", "Limiter")
        for row, (module, name) in enumerate([(None, "Whole unit"), *zip(BYPASS_MODULES, labels)]):
            grid.addWidget(QLabel(name), row, 0)
            for col, active in enumerate((False, True), 1):
                button = QPushButton("Bypass on" if active else "Bypass off")
                button.setCheckable(True)
                button.clicked.connect(lambda _, m=module, a=active: update(m, a))
                buttons.append((module, active, button))
                grid.addWidget(button, row, col)
        read = QPushButton("Read from unit")
        read.clicked.connect(lambda _: update())
        layout.addWidget(read, 0, Qt.AlignLeft)
        layout.addStretch(1)
        set_buttons()
        return scroll(body)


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
        self.outer.addLayout(top)
        self.add_module_switches("geq")
        self.add_eq_profiles("geq")
        tabs = QTabWidget()
        for ch, label in CHANNEL_TABS:
            w = QWidget()
            v = QVBoxLayout(w)
            v.addWidget(self.channel_ctl("geq.offset", ch, "Gain offset"))
            bands = QHBoxLayout()
            bands.setSpacing(2)
            for i in range(31):
                slider = BandSlider(PARAMS[f"geq.gain.{i + 1}.{ch if ch != 'S' else 'L'}"])
                (self.app.register_stereo if ch == "S" else self.app.register)(slider)
                bands.addWidget(slider)
            v.addLayout(bands, 1)
            tools = QHBoxLayout()
            flat = QPushButton("Flat")
            flat.clicked.connect(lambda _=False, c=ch: self.flat(c))
            tools.addWidget(flat)
            if ch != "S":
                other = "R" if ch == "L" else "L"
                copy = QPushButton(f"Copy {ch} → {other}")
                copy.clicked.connect(lambda _=False, a=ch, b=other: self.copy(a, b))
                tools.addWidget(copy)
            tools.addStretch(1)
            v.addLayout(tools)
            tabs.addTab(w, label)
        self.outer.addWidget(tabs, 1)

    def flat(self, ch):
        if ch == "S":
            self.app.apply_stereo({f"geq.gain.{i + 1}": 30 for i in range(31)})
            return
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
        self.add_module_switches(self.prefix)
        self.add_eq_profiles(self.prefix)
        tabs = QTabWidget()
        for ch, tab_label in CHANNEL_TABS:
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
                    base = f"{self.prefix}.{name}.{col + 1}"
                    c = self.channel_ctl(base, ch, "", compact=True)
                    if isinstance(c.w, QSlider):
                        c.w.setMinimumWidth(70)
                        c.value.setMinimumWidth(0)
                        c.value.setAlignment(Qt.AlignCenter)
                    else:
                        c.w.setMinimumWidth(70)
                    g.addWidget(c, r, col + 1)
            g.setRowStretch(len(self.rows) + 1, 1)
            tabs.addTab(scroll(body), tab_label)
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

class DisplayPage(Page):
    title = "DISPLAY"

    def __init__(self, app):
        super().__init__(app)
        controls = QHBoxLayout()
        self.buttons = {}
        self.selected = None
        for group in ("RTA", "Meters"):
            box = QGroupBox(group)
            layout = QVBoxLayout(box)
            for view, (category, label, *_fields) in DISPLAY_VIEWS.items():
                if category == group:
                    button = QPushButton(label)
                    button.setCheckable(True)
                    button.clicked.connect(lambda _, choice=view: self.capture(choice))
                    layout.addWidget(button)
                    self.buttons[view] = button
            if group == "RTA":
                layout.addWidget(QLabel("RTA display level (MAX)"))
                level = QHBoxLayout()
                self.level = QSlider(Qt.Horizontal)
                self.level.setRange(0, 12)
                self.level.setTracking(False)
                self.level_value = QLabel()
                self.sync_level()
                self.level.sliderMoved.connect(lambda raw: self.level_value.setText(f"{-5 * raw} dB"))
                self.level.valueChanged.connect(self.change_rta_level)
                level.addWidget(self.level, 1)
                level.addWidget(self.level_value)
                layout.addLayout(level)
                layout.addWidget(dim("Move right to make quieter signals easier to see."))
            layout.addStretch(1)
            controls.addWidget(box)
        self.outer.addLayout(controls)
        self.preview = LcdView(scale=2.2)
        self.preview.caption = "DEQ2496 DISPLAY"
        self.outer.addWidget(self.preview, 1)
        actions = QHBoxLayout()
        self.status = dim("Choose a view to show on the unit.")
        actions.addWidget(self.status, 1)
        self.refresh = QPushButton("Refresh snapshot")
        self.refresh.clicked.connect(lambda _: self.capture())
        actions.addWidget(self.refresh)
        self.outer.addLayout(actions)

    def sync_level(self):
        if self.level.isSliderDown():
            return
        values = self.app.client.values
        source = values.get("io.rta_input")
        main, mic = values.get("rta.upper"), values.get("rta.upper_mic")
        level = mic if source == 3 else (main if source is not None or main == mic else None)
        self.level.blockSignals(True)
        self.level.setValue(level if level is not None else 6)
        self.level.blockSignals(False)
        self.level_value.setText(f"{-5 * level} dB" if level is not None else "—")

    def change_rta_level(self, raw):
        self.level_value.setText(f"{-5 * raw} dB")
        view = self.selected if self.selected and self.selected.startswith("rta-") else "rta-spectrum"
        self.capture(view, raw)

    def capture(self, view=None, level=None):
        if not self.app.require_connection():
            self.update_buttons()
            return
        self.update_buttons(True)
        self.app.live_hold(True)
        self.status.setText("Reading the DEQ2496 display…")

        def done(rows):
            self.preview.set_rows(rows)
            if view:
                self.selected = view
            label = DISPLAY_VIEWS[view][1] if view else None
            finish(f"{label} · Snapshot updated" if label else "Snapshot updated")

        def finish(message):
            self.app.live_hold(False)
            self.status.setText(message)
            self.update_buttons()

        if view:
            run_bg(self.app.client.show_display, view, level, on_done=done, on_error=finish)
        else:
            run_bg(self.app.client.screenshot, on_done=done, on_error=finish)

    def update_buttons(self, busy=False):
        self.refresh.setDisabled(busy)
        self.level.setDisabled(busy)
        for view, button in self.buttons.items():
            button.setDisabled(busy)
            button.setChecked(view == self.selected)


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
    subtitle = "Tell us about your speakers and what you want to improve, then review your setup guide."

    def __init__(self, app):
        super().__init__(app)
        from .. import wizard as W
        self.W = W
        self.answers: dict = {"purpose": "hifi"}
        self.undo = None
        self.plan = None
        self._applying = False
        body = QHBoxLayout()
        self.form_host = QWidget()
        self.form = QVBoxLayout(self.form_host)
        self.form.setAlignment(Qt.AlignTop)
        left = scroll(self.form_host)
        left.setMinimumWidth(380)
        body.addWidget(left, 1)
        right = QVBoxLayout()
        self.plan_title = QLabel("")
        self.plan_title.setObjectName("h2")
        self.plan_title.setWordWrap(True)
        right.addWidget(self.plan_title)
        self.guide_heading = QLabel("Start here")
        right.addWidget(self.guide_heading)
        self.guide = QPlainTextEdit()
        self.guide.setReadOnly(True)
        self.guide.setMaximumHeight(190)
        right.addWidget(self.guide, 1)
        self.settings_heading = QLabel("Settings to send")
        right.addWidget(self.settings_heading)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Setting", "New value", "Why"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right.addWidget(self.table, 2)
        self.manual = QPlainTextEdit()
        self.manual.setReadOnly(True)
        self.manual.setMaximumHeight(170)
        self.manual_heading = QLabel("On the unit")
        right.addWidget(self.manual_heading)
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
        section = None
        for q in self.W.visible_questions(self.answers):
            if q.get("section") and q["section"] != section:
                section = q["section"]
                heading = QLabel(section)
                heading.setObjectName("h2")
                self.form.addWidget(heading)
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
                values = [choice["value"] for choice in q["choices"]]
                if self.answers.get(qid) not in values:
                    self.answers[qid] = values[0]
                cur = self.answers[qid]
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
        if changed and any(q["id"] == qid and q.get("refresh") for q in self.W.QUESTIONS):
            self.apply_btn.setEnabled(False)
            QTimer.singleShot(0, self.rebuild)
        else:
            self.preview()

    # -- plan
    def preview(self):
        self.plan = self.W.build_plan(self.answers)
        self.plan_title.setText(f"{self.plan.title}\n{self.plan.summary}")
        self.guide.setPlainText("\n\n".join("• " + m for m in self.plan.guidance))
        self.guide_heading.setVisible(bool(self.plan.guidance))
        self.guide.setVisible(bool(self.plan.guidance))
        steps = self.plan.steps
        # collapse the 62 "flat" GEQ rows for readability
        rows = [(r["label"], r["display"], r["why"]) for r in self.W.summarize(steps)]
        self.settings_heading.setText(f"Settings to send ({len(steps)})")
        self.settings_heading.setVisible(bool(rows))
        self.table.setVisible(bool(rows))
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, t in enumerate(r):
                self.table.setItem(i, j, QTableWidgetItem(t))
        self.table.resizeColumnsToContents()
        self.table.resizeRowsToContents()
        self.manual_heading.setVisible(bool(self.plan.manual))
        self.manual.setVisible(bool(self.plan.manual))
        self.apply_btn.setEnabled(bool(steps) and not self._applying)
        self.manual.setPlainText("\n\n".join("• " + m for m in self.plan.manual))

    def do_apply(self):
        if self._applying or not self.plan or not self.plan.steps or not self.app.require_connection():
            return
        plan = self.plan
        if not confirm(self, "Apply setup", f"Send {len(plan.steps)} changes to the DEQ2496?\n\n"
                       "The current settings are read first so you can undo.", danger=False):
            return
        self._applying = True
        self.apply_btn.setEnabled(False)
        self.undo_btn.setEnabled(False)
        self.bar.setRange(0, len(plan.steps))
        self.bar.show()
        self.app.live_hold(True)

        def work():
            return self.W.apply_plan(self.app.client, plan,
                                     progress=lambda d, t: self.app.bridge.progress.emit("wizard", d))

        def ok(undo):
            self.undo = undo
            self._applying = False
            self.apply_btn.setEnabled(bool(self.plan.steps))
            self.undo_btn.setEnabled(True)
            self.bar.hide()
            self.app.live_hold(False)
            snap = "with a snapshot for undo" if undo.get("preset") is not None else \
                "(the unit didn't return a snapshot; undo will re-send previously known values)"
            self.app.status(f"Wizard applied {len(plan.steps)} changes {snap}")
            self.app.grab_screen()

        def bad(msg):
            self._applying = False
            self.apply_btn.setEnabled(bool(self.plan.steps))
            self.undo_btn.setEnabled(bool(self.undo))
            self.bar.hide()
            self.app.live_hold(False)
            error(self, msg)

        run_bg(work, on_done=ok, on_error=bad)

    def on_progress(self, n):
        self.bar.setValue(n)

    def do_undo(self):
        if self._applying or not self.undo or not self.app.require_connection():
            return
        if confirm(self, "Undo", "Put the unit back the way it was before the wizard?", danger=False):
            try:
                msg = self.W.undo_plan(self.app.client, self.undo)
                self.app.status("Undo: " + msg)
                self.undo_btn.setEnabled(False)
            except Exception as e:
                error(self, str(e))
