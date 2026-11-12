# Dotfiles: Hyprland + Waybar + SwayNC + Rofi (cube / capsule)

A complete Wayland desktop for Arch Linux, driven by your wallpaper colors (pywal), with **two looks that switch with one key**:

| | **Cube** | **Capsule** |
|---|---|---|
| Shape | sharp, square blocks | rounded pills |
| Applies to | Waybar, SwayNC, Rofi menus, Hyprland windows, hyprlock password field | (same) |

<!-- Add screenshots here, e.g. ![desktop](screenshots/desktop.png) -->

## What is inside

| Part | What it does |
|---|---|
| **Hyprland** (Lua config) | tiling compositor, keybindings, animations, window rules |
| **Waybar** | top bar: workspaces, prayer times, clock, battery (charging icon), volume, network, notifications |
| **SwayNC** | notification center with volume/brightness sliders, toggles, music card, *Clear All* |
| **Rofi** | app launcher, power menu, Wi-Fi / Bluetooth / audio menus, wallpaper picker (supports GIFs), status popup (clock, battery, CPU, RAM and a music player with cover art) |
| **hyprlock** | lock screen that uses your current wallpaper |
| **kitty** | terminal that recolors itself live when the wallpaper changes |
| **pywal** | creates the color scheme from the wallpaper for everything above |

## Install

```bash
git clone https://github.com/<your-user>/dotfiles ~/dotfiles
cd ~/dotfiles
./install.sh
```

The installer:

1. installs every missing package (official repos first, AUR through `yay`/`paru`; it can install `yay` for you),
2. copies the configs to `~/.config` and `~/scripts`. The placeholder `__HOME__` becomes **your** home directory, so your user name does not matter,
3. **backs up** every file it replaces to `~/.dotfiles-backup/`,
4. creates the theme links, a first set of colors (from `~/walls`, or a generated gradient) and the lock-screen image,
5. optionally asks for your location (prayer times) and offers to enable the Wi-Fi / Bluetooth services.

Useful options (`./install.sh --help` lists all of them):

| Option | Meaning |
|---|---|
| `-y` | no questions |
| `--theme capsule` | start with the capsule look (default: cube) |
| `--no-packages` | only copy the configs |
| `--dry-run` | show what would happen, change nothing |
| `--no-prayer` | remove the prayer-times widget |
| `--lat X --lon Y --method N` | location for the prayer times |
| `--with-optional` | also install optional packages (python-pywalfox) |
| `--restore` / `--restore-first` | undo the last install / go back to your files from before the first install |

Not on Arch? Run `./install.sh --no-packages` and install the packages from [`packages/arch.txt`](packages/arch.txt) with your package manager.

After installing, **log out and start Hyprland** (login manager, or `Hyprland` from a TTY).

## Updating

```bash
cd ~/dotfiles && git pull && ./install.sh
```

Files that did not change are skipped. Your own machine-specific settings are never overwritten (see below).

## Keybindings

`SUPER` is the Windows key.

| Key | Action |
|---|---|
| `SUPER + Q` | terminal (kitty) |
| `SUPER + SPACE` | app launcher (press again to close) |
| `SUPER + E` | file manager (Dolphin) |
| `SUPER + C` | close window |
| `SUPER + V` | toggle floating |
| `SUPER + P` | pseudo-tile |
| `SUPER + L` | lock screen |
| `SUPER + TAB` | status popup (clock, battery, CPU, RAM, music) |
| `SUPER + A` | notification center |
| `SUPER + W` | wallpaper picker |
| `SUPER + SHIFT + W` | **switch theme: cube / capsule** |
| `SUPER + M` | power menu |
| `SUPER + SHIFT + S` | screenshot of a region |
| `SUPER + S` | scratchpad workspace |
| `SUPER + 1…0` / `+ SHIFT` | go to / move window to workspace |
| `SUPER + arrows` / `+ SHIFT` | focus / move window |
| `SUPER + ALT + arrows` | resize window |
| `SUPER + mouse` | left button: move, right button: resize |
| volume / brightness / media keys | work as expected, with on-screen notifications |

## Customising

* **Monitors and per-device settings:** `~/.config/hypr/local.lua` (created by the installer, never overwritten, ignored by git). Samples are in `config/hypr/local.lua.example`. Run `hyprctl monitors` for your output names.
* **Wallpapers:** put images (also GIFs) in `~/walls`, sub-folders are fine, then press `SUPER + W`.
* **Prayer times location:** `~/.config/prayer-times.conf` (`latitude=`, `longitude=`, `method=`), or re-run the installer with `--lat/--lon/--method`.
* **Sizes:** the SwayNC panel scales with one number (`font-size` in `config/swaync/style-*.css`), the Rofi popups have a `width` at the top of each `.rasi`.
* **Keybindings:** `config/hypr/hyprland.lua`.

## Troubleshooting

| Problem | Fix |
|---|---|
| Bar or notification panel has no colors | colors come from pywal: run `wal -i /path/to/image -n`, or press `SUPER + W` and pick a wallpaper |
| Icons show as empty squares | install a Nerd Font (`ttf-jetbrains-mono-nerd`) |
| Wi-Fi/Bluetooth menus do nothing | `sudo systemctl enable --now NetworkManager bluetooth` |
| Wallpaper does not come back after login | check that `awww` is installed and `~/scripts/restore-wallpaper.sh` is executable |
| Hyprland shows a config error bar | `hyprctl configerrors`; the config needs a Hyprland version with Lua support (0.55+) |
| Want your old files back | `./install.sh --restore-first` |

## For the repository owner: keeping the repo in sync

The repo uses `__HOME__` where a home path is needed. To copy your current files back into the repo:

```bash
tools/sync-from-home.sh            # update files that are already tracked
tools/sync-from-home.sh --add-new  # also add new files from the tracked folders
git status && git diff             # review, then commit and push
```

Files that only exist on your machine (theme-switcher links, `local.lua`) are skipped and listed in `.gitignore`.

## Credits

* Rofi launcher/power-menu styles are based on [adi1090x/rofi](https://github.com/adi1090x/rofi).
* `config/rofi/launchers/rofi-bluetooth.sh` is based on [nickclyde/rofi-bluetooth](https://github.com/nickclyde/rofi-bluetooth).
* Colors by [pywal](https://github.com/dylanaraps/pywal), wallpapers by [awww](https://codeberg.org/LGFae/awww).

> Add a `LICENSE` file before publishing (GitHub: *Add file → Create new file → name it `LICENSE`* and pick a template, e.g. MIT).
