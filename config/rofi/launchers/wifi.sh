#!/usr/bin/env bash

dir="$HOME/.config/rofi/styles"
theme='color'

# =========================
# WIFI INTERFACE
# =========================
wifi_interface=$(LC_ALL=C nmcli device status | awk '/wifi/ {print $1; exit}')

# =========================
# WIFI STATUS & GET LIST
# =========================
if LC_ALL=C nmcli radio wifi | grep -q "enabled"; then
    toggle="󰖪  Disable Wi-Fi"
    
    # Cuma rescan kalau WiFi dalam keadaan nyala, biar menu gak lemot pas dibuka
    nmcli device wifi rescan >/dev/null 2>&1
    
    # Ambil list WiFi
    wifi_list=$(
    LC_ALL=C nmcli -t --escape no -f ACTIVE,SECURITY,SIGNAL,SSID device wifi list | awk -F: '
    {
        ssid=$0
        sub(/^[^:]*:[^:]*:[^:]*:/, "", ssid)      # SSID = everything after the 3rd ":"
    }
    ssid != "" && !seen[ssid]++ {
        icon=""
        if ($2 ~ /WPA|WEP/) {
            icon=""
        }
        active=""
        if ($1 == "yes") {
            active="󰄬 "
        }
        print active icon "  " ssid "  [" $3 "%]"
    }'
    )
else
    toggle="󰖩  Enable Wi-Fi"
    wifi_list="" # Kosongkan list karena WiFi mati
fi

# =========================
# ROFI MENU
# =========================
# Gabungkan toggle dan list (kalau wifi_list kosong, cuma nampilin toggle)
if [ -n "$wifi_list" ]; then
    menu_options="$toggle\n$wifi_list"
else
    menu_options="$toggle"
fi

chosen=$(echo -e "$menu_options" | rofi \
    -dmenu \
    -i \
    -p "󰖩 Wi-Fi" \
    -theme "${dir}/${theme}.rasi")

[ -z "$chosen" ] && exit 0

# =========================
# TOGGLE WIFI
# =========================
if [[ "$chosen" == "$toggle" ]]; then

    if [[ "$toggle" == *"Disable"* ]]; then
        nmcli radio wifi off
        notify-send "Wi-Fi" "Wi-Fi Disabled"
    else
        nmcli radio wifi on
        notify-send "Wi-Fi" "Enabling Wi-Fi & Scanning..."
        # Kasih waktu tunggu 3 detik biar WiFi card sempet nyala dan nyari SSID
        sleep 3 
    fi

    # PENTING: Eksekusi ulang script ini dari awal biar menu Rofi muncul lagi bawa list baru!
    exec "$0"
fi

# =========================
# CLEAN SSID
# =========================
ssid=$(echo "$chosen" \
    | sed 's/󰄬 //g' \
    | sed 's/  //g' \
    | sed 's/  //g' \
    | sed 's/  \[[0-9]*%\]//g' \
    | xargs)

[ -z "$ssid" ] && exit 1

# (removed: `nmcli device disconnect` + `sleep 1`. It dropped your current network BEFORE trying
#  the new one, so a wrong password left you offline. nmcli switches networks by itself.)

# =========================
# CHECK SAVED CONNECTION
# =========================
saved_conn=$(LC_ALL=C nmcli -g NAME connection | grep -Fx -- "$ssid")

if [ -n "$saved_conn" ]; then
    if nmcli connection up id "$ssid" >/dev/null 2>&1; then
        notify-send "󰖩 Connected" "$ssid"
        exit 0
    fi
fi

# =========================
# CONNECT TO WIFI
# =========================
if [[ "$chosen" =~ "" ]]; then
    password=$(rofi \
        -dmenu \
        -password \
        -p "󰌾 Password" \
        -theme "${dir}/${theme}.rasi")

    [ -z "$password" ] && exit 1

    if nmcli device wifi connect "$ssid" password "$password"; then
        notify-send "󰖩 Connected" "$ssid"
    else
        notify-send "󰖪 Failed" "Wrong password / connection failed"
    fi
else
    if nmcli device wifi connect "$ssid"; then
        notify-send "󰖩 Connected" "$ssid"
    else
        notify-send "󰖪 Failed" "Connection failed"
    fi
fi