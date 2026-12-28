"""How check_ffmuc_ipmi and check_ffmuc_hardware judge sensors, RAID, file systems and temperature."""

import importlib.machinery
import importlib.util
import pathlib
import tempfile
import unittest

PLUGINS = pathlib.Path(__file__).resolve().parents[1] / "plugins"


def load(name):
    loader = importlib.machinery.SourceFileLoader(name, str(PLUGINS / name))
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(name, loader)
    )
    loader.exec_module(module)
    return module


ipmi = load("check_ffmuc_ipmi")
hardware = load("check_ffmuc_hardware")

PSU = """PSU1 Power In    | DFh | ok  | 10.0 | 470 Watts
PSU1 AC Lost     | E1h | ok  | 10.0 | Presence detected
PSU1 PWR Detect  | E3h | ok  | 10.0 | Presence detected
PSU2 Power In    | E4h | ok  | 10.0 | 10 Watts
PSU2 AC Lost     | E6h | ok  | 10.0 | Presence detected
PSU2 PWR Detect  | E8h | ok  | 10.0 | Presence detected
"""
FAN = "".join(
    f"FRNT_FAN{n}        | 8Bh | ok  | 29.0 | 14300 RPM\n"
    for n in (1, 2, 3, 4, 5, 7, 8)
)
FAN += "PSU1 Slow FAN1   | E2h | ok  | 10.0 | Transition to OK\nPSU2 Slow FAN1   | E7h | ok  | 10.0 | \n"


class Ipmi(unittest.TestCase):
    def test_healthy(self):
        self.assertEqual(ipmi.judge(PSU, FAN), (0, "OK - 2 power supplies, 7 fans"))

    def test_psu_without_mains(self):
        psu = PSU.replace(
            "E1h | ok  | 10.0 | Presence detected",
            "E1h | ok  | 10.0 | Power Supply AC lost",
        )
        self.assertEqual(
            ipmi.judge(psu, FAN), (2, "CRITICAL - PSU1 AC Lost: Power Supply AC lost")
        )

    def test_psu_pulled(self):
        psu = PSU.replace("E8h | ok  | 10.0 | Presence detected", "E8h | ok  | 10.0 | ")
        self.assertEqual(
            ipmi.judge(psu, FAN), (2, "CRITICAL - PSU2 PWR Detect: not present")
        )

    def test_fan_below_its_limit(self):
        fan = FAN.replace(
            "FRNT_FAN3        | 8Bh | ok  | 29.0 | 14300",
            "FRNT_FAN3        | 8Bh | cr  | 29.0 | 900",
        )
        self.assertEqual(ipmi.judge(PSU, fan), (2, "CRITICAL - FRNT_FAN3: cr 900 RPM"))

    def test_fan_gone(self):
        fan = FAN.replace("FRNT_FAN3        | 8Bh | ok  | 29.0 | 14300 RPM\n", "")
        self.assertEqual(
            ipmi.judge(PSU, fan), (2, "CRITICAL - only 6 of 7 fans report")
        )

    def test_slow_psu_fan(self):
        fan = FAN.replace("Transition to OK", "Transition to Critical from less severe")
        self.assertEqual(ipmi.judge(PSU, fan)[0], 2)

    def test_psu_sensors_gone(self):
        psu = "".join(
            line for line in PSU.splitlines(True) if not line.startswith("PSU2")
        )
        self.assertEqual(
            ipmi.judge(psu, FAN),
            (2, "CRITICAL - only 1 of 2 power supplies report"),
        )

    def test_no_sensors(self):
        self.assertEqual(ipmi.judge("", FAN)[0], 3)


class Hardware(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.sys = pathlib.Path(tmp.name)

    def put(self, path, text):
        path = self.sys / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n")

    def test_nothing_to_check(self):
        self.assertEqual(
            hardware.judge(self.sys), (0, "OK - 0 RAIDs, 0 ext4 file systems")
        )

    def test_raid(self):
        self.put("block/md0/md/degraded", "0")
        self.put("block/md127/md/degraded", "1")
        self.assertEqual(
            hardware.judge(self.sys), (2, "CRITICAL - RAID md127 misses 1 disk(s)")
        )

    def test_file_system_errors(self):
        self.put("fs/ext4/mmcblk0p2/errors_count", "3")
        self.assertEqual(
            hardware.judge(self.sys),
            (2, "CRITICAL - 3 file system errors on mmcblk0p2"),
        )

    def test_temperature(self):
        for value, state in (("51121", 0), ("75000", 1), ("81000", 2)):
            self.put("class/thermal/thermal_zone0/type", "cpu-thermal")
            self.put("class/thermal/thermal_zone0/temp", value)
            self.assertEqual(hardware.judge(self.sys)[0], state)

    def test_other_zones_do_not_count(self):
        self.put("class/thermal/thermal_zone0/type", "x86_pkg_temp")
        self.put("class/thermal/thermal_zone0/temp", "95000")
        self.assertEqual(hardware.judge(self.sys)[0], 0)


if __name__ == "__main__":
    unittest.main()
