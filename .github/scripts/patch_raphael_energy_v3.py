#!/usr/bin/env python3
"""Teach the Raphael PM8150B charger to report steady energy and power to UPower.

r4 exposed ENERGY_FULL_DESIGN / ENERGY_FULL / ENERGY_NOW, but derived every
value from a live gauge voltage and a live state of charge.  On hardware that
gave a wandering capacity (15.19-15.71 Wh), a jumping energy-rate (UPower had
to differentiate the noisy ENERGY_NOW because no POWER_NOW existed; 0, 0.215,
0.523, 5.82 W), and a battery that vanished from Settings whenever a gauge
read failed (ENERGY_* returned -ENODATA).

This version keeps everything the property getters expose independent of
gauge I/O:

  * ENERGY_FULL_DESIGN = charge_full_design_uah * 3850000 uV / 1e6
    (Raphael's 4.0 Ah cell at its 3.85 V nominal voltage = 15.4 Wh)
  * ENERGY_FULL         = the same figure (no learned FCC source is exposed)
  * ENERGY_NOW          = ENERGY_FULL * polled capacity / 100
  * POWER_NOW           = polled current_uA * polled voltage_uV / 1e6 uW,
    signed the way the power supply class expects: positive while charging,
    negative while discharging (fg_read_current_ua already reports current
    positive while charging, so the product carries the right sign).

The poller in chg_status_work already refreshes capacity and current every
cycle; this adds voltage to that cache and tracks validity so a failed gauge
read keeps the last good sample instead of dropping the properties.
"""
from pathlib import Path

path = Path("drivers/power/supply/qcom_pm8150b_charger.c")
src = path.read_text()


def sub(old: str, new: str) -> None:
    global src
    count = src.count(old)
    if count != 1:
        raise SystemExit(f"expected exactly one match, got {count}: {old[:90]!r}")
    src = src.replace(old, new, 1)


# 1. cached voltage, and a validity flag for the cached capacity.
sub(
    "\tint\t\t\tcapacity;\n\tint\t\t\ttemp_deci;\n",
    "\tint\t\t\tcapacity;\n"
    "\tbool\t\t\tcapacity_valid;\n"
    "\tint\t\t\tvoltage_uv;\t\t/* polled pack voltage, for power */\n"
    "\tbool\t\t\tvoltage_valid;\n"
    "\tunsigned int\t\tcharge_full_uah;\t/* design charge, for energy */\n"
    "\tint\t\t\ttemp_deci;\n",
)

# 2. cache the DT design charge; the cell is a known 4 Ah part.
sub(
    "\tchg->fv_uv = info->constant_charge_voltage_max_uv;\n"
    "\tchg->fcc_ua = info->constant_charge_current_max_ua;\n",
    "\tchg->fv_uv = info->constant_charge_voltage_max_uv;\n"
    "\tchg->fcc_ua = info->constant_charge_current_max_ua;\n"
    "\tchg->charge_full_uah = info->charge_full_design_uah;\n"
    "\tif (!chg->charge_full_uah)\n"
    "\t\tchg->charge_full_uah = 4000000;\t/* Raphael's 4 Ah cell */\n",
)

# 3. the poller also samples voltage for POWER_NOW.
sub(
    "\tint status, online, present, capacity, temp;\n"
    "\tint current_ua;\n",
    "\tint status, online, present, capacity, temp;\n"
    "\tint current_ua, voltage_uv;\n",
)

sub(
    "\tif (!fg_get_soc(chg, &capacity) && capacity != chg->capacity) {\n"
    "\t\tchg->capacity = capacity;\n"
    "\t\tchanged = true;\n"
    "\t}\n",
    "\tif (!fg_get_soc(chg, &capacity)) {\n"
    "\t\tif (!chg->capacity_valid || capacity != chg->capacity) {\n"
    "\t\t\tchg->capacity = capacity;\n"
    "\t\t\tchg->capacity_valid = true;\n"
    "\t\t\tchanged = true;\n"
    "\t\t}\n"
    "\t}\n"
    "\n"
    "\tif (!fg_get_voltage_uv(chg, &voltage_uv)) {\n"
    "\t\tif (!chg->voltage_valid || voltage_uv != chg->voltage_uv) {\n"
    "\t\t\tchg->voltage_uv = voltage_uv;\n"
    "\t\t\tchg->voltage_valid = true;\n"
    "\t\t\tchanged = true;\n"
    "\t\t}\n"
    "\t}\n",
)

# 4. getters: no gauge I/O on the energy/power path.
sub(
    "\tcase POWER_SUPPLY_PROP_CAPACITY:\n"
    "\t\trc = fg_get_soc(chg, &val->intval);\n"
    "\t\tbreak;\n",
    "\tcase POWER_SUPPLY_PROP_CAPACITY:\n"
    "\t\trc = fg_get_soc(chg, &val->intval);\n"
    "\t\tbreak;\n"
    "\tcase POWER_SUPPLY_PROP_ENERGY_FULL_DESIGN:\n"
    "\tcase POWER_SUPPLY_PROP_ENERGY_FULL:\n"
    "\tcase POWER_SUPPLY_PROP_ENERGY_NOW: {\n"
    "\t\t/*\n"
    "\t\t * Steady by construction: the nameplate 4.0 Ah at the cell's\n"
    "\t\t * 3.85 V nominal voltage is 15.4 Wh, and ENERGY_NOW scales\n"
    "\t\t * that by the polled percentage.  No gauge read can fail here,\n"
    "\t\t * so the battery no longer disappears for a sample.\n"
    "\t\t */\n"
    "\t\tlong long full;\n"
    "\t\tif (!chg->charge_full_uah)\n"
    "\t\t\treturn -ENODATA;\n"
    "\t\tfull = (long long)chg->charge_full_uah * 3850000 / 1000000;\n"
    "\t\tif (psp == POWER_SUPPLY_PROP_ENERGY_NOW)\n"
    "\t\t\tfull = full * (chg->capacity_valid ? chg->capacity : 0) / 100;\n"
    "\t\tval->intval = (int)full;\n"
    "\t\trc = 0;\n"
    "\t\tbreak;\n"
    "\t}\n"
    "\tcase POWER_SUPPLY_PROP_POWER_NOW: {\n"
    "\t\t/*\n"
    "\t\t * Instantaneous battery power from the poller's cached\n"
    "\t\t * voltage and current.  current_ua is positive while\n"
    "\t\t * charging (fg_read_current_ua flips the gauge's sign), so\n"
    "\t\t * the product is signed the power-class way: positive while\n"
    "\t\t * charging, negative while discharging.  No delta-energy\n"
    "\t\t * sawtooth either.\n"
    "\t\t */\n"
    "\t\tlong long power;\n"
    "\t\tif (!chg->voltage_valid || !chg->current_valid)\n"
    "\t\t\treturn -EAGAIN;\n"
    "\t\tpower = (long long)chg->current_ua * chg->voltage_uv;\n"
    "\t\tval->intval = (int)(power / 1000000);\n"
    "\t\trc = 0;\n"
    "\t\tbreak;\n"
    "\t}\n",
)

# 5. expose POWER_NOW alongside the energy properties.
sub(
    "\tPOWER_SUPPLY_PROP_CAPACITY,\n"
    "\tPOWER_SUPPLY_PROP_CURRENT_NOW,\n",
    "\tPOWER_SUPPLY_PROP_CAPACITY,\n"
    "\tPOWER_SUPPLY_PROP_ENERGY_FULL_DESIGN,\n"
    "\tPOWER_SUPPLY_PROP_ENERGY_FULL,\n"
    "\tPOWER_SUPPLY_PROP_ENERGY_NOW,\n"
    "\tPOWER_SUPPLY_PROP_POWER_NOW,\n"
    "\tPOWER_SUPPLY_PROP_CURRENT_NOW,\n",
)

path.write_text(src)
print("Patched", path, "with steady energy_full/energy_now and signed power_now")
