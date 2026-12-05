"""Host tests for the e1s power profile module using a fake sysfs tree."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
DOMAINS = 'cpucl0 cpucl1 cpucl1l cpucl1h cpucl2 dsu mif int g3d'.split()
POLICIES = {0: '1959000', 4: '2592000', 7: '2900000', 9: '3207000'}


class PowerProfiles(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='power-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.module = self.root / 'module'
        shutil.copytree(ROOT / 'config/power-tuning', self.module)
        sysfs = self.root / 'sys'
        margins = sysfs / 'kernel/percent_margin'
        margins.mkdir(parents=True)
        for domain in DOMAINS:
            (margins / f'{domain}_margin_percent').write_text('0\n')
        for policy, maximum in POLICIES.items():
            directory = sysfs / f'devices/system/cpu/cpufreq/policy{policy}'
            directory.mkdir(parents=True)
            (directory / 'scaling_governor').write_text('energy_aware\n')
            (directory / 'scaling_max_freq').write_text(maximum + '\n')
        gpu = sysfs / 'kernel/gpu'
        gpu.mkdir()
        (gpu / 'gpu_max_clock').write_text('1095000\n')
        for zone in range(5):
            directory = sysfs / f'class/thermal/thermal_zone{zone}'
            directory.mkdir(parents=True)
            for trip in range(1, 6):
                (directory / f'trip_point_{trip}_temp').write_text('85000\n')
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        settings = bin_dir / 'settings'
        settings.write_text('#!/bin/sh\n'
                            'printf "%s\\n" "$*" >> "$SETTINGS_LOG"\n'
                            'case "$1" in\n'
                            '  put) printf "%s\\n" "$4" > "$SETTINGS_DIR/$3" ;;\n'
                            '  get) cat "$SETTINGS_DIR/$3" 2>/dev/null ;;\n'
                            '  delete) rm -f "$SETTINGS_DIR/$3" ;;\n'
                            'esac\n')
        settings.chmod(0o700)
        self.settings_log = self.root / 'settings.log'
        self.settings_dir = self.root / 'settings'
        self.settings_dir.mkdir()
        self.env = dict(os.environ, SYS=str(sysfs), SETTINGS=str(settings),
                        SETTINGS_LOG=str(self.settings_log),
                        SETTINGS_DIR=str(self.settings_dir))

    def run_apply(self, *args, success=True):
        result = subprocess.run(['sh', str(self.module / 'apply.sh'), *args],
                                env=self.env, text=True, capture_output=True)
        if success:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def read(self, path):
        return (self.root / 'sys' / path).read_text().strip()

    def margin(self, domain):
        return self.read(f'kernel/percent_margin/{domain}_margin_percent')

    def test_stock_profile_is_default_and_untouched(self):
        self.run_apply()
        for domain in DOMAINS:
            self.assertEqual(self.margin(domain), '0')
        self.assertEqual(self.read('kernel/gpu/gpu_max_clock'), '1095000')
        self.assertEqual(self.read('devices/system/cpu/cpufreq/policy9/scaling_max_freq'), '3207000')
        self.assertEqual(self.read('class/thermal/thermal_zone0/trip_point_1_temp'), '85000')
        self.assertNotIn('put ', self.settings_log.read_text())
        self.assertEqual((self.module / 'state/apply.status').read_text().strip(), 'configured')

    def test_battery_profile_caps_and_refresh(self):
        self.run_apply('battery')
        for domain in DOMAINS[:-1]:
            self.assertEqual(self.margin(domain), '0')
        self.assertEqual(self.margin('g3d'), '0')
        self.assertEqual(self.read('kernel/gpu/gpu_max_clock'), '800000')
        self.assertEqual(self.read('devices/system/cpu/cpufreq/policy0/scaling_max_freq'), '1728000')
        self.assertEqual(self.read('devices/system/cpu/cpufreq/policy9/scaling_max_freq'), '2592000')
        self.assertIn('put system peak_refresh_rate 60', self.settings_log.read_text())
        self.assertIn('put system min_refresh_rate 60', self.settings_log.read_text())
        self.assertEqual((self.module / 'state/apply.status').read_text().strip(), 'configured')

    def test_performance_profile_thermal_and_restore(self):
        self.run_apply('performance')
        self.assertEqual(self.margin('cpucl0'), '0')
        self.assertEqual(self.read('kernel/gpu/gpu_max_clock'), '1095000')
        self.assertEqual(self.read('devices/system/cpu/cpufreq/policy9/scaling_max_freq'), '3207000')
        self.assertEqual(self.read('class/thermal/thermal_zone0/trip_point_1_temp'), '90000')
        self.assertIn('put system peak_refresh_rate 120', self.settings_log.read_text())
        self.assertIn('put system min_refresh_rate 10', self.settings_log.read_text())
        self.run_apply('stock')
        self.assertEqual(self.margin('cpucl0'), '0')
        self.assertEqual(self.read('kernel/gpu/gpu_max_clock'), '1095000')
        self.assertEqual(self.read('class/thermal/thermal_zone0/trip_point_1_temp'), '85000')
        self.assertIn('delete system peak_refresh_rate', self.settings_log.read_text())

    def test_config_override_and_missing_knob(self):
        (self.module / 'config.conf').write_text('PROFILE=battery\nCPU_MARGIN=-6\n')
        (self.root / 'sys/kernel/percent_margin/g3d_margin_percent').unlink()
        self.run_apply()
        self.assertEqual(self.margin('cpucl0'), '-6')
        self.assertIn('skip missing margin g3d',
                      (self.module / 'state/apply.log').read_text())

    def test_invalid_profile_is_rejected(self):
        self.run_apply('turbo', success=False)


if __name__ == '__main__':
    unittest.main(verbosity=2)
