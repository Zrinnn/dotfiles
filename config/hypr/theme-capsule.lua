-- Hyprland window shape: CAPSULE (rounded corners, floating spacing)
-- Selected automatically by ~/scripts/waybar.sh (symlink: ~/.config/hypr/theme.lua)
-- Tweak the numbers below if you want rounder/squarer corners or other gaps.

hl.config({
    general = {
        border_size = 1,
        gaps_in     = 5,
        gaps_out    = 10,
    },
    decoration = {
        rounding       = 20,   -- bigger = rounder
        rounding_power = 2.0,  -- 2.0 = true circle corners, 4.0 = squircle
    },
})
