#!/usr/bin/env python3
"""dock.py - the macOS-style dock, built on a SECOND Waybar instance.

    dock.py gen                 write ~/.config/waybar/dock.jsonc from ~/.config/waybar/dock-apps.conf
    dock.py icon   <id>         (used by Waybar) print the icon file of a pinned app + tooltip
    dock.py launch <id>         click:        focus the app if it is running, otherwise start it
    dock.py launch --new   <id> middle click: always start a new instance
    dock.py launch --close <id> right click:  close all windows of the app
    dock.py autohide            (long-running, started by panels.sh) show the dock when the mouse touches the
                                bottom edge, hide it again when the mouse leaves; see "auto-hide" below
    dock.py autohide-state      print "on" or "off"
    dock.py autohide-mode       print "off", "slide" or "instant"

The pinned apps are listed in dock-apps.conf (see that file). Pinned apps are Waybar `image` modules whose icon
is made here: the app icon on a transparent canvas plus, when the app is running, a small indicator bar in the
primary color of the current wallpaper palette. Apps that are running but NOT pinned appear through Waybar's
`wlr/taskbar` module. Colors of the dock itself come from dock-capsule.css / dock-cube.css (same tokens as the bar).

AUTO-HIDE has two styles (`@autohide-style` in dock-apps.conf):
  slide    (default) the watcher STARTS the dock's Waybar when the mouse touches the bottom edge and STOPS it when
           the mouse leaves. Starting / stopping maps / unmaps the layer surface, and that is what Hyprland animates:
           the layer rule `animation = "slide bottom"` for the namespace "dock" (see hyprland.lua) makes it slide
           up when it appears and down when it goes. (Waybar's own hide only makes the window transparent, which
           Hyprland cannot animate.)
  instant  the dock is started hidden (Waybar `start_hidden`) and told by signals: SIGUSR1 = show, SIGUSR2 = hide.
           No animation, but it appears without any start-up delay.
The mouse position comes straight from Hyprland's IPC socket (no process is spawned while watching).
With auto-hide the dock does not reserve screen space; it floats over the windows while it is shown.
The on/off choice is kept in ~/.cache/dock-autohide (switch it with `panels.sh autohide toggle`); the default is
the `@autohide` line of dock-apps.conf.

Needs: python-pillow (already needed by colorgen.py). For SVG icons: rsvg-convert or ImageMagick.
Environment overrides (for testing): DOCK_CONF, DOCK_OUT, DOCK_CACHE, DOCK_WAL, DOCK_CLIENTS_JSON,
DOCK_ICON_ROOTS, DOCK_APP_DIRS, DOCK_ICON_THEME, DOCK_HYPR_SOCK, DOCK_STATE.
"""
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
CONF = os.environ.get("DOCK_CONF", f"{HOME}/.config/waybar/dock-apps.conf")
OUT_JSON = os.environ.get("DOCK_OUT", f"{HOME}/.config/waybar/dock.jsonc")
CACHE = os.environ.get("DOCK_CACHE", f"{HOME}/.cache/dock")
WAL = os.environ.get("DOCK_WAL", f"{HOME}/.cache/wal")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
SELF = os.path.abspath(__file__)

STATE_FILE = os.environ.get("DOCK_STATE", f"{HOME}/.cache/dock-autohide")
DEFAULTS = {"size": "38", "exclusive": "true", "margin": "8", "running-slots": "6", "ignore": "",
            "autohide": "on", "autohide-delay": "600", "autohide-style": "slide"}
CANVAS_W, CANVAS_H = 128, 144          # 128x128 icon + 16px strip for the running indicator


# ----------------------------------------------------------------------------------------------
# config
# ----------------------------------------------------------------------------------------------
def parse_conf():
    """-> (settings dict, [app dict]).  Line formats: `@key value`  or  `id | class,class | command | icon | label`."""
    settings, apps = dict(DEFAULTS), []
    with open(CONF, encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            line = re.sub(r"\s+#.*$", "", line)
            if line.startswith("@"):
                key, _, val = line[1:].partition(" ")
                settings[key.strip()] = val.strip()
                continue
            parts = [p.strip() for p in line.split("|")]
            parts += [""] * (5 - len(parts))
            app_id, classes, command, icon, label = parts[:5]
            if not re.fullmatch(r"[a-z0-9_-]+", app_id):
                print(f"dock-apps.conf: bad id '{app_id}' (use a-z 0-9 _ -), line ignored", file=sys.stderr)
                continue
            apps.append({
                "id": app_id,
                "classes": [c.strip() for c in classes.split(",") if c.strip() and c.strip() != "-"],
                "command": os.path.expanduser(command),
                "icon": icon,
                "label": label or app_id.capitalize(),
            })
    return settings, apps


def find_app(app_id):
    settings, apps = parse_conf()
    for a in apps:
        if a["id"] == app_id:
            return settings, a
    raise SystemExit(f"dock: no app '{app_id}' in {CONF}")


# ----------------------------------------------------------------------------------------------
# gen: dock.jsonc
# ----------------------------------------------------------------------------------------------
def truthy(v):
    return str(v).strip().lower() in ("true", "yes", "1", "on")


def autohide_enabled():
    """The runtime choice (~/.cache/dock-autohide, set by `panels.sh autohide`) wins over the @autohide default."""
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return f.read().strip().lower() == "on"
    except OSError:
        pass
    try:
        return truthy(parse_conf()[0]["autohide"])
    except OSError:
        return False


def autohide_mode():
    """"off" | "slide" | "instant" (see the docstring)."""
    if not autohide_enabled():
        return "off"
    try:
        style = parse_conf()[0]["autohide-style"].strip().lower()
    except OSError:
        style = "slide"
    return "instant" if style == "instant" else "slide"


def geometry(s, apps):
    """-> (bar width, bar height, margin). The dock is one centred pill inside a transparent Waybar window of
    this width; room is kept for the pinned apps plus `running-slots` running ones."""
    size = int(s["size"])
    n = len(apps) + int(s["running-slots"])
    width = int(n * (0.89 * size + 13) + 40)
    return width, size + 22, int(s["margin"])


def gen():
    s, apps = parse_conf()
    size = int(s["size"])
    width, height, margin = geometry(s, apps)
    mode = autohide_mode()
    ignore = []
    for a in apps:
        for c in a["classes"]:                              # Waybar's ignore-list is case sensitive
            ignore += [c, c.lower(), c.capitalize()]
    ignore += [c.strip() for c in s["ignore"].split(",") if c.strip()]
    ignore = list(dict.fromkeys(ignore))

    cfg = {
        "name": "dock",                                # CSS: window#waybar.dock
        "layer": "top",
        "position": "bottom",
        "exclusive": truthy(s["exclusive"]) and mode == "off",   # a hiding dock must not reserve screen space
        "height": height,
        "width": width,
        "margin-bottom": margin,
        "spacing": 0,
        "modules-center": [f"image#dock-{a['id']}" for a in apps] + ["wlr/taskbar"],
        "wlr/taskbar": {
            "format": "{icon}",
            "icon-size": int(size * 0.89),
            "all-outputs": True,
            "tooltip-format": "{title}",
            "on-click": "activate",
            "on-click-middle": "close",
            "on-click-right": "close",
            "ignore-list": ignore,
        },
    }
    if mode == "instant":                              # starts hidden, signals decide (see autohide())
        cfg["start_hidden"] = True
        cfg["on-sigusr1"] = "show"
        cfg["on-sigusr2"] = "hide"
    for a in apps:
        cfg[f"image#dock-{a['id']}"] = {
            "exec": f"{SELF} icon {a['id']}",
            "size": size,
            "interval": 2,
            "tooltip": True,
            "on-click": f"{SELF} launch {a['id']}",
            "on-click-middle": f"{SELF} launch --new {a['id']}",
            "on-click-right": f"{SELF} launch --close {a['id']}",
        }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    tmp = OUT_JSON + f".tmp{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("// generated by ~/scripts/dock.py from dock-apps.conf - do not edit, it is rewritten\n")
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, OUT_JSON)


# ----------------------------------------------------------------------------------------------
# running windows (Hyprland)
# ----------------------------------------------------------------------------------------------
def clients():
    override = os.environ.get("DOCK_CLIENTS_JSON")
    if override:
        with open(override, encoding="utf-8") as f:
            return json.load(f)
    cache = os.path.join(RUNTIME, "dock-clients.json")
    try:
        if time.time() - os.path.getmtime(cache) < 0.8:          # one hyprctl call per ~second for ALL pinned apps
            with open(cache, encoding="utf-8") as f:
                return json.load(f)
    except (OSError, ValueError):
        pass
    try:
        out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=2).stdout
        data = json.loads(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    try:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass
    return data


def windows_of(app):
    wanted = {c.lower() for c in app["classes"]}
    if not wanted:
        return []
    found = [c for c in clients() if str(c.get("class", "")).lower() in wanted and c.get("mapped", True)]
    return sorted(found, key=lambda c: c.get("focusHistoryID", 99))      # most recently used first


def hypr_dispatch(lua):
    """Hyprland 0.55+ (Lua config): `hyprctl dispatch` takes a Lua dispatcher expression."""
    subprocess.run(["hyprctl", "dispatch", lua], capture_output=True, timeout=3)


# ----------------------------------------------------------------------------------------------
# launch
# ----------------------------------------------------------------------------------------------
def start(app):
    if not app["command"]:
        return
    subprocess.Popen(["/bin/sh", "-c", app["command"]], start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def launch(app_id, mode):
    _, app = find_app(app_id)
    wins = windows_of(app)
    if mode == "close":
        for w in wins:
            hypr_dispatch(f"hl.dsp.window.close({{ window = 'address:{w['address']}' }})")
    elif mode == "new" or not wins:
        start(app)
    else:
        hypr_dispatch(f"hl.dsp.focus({{ window = 'address:{wins[0]['address']}' }})")


# ----------------------------------------------------------------------------------------------
# icons
# ----------------------------------------------------------------------------------------------
def read_colors():
    """Tokens of the current palette from colors-waybar.css (written by colorgen.py)."""
    col = {"primary": "#c8bfff", "on-primary": "#3c1380", "on-surface": "#e2e1ea"}
    try:
        with open(os.path.join(WAL, "colors-waybar.css"), encoding="utf-8") as f:
            for name, val in re.findall(r"@define-color\s+([\w-]+)\s+(#[0-9a-fA-F]{6});", f.read()):
                col[name] = val
    except OSError:
        pass
    return col


def icon_roots():
    env = os.environ.get("DOCK_ICON_ROOTS")
    if env:
        return [d for d in env.split(":") if d]
    roots = [f"{HOME}/.local/share/icons", f"{HOME}/.icons", "/usr/share/icons",
             "/var/lib/flatpak/exports/share/icons", f"{HOME}/.local/share/flatpak/exports/share/icons"]
    for d in os.environ.get("XDG_DATA_DIRS", "").split(":"):
        if d:
            roots.append(os.path.join(d, "icons"))
    return roots


def icon_themes():
    themes = []
    if os.environ.get("DOCK_ICON_THEME"):
        themes.append(os.environ["DOCK_ICON_THEME"])
    try:
        with open(f"{HOME}/.config/gtk-3.0/settings.ini", encoding="utf-8") as f:
            m = re.search(r"gtk-icon-theme-name\s*=\s*(.+)", f.read())
            if m:
                themes.append(m.group(1).strip())
    except OSError:
        pass
    try:
        out = subprocess.run(["gsettings", "get", "org.gnome.desktop.interface", "icon-theme"],
                             capture_output=True, text=True, timeout=1).stdout.strip().strip("'")
        if out:
            themes.append(out)
    except (OSError, subprocess.SubprocessError):
        pass
    themes += ["Papirus-Dark", "Papirus", "Adwaita", "breeze", "hicolor"]
    seen, out = set(), []
    for t in themes:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def find_icon(name):
    """Best file for an icon NAME: first theme that has it; SVG (sharp) or the biggest PNG, `apps` folders first."""
    if os.path.isabs(name) and os.path.exists(name):
        return name
    for theme in icon_themes():
        hits = []
        for root in icon_roots():
            base = os.path.join(root, theme)
            if os.path.isdir(base):
                hits += glob.glob(f"{base}/**/{glob.escape(name)}.png", recursive=True)
                hits += glob.glob(f"{base}/**/{glob.escape(name)}.svg", recursive=True)
        if hits:
            def score(p):
                m = re.search(r"/(\d+)(?:x\d+)?(?:@\d+x?)?/", p)
                size = 1000 if p.endswith(".svg") or "/scalable/" in p else (int(m.group(1)) if m else 0)
                return ("/apps/" in p, size)
            return max(hits, key=score)
    for ext in ("png", "svg"):
        p = f"/usr/share/pixmaps/{name}.{ext}"
        if os.path.exists(p):
            return p
    return None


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


def desktop_icon_name(app):
    """Icon= of the .desktop file that belongs to the app (matched by window class, file name or command)."""
    classes = {c.lower() for c in app["classes"]}
    cmd_base = os.path.basename(shlex.split(app["command"])[0]) if app["command"].strip() else ""
    for d in app_dirs():
        for path in glob.glob(os.path.join(d, "*.desktop")):
            stem = os.path.basename(path)[:-8].lower()
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    text = f.read().split("[Desktop Action", 1)[0]
            except OSError:
                continue
            kv = dict(re.findall(r"^(Icon|StartupWMClass|Exec)=(.*)$", text, re.M))
            wm = kv.get("StartupWMClass", "").lower()
            exe = kv.get("Exec", "").split()
            exe_base = os.path.basename(exe[0]) if exe else ""
            if (wm and wm in classes) or stem in classes or (cmd_base and exe_base == cmd_base):
                if kv.get("Icon"):
                    return kv["Icon"]
    return None


def resolve_icon(app):
    """-> ("file", path) | ("glyph", char) | ("letter", char).  Cached: resolved once per app/config."""
    key = hashlib.sha1(json.dumps(app, sort_keys=True).encode()).hexdigest()
    cache = os.path.join(CACHE, "resolved.json")
    try:
        with open(cache, encoding="utf-8") as f:
            table = json.load(f)
    except (OSError, ValueError):
        table = {}
    hit = table.get(key)
    if hit and (hit[0] != "file" or os.path.exists(hit[1])):
        return tuple(hit)
    spec = app["icon"]
    result = None
    if spec.startswith("glyph:"):
        result = ("glyph", spec[6:])
    else:
        path = None
        if spec:
            path = find_icon(os.path.expanduser(spec))
        if not path:
            name = desktop_icon_name(app)
            path = find_icon(name) if name else None
        result = ("file", path) if path else ("letter", app["label"][:1].upper())
    table[key] = list(result)
    os.makedirs(CACHE, exist_ok=True)
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(table, f)
    return result


def nerd_font():
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", "JetBrainsMono Nerd Font"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
        if out and os.path.exists(out):
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def svg_to_png(path):
    out = os.path.join(CACHE, "svg-" + hashlib.sha1(path.encode()).hexdigest() + ".png")
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(path):
        return out
    os.makedirs(CACHE, exist_ok=True)
    if shutil.which("rsvg-convert"):
        cmd = ["rsvg-convert", "-w", "256", "-h", "256", "-o", out, path]
    else:
        im = shutil.which("magick") or shutil.which("convert")
        if not im:
            return None
        cmd = [im, "-background", "none", "-density", "384", path, "-resize", "256x256", out]
    try:
        subprocess.run(cmd, capture_output=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return out if os.path.exists(out) else None


def render(app, base, running, col):
    """The canvas Waybar shows: icon (128x128) + indicator strip. Cached by everything that changes the picture."""
    from PIL import Image, ImageDraw, ImageFont
    kind, val = base
    stamp = os.path.getmtime(val) if kind == "file" and os.path.exists(val) else 0
    key = hashlib.sha1(json.dumps([kind, val, stamp, bool(running), col["primary"], col["on-primary"],
                                   CANVAS_W, CANVAS_H]).encode()).hexdigest()
    out = os.path.join(CACHE, key + ".png")
    if os.path.exists(out):
        return out
    os.makedirs(CACHE, exist_ok=True)
    canvas = Image.new("RGBA", (CANVAS_W, CANVAS_H), (0, 0, 0, 0))
    img = None
    if kind == "file":
        try:
            src = svg_to_png(val) if val.lower().endswith(".svg") else val
            if src:
                img = Image.open(src).convert("RGBA")
                img.thumbnail((120, 120), Image.LANCZOS)
        except Exception:                                  # unreadable icon -> letter tile below
            img = None
        if img is None:
            val = app["label"][:1].upper()
            kind = "letter"
    if img is None:                                        # glyph / letter tile: rounded square in the accent color
        tile = Image.new("RGBA", (112, 112), (0, 0, 0, 0))
        d = ImageDraw.Draw(tile)
        d.rounded_rectangle((0, 0, 111, 111), radius=26, fill=col["primary"])
        fontfile = nerd_font()
        try:
            font = ImageFont.truetype(fontfile, 70) if fontfile else ImageFont.load_default(size=70)
        except Exception:
            font = ImageFont.load_default()
        box = d.textbbox((0, 0), val, font=font)
        d.text(((112 - (box[2] - box[0])) / 2 - box[0], (112 - (box[3] - box[1])) / 2 - box[1]), val,
               font=font, fill=col["on-primary"])
        img = tile
    canvas.alpha_composite(img, ((CANVAS_W - img.width) // 2, (128 - img.height) // 2))
    if running:
        d = ImageDraw.Draw(canvas)
        d.rounded_rectangle((CANVAS_W // 2 - 15, 134, CANVAS_W // 2 + 15, 140), radius=3, fill=col["primary"])
    canvas.save(out)
    return out


def icon(app_id):
    _, app = find_app(app_id)
    col = read_colors()
    running = bool(windows_of(app))
    try:
        path = render(app, resolve_icon(app), running, col)
    except Exception as e:                                 # never leave Waybar with a traceback
        print(f"dock icon {app_id}: {e}", file=sys.stderr)
        return
    print(path)
    print(app["label"] + ("  (running)" if running else ""))


# ----------------------------------------------------------------------------------------------
# auto-hide
# ----------------------------------------------------------------------------------------------
def dock_pids():
    """Process ids of the dock's Waybar (the one started with dock.jsonc); killed-but-not-reaped ones are skipped."""
    out = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat", encoding="utf-8", errors="ignore") as f:
                stat = f.read()
            comm = stat[stat.index("(") + 1:stat.rindex(")")]
            state = stat[stat.rindex(")") + 2:][:1]
            if comm != "waybar" or state == "Z":
                continue
            with open(f"/proc/{d}/cmdline", "rb") as f:
                if b"dock.jsonc" in f.read():
                    out.append(int(d))
        except (OSError, ValueError):
            continue
    return out


_stopping = {}          # pids we sent SIGTERM to: they still exist for a moment but must not count as "running"


def live_dock_pids():
    now = time.time()
    pids = dock_pids()
    for pid in list(_stopping):
        if pid not in pids or now - _stopping[pid] > 3:
            _stopping.pop(pid, None)
    return [p for p in pids if p not in _stopping]


def dock_start():
    """slide style: start the dock's Waybar (the layer is mapped -> Hyprland slides it in)."""
    if live_dock_pids():
        return
    try:
        subprocess.Popen(["waybar", "-c", OUT_JSON, "-s", os.path.join(os.path.dirname(OUT_JSON), "dock-style.css")],
                         start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        print(f"dock autohide: cannot start waybar: {e}", file=sys.stderr)


def dock_stop():
    """slide style: stop it (the layer is unmapped -> Hyprland slides it out)."""
    for pid in live_dock_pids():
        try:
            os.kill(pid, signal.SIGTERM)
            _stopping[pid] = time.time()
        except OSError:
            pass


def tell_dock(show):
    """SIGUSR1 = show, SIGUSR2 = hide (configured in dock.jsonc). Repeating either is harmless."""
    for pid in dock_pids():
        try:
            os.kill(pid, signal.SIGUSR1 if show else signal.SIGUSR2)
        except OSError:
            pass


def hypr_socket():
    override = os.environ.get("DOCK_HYPR_SOCK")
    if override:
        return override
    base = os.path.join(RUNTIME, "hypr")
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if sig and os.path.exists(os.path.join(base, sig, ".socket.sock")):
        return os.path.join(base, sig, ".socket.sock")
    found = glob.glob(os.path.join(base, "*", ".socket.sock"))      # started from somewhere without the variable
    return max(found, key=os.path.getmtime) if found else None


def hypr_ask(path, command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sk:
        sk.settimeout(1.0)
        sk.connect(path)
        sk.sendall(command.encode())
        data = b""
        while True:
            chunk = sk.recv(65536)
            if not chunk:
                break
            data += chunk
    return data.decode()


def logical_monitors(path):
    out = []
    for m in json.loads(hypr_ask(path, "j/monitors")):
        w, h, sc = m["width"], m["height"], m.get("scale", 1) or 1
        if m.get("transform", 0) in (1, 3, 5, 7):            # rotated 90 / 270
            w, h = h, w
        out.append((m["x"], m["y"], w / sc, h / sc))
    return out


def autohide():
    s, apps = parse_conf()
    width, height, margin = geometry(s, apps)
    style = autohide_mode()
    if style == "off":
        print("dock autohide: auto-hide is switched off", file=sys.stderr)
        return 0
    slide = style == "slide"
    hide_delay = int(s["autohide-delay"]) / 1000.0
    reveal_delay = 0.12

    def reveal():
        dock_start() if slide else tell_dock(True)

    def conceal():
        dock_stop() if slide else tell_dock(False)

    def reassert(shown):                                    # repeating is harmless; repairs any drift
        if shown:
            reveal()
        else:
            conceal()

    path = hypr_socket()
    try:
        if not path:
            raise OSError("no Hyprland socket")
        hypr_ask(path, "cursorpos")
    except OSError as e:
        print(f"dock autohide: cannot talk to Hyprland ({e}); leaving the dock visible", file=sys.stderr)
        reveal()
        return 1

    if slide:
        signal.signal(signal.SIGCHLD, signal.SIG_IGN)       # the Waybar children are reaped automatically

    def on_term(*_):
        if not slide:                                       # instant: never leave the dock hidden behind us
            tell_dock(True)                                 # (slide: panels.sh stops the dock itself)
        sys.exit(0)
    signal.signal(signal.SIGTERM, on_term)

    shown, since_in, since_out, last_tell, failures = False, None, None, 0.0, 0
    mons, mons_t = [], 0.0
    half = width / 2 + 60                                   # reveal / stay zone: a bit wider than the dock
    while True:
        now = time.time()
        try:
            x, y = (float(v) for v in hypr_ask(path, "cursorpos").split(","))
            if now - mons_t > 2:
                mons, mons_t = logical_monitors(path), now
            failures = 0
        except (OSError, ValueError):
            failures += 1
            if failures > 30:
                print("dock autohide: lost the Hyprland socket; leaving the dock visible", file=sys.stderr)
                reveal()
                return 1
            time.sleep(0.2)
            continue
        in_trigger = in_dock = False
        for left, top, w, h in mons:
            if left <= x < left + w and top <= y < top + h:
                bottom, cx = top + h, left + w / 2
                in_trigger = y >= bottom - 2 and abs(x - cx) <= half
                in_dock = y >= bottom - (height + margin + 10) and abs(x - cx) <= half + 20
                break
        if not shown:
            if in_trigger:
                since_in = since_in or now
                if now - since_in >= reveal_delay:
                    reveal()
                    shown, since_in, since_out, last_tell = True, None, None, now
            else:
                since_in = None
        else:
            if in_dock:
                since_out = None
            else:
                since_out = since_out or now
                if now - since_out >= hide_delay:
                    conceal()
                    shown, since_in, since_out, last_tell = False, None, None, now
        if now - last_tell > 1.5:
            reassert(shown)
            last_tell = now
        time.sleep(0.1)


# ----------------------------------------------------------------------------------------------
def main(argv):
    if len(argv) >= 2 and argv[1] == "gen":
        gen()
    elif len(argv) == 3 and argv[1] == "icon":
        icon(argv[2])
    elif len(argv) >= 2 and argv[1] == "autohide":
        return autohide()
    elif len(argv) >= 2 and argv[1] == "autohide-state":
        print("on" if autohide_enabled() else "off")
    elif len(argv) >= 2 and argv[1] == "autohide-mode":
        print(autohide_mode())
    elif len(argv) >= 3 and argv[1] == "launch":
        mode = "new" if argv[2] == "--new" else "close" if argv[2] == "--close" else "focus"
        launch(argv[-1], mode)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
