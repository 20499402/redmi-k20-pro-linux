#!/bin/sh
# raphael: apply the per-device "maximum volume" setting to the active sink.
#
# This is a SETTING, not a clamp.  The level that the top of the volume scale
# maps to is now:
#   Speaker     0.80   (previous maximum 1.00, lowered 20%)
#   Headphones  0.90   (previous maximum 1.00, lowered 10%)
#
# The value is applied once when the output device appears or changes (boot,
# jack in/out).  After that nothing watches or pulls the volume back: the
# hardware volume keys and the Droidloom volume bridge are free to move it.
# The two devices get their own setting, so they no longer inherit each
# other's saved level when the jack is plugged or unplugged.
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
export XDG_RUNTIME_DIR=/run/user/1000
TGT=@DEFAULT_AUDIO_SINK@
LAST=""

while true; do
    dev=$(wpctl inspect "$TGT" 2>/dev/null |
          sed -n 's/.*device.profile.description = "\(.*\)"/\1/p' | head -1)
    case "$dev" in
        Speaker)     setting=0.80 ;;
        Headphones)  setting=0.90 ;;
        *)           setting="" ;;
    esac

    if [ -n "$setting" ] && [ "$dev" != "$LAST" ]; then
        wpctl set-volume "$TGT" "$setting" >/dev/null 2>&1
        LAST="$dev"
    fi
    sleep 0.5
done
