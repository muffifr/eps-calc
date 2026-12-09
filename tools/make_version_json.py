"""Makes version.json (used by the release workflow; also works by hand). From the update kit, plus the phone app.

   python tools/make_version_json.py app.zip https://github.com/YOU/REPO/releases/download/v24.0.1/app.zip "What changed" [APK_URL]

With an APK link, phone/EPS_Calc.apk and phone/apk_version.txt are read and "apk", "apk_sha256" and "apk_version"
are added: the phone app compares apk_version with its own version and downloads the APK.
"""
import hashlib
import io
import json
import os
import re
import sys
import zipfile

PACKAGE = "epscalc"                                 # <- same as in updater.py / release.py

if len(sys.argv) < 3:
    sys.exit(__doc__)
path, url = sys.argv[1], sys.argv[2]
notes = sys.argv[3] if len(sys.argv) > 3 else ""
apk_url = sys.argv[4] if len(sys.argv) > 4 else ""
data = open(path, "rb").read()
z = zipfile.ZipFile(io.BytesIO(data))
init = next(n for n in z.namelist() if n.endswith(f"{PACKAGE}/__init__.py"))
version = re.search(r'__version__\s*=\s*"([^"]+)"', z.read(init).decode()).group(1)
out = {"version": version, "zip": url, "notes": notes, "sha256": hashlib.sha256(data).hexdigest()}
if apk_url and os.path.isfile("phone/EPS_Calc.apk"):
    out["apk"] = apk_url
    out["apk_sha256"] = hashlib.sha256(open("phone/EPS_Calc.apk", "rb").read()).hexdigest()
    out["apk_version"] = open("phone/apk_version.txt").read().strip()
json.dump(out, open("version.json", "w"), indent=2)
print(f"version.json written for v{version}" + (f" (phone app {out['apk_version']})" if "apk" in out else ""))
