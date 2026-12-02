#!/usr/bin/env python3
"""check-contrast.py - measure the contrast of every text/background pair the UI uses.

    tools/check-contrast.py                      uses ~/walls/*  (or walls/ of this repo if ~/walls is empty)
    tools/check-contrast.py a.jpg b.png          only these images

For every wallpaper x mode (dark/light) x blur (off/on) it builds the scheme with colorgen.py and prints
the WORST value of each pair over all of them. Exit code 1 if a pair is below its limit.

Limits: text 4.5:1 (WCAG AA), "on/off" state difference and selection vs. its row 2.4:1 (the geometric
maximum when a state must stay distinct from BOTH the surface and the "on" color, see colorgen.balanced_between).
Glass (blur on) is checked against the worst possible blurred backdrop: pure black and pure white wallpaper.
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import colorgen as cg  # noqa: E402


def collect(args):
    if args:
        return args
    for d in (os.path.expanduser("~/walls"), os.path.join(HERE, "..", "walls")):
        files = []
        for ext in ("jpg", "jpeg", "png", "webp"):
            files += glob.glob(os.path.join(d, "**", f"*.{ext}"), recursive=True)
        if files:
            return sorted(files)
    return []


# (label, background token or "ui:<role>", foreground token, limit)
PAIRS = [
    ("text on panel",                         "surface",                   "on_surface",               4.5),
    ("text on card",                          "surface_container_high",    "on_surface",               4.5),
    ("muted text on card",                    "surface_container_high",    "on_surface_variant",       4.5),
    ("rofi/swaync: selected row text",        "primary",                   "on_primary",               4.5),
    ("rofi: selected row vs panel",           "surface",                   "primary",                  3.0),
    ("rofi: active row (connected) text",     "secondary_container",       "on_secondary_container",   4.5),
    ("rofi: urgent row text",                 "error_container",           "on_error_container",        4.5),
    ("rofi: selected+active text",            "tertiary",                  "on_tertiary",              4.5),
    ("rofi: selected+urgent text",            "error",                     "on_error",                 4.5),
    ("waybar: inactive dot vs bar",           "surface",                   "state_inactive",           2.4),
    ("unified bar: workspace dot on track",   "surface_container_high",    "outline",                  3.0),
    ("unified bar: active pill on track",     "surface_container_high",    "primary",                  4.5),
    ("waybar: inactive vs ACTIVE dot",        "state_inactive",            "primary",                  2.4),
    ("hover button text",                     "primary",                   "on_primary",               4.5),
    ("danger button text",                    "error",                     "on_error",                 4.5),
    ("battery charging on bar",               "surface",                   "success",                  3.0),
    ("battery critical on bar",               "surface",                   "error",                    3.0),
]


def worst_glass(c, mode, role, fg_token):
    """Lowest contrast of the text over the glass, over a pure black / mid-gray / pure white blurred backdrop."""
    rgb, a = cg.ui_surfaces(c, mode, True)[role]
    low = 99.0
    for back in (0.0, 0.5, 1.0):
        comp = tuple(a * x + (1 - a) * back for x in rgb)
        low = min(low, cg.contrast(comp, c[fg_token]))
    return low


def main():
    files = collect(sys.argv[1:])
    if not files:
        print("no wallpapers found", file=sys.stderr)
        return 2
    worst = {}
    worst_glass_panel = {}
    for path in files:
        try:
            found = cg.dominant_colors(path)
        except Exception as e:  # noqa: BLE001
            print(f"skip {path}: {e}", file=sys.stderr)
            continue
        sh, sc, th = cg.pick_seed(found)
        for mode in ("dark", "light"):
            c = cg.build_scheme(sh, sc, th, mode)
            for label, bgk, fgk, lim in PAIRS:
                v = cg.contrast(c[bgk], c[fgk])
                key = (label, mode)
                if key not in worst or v < worst[key][0]:
                    worst[key] = (v, os.path.basename(path), lim)
            for role, fg in (("panel", "on_surface"), ("card", "on_surface")):
                v = worst_glass(c, mode, role, fg)
                key = (f"GLASS {role}: text, worst backdrop", mode)
                if key not in worst_glass_panel or v < worst_glass_panel[key][0]:
                    worst_glass_panel[key] = (v, os.path.basename(path), 3.0)
    bad = 0
    print(f"{len(files)} wallpaper(s) checked. Worst value over all of them:\n")
    print(f"{'pair':44s} {'mode':6s} {'worst':>6s} {'limit':>6s}  wallpaper")
    for table in (worst, worst_glass_panel):
        for (label, mode), (v, wall, lim) in sorted(table.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            flag = "" if v >= lim else "  <-- BELOW LIMIT"
            bad += v < lim
            print(f"{label:44s} {mode:6s} {v:6.2f} {lim:6.1f}  {wall}{flag}")
    print("\nOK" if not bad else f"\n{bad} pair(s) below the limit")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
