#!/usr/bin/env python3
"""r11-M3: add Raphael popup front camera motor + AK09970 Hall interlock.

Applies on top of M1 (CAMSS) + M2 (sensors). Uses the mainline 7.1 modern
driver set (gpiod / pwm / hrtimer_setup / dev_err_probe), which compiles on
GengWei's 7.4 baseline without legacy downstream rewrites.
"""

import shutil
from pathlib import Path

import sys
ARGV = sys.argv
ASSETS = Path(ARGV[ARGV.index("--assets") + 1]) if "--assets" in ARGV else Path(__file__).resolve().parent
MISC = Path("drivers/misc")
I2C = Path("drivers/media/i2c")
DTS = Path("arch/arm64/boot/dts/qcom")
BOARD = DTS / "sm8150-xiaomi-raphael.dts"
M2DTSI = DTS / "sm8150-xiaomi-raphael-camera-m2.dtsi"
CONFIG = Path("arch/arm64/configs/sm8150-xiaomi-raphael.config")


def read(p: Path) -> str:
    with p.open("r", encoding="utf-8", newline="") as f:
        return f.read()


def write(p: Path, s: str) -> None:
    with p.open("w", encoding="utf-8", newline="") as f:
        f.write(s)


def replace_once(s: str, old: str, new: str, label: str) -> str:
    if s.count(old) != 1:
        raise SystemExit(f"FAIL: {label}: expected 1 match, got {s.count(old)}")
    return s.replace(old, new, 1)


KCFG = """config TI_DRV8846
\ttristate "TI DRV8846 Raphael popup camera motor"
\tdepends on OF && GPIOLIB && PWM
\tdepends on AKM09970 || !AKM09970
\thelp
\t  Drive the Raphael popup camera stepper motor using a PM8150L PWM
\t  clock and DRV8846 GPIO controls. Exposes /dev/drv8846_dev for
\t  userspace calibration and provides the popup interlock for V4L2
\t  front camera streaming.

config AKM09970
\ttristate "AK09970 Raphael popup camera Hall sensor"
\tdepends on I2C && GPIOLIB
\thelp
\t  Read the AK09970 Hall magnetic sensor on the Raphael popup camera.
\t  Exposes /dev/akm09970 for raw samples and poll notification.

"""


def main() -> None:
    # 1. headers and driver sources
    for src, dst in [
        ("drv8846.h", Path("include/linux/drv8846.h")),
        ("akm09970.h", Path("include/linux/akm09970.h")),
        ("uapi-drv8846.h", Path("include/uapi/misc/drv8846.h")),
        ("uapi-akm09970.h", Path("include/uapi/linux/akm09970.h")),
        ("drv8846.c", MISC / "drv8846.c"),
        ("akm09970.c", MISC / "akm09970.c"),
        ("sm8150-xiaomi-raphael-motor-hall.dtsi",
         DTS / "sm8150-xiaomi-raphael-motor-hall.dtsi"),
    ]:
        shutil.copyfile(ASSETS / src, dst)
        print("NEW FILE", dst)

    # 2. sensor core with popup interlock (replaces M2's 00-base version)
    shutil.copyfile(ASSETS / "raphael-sensor-core.c", I2C / "raphael-sensor-core.c")
    print("REPLACED", I2C / "raphael-sensor-core.c")

    # 3. drivers/misc/Kconfig + Makefile
    s = read(MISC / "Kconfig")
    if "config TI_DRV8846" not in s:
        anchor = 'source "drivers/misc/issei/Kconfig"\nendmenu'
        s = replace_once(s, anchor,
                         'source "drivers/misc/issei/Kconfig"\n\n' + KCFG + "endmenu",
                         "misc Kconfig endmenu")
        write(MISC / "Kconfig", s)

    s = read(MISC / "Makefile")
    if "CONFIG_TI_DRV8846" not in s:
        if not s.endswith("\n"):
            s += "\n"
        s += "obj-$(CONFIG_TI_DRV8846)\t\t+= drv8846.o\n"
        s += "obj-$(CONFIG_AKM09970)\t\t+= akm09970.o\n"
        write(MISC / "Makefile", s)

    # 4. make raphael-sensors aware of the optional drv8846 provider
    s = read(I2C / "Kconfig")
    if "depends on TI_DRV8846 || !TI_DRV8846" not in s:
        s = replace_once(s, "config VIDEO_RAPHAEL_SENSORS\n\ttristate \"Xiaomi Raphael image sensor modules\"\n\tdepends on GPIOLIB",
                         "config VIDEO_RAPHAEL_SENSORS\n\ttristate \"Xiaomi Raphael image sensor modules\"\n"
                         "\tdepends on GPIOLIB\n\tdepends on TI_DRV8846 || !TI_DRV8846\n"
                         "\tdepends on AKM09970 || !AKM09970",
                         "i2c Kconfig sensor depends")
        write(I2C / "Kconfig", s)

    # 5. kernel config
    s = read(CONFIG)
    if "CONFIG_TI_DRV8846=m" not in s:
        if not s.endswith("\n"):
            s += "\n"
        s += "CONFIG_TI_DRV8846=m\nCONFIG_AKM09970=m\n"
        write(CONFIG, s)

    # 6. board DTS include + front sensor popup-motor phandle
    s = read(BOARD)
    inc = '#include "sm8150-xiaomi-raphael-motor-hall.dtsi"'
    if inc not in s:
        anchor = '#include "sm8150-xiaomi-raphael-camera-m2.dtsi"\n'
        s = replace_once(s, anchor, anchor + inc + "\n", "board DTS motor include")
        write(BOARD, s)

    s = read(M2DTSI)
    if "popup-motor = <&popup_camera_motor>;" not in s:
        anchor = ('\t\t\tcamera@56 {\n'
                  '\t\t\t\tcompatible = "samsung,s5k3t2";')
        assert s.count(anchor) == 1, "front camera@56 anchor"
        start = s.index(anchor)
        end = s.index('\t\t\t\tstatus = "okay";', start)
        s = s[:end] + '\t\t\t\tpopup-motor = <&popup_camera_motor>;\n' + s[end:]
        write(M2DTSI, s)

    checks = [
        ((MISC / "drv8846.c").is_file(), "drv8846.c missing"),
        ((MISC / "akm09970.c").is_file(), "akm09970.c missing"),
        ((DTS / "sm8150-xiaomi-raphael-motor-hall.dtsi").is_file(), "motor DT missing"),
        ('popup-motor = <&popup_camera_motor>;' in read(M2DTSI), "popup phandle missing"),
        ("CONFIG_TI_DRV8846=m" in read(CONFIG), "drv8846 config missing"),
        ("CONFIG_AKM09970=m" in read(CONFIG), "akm09970 config missing"),
        ("drv8846_camera_open" in read(I2C / "raphael-sensor-core.c"), "interlock missing"),
        ("const struct v4l2_subdev_client_info *ci" in read(I2C / "raphael-sensor-core.c"),
         "7.4 set_fmt(ci) missing"),
    ]
    for ok, msg in checks:
        if not ok:
            raise SystemExit("FAIL: " + msg)
    print("r11-M3 popup motor patch applied cleanly")


if __name__ == "__main__":
    main()
