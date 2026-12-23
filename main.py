import sys, time
import psutil
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import *
import core

# الاسم: (أولوية البرنامج، محاكي؟)
MODES = {"GAMING MODE": ("HIGH", False), "EMULATOR MODE": ("HIGH", True),
         "PERFORMANCE MODE": ("ABOVE_NORMAL", False), "CUSTOM MODE": (None, False)}
STYLE = """
QWidget{background:#05070d;color:#dbe7ff;font:10pt 'Segoe UI'}
QLabel#v{font:bold 22pt 'Bahnschrift';color:#2f8cff}
QFrame#card{border-bottom:3px solid #1457d9;background:#0a1020}
QFrame#card QLabel{background:transparent}
QPushButton{background:#101b36;border:1px solid #1d4fb8;padding:10px}
QPushButton:hover,QPushButton:focus{background:#1457d9}
QPushButton#go{background:#1673ff;color:white;font-weight:bold}
QComboBox,QListWidget,QPlainTextEdit{background:#0a1020;border:1px solid #1b2b55;padding:4px}
"""

class Monitor(QThread):
    data = Signal(dict)
    def run(self):
        while not self.isInterruptionRequested():
            try: self.data.emit(core.sensors())
            except Exception as e: core.logging.info("monitor: %s", e)
            self.msleep(1000)

class Task(QThread):
    done = Signal(str)
    def __init__(self, fn, parent): super().__init__(parent); self.fn = fn
    def run(self):
        try: self.done.emit(self.fn())
        except Exception as e: self.done.emit(f"خطأ: {e}")

class Main(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FPS BOOSTER PRO"); self.resize(820, 640)
        self.meter, self.target = core.FPSMeter(), None
        root = QVBoxLayout(self)
        grid = QGridLayout(); root.addLayout(grid); self.cards = {}
        names = [("cpu", "المعالج %"), ("gpu", "كرت الشاشة %"), ("ram", "الذاكرة %"),
                 ("fps", "FPS"), ("cpu_t", "حرارة المعالج °C"), ("gpu_t", "حرارة الكرت °C")]
        for i, (key, title) in enumerate(names):
            box = QFrame(objectName="card"); v = QVBoxLayout(box)
            v.addWidget(QLabel(title)); self.cards[key] = QLabel("—", objectName="v")
            v.addWidget(self.cards[key]); grid.addWidget(box, i // 3, i % 3)
        self.mode = QComboBox(); self.mode.addItems(MODES)
        self.prio = QComboBox(); self.prio.addItems(["NORMAL", "ABOVE_NORMAL", "HIGH"])
        self.apps = QComboBox()
        row = QHBoxLayout(); root.addLayout(row)
        row.addWidget(self.mode); row.addWidget(self.prio); row.addWidget(self.apps, 1)
        self.button(row, "تحديث", self.refresh)
        root.addWidget(QLabel("تطبيقات خلفية ستُخفض أولويتها (أزل العلامة لاستثناء أي منها):"))
        self.bg = QListWidget(); root.addWidget(self.bg)
        self.trim = QCheckBox("تقليص ذاكرة تطبيقات الخلفية (اختياري، قد يبطئ العودة إليها)")
        root.addWidget(self.trim)
        row = QHBoxLayout(); root.addLayout(row)
        self.button(row, "START FOCUS", self.start_focus, "go")
        self.button(row, "START BOOST", self.boost, "go")
        self.button(row, "RESTORE DEFAULT", self.restore)
        self.button(row, "إنشاء نقطة استعادة", self.point)
        self.log = QPlainTextEdit(readOnly=True); self.log.setMaximumHeight(110); root.addWidget(self.log)
        self.mode.currentTextChanged.connect(self.mode_changed)
        self.apps.currentIndexChanged.connect(self.fill_bg)
        self.refresh(); self.mode_changed()
        self.monitor = Monitor(); self.monitor.data.connect(self.update_cards); self.monitor.start()
        self.watch = QTimer(self); self.watch.timeout.connect(self.check_target); self.watch.start(3000)
        if core.STATE.exists(): self.say("توجد تغييرات سابقة لم تُستعد. اضغط RESTORE DEFAULT.")

    def button(self, layout, text, fn, name=""):
        b = QPushButton(text, objectName=name); b.clicked.connect(lambda: self.safe(fn)); layout.addWidget(b)

    def safe(self, fn):
        try: fn()
        except Exception as e: core.logging.exception("ui"); self.say(f"خطأ: {e}")

    def say(self, text): self.log.appendPlainText(f"{time.strftime('%H:%M:%S')}  {text}")

    def refresh(self):
        self.apps.clear()
        for p in sorted(core.user_processes(), key=lambda p: -(p.info["memory_info"].rss if p.info["memory_info"] else 0)):
            self.apps.addItem(f"{p.info['name']}  (PID {p.pid})", p)

    def mode_changed(self, *_):
        level, emu = MODES[self.mode.currentText()]
        self.prio.setEnabled(level is None)
        if level: self.prio.setCurrentText(level)
        wanted = ("hd-player",) if emu else ("gta5", "freefire") if self.mode.currentText() == "GAMING MODE" else ()
        for i in range(self.apps.count()):
            if wanted and self.apps.itemText(i).lower().startswith(wanted): self.apps.setCurrentIndex(i); break
        self.fill_bg()

    def fill_bg(self, *_):
        self.bg.clear()
        p = self.apps.currentData()
        if not p: return
        for q in core.background(p.info["name"], MODES[self.mode.currentText()][1]):
            item = QListWidgetItem(f"{q.info['name']}  —  {q.info['memory_info'].rss // 1048576} MB")
            item.setData(Qt.UserRole, q); item.setCheckState(Qt.Checked); self.bg.addItem(item)

    def confirm(self, text):
        return QMessageBox.question(self, "تأكيد التغييرات", text) == QMessageBox.Yes

    def start_focus(self):
        p = self.apps.currentData()
        if not p or not p.is_running(): return self.say("اختر برنامجاً يعمل ثم اضغط تحديث")
        others = [self.bg.item(i).data(Qt.UserRole) for i in range(self.bg.count())
                  if self.bg.item(i).checkState() == Qt.Checked]
        level = self.prio.currentText()
        if not self.confirm(f"سيتم:\n• ضبط أولوية {p.info['name']} على {level}\n"
                            f"• خفض أولوية {len(others)} تطبيقاً في الخلفية\n• تفعيل خطة الأداء العالي"): return
        for line in core.focus(p, getattr(psutil, f"{level}_PRIORITY_CLASS"), others, self.trim.isChecked()):
            self.say(line)
        self.target = p; self.say(self.meter.start(p.pid))

    def boost(self):
        if self.confirm("تفعيل خطة الطاقة للأداء العالي؟"):
            state = core.load_state(); self.say(core.high_power(state))

    def restore(self):
        self.meter.stop(); self.target = None; self.say(core.restore())

    def point(self):
        if not self.confirm("إنشاء نقطة استعادة للنظام؟"): return
        self.say("جارٍ إنشاء النقطة...")
        task = Task(core.restore_point, self); task.done.connect(self.say); task.start()

    def check_target(self):
        if self.target and not self.target.is_running():
            self.say("أُغلق البرنامج المستهدف"); self.safe(self.restore)

    def update_cards(self, d):
        d["fps"] = self.meter.fps()
        for key, label in self.cards.items():
            label.setText("—" if d[key] is None else f"{d[key]:.0f}")

    def closeEvent(self, e):
        if core.STATE.exists() and self.confirm("استعادة الإعدادات السابقة قبل الخروج؟"): self.safe(self.restore)
        self.meter.stop(); self.monitor.requestInterruption(); self.monitor.wait(8000); e.accept()

if __name__ == "__main__":
    if sys.platform != "win32": sys.exit("هذا التطبيق يعمل على Windows 10/11 فقط")
    app = QApplication(sys.argv); app.setLayoutDirection(Qt.RightToLeft); app.setStyleSheet(STYLE)
    w = Main(); w.show(); sys.exit(app.exec())
