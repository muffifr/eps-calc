"""EPS Calc (laptop). Double-click this file.

It opens the EPS Calc screens in a window; the program itself is in the epscalc folder and your files are in the
data folder (made on the first start). Updates: the Updates page in the side bar (they replace the epscalc folder
only, never the data folder). The old program: double-click "EPS Calc (old program).pyw".
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

try:
    from epscalc.launcher import main
except Exception:
    import traceback
    msg = ("EPS Calc could not start.\n\n" + traceback.format_exc(limit=3) +
           "\nKeep these together: EPS Calc.pyw and the epscalc folder.")
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, msg, "EPS Calc", 0x10)
    except Exception:
        print(msg, file=sys.stderr)
    raise SystemExit(1)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        from epscalc.launcher import alert
        alert("EPS Calc stopped with an error:\n\n" + traceback.format_exc(limit=4))
