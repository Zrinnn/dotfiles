#!/usr/bin/env bash

# --- Configuration ---
# Updated to your requested directory
WALLDIR="$HOME/walls"

# Picker theme follows the active Waybar theme (theme1 = capsule, theme2 = cube)
case "$(readlink -f "$HOME/.config/waybar/style.css")" in
    *theme2.css) SHAPE="cube" ;;
    *)           SHAPE="capsule" ;;
esac
ROFI_THEME="$HOME/.config/rofi/styles/wall-picker-$SHAPE.rasi"
ROFI_EXTRA=()
if [ ! -f "$ROFI_THEME" ]; then
    # New theme files are not installed yet: fall back to the old theme (needs a forced icon size on rofi 2.0)
    ROFI_THEME="$HOME/.config/rofi/styles/wall-picker.rasi"
    ROFI_EXTRA=(-theme-str 'element-icon { size: 200px; }')
fi
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/wallpaper-thumbs"
HYPRLOCK_CACHE="$HOME/.cache/hyprlock/wallpaper.png"
CURRENT_FILE="${XDG_CACHE_HOME:-$HOME/.cache}/current-wallpaper"   # read by restore-wallpaper.sh at login
THUMB_SIZE="400x400"

# Ensure directories exist
mkdir -p "$CACHE_DIR"
mkdir -p "$(dirname "$HYPRLOCK_CACHE")"

# --- 1. Find Images ---
mapfile -t IMG_FILES < <(find "$WALLDIR" -type f \( -iname "*.jpg" -o -iname "*.png" -o -iname "*.jpeg" -o -iname "*.webp" -o -iname "*.gif" \) | sort)

if [ "${#IMG_FILES[@]}" -eq 0 ]; then
    notify-send "Rofi Wallpaper" "Error: No images found in $WALLDIR"
    exit 1
fi

# --- 2. Generate Thumbnails & Rofi Input ---
# ImageMagick 7 prefers "magick"; "convert" is the deprecated legacy name (may be gone after updates)
if command -v magick > /dev/null; then IM=(magick)
elif command -v convert > /dev/null; then IM=(convert)
else
    notify-send "Rofi Wallpaper" "ImageMagick not found (install: sudo pacman -S imagemagick)"
    IM=()
fi
LOG="$CACHE_DIR/error.log"
: > "$LOG"

ROFI_INPUT=""
for IMG_FILE in "${IMG_FILES[@]}"; do
    BASENAME=$(basename "$IMG_FILE")

    THUMB_FILE="$CACHE_DIR/${BASENAME}.png"
    # A thumbnail that is missing OR empty/broken (failed earlier) is generated again
    if [ ! -s "$THUMB_FILE" ] && [ "${#IM[@]}" -gt 0 ]; then
        rm -f "$THUMB_FILE"
        # [0] = first frame only (otherwise an animated GIF produces one PNG per frame)
        "${IM[@]}" "${IMG_FILE}[0]" -auto-orient -thumbnail "${THUMB_SIZE}^" -gravity center \
            -extent "$THUMB_SIZE" "$THUMB_FILE" 2>>"$LOG" || rm -f "$THUMB_FILE"
    fi
    # Still no thumbnail? Use the original image as the icon so the entry is never blank
    [ -s "$THUMB_FILE" ] || THUMB_FILE="$IMG_FILE"

    # Build the string for Rofi
    ROFI_INPUT+="${BASENAME}\0icon\x1f${THUMB_FILE}\x1finfo\x1f${IMG_FILE}\n"
done

# --- 3. Show Rofi Menu ---
SELECTED_INDEX=$(echo -en "$ROFI_INPUT" | rofi -dmenu \
    -i \
    -show-icons \
    -theme "$ROFI_THEME" \
    "${ROFI_EXTRA[@]}" \
    -p "Choose wallpaper" \
    -format 'i' \
    -selected-row 0
)

# Exit if Escaped
[ -z "$SELECTED_INDEX" ] && exit 0

# Get the path of the selected file
WALLPAPER_PATH="${IMG_FILES[$SELECTED_INDEX]}"
SELECTED_NAME=$(basename "$WALLPAPER_PATH")

# Executing wallpaper change using the new command: awww img
if AWWW_ERR=$(awww img "$WALLPAPER_PATH" -t random 2>&1); then
    # Remember the wallpaper: restore-wallpaper.sh re-applies it at login and the color menu (SUPER + SHIFT + C) uses it
    printf '%s\n' "$WALLPAPER_PATH" > "$CURRENT_FILE"
    # Lock screen background: a still image sized for the screen (first frame for GIFs), made in the background
    if [ "${#IM[@]}" -gt 0 ]; then
        ( "${IM[@]}" "${WALLPAPER_PATH}[0]" -auto-orient -resize "1920x1080^" "$HYPRLOCK_CACHE" 2>>"$LOG" ) &
    fi
    # New colors from the DOMINANT colors of this wallpaper, in the dark/light mode and blur setting you chose last
    # (colorgen.py also reads GIFs: it uses their first frame). Falls back to pywal if that fails.
    # colors-apply.sh also reloads Waybar, SwayNC, kitty and pywalfox, so nothing else is needed here.
    # (this replaces reload_bars() and a pywalfox line whose "&&" had been typed as "\&\&", which never ran)
    "$HOME/scripts/colors-apply.sh" --image "$WALLPAPER_PATH" --quiet
    notify-send "Wallpaper Changed" "${SELECTED_NAME} applied successfully."
else
    notify-send "Wallpaper Changed" "Failed to Change: $AWWW_ERR"
fi

exit 0
