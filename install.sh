#!/usr/bin/env bash
# =============================================================================
#  Dotfiles installer (Hyprland + Waybar + SwayNC + Rofi + Kitty, cube/capsule themes)
#
#    ./install.sh                 interactive install (asks before doing anything big)
#    ./install.sh -y              no questions (installs packages too)
#    ./install.sh --theme capsule start with the capsule theme (default: cube)
#    ./install.sh --no-packages   only copy the configs
#    ./install.sh --dry-run       show what would happen, change nothing
#    ./install.sh --restore       undo the last install (files come back from the backup)
#    ./install.sh --help          all options
#
#  What it does: installs missing packages, copies the configs to your home directory
#  (the placeholder __HOME__ is replaced by YOUR home path, so your user name does not matter),
#  backs up everything it overwrites, creates the theme links and the first wallpaper colors.
#  Safe to run again after `git pull`.
# =============================================================================
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP_ROOT="$HOME/.dotfiles-backup"
STATE_FILE="$HOME/.config/dotfiles-install.conf"

# ------------------------------------------------------------------ output helpers
if [ -t 1 ]; then B=$'\e[1m'; G=$'\e[32m'; Y=$'\e[33m'; R=$'\e[31m'; C=$'\e[36m'; N=$'\e[0m'; else B=; G=; Y=; R=; C=; N=; fi
step() { printf '\n%s==>%s %s%s%s\n' "$C" "$N" "$B" "$*" "$N"; }
ok()   { printf '  %s✓%s %s\n' "$G" "$N" "$*"; }
info() { printf '    %s\n' "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; }
die()  { printf '%s✗ %s%s\n' "$R" "$*" "$N" >&2; exit 1; }

# ------------------------------------------------------------------ options
YES=0; DRY=0; DO_PKG=1; PKG_ONLY=0; OPTIONAL=0; RESTORE=""
THEME=""; PRAYER=""; LAT=""; LON=""; METHOD=""; REBOOT="ask"

usage() { sed -n '2,17p' "$0" | sed 's/^# \{0,2\}//'; cat <<'EOF'

Options:
  -y, --yes            answer yes to everything (non-interactive)
      --theme NAME     cube | capsule (default cube, or the one you used last time)
      --no-packages    do not install packages
      --packages-only  only install packages
      --with-optional  also install the optional packages (python-pywalfox)
      --no-prayer      remove the prayer-times widget from Waybar
      --prayer         keep/restore the prayer-times widget (default)
      --lat X --lon Y  location for the prayer times
      --method N       prayer calculation method (11 Kemenag, 2 ISNA, 3 MWL, 4 Umm al-Qura, 5 Egypt)
      --reboot         reboot automatically when everything is done (default: ask)
      --no-reboot      never ask to reboot
      --dry-run        only show what would be done
      --restore        undo the LAST install (put back the files it replaced)
      --restore-first  go back to how your files were before the FIRST install
  -h, --help           this text
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        -y|--yes) YES=1 ;;
        --theme) THEME="${2:-}"; shift ;;
        --no-packages) DO_PKG=0 ;;
        --packages-only) PKG_ONLY=1 ;;
        --with-optional) OPTIONAL=1 ;;
        --no-prayer) PRAYER=0 ;;
        --prayer) PRAYER=1 ;;
        --lat) LAT="${2:-}"; shift ;;
        --lon) LON="${2:-}"; shift ;;
        --method) METHOD="${2:-}"; shift ;;
        --dry-run) DRY=1 ;;
        --reboot) REBOOT=yes ;;
        --no-reboot) REBOOT=no ;;
        --restore) RESTORE=latest ;;
        --restore-first) RESTORE=first ;;
        -h|--help) usage; exit 0 ;;
        *) die "Unknown option: $1 (try --help)" ;;
    esac
    shift
done

[ "$(id -u)" -ne 0 ] || die "Do not run this as root: it installs into YOUR home directory (it asks for sudo only when needed)."
[ -d "$REPO/config" ] || die "Run this from the cloned repository (the 'config' folder is missing next to install.sh)."

ask() {   # ask "question" [default y|n]  -> 0 = yes
    local q="$1" def="${2:-y}" ans
    [ "$YES" -eq 1 ] && return 0
    if [ ! -t 0 ]; then [ "$def" = y ]; return; fi
    if [ "$def" = y ]; then read -r -p "  $q [Y/n] " ans; [[ -z "$ans" || "$ans" =~ ^[yY] ]]
    else                    read -r -p "  $q [y/N] " ans; [[ "$ans" =~ ^[yY] ]]; fi
}
run() { if [ "$DRY" -eq 1 ]; then info "(dry-run) $*"; else "$@"; fi; }

# ------------------------------------------------------------------ restore
if [ -n "$RESTORE" ]; then
    L="$BACKUP_ROOT/install-$([ "$RESTORE" = first ] && echo first || echo latest)"
    [ -f "$L/manifest" ] || die "No backup found in $BACKUP_ROOT"
    step "Restoring from $(readlink -f "$L")"
    while IFS='|' read -r state dest; do
        if [ "$state" = "E" ]; then
            if [ "$DRY" -eq 1 ]; then info "(dry-run) restore $dest"; else rm -f "$dest"; cp -a "$L/files$dest" "$dest" && ok "restored ${dest/#$HOME/~}"; fi
        else
            if [ "$DRY" -eq 1 ]; then info "(dry-run) remove $dest"; else rm -f "$dest" && ok "removed (was new) ${dest/#$HOME/~}"; fi
        fi
    done < "$L/manifest"
    exit 0
fi

# ------------------------------------------------------------------ saved choices
[ -f "$STATE_FILE" ] && . "$STATE_FILE" 2>/dev/null   # may define SAVED_THEME / SAVED_PRAYER
[ -z "$THEME" ]  && THEME="${SAVED_THEME:-cube}"
[ -z "$PRAYER" ] && PRAYER="${SAVED_PRAYER:-1}"
case "$THEME" in cube|capsule) ;; *) die "--theme must be 'cube' or 'capsule'" ;; esac

printf '%sDotfiles installer%s  (repo: %s, target: %s)\n' "$B" "$N" "$REPO" "$HOME"
[ "$DRY" -eq 1 ] && warn "DRY RUN: nothing will be changed."

# ------------------------------------------------------------------ packages
install_packages() {
    step "Packages"
    if ! command -v pacman > /dev/null; then
        warn "This is not an Arch-based system (no pacman). Install these yourself with your package manager:"
        sed 's/#.*//' "$REPO/packages/arch.txt" | awk 'NF{print "      " $1}' | tr -d '?'
        info "(package names may differ on your distribution)"
        return
    fi
    command -v sudo > /dev/null || die "sudo is needed to install packages (or run with --no-packages)."

    local want=() name p
    while read -r p; do
        [ -z "$p" ] && continue
        name=${p#\?}
        if [[ "$p" == \?* && "$OPTIONAL" -ne 1 ]]; then
            [ -z "$(pacman -T "$name" 2> /dev/null)" ] && continue      # already installed
            [ "$YES" -eq 1 ] && continue                                 # -y: optional ones only with --with-optional
            ask "Install optional package '$name'?" n || continue
        fi
        want+=("$name")
    done < <(sed 's/#.*//' "$REPO/packages/arch.txt" | awk 'NF{print $1}')

    local missing=() repo=() aur=()
    for name in "${want[@]}"; do
        [ -z "$(pacman -T "$name" 2> /dev/null)" ] || missing+=("$name")
    done
    if [ "${#missing[@]}" -eq 0 ]; then ok "all packages are already installed"; return; fi
    for name in "${missing[@]}"; do
        if pacman -Si "$name" > /dev/null 2>&1; then repo+=("$name"); else aur+=("$name"); fi
    done

    info "Missing: ${#missing[@]} package(s)"
    [ "${#repo[@]}" -gt 0 ] && info "  official repositories: ${repo[*]}"
    [ "${#aur[@]}" -gt 0 ]  && info "  AUR:                   ${aur[*]}"
    ask "Install them now? (this also runs a full system update: pacman -Syu)" y || { warn "skipped packages"; return; }

    local yesflag=(); [ "$YES" -eq 1 ] && yesflag=(--noconfirm)
    FAILED=()
    if [ "${#repo[@]}" -gt 0 ]; then
        if [ "$DRY" -eq 1 ]; then info "(dry-run) sudo pacman -Syu --needed ${repo[*]}"
        else sudo pacman -Syu --needed "${yesflag[@]}" "${repo[@]}" || { warn "some official packages failed"; FAILED+=("${repo[@]}"); }; fi
    fi
    if [ "${#aur[@]}" -gt 0 ]; then
        local helper=""
        command -v yay  > /dev/null && helper=yay
        [ -z "$helper" ] && command -v paru > /dev/null && helper=paru
        if [ -z "$helper" ]; then
            warn "No AUR helper (yay/paru) found. It is needed for: ${aur[*]}"
            if ask "Install 'yay' from the AUR now?" y; then
                if [ "$DRY" -eq 1 ]; then info "(dry-run) build yay-bin"; helper=yay
                else
                    sudo pacman -S --needed "${yesflag[@]}" base-devel git \
                      && tmp=$(mktemp -d) && git clone https://aur.archlinux.org/yay-bin.git "$tmp/yay-bin" \
                      && (cd "$tmp/yay-bin" && makepkg -si "${yesflag[@]}") && helper=yay
                    [ -n "$helper" ] || warn "could not install yay"
                fi
            fi
        fi
        if [ -n "$helper" ]; then
            for name in "${aur[@]}"; do
                if [ "$DRY" -eq 1 ]; then info "(dry-run) $helper -S --needed $name"
                else $helper -S --needed "${yesflag[@]}" "$name" || FAILED+=("$name"); fi
            done
        else
            FAILED+=("${aur[@]}")
        fi
    fi
    if [ "${#FAILED[@]}" -gt 0 ]; then
        warn "These packages were NOT installed: ${FAILED[*]}"
        info "Install them manually, then run ./install.sh again."
    else
        ok "packages installed"
    fi
}

if [ "$DO_PKG" -eq 1 ]; then install_packages; else info "(skipping packages)"; fi
[ "$PKG_ONLY" -eq 1 ] && { printf '\nDone (packages only).\n'; exit 0; }

# ------------------------------------------------------------------ copy configs
BACKUP=""; MANIFEST=""
BACKUP_READY=0

prepare_backup() {
    [ "$BACKUP_READY" -eq 1 ] && return
    [ "$DRY" -eq 1 ] && { BACKUP_READY=1; return; }
    mkdir -p "$BACKUP_ROOT"
    BACKUP=$(mktemp -d "$BACKUP_ROOT/install-$STAMP-XXXX")      # unique, even if you run the installer twice in a second
    MANIFEST="$BACKUP/manifest"
    mkdir -p "$BACKUP/files"; : > "$MANIFEST"; ln -sfn "$BACKUP" "$BACKUP_ROOT/install-latest"
    [ -e "$BACKUP_ROOT/install-first" ] || ln -sfn "$BACKUP" "$BACKUP_ROOT/install-first"   # remembers your ORIGINAL files
    BACKUP_READY=1
}
backup_existing() {   # backup_existing <dest>   (before it is changed)
    local dest="$1"
    prepare_backup
    [ "$DRY" -eq 1 ] && return
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        mkdir -p "$BACKUP/files$(dirname "$dest")"; cp -a "$dest" "$BACKUP/files$dest"; echo "E|$dest" >> "$MANIFEST"
    else
        echo "N|$dest" >> "$MANIFEST"
    fi
}

HOME_ESC=$(printf '%s' "$HOME" | sed 's/[#&\\]/\\&/g')
render() {   # render <src> <out>  : replace __HOME__ in text files, copy binaries as they are
    if grep -Iq . "$1" 2> /dev/null || [ ! -s "$1" ]; then sed "s#__HOME__#$HOME_ESC#g" "$1" > "$2"; else cp "$1" "$2"; fi
}

copy_tree() {   # copy_tree <repo subdir> <destination dir>
    local srcdir="$1" destdir="$2" f rel dest tmp mode n_new=0 n_upd=0 n_same=0
    tmp=$(mktemp)
    while IFS= read -r -d '' f; do
        rel=${f#"$srcdir"/}
        dest="$destdir/$rel"
        render "$f" "$tmp"
        if [ -f "$dest" ] && cmp -s "$tmp" "$dest"; then n_same=$((n_same+1)); continue; fi
        case "$rel" in *.sh|*.py) mode=755 ;; *) mode=644 ;; esac
        [ -x "$f" ] && mode=755
        if [ -e "$dest" ]; then n_upd=$((n_upd+1)); else n_new=$((n_new+1)); fi
        backup_existing "$dest"
        if [ "$DRY" -eq 1 ]; then info "(dry-run) ${dest/#$HOME/~}"; else install -D -m "$mode" "$tmp" "$dest"; fi
    done < <(find "$srcdir" -type f ! -name '.gitkeep' -print0)
    rm -f "$tmp"
    ok "$(basename "$srcdir") → ${destdir/#$HOME/~}: $n_new new, $n_upd updated, $n_same unchanged"
}

step "Installing configs"
copy_tree "$REPO/config"  "$HOME/.config"
copy_tree "$REPO/scripts" "$HOME/scripts"
[ "$DRY" -eq 1 ] || chmod +x "$HOME"/scripts/*.sh "$HOME"/scripts/*.py "$HOME"/.config/rofi/launchers/*.sh 2> /dev/null

# wallpapers shipped with the repo (never overwrite yours)
shopt -s nullglob
shipped=("$REPO"/walls/*.{png,jpg,jpeg,webp,gif})
shopt -u nullglob
if [ "${#shipped[@]}" -gt 0 ]; then
    run mkdir -p "$HOME/walls"
    for w in "${shipped[@]}"; do
        [ -e "$HOME/walls/$(basename "$w")" ] || run cp "$w" "$HOME/walls/"
    done
    ok "wallpapers copied to ~/walls (existing files kept)"
fi

# machine-specific Hyprland settings: created once, never overwritten
LOCAL="$HOME/.config/hypr/local.lua"
if [ ! -e "$LOCAL" ]; then
    if [ "$DRY" -eq 1 ]; then info "(dry-run) create ${LOCAL/#$HOME/~}"
    else
        cat > "$LOCAL" <<'EOF'
-- Machine-specific Hyprland settings (monitors, per-device options). This file is yours:
-- the installer never overwrites it and git ignores it. Samples: ~/.config/hypr/local.lua.example
EOF
        ok "created ~/.config/hypr/local.lua (put your monitor layout there)"
    fi
fi

# ------------------------------------------------------------------ theme links
step "Theme: $THEME"
case "$THEME" in cube) WB=theme2.css ;; capsule) WB=theme1.css ;; esac
link() {   # link <target> <linkpath>
    if [ -L "$2" ] && [ "$(readlink "$2")" = "$1" ]; then return; fi
    backup_existing "$2"
    run ln -sfn "$1" "$2"
}
link "$HOME/.config/waybar/$WB"                      "$HOME/.config/waybar/style.css"
link "$HOME/.config/waybar/dock-$THEME.css"          "$HOME/.config/waybar/dock-style.css"
link "$HOME/.config/swaync/style-$THEME.css"         "$HOME/.config/swaync/style.css"
link "$HOME/.config/rofi/shared/shape-$THEME.rasi"   "$HOME/.config/rofi/shared/shape.rasi"
link "$HOME/.config/hypr/theme-$THEME.lua"           "$HOME/.config/hypr/theme.lua"
link "$HOME/.config/hypr/hyprlock-shape-$THEME.conf" "$HOME/.config/hypr/hyprlock-shape.conf"
ok "Waybar (bar + dock), SwayNC, Rofi, Hyprland and hyprlock use the $THEME theme (switch later with SUPER + SHIFT + W)"

# ------------------------------------------------------------------ prayer-times widget
step "Prayer-times widget"
WCONF="$HOME/.config/waybar/config.jsonc"
if [ "$PRAYER" -eq 0 ]; then
    if [ "$DRY" -eq 1 ]; then info "(dry-run) remove the widget from Waybar"
    else sed -z -i 's/,\n[[:space:]]*"custom\/prayer"//' "$WCONF" && ok "removed from Waybar (use --prayer to bring it back)"; fi
else
    PCONF="$HOME/.config/prayer-times.conf"
    if [ -z "$LAT$LON$METHOD" ] && [ ! -e "$PCONF" ] && [ "$YES" -ne 1 ] && [ -t 0 ]; then
        info "Prayer times come from aladhan.com. Default location: Jakarta (-6.1683, 106.7588), method 11 (Kemenag)."
        if ask "Set another location?" n; then
            read -r -p "    latitude  (e.g. 3.139):    " LAT
            read -r -p "    longitude (e.g. 101.6869): " LON
            read -r -p "    method    [11]:            " METHOD
        fi
    fi
    if [ -n "$LAT$LON$METHOD" ]; then
        num='^-?[0-9]+(\.[0-9]+)?$'
        if [[ "$LAT" =~ $num && "$LON" =~ $num ]]; then
            [[ "$METHOD" =~ ^[0-9]+$ ]] || METHOD=11
            if [ "$DRY" -eq 1 ]; then info "(dry-run) write $PCONF"
            else printf 'latitude=%s\nlongitude=%s\nmethod=%s\n' "$LAT" "$LON" "$METHOD" > "$PCONF"; ok "location saved to ~/.config/prayer-times.conf"; fi
        else
            warn "latitude/longitude not valid numbers, keeping the default location"
        fi
    else
        ok "using the default location (Jakarta). Change it any time: ~/.config/prayer-times.conf"
    fi
fi

# ------------------------------------------------------------------ wallpaper + colors
# Goal: after the reboot there is already a wallpaper and a complete set of colors,
# so Waybar, SwayNC, Rofi and kitty work immediately and nobody has to pick a wallpaper first.
step "Wallpaper and colors"
WAL_CACHE="$HOME/.cache/wal"
CUR_FILE="$HOME/.cache/current-wallpaper"
WAL_NEEDED=(colors colors-waybar.css colors-rofi-dark.rasi colors-kitty.conf)
colors_ready() { local f; for f in "${WAL_NEEDED[@]}"; do [ -s "$WAL_CACHE/$f" ] || return 1; done; }

CUR=""; [ -s "$CUR_FILE" ] && CUR=$(head -n1 "$CUR_FILE")
if [ "$DRY" -eq 1 ]; then
    info "(dry-run) would set the default wallpaper and generate the colors"
elif colors_ready && [ -n "$CUR" ] && [ -f "$CUR" ]; then
    ok "wallpaper and colors already set up (kept: $(basename "$CUR"))"
else
    # 1) which image: the default one that ships with this repo, else any image in ~/walls, else a generated one
    IM=""; command -v magick > /dev/null && IM=magick; [ -z "$IM" ] && command -v convert > /dev/null && IM=convert
    IMG="$HOME/walls/default.jpg"
    if [ ! -f "$IMG" ]; then
        IMG=$(find "$HOME/walls" -maxdepth 2 -type f \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.webp' \) 2> /dev/null | sort | head -n1)
    fi
    if [ -z "$IMG" ] && [ -n "$IM" ]; then
        mkdir -p "$HOME/walls"; IMG="$HOME/walls/default.png"
        $IM -size 1920x1080 gradient:'#0f1420-#3b2a5a' "$IMG" 2> /dev/null || IMG=""
    fi

    # 2) colors from the DOMINANT colors of that image (colorgen.py: python + Pillow), dark mode to start with.
    #    colors-apply.sh falls back to pywal if that fails. Its messages are kept, not hidden.
    if [ -n "$IMG" ]; then
        WALLOG=$(mktemp)
        if "$HOME/scripts/colors-apply.sh" --mode dark --image "$IMG" --no-reload > "$WALLOG" 2>&1 && colors_ready; then
            ok "colors generated from $(basename "$IMG") (dark mode; SUPER + SHIFT + C switches dark/light)"
        else
            warn "could not create the colors from the wallpaper. Its last messages:"
            tail -n 5 "$WALLOG" | sed 's/^/        /'
        fi
        rm -f "$WALLOG"
    fi

    # 3) safety net: whatever happened above, make sure the colors exist (pre-generated default palette)
    if ! colors_ready; then
        for f in "$REPO"/defaults/wal-cache/*; do
            [ -f "$f" ] || continue
            [ -s "$WAL_CACHE/$(basename "$f")" ] || install -D -m 644 "$f" "$WAL_CACHE/$(basename "$f")"
        done
        if colors_ready; then
            ok "using the built-in default colors (everything works; press SUPER + W and pick a wallpaper to get colors from it)"
        else
            warn "could not create any colors; Waybar and Rofi will not start correctly"
        fi
    fi

    # 4) remember the wallpaper (restore-wallpaper.sh applies it at every login) and make the lock-screen image
    if [ -n "$IMG" ]; then
        printf '%s\n' "$IMG" > "$CUR_FILE"
        mkdir -p "$HOME/.cache/hyprlock"
        if [ -n "$IM" ]; then $IM "${IMG}[0]" -auto-orient -resize "1920x1080^" "$HOME/.cache/hyprlock/wallpaper.png" 2> /dev/null
        else cp "$IMG" "$HOME/.cache/hyprlock/wallpaper.png"; fi
        # already inside a Hyprland session with the daemon running? show it right away
        pgrep -x awww-daemon > /dev/null && awww img "$IMG" -t none > /dev/null 2>&1
        ok "wallpaper set: $(basename "$IMG") (applied automatically at every login)"
    else
        warn "no wallpaper image available: put one in ~/walls and press SUPER + W after logging in"
    fi
fi

# ------------------------------------------------------------------ services
step "Services"
need=()
for svc in NetworkManager bluetooth; do
    if systemctl list-unit-files "$svc.service" 2> /dev/null | grep -q "$svc.service" && ! systemctl is-enabled --quiet "$svc.service" 2> /dev/null; then
        need+=("$svc")
    fi
done
if [ "${#need[@]}" -eq 0 ]; then
    ok "nothing to enable"
else
    info "Not enabled yet: ${need[*]} (needed by the Wi-Fi and Bluetooth menus)"
    info "Note: if you use another network manager (iwd, systemd-networkd), say no to NetworkManager."
    for svc in "${need[@]}"; do
        if ask "Enable and start $svc now?" n; then run sudo systemctl enable --now "$svc.service" && ok "$svc enabled"; fi
    done
fi

# ------------------------------------------------------------------ remember choices
if [ "$DRY" -ne 1 ]; then
    printf 'SAVED_THEME=%s\nSAVED_PRAYER=%s\n' "$THEME" "$PRAYER" > "$STATE_FILE"
fi

# ------------------------------------------------------------------ reload running programs
if [ "$DRY" -ne 1 ]; then
    "$HOME/scripts/panels.sh" refresh
    command -v swaync-client > /dev/null && pgrep -x swaync > /dev/null && { swaync-client -R > /dev/null 2>&1; swaync-client -rs > /dev/null 2>&1; }
    pgrep -x kitty > /dev/null && pkill -USR1 -x kitty
fi

# ------------------------------------------------------------------ final check
step "Final check"
missing_cmds=()
for c in Hyprland hyprctl hyprlock waybar swaync swaync-client rofi kitty awww awww-daemon python3 playerctl brightnessctl; do
    command -v "$c" > /dev/null || missing_cmds+=("$c")
done
if [ "${#missing_cmds[@]}" -eq 0 ]; then ok "all programs are installed"
else warn "not found: ${missing_cmds[*]}  (those parts will not work until the packages are installed)"; fi
python3 -c "import PIL" 2> /dev/null || warn "python-pillow is missing: colors cannot be made from your wallpapers (install it, then press SUPER + W once)"
if [ "$DRY" -ne 1 ]; then
    colors_ready && ok "colors are ready" || warn "colors are missing"
    [ -f "$HOME/.config/hypr/hyprland.lua" ] && ok "Hyprland config is in place" || warn "~/.config/hypr/hyprland.lua is missing"
fi

# ------------------------------------------------------------------ done
printf '\n%s%sAll done! Everything is installed and configured.%s\n' "$G" "$B" "$N"
[ "$DRY" -ne 1 ] && [ -n "$MANIFEST" ] && [ -f "$MANIFEST" ] && info "Backup of replaced files: ${BACKUP/#$HOME/~}   (undo: ./install.sh --restore, original state: --restore-first)"
cat <<EOF

After the reboot:
  * log in and choose "Hyprland" (login manager), or type \`Hyprland\` on the TTY
  * your wallpaper and colors are already set; add your own images to ~/walls and press SUPER + W to change the wallpaper
  * SUPER + SHIFT + W switches between the cube and capsule looks
  * SUPER + SHIFT + D switches the bar and the dock on / off (each on its own), SUPER + SHIFT + B the blur
  * SUPER + ALT + A / R / F: add, remove or pin-the-focused-window apps in the dock (your list: ~/.config/waybar/dock-apps.local.conf)
  * SUPER + ALT + L: one connected bar (dock in the middle) <-> separate bar + dock, SUPER + ALT + P moves it (top / right / bottom / left)
  * monitor layout: ~/.config/hypr/local.lua (samples in local.lua.example)
  Keybindings and customisation: see README.md
EOF

[ "$DRY" -eq 1 ] && exit 0
[ "$REBOOT" = no ] && exit 0
do_reboot=0
if [ "$REBOOT" = yes ]; then
    do_reboot=1
elif [ "$YES" -ne 1 ] && [ -t 0 ]; then
    printf '\n'
    ask "Everything is set up. Reboot now?" n && do_reboot=1
fi
if [ "$do_reboot" -eq 1 ]; then
    info "Rebooting in ${REBOOT_DELAY:-5} seconds (press Ctrl+C to cancel)..."
    sleep "${REBOOT_DELAY:-5}"
    systemctl reboot || sudo reboot
else
    info "Reboot whenever you are ready (\`reboot\`) to start your new desktop."
fi
