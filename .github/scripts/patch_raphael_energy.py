#!/usr/bin/env python3
"""Teach the Raphael PM8150B charger to report energy to UPower.

The charger already reports a correct percentage, current, voltage and
charging state, and the status bar shows them. Denial Settings deliberately
ignores power supplies without EnergyFull (battery.rs), because a percentage
alone cannot describe capacity on some firmware batteries. This adds
energy_full/energy_now/energy_full_design computed from the battery's DT
design charge (4 Ah), the gauge voltage and the gauge state of charge.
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


sub(
    "\tint\t\t\tcapacity;\n\tint\t\t\ttemp_deci;\n",
    "\tint\t\t\tcapacity;\n"
    "\tunsigned int\t\tcharge_full_uah;\t/* design charge, for energy */\n"
    "\tint\t\t\ttemp_deci;\n",
)

sub(
    "\tchg->fv_uv = info->constant_charge_voltage_max_uv;\n"
    "\tchg->fcc_ua = info->constant_charge_current_max_ua;\n",
    "\tchg->fv_uv = info->constant_charge_voltage_max_uv;\n"
    "\tchg->fcc_ua = info->constant_charge_current_max_ua;\n"
    "\tchg->charge_full_uah = info->charge_full_design_uah;\n",
)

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
    "\t\tint voltage_uv, soc = 100;\n"
    "\t\tif (!chg->charge_full_uah)\n"
    "\t\t\treturn -ENODATA;\n"
    "\t\trc = fg_get_voltage_uv(chg, &voltage_uv);\n"
    "\t\tif (rc)\n"
    "\t\t\tbreak;\n"
    "\t\tif (psp == POWER_SUPPLY_PROP_ENERGY_NOW) {\n"
    "\t\t\trc = fg_get_soc(chg, &soc);\n"
    "\t\t\tif (rc)\n"
    "\t\t\t\tbreak;\n"
    "\t\t}\n"
    "\t\t/* uAh * uV / 1e6 = uWh; the gauge percentage scales now. */\n"
    "\t\tval->intval = (int)((long long)chg->charge_full_uah * voltage_uv /\n"
    "\t\t\t\t     1000000 * soc / 100);\n"
    "\t\trc = 0;\n"
    "\t\tbreak;\n"
    "\t}\n",
)

sub(
    "\tPOWER_SUPPLY_PROP_VOLTAGE_NOW,\n"
    "\tPOWER_SUPPLY_PROP_CAPACITY,\n"
    "\tPOWER_SUPPLY_PROP_CURRENT_NOW,\n",
    "\tPOWER_SUPPLY_PROP_VOLTAGE_NOW,\n"
    "\tPOWER_SUPPLY_PROP_CAPACITY,\n"
    "\tPOWER_SUPPLY_PROP_ENERGY_FULL_DESIGN,\n"
    "\tPOWER_SUPPLY_PROP_ENERGY_FULL,\n"
    "\tPOWER_SUPPLY_PROP_ENERGY_NOW,\n"
    "\tPOWER_SUPPLY_PROP_CURRENT_NOW,\n",
)

path.write_text(src)
print("Patched", path, "with energy_full/energy_now/energy_full_design")
