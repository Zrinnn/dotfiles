#!/usr/bin/env python3
"""check-theme-refs.py - catch broken color references in the Rofi / Waybar / SwayNC styles BEFORE you see them.

    tools/check-theme-refs.py

Builds the color files with colorgen.py for dark/light x blur off/on (from walls/default.jpg, or any image given
as the first argument) and checks, for every combination, that:
  * every  @name  and  var(name)  used in a .rasi file is defined (in the file itself or in something it @imports)
  * every  @name  used in a Waybar / SwayNC .css file is defined (@define-color, or in the generated colors css)
  * the generated rofi / css files contain the tokens the styles need
Rofi / GTK stay the final judge of syntax; this finds the typical "renamed a token, forgot a file" mistakes.
Exit code 1 if anything is unresolved.
"""
import glob
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CONFIG = os.path.join(ROOT, "config")

RASI_DECL = re.compile(r"(?<![\w-])([A-Za-z][\w-]*)\s*:\s*[^;{}]+;")
RASI_REF = re.compile(r"@([A-Za-z][\w-]*)|var\(\s*([A-Za-z][\w-]*)")
RASI_IMPORT = re.compile(r'@import\s+"([^"]+)"')
CSS_DEF = re.compile(r"@define-color\s+([\w-]+)")
CSS_REF = re.compile(r"(?<![\w-])@([A-Za-z][\w-]*)")
CSS_IMPORT = re.compile(r"@import\s+(?:url\()?['\"]([^'\"]+)['\"]")
KEYWORDS = {"import", "theme", "define-color"}


def strip_comments(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return re.sub(r"(?m)^\s*//.*$", "", s)


def resolve(path, home, relative_to):
    path = path.replace("__HOME__", home)
    if path.startswith("~"):
        path = home + path[1:]
    if not os.path.isabs(path):
        for base in (relative_to, os.path.join(home, ".config", "rofi")):
            if os.path.exists(os.path.join(base, path)):
                return os.path.join(base, path)
    return path


def rasi_defs(path, home, seen=None):
    seen = seen if seen is not None else set()
    if path in seen or not os.path.exists(path):
        return set(), [path] if not os.path.exists(path) else []
    seen.add(path)
    text = strip_comments(open(path, encoding="utf-8").read())
    names = {m.group(1) for m in RASI_DECL.finditer(text)}
    missing = []
    for imp in RASI_IMPORT.findall(text):
        sub, miss = rasi_defs(resolve(imp, home, os.path.dirname(path)), home, seen)
        names |= sub
        missing += miss
    return names, missing


def css_defs(path, home, seen=None):
    seen = seen if seen is not None else set()
    if path in seen or not os.path.exists(path):
        return set(), [path] if not os.path.exists(path) else []
    seen.add(path)
    text = strip_comments(open(path, encoding="utf-8").read())
    names = set(CSS_DEF.findall(text))
    missing = []
    for imp in CSS_IMPORT.findall(text):
        sub, miss = css_defs(resolve(imp, home, os.path.dirname(path)), home, seen)
        names |= sub
        missing += miss
    return names, missing


def main():
    image = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "walls", "default.jpg")
    problems = 0
    for mode in ("dark", "light"):
        for blur in ("off", "on"):
            with tempfile.TemporaryDirectory() as home:
                wal = os.path.join(home, ".cache", "wal")
                subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "colorgen.py"), "--image", image,
                                "--mode", mode, "--blur", blur, "--out", wal], check=True)
                # a fake ~/.config/rofi with the shape file the theme switcher would link
                rofi_home = os.path.join(home, ".config", "rofi")
                os.makedirs(rofi_home)
                subprocess.run(["cp", "-r", os.path.join(CONFIG, "rofi", "shared"), rofi_home], check=True)
                shutil_link = os.path.join(rofi_home, "shared", "shape.rasi")
                os.replace(os.path.join(rofi_home, "shared", "shape-capsule.rasi"), shutil_link)
                tag = f"[{mode}, blur {blur}]"
                for rasi in sorted(glob.glob(os.path.join(CONFIG, "rofi", "styles", "*.rasi"))):
                    defs, missing = rasi_defs(rasi, home)
                    text = strip_comments(open(rasi, encoding="utf-8").read())
                    refs = {a or b for a, b in RASI_REF.findall(text)} - KEYWORDS
                    bad = sorted(refs - defs)
                    for m in missing:
                        print(f"{tag} {os.path.basename(rasi)}: @import target not found: {m}")
                        problems += 1
                    if bad:
                        print(f"{tag} {os.path.basename(rasi)}: undefined {bad}")
                        problems += 1
                css_files = (glob.glob(os.path.join(CONFIG, "waybar", "theme*.css")) +
                             glob.glob(os.path.join(CONFIG, "waybar", "dock-*.css")) +
                             glob.glob(os.path.join(CONFIG, "swaync", "style-*.css")))
                for css in sorted(css_files):
                    defs, missing = css_defs(css, home)
                    text = strip_comments(open(css, encoding="utf-8").read())
                    refs = set(CSS_REF.findall(text)) - KEYWORDS
                    bad = sorted(refs - defs)
                    for m in missing:
                        print(f"{tag} {os.path.basename(css)}: @import target not found: {m}")
                        problems += 1
                    if bad:
                        print(f"{tag} {os.path.basename(css)}: undefined {bad}")
                        problems += 1
    n_rasi = len(glob.glob(os.path.join(CONFIG, "rofi", "styles", "*.rasi")))
    print(f"checked {n_rasi} rasi + {len(css_files)} css files x 4 color states: " +
          ("all references resolve" if not problems else f"{problems} problem(s)"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
