#!/usr/bin/env bash
# Re-apply the last wallpaper chosen with wall-changer.sh (run once at login, after awww-daemon starts)
CURRENT_FILE="${XDG_CACHE_HOME:-$HOME/.cache}/current-wallpaper"
[ -s "$CURRENT_FILE" ] || exit 0
WALL=$(head -n1 "$CURRENT_FILE")
[ -f "$WALL" ] || exit 0

# wait (max ~5s) until the daemon answers
for _ in $(seq 1 25); do
    awww query > /dev/null 2>&1 && break
    sleep 0.2
done
awww img "$WALL" -t none
