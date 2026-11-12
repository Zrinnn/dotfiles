#!/bin/bash

case "$1" in
    up)
        brightnessctl -e4 -n2 set 5%+
        ;;
    down)
        brightnessctl -e4 -n2 set 5%-
        ;;
esac

# Ambil persentase brightness sekarang
BRIGHTNESS=$(brightnessctl -m | awk -F, '{print $4}' | tr -d '%')

# Kirim notif ke SwayNC
notify-send -h string:x-canonical-private-synchronous:sys-brightness -h int:value:"$BRIGHTNESS" -t 1500 -u low -i display-brightness "Brightness: ${BRIGHTNESS}%"
