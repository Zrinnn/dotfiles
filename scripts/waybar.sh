#!/usr/bin/env bash
# Theme switcher: Waybar + SwayNC + all Rofi launchers + Hyprland windows + Hyprlock (cube / capsule)

WAYBAR_DIR="$HOME/.config/waybar"
SWAYNC_DIR="$HOME/.config/swaync"
HYPR_DIR="$HOME/.config/hypr"
ROFI_SHARED="$HOME/.config/rofi/shared"
ROFI_THEME="$HOME/.config/rofi/styles/theme-switcher.rasi"
PROMPT="Choose Waybar Theme"

# If this switcher is already open, close it (toggle off) and exit
if pgrep -f "rofi -dmenu -p $PROMPT" > /dev/null; then
    pkill -f "rofi -dmenu -p $PROMPT"
    exit 0
fi

# apply_theme <waybar css> <swaync css> <shape: cube|capsule>
apply_theme() {
    local waybar_css="$1" swaync_css="$2" shape="$3"

    # --- Rofi: switch the global shape (re-read every time rofi opens, no reload needed) ---
    ln -sf "$ROFI_SHARED/shape-$shape.rasi" "$ROFI_SHARED/shape.rasi"

    # --- Waybar ---
    ln -sf "$WAYBAR_DIR/$waybar_css" "$WAYBAR_DIR/style.css"
    if pgrep -x waybar > /dev/null; then
        pkill -SIGUSR2 -x waybar          # reload style + config in place: no restart, no flicker
    else
        nohup waybar >/dev/null 2>&1 &
        disown
    fi

    # --- SwayNC ---
    ln -sf "$SWAYNC_DIR/$swaync_css" "$SWAYNC_DIR/style.css"
    if pgrep -x swaync > /dev/null; then
        swaync-client --reload-css      # reload CSS only, no restart
    else
        nohup swaync >/dev/null 2>&1 &
        disown
    fi

    # --- Hyprland: window rounding / gaps (config is reloaded to apply) ---
    ln -sf "$HYPR_DIR/theme-$shape.lua" "$HYPR_DIR/theme.lua"
    hyprctl reload >/dev/null 2>&1

    # --- Hyprlock: password field shape (read the next time the lock screen starts) ---
    ln -sf "$HYPR_DIR/hyprlock-shape-$shape.conf" "$HYPR_DIR/hyprlock-shape.conf"
}

options="Theme 1 (Capsule)\nTheme 2 (Cube)\nDeactivate"
chosen=$(echo -e "$options" | rofi -dmenu -p "$PROMPT" -no-custom -theme "$ROFI_THEME")

case "$chosen" in
    "Theme 1 (Capsule)") apply_theme "theme1.css" "style-capsule.css" "capsule" ;;
    "Theme 2 (Cube)")    apply_theme "theme2.css" "style-cube.css"    "cube" ;;
    "Deactivate")        pkill -x waybar ;;
esac
