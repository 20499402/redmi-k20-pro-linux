#!/usr/bin/env bash
# Build the official-format tail package that loads raphael's camera/video
# modules on every boot and installs the pinned Venus firmware.
# Used by the r10 workflow (repo/.github/scripts/).
set -euxo pipefail
TAIL_SRC="${TAIL_SRC:-repo/.github/raphael-tail/camera}"
FW="${FW:-repo/.github/assets/venus.mbn}"
mkdir -p "${1:?usage: make_raphael_camera_tail_package.sh OUTDIR}"
OUT="$(cd "$1" && pwd)"
PKG=pkgroot-camera
rm -rf "$PKG"
mkdir -p "$PKG"

install -Dm644 "$TAIL_SRC/raphael-camera-modules.service" \
  "$PKG/usr/lib/systemd/system/raphael-camera-modules.service"
install -Dm644 "$TAIL_SRC/10-raphael-camera.conf" \
  "$PKG/usr/lib/modules-load.d/10-raphael-camera.conf"
install -Dm644 "$FW" \
  "$PKG/usr/lib/firmware/qcom/sm8150/Xiaomi/raphael/venus.mbn"

test "$(sha256sum "$FW" | cut -d' ' -f1)" = \
  "2219da2520067bd5e4a609544fd1ac7d6dca04c02d73028b65ccd5730d9c3474"

cat > "$PKG/.PKGINFO" <<EOF
pkgname = raphael-camera-tail
pkgver = 1.0-1
pkgdesc = Raphael sm8150 camera/Venus module loader and Venus firmware
url = https://github.com/20499402/redmi-k20-pro-linux
builddate = $(date +%s)
packager = WorkBuddy <local>
size = $(du -sb "$PKG" | cut -f1)
arch = aarch64
license = MIT
EOF

mkdir -p "$OUT"
(cd "$PKG" && tar --zstd -cf "$OUT/raphael-camera-tail-1.0-1-aarch64.pkg.tar.zst" .PKGINFO usr)
ls -lh "$OUT/raphael-camera-tail-1.0-1-aarch64.pkg.tar.zst"
