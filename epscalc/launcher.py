"""EPS Calc for the laptop: the phone app's screens in an Edge window (started by "EPS Calc.pyw").

A small local server (only this computer can reach it) runs eps_room_calculator.py, the same calculation as the
phone, and opens the screens in a Microsoft Edge app window. Close the window and this program stops by itself.

Folder:
  EPS Calc.pyw                 start this
  epscalc/                     the program; an update replaces everything in it (updater.py, from the update kit)
  data/                        the user's files, never touched by an update:
      eps_rates.json           rates, misc items, added items, quotation settings
      eps_jobs.json            saved jobs
      eps_current.json         the room on the screen when you last closed
      eps_invoice_draft.json   an invoice you were typing and did not save yet
      eps_settings.json        update link, check on start
      eps_calc_log.txt         errors, if any
      backups/                 the program as it was before each update (Updates page: Restore)
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))           # .../EPS Calc/epscalc
ROOT = os.path.dirname(HERE)                               # .../EPS Calc
WWW = os.path.join(HERE, "www")
DATA_DIR = os.path.join(ROOT, "data")
LOG = os.path.join(DATA_DIR, "eps_calc_log.txt")
PORT_FILE = os.path.join(DATA_DIR, "eps_calc_port.txt")
DATA = {"eps_store": "eps_rates.json", "eps_jobs": "eps_jobs.json", "eps_current": "eps_current.json",
        "eps_inv": "eps_invoice_draft.json", "eps_settings": "eps_settings.json",
        "eps_inv_log": "eps_invoice_log.json", "eps_sync": "eps_sync.json", "eps_sync_q": "eps_sync_queue.json"}
OLD_FILES = ["eps_rates.json", "eps_jobs.json", "eps_current.json", "eps_invoice_draft.json", "eps_calc_log.txt"]
CALLS = {"defaults", "calc", "normalise_store", "cost", "make_pdf", "drawing", "invoice_no", "invoice", "nudge"}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".png": "image/png", ".svg": "image/svg+xml", ".json": "application/json", ".ico": "image/x-icon"}
QUIET_LIMIT = 150          # seconds with no sign of the window: stop
BYE_LIMIT = 10             # seconds after the window says goodbye (a reload says hello again sooner)
NO_WINDOW_LIMIT = 15       # after an update restart: open a window if none has come back by then


def version():
    import re
    with open(os.path.join(HERE, "__init__.py"), encoding="utf-8") as f:
        m = re.search(r'__version__\s*=\s*"([^"]+)"', f.read())
    return m.group(1) if m else "0"


VERSION = version()


def log(msg):
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg.rstrip() + "\n")
    except OSError:
        pass


def alert(msg):
    log(msg)
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "EPS Calc", 0x10)
    except Exception:
        print(msg, file=sys.stderr)


OLD_PROGRAM = "EPS Calc (old program).pyw"


def saved_theme():
    """Appearance setting from data/eps_settings.json: Auto, Light or Dark ("" when not set)."""
    try:
        with open(os.path.join(DATA_DIR, "eps_settings.json"), encoding="utf-8") as f:
            t = json.load(f).get("theme", "")
        return t if t in ("Auto", "Light", "Dark") else ""
    except (OSError, ValueError, AttributeError):
        return ""


def move_old_files():
    """Before version 24 the files sat next to the program; they now live in data/. Files copied there by hand
    (from an older EPS Calc folder) are moved in on the next start, unless data/ already has that file."""
    os.makedirs(DATA_DIR, exist_ok=True)
    for name in OLD_FILES:
        src, dst = os.path.join(ROOT, name), os.path.join(DATA_DIR, name)
        if os.path.isfile(src) and not os.path.exists(dst):
            try:
                shutil.move(src, dst)
                log(f"moved {name} into the data folder")
            except OSError as e:
                log(f"could not move {name}: {e}")
    old = os.path.join(ROOT, OLD_PROGRAM)        # the old Tk window is no longer shipped (24.3.0): put it away, not deleted
    if os.path.isfile(old):
        try:
            keep = os.path.join(DATA_DIR, "old program")    # not in backups/: that is the Restore list
            os.makedirs(keep, exist_ok=True)
            shutil.move(old, os.path.join(keep, OLD_PROGRAM))
            log(f"moved {OLD_PROGRAM} to data/old program")
        except OSError as e:
            log(f"could not move {OLD_PROGRAM}: {e}")


API = None
U = None                   # the update kit's updater
LOCK = threading.Lock()
STATE = {"seen": time.time(), "bye": None, "pinged": False, "busy": False}
SEQ = {}                   # newest save number seen for each file
PENDING = {}               # the update found by the last check
PORT = 0


def load_api():
    global API, U
    sys.path[:0] = [os.path.join(WWW, "py"), HERE]      # www/py first: its small tkinter stand-in is used
    import phone_api
    API = phone_api
    from epscalc import updater
    U = updater


def restart_soon():
    """The kit's restart: answer the page first, then start the new program on the same port and quit."""
    def go():
        time.sleep(1.2)
        try:
            subprocess.Popen(U.restart_command("--restart", "--port", str(PORT)), cwd=ROOT, **U.NOWIN)
        except Exception:
            log("restart failed:\n" + traceback.format_exc())
        os._exit(0)
    threading.Thread(target=go, daemon=True).start()


def update_call(action, d):
    """Updates page. -> dict for the page; problems come back as {"ok": False, "error": message}."""
    try:
        if action == "check":
            r = U.check(d.get("url") or "")
            PENDING.clear()
            PENDING.update(zip=r.pop("_zip"), zip_url=r["zip_url"], sha256=r["sha256"], latest=r["latest"])
            return {"ok": True, **r}
        if action == "install":
            if STATE["busy"]:
                return {"ok": False, "error": "An update is already being installed."}
            if not PENDING.get("zip_url"):
                return {"ok": False, "error": "Check for updates first."}
            STATE["busy"] = True
            try:
                data = PENDING.get("zip") or U.fetch(PENDING["zip_url"])
                res = U.install_zip(data, DATA_DIR, PENDING.get("sha256"))
            except Exception:
                STATE["busy"] = False
                raise
            log(f"updated {VERSION} -> {res['version']}")
            restart_soon()
            return {"ok": True, **res}
        if action == "file":
            res = U.install_zip(base64.b64decode(d.get("b64", "").split(",")[-1]), DATA_DIR)
            log(f"updated from a file {VERSION} -> {res['version']}")
            restart_soon()
            return {"ok": True, **res}
        if action == "backups":
            return {"ok": True, "backups": U.list_backups(DATA_DIR), "current": VERSION}
        if action == "rollback":
            res = U.rollback(DATA_DIR, d.get("name") or None)
            log(f"restored {res['from']} (version {res['version']})")
            restart_soon()
            return {"ok": True, **res}
        return {"ok": False, "error": "unknown action"}
    except U.UpdateError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:
        log(traceback.format_exc())
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


class Handler(BaseHTTPRequestHandler):
    server_version = "EPSCalc"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="text/plain; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _local(self):          # only pages from this server may call it
        host = self.headers.get("Host", "")
        return host.split(":")[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._local():
            return self._send(403, "no")
        path = self.path.split("?")[0]
        STATE["seen"], STATE["bye"], STATE["pinged"] = time.time(), None, True
        if path == "/api/ping":
            return self._send(200, json.dumps({"app": "eps-calc", "version": VERSION, "pid": os.getpid()}), TYPES[".json"])
        if path == "/api/data":
            out = {}
            for key, name in DATA.items():
                try:
                    with open(os.path.join(DATA_DIR, name), encoding="utf-8") as f:
                        out[key] = f.read()
                except OSError:
                    out[key] = None
            return self._send(200, json.dumps(out), TYPES[".json"])
        if path == "/":
            path = "/index.html"
        full = os.path.normpath(os.path.join(WWW, path.lstrip("/").replace("/", os.sep)))
        if not full.startswith(WWW + os.sep) or not os.path.isfile(full):
            return self._send(404, "not found")
        with open(full, "rb") as f:
            body = f.read()
        if path == "/index.html":                  # the first screen follows the Appearance setting straight away
            body = body.replace(b'<meta name="eps-theme" content="">', f'<meta name="eps-theme" content="{saved_theme()}">'.encode())
        self._send(200, body, TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream"))

    def do_POST(self):
        if not self._local():
            return self._send(403, "no")
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode("utf-8") if n else ""
        path = self.path.split("?")[0]
        STATE["seen"] = time.time()
        if path == "/api/bye":
            STATE["bye"] = time.time()
            return self._send(200, "ok")
        STATE["bye"] = None
        if path.startswith("/api/call/"):
            fn = path[len("/api/call/"):]
            if fn not in CALLS:
                return self._send(404, "no such call")
            try:
                with LOCK:
                    a = json.loads(body) if body else []
                    res = getattr(API, fn)(*a)
                return self._send(200, json.dumps(res))
            except Exception as e:          # the screens show the last line, as on the phone
                if not isinstance(e, ValueError):
                    log(traceback.format_exc())
                return self._send(400, traceback.format_exc().rstrip() + "\n" + f"{type(e).__name__}: {e}")
        if path.startswith("/api/update/"):
            try:
                d = json.loads(body) if body else {}
            except ValueError:
                d = {}
            return self._send(200, json.dumps(update_call(path[len("/api/update/"):], d)), TYPES[".json"])
        if path.startswith("/api/data/"):
            key = path[len("/api/data/"):]
            if key not in DATA:
                return self._send(404, "no such data")
            p = os.path.join(DATA_DIR, DATA[key])
            try:
                n = int(self.path.split("n=")[1]) if "n=" in self.path else 0
            except ValueError:
                n = 0
            with LOCK:                         # a slow older save must not overwrite a newer one
                if n and n < SEQ.get(key, 0):
                    return self._send(200, "old")
                SEQ[key] = max(n, SEQ.get(key, 0))
                return self._write(key, p, body)
        return self._send(404, "not found")

    def _write(self, key, p, body):
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            if body == "":
                if os.path.exists(p):
                    os.remove(p)
            else:
                if key == "eps_store":     # the old program reads this file: keep it readable for it
                    body = json.dumps(json.loads(body), indent=1)
                tmp = p + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    f.write(body)
                os.replace(tmp, p)
            return self._send(200, "ok")
        except (OSError, ValueError) as e:
            log(f"could not write {p}: {e}")
            return self._send(500, f"Could not save {DATA[key]}: {e}")


def running_port():
    try:
        with open(PORT_FILE) as f:
            port = int(f.read().strip())
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            if json.loads(r.read()).get("app") == "eps-calc":
                return port
    except Exception:
        pass
    return None


def find_edge():
    names = []
    for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            names.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    for p in names:
        if os.path.isfile(p):
            return p
    for n in ("msedge", "microsoft-edge", "chromium", "chromium-browser", "google-chrome"):
        p = shutil.which(n)
        if p:
            return p
    return None


SHORTCUT_MARK = os.path.join(DATA_DIR, "eps_shortcut.txt")


def start_menu_shortcut():
    """Windows: put an "AAES" shortcut (AAES logo) in the Start menu, so the app can be found and pinned.
    Made again only when it is missing or the folder moved. Problems are only logged."""
    if os.name != "nt":
        return
    try:
        progs = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")
        lnk = os.path.join(progs, "AAES.lnk")
        exe = sys.executable
        if exe.lower().endswith("python.exe") and os.path.isfile(exe[:-10] + "pythonw.exe"):
            exe = exe[:-10] + "pythonw.exe"
        pyw = os.path.join(ROOT, "EPS Calc.pyw")
        ico = os.path.join(HERE, "aaes.ico")
        want = "|".join((lnk, exe, pyw, ico))
        try:
            with open(SHORTCUT_MARK, encoding="utf-8") as f:
                if f.read() == want and os.path.isfile(lnk):
                    return
        except OSError:
            pass
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:AAES_LNK);"
              "$s.TargetPath=$env:AAES_EXE;$s.Arguments='\"'+$env:AAES_PYW+'\"';"
              "$s.WorkingDirectory=$env:AAES_DIR;$s.IconLocation=$env:AAES_ICO+',0';"
              "$s.Description='AAES - EPS panel room calculator';$s.Save()")
        env = dict(os.environ, AAES_LNK=lnk, AAES_EXE=exe, AAES_PYW=pyw, AAES_DIR=ROOT, AAES_ICO=ico)
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-Command", ps], env=env, capture_output=True, text=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0 and os.path.isfile(lnk):
            with open(SHORTCUT_MARK, "w", encoding="utf-8") as f:
                f.write(want)
            log("Start menu shortcut AAES made")
        else:
            log(f"Start menu shortcut not made: {(r.stderr or r.stdout).strip()[:300]}")
    except Exception as e:
        log(f"Start menu shortcut not made: {e}")


def open_window(port):
    url = f"http://127.0.0.1:{port}/index.html?desk=1"
    edge = find_edge()
    if edge:
        prof = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "EPS Calc", "edge")
        try:
            subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={prof}", "--window-size=1440,900",
                              "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"],
                             close_fds=True)
            return
        except OSError as e:
            log(f"Edge did not start: {e}")
    webbrowser.open(url)


def watch(server, restarted, no_window):
    start = time.time()
    while True:
        time.sleep(1)
        now = time.time()
        if restarted and not STATE["pinged"] and now - start > NO_WINDOW_LIMIT and not no_window:
            restarted = False                  # nobody came back after the update: open a window ourselves
            STATE["seen"] = now
            open_window(PORT)
        if STATE["bye"] and now - STATE["bye"] > BYE_LIMIT or now - STATE["seen"] > QUIET_LIMIT:
            server.shutdown()
            return


def bind(port, wait):
    """Port 0 = any free port. After an update the old program may still hold the port for a moment: retry."""
    end = time.time() + wait
    while True:
        try:
            return ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError:
            if time.time() > end:
                raise
            time.sleep(0.5)


def main(argv=None):
    global PORT
    argv = list(sys.argv[1:] if argv is None else argv)
    restarted = "--restart" in argv
    no_window = "--no-window" in argv
    want = int(argv[argv.index("--port") + 1]) if "--port" in argv else 0
    move_old_files()
    if not restarted:
        port = running_port()
        if port:                           # already open: just open another window onto it
            open_window(port)
            return
    try:
        load_api()
    except Exception:
        alert("EPS Calc could not start the calculator.\n\n" + traceback.format_exc(limit=3) +
              "\nThe files must stay together: EPS Calc.pyw and the epscalc folder.")
        return
    try:
        U.tidy_backups(DATA_DIR, 5)
    except Exception:
        pass
    try:
        server = bind(want, 25 if restarted else 0)
    except OSError as e:
        if restarted:                      # the old port stayed busy: carry on with a new one
            try:
                server = bind(0, 0)
            except OSError as e2:
                alert(f"EPS Calc could not start: {e2}")
                return
            restarted = False
        else:
            alert(f"EPS Calc could not start: {e}")
            return
    PORT = server.server_address[1]
    try:
        with open(PORT_FILE, "w") as f:
            f.write(str(PORT))
    except OSError:
        pass
    STATE["seen"] = time.time()
    threading.Thread(target=watch, args=(server, restarted, no_window), daemon=True).start()
    if not no_window:
        threading.Thread(target=start_menu_shortcut, daemon=True).start()
    if no_window:
        print(PORT, flush=True)
    elif not restarted:
        open_window(PORT)
    try:
        server.serve_forever()
    finally:
        try:
            if running_port() is None and os.path.exists(PORT_FILE):
                os.remove(PORT_FILE)
        except OSError:
            pass
