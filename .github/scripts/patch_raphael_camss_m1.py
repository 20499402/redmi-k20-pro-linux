#!/usr/bin/env python3
"""r11-M1: minimal SM8150 CAMSS port for the GengWei raphael-v7.4.0 kernel.

Run from the kernel source root (workflow working-directory: kernel-src), with
the repository checked out as ../builder. Five source files are touched:

  drivers/media/platform/qcom/camss/camss.h     enum CAMSS_8150
  drivers/media/platform/qcom/camss/camss.c     sm8150 resource arrays,
                                                sm8150_resources, dt_match
  drivers/media/platform/qcom/camss/camss-vfe.c add `case CAMSS_8150:` to the
                                                per-version switches in
                                                vfe_src_pad_code() and
                                                vfe_bpl_align_rdi() (r14c fix:
                                                without it every format op
                                                WARNs "Unsupported HW version"
                                                and returns code 0, so braun
                                                shot fails with -EINVAL)
  arch/arm64/boot/dts/qcom/sm8150-xiaomi-raphael.dts   include the new dtsi
  arch/arm64/boot/dts/qcom/sm8150-xiaomi-raphael-camera-m1.dtsi  (new)

The dtsi carries only the CAMSS node (no CCI, no sensor children, no ports):
7.4's camss_parse_ports() tolerates an empty graph and media_device_register()
is unconditional in camss_probe(), so a successful probe yields /dev/media*.
Sensor subdevs and braun's Cameras property are M2, deliberately out of scope.
"""
import argparse
import sys
from pathlib import Path


def fail(msg):
    print("M1-PORT FAIL: " + msg, file=sys.stderr)
    sys.exit(1)


def read(p):
    if not p.is_file():
        fail(f"missing {p}")
    return p.read_text(encoding="utf-8")


def write(p, text):
    # write_bytes keeps LF on a Windows host too
    p.write_bytes(text.encode("utf-8"))


def replace_once(text, old, new, what):
    if old not in text:
        fail(f"anchor not found: {what}")
    if text.count(old) != 1:
        fail(f"anchor not unique: {what}")
    return text.replace(old, new, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assets", default="../builder/.github/raphael-m1",
                    help="directory holding the M1 asset files")
    args = ap.parse_args()
    assets = Path(args.assets)
    frag = read(assets / "camss-sm8150-resources.cfrag")
    dtsi = read(assets / "sm8150-xiaomi-raphael-camera-m1.dtsi")

    h_path = Path("drivers/media/platform/qcom/camss/camss.h")
    c_path = Path("drivers/media/platform/qcom/camss/camss.c")
    dts_path = Path("arch/arm64/boot/dts/qcom/sm8150-xiaomi-raphael.dts")
    dtsi_path = Path("arch/arm64/boot/dts/qcom/sm8150-xiaomi-raphael-camera-m1.dtsi")

    h = read(h_path)
    c = read(c_path)
    dts = read(dts_path)

    if "CAMSS_8150" in h:
        fail("enum CAMSS_8150 already present (patch applied twice?)")
    h = replace_once(h, "\tCAMSS_6350,\n", "\tCAMSS_6350,\n\tCAMSS_8150,\n",
                     "camss_version enum")

    if '"qcom,sm8150-camss"' in c:
        fail("qcom,sm8150-camss already present in camss.c")
    c = replace_once(
        c, "static const struct camss_subdev_resources csiphy_res_8250[] = {",
        frag.rstrip() + "\n\nstatic const struct camss_subdev_resources csiphy_res_8250[] = {",
        "csiphy_res_8250 insertion point")

    sm8150_res = """static const struct camss_resources sm8150_resources = {
	.version = CAMSS_8150,
	.pd_name = "top",
	.csiphy_res = csiphy_res_8150,
	.csid_res = csid_res_8150,
	.vfe_res = vfe_res_8150,
	.icc_res = icc_res_8150,
	.icc_path_num = ARRAY_SIZE(icc_res_8150),
	.csiphy_num = ARRAY_SIZE(csiphy_res_8150),
	.csid_num = ARRAY_SIZE(csid_res_8150),
	.vfe_num = ARRAY_SIZE(vfe_res_8150),
};

"""
    c = replace_once(c, "static const struct camss_resources sm8250_resources = {",
                     sm8150_res + "static const struct camss_resources sm8250_resources = {",
                     "sm8250_resources insertion point")
    c = replace_once(
        c, '\t{ .compatible = "qcom,sm8250-camss", .data = &sm8250_resources },\n',
        '\t{ .compatible = "qcom,sm8150-camss", .data = &sm8150_resources },\n'
        '\t{ .compatible = "qcom,sm8250-camss", .data = &sm8250_resources },\n',
        "camss_dt_match")

    # r14c: teach the per-version switches in camss-vfe.c about CAMSS_8150.
    # The SM8150 port reuses the SDM845-era VFE 170 ops and format tables, so
    # CAMSS_8150 belongs in the same case groups.  vfe_src_pad_code(): the
    # second group starts with CAMSS_660 (unique); RAW10 sinks hit its default
    # case which passes sink_code through.  vfe_bpl_align_rdi(): group with
    # the 16-byte alignment branch used by the same VFE generation.
    vfe_path = Path("drivers/media/platform/qcom/camss/camss-vfe.c")
    vfe = read(vfe_path)
    if "case CAMSS_8150" in vfe:
        fail("case CAMSS_8150 already present in camss-vfe.c")
    vfe = replace_once(vfe, "\tcase CAMSS_660:\n",
                       "\tcase CAMSS_8150:\n\tcase CAMSS_660:\n",
                       "vfe_src_pad_code CAMSS_660 case group")
    vfe = replace_once(
        vfe, "\tint ret = 8;\n\n\tswitch (vfe->camss->res->version) {\n\tcase CAMSS_6150:\n",
        "\tint ret = 8;\n\n\tswitch (vfe->camss->res->version) {\n\tcase CAMSS_8150:\n\tcase CAMSS_6150:\n",
        "vfe_bpl_align_rdi case group")
    write(vfe_path, vfe)

    include_line = '#include "sm8150-xiaomi-raphael-camera-m1.dtsi"\n'
    if include_line in dts:
        fail("dtsi include already present")
    dts = replace_once(dts, '#include "pm8150l.dtsi"\n',
                       '#include "pm8150l.dtsi"\n' + include_line,
                       "board DTS include block")

    write(h_path, h)
    write(c_path, c)
    write(dts_path, dts)
    write(dtsi_path, dtsi)

    # Post-conditions, so a silent no-op cannot pass as a successful port.
    # Symbols only mentioned inside comments are fine; check code lines.
    c_after = [l for l in read(c_path).splitlines()
               if not l.lstrip().startswith(("*", "/*", "//"))]
    c_code = "\n".join(c_after)
    checks = [
        ("CAMSS_8150" in read(h_path), "enum not written"),
        ('"qcom,sm8150-camss"' in c_code, "dt_match not written"),
        ("sm8150_resources" in c_code, "resources struct not written"),
        ("csiphy_res_8150" in c_code, "resource arrays not written"),
        ("vfe_formats_pix_8150" not in c_code, "7.1-only PIX symbol leaked"),
        ("formats_pix_sink" not in c_code, "7.1-only field leaked"),
        (read(vfe_path).count("case CAMSS_8150") == 2,
         "camss-vfe.c CAMSS_8150 case groups not written"),
        (include_line in read(dts_path), "dtsi include not written"),
        ('compatible = "qcom,sm8150-camss";' in read(dtsi_path), "DT compatible missing"),
        ('status = "okay"' in read(dtsi_path), "DT node not enabled"),
        ("remote-endpoint" not in read(dtsi_path), "sensor endpoints leaked into M1"),
    ]
    for ok, msg in checks:
        if not ok:
            fail(msg)
    print("M1-PORT OK: SM8150 CAMSS resources, dt_match, enum and DT node installed")


if __name__ == "__main__":
    main()
