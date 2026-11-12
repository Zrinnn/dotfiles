-- Hyprland window shape: CUBE (sharp corners, tight spacing)
-- Selected automatically by ~/scripts/waybar.sh (symlink: ~/.config/hypr/theme.lua)
-- Tweak the numbers below if you want slightly different corners/gaps.

hl.config({
    general = {
        border_size = 1,
        gaps_in     = 3,
        gaps_out    = 6,
    },
    decoration = {
        rounding       = 0,    -- 0 = fully square
        rounding_power = 2.0,
    },
})
