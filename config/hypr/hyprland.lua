------------------
---- MONITORS ----
------------------
-- Generic rule: every monitor at its preferred mode, placed automatically.
hl.monitor({ output = "", mode = "preferred", position = "auto", scale = "auto" })

-- Machine-specific settings (monitor layout, mouse sensitivity, ...) go in ~/.config/hypr/local.lua.
-- The installer creates it for you (it is never overwritten, and it is not part of the repo).
-- See config/hypr/local.lua.example for samples.
local _, local_err = pcall(dofile, "__HOME__/.config/hypr/local.lua")


---------------------
---- MY PROGRAMS ----
---------------------
local terminal    = "kitty"
local fileManager = "dolphin"
local mainMod     = "SUPER"


-------------------
---- AUTOSTART ----
-------------------
hl.on("hyprland.start", function ()
    -- Wayland/D-Bus environment for portals and apps (e.g. RustDesk). This one command also updates the
    -- systemd user environment, so the separate `systemctl --user import-environment` was redundant.
    hl.exec_cmd("dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP")

    -- Wallpaper: daemon first, then re-apply the last wallpaper chosen with wall-changer.sh
    hl.exec_cmd("awww-daemon")
    hl.exec_cmd("~/scripts/restore-wallpaper.sh")

    -- Bar + dock (two separate Waybar processes; only the ones you left switched on start, see SUPER + SHIFT + D)
    -- and notifications. Nothing starts twice if you already launched them.
    hl.exec_cmd("~/scripts/panels.sh start")
    hl.exec_cmd("pgrep -x swaync > /dev/null || swaync")
end)


-------------------------------
---- ENVIRONMENT VARIABLES ----
-------------------------------
hl.env("XCURSOR_SIZE", "24")
hl.env("HYPRCURSOR_SIZE", "24")

-------------------------
---- THEME SHAPE ----
-------------------------
local ok = pcall(dofile, "__HOME__/.config/hypr/theme.lua")
if not ok then
    hl.exec_cmd("notify-send 'Hypr theme' 'theme.lua failed to load, check the symlink'")
end

-------------------------
---- BLUR (Waybar / SwayNC / Rofi) ----
-------------------------
-- ~/.config/hypr/blur.lua is written by ~/scripts/colors-apply.sh (SUPER + SHIFT + B switches it on / off).
-- A missing file simply means "blur off", so nothing is reported for that case.
local blur_ok, blur_err = pcall(dofile, "__HOME__/.config/hypr/blur.lua")
if not blur_ok and not tostring(blur_err):find("No such file", 1, true) then
    hl.exec_cmd("notify-send 'Hypr blur' 'blur.lua failed to load: run ~/scripts/blur.sh off'")
end

-- Dock auto-hide: the dock's Waybar is started when the mouse touches the bottom edge and stopped when it leaves
-- (scripts/dock.py). Starting / stopping maps / unmaps its layer, and these animations make that a slide:
-- up from the bottom edge on appearing, back down on going. The dock's layer namespace is "dock" (its Waybar "name").
-- Speed and curve are the layersIn / layersOut lines in the animation section above.
hl.layer_rule({ name = "dotfiles-dock-slide", match = { namespace = "dock" }, animation = "slide bottom" })

-------------------------
---- WINDOW RULES ----
-------------------------
-- Ignore an app's own "maximize me" request. This rule is part of Hyprland's default Lua config;
-- without it a window (e.g. kitty) can maximize itself and cover the tiled windows beside it.
hl.window_rule({
    name = "suppress-maximize-events",
    match = { class = ".*" },
    suppress_event = "maximize",
})

-- ANIMATION CURVES & SETTINGS
hl.curve("PaZz", { type = "bezier", points = { {0.05, 0.9}, {0.1, 1.05} } })

hl.animation({ leaf = "windows",     enabled = true, speed = 7,  bezier = "PaZz" })
hl.animation({ leaf = "windowsIn",   enabled = true, speed = 7,  bezier = "PaZz", style = "slide" })
hl.animation({ leaf = "windowsOut",  enabled = true, speed = 7,  bezier = "PaZz", style = "slide" })
hl.animation({ leaf = "border",      enabled = true, speed = 10, bezier = "default" })
hl.animation({ leaf = "borderangle", enabled = true, speed = 8,  bezier = "default" })
hl.animation({ leaf = "fade",        enabled = true, speed = 7,  bezier = "default" })
hl.animation({ leaf = "workspaces",  enabled = true, speed = 6,  bezier = "PaZz", style = "slide" })

hl.animation({ leaf = "layersIn",    enabled = true, speed = 7,  bezier = "PaZz", style = "slide" })
hl.animation({ leaf = "layersOut",   enabled = true, speed = 6,  bezier = "PaZz", style = "slide" })

-- GESTURES & DEVICES
hl.gesture({
    fingers = 3,
    direction = "horizontal",
    action = "workspace"
})

-- (per-device settings, e.g. hl.device({ name = "...", sensitivity = -0.5 }), belong in local.lua)


---------------------
---- KEYBINDINGS ----
---------------------

-- Apps & Utilities
hl.bind("SUPER + L", hl.dsp.exec_cmd("pidof hyprlock > /dev/null || hyprlock"))
hl.bind("SUPER + Q", hl.dsp.exec_cmd(terminal))
hl.bind("SUPER + C", hl.dsp.window.close())
hl.bind("SUPER + E", hl.dsp.exec_cmd(fileManager))
hl.bind("SUPER + V", hl.dsp.window.float({ action = "toggle" }))
hl.bind("SUPER + P", hl.dsp.window.pseudo())
hl.bind("SUPER + A", hl.dsp.exec_cmd("swaync-client -t -sw"))
hl.bind("SUPER + W", hl.dsp.exec_cmd("~/.config/rofi/launchers/wall-changer.sh"))
-- hl.bind("SUPER + F", hl.dsp.exec_cmd("~/scripts/infinite-desktop.sh"))   -- add your own script here
hl.bind("SUPER + M",  hl.dsp.exec_cmd("~/.config/rofi/launchers/powermenu.sh"))
hl.bind("SUPER + TAB",  hl.dsp.exec_cmd("~/.config/rofi/launchers/status.sh"))
hl.bind("SUPER + SPACE", hl.dsp.exec_cmd("pkill -x rofi || ~/.config/rofi/launchers/launcher.sh"))
hl.bind("SUPER + SHIFT + S", hl.dsp.exec_cmd("hyprshot -m region -o"))
hl.bind("SUPER + SHIFT + W", hl.dsp.exec_cmd("~/scripts/waybar.sh"))
hl.bind("SUPER + SHIFT + C", hl.dsp.exec_cmd("~/.config/rofi/launchers/colors.sh"))   -- colors menu: dark / light mode, blur
hl.bind("SUPER + SHIFT + D", hl.dsp.exec_cmd("~/scripts/panels.sh menu"))              -- bar / dock: switch each on or off
hl.bind("SUPER + ALT + D",   hl.dsp.exec_cmd("~/scripts/panels.sh autohide toggle"))   -- dock / bar auto-hide on / off
hl.bind("SUPER + ALT + A",   hl.dsp.exec_cmd("~/scripts/dock.py pick"))                -- dock: pin an installed app (menu)
hl.bind("SUPER + ALT + R",   hl.dsp.exec_cmd("~/scripts/dock.py unpin"))               -- dock: remove a pinned app (menu)
hl.bind("SUPER + ALT + F",   hl.dsp.exec_cmd("~/scripts/dock.py pin-active"))          -- dock: pin the focused window's app
hl.bind("SUPER + ALT + L",   hl.dsp.exec_cmd("~/scripts/panels.sh layout toggle"))     -- split (bar + dock) <-> one connected bar
hl.bind("SUPER + ALT + P",   hl.dsp.exec_cmd("~/scripts/panels.sh position next"))     -- unified bar: top -> right -> bottom -> left
hl.bind("SUPER + SHIFT + B", hl.dsp.exec_cmd("~/scripts/blur.sh toggle"))              -- blur (glass) on / off for Waybar, SwayNC, Rofi

-- Move focus (mainMod + arrow keys)
hl.bind(mainMod .. " + left",  hl.dsp.focus({ direction = "left" }))
hl.bind(mainMod .. " + right", hl.dsp.focus({ direction = "right" }))
hl.bind(mainMod .. " + up",    hl.dsp.focus({ direction = "up" }))
hl.bind(mainMod .. " + down",  hl.dsp.focus({ direction = "down" }))

-- Workspaces (1-10)
for i = 1, 10 do
    local key = i % 10 -- 10 di-map ke 0
    hl.bind(mainMod .. " + " .. key,         hl.dsp.focus({ workspace = i}))
    hl.bind(mainMod .. " + SHIFT + " .. key, hl.dsp.window.move({ workspace = i }))
end

-- Change Window Position (mainMod + SHIFT + arrow keys)
hl.bind(mainMod .. " + SHIFT + left",  hl.dsp.window.move({ direction = "l" }))
hl.bind(mainMod .. " + SHIFT + right", hl.dsp.window.move({ direction = "r" }))
hl.bind(mainMod .. " + SHIFT + up",    hl.dsp.window.move({ direction = "u" }))
hl.bind(mainMod .. " + SHIFT + down",  hl.dsp.window.move({ direction = "d" }))

-- Special workspace (scratchpad)
hl.bind(mainMod .. " + S", hl.dsp.workspace.toggle_special("magic"))

-- Scroll through existing workspaces
hl.bind(mainMod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mainMod .. " + mouse_up",   hl.dsp.focus({ workspace = "e-1" }))

-- Move/resize windows with mouse (bindm via options table)
hl.bind(mainMod .. " + mouse:272", hl.dsp.window.drag(),   { mouse = true })
hl.bind(mainMod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- Resize active (binde - repeating binds)
hl.bind(mainMod .. " + ALT + right", hl.dsp.window.resize({ x = 15,  y = 0, relative = true }), { repeating = true })
hl.bind(mainMod .. " + ALT + left",  hl.dsp.window.resize({ x = -15, y = 0, relative = true }), { repeating = true })
hl.bind(mainMod .. " + ALT + up",    hl.dsp.window.resize({ x = 0, y = -15, relative = true }), { repeating = true })
hl.bind(mainMod .. " + ALT + down",  hl.dsp.window.resize({ x = 0, y = 15,  relative = true }), { repeating = true })

-- Multimedia & Brightness (bindel = locked + repeating)
hl.bind("XF86AudioRaiseVolume", hl.dsp.exec_cmd("__HOME__/scripts/volume.sh up"), { locked = true, repeating = true })
hl.bind("XF86AudioLowerVolume", hl.dsp.exec_cmd("__HOME__/scripts/volume.sh down"), { locked = true, repeating = true })
hl.bind("XF86AudioMute",        hl.dsp.exec_cmd("__HOME__/scripts/volume.sh mute"), { locked = true })
hl.bind("XF86AudioMicMute",     hl.dsp.exec_cmd("wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle"), { locked = true })
hl.bind("XF86MonBrightnessUp",  hl.dsp.exec_cmd("__HOME__/scripts/brightness.sh up"),   { locked = true, repeating = true })
hl.bind("XF86MonBrightnessDown",hl.dsp.exec_cmd("__HOME__/scripts/brightness.sh down"), { locked = true, repeating = true })
-- Playerctl (bindl = locked only)
hl.bind("XF86AudioNext",  hl.dsp.exec_cmd("playerctl next"),       { locked = true })
hl.bind("XF86AudioPause", hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPlay",  hl.dsp.exec_cmd("playerctl play-pause"), { locked = true })
hl.bind("XF86AudioPrev",  hl.dsp.exec_cmd("playerctl previous"),   { locked = true })