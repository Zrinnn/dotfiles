#!/usr/bin/env python3
"""dockapps.py - the list of apps pinned in the dock: reading it, checking it and editing it.

dock.py (the dock / unified bar) uses this module; you normally call it through dock.py:

    dock.py list           show the apps the dock will use, and which ones are hidden
    dock.py check          find mistakes in the lists, with the line number
    dock.py pick           (SUPER + ALT + A) pick an installed app from a menu and pin it
    dock.py unpin          (SUPER + ALT + R) pick a pinned app from a menu and remove it
    dock.py pin NAME...    pin app(s) by name:  dock.py pin firefox  /  dock.py pin org.kde.dolphin
    dock.py pin-active     (SUPER + ALT + F) pin the app of the window that has focus
    dock.py init           create your own list (dock-apps.local.conf) from the defaults

TWO FILES, IN ~/.config/waybar:
    dock-apps.conf         the DEFAULTS and the settings. The installer replaces it, do not keep your choices here.
    dock-apps.local.conf   YOURS. Never touched by the installer or git. As soon as it holds an `app` line it REPLACES
                           the default list (settings in it override the default settings).

A LINE IN A LIST (one app per line; a line that starts with # is a comment):

    app firefox                         the short form: say WHICH app, everything else is found in its .desktop file
    app firefox label="Web" icon=web-browser           ... and change what you like
    app zen-browser,firefox,chromium id=browser        several names: the first one that is installed is used
    app mail command="firefox --new-window https://mail.example.com" icon=internet-mail label=Mail class=firefox

        options:  id=  class=  command=  icon=  label=       (class = window class(es) used to find the running app;
                                                              several: class=zen,Zen)
        "firefox" can be a .desktop name (firefox, org.kde.dolphin), the app's name as shown in menus ("Dolphin")
        or a command. Apps that are NOT installed are left out of the dock (@hide-missing false shows them anyway).

    id | class | command | icon | label           the long form, every field written out (for launchers, scripts)

Everything here is plain standard library Python. Environment overrides (for testing): DOCK_CONF, DOCK_LOCAL_CONF,
DOCK_CACHE, DOCK_APP_DIRS, DOCK_PANELS, DOCK_ACTIVE_JSON.
"""
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

HOME = os.path.expanduser("~")
CONF = os.environ.get("DOCK_CONF", f"{HOME}/.config/waybar/dock-apps.conf")
LOCAL_CONF = os.environ.get("DOCK_LOCAL_CONF", os.path.join(os.path.dirname(CONF), "dock-apps.local.conf"))
CACHE = os.environ.get("DOCK_CACHE", f"{HOME}/.cache/dock")
PANELS = os.environ.get("DOCK_PANELS", os.path.join(os.path.dirname(os.path.abspath(__file__)), "panels.sh"))
APP_KEYS = ("id", "class", "command", "cmd", "icon", "label")
TERMINALS = (("kitty", "kitty "), ("alacritty", "alacritty -e "), ("foot", "foot "), ("wezterm", "wezterm start -- "),
             ("konsole", "konsole -e "), ("gnome-terminal", "gnome-terminal -- "), ("xterm", "xterm -e "))


# ----------------------------------------------------------------------------------------------
# the .desktop files installed on this computer
# ----------------------------------------------------------------------------------------------
def app_dirs():
    env = os.environ.get("DOCK_APP_DIRS")
    if env:
        return [d for d in env.split(":") if d]
    dirs = [f"{HOME}/.local/share/applications", "/usr/share/applications",
            "/var/lib/flatpak/exports/share/applications", f"{HOME}/.local/share/flatpak/exports/share/applications"]
    for d in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        if d:
            dirs.append(os.path.join(d, "applications"))
    return dirs


def clean_exec(cmd):
    """Exec= of a .desktop file without its %u %F ... placeholders."""
    cmd = cmd.replace("%%", "\0")
    return " ".join(re.sub(r"%[A-Za-z]", "", cmd).replace("\0", "%").split())


def first_word(cmd):
    """The program of a command line (skips `env VAR=value`)."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = cmd.split()
    for w in words:
        if w == "env" or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", w):
            continue
        return w
    return ""


def command_exists(cmd):
    word = os.path.expanduser(first_word(cmd))
    if not word:
        return False
    if "/" in word:
        return os.access(word, os.X_OK)
    return shutil.which(word) is not None


def desktop_index():
    """Every installed application: [{id, name, exec, icon, wm, hidden, terminal, tryexec}]. Cached; rebuilt when a
    folder of .desktop files changes."""
    dirs = [d for d in app_dirs() if os.path.isdir(d)]
    stamp = [[d, os.path.getmtime(d)] for d in dirs]
    cache = os.path.join(CACHE, "desktop-index.json")
    try:
        with open(cache, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("stamp") == stamp:
            return data["entries"]
    except (OSError, ValueError):
        pass
    entries, seen = [], set()
    for d in dirs:                                         # earlier folders win (your own ~/.local first)
        for path in sorted(glob.glob(os.path.join(d, "*.desktop"))):
            app_id = os.path.basename(path)[:-8]
            if app_id in seen:
                continue
            kv = {}
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("[") and kv:
                            break                           # only the [Desktop Entry] part
                        m = re.match(r"^(Type|Name|Exec|TryExec|Icon|StartupWMClass|NoDisplay|Hidden|Terminal)=(.*)$", line)
                        if m and m.group(1) not in kv:
                            kv[m.group(1)] = m.group(2)
            except OSError:
                continue
            if kv.get("Type", "Application") != "Application" or not kv.get("Exec"):
                continue
            seen.add(app_id)
            entries.append({
                "id": app_id, "name": kv.get("Name", app_id), "exec": kv["Exec"], "icon": kv.get("Icon", ""),
                "wm": kv.get("StartupWMClass", ""), "tryexec": kv.get("TryExec", ""),
                "hidden": kv.get("NoDisplay", "").lower() == "true" or kv.get("Hidden", "").lower() == "true",
                "terminal": kv.get("Terminal", "").lower() == "true"})
    try:
        os.makedirs(CACHE, exist_ok=True)
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"stamp": stamp, "entries": entries}, f)
    except OSError:
        pass
    return entries


def match_desktop(name, index):
    """The .desktop entry that `name` means: its file name, its window class, its Name, or its program."""
    n = name.strip().lower()
    if not n:
        return None
    tests = (lambda e: e["id"].lower() == n,
             lambda e: e["wm"].lower() == n,
             lambda e: e["name"].lower() == n,
             lambda e: os.path.basename(first_word(e["exec"])).lower() == n,
             lambda e: e["id"].lower().endswith("." + n))
    for test in tests:
        hits = [e for e in index if test(e)]
        if hits:
            return sorted(hits, key=lambda e: (e["hidden"], len(e["id"])))[0]
    return None


def desktop_installed(d):
    if d["tryexec"] and not command_exists(d["tryexec"]):
        return False
    return command_exists(clean_exec(d["exec"]))


def terminal_prefix():
    for prog, prefix in TERMINALS:
        if shutil.which(prog):
            return prefix
    return "xterm -e "


# ----------------------------------------------------------------------------------------------
# reading the lists
# ----------------------------------------------------------------------------------------------
def sanitize_id(text):
    return re.sub(r"[^a-z0-9_-]+", "-", text.lower()).strip("-") or "app"


def parse_file(path):
    """-> (settings, entries). An entry is {kind, file, line, raw, ...}; a broken line gets an "error" instead."""
    settings, entries = {}, []
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return settings, entries
    for n, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        base = {"file": path, "line": n, "raw": raw}
        if line.startswith("@"):
            key, _, val = line[1:].partition(" ")
            settings[key.strip()] = re.sub(r"\s+#.*$", "", val.strip())
        elif line == "app" or line.startswith("app "):
            entries.append({**base, **parse_app_line(line)})
        else:
            parts = [p.strip() for p in re.sub(r"\s+#.*$", "", line).split("|")]
            if len(parts) < 3:
                entries.append({**base, "kind": "pipe", "error": "not an `app` line and not `id | class | command | icon | label`"})
                continue
            parts += [""] * (5 - len(parts))
            e = {**base, "kind": "pipe", "fields": parts[:5]}
            if not re.fullmatch(r"[a-z0-9_-]+", parts[0]):
                e["error"] = f"bad id '{parts[0]}' (use a-z 0-9 _ -)"
            entries.append(e)
    return settings, entries


def parse_app_line(line):
    try:
        toks = shlex.split(line, comments=True)
    except ValueError as err:
        return {"kind": "app", "error": f"cannot read the line ({err}); check the quotes"}
    if len(toks) < 2:
        return {"kind": "app", "error": "`app` needs a name, for example:  app firefox"}
    opts = {}
    for t in toks[2:]:
        k, sep, v = t.partition("=")
        if not sep or k not in APP_KEYS:
            return {"kind": "app", "error": f"unknown option '{t}' (options: id= class= command= icon= label=)"}
        opts["command" if k == "cmd" else k] = v
    cands = [c.strip() for c in toks[1].split(",") if c.strip()]
    if "id" in opts and not re.fullmatch(r"[a-z0-9_-]+", opts["id"]):
        return {"kind": "app", "error": f"bad id '{opts['id']}' (use a-z 0-9 _ -)"}
    return {"kind": "app", "candidates": cands, "opts": opts}


def read_files():
    """-> (settings, entries, personal). Your own list replaces the default one as soon as it has an app in it."""
    s_def, e_def = parse_file(CONF)
    s_loc, e_loc = parse_file(LOCAL_CONF)
    return {**s_def, **s_loc}, (e_loc if e_loc else e_def), bool(e_loc)


def resolve_entry(e, index=None):
    """An entry -> the app dict the dock uses: id, classes, command, icon, label (+ installed, desktop_id, tried)."""
    index = desktop_index() if index is None else index
    app = {"id": "", "classes": [], "command": "", "icon": "", "label": "", "installed": False,
           "desktop_id": None, "found": None, "tried": [], "entry": e}
    if e.get("error"):
        return app
    if e["kind"] == "pipe":
        f = e["fields"]
        app.update(id=f[0], classes=[c.strip() for c in f[1].split(",") if c.strip() and c.strip() != "-"],
                   command=os.path.expanduser(f[2]), icon=f[3], label=f[4] or f[0].capitalize())
        app["installed"] = command_exists(app["command"]) if app["command"] else True
        return app

    opts, cands = e["opts"], e["candidates"]
    found, desk = None, None
    app["tried"] = list(cands)
    for cand in cands:                                     # pass 1: a .desktop file (best icon, label and class)
        d = match_desktop(cand, index)
        if d and desktop_installed(d):
            found, desk = cand, d
            break
    if not found:
        for cand in cands:                                 # pass 2: a plain command
            if shutil.which(cand):
                found = cand
                break
    app["found"] = found                                   # which of the names you wrote was used
    if desk:
        base = os.path.basename(first_word(clean_exec(desk["exec"])))
        cmd = clean_exec(desk["exec"])
        if desk["terminal"]:
            cmd = terminal_prefix() + cmd
        classes = [c for c in (desk["wm"], desk["id"], desk["id"].lower(), found, found.lower(), base, base.lower()) if c]
        app.update(command=cmd, icon=desk["icon"], label=desk["name"], classes=list(dict.fromkeys(classes)),
                   desktop_id=desk["id"], installed=True)
    elif found:
        app.update(command=found, label=found.capitalize(), classes=list(dict.fromkeys([found, found.lower()])),
                   installed=True)
    else:
        app["label"] = cands[0].capitalize() if cands else ""
    # what you wrote wins over what was found
    if "command" in opts:
        app["command"] = os.path.expanduser(opts["command"])
        app["installed"] = command_exists(app["command"])
        if not app["classes"]:
            app["classes"] = [os.path.basename(first_word(app["command"]))]
    if "class" in opts:
        app["classes"] = [c.strip() for c in opts["class"].split(",") if c.strip()]
    if "icon" in opts:
        app["icon"] = opts["icon"]
    if "label" in opts:
        app["label"] = opts["label"]
    app["id"] = opts.get("id") or sanitize_id(found or (cands[0] if cands else "app"))     # the name you wrote
    return app


def resolve_all(entries, hide_missing=True):
    """-> (apps for the dock, hidden apps, problems). Duplicates of an id are dropped (the first one stays)."""
    index = desktop_index()
    apps, hidden, problems, seen = [], [], [], set()
    for e in entries:
        if e.get("error"):
            problems.append((e["file"], e["line"], "error", e["error"]))
            continue
        a = resolve_entry(e, index)
        if a["id"] in seen:
            problems.append((e["file"], e["line"], "error", f"the id '{a['id']}' is used twice (give one id=...)"))
            continue
        seen.add(a["id"])
        if a["installed"] or not hide_missing:
            apps.append(a)
        else:
            hidden.append(a)
    return apps, hidden, problems


# ----------------------------------------------------------------------------------------------
# editing your own list
# ----------------------------------------------------------------------------------------------
HEADER = """# =====================================================================
# dock-apps.local.conf - YOUR dock apps. The installer and git never touch this file.
#
# While it has at least one `app` line, it REPLACES the default list of dock-apps.conf.
# (Settings such as @size or @autohide written here override the defaults too.)
#
# One app per line:        app firefox
# Change what you like:    app firefox label="Web" icon=web-browser
# Several names, the first installed one is used:   app zen-browser,firefox,chromium id=browser
# Delete a line (or put a # in front of it) to take the app out of the dock.
# More examples to copy: dock-apps.local.example      After editing:  ~/scripts/panels.sh refresh
# SUPER + ALT + A / R / F pin, unpin, or pin the focused window's app without opening this file.
# =====================================================================
"""


def ensure_local():
    """Create your own list from the default one (so pinning / unpinning has something to edit). -> True if created."""
    if os.path.exists(LOCAL_CONF):
        return False
    _, entries = parse_file(CONF)
    os.makedirs(os.path.dirname(LOCAL_CONF), exist_ok=True)
    with open(LOCAL_CONF, "w", encoding="utf-8") as f:
        f.write(HEADER + "\n" + "\n".join(e["raw"] for e in entries if not e.get("error")) + "\n")
    return True


def notify(message):
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "-t", "3000", "Dock", message], capture_output=True)
    else:
        print(message)


def apply_changes():
    """Make the dock show the new list: panels.sh regenerates the config and reloads what runs."""
    if os.path.exists(PANELS):
        subprocess.run([PANELS, "refresh"], capture_output=True)


def pin(name, opts=None):
    """Add `app NAME ...` to your list. -> (state, app dict). state: "pinned" | "already"."""
    ensure_local()
    index = desktop_index()
    _, entries = parse_file(LOCAL_CONF)
    desk = match_desktop(name, index)
    key = (desk["id"] if desk else name).lower()
    taken = set()
    for e in entries:
        if e.get("error"):
            continue
        a = resolve_entry(e, index)
        taken.add(a["id"])
        # "already pinned" = this line really shows that app (not merely lists its name as an alternative)
        if a["installed"] and ((a["desktop_id"] and a["desktop_id"].lower() == key)
                               or (a["found"] and a["found"].lower() == key)):
            return "already", a
    parts = ["app", shlex.quote(desk["id"] if desk else name)]
    new_id = sanitize_id(desk["id"] if desk else name)
    if new_id in taken:
        n = 2
        while f"{new_id}-{n}" in taken:
            n += 1
        parts.append(f"id={new_id}-{n}")
    for k, v in (opts or {}).items():
        parts.append(f"{k}={shlex.quote(v)}")
    with open(LOCAL_CONF, "r", encoding="utf-8") as f:
        text = f.read()
    with open(LOCAL_CONF, "w", encoding="utf-8") as f:
        f.write(text.rstrip("\n") + "\n" + " ".join(parts) + "\n")
    _, entries = parse_file(LOCAL_CONF)
    return "pinned", resolve_entry(entries[-1], index)


def remove_line(line_no):
    ensure_local()
    with open(LOCAL_CONF, "r", encoding="utf-8") as f:
        lines = f.read().split("\n")
    del lines[line_no - 1]
    with open(LOCAL_CONF, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ----------------------------------------------------------------------------------------------
# the menus (rofi)
# ----------------------------------------------------------------------------------------------
def rofi_pick(labels, prompt):
    """Show a searchable menu, -> the index chosen (or None)."""
    theme = os.path.join(HOME, ".config/rofi/styles/theme-switcher.rasi")
    cmd = ["rofi", "-dmenu", "-i", "-p", prompt, "-format", "i"]
    if os.path.exists(theme):
        cmd += ["-theme", theme]
    cmd += ["-theme-str", "listview { lines: 12; }"]
    try:
        r = subprocess.run(cmd, input="\n".join(labels), capture_output=True, text=True)
    except OSError:
        print("dock: rofi is not installed", file=sys.stderr)
        return None
    out = r.stdout.strip()
    return int(out) if out.isdigit() else None


def installed_apps():
    return sorted((e for e in desktop_index() if not e["hidden"] and desktop_installed(e)),
                  key=lambda e: e["name"].lower())


def cmd_pick():
    ensure_local()
    settings, entries, _ = read_files()
    pinned = {a["desktop_id"] for a in (resolve_entry(e) for e in entries if not e.get("error")) if a["desktop_id"]}
    apps = [a for a in installed_apps() if a["id"] not in pinned]
    if not apps:
        notify("Every installed app is already in the dock")
        return 0
    i = rofi_pick([f"{a['name']}   ·   {a['id']}" for a in apps], "Pin to dock")
    if i is None:
        return 0
    state, app = pin(apps[i]["id"])
    notify(f"{app['label']} is already in the dock" if state == "already" else f"{app['label']} pinned to the dock")
    apply_changes()
    return 0


def cmd_unpin():
    ensure_local()
    _, entries = parse_file(LOCAL_CONF)
    entries = [e for e in entries if not e.get("error")]
    if not entries:
        notify("There is nothing pinned")
        return 0
    index = desktop_index()
    apps = [resolve_entry(e, index) for e in entries]
    i = rofi_pick([f"{a['label'] or a['id']}   ·   {'not installed, hidden' if not a['installed'] else a['id']}"
                   for a in apps], "Remove from dock")
    if i is None:
        return 0
    remove_line(entries[i]["line"])
    notify(f"{apps[i]['label'] or apps[i]['id']} removed from the dock")
    apply_changes()
    return 0


def cmd_pin(names):
    for name in names:
        state, app = pin(name)
        print(f"{app['label'] or name}: {'already in your list' if state == 'already' else 'pinned'}"
              + ("" if app["installed"] else "   (NOT installed: it will stay hidden until it is)"))
    apply_changes()
    return 0


def cmd_pin_active():
    override = os.environ.get("DOCK_ACTIVE_JSON")
    try:
        if override:
            with open(override, encoding="utf-8") as f:
                win = json.load(f)
        else:
            win = json.loads(subprocess.run(["hyprctl", "activewindow", "-j"], capture_output=True, text=True,
                                            timeout=2).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        win = {}
    cls = win.get("class") or ""
    if not cls:
        notify("No window has focus")
        return 1
    desk = match_desktop(cls, desktop_index())
    opts = {}
    name = cls
    if desk:
        name = desk["id"]
        if cls.lower() not in {c.lower() for c in (desk["wm"], desk["id"]) if c}:
            opts["class"] = cls                              # the real class of this window, so "running" is found
    else:                                                    # no .desktop file: start it the way it was started
        try:
            with open(f"/proc/{win.get('pid', 0)}/cmdline", "rb") as f:
                args = [a for a in f.read().decode(errors="ignore").split("\0") if a]
        except OSError:
            args = []
        if not args:
            notify(f"Cannot tell how {cls} is started; add it by hand (see dock-apps.local.example)")
            return 1
        opts = {"command": shlex.join(args), "class": cls, "label": cls}
        name = sanitize_id(cls)
    state, app = pin(name, opts)
    notify(f"{app['label'] or cls} is already in the dock" if state == "already" else f"{app['label'] or cls} pinned to the dock")
    apply_changes()
    return 0
