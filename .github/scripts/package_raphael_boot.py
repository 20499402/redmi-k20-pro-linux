#!/usr/bin/env python3
"""Assemble a legacy boot v0 image for raphael around the GengWei kernel.

The ramdisk is the shared Denial early userspace (taken from init_boot.img's
v4 ramdisk) and the optional tail is the erofs directory built by the workflow.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import struct
import subprocess
from pathlib import Path

LZ4_LEGACY_MAGIC = b"\x02\x21\x4c\x18"


def lz4_block_decompress(src: bytes) -> bytes:
    out = bytearray()
    i = 0
    n = len(src)
    while i < n:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while True:
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        out += src[i:i + lit_len]
        i += lit_len
        if i >= n:
            break
        if i + 2 > n:
            raise ValueError("truncated LZ4 match offset")
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        match_len = (token & 15) + 4
        if (token & 15) == 15:
            while True:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        if offset == 0 or offset > len(out):
            raise ValueError(f"bad LZ4 match offset {offset} at output {len(out)}")
        start = len(out) - offset
        for j in range(match_len):
            out.append(out[start + j])
    return bytes(out)


def lz4_legacy_decompress(data: bytes) -> bytes:
    if not data.startswith(LZ4_LEGACY_MAGIC):
        raise ValueError("not an LZ4 legacy frame")
    pos = 4
    out = bytearray()
    while pos + 4 <= len(data):
        size = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        if size == 0:
            break
        if pos + size > len(data):
            raise ValueError("truncated LZ4 block")
        out += lz4_block_decompress(data[pos:pos + size])
        pos += size
    return bytes(out)


def lz4_legacy_literal_encode(data: bytes, block_size: int = 8 * 1024 * 1024) -> bytes:
    """Encode as LZ4 legacy with literal-only blocks.

    This is a valid LZ4 block stream (a final literal-only sequence): it trades
    a little size for needing no compressor. The stock Raphael bootloader and
    kernel's LZ4 legacy decoder both accept it.
    """
    if not data:
        raise ValueError("empty ramdisk")
    out = bytearray(LZ4_LEGACY_MAGIC)
    for off in range(0, len(data), block_size):
        raw = data[off:off + block_size]
        token = bytearray()
        n = len(raw)
        if n >= 15:
            token.append(0xF0)
            rest = n - 15
            while rest >= 255:
                token.append(255)
                rest -= 255
            token.append(rest)
        else:
            token.append(n << 4)
        block = bytes(token) + raw
        out += struct.pack("<I", len(block))
        out += block
    return bytes(out)


def align(x: int, page: int) -> int:
    return (x + page - 1) & ~(page - 1)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kernel", type=Path, required=True, help="artifact kernel directory")
    ap.add_argument("--header", type=Path, required=True, help="base64 encoded 4096-byte original header")
    ap.add_argument("--init-boot", type=Path, required=True, help="official shared init_boot.img (v4)")
    ap.add_argument("--ramdisk-lz4", type=Path,
                    help="use this already-compressed LZ4-legacy ramdisk instead of init_boot's ramdisk")
    ap.add_argument("--ramdisk-zstd", type=Path,
                    help="use this already-compressed zstd ramdisk instead of init_boot's ramdisk")
    ap.add_argument("--zstd-ramdisk", action="store_true",
                    help="compress the official Denial cpio as a zstd frame (needs zstd in PATH)")
    ap.add_argument("--rndis-ramdisk", action="store_true",
                    help="patch the official init to expose RNDIS with Windows-compatible class IDs")
    ap.add_argument("--gzip-ramdisk", action="store_true",
                    help="compress the official Denial cpio as gzip instead of keeping its LZ4 frame")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tail", type=Path)
    ap.add_argument("--max-bytes", type=int, default=128 * 1024 * 1024)
    ap.add_argument("--cmdline", default="console=tty0 earlycon=msm_geni_serial,0xa90000")
    ap.add_argument("--keep-cmdline", action="store_true", help="keep the header's original cmdline")
    ap.add_argument("--keep-header-addrs", action="store_true",
                    help="keep kernel/ramdisk/tags addresses from the supplied header instead of using the compact layout")
    args = ap.parse_args()

    header = bytearray(base64.b64decode(args.header.read_text(encoding="ascii").strip()))
    if len(header) != 4096 or header[:8] != b"ANDROID!":
        raise SystemExit("bad preserved boot header")
    if struct.unpack_from("<I", header, 36)[0] != 4096:
        raise SystemExit("the preserved header is not page size 4096")
    if header[48:64].split(b"\0", 1)[0] not in (b"raphael", b""):
        raise SystemExit("the preserved header is not for raphael")

    kernel = (args.kernel / "Image.gz-dtb").read_bytes()
    if kernel[:2] != b"\x1f\x8b":
        raise SystemExit("Image.gz-dtb is not gzip")
    dtb = (args.kernel / "sm8150-xiaomi-raphael.dtb").read_bytes()
    if dtb[:4] != b"\xd0\x0d\xfe\xed":
        raise SystemExit("kernel DTB has no FDT magic")
    if dtb not in kernel[-len(dtb):]:
        raise SystemExit("Image.gz-dtb does not end in the built Raphael DTB")
    release = (args.kernel / "kernel-release.txt").read_text().strip()

    init = args.init_boot.read_bytes()
    if init[:8] != b"ANDROID!" or struct.unpack_from("<I", init, 40)[0] != 4:
        raise SystemExit("expected official boot header v4 init_boot.img")
    ramdisk_size = struct.unpack_from("<I", init, 12)[0]
    ramdisk_lz4 = init[4096:4096 + ramdisk_size]
    if args.ramdisk_lz4 is not None:
        ramdisk_lz4 = args.ramdisk_lz4.read_bytes()
    cpio = lz4_legacy_decompress(ramdisk_lz4)
    if cpio[:6] not in (b"070701", b"070702"):
        raise SystemExit("early userspace is not a newc cpio archive")
    if args.rndis_ramdisk:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
        from patch_denial_init import patch_bytes
        cpio = patch_bytes(cpio)
    # Keep the exact LZ4-legacy frame from the official init_boot. The
    # bootloader's LZ4 parser is stricter than a generic decoder, and this is
    # the already-published frame that Denial ships for its boot ramdisk.
    ramdisk = ramdisk_lz4
    if args.gzip_ramdisk:
        ramdisk = gzip.compress(cpio, compresslevel=9, mtime=0)
    if args.ramdisk_zstd is not None:
        ramdisk = args.ramdisk_zstd.read_bytes()
        if ramdisk[:4] != b"\x28\xb5\x2f\xfd":
            raise SystemExit("--ramdisk-zstd is not a standard zstd frame")
    if args.zstd_ramdisk:
        ramdisk = subprocess.run(
            ["zstd", "-q", "-19", "-T0", "-c"], input=cpio, stdout=subprocess.PIPE, check=True
        ).stdout
        if ramdisk[:4] != b"\x28\xb5\x2f\xfd":
            raise SystemExit("zstd did not produce a standard frame")

    page = 4096
    ksize = len(kernel)
    rsize = len(ramdisk)
    struct.pack_into("<I", header, 8, ksize)
    struct.pack_into("<I", header, 16, rsize)
    struct.pack_into("<I", header, 24, 0)  # no second stage
    if not args.keep_header_addrs:
        kernel_addr = struct.unpack_from("<I", header, 12)[0]
        struct.pack_into("<I", header, 20, kernel_addr + align(ksize, page))
    if not args.keep_cmdline:
        cmd = args.cmdline.encode("utf-8")
        if len(cmd) >= 512:
            raise SystemExit("cmdline is longer than the v0 header allows")
        header[64:64 + 512] = cmd + b"\0" * (512 - len(cmd))

    image = bytearray(header)
    image += kernel + b"\0" * (align(ksize, page) - ksize)
    image += ramdisk + b"\0" * (align(rsize, page) - rsize)
    if args.tail is not None:
        tail = args.tail.read_bytes()
        if struct.unpack_from("<I", tail, 1024)[0] != 0xE0F5E1E2:
            raise SystemExit("tail is not an erofs filesystem (magic at offset 1024)")
        # For v0, the init's tail_offset() computes exactly this page-aligned end.
        if len(image) % 4096:
            raise SystemExit("boot payload is not page aligned before the tail")
        image += tail
    if len(image) > args.max_bytes:
        raise SystemExit(
            f"boot image is {len(image)} bytes; the raphael boot partition is {args.max_bytes} bytes"
        )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(image)
    print(f"release: {release}")
    print(f"wrote: {args.out}")
    print(f"size: {len(image)} / {args.max_bytes} bytes ({len(image) * 100.0 / args.max_bytes:.1f}%)")
    print(f"kernel payload: {ksize} bytes; LZ4-legacy early ramdisk: {rsize} bytes; cpio: {len(cpio)} bytes")
    print(f"tail: {'yes, ' + str(len(args.tail.read_bytes())) + ' bytes' if args.tail else 'none'}")
    print(f"sha256: {hashlib.sha256(image).hexdigest()}")


if __name__ == "__main__":
    main()
