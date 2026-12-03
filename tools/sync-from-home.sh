#!/usr/bin/env bash
# For the repo owner: copy your CURRENT config from ~ back into this repo (so you can commit it).
#   tools/sync-from-home.sh            update files that already exist in the repo
#   tools/sync-from-home.sh --add-new  also copy NEW files you created in the tracked folders
# Your home path is turned back into the __HOME__ placeholder, the theme-switcher state files are skipped.
set -u
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ADD=0; [ "${1:-}" = "--add-new" ] && ADD=1
HOME_ESC=$(printf '%s' "$HOME" | sed 's/[#&\\]/\\&/g')

# files that exist only on your machine
skip() {
    case "$1" in
        */waybar/style.css|*/swaync/style.css|*/rofi/shared/shape.rasi|*/hypr/theme.lua|*/hypr/hyprlock-shape.conf|*/hypr/local.lua|*/hypr/blur.lua|*/waybar/dock-style.css|*/waybar/dock.jsonc|*/waybar/unified.jsonc|*/waybar/unified-style.css|*/waybar/dock-apps.local.conf) return 0 ;;
        *.bak|*__pycache__*|*.pyc|*~) return 0 ;;
    esac
    return 1
}

sync_dir() {   # sync_dir <repo subdir> <home dir>
    local rdir="$1" hdir="$2" f rel
    # 1) update files that are in the repo
    while IFS= read -r -d '' f; do
        rel=${f#"$rdir"/}
        [ -f "$hdir/$rel" ] || { echo "  missing in home (kept in repo): $rel"; continue; }
        if grep -Iq . "$hdir/$rel" 2> /dev/null; then sed "s#$HOME_ESC#__HOME__#g" "$hdir/$rel" > /tmp/.sync.$$; else cp "$hdir/$rel" /tmp/.sync.$$; fi
        if ! cmp -s /tmp/.sync.$$ "$f"; then cp /tmp/.sync.$$ "$f"; echo "  updated: ${f#$REPO/}"; fi
    done < <(find "$rdir" -type f -print0)
    rm -f /tmp/.sync.$$
    # 2) new files
    while IFS= read -r -d '' f; do
        rel=${f#"$hdir"/}
        skip "$f" && continue
        [ -e "$rdir/$rel" ] && continue
        if [ "$ADD" -eq 1 ]; then
            mkdir -p "$(dirname "$rdir/$rel")"
            if grep -Iq . "$f" 2> /dev/null; then sed "s#$HOME_ESC#__HOME__#g" "$f" > "$rdir/$rel"; else cp "$f" "$rdir/$rel"; fi
            [ -x "$f" ] && chmod +x "$rdir/$rel"
            echo "  added:   ${rdir#$REPO/}/$rel"
        else
            echo "  NEW (not in repo): $f"
        fi
    done < <(find "$hdir" -type f -print0 2> /dev/null)
}

# only the folders this repo manages (so unrelated files in ~/.config are never touched)
for d in hypr kitty rofi swaync waybar wal; do
    [ -d "$REPO/config/$d" ] && [ -d "$HOME/.config/$d" ] && { echo "config/$d"; sync_dir "$REPO/config/$d" "$HOME/.config/$d"; }
done
echo "scripts"; sync_dir "$REPO/scripts" "$HOME/scripts"
echo; echo "Review with: git -C \"$REPO\" status && git -C \"$REPO\" diff"
