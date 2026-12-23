"""منطق التحسين والمراقبة. كل تغيير يُحفظ قبل تطبيقه ليمكن التراجع عنه."""
import ctypes, csv, getpass, json, logging, os, re, shutil, subprocess, sys, threading, urllib.request
from collections import deque
from pathlib import Path
import psutil

DATA = Path(os.getenv("APPDATA", ".")) / "FPSBoosterPro"
DATA.mkdir(parents=True, exist_ok=True)
STATE = DATA / "state.json"
logging.basicConfig(filename=DATA / "app.log", level=logging.INFO, format="%(asctime)s %(message)s")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HIGH_PERF = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
# عمليات لا نلمسها أبداً
PROTECTED = {"explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "services.exe", "lsass.exe",
             "svchost.exe", "audiodg.exe", "msmpeng.exe", "nissrv.exe", "securityhealthservice.exe",
             "taskmgr.exe", "ctfmon.exe", "presentmon.exe", "python.exe", "pythonw.exe",
             "fpsboosterpro.exe", "librehardwaremonitor.exe"}
EMULATOR = ("hd-", "bstk", "nox", "ldplayer", "memu", "aow_exe", "androidemulator")

def is_admin():
    try: return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception: return False

def run(cmd, timeout=15):
    return subprocess.run(cmd, capture_output=True, text=True, errors="ignore",
                          timeout=timeout, creationflags=NOWIN)

def user_processes():
    """عمليات المستخدم الحالي خارج مجلد Windows وغير المحمية."""
    me, windir = getpass.getuser().lower(), os.getenv("WINDIR", r"C:\Windows").lower()
    for p in psutil.process_iter(["pid", "name", "username", "exe", "memory_info"]):
        i = p.info
        name, exe = (i["name"] or "").lower(), (i["exe"] or "").lower()
        if (i["username"] or "").split("\\")[-1].lower() != me: continue
        if not exe or exe.startswith(windir) or name in PROTECTED or p.pid == os.getpid(): continue
        yield p

def background(target_name, emulator, min_mb=150):
    out = []
    for p in user_processes():
        n = p.info["name"].lower()
        if n == target_name.lower() or (emulator and n.startswith(EMULATOR)): continue
        mem = p.info["memory_info"]
        if mem and mem.rss > min_mb * 1024 * 1024: out.append(p)
    return out

def active_plan():
    m = re.search(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", run(["powercfg", "/getactivescheme"]).stdout)
    return m.group(0) if m else None

def load_state():
    try: return json.loads(STATE.read_text("utf-8"))
    except Exception: return {"power": None, "procs": {}}

def save_state(s): STATE.write_text(json.dumps(s), "utf-8")

def set_priority(p, level, state):
    try:
        old = int(p.nice())
        state["procs"].setdefault(f"{p.pid}:{p.create_time()}", old)  # القيمة الأصلية فقط
        save_state(state)
        p.nice(level)
        return True
    except (psutil.Error, OSError) as e:
        logging.info("priority failed pid=%s: %s", p.pid, e)
        return False

def high_power(state):
    try:
        old = active_plan()
        if not old: return "تعذرت قراءة خطة الطاقة"
        state["power"] = state["power"] or old
        save_state(state)
        ok = run(["powercfg", "/setactive", HIGH_PERF]).returncode == 0
        return "تم تفعيل خطة الأداء العالي" if ok else "خطة الأداء العالي غير متاحة على هذا الجهاز"
    except Exception as e:
        return f"خطأ في خطة الطاقة: {e}"

def focus(target, level, others, trim):
    state, log = load_state(), []
    log.append(high_power(state))
    if target:
        ok = set_priority(target, level, state)
        log.append("تم رفع أولوية البرنامج" if ok else "رُفض تغيير الأولوية (صلاحيات أو حماية ضد الغش)")
    done = 0
    for p in others:
        if not set_priority(p, psutil.BELOW_NORMAL_PRIORITY_CLASS, state): continue
        done += 1
        if trim:
            h = ctypes.windll.kernel32.OpenProcess(0x0100 | 0x0400, False, p.pid)
            if h:
                ctypes.windll.psapi.EmptyWorkingSet(ctypes.c_void_p(h))
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(h))
    log.append(f"خُفضت أولوية {done} من تطبيقات الخلفية")
    return log

def restore():
    state, failed = load_state(), 0
    for key, old in state["procs"].items():
        pid, ct = key.split(":")
        try:
            p = psutil.Process(int(pid))
            if abs(p.create_time() - float(ct)) < 0.01: p.nice(old)
        except psutil.NoSuchProcess: pass
        except (psutil.Error, OSError): failed += 1
    if state["power"] and run(["powercfg", "/setactive", state["power"]]).returncode: failed += 1
    if failed: return f"تعذرت استعادة {failed} عناصر، شغّل التطبيق كمسؤول وأعد المحاولة"
    STATE.unlink(missing_ok=True)
    return "تمت استعادة الإعدادات السابقة"

def restore_point():
    if not is_admin(): return "نقطة الاستعادة تحتاج تشغيل التطبيق كمسؤول"
    r = run(["powershell", "-NoProfile", "-Command",
             "$ErrorActionPreference='Stop'; Checkpoint-Computer -Description 'FPS Booster Pro' "
             "-RestorePointType MODIFY_SETTINGS -WarningAction Stop"], 180)
    return "تم إنشاء نقطة استعادة" if r.returncode == 0 else \
        "لم تُنشأ النقطة (حماية النظام معطلة أو أُنشئت نقطة خلال 24 ساعة)"

def sensors():
    d = {"cpu": psutil.cpu_percent(), "ram": psutil.virtual_memory().percent,
         "gpu": None, "cpu_t": None, "gpu_t": None}
    try:  # LibreHardwareMonitor: Options > Remote Web Server > Run
        def walk(n):
            yield n
            for c in n.get("Children", []): yield from walk(c)
        with urllib.request.urlopen("http://localhost:8085/data.json", timeout=0.5) as r:
            for n in walk(json.load(r)):
                sid, text = n.get("SensorId", "").lower(), n.get("Text", "")
                num = re.match(r"[\d.,]+", n.get("Value", ""))
                if not num: continue
                v = float(num.group(0).replace(",", "."))
                if "cpu" in sid and "/temperature/" in sid: d["cpu_t"] = max(v, d["cpu_t"] or 0)
                elif "gpu" in sid and "/temperature/" in sid and "Core" in text: d["gpu_t"] = v
                elif "gpu" in sid and "/load/" in sid and text == "GPU Core": d["gpu"] = v
    except Exception: pass
    if shutil.which("nvidia-smi"):
        try:
            r = run(["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu",
                     "--format=csv,noheader,nounits"], 3)
            d["gpu"], d["gpu_t"] = map(float, r.stdout.splitlines()[0].split(","))
        except Exception: pass
    return d

class FPSMeter:
    """يقرأ زمن الإطارات من Intel PresentMon (يحتاج صلاحيات مسؤول)."""
    def __init__(self): self.proc, self.frames = None, deque(maxlen=120)

    def start(self, pid):
        self.stop()
        base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
        exe = base / "PresentMon.exe"
        if not exe.exists(): return "FPS: ضع PresentMon.exe بجانب التطبيق"
        if not is_admin(): return "FPS: شغّل التطبيق كمسؤول"
        self.proc = subprocess.Popen([str(exe), "--process_id", str(pid), "--output_stdout",
            "--stop_existing_session", "--terminate_on_proc_exit", "--session_name", "FPSBoosterPro"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=NOWIN)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        return "بدأ قياس FPS"

    def _read(self, proc):
        col = None
        for row in csv.reader(proc.stdout):
            if col is None:
                low = [c.lower() for c in row]
                col = next((low.index(k) for k in ("msbetweenpresents", "frametime") if k in low), None)
                continue
            try: self.frames.append(float(row[col]))
            except (ValueError, IndexError): pass

    def fps(self):
        f = list(self.frames)
        return 1000 * len(f) / sum(f) if f and sum(f) else None

    def stop(self):
        if self.proc: self.proc.terminate()
        self.proc = None
        self.frames.clear()
