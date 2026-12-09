#!/bin/bash
# Builds EPS_Calc.apk on Ubuntu 24.04 (no Android Studio, no Gradle).
#   sudo apt install android-sdk-platform-23 android-sdk-build-tools aapt zipalign apksigner openjdk-21-jdk-headless
# Pyodide (the Python that runs inside the app) comes from npm:  npm pack pyodide@314.0.8  then unpack it; set PYODIDE below.
# KEEP eps_calc.keystore (password: in the handoff notes, not here): an update only installs over the old app if signed with this same key.
# It is NEVER put in the GitHub repo (.gitignore): copy it into this folder (or set KEYSTORE=...) before building.
# Output: ../phone/EPS_Calc.apk and ../phone/apk_version.txt (the release workflow attaches them).
set -e
cd "$(dirname "$0")"
PYODIDE=${PYODIDE:-./pyodide_package}
KEYSTORE=${KEYSTORE:-eps_calc.keystore}
KS_PASS=${KS_PASS:?set KS_PASS to the key password (see the handoff notes)}
[ -f "$KEYSTORE" ] || { echo "No signing key ($KEYSTORE): copy eps_calc.keystore here."; exit 1; }
mkdir -p ../phone
BT=/usr/lib/android-sdk/build-tools/29.0.3; JAR=/usr/lib/android-sdk/platforms/android-23/android.jar
rm -rf build; mkdir -p build/gen build/obj build/apk/assets
cp -r ../epscalc/www build/apk/assets/www                       # the same screens as the laptop program
cp ../epscalc/eps_room_calculator.py build/apk/assets/www/py/   # the same calculation
mkdir -p build/apk/assets/www/pyodide
for f in pyodide.js pyodide.asm.mjs pyodide.asm.wasm python_stdlib.zip pyodide-lock.json; do cp "$PYODIDE/$f" build/apk/assets/www/pyodide/; done
find build/apk/assets -name __pycache__ -prune -exec rm -rf {} \;
aapt package -f -m -J build/gen -M AndroidManifest.xml -S res -I $JAR
javac --release 8 -nowarn -classpath $JAR -d build/obj src/com/aliabbas/epscalc/*.java build/gen/com/aliabbas/epscalc/R.java
$BT/dx --dex --output=build/apk/classes.dex build/obj
aapt package -f -M AndroidManifest.xml -S res -I $JAR -A build/apk/assets -F build/unsigned.apk
(cd build/apk && aapt add ../unsigned.apk classes.dex)
zipalign -f -p 4 build/unsigned.apk build/aligned.apk
apksigner sign --ks "$KEYSTORE" --ks-pass env:KS_PASS --key-pass env:KS_PASS --ks-key-alias epscalc \
  --min-sdk-version 24 --out ../phone/EPS_Calc.apk build/aligned.apk
sed -n 's/.*android:versionName="\([^"]*\)".*/\1/p' AndroidManifest.xml > ../phone/apk_version.txt
rm -rf build ../phone/EPS_Calc.apk.idsig
apksigner verify ../phone/EPS_Calc.apk && echo "Built ../phone/EPS_Calc.apk, version $(cat ../phone/apk_version.txt)"
