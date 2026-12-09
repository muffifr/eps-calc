"""The old EPS Calc window (Tkinter), as before version 22. Same calculation, same rates file (data/eps_rates.json)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "epscalc"))
os.makedirs(os.path.join(HERE, "data"), exist_ok=True)

import eps_room_calculator as E

if __name__ == "__main__":
    try:                                    # sharper text on Windows
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    E.App().mainloop()
