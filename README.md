# Dotfiles: Hyprland + Waybar + SwayNC + Rofi (cube / capsule)

A complete Wayland desktop for Arch Linux, whose colors are taken from the **dominant colors of your wallpaper**, with **dark and light mode** and **two looks that switch with one key**:

| | **Cube** | **Capsule** |
|---|---|---|
| Shape | sharp, square blocks | rounded pills |
| Applies to | Waybar, SwayNC, Rofi menus, Hyprland windows, hyprlock password field | (same) |

<!-- Add screenshots here, e.g. ![desktop](screenshots/desktop.png) -->

## What is inside

| Part | What it does |
|---|---|
| **Hyprland** (Lua config) | tiling compositor, keybindings, animations, window rules |
| **Waybar** | top bar: workspaces, prayer times, clock, battery (charging icon), volume, network, notifications; plus a macOS-style **dock** (a second Waybar instance, see *Dock* below) |
| **SwayNC** | notification center with volume/brightness sliders, toggles, music card, *Clear All* |
| **Rofi** | app launcher, power menu, Wi-Fi / Bluetooth / audio menus, wallpaper picker (supports GIFs), status popup (clock, battery, CPU, RAM and a music player with cover art) |
| **hyprlock** | lock screen that uses your current wallpaper |
| **kitty** | terminal that recolors itself live when the wallpaper changes |
| **colorgen** | `scripts/colorgen.py` finds the dominant colors of the wallpaper and builds the dark/light color scheme for everything above (pywal is only a fallback) |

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
4. sets a **default wallpaper** (`walls/default.jpg`) and creates the complete color set from it (dominant colors, dark mode to start with; if that ever fails, a pre-generated palette is used), the theme links and the lock-screen image. After the reboot everything already has colors, nothing has to be set up by hand,
5. optionally asks for your location (prayer times) and offers to enable the Wi-Fi / Bluetooth services.

Useful options (`./install.sh --help` lists all of them):

| Option | Meaning |
|---|---|
| `-y` | no questions (does not reboot unless you add `--reboot`) |
| `--theme capsule` | start with the capsule look (default: cube) |
| `--no-packages` | only copy the configs |
| `--dry-run` | show what would happen, change nothing |
| `--no-prayer` | remove the prayer-times widget |
| `--lat X --lon Y --method N` | location for the prayer times |
| `--with-optional` | also install optional packages (pywalfox, pywal fallback) |
| `--reboot` / `--no-reboot` | reboot automatically at the end / never ask |
| `--restore` / `--restore-first` | undo the last install / go back to your files from before the first install |

Not on Arch? Run `./install.sh --no-packages` and install the packages from [`packages/arch.txt`](packages/arch.txt) with your package manager.

When everything is done the installer says so and asks **"Reboot now? [y/N]"**. Answer `y`, then after the reboot log in and choose **Hyprland** (in your login manager, or type `Hyprland` on the TTY). The default wallpaper and all colors are already there.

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
| `SUPER + SHIFT + C` | **colors menu: dark / light mode, blur** |
| `SUPER + SHIFT + B` | **blur (glass) on / off** for Waybar, the dock, SwayNC and Rofi |
| `SUPER + SHIFT + D` | **bar / dock: switch each on or off, and dock auto-hide** |
| `SUPER + ALT + D` | **auto-hide on / off** (the dock, or the whole bar in the unified layout) |
| `SUPER + ALT + L` | **layout: split (bar + dock) <-> one connected bar** |
| `SUPER + ALT + P` | **position of the connected bar: top -> right -> bottom -> left** |
| `SUPER + M` | power menu |
| `SUPER + SHIFT + S` | screenshot of a region |
| `SUPER + S` | scratchpad workspace |
| `SUPER + 1…0` / `+ SHIFT` | go to / move window to workspace |
| `SUPER + arrows` / `+ SHIFT` | focus / move window |
| `SUPER + ALT + arrows` | resize window |
| `SUPER + mouse` | left button: move, right button: resize |
| volume / brightness / media keys | work as expected, with on-screen notifications |

## Colors

Waybar, SwayNC, Rofi (menus, launcher, status popup) and kitty all use one color scheme that is built from your wallpaper:

1. `scripts/colorgen.py` shrinks the wallpaper (a GIF uses its first frame), finds the colors that cover the most area *and* are colorful (a big saturated region beats a big gray one) and takes the best one as the main color. A second, different hue, if the wallpaper has one, becomes the accent.
2. From those it builds Material-3 style tonal palettes, so text and backgrounds keep a good contrast in **dark** and in **light** mode.
3. It writes the result in every format the desktop needs (`~/.cache/wal/`: GTK css, rofi rasi, kitty, a pywal-compatible `colors.json`, ...).

| What | How |
|---|---|
| Switch dark / light | `SUPER + SHIFT + C` (menu), or `~/.config/rofi/launchers/colors.sh toggle` |
| New wallpaper -> new colors | `SUPER + W`, pick an image. The mode you chose stays |
| Rebuild by hand | `~/scripts/colors-apply.sh [--mode dark\|light\|toggle] [--image FILE]` |
| See the main colors | `python3 ~/scripts/colorgen.py --image FILE --mode dark --out /tmp/test --print` |

### Blur

`SUPER + SHIFT + B` (or the *Blur* line in the colors menu, or `~/scripts/blur.sh [on\|off\|toggle]`) turns the glass look on or off for the bar, the dock, SwayNC and Rofi. **On:** those surfaces become translucent and tinted with the wallpaper's main color, and Hyprland blurs what is behind them. **Off:** the same elements are plain solid colors again. It is remembered in `~/.cache/blur-mode`.

How strong the glass is: `BLUR_ALPHA` and `BLUR_TINT` at the top of `scripts/colorgen.py`. The blur itself (size, passes) is Hyprland's `decoration.blur`. The compositor half is `~/.config/hypr/blur.lua`, which `colors-apply.sh` writes (it is not in the repo). `tools/check-contrast.py` checks that text stays readable on the glass, even on a pure white or black wallpaper.

The color menu is meant to hold every color feature: to add one, add a line (`"label|command"`) to the `ENTRIES` list in `config/rofi/launchers/colors.sh`.

## Dock and the connected bar

Two layouts (`SUPER + ALT + L`, or the *Layout* line of the `SUPER + SHIFT + D` menu, or `~/scripts/panels.sh layout split|unified|toggle`):

* **split** (default): your top bar, and, separately, the dock.
* **unified**: ONE connected bar, like the Windows 11 taskbar. Your bar's modules sit at the two ends (workspaces and prayer times left; tray, battery, volume, network, clock and notifications right), the dock (pinned and running apps) sits in the middle, and nothing floats as a separate pill. It is generated from `config.jsonc` (so your module settings stay yours) and `dock-apps.conf` (the apps). It follows the cube / capsule theme, dark / light mode and the blur switch like everything else.

The unified bar can sit on any edge: `~/scripts/panels.sh position top|bottom|left|right|next` (`SUPER + ALT + P`). On the **left / right** it is a vertical bar and the modules switch to short formats (clock `19 / 20`, icons only for battery and volume, and the prayer times become just the mosque icon: hover it for the whole day's schedule). Its auto-hide (`SUPER + ALT + D`, off by default for the unified bar; `@unified-autohide` in `dock-apps.conf`) slides it in from whichever edge it sits on: put the mouse on that edge, anywhere along it. Size: `@unified-size`.

In the unified bar the notification button is a three-line "menu" icon (a small dot appears when there are notifications, it is dimmed in do-not-disturb); click it for the control center as before.

**Prayer tooltip** (every layout): the whole day, with each prayer marked as *passed* (dimmed, with a check), *in progress* (highlighted, with how long ago the adhan was) or *next* (with a countdown); after Isya the next one is tomorrow's Subuh. `scripts/prayer_times.py --compact` prints only the icon; the colors come from the wallpaper palette.

Switching layout stops both panels and starts the new ones; your bar on / off and dock on / off choices are kept.

## Dock

A macOS-style dock at the bottom of the screen. It is a second `waybar` process with its own config, so it can be switched on or off without touching the top bar.

| What | How |
|---|---|
| Switch the bar / the dock on or off | `SUPER + SHIFT + D` (menu: bar, dock, auto-hide, both), or `~/scripts/panels.sh toggle bar\|dock\|both`. Only the one you pick is stopped; your choice is remembered for the next login |
| Auto-hide | `SUPER + ALT + D`, the menu, or `~/scripts/panels.sh autohide on\|off\|toggle`. **On:** the dock is hidden and **slides up** when the mouse touches the bottom edge (middle of the screen), and **slides down** shortly after the mouse leaves; it floats over windows and takes no screen space. **Off:** always visible. Remembered; default is the `@autohide` line of `dock-apps.conf` |
| Pinned apps | see **Choosing the dock apps** below: `SUPER + ALT + A` / `R` / `F`, or your own file `~/.config/waybar/dock-apps.local.conf` |
| Click / middle click / right click | focus or start the app / always start a new window / close the app's windows |
| Auto-hide style | `@autohide-style slide` (default) or `instant` in `dock-apps.conf`. *slide*: a small watcher starts the dock's Waybar when the mouse touches the bottom edge and stops it when the mouse leaves; Hyprland animates that (`hl.layer_rule` for the namespace `dock` in `hyprland.lua`, speed/curve = your `layersIn` / `layersOut` lines), so it takes a moment (Waybar's start-up) to appear. The watcher prepares the icons before it starts the dock (`~/.cache/dock/out-<id>.txt`), so the dock slides in complete instead of filling in icon by icon. *instant*: it appears at once, without animation |
| Running apps that are not pinned | shown after the pinned ones; the bar under an icon means the app is running |
| Look | follows the cube / capsule theme (`dock-cube.css`, `dock-capsule.css`), dark / light mode and the blur switch |

The icons are found automatically from the apps' `.desktop` files and your icon theme (`papirus-icon-theme` is a good one). Apps without an icon get a letter tile; `glyph:X` in the config draws a Nerd Font glyph.

## Choosing the dock apps

Anyone can change the apps in the dock, without knowing window classes or icon names.

**The quick way (menus):**

| Keys | What it does |
|---|---|
| `SUPER + ALT + A` | a searchable menu of every installed app: pick one and it is pinned |
| `SUPER + ALT + R` | a menu of the pinned apps: pick one and it is removed |
| `SUPER + ALT + F` | pins the app of the window you are looking at (works even for apps without a launcher entry) |

The dock updates by itself. The same from a terminal: `~/scripts/dock.py pin firefox`, `dock.py unpin`, `dock.py list` (what the dock uses and what is hidden), `dock.py check` (finds mistakes, with line numbers).

**The file way:** copy the template and edit it:

```
cp ~/.config/waybar/dock-apps.local.example ~/.config/waybar/dock-apps.local.conf
```

`dock-apps.local.example` is a catalog of popular apps (browsers, file managers, terminals, editors, chat, music, office, graphics, system tools): remove the `#` in front of the ones you want. One app per line:

```
app firefox                          # that is all: icon, name, window class and start command are found by themselves
app firefox label="Web"              # change what you like: id=  class=  command=  icon=  label=
app zen-browser,firefox,chromium     # several names: the first one that is installed is used
app mail command="firefox --new-window https://mail.example.com" icon=internet-mail label=Mail class=firefox
```

Then `~/scripts/panels.sh refresh`. Things to know:

* **Your file is yours.** `dock-apps.local.conf` is never replaced by the installer or touched by git. `dock-apps.conf` (the defaults and the settings) is replaced on update, so do not keep your choices there. As soon as your file has an `app` line it **replaces** the default list; settings such as `@size` in it override the defaults.
* **Apps that are not installed are left out**, so one list works on every computer (`@hide-missing false` shows them anyway). The default list is one line per *kind* of app (file manager, terminal, browser, editor), each with several names; the first installed one is used.
* The names come from the `.desktop` files: the file name (`org.kde.dolphin`), the name in the menu (`Dolphin`) or a command all work. If something is wrong, `dock.py check` says which line.
* `tools/check-dockapps.py` tests all of this on a pretend computer (no rofi or Hyprland needed).

# Customising

* **Monitors and per-device settings:** `~/.config/hypr/local.lua` (created by the installer, never overwritten, ignored by git). Samples are in `config/hypr/local.lua.example`. Run `hyprctl monitors` for your output names.
* **Wallpapers:** put images (also GIFs) in `~/walls`, sub-folders are fine, then press `SUPER + W`.
* **Prayer times location:** `~/.config/prayer-times.conf` (`latitude=`, `longitude=`, `method=`), or re-run the installer with `--lat/--lon/--method`.
* **Sizes:** the SwayNC panel scales with one number (`font-size` in `config/swaync/style-*.css`), the Rofi popups have a `width` at the top of each `.rasi`.
* **Dock apps:** see *Choosing the dock apps* (menus, or your own `dock-apps.local.conf`).
* **Dock size, auto-hide default and delay, margin:** the `@size`, `@autohide`, `@autohide-delay`, `@margin` lines; put them in your `dock-apps.local.conf` so an update does not replace them (then `~/scripts/panels.sh refresh`).
* **Keybindings:** `config/hypr/hyprland.lua`.

## Troubleshooting

| Problem | Fix |
|---|---|
| Bar or notification panel has no colors | run `~/scripts/colors-apply.sh`, or press `SUPER + W` and pick a wallpaper. Needs `python-pillow` |
| Icons show as empty squares | install a Nerd Font (`ttf-jetbrains-mono-nerd`) |
| Wi-Fi/Bluetooth menus do nothing | `sudo systemctl enable --now NetworkManager bluetooth` |
| Wallpaper does not come back after login | check that `awww` is installed and `~/scripts/restore-wallpaper.sh` is executable |
| Hyprland shows a config error bar | `hyprctl configerrors`; the config needs a Hyprland version with Lua support (0.55+) |
| The dock does not appear | `~/scripts/panels.sh status`, then `~/scripts/panels.sh on dock`; run `waybar -c ~/.config/waybar/dock.jsonc -s ~/.config/waybar/dock-style.css` in a terminal to see its errors |
| Blur does nothing | `hyprctl configerrors`; check that `~/.config/hypr/blur.lua` exists (`~/scripts/blur.sh status`) |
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
* Palette idea: Material 3 tonal palettes (the same approach as Material You / matugen), implemented in `scripts/colorgen.py`. Wallpapers by [awww](https://codeberg.org/LGFae/awww).

> Add a `LICENSE` file before publishing (GitHub: *Add file → Create new file → name it `LICENSE`* and pick a template, e.g. MIT).
