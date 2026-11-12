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
"""
import datetime
import json
import os
import subprocess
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


def main():
    now = datetime.datetime.now()
    today = now.date()
    timings = load_timings(today)
    if not timings:
        print(json.dumps({"text": "Offline", "tooltip": "Gagal mengambil data"}))
        return

    prayers = {NAMES[k]: timings[k][:5] for k in NAMES}
    current = hhmm(now.strftime("%H:%M"))

    next_name, next_time = None, None
    for name, p_time in prayers.items():
        if hhmm(p_time) > current:
            next_name, next_time = name, p_time
            break
    if next_name is None:           # everything has passed -> tomorrow's Subuh (today's time as estimate)
        next_name, next_time = "Subuh", prayers["Subuh"]

    tooltip = "Today's Prayer Schedule:\n" + "\n".join(f"{n}: {t}" for n, t in prayers.items())
    print(json.dumps({"text": f"{ICON} {next_name} {next_time}", "tooltip": tooltip}))

    # Notification at adhan time (not for Syuruk)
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
