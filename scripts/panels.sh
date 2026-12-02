#!/usr/bin/env bash
# panels.sh - the Waybar bar and dock: switch them on and off, choose the layout and the position.
#
#   panels.sh menu                       rofi menu (SUPER + SHIFT + D)
#   panels.sh toggle bar|dock|both       flip one (or both)             [dock: split layout only]
#   panels.sh on|off  bar|dock|both      set one (or both) directly
#   panels.sh layout split|unified|toggle|status
#                                        split   = top bar + a separate dock
#                                        unified = ONE connected bar with the dock in the middle (like Windows 11)
#   panels.sh position top|bottom|left|right|next|status
#                                        where the unified bar sits (left / right = a vertical bar)
#   panels.sh autohide on|off|toggle|status
#                                        hide until the mouse touches the screen edge (the dock in split,
#                                        the whole bar in unified)
#   panels.sh status [bar|dock]          saved choice + whether it is running
#   panels.sh start                      start every panel that is switched on and not running (login autostart)
#   panels.sh reload                     start what is missing, reload the style/config of what runs (theme switch)
#   panels.sh refresh                    after a color / blur change: reload what runs (never starts anything)
#   panels.sh restart bar|dock           stop and start again (e.g. after editing dock-apps.conf)
#   panels.sh running bar|dock           exit status 0 if that panel is active (used by other scripts)
#
# Every panel is its own `waybar` process, told apart by its command line (dock.jsonc = the dock, anything else = the
# bar, which in the unified layout is unified.jsonc). Switching ONE off sends SIGTERM to that process only.
# Choices are remembered in ~/.cache: panel-bar, panel-dock (on/off, default on), bar-layout, bar-position,
# dock-autohide (split) and bar-autohide (unified). Their defaults are the @ lines of dock-apps.conf.
#
# Auto-hide style "slide" (default): a small WATCHER (dock.py autohide) starts and stops the auto-hidden Waybar,
# which is what lets Hyprland slide it in and out, so while it is hidden there is no process for it at all, only the
# watcher. That is why "is a panel active" means: its Waybar OR (it is the one the watcher serves AND the watcher runs).
set -u
WB="$HOME/.config/waybar"
CACHE="$HOME/.cache"
SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOCKPY="$SELF_DIR/dock.py"

cur_layout()     { python3 "$DOCKPY" layout 2> /dev/null || echo split; }          # split | unified
cur_position()   { python3 "$DOCKPY" position 2> /dev/null || echo bottom; }
autohide_state() { python3 "$DOCKPY" autohide-state 2> /dev/null || echo off; }     # on | off  (of what the layout shows)
autohide_mode()  { python3 "$DOCKPY" autohide-mode 2> /dev/null || echo off; }      # off | slide | instant
served()         { [ "$(cur_layout)" = unified ] && echo bar || echo dock; }        # the panel auto-hide acts on
panels()         { [ "$(cur_layout)" = unified ] && echo bar || echo "bar dock"; }  # panels that exist in this layout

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
watcher_pids()  { pgrep -f "dock\\.py autohide\$" 2> /dev/null; }
start_watcher() { [ -z "$(watcher_pids)" ] && setsid -f python3 "$DOCKPY" autohide > /dev/null 2>&1; return 0; }
stop_watcher()  { local w; w=$(watcher_pids); [ -n "$w" ] && kill $w 2> /dev/null; return 0; }
is_running() {
    [ -n "$(pids "$1")" ] || { [ "$1" = "$(served)" ] && [ -n "$(watcher_pids)" ]; }
}
choice() { local c; c=$(cat "$CACHE/panel-$1" 2> /dev/null); [ "$c" = off ] && echo off || echo on; }
save()   { mkdir -p "$CACHE"; echo "$2" > "$CACHE/panel-$1"; }
say()    { command -v notify-send > /dev/null && notify-send -t 2500 "Panels" "$1"; return 0; }

sync_dock_style() {   # dock-style.css follows the shape (cube / capsule) of the bar's style.css
    local shape=capsule
    case "$(readlink -f "$WB/style.css" 2> /dev/null)" in *theme2.css) shape=cube ;; esac
    ln -sfn "$WB/dock-$shape.css" "$WB/dock-style.css"
}
generate() {          # generate bar|dock : (re)write the generated config of that panel, if it has one
    case "$1" in
        dock) sync_dock_style; python3 "$DOCKPY" gen ;;
        bar)  if [ "$(cur_layout)" = unified ]; then python3 "$DOCKPY" gen-unified; else return 0; fi ;;
    esac
}
cmd_of() {            # cmd_of bar|dock -> the waybar command line of that panel in this layout
    case "$1" in
        dock) echo "waybar -c $WB/dock.jsonc -s $WB/dock-style.css" ;;
        bar)  if [ "$(cur_layout)" = unified ]; then echo "waybar -c $WB/unified.jsonc -s $WB/unified-style.css"
              else echo "waybar -c $WB/config.jsonc -s $WB/style.css"; fi ;;
    esac
}

start_panel() {   # start_panel bar|dock
    is_running "$1" && return 0
    generate "$1" || { echo "panels: could not write the config of $1" >&2; return 1; }
    if [ "$1" = "$(served)" ]; then
        case "$(autohide_mode)" in
            slide)   start_watcher; return 0 ;;     # the watcher starts / stops it itself: that is what slides
            instant) setsid -f $(cmd_of "$1") > /dev/null 2>&1; start_watcher; return 0 ;;
        esac
    fi
    setsid -f $(cmd_of "$1") > /dev/null 2>&1
}
stop_panel() {    # stop_panel bar|dock  -> SIGTERM to THAT panel only
    local p n=0
    if [ "$1" = "$(served)" ]; then   # watcher first, and wait for it, so it cannot start the panel again behind our back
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
    if [ "$1" = "$(served)" ] && [ "$(autohide_state)" = on ]; then
        # with auto-hide SIGUSR2 means "hide", not "reload": restart instead (it is hidden most of the time anyway)
        stop_panel "$1"; start_panel "$1"
        return 0
    fi
    generate "$1"
    local p; p=$(pids "$1")
    [ -n "$p" ] && kill -USR2 $p 2> /dev/null
    return 0
}

targets() {   # targets bar|dock|both -> the panels meant, for this layout
    case "${1:-}" in
        bar)      echo bar ;;
        dock)     if [ "$(cur_layout)" = unified ]; then echo "panels: in the unified layout the dock is part of the bar" >&2; return 1; fi; echo dock ;;
        both|all) panels ;;
        *)        return 1 ;;
    esac
}
set_panel() {     # set_panel bar|dock on|off
    save "$1" "$2"
    if [ "$2" = on ]; then start_panel "$1"; else stop_panel "$1"; fi
}
set_autohide() {  # set_autohide on|off|toggle
    local cur new f
    cur=$(autohide_state); new="$1"
    [ "$new" = toggle ] && { [ "$cur" = on ] && new=off || new=on; }
    [ "$(cur_layout)" = unified ] && f=bar-autohide || f=dock-autohide
    mkdir -p "$CACHE"; echo "$new" > "$CACHE/$f"
    # the config depends on it (hidden start, exclusive zone, signals): restart the panel if it runs
    if is_running "$(served)"; then stop_panel "$(served)"; start_panel "$(served)"; fi
    say "auto-hide $new"
}
set_layout() {    # set_layout split|unified|toggle
    local cur new x
    cur=$(cur_layout); new="$1"
    [ "$new" = toggle ] && { [ "$cur" = split ] && new=unified || new=split; }
    case "$new" in split|unified) ;; *) echo "usage: panels.sh layout split|unified|toggle|status" >&2; return 2 ;; esac
    [ "$new" = "$cur" ] && return 0
    stop_panel bar; stop_panel dock                  # with the rules of the layout we are leaving
    mkdir -p "$CACHE"; echo "$new" > "$CACHE/bar-layout"
    for x in $(panels); do [ "$(choice "$x")" = on ] && start_panel "$x"; done
    say "layout: $new"
}
set_position() {  # set_position top|bottom|left|right|next
    local cur new
    cur=$(cur_position); new="$1"
    if [ "$new" = next ]; then
        case "$cur" in top) new=right ;; right) new=bottom ;; bottom) new=left ;; *) new=top ;; esac
    fi
    case "$new" in top|bottom|left|right) ;; *) echo "usage: panels.sh position top|bottom|left|right|next|status" >&2; return 2 ;; esac
    mkdir -p "$CACHE"; echo "$new" > "$CACHE/bar-position"
    if [ "$(cur_layout)" = unified ] && is_running bar; then stop_panel bar; start_panel bar; fi
    say "position: $new"
}

menu() {
    local PROMPT="Bar and Dock" pick i
    local -a labels=() cmds=()
    # same trick as the other menus: calling it again while it is open closes it
    pgrep -f "rofi -dmenu -p $PROMPT" > /dev/null && { pkill -f "rofi -dmenu -p $PROMPT"; return; }
    add() { labels+=("$1"); cmds+=("$2"); }
    local bar dock ah
    bar=$(choice bar); dock=$(choice dock); ah=$(autohide_state)
    if [ "$(cur_layout)" = unified ]; then
        if [ "$bar" = on ]; then add "󰍜  Bar:  on   (turn off)" "toggle bar"; else add "󰍜  Bar:  off   (turn on)" "toggle bar"; fi
        if [ "$ah" = on ]; then add "󰘖  Auto-hide: on   (turn off)" "autohide toggle"; else add "󰘖  Auto-hide: off   (turn on)" "autohide toggle"; fi
        add "󰁁  Position: $(cur_position)   (change...)" "__position__"
        add "󰕮  Layout: unified   (switch to split)" "layout split"
    else
        if [ "$bar" = on ]; then add "󰍜  Bar:  on   (turn off)" "toggle bar"; else add "󰍜  Bar:  off   (turn on)" "toggle bar"; fi
        if [ "$dock" = on ]; then add "󰕮  Dock: on   (turn off)" "toggle dock"; else add "󰕮  Dock: off   (turn on)" "toggle dock"; fi
        if [ "$ah" = on ]; then add "󰘖  Dock auto-hide: on   (turn off)" "autohide toggle"; else add "󰘖  Dock auto-hide: off   (turn on)" "autohide toggle"; fi
        add "󰌪  Layout: split   (switch to one connected bar)" "layout unified"
        if [ "$bar" = on ] && [ "$dock" = on ]; then add "󰐥  Turn both off" "off both"; else add "󰐥  Turn both on" "on both"; fi
    fi
    pick=$(printf '%s\n' "${labels[@]}" | rofi -dmenu -i -p "$PROMPT" -format i -theme "$HOME/.config/rofi/styles/theme-switcher.rasi")
    [ -z "$pick" ] && return 0
    i=$pick
    if [ "${cmds[$i]}" = "__position__" ]; then
        local p mark cur x; cur=$(cur_position)
        p=$(for x in top bottom left right; do if [ "$x" = "$cur" ]; then mark="   (current)"; else mark=""; fi; printf '%s\n' "$x$mark"; done |
            rofi -dmenu -i -p "Position" -theme "$HOME/.config/rofi/styles/theme-switcher.rasi")
        p=${p%% *}
        [ -n "$p" ] && "$0" position "$p"
        return 0
    fi
    # shellcheck disable=SC2086
    "$0" ${cmds[$i]}
}

cmd="${1:-menu}"; shift || true
case "$cmd" in
    menu)    menu ;;
    toggle)  t=$(targets "${1:-}") || { echo "usage: panels.sh toggle bar|dock|both" >&2; exit 2; }
             if [ "${1:-}" = both ] || [ "${1:-}" = all ]; then      # "both": all on -> all off, anything else -> all on
                 want=on; all_on=1
                 for x in $t; do [ "$(choice "$x")" = on ] || all_on=0; done
                 [ "$all_on" = 1 ] && want=off
                 for x in $t; do set_panel "$x" "$want"; done
                 say "$(echo $t | sed 's/ / and /') $want"
             else
                 if [ "$(choice "$t")" = on ]; then set_panel "$t" off; say "$t off"; else set_panel "$t" on; say "$t on"; fi
             fi ;;
    on|off)  t=$(targets "${1:-}") || { echo "usage: panels.sh $cmd bar|dock|both" >&2; exit 2; }
             for x in $t; do set_panel "$x" "$cmd"; done ;;
    layout)  case "${1:-status}" in status) cur_layout ;; *) set_layout "$1" ;; esac ;;
    position) case "${1:-status}" in status) cur_position ;; *) set_position "$1" ;; esac ;;
    autohide) case "${1:-status}" in
                  status) autohide_state ;;
                  on|off|toggle) set_autohide "$1" ;;
                  *) echo "usage: panels.sh autohide on|off|toggle|status" >&2; exit 2 ;;
              esac ;;
    status)  for x in $(panels); do
                 [ "${1:-both}" = both ] || [ "${1:-both}" = "$x" ] || continue
                 printf '%s: %s (%s)\n' "$x" "$(choice "$x")" "$(is_running "$x" && echo running || echo stopped)"
             done
             printf 'layout: %s, position: %s, auto-hide: %s (%s)\n' "$(cur_layout)" "$(cur_position)" "$(autohide_state)" "$(autohide_mode)" ;;
    refresh) for x in $(panels); do is_running "$x" && reload_panel "$x"; done; true ;;
    start)   for x in $(panels); do [ "$(choice "$x")" = on ] && start_panel "$x"; done; true ;;
    reload)  for x in $(panels); do
                 if [ "$(choice "$x")" = on ]; then
                     if is_running "$x"; then reload_panel "$x"; else start_panel "$x"; fi
                 fi
             done ;;
    restart) t=$(targets "${1:-}") || { echo "usage: panels.sh restart bar|dock|both" >&2; exit 2; }
             for x in $t; do stop_panel "$x"; [ "$(choice "$x")" = on ] && start_panel "$x"; done; true ;;
    running) [ "${1:-}" = bar ] || [ "${1:-}" = dock ] || exit 2; is_running "$1" ;;
    -h|--help) sed -n '2,/^set -u/p' "$0" | sed '$d; s/^# \{0,1\}//' ;;
    *) echo "panels.sh: unknown command '$cmd' (try --help)" >&2; exit 2 ;;
esac
