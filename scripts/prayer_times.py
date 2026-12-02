#!/usr/bin/env python3
"""Waybar prayer-times module (JSON output).

Changes vs the old version:
  * timings are fetched ONCE per day and cached (~/.cache/prayer_times/YYYY-MM-DD.json);
    Waybar runs this script every minute, it used to call the API every time
  * if the API is unreachable, the most recent cached timings are used instead of showing "Offline"
  * urllib instead of `requests` (no extra dependency)
  * output built with json.dumps (no broken JSON if a value contains a quote)
  * adhan notification fires within 2 minutes of the time, so it is not missed when the
    script runs a few seconds late; a flag file prevents duplicates
  * the tooltip is the full day's schedule with the state of every prayer: passed (dimmed, with a check mark),
    the one that is IN PROGRESS (highlighted, with how long ago the adhan was), and the NEXT one (with a countdown);
    colors come from the wallpaper palette (~/.cache/wal/colors-waybar.css), so it follows dark / light mode
  * `--compact` prints only the mosque icon as the bar text (the vertical bar on the left / right edge, where a
    name and a time do not fit); the tooltip is the same

Test hooks (never needed in normal use): PRAYER_NOW=2026-12-02T15:30 fakes the time (no notification is sent),
PRAYER_TIMINGS=file.json uses that file as today's timings, PRAYER_WAL=dir reads the palette from there.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.request

LATITUDE = "-6.1683"     # default: Jakarta Barat
LONGITUDE = "106.7588"
METHOD = 11              # Kemenag / SIHAT
CACHE_DIR = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "prayer_times")
ICON = "󱠧"

# Optional per-user override (written by install.sh, or edit it yourself): ~/.config/prayer-times.conf
#   latitude=-6.1683
#   longitude=106.7588
#   method=11        (aladhan.com calculation method: 11 Kemenag, 2 ISNA, 3 MWL, 4 Umm al-Qura, 5 Egypt, ...)
_CONF = os.path.expanduser("~/.config/prayer-times.conf")
if os.path.exists(_CONF):
    with open(_CONF) as _f:
        for _line in _f:
            _key, _, _val = _line.partition("=")
            _key, _val = _key.strip().lower(), _val.strip()
            if _key == "latitude" and _val:
                LATITUDE = _val
            elif _key == "longitude" and _val:
                LONGITUDE = _val
            elif _key == "method" and _val.isdigit():
                METHOD = int(_val)

NAMES = {"Fajr": "Subuh", "Sunrise": "Syuruk", "Dhuhr": "Dzuhur",
         "Asr": "Ashar", "Maghrib": "Maghrib", "Isha": "Isya"}


def fetch_timings(day):
    url = (f"https://api.aladhan.com/v1/timings/{day.strftime('%d-%m-%Y')}"
           f"?latitude={LATITUDE}&longitude={LONGITUDE}&method={METHOD}")
    with urllib.request.urlopen(url, timeout=10) as resp:
        return json.load(resp)["data"]["timings"]


def load_timings(today):
    """Today's cache -> API (then cache it) -> most recent older cache -> None."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, today.isoformat() + ".json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    try:
        timings = fetch_timings(today)
        with open(path, "w") as f:
            json.dump(timings, f)
        # keep the cache small: drop files older than 7 days
        limit = (today - datetime.timedelta(days=7)).isoformat()
        for name in os.listdir(CACHE_DIR):
            if name.endswith(".json") and name < limit:
                os.remove(os.path.join(CACHE_DIR, name))
        return timings
    except Exception:
        older = sorted(n for n in os.listdir(CACHE_DIR) if n.endswith(".json"))
        if older:
            with open(os.path.join(CACHE_DIR, older[-1])) as f:
                return json.load(f)
        return None


def hhmm(text):
    return datetime.datetime.strptime(text[:5], "%H:%M")


DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober",
          "November", "Desember"]


def palette():
    """Colors of the current wallpaper palette (the tooltip sits on @background, text on it is @foreground)."""
    col = {"primary": "#c8bfff", "on-primary": "#3c1380", "on-surface": "#e2e1ea",
           "on-surface-variant": "#c9c5d0", "outline": "#928f9c"}
    wal = os.environ.get("PRAYER_WAL", os.path.expanduser("~/.cache/wal"))
    try:
        with open(os.path.join(wal, "colors-waybar.css"), encoding="utf-8") as f:
            for name, val in re.findall(r"@define-color\s+([\w-]+)\s+(#[0-9a-fA-F]{6});", f.read()):
                col[name] = val
    except OSError:
        pass
    return col


def span(text, fg=None, bg=None, bold=False):
    attrs = ""
    if fg:
        attrs += f' foreground="{fg}"'
    if bg:
        attrs += f' background="{bg}"'
    if bold:
        attrs += ' font_weight="bold"'
    return f"<span{attrs}>{text}</span>"


def span_text(seconds):
    """1h 5m -> "1 j 5 m", under a minute -> "kurang dari 1 m"."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "kurang dari 1 m"
    h, m = divmod(minutes, 60)
    return f"{h} j {m} m" if h and m else (f"{h} j" if h else f"{m} m")


def schedule(now, prayers):
    """-> (rows, current index or None, next index). rows = [(name, datetime, label)].
    After the last prayer the next one is tomorrow's Subuh (today's time as the estimate)."""
    rows = []
    for name, t in prayers.items():
        h, m = (int(x) for x in t.split(":"))
        rows.append((name, now.replace(hour=h, minute=m, second=0, microsecond=0), name))
    current = max((i for i, r in enumerate(rows) if r[1] <= now), default=None)
    upcoming = [i for i, r in enumerate(rows) if r[1] > now]
    if upcoming:
        nxt = upcoming[0]
    else:
        name, when, _ = rows[0]
        rows.append((name, when + datetime.timedelta(days=1), f"{name} (besok)"))
        nxt = len(rows) - 1
    return rows, current, nxt


def tooltip_markup(now, prayers):
    c = palette()
    rows, current, nxt = schedule(now, prayers)
    title = f"{ICON}  Jadwal Sholat"
    date = f"{DAYS[now.weekday()]}, {now.day} {MONTHS[now.month - 1]} {now.year}"
    lines = [span(title, c["primary"], bold=True), span(date, c["on-surface-variant"]), ""]
    width = max(len(r[2]) for r in rows)
    for i, (name, when, label) in enumerate(rows):
        clock = when.strftime("%H:%M")
        cell = f"<tt>{label.ljust(width)}  {clock}</tt>"
        if i == nxt:
            ago = span_text((when - now).total_seconds())
            lines.append(span("▶ ", c["primary"], bold=True) + span(cell, c["primary"], bold=True)
                         + span(f"  berikutnya · dalam {ago}", c["primary"]))
        elif current is not None and i == current:
            since = span_text((now - when).total_seconds())
            lines.append(span(f" ● {cell}  sedang berlangsung · adzan {since} lalu ", c["on-primary"], c["primary"],
                              bold=True))
        elif current is not None and i < current:
            lines.append(span(f"✓ {cell}  sudah lewat", c["on-surface-variant"]))
        else:
            lines.append(f"· {span(cell, c['on-surface'])}" + span("  belum masuk", c["on-surface-variant"]))
    return "\n".join(lines)


def render(now, prayers, compact):
    """-> the JSON object for Waybar."""
    rows, current, nxt = schedule(now, prayers)
    name, when, label = rows[nxt]
    text = ICON if compact else f"{ICON} {name} {when.strftime('%H:%M')}"       # the bar says "Subuh", the tooltip "(besok)"
    out = {"text": text, "tooltip": tooltip_markup(now, prayers)}
    if current is not None and (now - rows[current][1]).total_seconds() < 15 * 60 and rows[current][0] != "Syuruk":
        out["class"] = "adhan"                      # within 15 minutes of an adhan: style it in the bar if you like
    return out


def main():
    compact = "--compact" in sys.argv[1:]
    test_now = os.environ.get("PRAYER_NOW")
    now = datetime.datetime.fromisoformat(test_now) if test_now else datetime.datetime.now()
    today = now.date()
    if os.environ.get("PRAYER_TIMINGS"):
        with open(os.environ["PRAYER_TIMINGS"]) as f:
            timings = json.load(f)
    else:
        timings = load_timings(today)
    if not timings:
        print(json.dumps({"text": "Offline" if not compact else ICON, "tooltip": "Gagal mengambil data"}))
        return

    prayers = {NAMES[k]: timings[k][:5] for k in NAMES}
    print(json.dumps(render(now, prayers, compact)))
    if test_now:
        return

    # Notification at adhan time (not for Syuruk)
    current = hhmm(now.strftime("%H:%M"))
    for name, p_time in prayers.items():
        if name == "Syuruk":
            continue
        delta = (current - hhmm(p_time)).total_seconds() / 60
        if 0 <= delta < 2:
            flag = f"/tmp/prayer_{name}_{today.strftime('%Y%m%d')}"
            if not os.path.exists(flag):
                with open(flag, "w") as f:
                    f.write("notified")
                subprocess.Popen(["notify-send", "-u", "critical", f"Waktu Sholat {name}",
                                  f"Sudah memasuki waktu adzan untuk daerah Anda ({p_time})."])


if __name__ == "__main__":
    main()
