#!/bin/sh
# raphael: set PipeWire's settings metadata clock.force-quantum=1024.
# This is the only way to force CLIENT streams (droidloom.playback, which
# asks for 256/48000) onto the same 21ms cycle as the ALSA driver.
export XDG_RUNTIME_DIR=/run/user/1000
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus

i=0
while [ "$i" -lt 30 ]; do
    if pw-metadata -n settings 0 clock.force-quantum 1024 2>/dev/null |
       grep -q "set property"; then
        exit 0
    fi
    i=$((i + 1))
    sleep 0.2
done
echo "pipewire settings metadata did not become available" >&2
exit 1
