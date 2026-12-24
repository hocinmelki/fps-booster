"""عميل التفعيل."""
import base64, hashlib, json, platform, time, sys, urllib.error, urllib.request
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from core import DATA

# عنوان الخادم يُقرأ من server.txt بجانب التطبيق
try:
    _base = Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent
    SERVER = (_base / "server.txt").read_text("utf-8-sig").strip().rstrip("/")
except OSError:
    SERVER = ""
PUBLIC_KEY = "PaGlKZwwHzgC49WUfjRw8NYadujHSu1H2DASak19H2s="              # <-- من الأمر init
CACHE = DATA / "license.json"

def device_id():
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                        winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
        return hashlib.sha256(winreg.QueryValueEx(k, "MachineGuid")[0].encode()).hexdigest()

def verify(token):
    data = base64.b64decode(token["data"])
    Ed25519PublicKey.from_public_bytes(base64.b64decode(PUBLIC_KEY)).verify(base64.b64decode(token["sig"]), data)
    d = json.loads(data)
    return d["device"] == device_id() and d["exp"] > time.time()

def valid():
    try: return verify(json.loads(CACHE.read_text("utf-8"))["token"])
    except Exception: return False

def activate(key):
    if not SERVER.startswith("https://"): return "ضع ملف server.txt بجانب التطبيق"
    req = urllib.request.Request(SERVER + "/activate", headers={"Content-Type": "application/json",
          "User-Agent": "FPSBoosterPro"}, data=json.dumps({"key": key, "device": device_id()}).encode())
    try:
        with urllib.request.urlopen(req, timeout=10) as r: token = json.load(r)
        if not verify(token): return "رد الخادم غير صالح (تحقق من ساعة الجهاز)"
        CACHE.write_text(json.dumps({"key": key, "token": token}), "utf-8")
        return "تم التفعيل"
    except urllib.error.HTTPError as e:
        if e.code == 403: CACHE.unlink(missing_ok=True)
        try: return json.load(e)["error"]
        except Exception: return f"خطأ من الخادم: {e.code}"
    except Exception as e:
        return "صالح دون اتصال" if valid() else f"تعذر التفعيل: {e}"

def check():
    try: key = json.loads(CACHE.read_text("utf-8"))["key"]
    except Exception: return "التطبيق غير مفعّل: اضغط «تفعيل»"
    return "الترخيص: " + activate(key)

CONSENT = DATA / "consent2.json"

def consent():
    """True أو False حسب اختيار المستخدم، وNone إن لم يُسأل بعد."""
    try: return json.loads(CONSENT.read_text("utf-8")) is True
    except Exception: return None

def send_visit(user):
    try:
        body = json.dumps({"device": device_id(), "name": f"{user} @ {platform.node()}"}).encode()
        req = urllib.request.Request(SERVER + "/visit", data=body, headers={
              "Content-Type": "application/json", "User-Agent": "FPSBoosterPro"})
        if SERVER.startswith("https://"): urllib.request.urlopen(req, timeout=10).close()
    except Exception: pass

def login(user, password):
    """يعيد نصاً فارغاً عند النجاح، أو رسالة الخطأ."""
    if not SERVER.startswith("https://"): return "ضع ملف server.txt بجانب التطبيق"
    try:
        req = urllib.request.Request(SERVER + "/login", headers={"Content-Type": "application/json",
              "User-Agent": "FPSBoosterPro"}, data=json.dumps(
              {"user": user, "password": password, "device": device_id()}).encode())
        with urllib.request.urlopen(req, timeout=10) as r: token = json.load(r)
        return "" if verify(token) else "رد الخادم غير صالح"
    except urllib.error.HTTPError as e:
        try: return json.load(e)["error"]
        except Exception: return f"خطأ من الخادم: {e.code}"
    except Exception: return "تعذر الاتصال بالخادم أو التحقق من رده"
