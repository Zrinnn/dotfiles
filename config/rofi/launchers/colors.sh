#!/usr/bin/env bash
# colors.sh - rofi menu for everything about COLORS. Today: dark mode / light mode, blur on / off.
#
#   colors.sh            open the menu (SUPER + SHIFT + C)
#   colors.sh toggle     flip dark <-> light without opening a menu
#   colors.sh dark       / light: set it directly
#   colors.sh blur       flip blur on <-> off (same as SUPER + SHIFT + B)
#
# ADD A NEW COLOR FEATURE LATER: add one line to ENTRIES below, "label|command".
# The label is what you see in the menu, the command runs when you pick it.

APPLY="$HOME/scripts/colors-apply.sh"
STATE="$HOME/.cache/color-mode"
BLUR_STATE="$HOME/.cache/blur-mode"
ROFI_THEME="$HOME/.config/rofi/styles/theme-switcher.rasi"

if [ $# -gt 0 ]; then
    case "$1" in
        toggle|dark|light) exec "$APPLY" --mode "$1" ;;
        blur)              exec "$APPLY" --blur toggle ;;
        *) echo "usage: colors.sh [toggle|dark|light|blur]" >&2; exit 2 ;;
    esac
fi

# close the menu if it is already open (same key pressed twice)
if pgrep -f "rofi -dmenu -p Colors" > /dev/null; then pkill -f "rofi -dmenu -p Colors"; exit 0; fi

current=$(cat "$STATE" 2> /dev/null); [ "$current" = light ] || current=dark
mark() { [ "$1" = "$current" ] && printf '   (current)'; }
blur_now=$(cat "$BLUR_STATE" 2> /dev/null); [ "$blur_now" = on ] || blur_now=off
if [ "$blur_now" = on ]; then blur_label="Blur: on   (turn off)"; else blur_label="Blur: off   (turn on)"; fi

ENTRIES=(
    "󰖔  Dark mode$(mark dark)|$APPLY --mode dark"
    "󰖨  Light mode$(mark light)|$APPLY --mode light"
    "󰂵  ${blur_label}|$APPLY --blur toggle"
    # new features go here, for example:
    # "Something else|$HOME/scripts/something.sh"
)

labels=""
for e in "${ENTRIES[@]}"; do labels+="${e%%|*}"$'\n'; done

pick=$(printf '%s' "$labels" | rofi -dmenu -p "Colors" -no-custom -format i -theme "$ROFI_THEME")
[ -n "$pick" ] || exit 0
bash -c "${ENTRIES[$pick]#*|}"
