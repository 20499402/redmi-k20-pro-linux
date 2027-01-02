#!/usr/bin/env python3
"""r11-M2: bring Raphael image sensor entities into the 7.4 CAMSS graph.

Run from the kernel source root:
    python3 <builder>/.github/scripts/patch_raphael_camss_m2.py \
        --assets <builder>/.github/raphael-m2

Prerequisite: the r11-M1 patch has already added sm8150_resources,
CAMSS_8150, the qcom,sm8150-camss of_match and the camss DT node.
"""
import argparse
import shutil
import sys
from pathlib import Path

AP = argparse.ArgumentParser()
AP.add_argument("--assets", required=True)
A = AP.parse_args()
ASSETS = Path(A.assets)

C_DIR = Path("drivers/media/i2c")
CCI = Path("drivers/i2c/busses/i2c-qcom-cci.c")
KCONFIG = C_DIR / "Kconfig"
MAKEFILE = C_DIR / "Makefile"
DTS_DIR = Path("arch/arm64/boot/dts/qcom")
BOARD = DTS_DIR / "sm8150-xiaomi-raphael.dts"
DTSI = DTS_DIR / "sm8150-xiaomi-raphael-camera-m2.dtsi"
CAMSS = Path("drivers/media/platform/qcom/camss/camss.c")


def read(p):
    return p.read_bytes().decode("utf-8")


def write(p, s):
    p.write_bytes(s.encode("utf-8"))  # force LF, never CRLF


def replace_once(s, old, new, what):
    if old not in s:
        raise SystemExit("ANCHOR NOT FOUND: " + what)
    if s.count(old) != 1:
        raise SystemExit("ANCHOR NOT UNIQUE: " + what)
    return s.replace(old, new, 1)


assert CAMSS.is_file() and BOARD.is_file() and CCI.is_file(), "wrong working directory"
# M1 must already be there: M2 only adds the I2C side of the graph.
assert '"qcom,sm8150-camss"' in read(CAMSS), "M1 CAMSS dt_match missing"
assert "sm8150-xiaomi-raphael-camera-m1.dtsi" in read(BOARD), "M1 DTS include missing"

# --- 1. driver sources ---------------------------------------------------
for name in ("raphael-sensor-core.c", "raphael-sensor-tables.c",
             "raphael-sensor.h", "dw9763.c"):
    shutil.copyfile(ASSETS / name, C_DIR / name)
    print("NEW FILE", C_DIR / name)

# --- 2. Kconfig / Makefile ----------------------------------------------
KCFG = """config VIDEO_RAPHAEL_SENSORS
\ttristate "Xiaomi Raphael image sensor modules"
\tdepends on GPIOLIB
\tselect V4L2_CCI_I2C
\thelp
\t  V4L2 RAW10 sensor support for the IMX586, OV8856, S5K3L6 and
\t  S5K3T2 camera modules found in Xiaomi Raphael. The module is
\t  named raphael-sensors.

config VIDEO_DW9763
\ttristate "DW9763 lens voice coil support"
\tselect V4L2_CCI_I2C
\thelp
\t  V4L2 lens actuator driver for the DW9763 voice coil.

"""
s = read(KCONFIG)
if "config VIDEO_RAPHAEL_SENSORS" not in s:
    # There are several `endmenu` lines; the last one closes the I2C menu
    # and is immediately followed by `endif # VIDEO_DEV`.
    s = replace_once(s, "\nendmenu\n\nendif # VIDEO_DEV",
                     "\n" + KCFG + "endmenu\n\nendif # VIDEO_DEV",
                     "Kconfig last endmenu")
    write(KCONFIG, s)

s = read(MAKEFILE)
line = "raphael-sensors-objs := raphael-sensor-core.o raphael-sensor-tables.o\n"
if "raphael-sensors-objs" not in s:
    if not s.endswith("\n"):
        s += "\n"
    s += ("obj-$(CONFIG_VIDEO_DW9763) += dw9763.o\n"
          + line
          + "obj-$(CONFIG_VIDEO_RAPHAEL_SENSORS) += raphael-sensors.o\n")
    write(MAKEFILE, s)

# --- 3. CCI 16-bit register address reads (02-cci, adapted to 7.4) -------
s = read(CCI)
if "cci_i2c_read_reg16" not in s:
    s = replace_once(
        s,
        "#define CCI_I2C_SET_PARAM\t1\n#define CCI_I2C_REPORT\t\t8\n"
        "#define CCI_I2C_WRITE\t\t9\n#define CCI_I2C_READ\t\t10\n",
        "#define CCI_I2C_SET_PARAM\t1\n#define CCI_I2C_LOCK\t\t6\n"
        "#define CCI_I2C_UNLOCK\t\t7\n#define CCI_I2C_REPORT\t\t8\n"
        "#define CCI_I2C_WRITE\t\t9\n#define CCI_I2C_READ\t\t10\n"
        "#define CCI_I2C_WRITE_DISABLE_P\t11\n",
        "CCI command macros")

    OLD_READ = """static int cci_i2c_read(struct cci *cci, u16 master,
\t\t\tu16 addr, u8 *buf, u16 len)
{
\tu32 val, words_read, words_exp;
\tu8 queue = QUEUE_1;
\tint i, index = 0, ret;
\tbool first = true;

\t/*
\t * Call validate queue to make sure queue is empty before starting.
\t * This is to avoid overflow / underflow of queue.
\t */
\tret = cci_validate_queue(cci, master, queue);
\tif (ret < 0)
\t\treturn ret;

\tval = CCI_I2C_SET_PARAM | (addr & 0x7f) << 4;
\twritel(val, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));

\tval = CCI_I2C_READ | len << 4;
\twritel(val, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));

\tret = cci_run_queue(cci, master, queue);
\tif (ret < 0)
\t\treturn ret;

\twords_read = readl(cci->base + CCI_I2C_Mm_READ_BUF_LEVEL(master));
\twords_exp = len / 4 + 1;
\tif (words_read != words_exp) {
\t\tdev_err(cci->dev, "words read = %d, words expected = %d\\n",
\t\t\twords_read, words_exp);
\t\treturn -EIO;
\t}

\tdo {
\t\tval = readl(cci->base + CCI_I2C_Mm_READ_DATA(master));

\t\tfor (i = 0; i < 4 && index < len; i++) {
\t\t\tif (first) {
\t\t\t\t/* The LS byte of this register represents the
\t\t\t\t * first byte read from the slave during a read
\t\t\t\t * access.
\t\t\t\t */
\t\t\t\tfirst = false;
\t\t\t\tcontinue;
\t\t\t}
\t\t\tbuf[index++] = (val >> (i * 8)) & 0xff;
\t\t}
\t} while (--words_read);

\treturn 0;
}
"""
    NEW_READ = """static int cci_i2c_read_data(struct cci *cci, u16 master, u8 *buf, u16 len)
{
\tu32 val, words_read, words_exp;
\tint i, index = 0;
\tbool first = true;

\twords_read = readl(cci->base + CCI_I2C_Mm_READ_BUF_LEVEL(master));
\twords_exp = len / 4 + 1;
\tif (words_read != words_exp) {
\t\tdev_err(cci->dev, "words read = %d, words expected = %d\\n",
\t\t\twords_read, words_exp);
\t\treturn -EIO;
\t}

\tdo {
\t\tval = readl(cci->base + CCI_I2C_Mm_READ_DATA(master));

\t\tfor (i = 0; i < 4 && index < len; i++) {
\t\t\tif (first) {
\t\t\t\t/* The LS byte of this register represents the
\t\t\t\t * first byte read from the slave during a read
\t\t\t\t * access.
\t\t\t\t */
\t\t\t\tfirst = false;
\t\t\t\tcontinue;
\t\t\t}
\t\t\tbuf[index++] = (val >> (i * 8)) & 0xff;
\t\t}
\t} while (--words_read);

\treturn 0;
}

static int cci_i2c_read(struct cci *cci, u16 master,
\t\t\tu16 addr, u8 *buf, u16 len)
{
\tu8 queue = QUEUE_1;
\tu32 val;
\tint ret;

\t/*
\t * Call validate queue to make sure queue is empty before starting.
\t * This is to avoid overflow / underflow of queue.
\t */
\tret = cci_validate_queue(cci, master, queue);
\tif (ret < 0)
\t\treturn ret;

\tval = CCI_I2C_SET_PARAM | (addr & 0x7f) << 4;
\twritel(val, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));

\tval = CCI_I2C_READ | len << 4;
\twritel(val, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));

\tret = cci_run_queue(cci, master, queue);
\tif (ret < 0)
\t\treturn ret;

\treturn cci_i2c_read_data(cci, master, buf, len);
}

/* Combine a 16-bit register address write with the following read in one
 * hardware queue: the CCI has no repeated-start otherwise.
 */
static int cci_i2c_read_reg16(struct cci *cci, u16 master,
\t\t\t      const struct i2c_msg *write, struct i2c_msg *read)
{
\tconst u8 queue = QUEUE_1;
\tu32 val;
\tint ret;

\t/* SET_PARAM, LOCK, WRITE_DISABLE_P, READ and UNLOCK. */
\tif (cci->data->queue_size[queue] < 5)
\t\treturn -EOPNOTSUPP;

\tret = cci_validate_queue(cci, master, queue);
\tif (ret < 0)
\t\treturn ret;

\tval = CCI_I2C_SET_PARAM | (write->addr & 0x7f) << 4;
\twritel(val, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));
\twritel(CCI_I2C_LOCK, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));

\t/* The two address bytes are sent in the order supplied by the client. */
\tval = CCI_I2C_WRITE_DISABLE_P | write->len << 4 |
\t      write->buf[0] << 8 | write->buf[1] << 16;
\twritel(val, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));
\twritel(CCI_I2C_READ | read->len << 4,
\t       cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));
\twritel(CCI_I2C_UNLOCK, cci->base + CCI_I2C_Mm_Qn_LOAD_DATA(master, queue));

\tret = cci_run_queue(cci, master, queue);
\tif (ret < 0)
\t\treturn ret;

\treturn cci_i2c_read_data(cci, master, read->buf, read->len);
}
"""
    s = replace_once(s, OLD_READ, NEW_READ, "cci_i2c_read")

    XFER_OLD = """\tif (ret < 0)
\t\tgoto err;

\tfor (i = 0; i < num; i++) {
"""
    XFER_NEW = """\tif (ret < 0)
\t\tgoto err;

\tif (num == 2 && msgs[0].flags == 0 &&
\t    msgs[1].flags == I2C_M_RD &&
\t    msgs[0].addr == msgs[1].addr &&
\t    msgs[0].len == 2 && msgs[1].len &&
\t    msgs[1].len <= cci->data->quirks.max_read_len) {
\t\tret = cci_i2c_read_reg16(cci, cci_master->master,
\t\t\t\t\t &msgs[0], &msgs[1]);
\t\tif (!ret)
\t\t\tret = num;
\t\tgoto err;
\t}

\tfor (i = 0; i < num; i++) {
"""
    s = replace_once(s, XFER_OLD, XFER_NEW, "cci_xfer")
    write(CCI, s)

# --- 4. board DTS include + the M2 DTSI ---------------------------------
shutil.copyfile(ASSETS / DTSI.name, DTSI)
print("NEW FILE", DTSI)

s = read(BOARD)
inc = '#include "sm8150-xiaomi-raphael-camera-m2.dtsi"'
if inc not in s:
    anchor = '#include "sm8150-xiaomi-raphael-camera-m1.dtsi"\n'
    s = replace_once(s, anchor, anchor + inc + "\n", "board DTS M1 include")
    write(BOARD, s)

# --- 5. post-conditions --------------------------------------------------
checks = [
    ((C_DIR / "raphael-sensor-core.c").is_file(), "sensor core missing"),
    ("MEDIA_ENT_F_CAM_SENSOR" in read(C_DIR / "raphael-sensor-core.c"),
     "sensor entity function missing"),
    ("v4l2_async_register_subdev_sensor" in read(C_DIR / "raphael-sensor-core.c"),
     "async sensor registration missing"),
    ("config VIDEO_RAPHAEL_SENSORS" in read(KCONFIG), "Kconfig entry missing"),
    ("raphael-sensors-objs" in read(MAKEFILE), "Makefile entry missing"),
    ("cci_i2c_read_reg16" in read(CCI), "CCI 16-bit read missing"),
    ("CCI_I2C_WRITE_DISABLE_P" in read(CCI), "CCI command macro missing"),
    ("qcom,sm8150-cci" in read(DTSI), "CCI node missing"),
    ("sony,imx586" in read(DTSI) and "samsung,s5k3t2" in read(DTSI),
     "sensor nodes missing"),
    ("camss_phy0_in" in read(DTSI) and "camss_phy3_in" in read(DTSI),
     "CAMSS endpoints missing"),
    (inc in read(BOARD), "board DTS include missing"),
    ('status = "disabled"' not in read(DTSI), "M2 DTSI still disabled"),
]
for ok, msg in checks:
    if not ok:
        raise SystemExit("M2-PORT FAILED: " + msg)
print("M2-PORT OK")
