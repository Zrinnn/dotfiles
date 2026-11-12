#!/bin/bash

# Ganti volume
case "$1" in
up) wpctl set-volume -l 1.0 @DEFAULT_AUDIO_SINK@ 5%+ ;;
down) wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%- ;;
mute) wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle ;;
esac

# Ambil nilai volume sekarang
VOLUME=$(wpctl get-volume @DEFAULT_AUDIO_SINK@ | awk '{print $2 * 100}' | cut -d'.' -f1)
IS_MUTED=$(wpctl get-volume @DEFAULT_AUDIO_SINK@ | grep -o MUTED)

# Kirim notif ke SwayNC
if [ "$IS_MUTED" = "MUTED" ]; then
  notify-send -h string:x-canonical-private-synchronous:audio-volume -t 1500 -u low -i audio-volume-muted "Volume Muted"
else
  notify-send -h string:x-canonical-private-synchronous:audio-volume -h int:value:"$VOLUME" -t 1500 -u low -i audio-volume-high "Volume: ${VOLUME}%"
fi
