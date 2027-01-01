#!/usr/bin/env bash
# Build the official-format tail package for raphael's device audio layer.
# Used by the r9 workflow (repo/.github/scripts/) and directly on the phone
# for validation. Contents come from repo/.github/raphael-tail/.
set -euxo pipefail
TAIL_SRC="${TAIL_SRC:-repo/.github/raphael-tail}"
mkdir -p "${1:?usage: make_raphael_audio_tail_package.sh OUTDIR}"
OUT="$(cd "$1" && pwd)"
PKG=pkgroot
rm -rf "$PKG"
mkdir -p "$PKG"

install -Dm644 "$TAIL_SRC/HiFi.conf" "$PKG/usr/share/alsa/ucm2/Qualcomm/raphael/HiFi.conf"
install -Dm644 "$TAIL_SRC/raphael.conf" "$PKG/usr/share/alsa/ucm2/Qualcomm/raphael/raphael.conf"
install -d "$PKG/usr/share/alsa/ucm2/conf.d/sm8150"
ln -s ../../Qualcomm/raphael/raphael.conf "$PKG/usr/share/alsa/ucm2/conf.d/sm8150/sm8150.conf"

install -Dm644 "$TAIL_SRC/60-raphael-ucm.conf" "$PKG/usr/share/wireplumber/wireplumber.conf.d/60-raphael-ucm.conf"
install -Dm644 "$TAIL_SRC/91-quantum.conf" "$PKG/etc/pipewire/pipewire.conf.d/91-quantum.conf"
install -Dm644 "$TAIL_SRC/92-raphael-latency.conf" "$PKG/etc/pipewire/client.conf.d/92-raphael-latency.conf"

install -Dm755 "$TAIL_SRC/device-volume.sh" "$PKG/usr/local/bin/device-volume.sh"
install -Dm755 "$TAIL_SRC/force-quantum.sh" "$PKG/usr/local/bin/force-quantum.sh"
install -Dm644 "$TAIL_SRC/device-volume.service" "$PKG/usr/lib/systemd/user/device-volume.service"
install -Dm644 "$TAIL_SRC/force-quantum.service" "$PKG/usr/lib/systemd/user/force-quantum.service"
install -d "$PKG/usr/lib/systemd/user/default.target.wants"
ln -s ../device-volume.service "$PKG/usr/lib/systemd/user/default.target.wants/device-volume.service"
ln -s ../force-quantum.service "$PKG/usr/lib/systemd/user/default.target.wants/force-quantum.service"

cat > "$PKG/.PKGINFO" <<EOF
pkgname = raphael-audio-tail
pkgver = 1.0-1
pkgdesc = Raphael sm8150 UCM, PipeWire/WirePlumber and per-device volume fixes
url = https://github.com/20499402/redmi-k20-pro-linux
builddate = $(date +%s)
packager = WorkBuddy <local>
size = $(du -sb "$PKG" | cut -f1)
arch = aarch64
license = MIT
EOF

mkdir -p "$OUT"
(cd "$PKG" && tar --zstd -cf "$OUT/raphael-audio-tail-1.0-1-aarch64.pkg.tar.zst" .PKGINFO usr etc)
ls -lh "$OUT/raphael-audio-tail-1.0-1-aarch64.pkg.tar.zst"
