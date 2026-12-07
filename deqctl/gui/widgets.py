from __future__ import annotations

import traceback
from typing import Callable

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QMessageBox, QSizePolicy, QSlider,
                               QVBoxLayout, QWidget)

from ..params import Param
from . import theme


# ---------------------------------------------------------------- background jobs

class _JobSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Job(QRunnable):
    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = _JobSignals()

    def run(self):
        try:
            r = self.fn(*self.args, **self.kwargs)
        except Exception as e:
            try:
                self.signals.failed.emit(str(e) or e.__class__.__name__)
            except RuntimeError:   # window closed while the job ran
                pass
        else:
            try:
                self.signals.done.emit(r)
            except RuntimeError:
                pass


_keep: set = set()


def run_bg(fn: Callable, *args, on_done: Callable | None = None, on_error: Callable | None = None, **kwargs):
    """Run a blocking call off the UI thread; callbacks run on the UI thread."""
    job = _Job(fn, args, kwargs)
    _keep.add(job.signals)

    def fin(*_):
        _keep.discard(job.signals)

    if on_done:
        job.signals.done.connect(on_done)
    if on_error:
        job.signals.failed.connect(on_error)
    job.signals.done.connect(fin)
    job.signals.failed.connect(fin)
    QThreadPool.globalInstance().start(job)


# ---------------------------------------------------------------- LCD

def rows_to_qimage(rows, pixel=theme.LCD_PIXEL) -> QImage:
    h, w = len(rows), len(rows[0]) if rows else 320
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    c = QColor(pixel).rgba()
    for y, row in enumerate(rows):
        for x, v in enumerate(row):
            if v:
                img.setPixel(x, y, c)
    return img


class LcdView(QWidget):
    """Draws a 320x80 1-bit frame like the unit's amber backlit LCD."""

    def __init__(self, scale: float = 2.0, parent=None):
        super().__init__(parent)
        self._img: QImage | None = None
        self._scale = scale
        self.caption = ""
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setMinimumSize(QSize(int(320 * 1.2) + 24, int(80 * 1.2) + 24))

    def sizeHint(self):
        return QSize(int(320 * self._scale) + 24, int(80 * self._scale) + 24)

    def set_rows(self, rows):
        self._img = rows_to_qimage(rows) if rows else None
        self.update()

    def image(self) -> QImage | None:
        return self._img

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        # bezel
        p.setPen(QColor(theme.ORANGE_DEEP))
        p.setBrush(QColor("#050403"))
        p.drawRoundedRect(r, 10, 10)
        # fit 4:1 glass inside
        avail_w, avail_h = r.width() - 20, r.height() - 20
        s = min(avail_w / 320, avail_h / 80)
        gw, gh = int(320 * s), int(80 * s)
        gx, gy = r.x() + (r.width() - gw) // 2, r.y() + (r.height() - gh) // 2
        g = QLinearGradient(gx, gy, gx, gy + gh)
        g.setColorAt(0, QColor(theme.LCD_BG))
        g.setColorAt(1, QColor(theme.LCD_BG_EDGE))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(gx - 4, gy - 4, gw + 8, gh + 8, 4, 4)
        if self._img is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            p.drawImage(gx, gy, self._img.scaled(gw, gh, Qt.IgnoreAspectRatio, Qt.FastTransformation))
        else:
            p.setPen(QColor(theme.LCD_PIXEL))
            p.drawText(gx, gy, gw, gh, Qt.AlignCenter, self.caption or "NO SCREEN")
        p.end()


# ---------------------------------------------------------------- parameter controls

class ParamControl(QWidget):
    """Label + slider or combo + value read-out for one parameter.
    Emits changed(key, raw) on user edits only."""

    changed = Signal(str, int)

    def __init__(self, prm: Param, label: str | None = None, compact: bool = False, parent=None):
        super().__init__(parent)
        self.prm = prm
        self._mute = False
        lay = QHBoxLayout(self) if not compact else QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)
        self.label = QLabel(label if label is not None else prm.label)
        self.label.setMinimumWidth(0 if compact else 170)
        if prm.danger:
            self.label.setText(self.label.text() + "  ⚠")
            self.label.setToolTip(prm.danger)
        if label != "":
            lay.addWidget(self.label)
        if prm.choices:
            self.w = QComboBox()
            self.w.addItems(prm.choices)
            self.w.setMinimumWidth(140)
            self.w.currentIndexChanged.connect(lambda i: self._user(prm.lo + i))
            lay.addWidget(self.w, 1)
            self.value = None
        else:
            self.w = QSlider(Qt.Horizontal)
            self.w.setRange(prm.lo, prm.hi)
            self.w.setPageStep(max(1, (prm.hi - prm.lo) // 20))
            self.w.valueChanged.connect(self._user)
            self.w.setMinimumWidth(160)
            lay.addWidget(self.w, 1)
            self.value = QLabel(prm.display(prm.default))
            self.value.setObjectName("value")
            self.value.setMinimumWidth(92)
            self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lay.addWidget(self.value)
        tip = f"{prm.key}  ·  module {prm.module}, offset {prm.offset}, raw {prm.lo}-{prm.hi}"
        if prm.extra.get("note"):
            tip += f"\n{prm.extra['note']}"
        self.setToolTip(tip)
        self.set_value(prm.default, quiet=True)

    def _user(self, raw: int):
        if isinstance(self.w, QSlider):
            self.value.setText(self.prm.display(raw))
        if not self._mute:
            self.changed.emit(self.prm.key, int(raw))

    def set_value(self, raw: int, quiet: bool = True):
        self._mute = quiet
        try:
            if isinstance(self.w, QComboBox):
                self.w.setCurrentIndex(raw - self.prm.lo)
            else:
                self.w.setValue(raw)
                self.value.setText(self.prm.display(raw))
        finally:
            self._mute = False

    def set_stereo_values(self, left: int, right: int):
        self.set_value(left)
        if left != right:
            if isinstance(self.w, QComboBox):
                self.w.blockSignals(True)
                self.w.setPlaceholderText("Mixed L/R")
                self.w.setCurrentIndex(-1)
                self.w.blockSignals(False)
            else:
                self.value.setText("Mixed L/R")

    def mouseDoubleClickEvent(self, e):
        self._user(self.prm.default)
        self.set_value(self.prm.default)
        super().mouseDoubleClickEvent(e)


class BandSlider(QWidget):
    """Vertical fader for one GEQ band. Raw 0 = +15 dB at the top."""

    changed = Signal(str, int)

    def __init__(self, prm: Param, parent=None):
        super().__init__(parent)
        self.prm = prm
        self._mute = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.val = QLabel("0.0")
        self.val.setObjectName("value")
        self.val.setAlignment(Qt.AlignCenter)
        self.val.setStyleSheet("font-size: 8pt;")
        self.s = QSlider(Qt.Vertical)
        self.s.setRange(0, 60)
        self.s.setInvertedAppearance(False)
        self.s.setMinimumHeight(200)
        self.s.valueChanged.connect(self._moved)
        lab = QLabel(prm.label.replace(" Hz", ""))
        lab.setAlignment(Qt.AlignCenter)
        lab.setObjectName("dim")
        lab.setStyleSheet("font-size: 8pt;")
        lay.addWidget(self.val)
        lay.addWidget(self.s, 1, Qt.AlignHCenter)
        lay.addWidget(lab)
        self.setToolTip(prm.key)
        self.set_value(prm.default)

    # slider position p (0 bottom..60 top) <-> raw (60 = -15 dB .. 0 = +15 dB)
    def _moved(self, pos: int):
        raw = 60 - pos
        self.val.setText(f"{15 - raw * 0.5:+.1f}".replace("+0.0", "0.0"))
        if not self._mute:
            self.changed.emit(self.prm.key, raw)

    def set_value(self, raw: int):
        self._mute = True
        self.s.setValue(60 - raw)
        self.val.setText(f"{15 - raw * 0.5:+.1f}".replace("+0.0", "0.0"))
        self._mute = False

    def set_stereo_values(self, left: int, right: int):
        self.set_value(left)
        if left != right:
            self.val.setText("L/R")

    def mouseDoubleClickEvent(self, e):
        self.s.setValue(30)


def confirm(parent, title: str, text: str, danger: bool = True) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Warning if danger else QMessageBox.Question)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
    box.setDefaultButton(QMessageBox.Cancel)
    return box.exec() == QMessageBox.Yes


def error(parent, text: str, title: str = "DEQ2496 Control"):
    QMessageBox.critical(parent, title, text)


def pixmap_from_pil(img) -> QPixmap:
    img = img.convert("RGBA")
    data = img.tobytes("raw", "RGBA")
    q = QImage(data, img.width, img.height, QImage.Format_RGBA8888)
    return QPixmap.fromImage(q.copy())
