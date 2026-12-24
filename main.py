import sys, threading, time
import psutil
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import *
import core, license
from login import LoginDialog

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

class Scan(QThread):
    done = Signal(dict)
    def run(self):
        try: self.done.emit(core.groups())
        except Exception as e: core.logging.info("scan: %s", e)

class Main(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FPS BOOSTER PRO"); self.resize(820, 640)
        self.meter, self.target = core.FPSMeter(), None
        root = QVBoxLayout(self)
        grid = QGridLayout(); root.addLayout(grid); self.cards = {}
        self.test, self.groups, self.scan = None, {}, None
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
        self.info = QLabel(wordWrap=True); root.insertWidget(1, self.info)
        self.bg = QListWidget(); root.addWidget(self.bg)
        self.trim = QCheckBox("تقليص ذاكرة تطبيقات الخلفية (اختياري، قد يبطئ العودة إليها)")
        root.addWidget(self.trim)
        row = QHBoxLayout(); root.addLayout(row)
        self.button(row, "START FOCUS", self.start_focus, "go")
        self.button(row, "START BOOST", self.boost, "go")
        self.button(row, "RESTORE DEFAULT", self.restore)
        self.button(row, "اختبار قبل/بعد", self.benchmark)
        self.button(row, "تفعيل", self.enter_key)
        self.button(row, "إنشاء نقطة استعادة", self.point)
        self.log = QPlainTextEdit(readOnly=True); self.log.setMaximumHeight(110); root.addWidget(self.log)
        self.mode.currentTextChanged.connect(self.mode_changed)
        self.apps.currentIndexChanged.connect(self.fill_bg)
        self.refresh(); self.run_task(license.check)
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
        if self.scan and self.scan.isRunning(): return
        self.say("جارٍ قياس استهلاك البرامج...")
        self.scan = Scan(self); self.scan.done.connect(self.scanned); self.scan.start()

    def scanned(self, groups):
        self.groups = groups
        self.apps.blockSignals(True); self.apps.clear()
        for name, g in sorted(groups.items(), key=lambda kv: (not core.is_game(kv[0]), -kv[1]["mb"])):
            self.apps.addItem(f"{name}  ({g['mb']} MB، المعالج {g['cpu']:.0f}%)", name)
        self.apps.blockSignals(False)
        self.mode_changed()

    def mode_changed(self, *_):
        mode = self.mode.currentText()
        level, emu = MODES[mode]
        self.prio.setEnabled(level is None)
        if level: self.prio.setCurrentText(level)
        if level:  # CUSTOM يترك الاختيار لك
            names = [self.apps.itemData(i) for i in range(self.apps.count())]
            wanted = core.EMULATOR if emu else core.GAMES + core.EMULATOR
            if mode == "PERFORMANCE MODE":
                pick = next((i for i, n in enumerate(names) if not n.lower().startswith(core.NO_AUTO)), -1)
            else:
                # المحاكي الرئيسي hd-player قبل خدماته المساعدة
                found = sorted((i for i, n in enumerate(names) if n.lower().startswith(wanted)),
                               key=lambda i: names[i].lower().startswith(("bstk", "aow")))
                pick = found[0] if found else -1
            self.apps.setCurrentIndex(pick)
        self.fill_bg()

    def fill_bg(self, *_):
        self.bg.clear()
        target = self.apps.currentData()
        if not target: return
        for name, g in sorted(self.groups.items(), key=lambda kv: -kv[1]["cpu"]):
            if name == target or core.is_game(name) or (g["cpu"] < 1 and g["mb"] < 300): continue
            item = QListWidgetItem(f"{name}  —  المعالج {g['cpu']:.1f}%  —  {g['mb']} MB")
            item.setData(Qt.UserRole, g["procs"]); item.setCheckState(Qt.Checked); self.bg.addItem(item)

    def notify_owner(self, user):
        ok = license.consent()
        if ok is None:
            ok = self.confirm("هل توافق على إرسال اسم المستخدم واسم جهازك ومعرّفه وعنوان IP ووقت الفتح "
                              "إلى مطوّر التطبيق عند كل تشغيل؟ يعمل التطبيق سواء وافقت أم لا.")
            license.CONSENT.write_text("true" if ok else "false", "utf-8")
        if ok: threading.Thread(target=license.send_visit, args=(user,), daemon=True).start()

    def run_task(self, fn):
        task = Task(fn, self); task.done.connect(self.say); task.start()

    def enter_key(self):
        key, ok = QInputDialog.getText(self, "تفعيل", "مفتاح الترخيص:")
        if ok and key.strip(): self.run_task(lambda: license.activate(key.strip()))

    def licensed(self):
        if license.valid(): return True
        self.say("هذه الميزة تحتاج تفعيلاً"); return False

    def confirm(self, text):
        return QMessageBox.question(self, "تأكيد التغييرات", text) == QMessageBox.Yes

    def targets(self):
        g = self.groups.get(self.apps.currentData(), {"procs": []})
        return sorted((p for p in g["procs"] if p.is_running()),
                      key=lambda p: -(p.info["memory_info"].rss if p.info["memory_info"] else 0))

    def others(self):
        return [p for i in range(self.bg.count()) if self.bg.item(i).checkState() == Qt.Checked
                for p in self.bg.item(i).data(Qt.UserRole)]

    def apply(self, targets, others, level):
        for line in core.focus(targets, getattr(psutil, f"{level}_PRIORITY_CLASS"), others, self.trim.isChecked()):
            self.say(line)

    def start_focus(self):
        if not self.licensed(): return
        t, o, level = self.targets(), self.others(), self.prio.currentText()
        if not t: return self.say("لم تُحدد لعبة: شغّلها ثم اضغط تحديث، أو اخترها من القائمة")
        if not self.confirm(f"سيتم ضبط أولوية {self.apps.currentData()} على {level}، وخفض أولوية "
                            f"{len(o)} عملية خلفية، وتفعيل خطة الأداء العالي. موافق؟"): return
        self.apply(t, o, level); self.target = t[0]; self.say(self.meter.start(t[0].pid))

    def benchmark(self):
        if not self.licensed(): return
        t, o, level = self.targets(), self.others(), self.prio.currentText()
        if self.test: return self.say("الاختبار جارٍ بالفعل")
        if core.STATE.exists(): return self.say("اضغط RESTORE DEFAULT أولاً ليكون القياس بدون تحسين")
        if not t: return self.say("اختر اللعبة أولاً")
        if not self.confirm("سأقيس 60 ثانية دون تحسين، ثم أطبق START FOCUS وأقيس 60 ثانية.\n"
                            "العب المشهد نفسه في المرتين ولا تصغّر اللعبة. موافق؟"): return
        self.target = t[0]; self.say(self.meter.start(t[0].pid))
        self.test = {"args": (t, o, level), "start": time.monotonic(), "before": None}
        self.say("المرحلة 1: قياس دون تحسين (تبدأ بعد 10 ثوانٍ للعودة إلى اللعبة)")

    def step_test(self):
        if not self.test: return
        age = time.monotonic() - self.test["start"]
        if age < 70: return
        result = self.meter.stats(60)
        if not result or not self.meter.stats(5):
            self.test = None; self.say("أُلغي الاختبار: لا توجد إطارات. " + self.meter.error)
            return self.restore()
        if self.test["before"] is None:
            self.test.update(before=result, start=time.monotonic())
            self.apply(*self.test["args"]); self.say("المرحلة 2: قياس مع التحسين")
            return
        a, b = self.test["before"], result
        self.test = None
        for i, name in enumerate(("متوسط FPS", "1% Low")):
            diff = (b[i] - a[i]) / a[i] * 100
            verdict = "فرق ضمن تذبذب القياس" if abs(diff) < 5 else "تحسن" if diff > 0 else "تراجع"
            self.say(f"{name}: قبل {a[i]:.1f}، بعد {b[i]:.1f} ({diff:+.1f}%) {verdict}")

    def boost(self):
        if not self.licensed(): return
        if self.confirm("تفعيل خطة الطاقة للأداء العالي؟"):
            state = core.load_state(); self.say(core.high_power(state))

    def restore(self):
        self.test = None; self.meter.stop(); self.target = None; self.say(core.restore())

    def point(self):
        if not self.confirm("إنشاء نقطة استعادة للنظام؟"): return
        self.say("جارٍ إنشاء النقطة...")
        task = Task(core.restore_point, self); task.done.connect(self.say); task.start()

    def check_target(self):
        if self.target and not self.target.is_running():
            self.say("أُغلق البرنامج المستهدف"); self.safe(self.restore)

    def update_cards(self, d):
        now, minute = self.meter.stats(1), self.meter.stats(60)
        d["fps"] = now[0] if now else None
        for key, label in self.cards.items():
            label.setText("—" if d[key] is None else f"{d[key]:.0f}")
        lines = [f"{n}: متوسط {s[0]:.0f}، 1% Low {s[1]:.0f}، الإطار {s[2]:.1f} ms"
                 for n, s in (("آخر ثانية", now), ("آخر دقيقة", minute)) if s]
        if not now: lines.append("FPS غير متاح: " + self.meter.error)
        names = {"cpu_t": "حرارة المعالج", "gpu_t": "حرارة الكرت", "gpu": "استعمال الكرت"}
        src = [f"{v}: {d['src'][k]}" for k, v in names.items() if k in d["src"]]
        missing = [v for k, v in names.items() if d[k] is None]
        if src: lines.append("المصدر: " + "، ".join(src))
        if missing: lines.append("ينقص " + "، ".join(missing) +
                                 ": شغّل LibreHardwareMonitor كمسؤول وفعّل Remote Web Server")
        self.info.setText("\n".join(lines))
        self.step_test()

    def closeEvent(self, e):
        if core.STATE.exists() and self.confirm("استعادة الإعدادات السابقة قبل الخروج؟"): self.safe(self.restore)
        self.meter.stop(); self.monitor.requestInterruption(); self.monitor.wait(8000); e.accept()

if __name__ == "__main__":
    if sys.platform != "win32": sys.exit("هذا التطبيق يعمل على Windows 10/11 فقط")
    app = QApplication(sys.argv); app.setLayoutDirection(Qt.RightToLeft); app.setStyleSheet(STYLE)
    app.setStyleSheet(STYLE + "QLineEdit{background:#0a1020;border:1px solid #1b2b55;padding:9px}"
                                  "QLineEdit:focus{border:1px solid #2f8cff}")
    dialog = LoginDialog()
    if dialog.exec() != QDialog.Accepted: sys.exit(0)
    w = Main(); w.show(); w.notify_owner(dialog.username); sys.exit(app.exec())
