#!/usr/bin/env bash
# Status popup (rofi), two panels:
#   LEFT  : clock + date on top; battery | RAM | CPU below (icon + bar + percent)
#   RIGHT : music player (playerctl / MPRIS): title, artist, progress bar, prev / play-pause / next
# Runs only when called (e.g. SUPER+TAB); nothing stays in memory afterwards.
# Needs: playerctl (for the player panel; without it the panel shows "Nothing playing").

# Toggle: close if rofi is already open
if pgrep -x "rofi" > /dev/null; then
    killall rofi
    exit 0
fi

# --- Active theme from the Waybar symlink (theme1 = capsule, theme2 = cube) ---
STYLES="$HOME/.config/rofi/styles"
case "$(readlink -f "$HOME/.config/waybar/style.css")" in
    *theme2.css) THEME="cube" ;;
    *)           THEME="capsule" ;;
esac
RASI_FILE="$STYLES/dynamic_island-$THEME.rasi"

# --- Colors: accent from pywal (color4), dim = unfilled part, danger = low/high ---
ACCENT=$(sed -n 5p "$HOME/.cache/wal/colors" 2>/dev/null)
ACCENT=${ACCENT:-#8ab4f8}
DIM="#4d4d4d"
MUTED="#9a9a9a"
DANGER="#f7768e"
SEGMENTS=6        # bar length in the battery / RAM / CPU cells
PSEGMENTS=10      # bar length of the music progress bar
TITLE_WIDTH=20    # characters shown for title / artist (also sets the width of the right panel)
WIDTH_WITH_COVER=830    # popup width (px) while a player with cover art is active
WIDTH_WITH_PLAYER=730   # popup width (px) while a player without cover art is active
WIDTH_NO_PLAYER=480     # popup width (px) when there is no player (left panel only)
COVER_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/status-cover"   # downloaded/resized covers are cached here
COVER_SIZE=200          # cached cover size (px, square); the popup scales it down

# --- Distance from the top of the screen (px): below Waybar when it is running ---
GAP_WITH_BAR=52
GAP_NO_BAR=12
if pgrep -x waybar > /dev/null; then Y_OFFSET=$GAP_WITH_BAR; else Y_OFFSET=$GAP_NO_BAR; fi

# bar <percent> <color> [segments]  ->  pango markup: filled part in <color>, rest dim
bar() {
    local pct=$1 color=$2 seg=${3:-$SEGMENTS} filled i on="" off=""
    filled=$(( (pct * seg + 50) / 100 ))
    (( filled > seg )) && filled=$seg
    (( pct > 0 && filled == 0 )) && filled=1
    for (( i = 0; i < filled; i++ )); do on+="━"; done
    for (( i = filled; i < seg; i++ )); do off+="━"; done
    printf "<span foreground='%s'>%s</span><span foreground='%s'>%s</span>" "$color" "$on" "$DIM" "$off"
}

# row <icon> <percent> <color>  ->  "ICON  ━━━━━━  57%"
row() {
    printf '%s  %s %3d%%' "$1" "$(bar "$2" "$3")" "$2"
}

# esc <text>: make text safe for pango markup and for the rasi string it is put in
esc() {
    local s=$1
    s=${s//&/&amp;}; s=${s//</&lt;}; s=${s//>/&gt;}
    s=${s//\"/}; s=${s//\\/}
    printf '%s' "$s"
}

# fit <text> <width>: cut with an ellipsis, or pad with spaces, to a fixed width
fit() {
    local s=$1 w=$2
    if (( ${#s} > w )); then s="${s:0:w-1}…"; fi
    printf "%-${w}s" "$s"
}

# fmt <seconds> -> m:ss
fmt() { printf '%d:%02d' $(( $1 / 60 )) $(( $1 % 60 )); }

# cover_path <artUrl>: fetch (http/https) or copy (file://) the cover, make it a square PNG,
# cache it by URL hash and set $COVER. The next time the same cover is used straight from cache.
COVER=""
cover_path() {
    local url=$1 key out tmp f im="convert"
    [[ -z "$url" ]] && return
    command -v convert > /dev/null || im="magick"
    mkdir -p "$COVER_DIR"
    find "$COVER_DIR" -type f -mtime +14 -delete 2>/dev/null     # drop covers unused for 2 weeks
    key=$(printf '%s' "$url" | md5sum | cut -d' ' -f1)
    out="$COVER_DIR/$key.png"
    if [[ ! -s "$out" ]]; then
        tmp="$COVER_DIR/$key.src"
        case "$url" in
            file://*) f=${url#file://}; f=$(printf '%b' "${f//%/\\x}"); cp "$f" "$tmp" 2>/dev/null ;;
            http://*|https://*) curl -fsSL --max-time 2 -o "$tmp" "$url" 2>/dev/null ;;
        esac
        if [[ -s "$tmp" ]]; then
            $im "${tmp}[0]" -thumbnail "${COVER_SIZE}x${COVER_SIZE}^" -gravity center \
                -extent "${COVER_SIZE}x${COVER_SIZE}" "$out" 2>/dev/null
        fi
        rm -f "$tmp"
    fi
    [[ -s "$out" ]] && COVER=$out
}

# ===================== LEFT PANEL =====================
TIME=$(date '+%H:%M')
DATE=$(date '+%a, %d %b')
DATETIME="󰥔  <b>$TIME</b>        󰃭  $DATE"

BAT_CAP=$(cat /sys/class/power_supply/BAT*/capacity 2>/dev/null | head -n1)
BAT_STAT=$(cat /sys/class/power_supply/BAT*/status 2>/dev/null | head -n1)
if [[ -z "$BAT_CAP" ]]; then
    BAT_ROW="󰂎  n/a"
else
    BAT_COLOR="$ACCENT"
    if [[ "$BAT_STAT" == "Charging" ]]; then BAT_ICON="󰂄"
    elif [ "$BAT_CAP" -ge 80 ]; then BAT_ICON="󰁹"
    elif [ "$BAT_CAP" -ge 50 ]; then BAT_ICON="󰁿"
    elif [ "$BAT_CAP" -ge 20 ]; then BAT_ICON="󰁼"
    else BAT_ICON="󰂃"
    fi
    [[ "$BAT_STAT" != "Charging" && "$BAT_CAP" -lt 20 ]] && BAT_COLOR="$DANGER"
    BAT_ROW=$(row "$BAT_ICON" "$BAT_CAP" "$BAT_COLOR")
fi

RAM=$(free -m | awk '/^Mem:/ {printf "%d", ($2-$7)*100/$2}')
RAM=${RAM:-0}
RAM_COLOR="$ACCENT"; (( RAM >= 85 )) && RAM_COLOR="$DANGER"

read -r _ u1 n1 s1 i1 w1 q1 sq1 st1 _ < /proc/stat
sleep 0.25
read -r _ u2 n2 s2 i2 w2 q2 sq2 st2 _ < /proc/stat
IDLE=$(( (i2 + w2) - (i1 + w1) ))
TOTAL=$(( (u2+n2+s2+i2+w2+q2+sq2+st2) - (u1+n1+s1+i1+w1+q1+sq1+st1) ))
CPU=$(( TOTAL > 0 ? 100 * (TOTAL - IDLE) / TOTAL : 0 ))
CPU_COLOR="$ACCENT"; (( CPU >= 85 )) && CPU_COLOR="$DANGER"

# ===================== RIGHT PANEL (playerctl) =====================
# The panel only exists while some app exposes a player (MPRIS): YouTube / YT Music in a browser,
# Spotify, mpv, VLC, ... Playing or Paused counts; Stopped / no player = panel hidden.
# If several players are open, the one that is Playing wins (otherwise the first Paused one).
PLAYER=""
PLAYER_STATUS=""
pick_player() {
    command -v playerctl > /dev/null || return
    local p st first_paused=""
    while IFS= read -r p; do
        [[ -z "$p" ]] && continue
        st=$(playerctl -p "$p" status 2>/dev/null)
        if [[ "$st" == "Playing" ]]; then PLAYER=$p; PLAYER_STATUS=$st; return; fi
        if [[ "$st" == "Paused" && -z "$first_paused" ]]; then first_paused=$p; fi
    done < <(playerctl -l 2>/dev/null)
    if [[ -n "$first_paused" ]]; then PLAYER=$first_paused; PLAYER_STATUS="Paused"; fi
}
pick_player

HAS_PLAYER=0
if [[ -n "$PLAYER" ]]; then
    HAS_PLAYER=1
    TITLE=$(playerctl -p "$PLAYER" metadata --format '{{title}}' 2>/dev/null)
    ARTIST=$(playerctl -p "$PLAYER" metadata --format '{{artist}}' 2>/dev/null)
    POS=$(playerctl -p "$PLAYER" position 2>/dev/null); POS=${POS%.*}; POS=${POS:-0}
    LEN=$(playerctl -p "$PLAYER" metadata mpris:length 2>/dev/null); LEN=$(( ${LEN:-0} / 1000000 ))
    PCT=0; (( LEN > 0 )) && PCT=$(( 100 * POS / LEN ))
    (( PCT > 100 )) && PCT=100
    cover_path "$(playerctl -p "$PLAYER" metadata mpris:artUrl 2>/dev/null)"
    P_TITLE="<b>$(esc "$(fit "${TITLE:-Unknown}" $TITLE_WIDTH)")</b>"
    P_ARTIST="<span foreground='$MUTED'>$(esc "$(fit "${ARTIST:-$PLAYER}" $TITLE_WIDTH)")</span>"
    P_PROGRESS="$(fmt "$POS") $(bar "$PCT" "$ACCENT" $PSEGMENTS) $(fmt "$LEN")"
    if [[ "$PLAYER_STATUS" == "Playing" ]]; then PP_ICON="󰏤"; else PP_ICON="󰐊"; fi
else
    PP_ICON="󰐊"
fi

# ===================== SHOW =====================
# Fill the custom textboxes of the rasi (content = newer rofi, str = older rofi).
# IMPORTANT: every property must be on its OWN LINE. Rofi's lexer reads a string up to the
# LAST quote on the line, so "content" and "str" on one line would swallow everything after them.
tb() { printf '%s {\n    content: "%s";\n    str: "%s";\n}\n' "$1" "$2" "$2"; }
THEME_STR="window { y-offset: ${Y_OFFSET}px; }
listview { columns: 3; lines: 1; layout: vertical; }"
if (( HAS_PLAYER )); then
    if [[ -n "$COVER" ]]; then
        THEME_STR+=$'\n'"window { width: ${WIDTH_WITH_COVER}px; }"
        THEME_STR+=$'\n'"icon-cover {"$'\n'"    filename: \"$COVER\";"$'\n'"}"
    else
        THEME_STR+=$'\n'"window { width: ${WIDTH_WITH_PLAYER}px; }"$'\n'"icon-cover { enabled: false; }"
    fi
else
    THEME_STR+=$'\n'"window { width: ${WIDTH_NO_PLAYER}px; }"$'\n'"rightbox { enabled: false; }"
fi
THEME_STR+=$'\n'$(tb textbox-datetime "$DATETIME")
THEME_STR+=$'\n'$(tb textbox-bat      "$BAT_ROW")
THEME_STR+=$'\n'$(tb textbox-ram      "$(row "󰍛" "$RAM" "$RAM_COLOR")")
THEME_STR+=$'\n'$(tb textbox-cpu      "$(row "󰻠" "$CPU" "$CPU_COLOR")")
(( HAS_PLAYER )) && THEME_STR+=$'\n'$(tb textbox-title    "$P_TITLE")
(( HAS_PLAYER )) && THEME_STR+=$'\n'$(tb textbox-artist   "$P_ARTIST")
(( HAS_PLAYER )) && THEME_STR+=$'\n'$(tb textbox-progress "$P_PROGRESS")

# The three entries are the player buttons (previous / play-pause / next)
SEL=$(printf '%s\n' "󰒮" "$PP_ICON" "󰒭" \
  | rofi -dmenu -no-custom -p "" -format i -selected-row 1 \
         -config "$RASI_FILE" -theme-str "$THEME_STR")

(( HAS_PLAYER )) || exit 0
case "$SEL" in
    0) playerctl -p "$PLAYER" previous ;;
    1) playerctl -p "$PLAYER" play-pause ;;
    2) playerctl -p "$PLAYER" next ;;
esac