"""In-app updates for a Python app that is a plain folder of files (taken from Pivot Bot, where it has worked for months).
Used by EPS Calc as given in the user's update kit; only the settings below are changed.

How it works
  * The app is:   <ROOT>/run_app.py   +   <ROOT>/<PACKAGE>/__init__.py  (with  __version__ = "1.2.3")   + other files
  * Each release on GitHub has two files:  app.zip  and a small  version.json:
        {"version": "1.2.4", "zip": "https://.../app.zip", "notes": "What changed", "sha256": "..."}
  * The app asks the version.json link, compares versions, downloads the zip, checks the sha256, backs up the
    current package, swaps in the new one, installs new pip requirements if requirements.txt changed, restarts.
  * The user's data folder (DATA_DIR_NAME) and the names in KEEP are never touched.

Only the standard library is needed. If `truststore` and/or `certifi` are installed they are used for certificates
(fixes CERTIFICATE_VERIFY_FAILED behind antivirus / company proxies); curl is the last fallback. TLS checks are
never switched off.

Use:
    from myapp import updater as U
    info = U.check(update_url)                # {"current", "latest", "available", "notes", "zip_url", "sha256", "_zip"}
    if info["available"]:
        data = info["_zip"] or U.fetch(info["zip_url"])
        res = U.install_zip(data, data_dir, info["sha256"])    # {"version", "backup", "note"}
        subprocess.Popen(U.restart_command(port))   # then quit this process
    U.rollback(data_dir)                      # back to the newest backup
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

# ----------------------------------------------------------------------------- settings: change these per app
APP_NAME = "EPS Calc"                    # used in messages and the download User-Agent
PACKAGE = Path(__file__).resolve().parent.name   # the folder this file is in (e.g. "myapp"); holds __init__.py
ENTRY = "EPS Calc.pyw"                   # the start script next to the package (also how a zip is recognised)
DATA_DIR_NAME = "data"                   # the user's data folder next to the package: never overwritten
KEEP = {DATA_DIR_NAME, ".setup_done"}    # names at the top of the app folder that an update never overwrites
MAX_BYTES = 80 * 1024 * 1024             # biggest download accepted
# -----------------------------------------------------------------------------

APP_DIR = Path(__file__).resolve().parent        # <ROOT>/<PACKAGE>
ROOT = APP_DIR.parent
NO_CACHE = {"Cache-Control": "no-cache", "Pragma": "no-cache"}
NOWIN = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


class UpdateError(Exception):
    pass


def current_version() -> str:
    m = re.search(r'__version__\s*=\s*"([^"]+)"', (APP_DIR / "__init__.py").read_text(encoding="utf-8"))
    return m.group(1) if m else "0"


def vtuple(v):
    """'4.6.10' -> (4, 6, 10): numeric compare, so 4.6.10 > 4.6.9."""
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")[:4]) or (0,)


def direct_url(u: str) -> str:
    """Google Drive / GitHub 'blob' / Dropbox share links -> direct download links."""
    u = (u or "").strip()
    m = re.search(r"drive\.google\.com/file/d/([\w-]+)", u) or re.search(r"drive\.google\.com/(?:open|uc)\?(?:.*&)?id=([\w-]+)", u)
    if m:
        return f"https://drive.google.com/uc?export=download&id={m.group(1)}"
    m = re.match(r"https://github\.com/([^/]+)/([^/]+)/blob/(.+)", u)
    if m:
        return f"https://raw.githubusercontent.com/{m.group(1)}/{m.group(2)}/{m.group(3)}"
    if "dropbox.com" in u:
        return re.sub(r"[?&]dl=0", "", u) + ("&" if "?" in u else "?") + "dl=1"
    return u


def ssl_context():
    """Certificates to trust: the OS store (truststore: follows antivirus and company proxies like the browser),
    else Python's defaults plus certifi. Verification is never switched off."""
    import ssl
    try:
        import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:
        pass
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    return ctx


def _fetch_curl(url: str, limit: int) -> bytes:
    """Fallback: Windows 10/11 ship curl.exe, which checks certificates with Windows itself."""
    curl = shutil.which("curl.exe" if os.name == "nt" else "curl")
    if not curl:
        raise UpdateError("no curl")
    fd, tmp = tempfile.mkstemp(prefix="upd_dl_")
    os.close(fd)
    try:
        r = subprocess.run([curl, "-sS", "-L", "--fail", "--max-time", "120", "--max-filesize", str(limit),
                            "-A", f"{APP_NAME}-Updater", "-H", "Cache-Control: no-cache", "-H", "Pragma: no-cache",
                            "-o", tmp, url], capture_output=True, text=True, **NOWIN)
        if r.returncode != 0:
            raise UpdateError((r.stderr or "").strip() or f"curl exit code {r.returncode}")
        return Path(tmp).read_bytes()
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def fresh(url: str) -> str:
    """Ask every cache on the way (antivirus, proxy, CDN) for a fresh copy (?t=now). Signed links are left alone."""
    if re.search(r"[?&](X-Amz-|Signature=|sig=|token=)", url, re.I):
        return url
    return url + ("&" if "?" in url else "?") + f"t={int(time.time())}"


def fetch(url: str, limit=MAX_BYTES) -> bytes:
    url = direct_url(url)
    if not (url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
        raise UpdateError("The update link must start with https://")
    url = fresh(url)
    req = urllib.request.Request(url, headers={"User-Agent": f"{APP_NAME}-Updater", **NO_CACHE})
    try:
        with urllib.request.urlopen(req, timeout=30, context=ssl_context()) as r:
            data = r.read(limit + 1)
    except Exception as e:
        try:
            data = _fetch_curl(url, limit)
        except UpdateError as e2:
            raise UpdateError(f"Could not download the update: {e}" + ("" if str(e2) == "no curl" else f" (also tried curl: {e2})"))
    if len(data) > limit:
        raise UpdateError("The update file is too large.")
    return data


def zip_version(data: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UpdateError("The link did not return a zip file (Google Drive: share it as 'Anyone with the link').")
    for n in z.namelist():
        if n.endswith(f"{PACKAGE}/__init__.py"):
            m = re.search(r'__version__\s*=\s*"([^"]+)"', z.read(n).decode("utf-8", "replace"))
            if m:
                return m.group(1)
    raise UpdateError(f"That zip is not a {APP_NAME} package ({PACKAGE}/__init__.py not found).")


def check(url: str) -> dict:
    """The link can be a version.json (recommended) or the zip itself.
    -> {current, latest, available, notes, zip_url, sha256, _zip (the zip bytes if the link was the zip)}"""
    data = fetch(url)
    notes, sha, zip_data = "", None, None
    if data.lstrip()[:1] == b"{":
        try:
            m = json.loads(data.decode("utf-8"))
        except ValueError:
            raise UpdateError("The version.json at that link is not valid.")
        latest, notes, sha, zip_url = str(m.get("version", "")), m.get("notes", ""), m.get("sha256"), m.get("zip")
        if not zip_url:
            raise UpdateError("version.json has no 'zip' link.")
    else:
        zip_data, latest, zip_url = data, zip_version(data), url
    cur = current_version()
    return {"current": cur, "latest": latest, "available": vtuple(latest) > vtuple(cur),
            "notes": notes, "zip_url": zip_url, "sha256": sha, "_zip": zip_data}


def backups_dir(data_dir: Path) -> Path:
    d = Path(data_dir) / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def install_zip(data: bytes, data_dir: Path, sha256: str | None = None) -> dict:
    """Back up the current package, swap in the zip's, update pip requirements if they changed.
    -> {version, backup, note}. Raises UpdateError (nothing changed) on any problem before the swap."""
    if getattr(sys, "frozen", False):
        raise UpdateError("This is a frozen .exe build: it cannot update itself this way.")
    if sha256 and hashlib.sha256(data).hexdigest().lower() != sha256.lower():
        raise UpdateError("The downloaded file does not match its checksum (sha256). Nothing was changed.")
    new_ver = zip_version(data)
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if not n.endswith("/")]
    prefix = next((n[: -len(ENTRY)] for n in names if n.endswith(ENTRY)), None)
    if prefix is None:
        raise UpdateError(f"That zip has no {ENTRY}: not a {APP_NAME} package.")
    if not os.access(ROOT, os.W_OK):
        raise UpdateError(f"No permission to write to {ROOT}. Move the app to a normal folder (e.g. Documents).")
    tmp = Path(tempfile.mkdtemp(prefix="upd_"))
    try:
        for n in names:
            if not n.startswith(prefix):
                continue
            rel = n[len(prefix):]
            if not rel or ".." in rel.split("/") or rel.split("/")[0] in KEEP or rel.startswith("__"):
                continue
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(n))
        if not (tmp / PACKAGE / "__init__.py").exists():
            raise UpdateError(f"The update is missing {PACKAGE}/.")
        bk = backups_dir(data_dir) / f"v{current_version()}_{time.strftime('%Y%m%d_%H%M%S')}"
        bk.mkdir(parents=True)
        shutil.copytree(APP_DIR, bk / PACKAGE, ignore=shutil.ignore_patterns("__pycache__"))
        for f in ROOT.iterdir():
            if f.is_file() and f.name not in KEEP:
                shutil.copy2(f, bk / f.name)
        req = ROOT / "requirements.txt"
        old_req = req.read_text(encoding="utf-8") if req.exists() else ""
        shutil.rmtree(APP_DIR, ignore_errors=True)            # swap in the new code
        shutil.copytree(tmp / PACKAGE, APP_DIR)
        for f in tmp.iterdir():
            if f.is_file():
                shutil.copy2(f, ROOT / f.name)
            elif f.is_dir() and f.name != PACKAGE:
                shutil.copytree(f, ROOT / f.name, dirs_exist_ok=True)
        new_req = req.read_text(encoding="utf-8") if req.exists() else ""
        note = ""
        if new_req.strip() != old_req.strip():
            r = subprocess.run([sys.executable.replace("pythonw.exe", "python.exe"), "-m", "pip", "install", "-q",
                                "-r", str(req)], capture_output=True, text=True, **NOWIN)
            note = "" if r.returncode == 0 else "Some new components could not be installed automatically."
        return {"version": new_ver, "backup": str(bk), "note": note}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def list_backups(data_dir: Path) -> list:
    return sorted((b.name for b in backups_dir(data_dir).iterdir() if b.is_dir()),
                  key=lambda n: (backups_dir(data_dir) / n).stat().st_mtime, reverse=True)


def rollback(data_dir: Path, name: str | None = None) -> dict:
    bs = list_backups(data_dir)
    if not bs:
        raise UpdateError("There is no backup to go back to.")
    src = backups_dir(data_dir) / (name or bs[0])
    if not (src / PACKAGE).is_dir():
        raise UpdateError("That backup is incomplete.")
    ver = re.search(r'__version__\s*=\s*"([^"]+)"', (src / PACKAGE / "__init__.py").read_text(encoding="utf-8")).group(1)
    shutil.rmtree(APP_DIR, ignore_errors=True)
    shutil.copytree(src / PACKAGE, APP_DIR)
    for f in src.iterdir():
        if f.is_file():
            shutil.copy2(f, ROOT / f.name)
    return {"version": ver, "from": src.name}


def tidy_backups(data_dir: Path, keep: int = 5) -> int:
    """Keep only the newest `keep` backups. -> how many were removed."""
    gone = 0
    for n in list_backups(data_dir)[keep:]:
        shutil.rmtree(backups_dir(data_dir) / n, ignore_errors=True)
        gone += 1
    return gone


def restart_command(*extra: str) -> list:
    """The command that starts the app again (no console window on Windows). Start it with
    subprocess.Popen(cmd, cwd=ROOT), then quit this process. Pass e.g. "--restart", "--port", "8765"."""
    exe = sys.executable
    if exe.lower().endswith("python.exe") and Path(exe[:-10] + "pythonw.exe").exists():
        exe = exe[:-10] + "pythonw.exe"
    return [exe, str(ROOT / ENTRY), *extra]
