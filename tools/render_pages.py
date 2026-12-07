# Dev helper: render each page against the simulator to PNGs (offscreen).
import os, sys; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import os, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTimer
from deqctl.gui.main import MainWindow
from deqctl.gui import theme
app = QApplication(sys.argv); app.setStyle("Fusion"); app.setStyleSheet(theme.QSS)
w = MainWindow(); w.resize(1400, 920); w.show()
d = w.pages["DEVICE"]; d.sim.setChecked(True); d.toggle()
out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/shots"
os.makedirs(out, exist_ok=True)
names = [n for n, _ in w.NAV]
def step(i=[0]):
    app.processEvents()
    if i[0] == 0:
        w.pages["BOOT LOGO"].gallery.setCurrentRow(2)
        w.set_param("geq.gain.5.L", 10); w.set_param("geq.gain.20.L", 44)
    if i[0] < len(names):
        w.nav.setCurrentRow(i[0]); app.processEvents()
        w.grab().save(f"{out}/{i[0]:02d}-{names[i[0]].replace('/','').replace(' ','_')}.png")
        i[0] += 1
        QTimer.singleShot(150, step)
    else:
        app.quit()
QTimer.singleShot(2500, step)
app.exec()
