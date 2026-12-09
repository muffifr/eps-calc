"""Publish an update to everyone using EPS Calc (from the update kit). Needs git and this repo on GitHub.

   python tools/release.py 24.0.1 "What changed"

Sets the version in epscalc/__init__.py, epscalc/eps_room_calculator.py (APP_VERSION) and
apk_source/AndroidManifest.xml (versionName, versionCode = major*100 + minor*10 + patch), commits everything and
pushes to main. GitHub then builds app.zip + version.json, tags v24.0.1 and makes a Release.
The phone app: build it first (apk_source/build_apk.sh, with the private key, never in the repo), put it in
phone/EPS_Calc.apk and its version in phone/apk_version.txt; the release then carries it too.
Releases happen only when the user says so, and the version must always go up.
"""
import re
import subprocess
import sys
from pathlib import Path

PACKAGE = "epscalc"
ROOT = Path(__file__).resolve().parent.parent
INIT = ROOT / PACKAGE / "__init__.py"
CALC = ROOT / PACKAGE / "eps_room_calculator.py"
MANIFEST = ROOT / "apk_source" / "AndroidManifest.xml"


def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, check=True, text=True, capture_output=True).stdout.strip()


def vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", v))


def set_version(new):
    INIT.write_text(re.sub(r'__version__\s*=\s*"[^"]+"', f'__version__ = "{new}"', INIT.read_text(encoding="utf-8")), encoding="utf-8")
    CALC.write_text(re.sub(r'^APP_VERSION = "[^"]+"', f'APP_VERSION = "{new}"', CALC.read_text(encoding="utf-8"), count=1,
                           flags=re.M), encoding="utf-8")
    if MANIFEST.exists():
        a, b, c = vt(new)[:3]
        m = MANIFEST.read_text(encoding="utf-8")
        m = re.sub(r'android:versionCode="\d+"', f'android:versionCode="{a * 100 + b * 10 + c}"', m)
        m = re.sub(r'android:versionName="[^"]+"', f'android:versionName="{new}"', m)
        MANIFEST.write_text(m, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) < 2 or not re.fullmatch(r"\d+\.\d+\.\d+", sys.argv[1]):
        sys.exit(__doc__)
    new, notes = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else f"Version {sys.argv[1]}")
    if vt(new)[1] > 9 or vt(new)[2] > 9:
        sys.exit("Keep the 2nd and 3rd numbers 0-9 (the phone's version code is major*100 + minor*10 + patch).")
    cur = re.search(r'__version__\s*=\s*"([^"]+)"', INIT.read_text(encoding="utf-8")).group(1)
    if vt(new) <= vt(cur) and "--same" not in sys.argv:
        sys.exit(f"{new} must be higher than the current version {cur}, or the apps will not offer it.")
    set_version(new)
    if "--no-push" in sys.argv:
        print(f"Version set to {new} (not committed).")
        sys.exit(0)
    try:
        git("add", "-A")
        git("commit", "-m", f"Release {new}\n\n{notes}")
        git("push")
    except subprocess.CalledProcessError as e:
        sys.exit(f"git failed: {e.stderr or e.stdout}")
    print(f"Released v{new}. GitHub is building it now (Actions tab); apps will offer it within a minute or two.")
