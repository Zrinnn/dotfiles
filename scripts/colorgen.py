#!/usr/bin/env python3
"""colorgen.py - build a full color scheme from the DOMINANT colors of a wallpaper.

    colorgen.py --image wall.jpg --mode dark|light [--blur on|off] [--out ~/.cache/wal] [--print]

How it works
  1. The image is shrunk and reduced to ~24 colors; each color is scored by how much area it covers
     and how colorful it is, so a big saturated region beats a big gray one. The best one is the
     "dominant" color (the seed). A second, different hue (if the wallpaper has one) becomes the tertiary.
  2. From the seed, Material-3 style tonal palettes are built (primary, secondary, tertiary, neutral,
     neutral-variant, error). Tones are real CIE L* tones, so text/background pairs keep good contrast.
  3. The roles for DARK or LIGHT mode are picked from those palettes and written in every format the desktop
     uses: GTK css (Waybar, SwayNC), rofi rasi, kitty, a pywal-compatible colors.json, and a tiny shell file.

  4. BLUR: with --blur on, the three surface roles (ui-panel, ui-card, ui-card-hover) are written as
     translucent "glass": the solid surface color mixed with the wallpaper's primary-container, plus an alpha.
     Hyprland blurs what is behind them (see blur.lua written by colors-apply.sh), so the glass takes on
     the wallpaper's dominant color. With --blur off the same roles are the plain solid surface colors.

Only the Python standard library and Pillow are needed.
"""
import argparse
import colorsys
import json
import math
import os
import sys


# ----------------------------------------------------------------------------------------------
# color math (sRGB <-> OKLab/OKLCH, CIE L* tones)
# ----------------------------------------------------------------------------------------------
def _lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c):
    c = max(0.0, min(1.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def rgb_to_oklab(r, g, b):
    r, g, b = _lin(r), _lin(g), _lin(b)
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l, m, s = l ** (1 / 3), m ** (1 / 3), s ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def oklab_to_linear(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def rgb_to_oklch(r, g, b):
    L, a, bb = rgb_to_oklab(r, g, b)
    return L, math.hypot(a, bb), math.degrees(math.atan2(bb, a)) % 360


def _in_gamut(rgb, eps=1e-4):
    return all(-eps <= v <= 1 + eps for v in rgb)


def lch_to_rgb(L, C, h):
    """OKLCH -> sRGB (0..1). If outside the sRGB gamut the chroma is reduced (hue and lightness are kept)."""
    hr = math.radians(h)
    lin = oklab_to_linear(L, C * math.cos(hr), C * math.sin(hr))
    if not _in_gamut(lin):
        lo, hi = 0.0, C
        for _ in range(22):
            mid = (lo + hi) / 2
            if _in_gamut(oklab_to_linear(L, mid * math.cos(hr), mid * math.sin(hr))):
                lo = mid
            else:
                hi = mid
        lin = oklab_to_linear(L, lo * math.cos(hr), lo * math.sin(hr))
    return tuple(_gam(v) for v in lin)


def luminance(rgb):
    r, g, b = (_lin(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(rgb1, rgb2):
    a, b = luminance(rgb1), luminance(rgb2)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def tone_to_y(tone):
    return ((tone + 16) / 116) ** 3 if tone > 8 else tone / 903.2963


_tone_cache = {}


def at_tone(h, C, tone):
    """sRGB color of hue h and (maximum) chroma C whose CIE L* lightness is `tone` (0..100)."""
    key = (round(h, 2), round(C, 4), tone)
    if key in _tone_cache:
        return _tone_cache[key]
    if tone <= 0:
        out = (0.0, 0.0, 0.0)
    elif tone >= 100:
        out = (1.0, 1.0, 1.0)
    else:
        target = tone_to_y(tone)
        lo, hi = 0.0, 1.0
        for _ in range(28):
            mid = (lo + hi) / 2
            if luminance(lch_to_rgb(mid, C, h)) < target:
                lo = mid
            else:
                hi = mid
        out = lch_to_rgb((lo + hi) / 2, C, h)
    _tone_cache[key] = out
    return out


def hexc(rgb):
    return "#%02x%02x%02x" % tuple(int(round(max(0.0, min(1.0, v)) * 255)) for v in rgb)


def hue_dist(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def mix(a, b, t):
    """Blend two sRGB colors (0..1 tuples): t=0 -> a, t=1 -> b."""
    return tuple(x * (1 - t) + y * t for x, y in zip(a, b))


def y_to_tone(y):
    """Relative luminance -> CIE L* tone (inverse of tone_to_y)."""
    return 116 * y ** (1 / 3) - 16 if y > 0.008856 else y * 903.2963


def balanced_between(bg, fg, hue, chroma):
    """A color whose contrast against bg equals its contrast against fg (the geometric middle).

    Used for "off" states (inactive workspace dot, ...): it must stand out from the surface it sits on AND
    stay clearly different from the "on" color. A fixed token like @outline cannot promise that for every
    wallpaper and for both modes (in light mode outline vs primary was only 1.4:1)."""
    yb, yf = luminance(bg) + 0.05, luminance(fg) + 0.05
    y = (yb * yf) ** 0.5 - 0.05
    return at_tone(hue, chroma, y_to_tone(max(y, 0.0)))


# ----------------------------------------------------------------------------------------------
# blur ("glass") settings - tweak here
# ----------------------------------------------------------------------------------------------
BLUR_TINT = 0.16                       # how much of the wallpaper's primary-container is mixed into the glass
BLUR_ALPHA = {                         # opacity of each surface when blur is on (higher = more readable)
    "dark":  {"panel": 0.72, "card": 0.68, "hover": 0.76},
    "light": {"panel": 0.74, "card": 0.66, "hover": 0.78},
}
SURFACE_ROLES = {                      # role -> (token it is built from, name in the css / rasi files)
    "panel": ("surface", "ui-panel"),
    "card":  ("surface_container_high", "ui-card"),
    "hover": ("surface_container_highest", "ui-card-hover"),
}


def ui_surfaces(c, mode, blur):
    """-> {role: (rgb, alpha)}. Solid (alpha 1) without blur, tinted translucent glass with blur."""
    out = {}
    for role, (token, _) in SURFACE_ROLES.items():
        if blur:
            out[role] = (mix(c[token], c["primary_container"], BLUR_TINT), BLUR_ALPHA[mode][role])
        else:
            out[role] = (c[token], 1.0)
    return out


def css_color(rgb, alpha):
    """GTK css: #rrggbb, or rgba(r, g, b, a) when translucent."""
    if alpha >= 1:
        return hexc(rgb)
    r, g, b = (int(round(max(0.0, min(1.0, v)) * 255)) for v in rgb)
    return f"rgba({r}, {g}, {b}, {alpha:.2f})"


def rasi_color(rgb, alpha):
    """rofi: #rrggbb, or #rrggbbaa when translucent."""
    return hexc(rgb) + ("" if alpha >= 1 else "%02x" % int(round(alpha * 255)))


# ----------------------------------------------------------------------------------------------
# dominant colors
# ----------------------------------------------------------------------------------------------
def dominant_colors(path):
    """Return [(score, hue, chroma, lightness), ...] best first, plus the average chroma of the image."""
    from PIL import Image
    img = Image.open(path)
    img.seek(0)                                  # first frame of GIFs
    img = img.convert("RGB")
    img.thumbnail((160, 160))
    q = img.quantize(colors=24, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:72]
    counts = q.getcolors()
    total = float(sum(n for n, _ in counts))
    found = []
    for n, idx in counts:
        r, g, b = (pal[idx * 3 + i] / 255.0 for i in range(3))
        L, C, h = rgb_to_oklch(r, g, b)
        p = n / total
        if p < 0.004:
            continue
        # a large, colorful region wins; near-black / near-white regions are discounted
        light_w = 1.0 if 0.18 < L < 0.92 else 0.45
        score = p * (0.15 + C / 0.12) * light_w
        found.append((score, h, C, L))
    found.sort(reverse=True)
    return found


def pick_seed(found):
    """-> (seed_hue, seed_chroma, tertiary_hue). Works for gray images too."""
    colorful = [f for f in found if f[2] >= 0.035]
    if not colorful:                             # (almost) grayscale wallpaper: very subtle blue-ish tint
        return 265.0, 0.03, 265.0 + 60
    top = colorful[0]
    seed_h, seed_c = top[1], top[2]
    tert_h = None
    for sc, h, c, L in colorful[1:]:
        if hue_dist(h, seed_h) >= 40 and sc >= top[0] * 0.25:
            tert_h = h
            break
    if tert_h is None:
        tert_h = (seed_h + 60) % 360
    return seed_h, seed_c, tert_h


# ----------------------------------------------------------------------------------------------
# the scheme
# ----------------------------------------------------------------------------------------------
def build_scheme(seed_h, seed_c, tert_h, mode):
    cp = max(0.09, min(0.17, seed_c * 1.1))      # primary chroma follows the wallpaper, within sane limits
    gray = seed_c < 0.05                         # grayscale wallpaper -> keep everything calm
    if gray:
        cp = 0.04
    P = lambda t: at_tone(seed_h, cp, t)
    S = lambda t: at_tone(seed_h, 0.035 if gray else 0.05, t)
    T = lambda t: at_tone(tert_h, 0.04 if gray else min(0.11, cp * 0.85), t)
    N = lambda t: at_tone(seed_h, 0.012 if not gray else 0.006, t)
    NV = lambda t: at_tone(seed_h, 0.022 if not gray else 0.01, t)
    E = lambda t: at_tone(25.0, 0.17, t)
    OK = lambda t: at_tone(148.0, 0.13, t)       # green  (battery charging, success)
    WARN = lambda t: at_tone(80.0, 0.12, t)      # amber  (battery low, warning)

    dark = mode == "dark"
    c = {}
    if dark:
        c.update(primary=P(80), on_primary=P(20), primary_container=P(30), on_primary_container=P(90),
                 secondary=S(80), on_secondary=S(20), secondary_container=S(30), on_secondary_container=S(90),
                 tertiary=T(80), on_tertiary=T(20), tertiary_container=T(30), on_tertiary_container=T(90),
                 error=E(80), on_error=E(20), error_container=E(30), on_error_container=E(90),
                 success=OK(80), on_success=OK(20), warning=WARN(80), on_warning=WARN(20),
                 surface=N(6), on_surface=N(90), on_surface_variant=NV(80),
                 outline=NV(60), outline_variant=NV(30), shadow=(0, 0, 0), scrim=(0, 0, 0),
                 inverse_surface=N(90), inverse_on_surface=N(20), inverse_primary=P(40),
                 surface_dim=N(6), surface_bright=N(24),
                 surface_container_lowest=N(4), surface_container_low=N(10), surface_container=N(12),
                 surface_container_high=N(17), surface_container_highest=N(22))
    else:
        c.update(primary=P(40), on_primary=P(100), primary_container=P(90), on_primary_container=P(10),
                 secondary=S(40), on_secondary=S(100), secondary_container=S(90), on_secondary_container=S(10),
                 tertiary=T(40), on_tertiary=T(100), tertiary_container=T(90), on_tertiary_container=T(10),
                 error=E(40), on_error=E(100), error_container=E(90), on_error_container=E(10),
                 success=OK(40), on_success=OK(100), warning=WARN(40), on_warning=WARN(100),
                 surface=N(98), on_surface=N(10), on_surface_variant=NV(30),
                 outline=NV(50), outline_variant=NV(80), shadow=(0, 0, 0), scrim=(0, 0, 0),
                 inverse_surface=N(20), inverse_on_surface=N(95), inverse_primary=P(80),
                 surface_dim=N(87), surface_bright=N(98),
                 surface_container_lowest=N(100), surface_container_low=N(96), surface_container=N(94),
                 surface_container_high=N(92), surface_container_highest=N(90))
    # "fixed" roles do not depend on the mode
    c.update(primary_fixed=P(90), primary_fixed_dim=P(80), on_primary_fixed=P(10), on_primary_fixed_variant=P(30),
             secondary_fixed=S(90), secondary_fixed_dim=S(80), on_secondary_fixed=S(10), on_secondary_fixed_variant=S(30),
             tertiary_fixed=T(90), tertiary_fixed_dim=T(80), on_tertiary_fixed=T(10), on_tertiary_fixed_variant=T(30))
    c["background"] = c["surface"]
    c["on_background"] = c["on_surface"]
    # "off" state color, balanced between the surface and the primary ("on") color (see balanced_between)
    c["state_inactive"] = balanced_between(c["surface"], c["primary"], seed_h, 0.02 if not gray else 0.008)

    # ANSI terminal colors: real red/green/yellow/blue/magenta/cyan, nudged 12% toward the wallpaper hue
    tone, bright = (78, 86) if dark else (42, 34)
    def ansi(hue, chroma=0.13):
        d = ((seed_h - hue + 180) % 360) - 180
        h = (hue + d * 0.12) % 360
        return at_tone(h, chroma, tone), at_tone(h, chroma, bright)
    ansi_cols = [ansi(25), ansi(145), ansi(92), ansi(255), ansi(330), ansi(200)]
    if dark:
        c0, c7, c8, c15 = c["surface_container_high"], c["on_surface_variant"], c["outline"], c["on_surface"]
    else:
        c0, c7, c8, c15 = c["on_surface"], c["surface_container_high"], c["outline"], c["surface_container_lowest"]
    c["ansi"] = [c0] + [a[0] for a in ansi_cols] + [c7, c8] + [a[1] for a in ansi_cols] + [c15]
    return c


# ----------------------------------------------------------------------------------------------
# writers
# ----------------------------------------------------------------------------------------------
TOKENS = ["primary", "on_primary", "primary_container", "on_primary_container",
          "secondary", "on_secondary", "secondary_container", "on_secondary_container",
          "tertiary", "on_tertiary", "tertiary_container", "on_tertiary_container",
          "error", "on_error", "error_container", "on_error_container",
          "success", "on_success", "warning", "on_warning",
          "surface", "on_surface", "on_surface_variant", "outline", "outline_variant",
          "shadow", "scrim", "inverse_surface", "inverse_on_surface", "inverse_primary",
          "surface_dim", "surface_bright", "surface_container_lowest", "surface_container_low",
          "surface_container", "surface_container_high", "surface_container_highest",
          "primary_fixed", "primary_fixed_dim", "on_primary_fixed", "on_primary_fixed_variant",
          "secondary_fixed", "secondary_fixed_dim", "on_secondary_fixed", "on_secondary_fixed_variant",
          "tertiary_fixed", "tertiary_fixed_dim", "on_tertiary_fixed", "on_tertiary_fixed_variant",
          "background", "on_background", "state_inactive"]


def name(t):
    return t.replace("_", "-")


def write_all(c, out, mode, wallpaper, seed_h, blur=False):
    os.makedirs(out, exist_ok=True)
    hx = {t: hexc(c[t]) for t in TOKENS}
    ansi = [hexc(x) for x in c["ansi"]]
    bg, fg = hx["surface"], hx["on_surface"]
    ui = ui_surfaces(c, mode, blur)
    blur_word = "blur on" if blur else "blur off"

    def put(fname, text):
        with open(os.path.join(out, fname), "w", encoding="utf-8") as f:
            f.write(text)

    # ---- GTK css (Waybar, SwayNC) -------------------------------------------------------------
    lines = [f"/* generated by colorgen.py - {mode} mode, {blur_word}, dominant hue {seed_h:.0f}. Do not edit: it is rewritten */",
             "/* Material-style names: @primary, @on-surface, @surface-container-high, @outline, @error, @success, ... */"]
    lines += [f"@define-color {name(t)} {hx[t]};" for t in TOKENS]
    lines += ["/* surfaces for bars / panels / cards: solid, or translucent tinted glass when blur is on */"]
    lines += [f"@define-color {nm} {css_color(*ui[role])};" for role, (_, nm) in SURFACE_ROLES.items()]
    lines += ["/* legacy aliases (pywal names) mapped to UI roles, so older rules keep working */",
              f"@define-color foreground {fg};",
              f"@define-color cursor {hx['primary']};"]
    alias = {0: "surface_container_high", 1: "error", 2: "success", 3: "warning", 4: "primary", 5: "tertiary",
             6: "secondary", 7: "on_surface", 8: "outline", 9: "error", 10: "success", 11: "warning",
             12: "primary", 13: "tertiary", 14: "secondary", 15: "on_surface"}
    lines += [f"@define-color color{i} {hx[alias[i]]};" for i in range(16)]
    put("colors-waybar.css", "\n".join(lines) + "\n")

    # ---- rofi ---------------------------------------------------------------------------------
    r = [f"/* generated by colorgen.py - {mode} mode, {blur_word}. Both rofi files hold the CURRENT mode. */", "* {"]
    r += [f"    {name(t)}: {hx[t]};" for t in TOKENS]
    r += [f"    {nm}: {rasi_color(*ui[role])};" for role, (_, nm) in SURFACE_ROLES.items()]
    r += [f"    background-alt: {rasi_color(*ui['card'])};",
          f"    foreground: {fg};",
          f"    selected: {hx['primary']};",
          f"    active: {hx['secondary_container']};",
          f"    urgent: {hx['error_container']};",
          f"    active-background: {hx['secondary_container']};",
          f"    urgent-background: {hx['error_container']};",
          f"    selected-background: {hx['primary']};",
          f"    separatorcolor: {hx['outline']};",
          f"    bordercolor: {hx['outline']};", "}"]
    for fn in ("colors-rofi-dark.rasi", "colors-rofi-light.rasi"):
        put(fn, "\n".join(r) + "\n")

    # ---- kitty --------------------------------------------------------------------------------
    k = [f"# generated by colorgen.py - {mode} mode",
         f"foreground {fg}", f"background {bg}", f"cursor {hx['primary']}", f"cursor_text_color {hx['on_primary']}",
         f"selection_foreground {hx['on_primary_container']}", f"selection_background {hx['primary_container']}",
         f"url_color {hx['primary']}", f"active_border_color {hx['primary']}", f"inactive_border_color {hx['outline_variant']}"]
    k += [f"color{i} {ansi[i]}" for i in range(16)]
    put("colors-kitty.conf", "\n".join(k) + "\n")

    # ---- plain list + pywal-compatible json (pywalfox, scripts) -------------------------------------
    put("colors", "\n".join(ansi) + "\n")
    put("colors.json", json.dumps({"wallpaper": wallpaper, "alpha": "100",
                                   "special": {"background": bg, "foreground": fg, "cursor": hx["primary"]},
                                   "colors": {f"color{i}": ansi[i] for i in range(16)}}, indent=4) + "\n")

    # ---- tiny shell file for scripts that print colored text (status popup) -------------------------
    put("colors-shell.sh", "\n".join([f"# generated by colorgen.py", f"COLOR_MODE='{mode}'", f"COLOR_BLUR='{'on' if blur else 'off'}'",
                                      f"COLOR_ACCENT='{hx['primary']}'", f"COLOR_DIM='{hx['outline_variant']}'",
                                      f"COLOR_MUTED='{hx['on_surface_variant']}'", f"COLOR_DANGER='{hx['error']}'",
                                      f"COLOR_OK='{hx['success']}'", f"COLOR_BG='{bg}'", f"COLOR_FG='{fg}'"]) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", required=True)
    ap.add_argument("--mode", choices=["dark", "light"], default="dark")
    ap.add_argument("--blur", choices=["on", "off"], default="off",
                    help="on: surfaces become translucent glass tinted by the wallpaper (needs the compositor blur)")
    ap.add_argument("--out", default=os.path.expanduser("~/.cache/wal"))
    ap.add_argument("--print", action="store_true", help="print the main colors instead of only writing files")
    a = ap.parse_args()
    try:
        found = dominant_colors(a.image)
    except Exception as e:                      # unreadable image, Pillow missing, ...
        print(f"colorgen: cannot read '{a.image}': {e}", file=sys.stderr)
        return 1
    seed_h, seed_c, tert_h = pick_seed(found)
    scheme = build_scheme(seed_h, seed_c, tert_h, a.mode)
    write_all(scheme, a.out, a.mode, os.path.abspath(a.image), seed_h, blur=(a.blur == "on"))
    if a.print:
        print(f"mode={a.mode} blur={a.blur} seed hue={seed_h:.0f} chroma={seed_c:.3f} tertiary hue={tert_h:.0f}")
        for t in ("surface", "on_surface", "primary", "on_primary", "primary_container", "secondary", "tertiary",
                  "error", "outline", "state_inactive"):
            print(f"  {t:20s} {hexc(scheme[t])}")
        for role, (rgb, al) in ui_surfaces(scheme, a.mode, a.blur == "on").items():
            print(f"  ui-{role:17s} {rasi_color(rgb, al)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
