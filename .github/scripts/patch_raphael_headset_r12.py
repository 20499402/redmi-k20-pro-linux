#!/usr/bin/env python3
"""r12 headset stability fixes for GengWei1997/linux raphael-v7.4.0 d7b78c3.

Evidence on device (2027-01-02, repeated headphone plug/unplug):
  qcom,slim-ngd-ctrl: SLIM SAT: Rcvd master capability (20x burst)
  wcd934x-codec: wcd934x_mbhc_get_result_params: Impedance detect ramp error, c1=3, x1=0x0
  wcd934x-codec: impedance on HPH_R = 0(ohms) / MONO plug type detected
  wcd934x-codec: overflow error on RX port 0, value 1/5
  wcd934x-codec: Port Closed RX port 0/1

Two kernel-side fixes, no user-space volume/quality changes:
  1. sound/soc/codecs/wcd934x.c: retry the MBHC impedance ramp up to 4 times
     when ADC returns x1=0, avoiding false 0 ohms / MONO plug classification.
  2. sound/soc/codecs/wcd934x.c: raise the SLIM RX/TX port watermark from
     12 to 15 bytes for extra FIFO headroom against bus wake-up jitter.

r12b (2027-01-02): REVERTED the qcom-ngd-ctrl.c autosuspend change.  Removing
pm_runtime_use_autosuspend() / pm_runtime_set_autosuspend_delay(100) caused
"capability exchange timed-out" every second from boot 10.88s onward, so
WCD934x never enumerated and audio was completely dead.  A/B verified on the
device: r9 (upstream PM) = 0 timeouts + "SLIM SAT: Rcvd master capability";
r13/r12 = 100+ timeouts and no sound.  Keep upstream SLIMbus PM untouched.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent if "--assets" not in __import__("sys").argv else Path.cwd()

NGD = Path("drivers/slimbus/qcom-ngd-ctrl.c")
WCD = Path("sound/soc/codecs/wcd934x.c")


def read(p: Path) -> str:
    # open() with newline="" is Python 3.10 compatible; Path.read_text(newline=...)
    # was only added in Python 3.13 and fails on the Ubuntu Actions runner.
    with p.open("r", encoding="utf-8", newline="") as f:
        return f.read()


def write(p: Path, s: str) -> None:
    with p.open("w", encoding="utf-8", newline="") as f:
        f.write(s)


def replace_once(s: str, old: str, new: str, label: str) -> str:
    if s.count(old) != 1:
        raise SystemExit(f"FAIL: {label}: expected 1 match, got {s.count(old)}")
    return s.replace(old, new, 1)


WM_OLD = (
    "#define WCD934X_SLIM_WATER_MARK_VAL \\\n"
    "\t((SLAVE_PORT_WATER_MARK_12BYTES << SLAVE_PORT_WATER_MARK_SHIFT) | \\\n"
    "\t (SLAVE_PORT_ENABLE))\n"
)
WM_NEW = (
    "#define WCD934X_SLIM_WATER_MARK_VAL \\\n"
    "\t((SLAVE_PORT_WATER_MARK_15BYTES << SLAVE_PORT_WATER_MARK_SHIFT) | \\\n"
    "\t (SLAVE_PORT_ENABLE))\n"
)

DECL_OLD = "\tint i;\n\tint val, val1;\n\ts16 c1;\n\ts32 x1, d1;\n"
DECL_NEW = "\tint i, retry;\n\tint val, val1;\n\ts16 c1;\n\ts32 x1, d1;\n"

ZDET_OLD = (
    "\tregmap_update_bits(wcd934x->regmap, WCD934X_ANA_MBHC_ZDET, 0x20, 0x20);\n"
    "\tfor (i = 0; i < WCD934X_ZDET_NUM_MEASUREMENTS; i++) {\n"
    "\t\tregmap_read(wcd934x->regmap, WCD934X_ANA_MBHC_RESULT_2, &val);\n"
    "\t\tif (val & 0x80)\n"
    "\t\t\tbreak;\n"
    "\t}\n"
    "\tval = val << 0x8;\n"
    "\tregmap_read(wcd934x->regmap, WCD934X_ANA_MBHC_RESULT_1, &val1);\n"
    "\tval |= val1;\n"
    "\tregmap_update_bits(wcd934x->regmap, WCD934X_ANA_MBHC_ZDET, 0x20, 0x00);\n"
    "\tx1 = WCD934X_MBHC_GET_X1(val);\n"
    "\tc1 = WCD934X_MBHC_GET_C1(val);\n"
    "\t/* If ramp is not complete, give additional 5ms */\n"
    "\tif ((c1 < 2) && x1)\n"
    "\t\tusleep_range(5000, 5050);\n"
    "\n"
    "\tif (!c1 || !x1) {\n"
    "\t\tdev_err(wcd934x->dev, \"%s: Impedance detect ramp error, c1=%d, x1=0x%x\\n\",\n"
    "\t\t\t__func__, c1, x1);\n"
    "\t\tgoto ramp_down;\n"
    "\t}\n"
)
ZDET_NEW = (
    "\t/*\n"
    "\t * A jack interrupt can land while SLIMbus is re-negotiating and\n"
    "\t * RX_BIAS / MBHC ramp has not settled, yielding c1>=2 with x1=0.\n"
    "\t * Retry the ramp before treating that as 0 ohms / MONO plug.\n"
    "\t */\n"
    "\tfor (retry = 0; retry < 4; retry++) {\n"
    "\t\tregmap_update_bits(wcd934x->regmap, WCD934X_ANA_MBHC_ZDET, 0x20, 0x20);\n"
    "\t\tfor (i = 0; i < WCD934X_ZDET_NUM_MEASUREMENTS; i++) {\n"
    "\t\t\tregmap_read(wcd934x->regmap, WCD934X_ANA_MBHC_RESULT_2, &val);\n"
    "\t\t\tif (val & 0x80)\n"
    "\t\t\t\tbreak;\n"
    "\t\t}\n"
    "\t\tval = val << 0x8;\n"
    "\t\tregmap_read(wcd934x->regmap, WCD934X_ANA_MBHC_RESULT_1, &val1);\n"
    "\t\tval |= val1;\n"
    "\t\tregmap_update_bits(wcd934x->regmap, WCD934X_ANA_MBHC_ZDET, 0x20, 0x00);\n"
    "\t\tx1 = WCD934X_MBHC_GET_X1(val);\n"
    "\t\tc1 = WCD934X_MBHC_GET_C1(val);\n"
    "\t\t/* If ramp is not complete, give additional 5ms */\n"
    "\t\tif ((c1 < 2) && x1)\n"
    "\t\t\tusleep_range(5000, 5050);\n"
    "\t\tif (c1 && x1)\n"
    "\t\t\tbreak;\n"
    "\t\tusleep_range(5000, 5050);\n"
    "\t}\n"
    "\n"
    "\tif (!c1 || !x1) {\n"
    "\t\tdev_err(wcd934x->dev, \"%s: Impedance detect ramp error, c1=%d, x1=0x%x\\n\",\n"
    "\t\t\t__func__, c1, x1);\n"
    "\t\tgoto ramp_down;\n"
    "\t}\n"
)


def main() -> None:
    # r12b: leave drivers/slimbus/qcom-ngd-ctrl.c at upstream PM settings.
    ngd = read(NGD)
    assert "pm_runtime_set_autosuspend_delay(dev, 100);" in ngd
    assert "pm_runtime_get_noresume(dev);" in ngd

    wcd = read(WCD)
    wcd = replace_once(wcd, WM_OLD, WM_NEW, "watermark")
    wcd = replace_once(wcd, DECL_OLD, DECL_NEW, "retry declaration")
    wcd = replace_once(wcd, ZDET_OLD, ZDET_NEW, "zdet retry")
    assert "SLAVE_PORT_WATER_MARK_15BYTES << SLAVE_PORT_WATER_MARK_SHIFT" in wcd
    assert "for (retry = 0; retry < 4; retry++)" in wcd
    assert "Impedance detect ramp error" in wcd
    write(WCD, wcd)

    print("r12b-headset patch applied cleanly")


if __name__ == "__main__":
    main()
