#!/usr/bin/env python3
"""check-dockapps.py - self-test of the dock's app list (scripts/dockapps.py). No rofi, Hyprland or Waybar needed.

    tools/check-dockapps.py

It builds a pretend computer in a temporary folder (a few .desktop files, some programs, one app that is not
installed, one hidden, one terminal app) and checks: the short `app NAME` form, "first installed name wins",
hiding what is not installed, your own list replacing the defaults, the error messages, pinning / unpinning
(comments in your file stay), and pinning the focused window. Exit status 1 if anything fails.
"""
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
tmp = tempfile.mkdtemp(prefix="dockapps-test-")
apps_dir, bin_dir, conf_dir = (os.path.join(tmp, d) for d in ("apps", "bin", "waybar"))
for d in (apps_dir, bin_dir, conf_dir):
    os.makedirs(d)


def desktop(name, **kw):
    lines = ["[Desktop Entry]", "Type=Application"] + [f"{k}={v}" for k, v in kw.items()]
    with open(os.path.join(apps_dir, name + ".desktop"), "w") as f:
        f.write("\n".join(lines) + "\n")


def program(path):
    with open(path, "w") as f:
        f.write("#!/bin/sh\nexit 0\n")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)


desktop("org.kde.dolphin", Name="Dolphin", Exec="dolphin %u", Icon="system-file-manager")
desktop("kitty", Name="kitty", Exec="kitty", StartupWMClass="kitty", Icon="kitty")
desktop("zen", Name="Zen Browser", Exec=os.path.join(tmp, "zen-bin") + " %u", StartupWMClass="zen", Icon="zen")
desktop("firefox", Name="Firefox", Exec="firefox %u", StartupWMClass="firefox", Icon="firefox")   # NOT installed
desktop("htop", Name="htop", Exec="htop", Terminal="true")
desktop("hidden-helper", Name="Helper", Exec="helper", NoDisplay="true")
for prog in ("dolphin", "kitty", "htop", "helper"):
    program(os.path.join(bin_dir, prog))
program(os.path.join(tmp, "zen-bin"))

os.environ.update(HOME=tmp, DOCK_CONF=os.path.join(conf_dir, "dock-apps.conf"), DOCK_APP_DIRS=apps_dir,
                  DOCK_CACHE=os.path.join(tmp, "cache"), DOCK_PANELS="/nonexistent",
                  PATH=bin_dir + os.pathsep + os.environ["PATH"])
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import dockapps  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("  ok    " if cond else "  FAIL  ") + name + (f"   [{detail}]" if detail and not cond else ""))
    if not cond:
        fails.append(name)


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def shown(settings_entries=None):
    s, entries, personal = dockapps.read_files()
    apps, hidden, problems = dockapps.resolve_all(entries, True)
    return {a["id"]: a for a in apps}, hidden, problems, personal, s


# ---- the default list ----------------------------------------------------------------------------------------
write(dockapps.CONF, """@size 40
app dolphin,nautilus id=files
app kitty,alacritty id=terminal
app zen-browser,zen,firefox id=browser
app firefox id=ff
app nothing-like-this id=ghost
long | - | kitty | | Long form
""")
print("default list")
apps, hidden, problems, personal, s = shown()
check("short form finds label, class, command and icon in the .desktop file",
      apps["files"]["label"] == "Dolphin" and apps["files"]["command"] == "dolphin"
      and "org.kde.dolphin" in apps["files"]["classes"] and apps["files"]["icon"] == "system-file-manager")
check("the first installed of several names wins (zen-browser has no file, zen does)", apps["browser"]["label"] == "Zen Browser")
check("a .desktop file beats a plain command with the same name",
      apps["terminal"]["desktop_id"] == "kitty" and "kitty" in apps["terminal"]["classes"])
check("an app that is not installed is hidden, not shown", "ff" not in apps and any(a["id"] == "ff" for a in hidden))
check("a name that exists nowhere is hidden too", any(a["id"] == "ghost" for a in hidden))
check("the long `id | class | command | icon | label` form still works", apps["long"]["label"] == "Long form")
check("the % placeholders of Exec= are removed", "%" not in apps["browser"]["command"])
check("settings come from the file", s.get("size") == "40" and not personal)

# ---- your own list replaces the defaults ---------------------------------------------------------------------
print("your own list")
write(dockapps.LOCAL_CONF, '@size 30\n# a comment\napp kitty label="My Terminal"\napp htop\napp mail command="kitty -e true" icon=glyph:X label=Mail class=Kitty\n')
apps, hidden, problems, personal, s = shown()
check("it replaces the default apps", personal and set(apps) == {"kitty", "htop", "mail"}, str(list(apps)))
check("its settings override the default ones", s["size"] == "30")
check("label= overrides what the .desktop file says", apps["kitty"]["label"] == "My Terminal")
check("a terminal app is opened in a terminal", apps["htop"]["command"].endswith("htop") and apps["htop"]["command"].startswith("kitty"))
check("an app with your own command is installed if that command exists", apps["mail"]["installed"] and apps["mail"]["classes"] == ["Kitty"])

# ---- mistakes ------------------------------------------------------------------------------------------------
print("mistakes")
write(dockapps.LOCAL_CONF, 'app kitty\napp kitty\napp foo bogus=1\napp "open\nBad Id | - | kitty | | x\nnonsense line\n')
_, _, problems, _, _ = shown()
by_line = {p[1]: p[3] for p in problems}
check("duplicate ids are reported with their line", 2 in by_line and "twice" in by_line[2])
check("an unknown option is reported", 3 in by_line and "bogus" in by_line[3])
check("a broken quote is reported", 4 in by_line and "quot" in by_line[4])
check("a bad id is reported", 5 in by_line and "bad id" in by_line[5])
check("a line that is nothing is reported", 6 in by_line)

# ---- pinning and unpinning -----------------------------------------------------------------------------------
print("pinning")
os.remove(dockapps.LOCAL_CONF)
check("pinning creates your list from the defaults first", dockapps.ensure_local() and os.path.exists(dockapps.LOCAL_CONF))
with open(dockapps.LOCAL_CONF) as f:
    text = f.read()
check("... with a header and the default apps in it", "YOUR dock apps" in text and "app dolphin,nautilus id=files" in text)
state, app = dockapps.pin("htop")
check("pin adds an app", state == "pinned" and app["label"] == "htop")
state, _ = dockapps.pin("htop")
check("pinning the same app again says so", state == "already")
state, _ = dockapps.pin("dolphin")
check("an app already shown by a line (here `dolphin,nautilus`) counts as pinned", state == "already")
state, _ = dockapps.pin("firefox")
check("an app only LISTED as an alternative does not count as pinned", state == "pinned")
with open(dockapps.LOCAL_CONF) as f:
    htop_line = [i for i, l in enumerate(f.read().splitlines(), 1) if l.strip() == "app htop"][0]
dockapps.remove_line(htop_line)
with open(dockapps.LOCAL_CONF) as f:
    after = f.read()
check("removing a line removes exactly that app", "app htop" not in after and "app firefox" in after)
check("... and keeps your comments and the other lines", "YOUR dock apps" in after and "app dolphin,nautilus id=files" in after)

# ---- the focused window --------------------------------------------------------------------------------------
print("pin the focused window")
active = os.path.join(tmp, "active.json")
write(active, json.dumps({"class": "zen", "pid": 1}))
os.environ["DOCK_ACTIVE_JSON"] = active
before = open(dockapps.LOCAL_CONF).read()
code = dockapps.cmd_pin_active()
check("a window whose app is already shown is not pinned twice", code == 0 and open(dockapps.LOCAL_CONF).read() == before)
write(active, json.dumps({"class": "dolphin-extra", "pid": 1}))
desktop("dolphin-extra", Name="Extra", Exec="dolphin --extra", StartupWMClass="dolphin-extra")
os.remove(os.path.join(tmp, "cache", "desktop-index.json"))
code = dockapps.cmd_pin_active()
check("a window whose app has a .desktop file is pinned by that file", code == 0 and "app dolphin-extra" in open(dockapps.LOCAL_CONF).read())
sleeper = subprocess.Popen(["sleep", "30"])
write(active, json.dumps({"class": "Weird.App", "pid": sleeper.pid}))
code = dockapps.cmd_pin_active()
sleeper.kill()
last = open(dockapps.LOCAL_CONF).read().strip().splitlines()[-1]
check("a window without one is pinned with the command it was started with",
      code == 0 and "command=" in last and "class=Weird.App" in last and shlex.split(last)[0] == "app", last)
write(active, json.dumps({"class": "", "pid": 0}))
check("no focused window: nothing is changed, exit status 1", dockapps.cmd_pin_active() == 1)

print("\nALL OK" if not fails else f"\n{len(fails)} check(s) FAILED: {fails}")
sys.exit(1 if fails else 0)
