"""شاشة تسجيل الدخول."""
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import *
import core, license

LAST = core.DATA / "last_user.txt"

class Worker(QThread):
    done = Signal(str)
    def __init__(self, user, password, parent):
        super().__init__(parent); self.args = (user, password)
    def run(self): self.done.emit(license.login(*self.args))

class LoginDialog(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FPS BOOSTER PRO"); self.setFixedWidth(380)
        self.username, self.worker = "", None
        v = QVBoxLayout(self); v.setContentsMargins(36, 32, 36, 28); v.setSpacing(12)
        title = QLabel("FPS BOOSTER <span style='color:#2f8cff'>PRO</span>", alignment=Qt.AlignCenter)
        title.setStyleSheet("font:bold 24pt 'Bahnschrift'")
        v.addWidget(title); v.addWidget(QLabel("سجّل الدخول للمتابعة", alignment=Qt.AlignCenter))
        self.user = QLineEdit(placeholderText="اسم المستخدم", maxLength=32)
        self.password = QLineEdit(placeholderText="كلمة المرور", maxLength=128, echoMode=QLineEdit.Password)
        show = QCheckBox("إظهار كلمة المرور")
        show.toggled.connect(lambda on: self.password.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        self.button = QPushButton("دخول", objectName="go"); self.button.clicked.connect(self.submit)
        restore = QPushButton("استعادة إعدادات الجهاز")
        restore.setAutoDefault(False); restore.clicked.connect(self.restore)
        self.message = QLabel(wordWrap=True, alignment=Qt.AlignCenter)
        for w in (self.user, self.password, show, self.button, self.message, restore): v.addWidget(w)
        self.button.setDefault(True)
        if LAST.exists():
            self.user.setText(LAST.read_text("utf-8")); self.password.setFocus()

    def submit(self):
        u, p = self.user.text().strip(), self.password.text()
        if not u or not p: return self.message.setText("أدخل اسم المستخدم وكلمة المرور")
        self.username = u; self.button.setEnabled(False); self.message.setText("جارٍ التحقق...")
        self.worker = Worker(u, p, self); self.worker.done.connect(self.finish); self.worker.start()

    def finish(self, error):
        self.button.setEnabled(True)
        if error: self.password.clear(); return self.message.setText(error)
        LAST.write_text(self.username, "utf-8"); self.accept()

    def restore(self):
        try: self.message.setText(core.restore())
        except Exception as e: self.message.setText(f"خطأ: {e}")
