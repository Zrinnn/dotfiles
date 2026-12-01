#!/usr/bin/env bash
# blur.sh - turn the blur ("glass") look of Waybar, SwayNC and Rofi on or off.
#
#   blur.sh            toggle  (SUPER + SHIFT + B)
#   blur.sh on|off     set it directly
#   blur.sh status     print "on" or "off"
#
# ON : the bars / panels / cards become translucent and tinted by the wallpaper's dominant color,
#      and Hyprland blurs what is behind them.
# OFF: the same elements go back to plain solid colors.
# All the work is done by colors-apply.sh (colors + ~/.config/hypr/blur.lua + reload).
set -u
APPLY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/colors-apply.sh"
case "${1:-toggle}" in
    toggle)  exec "$APPLY" --blur toggle ;;
    on|off)  exec "$APPLY" --blur "$1" ;;
    status)  s=$(cat "$HOME/.cache/blur-mode" 2> /dev/null); [ "$s" = on ] && echo on || echo off ;;
    *) echo "usage: blur.sh [toggle|on|off|status]" >&2; exit 2 ;;
esac
