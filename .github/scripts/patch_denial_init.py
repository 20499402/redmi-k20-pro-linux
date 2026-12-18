#!/usr/bin/env python3
"""Patch the Denial early /init gadget declaration and rebuild a newc cpio.

Only a file payload and its c_filesize field change.  Metadata is copied
verbatim from the official init_boot ramdisk so boot-time behavior is
otherwise identical.
"""
import argparse
from pathlib import Path


def parse(data: bytes):
    off = 0
    entries = []
    while True:
        if data[off:off + 6] not in (b"070701", b"070702"):
            raise SystemExit(f"bad newc magic at {off:#x}")
        fields = [int(data[off + 6 + i * 8:off + 6 + (i + 1) * 8], 16) for i in range(13)]
        namesize = fields[11]
        name_start = off + 110
        name = data[name_start:name_start + namesize - 1].decode()
        data_start = (name_start + namesize + 3) & ~3
        payload = data[data_start:data_start + fields[6]]
        next_off = (data_start + fields[6] + 3) & ~3
        entries.append((fields[:6] + fields[7:], payload))
        if name == "TRAILER!!!":
            if next_off != len(data):
                raise SystemExit(f"trailing data after trailer: {len(data) - next_off}")
            return entries
        off = next_off


def patch_bytes(data: bytes) -> bytes:
    out = bytearray()
    off = 0
    changed_init = False
    while True:
        if data[off:off + 6] not in (b"070701", b"070702"):
            raise SystemExit(f"bad newc magic at {off:#x}")
        fields = [int(data[off + 6 + i * 8:off + 6 + (i + 1) * 8], 16) for i in range(13)]
        namesize = fields[11]
        name_start = off + 110
        name = data[name_start:name_start + namesize - 1].decode()
        data_start = (name_start + namesize + 3) & ~3
        payload = data[data_start:data_start + fields[6]]
        next_off = (data_start + fields[6] + 3) & ~3
        if name == "init":
            old = payload
            if old.count(b"ecm.usb0") != 6:
                raise SystemExit(f"unexpected ecm.usb0 occurrence count: {old.count(b'ecm.usb0')}")
            payload = old.replace(b"ecm.usb0", b"rndis.usb0")
            payload = payload.replace(b"ACM serial + rndis network", b"ACM serial + RNDIS network")
            needle = b"echo $host_addr > $g/functions/rndis.usb0/host_addr"
            if payload.count(needle) != 1:
                raise SystemExit("RNDIS host_addr line not found exactly once")
            # The kernel's f_rndis defaults are the CDC Ethernet class IDs.
            # Set the wireless-controller / RNDIS class that Windows's
            # wceisvista.inf's generic USB\Class_E0&SubClass_01&Prot_03
            # driver entry matches (as Android's RNDIS gadget setup does).
            ids = (
                b"echo e0 > $g/functions/rndis.usb0/class\n"
                b"echo 01 > $g/functions/rndis.usb0/subclass\n"
                b"echo 03 > $g/functions/rndis.usb0/protocol\n"
            )
            payload = payload.replace(needle, ids + needle)
            changed_init = True
            fields[6] = len(payload)
        header = b"070701" + b"".join(f"{v:08x}".encode() for v in fields)
        out += header
        out += name.encode() + b"\0"
        out += b"\0" * ((-len(out)) & 3)
        out += payload
        out += b"\0" * ((-len(out)) & 3)
        if name == "TRAILER!!!":
            break
        off = next_off
    if not changed_init:
        raise SystemExit("init entry not found")
    print(f"patched cpio: {len(out)} bytes (source cpio {len(data)})")
    print("replacements: ecm.usb0 -> rndis.usb0 (6 occurrences)")
    print("RNDIS class/subclass/protocol: 0xe0 / 0x01 / 0x03")
    return bytes(out)


def rebuild(src: Path, dst: Path):
    out = patch_bytes(src.read_bytes())
    dst.write_bytes(out)
    print(f"wrote {dst}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("destination", type=Path)
    args = ap.parse_args()
    rebuild(args.source, args.destination)
