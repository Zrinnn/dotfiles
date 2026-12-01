#!/usr/bin/env bash
# panels.sh - switch the Waybar BAR and the Waybar DOCK on and off, each on its own.
#
#   panels.sh menu                   rofi menu (SUPER + SHIFT + D): bar, dock, both, dock auto-hide
#   panels.sh toggle bar|dock|both   flip one (or both)
#   panels.sh on|off  bar|dock|both  set one (or both) directly
#   panels.sh status [bar|dock]      print "on"/"off" (the saved choice) and whether it is running
#   panels.sh start                  start every panel that is switched on and not running (login autostart)
#   panels.sh reload                 start what is missing, reload the style/config of what runs (theme switch)
#   panels.sh restart bar|dock       stop and start again (e.g. after editing dock-apps.conf)
#   panels.sh autohide on|off|toggle|status   dock auto-hide (hides until the mouse touches the bottom edge)
#   panels.sh refresh                after a color / blur change: bar reloads, dock reloads or restarts
#   panels.sh running bar|dock       exit status 0 if that panel is running (used by other scripts)
#
# The bar and the dock are two separate `waybar` processes. They are told apart by their command line
# (the dock is started with dock.jsonc), so switching ONE off sends SIGTERM to that process only.
# The choice is remembered in ~/.cache/panel-bar and ~/.cache/panel-dock (default: both on), so the next login
# starts only what you left switched on. Auto-hide is remembered in ~/.cache/dock-autohide (default: the
# @autohide line of dock-apps.conf). With auto-hide a small watcher (dock.py autohide) runs next to the dock.
# Auto-hide style "slide" (default): the WATCHER starts and stops the dock's Waybar, which is what lets Hyprland
# slide it in and out, so while the dock is hidden there is no dock process at all, only the watcher.
# That is why "is the dock active" means: its Waybar OR its watcher is running.
set -u
WB="$HOME/.config/waybar"
CACHE="$HOME/.cache"
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOCKPY="$SELF_DIR/dock.py"

pids() {   # pids bar|dock -> process ids of that panel
    local pid args
    for pid in $(pgrep -x waybar 2> /dev/null); do
        [ "$(awk '{print $3}' "/proc/$pid/stat" 2> /dev/null)" = Z ] && continue      # a killed process waiting to be reaped
        args=$({ tr '\0' ' ' < "/proc/$pid/cmdline"; } 2> /dev/null) || continue      # the process may exit right now
        case "$args" in
            *dock.jsonc*) [ "$1" = dock ] && echo "$pid" ;;
            *)            [ "$1" = bar ]  && echo "$pid" ;;
        esac
    done
}
is_running() {
    if [ "$1" = dock ]; then [ -n "$(pids dock)" ] || [ -n "$(watcher_pids)" ]; else [ -n "$(pids "$1")" ]; fi
}
choice() { local c; c=$(cat "$CACHE/panel-$1" 2> /dev/null); [ "$c" = off ] && echo off || echo on; }
save()   { mkdir -p "$CACHE"; echo "$2" > "$CACHE/panel-$1"; }

autohide_state() { python3 "$DOCKPY" autohide-state 2> /dev/null || echo off; }
autohide_mode()  { python3 "$DOCKPY" autohide-mode 2> /dev/null || echo off; }     # off | slide | instant
watcher_pids()   { pgrep -f "dock\\.py autohide\$" 2> /dev/null; }
start_watcher()  { [ -z "$(watcher_pids)" ] && setsid -f python3 "$DOCKPY" autohide > /dev/null 2>&1; return 0; }
stop_watcher()   { local w; w=$(watcher_pids); [ -n "$w" ] && kill $w 2> /dev/null; return 0; }

sync_dock_style() {   # dock-style.css follows the shape (cube / capsule) of the bar's style.css
    local shape=capsule
    case "$(readlink -f "$WB/style.css" 2> /dev/null)" in *theme2.css) shape=cube ;; esac
    ln -sfn "$WB/dock-$shape.css" "$WB/dock-style.css"
}

start_panel() {   # start_panel bar|dock
    is_running "$1" && return 0
    case "$1" in
        bar)  setsid -f waybar -c "$WB/config.jsonc" -s "$WB/style.css" > /dev/null 2>&1 ;;
        dock) sync_dock_style
              python3 "$DOCKPY" gen || { echo "panels: could not write dock.jsonc" >&2; return 1; }
              case "$(autohide_mode)" in
                  slide)   start_watcher ;;      # the watcher starts / stops the dock itself: that is what slides
                  instant) setsid -f waybar -c "$WB/dock.jsonc" -s "$WB/dock-style.css" > /dev/null 2>&1
                           start_watcher ;;
                  *)       setsid -f waybar -c "$WB/dock.jsonc" -s "$WB/dock-style.css" > /dev/null 2>&1 ;;
              esac ;;
    esac
}
stop_panel() {    # stop_panel bar|dock  -> SIGTERM to THAT panel only
    local p n=0
    if [ "$1" = dock ]; then       # watcher first, and wait for it, so it cannot start the dock again behind our back
        stop_watcher
        while [ -n "$(watcher_pids)" ] && [ $n -lt 20 ]; do sleep 0.05; n=$((n+1)); done
        n=0
    fi
    p=$(pids "$1"); [ -z "$p" ] && return 0
    kill $p 2> /dev/null
    while [ -n "$(pids "$1")" ] && [ $n -lt 20 ]; do sleep 0.1; n=$((n+1)); done
    [ -n "$(pids "$1")" ] && kill -9 $(pids "$1") 2> /dev/null
    return 0
}
reload_panel() {  # reload_panel bar|dock : style + config in place, no restart
    is_running "$1" || return 0
    local p; p=$(pids "$1")
    if [ "$1" = dock ]; then
        sync_dock_style
        if [ "$(autohide_state)" = on ]; then
            # with auto-hide SIGUSR2 means "hide", not "reload": restart instead (the dock is hidden most of the time anyway)
            stop_panel dock; start_panel dock
            return 0
        fi
        python3 "$DOCKPY" gen
    fi
    [ -n "$p" ] && kill -USR2 $p 2> /dev/null
}

targets() { case "${1:-}" in bar) echo bar ;; dock) echo dock ;; both|all) echo "bar dock" ;; *) return 1 ;; esac; }
say() { command -v notify-send > /dev/null && notify-send -t 2500 "Panels" "$1"; }

set_panel() {     # set_panel bar|dock on|off
    save "$1" "$2"
    if [ "$2" = on ]; then start_panel "$1"; else stop_panel "$1"; fi
}

menu() {
    local PROMPT="Bar and Dock" bar dock b d a both_label both_cmd pick
    # same trick as the other menus: calling it again while it is open closes it
    pgrep -f "rofi -dmenu -p $PROMPT" > /dev/null && { pkill -f "rofi -dmenu -p $PROMPT"; return; }
    bar=$(choice bar); dock=$(choice dock)
    [ "$bar" = on ]  && b="Bar:  on   (turn off)" || b="Bar:  off   (turn on)"
    [ "$dock" = on ] && d="Dock: on   (turn off)" || d="Dock: off   (turn on)"
    [ "$(autohide_state)" = on ] && a="Dock auto-hide: on   (turn off)" || a="Dock auto-hide: off   (turn on)"
    if [ "$bar" = on ] && [ "$dock" = on ]; then both_label="Turn both off"; both_cmd="off"; else both_label="Turn both on"; both_cmd="on"; fi
    pick=$(printf '%s\n%s\n%s\n%s\n' "󰍜  $b" "󰕮  $d" "󰘖  $a" "󰐥  $both_label" |
        rofi -dmenu -i -p "$PROMPT" -format i -theme "$HOME/.config/rofi/styles/theme-switcher.rasi")
    case "$pick" in
        0) "$0" toggle bar ;;
        1) "$0" toggle dock ;;
        2) "$0" autohide toggle ;;
        3) "$0" "$both_cmd" both ;;
    esac
}

cmd="${1:-menu}"; shift || true
case "$cmd" in
    menu)    menu ;;
    toggle)  t=$(targets "${1:-}") || { echo "usage: panels.sh toggle bar|dock|both" >&2; exit 2; }
             msg=""
             if [ "$t" = "bar dock" ]; then        # "both": all on -> all off, anything else -> all on
                 if [ "$(choice bar)" = on ] && [ "$(choice dock)" = on ]; then want=off; else want=on; fi
                 for x in $t; do set_panel "$x" "$want"; done
                 msg="bar and dock $want"
             else
                 if [ "$(choice "$t")" = on ]; then set_panel "$t" off; msg="$t off"; else set_panel "$t" on; msg="$t on"; fi
             fi
             say "$msg" ;;
    on|off)  t=$(targets "${1:-}") || { echo "usage: panels.sh $cmd bar|dock|both" >&2; exit 2; }
             for x in $t; do set_panel "$x" "$cmd"; done ;;
    status)  for x in $(targets "${1:-both}"); do printf '%s: %s (%s)\n' "$x" "$(choice "$x")" "$(is_running "$x" && echo running || echo stopped)"; done
             [ "${1:-both}" != bar ] && printf 'dock auto-hide: %s (%s)\n' "$(autohide_state)" "$(autohide_mode)" ;;
    autohide) case "${1:-status}" in
                  status) autohide_state ;;
                  on|off|toggle)
                      cur=$(autohide_state); new="${1}"
                      [ "$new" = toggle ] && { [ "$cur" = on ] && new=off || new=on; }
                      mkdir -p "$CACHE"; echo "$new" > "$CACHE/dock-autohide"
                      # the dock's config depends on it (hidden start, exclusive zone, signals): restart it if it runs
                      if is_running dock; then stop_panel dock; start_panel dock; fi
                      say "dock auto-hide $new" ;;
                  *) echo "usage: panels.sh autohide on|off|toggle|status" >&2; exit 2 ;;
              esac ;;
    refresh) [ -n "$(pids bar)" ] && kill -USR2 $(pids bar) 2> /dev/null
             if is_running dock; then
                 if [ "$(autohide_state)" = on ]; then stop_panel dock; start_panel dock; else kill -USR2 $(pids dock) 2> /dev/null; fi   # autohide: SIGUSR2 would mean "hide"
             fi ;;
    start)   for x in bar dock; do [ "$(choice "$x")" = on ] && start_panel "$x"; done ;;
    reload)  for x in bar dock; do
                 if [ "$(choice "$x")" = on ]; then
                     if is_running "$x"; then reload_panel "$x"; else start_panel "$x"; fi
                 fi
             done ;;
    restart) t=$(targets "${1:-}") || { echo "usage: panels.sh restart bar|dock|both" >&2; exit 2; }
             for x in $t; do stop_panel "$x"; [ "$(choice "$x")" = on ] && start_panel "$x"; done ;;
    running) [ "${1:-}" = bar ] || [ "${1:-}" = dock ] || exit 2; is_running "$1" ;;
    -h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//' ;;
    *) echo "panels.sh: unknown command '$cmd' (try --help)" >&2; exit 2 ;;
esac
