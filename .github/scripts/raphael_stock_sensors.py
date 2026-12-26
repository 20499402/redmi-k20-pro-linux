#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Stage Raphael's stock ADSP sensor configuration without writing stock data.

Adapted from Phonewave's /usr/lib/hexagonrpcd/stock-sensors (Denial 0.6.14).
The shared helper reads logical vendor_a/vendor_b/odm_* partitions inside a
dynamic super partition. Raphael instead uses fixed vendor and persist GPT
partitions and has no separate usable odm sensor tree. This copy mounts only
those fixed partitions read-only and puts the stock files in the directory
served to hexagonrpcd. It does not alter the stock partitions.
"""
import os
import shutil
import subprocess
import sys
import tempfile

TAIL = os.path.join("/usr/lib/modules", os.uname().release)
SSCREGISTRYGEN = "/usr/lib/hexagonrpcd/sscregistrygen"


def device(candidates, what):
    for path in candidates:
        if os.path.exists(path):
            return os.path.realpath(path)
    sys.exit(f"raphael-stock-sensors: no block device for {what}: {candidates}")


def registry_request():
    """The platform and SoC id the tail asks a registry to be generated for."""
    try:
        text = open(os.path.join(TAIL, "hexagonrpcd/registry.conf")).read()
    except OSError:
        return None
    values = {}
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        key, sep, value = line.partition("=")
        if not sep:
            sys.exit("stock-sensors: hexagonrpcd/registry.conf needs key=value lines")
        values[key.strip()] = value.strip()
    if not values.get("platform") or not values.get("soc_id"):
        sys.exit("stock-sensors: hexagonrpcd/registry.conf needs platform= and soc_id=")
    return values["platform"], values["soc_id"]


def stage_socinfo(out):
    """The soc0 files the ADSP reads: the kernel's, then the tail's over them."""
    dest = os.path.join(out, "socinfo")
    os.makedirs(dest, exist_ok=True)
    for name in ("soc_id", "revision"):
        try:
            shutil.copyfile(os.path.join("/sys/devices/soc0", name),
                            os.path.join(dest, name))
        except OSError:
            pass
    overlay = os.path.join(TAIL, "hexagonrpcd/socinfo")
    if os.path.isdir(overlay):
        shutil.copytree(overlay, dest, dirs_exist_ok=True)


def mounted_at(device_path):
    """Where the whole filesystem on device_path is already mounted, or None."""
    rdev = os.stat(device_path).st_rdev
    wanted = f"{os.major(rdev)}:{os.minor(rdev)}"
    with open("/proc/self/mountinfo") as f:
        for line in f:
            fields = line.split()
            if fields[2] == wanted and fields[3] == "/":
                return fields[4].replace("\\040", " ")
    return None


def stage(out):
    vendor_dev = device([
        "/dev/disk/by-partlabel/vendor",
        "/dev/disk/by-name/vendor",
        "/dev/block/by-name/vendor",
    ], "vendor")
    persist_dev = device([
        "/dev/disk/by-partlabel/persist",
        "/dev/disk/by-name/persist",
        "/dev/block/by-name/persist",
    ], "persist")
    with tempfile.TemporaryDirectory() as work:
        mounted = []
        try:
            vendor = os.path.join(work, "vendor")
            os.mkdir(vendor)
            # noload: never replay stock filesystems' journals.
            subprocess.run(["mount", "-o", "ro,noload", vendor_dev, vendor], check=True)
            mounted.append(vendor)
            if not os.path.isdir(os.path.join(vendor, "etc/sensors/config")):
                sys.exit("raphael-stock-sensors: vendor has no etc/sensors/config")

            persist = mounted_at(persist_dev)
            if persist is None:
                persist = os.path.join(work, "persist")
                os.mkdir(persist)
                subprocess.run(["mount", "-o", "ro,noload", persist_dev, persist], check=True)
                mounted.append(persist)

            os.makedirs(out, mode=0o700, exist_ok=True)
            for entry in os.listdir(out):
                path = os.path.join(out, entry)
                shutil.rmtree(path) if os.path.isdir(path) else os.remove(path)
            sensors = os.path.join(out, "sensors")
            shutil.copytree(os.path.join(vendor, "etc/sensors/config"),
                            os.path.join(sensors, "config"))
            shutil.copyfile(os.path.join(vendor, "etc/sensors/sns_reg_config"),
                            os.path.join(sensors, "sns_reg.conf"))

            registry = os.path.join(sensors, "registry")
            request = registry_request()
            if request is None:
                shutil.copytree(os.path.join(persist, "sensors/registry/registry"), registry)
            else:
                # Keeps the upstream helper's optional generated-registry path.
                if not os.access(SSCREGISTRYGEN, os.X_OK):
                    sys.exit(f"stock-sensors: {SSCREGISTRYGEN} is missing")
                os.mkdir(registry)
                subprocess.run([SSCREGISTRYGEN, "-p", request[0], "-s", request[1],
                                os.path.join(sensors, "config"), registry], check=True)
                if not os.listdir(registry):
                    sys.exit("stock-sensors: sscregistrygen generated no registry entries")

            factory = os.path.join(persist, "sensors/registry/factory_data")
            if os.path.isdir(factory):
                shutil.copytree(factory, os.path.join(registry, "factory_data"))
            stage_socinfo(out)
            # This tree's vendor image contains an odm subtree, not a partition.
            for base in (vendor, os.path.join(vendor, "odm")):
                for name in ("sensors", "sensor"):
                    odm = os.path.join(base, "etc", name, "config")
                    if os.path.isdir(odm):
                        shutil.copytree(odm, os.path.join(out, "odm", name, "config"))
            os.mkdir(os.path.join(out, "dsp"))
        finally:
            for path in reversed(mounted):
                subprocess.run(["umount", path], check=False)
    print("raphael-stock-sensors: staged fixed vendor and persist as read-only")


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: raphael-stock-sensors DIR")
    stage(sys.argv[1])


if __name__ == "__main__":
    main()
