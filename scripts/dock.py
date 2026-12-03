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
    dock.py gen-unified         write unified.jsonc + unified-style.css (the "unified" layout, see below)
    dock.py layout | position   print the current layout ("split" / "unified") / position (top bottom left right)

CHOOSING THE APPS (details in dockapps.py and in dock-apps.conf / dock-apps.local.example):
    dock.py list                the apps the dock uses, and which ones are hidden (not installed)
    dock.py check               look for mistakes in the lists, with line numbers
    dock.py pick | unpin        menus: pin an installed app / remove a pinned one  (SUPER + ALT + A / R)
    dock.py pin NAME...         pin app(s) by name, e.g.  dock.py pin firefox
    dock.py pin-active          pin the app of the focused window                  (SUPER + ALT + F)
    dock.py init                create your own list (dock-apps.local.conf) from the defaults

The pinned apps are listed in dock-apps.conf (see that file). Pinned apps are Waybar `image` modules whose icon
is made here: the app icon on a transparent canvas plus, when the app is running, a small indicator bar in the
primary color of the current wallpaper palette. Apps that are running but NOT pinned appear through Waybar's
`wlr/taskbar` module. Colors of the dock itself come from dock-capsule.css / dock-cube.css (same tokens as the bar).

LAYOUTS (`panels.sh layout`, `@layout` in dock-apps.conf):
  split    the top bar (config.jsonc) and, separately, the dock at the bottom edge.
  unified  ONE connected bar, like the Windows 11 taskbar: the bar's left and right modules at the two ends, the
           dock (pinned + running apps) in the middle. Its position is top, bottom, left or right (`panels.sh
           position`); on the left / right it is a vertical bar and the modules switch to short formats.
           It is generated from config.jsonc (your modules and their settings) + dock-apps.conf (the apps).

AUTO-HIDE has two styles (`@autohide-style` in dock-apps.conf):
  slide    (default) the watcher STARTS the dock's Waybar when the mouse touches the bottom edge and STOPS it when
           the mouse leaves. Starting / stopping maps / unmaps the layer surface, and that is what Hyprland animates:
           the layer rule `animation = "slide bottom"` for the namespace "dock" (see hyprland.lua) makes it slide
           up when it appears and down when it goes. (Waybar's own hide only makes the window transparent, which
           Hyprland cannot animate.)
  instant  the dock is started hidden (Waybar `start_hidden`) and told by signals: SIGUSR1 = show, SIGUSR2 = hide.
           No animation, but it appears without any start-up delay.
In the slide style the icons must be ready in the dock's FIRST frame: Waybar runs every image module's `exec` one
after another on its main thread, so five `python dock.py icon` calls (~60 ms each) made the icons pop in one by one.
Instead the watcher (already running, Pillow already loaded) prepares one small file per app BEFORE it starts the
dock (~/.cache/dock/out-<id>.txt: icon path + tooltip) and keeps them up to date while the dock is shown; the
modules just `cat` them (a few ms each).
The mouse position comes straight from Hyprland's IPC socket (no process is spawned while watching).
With auto-hide the dock does not reserve screen space; it floats over the windows while it is shown.
The on/off choice is kept in ~/.cache/dock-autohide (switch it with `panels.sh autohide toggle`); the default is
the `@autohide` line of dock-apps.conf.

Needs: python-pillow (already needed by colorgen.py). For SVG icons: rsvg-convert or ImageMagick.
Environment overrides (for testing): DOCK_CONF, DOCK_LOCAL_CONF, DOCK_PANELS, DOCK_ACTIVE_JSON, DOCK_OUT, DOCK_CACHE, DOCK_WAL, DOCK_CLIENTS_JSON,
DOCK_ICON_ROOTS, DOCK_APP_DIRS, DOCK_ICON_THEME, DOCK_HYPR_SOCK, DOCK_STATE, DOCK_UNI_STATE, DOCK_LAYOUT_STATE,
DOCK_POS_STATE, DOCK_BAR_CONF, DOCK_UNI_OUT, DOCK_UNI_CSS, DOCK_STYLE_LINK.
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

import dockapps                                            # the list of pinned apps: reading, checking, editing

HOME = os.path.expanduser("~")
CONF = dockapps.CONF
OUT_JSON = os.environ.get("DOCK_OUT", f"{HOME}/.config/waybar/dock.jsonc")
CACHE = dockapps.CACHE
WAL = os.environ.get("DOCK_WAL", f"{HOME}/.cache/wal")
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
SELF = os.path.abspath(__file__)

STATE_FILE = os.environ.get("DOCK_STATE", f"{HOME}/.cache/dock-autohide")           # auto-hide of the dock (split)
UNI_STATE_FILE = os.environ.get("DOCK_UNI_STATE", f"{HOME}/.cache/bar-autohide")    # auto-hide of the unified bar
LAYOUT_FILE = os.environ.get("DOCK_LAYOUT_STATE", f"{HOME}/.cache/bar-layout")
POS_FILE = os.environ.get("DOCK_POS_STATE", f"{HOME}/.cache/bar-position")
BAR_CONF = os.environ.get("DOCK_BAR_CONF", f"{HOME}/.config/waybar/config.jsonc")
UNI_JSON = os.environ.get("DOCK_UNI_OUT", f"{HOME}/.config/waybar/unified.jsonc")
UNI_CSS = os.environ.get("DOCK_UNI_CSS", f"{HOME}/.config/waybar/unified-style.css")
STYLE_LINK = os.environ.get("DOCK_STYLE_LINK", f"{HOME}/.config/waybar/style.css")  # -> theme1.css (capsule) / theme2.css (cube)
DEFAULTS = {"size": "38", "exclusive": "true", "margin": "8", "running-slots": "6", "ignore": "",
            "autohide": "on", "autohide-delay": "600", "autohide-style": "slide",
            "layout": "split", "position": "bottom", "unified-size": "28", "unified-autohide": "off",
            "hide-missing": "true"}
CANVAS_W, CANVAS_H = 128, 144          # 128x128 icon + 16px strip for the running indicator


# ----------------------------------------------------------------------------------------------
# config
# ----------------------------------------------------------------------------------------------
def parse_conf(with_hidden=False):
    """-> (settings, [app dict])   [or (settings, apps, hidden) with with_hidden=True].

    Settings: the defaults in DEFAULTS, then dock-apps.conf, then your dock-apps.local.conf. Apps: your own list if you
    have one (dock-apps.local.conf), else the default list; an app that is not installed is left out (@hide-missing).
    See dockapps.py for the line formats."""
    file_settings, entries, _ = dockapps.read_files()
    settings = {**DEFAULTS, **file_settings}
    apps, hidden, _problems = dockapps.resolve_all(entries, truthy(settings["hide-missing"]))
    return (settings, apps, hidden) if with_hidden else (settings, apps)


def warn_hidden(hidden):
    if hidden:
        names = ", ".join(a["label"] or a["id"] for a in hidden)
        print(f"dock: left out {len(hidden)} app(s) that are not installed: {names}  (see: dock.py check)", file=sys.stderr)


def find_app(app_id):
    settings, apps = parse_conf()
    for a in apps:
        if a["id"] == app_id:
            return settings, a
    raise SystemExit(f"dock: no app '{app_id}' in the dock list (see: dock.py list)")


# ----------------------------------------------------------------------------------------------
# gen: dock.jsonc
# ----------------------------------------------------------------------------------------------
def truthy(v):
    return str(v).strip().lower() in ("true", "yes", "1", "on")


def conf_value(key, default):
    try:
        return parse_conf()[0].get(key, default)
    except OSError:
        return default


def read_choice(path, valid, conf_key, default):
    """A runtime choice kept in a cache file (set by panels.sh) wins over the default in dock-apps.conf."""
    try:
        with open(path, encoding="utf-8") as f:
            v = f.read().strip().lower()
        if v in valid:
            return v
    except OSError:
        pass
    v = str(conf_value(conf_key, default)).strip().lower()
    return v if v in valid else default


def layout():
    return read_choice(LAYOUT_FILE, ("split", "unified"), "layout", "split")


def position():
    return read_choice(POS_FILE, ("top", "bottom", "left", "right"), "position", "bottom")


def current_shape():
    """"cube" or "capsule", from where the bar's style.css points (theme2.css = cube)."""
    try:
        return "cube" if os.path.realpath(STYLE_LINK).endswith("theme2.css") else "capsule"
    except OSError:
        return "capsule"


def autohide_enabled():
    """Auto-hide belongs to whatever the layout shows: the dock (split) or the unified bar."""
    if layout() == "unified":
        v = read_choice(UNI_STATE_FILE, ("on", "off"), "unified-autohide", "off")
    else:
        raw = conf_value("autohide", "on")
        default = "on" if truthy(raw) else "off"
        v = read_choice(STATE_FILE, ("on", "off"), "autohide", default)
    return v == "on"


def autohide_mode():
    """"off" | "slide" | "instant" (see the docstring)."""
    if not autohide_enabled():
        return "off"
    style = str(conf_value("autohide-style", "slide")).strip().lower()
    return "instant" if style == "instant" else "slide"


def geometry(s, apps):
    """-> (bar width, bar height, margin). The dock is one centred pill inside a transparent Waybar window of
    this width; room is kept for the pinned apps plus `running-slots` running ones."""
    size = int(s["size"])
    n = len(apps) + int(s["running-slots"])
    width = int(n * (0.89 * size + 13) + 40)
    return width, size + 22, int(s["margin"])


def gen():
    s, apps, hidden = parse_conf(with_hidden=True)
    warn_hidden(hidden)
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
    fast = mode == "slide"                             # icons prepared in advance, modules only `cat` them
    for a in apps:
        cfg[f"image#dock-{a['id']}"] = {
            "exec": f"cat {shlex.quote(out_file(a['id']))}" if fast else f"{SELF} icon {a['id']}",
            "size": size,
            "interval": 1 if fast else 2,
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
    if fast:
        refresh_icons(apps)                            # the files the `cat` modules read must exist before the dock starts


# ----------------------------------------------------------------------------------------------
# running windows (Hyprland)
# ----------------------------------------------------------------------------------------------
# ----------------------------------------------------------------------------------------------
# unified layout: one connected bar with the dock in the middle
# ----------------------------------------------------------------------------------------------
def strip_jsonc(text):
    """Remove // and /* */ comments (not inside strings) and trailing commas, so json can read a Waybar config."""
    out, i, n = [], 0, len(text)
    in_str = esc = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            i += 1
        elif c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif c == "/" and text[i + 1:i + 2] == "/":
            while i < n and text[i] != "\n":
                i += 1
        elif c == "/" and text[i + 1:i + 2] == "*":
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def load_jsonc(path):
    with open(path, encoding="utf-8") as f:
        return json.loads(strip_jsonc(f.read()))


def unified_geometry(s, shape):
    """-> (thickness of the bar in px, outer margin in px). Capsule floats a little; cube is flush with the edge."""
    size = int(s["unified-size"])
    return size + 18, (6 if shape == "capsule" else 0)


def gen_unified():
    s, apps, hidden = parse_conf(with_hidden=True)
    warn_hidden(hidden)
    pos, shape, mode = position(), current_shape(), autohide_mode()
    vertical = pos in ("left", "right")
    size = int(s["unified-size"])
    thick, m = unified_geometry(s, shape)
    base = load_jsonc(BAR_CONF)

    skip = ("position", "margin-top", "margin-bottom", "margin-left", "margin-right", "height", "width", "layer",
            "exclusive", "name", "start_hidden", "on-sigusr1", "on-sigusr2")
    cfg = {k: v for k, v in base.items() if not k.startswith("modules-") and k not in skip}

    left = list(base.get("modules-left", []))
    right = list(base.get("modules-right", []))
    extra = list(base.get("modules-center", []))          # your centre modules (the clock) move to the right end,
    if right and right[-1] == "custom/swaync":            # next to the notification button, like Windows 11
        right = right[:-1] + extra + right[-1:]
    else:
        right += extra

    fast = mode == "slide"                                 # icons prepared in advance, modules only `cat` them
    names = [f"image#unified-{a['id']}" for a in apps]
    head = {
        "name": "unified",                                 # CSS: window#waybar.unified; also the layer namespace
        "layer": "top",
        "position": pos,
        "exclusive": mode == "off",                        # a hiding bar must not reserve screen space
        "spacing": 0,
        "modules-left": left,
        "modules-center": names + ["wlr/taskbar"],
        "modules-right": right,
    }
    head["width" if vertical else "height"] = thick
    side = {"top": ("top", "left", "right"), "bottom": ("bottom", "left", "right"),
            "left": ("left", "top", "bottom"), "right": ("right", "top", "bottom")}[pos]
    if m:
        for k in side:
            head[f"margin-{k}"] = m
    cfg = {**head, **cfg}

    if vertical:                                           # a narrow bar: short formats, text turned
        if "clock" in cfg:
            cfg["clock"] = {**cfg["clock"], "format": "{:%H\n%M}", "format-alt": "{:%d\n%b}", "tooltip": True,
                            "tooltip-format": "{:%A, %d %B %Y}"}
        if "battery" in cfg:
            icon = {"format": "{icon}", "format-charging": "{icon}", "format-plugged": "{icon}",
                    "format-full": "{icon}", "tooltip-format": "{capacity}%  {timeTo}"}
            cfg["battery"] = {**cfg["battery"], **icon}
        if "pulseaudio" in cfg:
            cfg["pulseaudio"] = {**cfg["pulseaudio"], "format": "{icon}", "format-bluetooth": "{icon}",
                                 "tooltip-format": "{desc}  {volume}%"}
        if "network" in cfg:
            cfg["network"] = {**cfg["network"], "format-ethernet": "󰊗", "format-disconnected": ""}
        if "custom/prayer" in cfg:                         # only the mosque icon; the schedule is in the tooltip
            pr = dict(cfg["custom/prayer"])
            if "--compact" not in str(pr.get("exec", "")):
                pr["exec"] = f"{pr.get('exec', '')} --compact".strip()
            pr["tooltip"] = True
            cfg["custom/prayer"] = pr
    if "custom/swaync" in cfg:                             # the connected bar: the notification button is a "menu" icon
        col = read_colors()
        menu = "󰍜"                                         # three lines
        dim = lambda t: f"<span foreground='{col['outline']}'>{t}</span>"
        dot = lambda c: f"<span foreground='{c}'><sup>●</sup></span>"
        # keys = the states swaync-client -swb reports; a dot says "there are notifications", dim = do not disturb
        icons = {"none": menu, "notification": menu + dot(col["primary"]),
                 "dnd-none": dim(menu), "dnd-notification": dim(menu) + dot(col["outline"]),
                 "inhibited-none": menu, "inhibited-notification": menu + dot(col["primary"]),
                 "dnd-inhibited-none": dim(menu), "dnd-inhibited-notification": dim(menu) + dot(col["outline"])}
        cfg["custom/swaync"] = {**cfg["custom/swaync"], "format": "{icon}", "format-icons": icons}
    if vertical:                                           # custom modules were seen hugging the left edge of a vertical bar
        for name in ("custom/prayer", "custom/swaync"):
            if name in cfg:
                cfg[name] = {**cfg[name], "align": 0.5, "justify": "center"}

    ignore = []
    for a in apps:
        for c in a["classes"]:
            ignore += [c, c.lower(), c.capitalize()]
    ignore += [c.strip() for c in s["ignore"].split(",") if c.strip()]
    cfg["wlr/taskbar"] = {
        "format": "{icon}", "icon-size": int(size * 0.89), "all-outputs": True, "tooltip-format": "{title}",
        "on-click": "activate", "on-click-middle": "close", "on-click-right": "close",
        "ignore-list": list(dict.fromkeys(ignore)),
    }
    for a in apps:
        cfg[f"image#unified-{a['id']}"] = {
            "exec": f"cat {shlex.quote(out_file(a['id']))}" if fast else f"{SELF} icon {a['id']}",
            "size": size, "interval": 1 if fast else 2, "tooltip": True,
            "on-click": f"{SELF} launch {a['id']}",
            "on-click-middle": f"{SELF} launch --new {a['id']}",
            "on-click-right": f"{SELF} launch --close {a['id']}",
        }
    if mode == "instant":
        cfg["start_hidden"] = True
        cfg["on-sigusr1"] = "show"
        cfg["on-sigusr2"] = "hide"

    os.makedirs(os.path.dirname(UNI_JSON), exist_ok=True)
    for path, write in ((UNI_JSON, lambda f: (f.write("// generated by ~/scripts/dock.py from config.jsonc + dock-apps.conf"
                                                      " - do not edit, it is rewritten\n"),
                                              json.dump(cfg, f, indent=2, ensure_ascii=False), f.write("\n"))),
                        (UNI_CSS, lambda f: f.write(unified_css(shape, pos, size)))):
        tmp = path + f".tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            write(f)
        os.replace(tmp, path)
    if fast:
        refresh_icons(apps)


def unified_css(shape, pos, size):
    """The style of the unified bar for one shape (capsule / cube) and position. Same color tokens as every other
    piece (colors-waybar.css), so dark / light mode and the blur switch apply to it as well."""
    v = pos in ("left", "right")
    cap = shape == "capsule"
    edge = {"top": "border-bottom", "bottom": "border-top", "left": "border-right", "right": "border-left"}[pos]
    frame = "border: 1px solid @outline;" if cap else f"{edge}: 1px solid @outline;"
    r_bar, r_mod, r_tile = ("16px", "12px", "10px") if cap else ("0px", "0px", "0px")
    r_dot = "50px" if cap else "0px"
    mod_pad, mod_mar = ("8px 0", "1px 0") if v else ("0 10px", "0 1px")
    tile_pad, tile_mar = ("5px 3px", "1px 0") if v else ("3px 5px", "0 1px")
    bar_pad = "6px 0" if v else "0 8px"
    # Workspaces: a small track holding small dots; the active one is a longer pill. GTK stretches a button to the whole
    # height of its container, and min-height is only a lower limit, so the size is made by MARGINS computed from the
    # bar's thickness: (thickness - 2 px of frame - track) / 2 around the track, (track - dot) / 2 around each dot.
    dot, long_, hover_ = 8, 24, 13
    track = dot + 14
    thick = size + 18
    t_m = max((thick - 2 - track) // 2, 0)          # space between the bar's edge and the track
    d_m = (track - dot) // 2                       # space between the track and a dot
    if v:
        ws_pad, ws_mar = f"6px 0", f"6px {t_m}px"
        btn_mar = f"3px {d_m}px"
        btn_size = f"min-width: {dot}px; min-height: {dot}px;"
        grow, hover_grow = f"min-height: {long_}px;", f"min-height: {hover_}px;"
    else:
        ws_pad, ws_mar = f"0 6px", f"{t_m}px 6px"
        btn_mar = f"{d_m}px 3px"
        btn_size = f"min-width: {dot}px; min-height: {dot}px;"
        grow, hover_grow = f"min-width: {long_}px;", f"min-width: {hover_}px;"
    r_track = "999px" if cap else "0px"
    grad = ("linear-gradient(to bottom, transparent 38%, @primary 38%, @primary 62%, transparent 62%)" if v else
            "linear-gradient(to right, transparent 38%, @primary 38%, @primary 62%, transparent 62%)")
    grad_size, grad_pos = ("3px 100%", "left center") if v else ("100% 3px", "center bottom")
    W = "window#waybar.unified"
    flat = ", ".join(f"{W} #{i}" for i in ("custom-prayer", "tray", "battery", "pulseaudio", "network", "clock",
                                          "custom-swaync"))
    tiles = f"{W} #image,\n{W} #taskbar button"
    inner = thick - 2                                        # width of the bar's inside (frame removed)
    centered = (f"/* vertical bar: let the label of these two modules span the whole width of the bar, so that the icon\n"
                f"   is centred whatever its alignment (it was seen hugging the left edge) */\n"
                f"{W} #custom-prayer,\n{W} #custom-prayer label,\n{W} #custom-swaync,\n{W} #custom-swaync label {{\n"
                f"    min-width: {inner}px;\n    padding-left: 0;\n    padding-right: 0;\n}}") if v else ""
    flat_hover = ",\n".join(f"{W} #{i}:hover" for i in ("custom-prayer", "battery", "pulseaudio", "network", "clock",
                                                       "custom-swaync"))
    return f"""/* generated by dock.py - unified bar, {shape} look, position {pos}. Do not edit: it is rewritten */
@import "{WAL}/colors-waybar.css";

* {{
    border: none;
    border-radius: 0px;
    font-family: "Adwaita Sans", "JetBrainsMono Nerd Font Propo", sans-serif;
    font-weight: bold;
    transition: all 0.2s cubic-bezier(0.4, 0.0, 0.2, 1);
    min-height: 0;
    padding: 0;
    margin: 0;
}}

/* the whole bar is ONE surface: solid, or tinted glass when blur is on */
{W} {{
    background-color: @ui-panel;
    {frame}
    border-radius: {r_bar};
    padding: {bar_pad};
    color: @on-surface;
}}

tooltip {{
    background: @background;
    border: 1px solid @outline-variant;
    border-radius: {"12px" if cap else "0px"};
}}

tooltip label {{
    color: @foreground;
    padding: 6px;
}}

/* modules are flat: no pill of their own, they sit on the bar */
{flat} {{
    background-color: transparent;
    color: @on-surface;
    padding: {mod_pad};
    margin: {mod_mar};
    border-radius: {r_mod};
}}

/* workspaces: a quiet track with dots (round in the capsule look, square in the cube look); the active one grows
   into a pill. Dots use @outline (>= 3:1 on the track), the active one @primary; the SHAPE tells them apart too. */
{centered}

{W} #workspaces {{
    background-color: @ui-card;
    border-radius: {r_track};
    padding: {ws_pad};
    margin: {ws_mar};
}}

{W} #workspaces button {{
    padding: 0;
    margin: {btn_mar};
    {btn_size}
    border-radius: {r_dot};
    color: transparent;
    background-color: @outline;
}}

/* order matters (same specificity): hover < urgent < active */
{W} #workspaces button:hover {{
    background-color: @on-surface-variant;
    {hover_grow}
}}

{W} #workspaces button.urgent {{
    background-color: @error;
}}

{W} #workspaces button.active {{
    background-color: @primary;
    {grow}
}}

{flat_hover} {{
    background-color: @ui-card-hover;
}}

/* the notification button is a three-line "menu" icon; it lights up when there are notifications, dims in do-not-disturb */
{W} #custom-swaync {{
    font-size: 1.25em;
}}

{W} #custom-swaync.notification {{
    color: @primary;
}}

{W} #custom-swaync.dnd-none,
{W} #custom-swaync.dnd-notification,
{W} #custom-swaync.inhibited-none,
{W} #custom-swaync.inhibited-notification {{
    color: @outline;
}}

/* the mosque icon is accented while the adhan is fresh (see prayer_times.py) */
{W} #custom-prayer.adhan {{
    color: @primary;
}}

{W} #battery.charging,
{W} #battery.plugged {{
    color: @success;
}}

{W} #battery.warning:not(.charging) {{
    color: @warning;
}}

{W} #battery.critical:not(.charging) {{
    color: @error;
}}

/* the dock part: one tile per app (pinned = image modules, running = taskbar buttons) */
{tiles} {{
    background-color: transparent;
    border-radius: {r_tile};
    padding: {tile_pad};
    margin: {tile_mar};
}}

{W} #image:hover,
{W} #taskbar button:hover {{
    background-color: @ui-card-hover;
}}

{W} #image:active,
{W} #taskbar button:active {{
    background-color: @ui-card;
}}

/* running apps that are not pinned: a short bar in the accent color (pinned apps draw it inside their icon) */
{W} #taskbar button {{
    background-image: {grad};
    background-size: {grad_size};
    background-repeat: no-repeat;
    background-position: {grad_pos};
}}

{W} #taskbar button.active {{
    background-color: @ui-card;
}}

{W} #taskbar button.urgent {{
    background-color: @error;
}}
"""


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
    return dockapps.app_dirs()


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
    key = hashlib.sha1(json.dumps({k: app[k] for k in ("id", "classes", "command", "icon", "label")},
                                  sort_keys=True).encode()).hexdigest()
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


def icon_info(app, col):
    """-> (icon file, tooltip) for a pinned app, as it looks right now (running or not)."""
    running = bool(windows_of(app))
    path = render(app, resolve_icon(app), running, col)
    return path, app["label"] + ("  (running)" if running else "")


def icon(app_id):
    _, app = find_app(app_id)
    try:
        path, tip = icon_info(app, read_colors())
    except Exception as e:                                 # never leave Waybar with a traceback
        print(f"dock icon {app_id}: {e}", file=sys.stderr)
        return
    print(path)
    print(tip)


def out_file(app_id):
    return os.path.join(CACHE, f"out-{app_id}.txt")


def refresh_icons(apps=None):
    """slide style: write what every icon module will show ("path\ntooltip") to out-<id>.txt, only when it changed."""
    if apps is None:
        apps = parse_conf()[1]
    col = read_colors()
    os.makedirs(CACHE, exist_ok=True)
    for a in apps:
        try:
            path, tip = icon_info(a, col)
        except Exception as e:
            print(f"dock icon {a['id']}: {e}", file=sys.stderr)
            continue
        text = f"{path}\n{tip}\n"
        f = out_file(a["id"])
        try:
            with open(f, encoding="utf-8") as fh:
                if fh.read() == text:
                    continue
        except OSError:
            pass
        tmp = f + f".tmp{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, f)


# ----------------------------------------------------------------------------------------------
# auto-hide
# ----------------------------------------------------------------------------------------------
def target():
    """What auto-hide acts on: the dock (split layout) or the whole unified bar."""
    if layout() == "unified":
        return {"name": "unified", "json": UNI_JSON, "css": UNI_CSS}
    return {"name": "dock", "json": OUT_JSON, "css": os.path.join(os.path.dirname(OUT_JSON), "dock-style.css")}


def dock_pids():
    """Process ids of the Waybar that auto-hide acts on (started with dock.jsonc / unified.jsonc); killed-but-not-
    reaped ones are skipped."""
    needle = os.path.basename(target()["json"]).encode()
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
                if needle in f.read():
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
    t = target()
    try:
        subprocess.Popen(["waybar", "-c", t["json"], "-s", t["css"]],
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


def watch_zone():
    """-> (edge, half-length of the reveal zone along the edge or None = whole edge, depth of the stay zone)."""
    s, apps = parse_conf()
    if target()["name"] == "unified":
        thick, m = unified_geometry(s, current_shape())
        return position(), None, thick + m + 10
    width, height, margin = geometry(s, apps)
    return "bottom", width / 2 + 60, height + margin + 10


def autohide():
    s, apps = parse_conf()
    edge, half, depth = watch_zone()
    style = autohide_mode()
    if style == "off":
        print("dock autohide: auto-hide is switched off", file=sys.stderr)
        return 0
    slide = style == "slide"
    hide_delay = int(s["autohide-delay"]) / 1000.0
    reveal_delay = 0.12

    def reveal():
        if slide:
            refresh_icons(apps)                             # ready before the dock exists -> all icons in its first frame
            dock_start()
        else:
            tell_dock(True)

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
                right, bottom = left + w, top + h
                if edge in ("bottom", "top"):
                    dist = (bottom - y) if edge == "bottom" else (y - top)       # distance from the bar's screen edge
                    along = abs(x - (left + w / 2))
                else:
                    dist = (x - left) if edge == "left" else (right - x)
                    along = abs(y - (top + h / 2))
                in_trigger = dist <= 2 and (half is None or along <= half)
                in_dock = dist <= depth and (half is None or along <= half + 20)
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
# the app list: list / check
# ----------------------------------------------------------------------------------------------
def short(path):
    return path.replace(HOME, "~")


def cmd_list():
    settings, entries, personal = dockapps.read_files()
    apps, hidden, problems = dockapps.resolve_all(entries, truthy(settings["hide-missing"]))
    shown_ids = {a["id"] for a in apps}
    where = short(dockapps.LOCAL_CONF) if personal else short(dockapps.CONF) + "  (the defaults; make your own: dock.py init)"
    print(f"list: {where}\n")
    print(f"{'id':12s} {'state':8s} {'label':16s} {'window class':22s} command")
    for a in apps + hidden:
        state = "shown" if a["id"] in shown_ids else "hidden"
        print(f"{a['id']:12s} {state:8s} {(a['label'] or '-')[:16]:16s} {(','.join(a['classes']) or '-')[:22]:22s} "
              f"{a['command'] or '(not installed: ' + ', '.join(a['tried']) + ')'}")
    for path, line, level, msg in problems:
        print(f"\n{short(path)}:{line}: {level}: {msg}")
    return 0


def cmd_check():
    """Look for mistakes. Errors make the exit status 1; hidden apps and missing icons are only reported."""
    settings, entries, personal = dockapps.read_files()
    found = []                                             # (file, line, level, message)
    for path in (dockapps.CONF, dockapps.LOCAL_CONF):
        s_file, _ = dockapps.parse_file(path)
        for key, val in s_file.items():
            if key not in DEFAULTS:
                found.append((path, 0, "warning", f"unknown setting @{key} (known: {', '.join(sorted(DEFAULTS))})"))
            elif key in ("size", "margin", "running-slots", "autohide-delay", "unified-size") and not val.isdigit():
                found.append((path, 0, "error", f"@{key} must be a number, not '{val}'"))
    apps, hidden, problems = dockapps.resolve_all(entries, truthy(settings["hide-missing"]))
    found += problems
    for a in hidden:
        e = a["entry"]
        found.append((e["file"], e["line"], "hidden", f"{a['label'] or a['id']}: not installed (looked for: "
                      f"{', '.join(a['tried']) or a['command']}); it stays out of the dock until it is"))
    for a in apps:
        e = a["entry"]
        icon = a["icon"]
        if icon.startswith("glyph:"):
            continue
        if not icon:
            found.append((e["file"], e["line"], "warning", f"{a['label']}: no icon found, a letter tile is used "
                          f"(add icon=NAME or icon=/path/to/file.png)"))
        elif not find_icon(os.path.expanduser(icon)):
            found.append((e["file"], e["line"], "warning", f"{a['label']}: icon '{icon}' not found in your icon themes, "
                          f"a letter tile is used"))
        if e["kind"] == "app" and not a["classes"]:
            found.append((e["file"], e["line"], "warning", f"{a['label']}: no window class known, the dock cannot "
                          f"show it as running (add class=... ; see: hyprctl clients)"))
    where = short(dockapps.LOCAL_CONF) if personal else short(dockapps.CONF)
    print(f"checked {where}: {len(apps)} app(s) shown, {len(hidden)} hidden")
    order = {"error": 0, "warning": 1, "hidden": 2}
    for path, line, level, msg in sorted(found, key=lambda f: (f[0], f[1], order.get(f[2], 3))):
        print(f"  {short(os.path.basename(path)) + ':' + str(line) if line else short(os.path.basename(path)):28s} "
              f"{level.upper() if level == 'error' else level:8s} {msg}")
    errors = sum(1 for f in found if f[2] == "error")
    print("ok" if not found else (f"{errors} error(s)" if errors else "no errors"))
    return 1 if errors else 0


def cmd_init():
    created = dockapps.ensure_local()
    print(("created " if created else "already there: ") + short(dockapps.LOCAL_CONF))
    return 0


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
    elif len(argv) >= 2 and argv[1] == "gen-unified":
        gen_unified()
    elif len(argv) >= 2 and argv[1] == "list":
        return cmd_list()
    elif len(argv) >= 2 and argv[1] == "check":
        return cmd_check()
    elif len(argv) >= 2 and argv[1] == "init":
        return cmd_init()
    elif len(argv) >= 2 and argv[1] == "pick":
        return dockapps.cmd_pick()
    elif len(argv) >= 2 and argv[1] == "unpin":
        return dockapps.cmd_unpin()
    elif len(argv) >= 3 and argv[1] == "pin":
        return dockapps.cmd_pin(argv[2:])
    elif len(argv) >= 2 and argv[1] == "pin-active":
        return dockapps.cmd_pin_active()
    elif len(argv) >= 2 and argv[1] == "layout":
        print(layout())
    elif len(argv) >= 2 and argv[1] == "position":
        print(position())
    elif len(argv) >= 3 and argv[1] == "launch":
        mode = "new" if argv[2] == "--new" else "close" if argv[2] == "--close" else "focus"
        launch(argv[-1], mode)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
