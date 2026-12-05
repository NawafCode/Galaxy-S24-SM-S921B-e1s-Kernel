"""Host integration tests for boot hooks using a fake SuSFS command transport.

No adb, root commands or live kernel settings are used. These tests establish
setup sequencing/error handling, not Android visibility or SELinux behavior.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
FEATURES = 'SUS_PATH SUS_MOUNT SUS_MAP SPOOF_UNAME SPOOF_CMDLINE_OR_BOOTCONFIG ENABLE_LOG PRIORITY_UID_FILTER'.split()
MOCK = r'''#!/usr/bin/env python3
import json,os,sys
args=sys.argv[1:]
with open(os.environ['MOCK_LOG'],'a') as f: f.write(json.dumps(args)+'\n')
if args and args[0]==os.environ.get('MOCK_FAIL'):
    print('injected tool failure',file=sys.stderr);sys.exit(42)
if args and args[0] in ('add_sus_path','add_sus_map') and args[1]==os.environ.get('MOCK_DENY_PATH'):
    print('unresolvable fixture path',file=sys.stderr);sys.exit(43)
if args==['show','version']: print('v2.4.0')
if args==['show','enabled_features']:
    for f in os.environ['MOCK_FEATURES'].split(): print('CONFIG_KSU_SUSFS_'+f)
'''


class BootHooks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='susfs-hook-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.module = self.root / 'module'
        shutil.copytree(ROOT / 'config/susfs-hardening', self.module)
        self.bootid = self.root / 'boot-id'
        self.bootid.write_text('test-boot-one\n')
        self.bootconfig = self.root / 'bootconfig'
        self.bootconfig.write_text('androidboot.serialno = "TEST-DEVICE"\n'
                                   'androidboot.bootloader = "CURRENT-FIRMWARE"\n'
                                   'androidboot.verifiedbootstate = "orange"\n'
                                   'androidboot.flash.locked = "0"\n')
        common = self.module / 'common.sh'
        text = common.read_text().replace('BOOT_ID_FILE=/proc/sys/kernel/random/boot_id', f'BOOT_ID_FILE={self.bootid}')
        text = text.replace('BOOTCONFIG_FILE=/proc/bootconfig', f'BOOTCONFIG_FILE={self.bootconfig}')
        text = text.replace('KSUD=/data/adb/ksud', f'KSUD={self.module}/ksud')
        common.write_text(text)
        tool = self.module / 'ksu_susfs'
        tool.write_text(MOCK)
        tool.chmod(0o700)
        shutil.copy2(tool, self.module / 'ksud')
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        (self.bin / 'id').write_text('#!/bin/sh\nprintf "0\\n"\n')
        (self.bin / 'id').chmod(0o700)
        self.log = self.root / 'calls.jsonl'
        self.env = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ['PATH'],
                        MOCK_LOG=str(self.log), MOCK_FEATURES=' '.join(FEATURES))

    def run_hook(self, name, success=True):
        run = subprocess.run(['sh', str(self.module / (name + '.sh'))],
                             env=self.env, capture_output=True, text=True)
        if success:
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        else:
            self.assertNotEqual(run.returncode, 0)
        return run

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def status(self, name):
        return (self.module / 'state' / (name + '.status')).read_text().strip()

    def test_boot_sequence_and_private_state(self):
        self.run_hook('post-fs-data')
        self.assertEqual(self.status('post-fs-data'), 'configured')
        self.assertNotIn(['hide_sus_mnts_for_non_su_procs', '1'], self.calls())
        self.run_hook('boot-completed')
        self.assertEqual(self.status('boot-completed'), 'configured')
        self.assertIn(['add_sus_path_loop', '/sys/kernel/btf'], self.calls())
        self.assertEqual(self.calls()[-1], ['hide_sus_mnts_for_non_su_procs', '1'])
        self.assertIn(['enable_log', '0'], self.calls())
        self.assertIn(['resetprop', 'ro.boot.flash.locked', '1'], self.calls())
        self.assertIn(['resetprop', 'ro.boot.vbmeta.device_state', 'locked'], self.calls())
        generated = (self.module / 'state/bootconfig.txt').read_text()
        self.assertIn('"TEST-DEVICE"', generated)
        self.assertIn('"CURRENT-FIRMWARE"', generated)
        self.assertIn('androidboot.verifiedbootstate = "green"', generated)
        self.assertNotIn('orange', generated)
        self.assertEqual((self.module / 'state').stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.module / 'state/post-fs-data.log').stat().st_mode & 0o777, 0o600)

    def test_loop_registration_is_deduplicated_and_resets_on_reboot(self):
        self.run_hook('post-fs-data')
        self.run_hook('boot-completed')
        self.run_hook('post-fs-data')
        self.assertEqual(self.calls().count(['add_sus_path_loop', '/sys/kernel/btf']), 1)
        self.bootid.write_text('test-boot-two\n')
        self.run_hook('boot-completed', success=False)
        self.run_hook('post-fs-data')
        self.assertEqual(self.calls().count(['add_sus_path_loop', '/sys/kernel/btf']), 2)

    def test_intermediate_failure_is_reported_and_stops_setup(self):
        self.env['MOCK_FAIL'] = 'enable_avc_log_spoofing'
        result = self.run_hook('post-fs-data', success=False)
        self.assertEqual(result.returncode, 42)
        self.assertEqual(self.status('post-fs-data'), 'failed')
        self.assertFalse(any(c[0] == 'set_uname' for c in self.calls()))
        self.assertIn('injected tool failure', (self.module / 'state/post-fs-data.log').read_text())
        self.env.pop('MOCK_FAIL')
        self.run_hook('boot-completed', success=False)
        self.assertNotIn(['hide_sus_mnts_for_non_su_procs', '1'], self.calls())

    def test_missing_feature_rejects_setup(self):
        self.env['MOCK_FEATURES'] = ' '.join(f for f in FEATURES if f != 'SUS_PATH')
        self.run_hook('post-fs-data', success=False)
        self.assertEqual(self.status('post-fs-data'), 'failed')
        self.assertFalse(any(c[0] == 'add_sus_path_loop' for c in self.calls()))

    def test_property_override_failure_is_reported(self):
        self.env['MOCK_FAIL'] = 'resetprop'
        result = self.run_hook('post-fs-data', success=False)
        self.assertEqual(result.returncode, 42)
        self.assertEqual(self.status('post-fs-data'), 'failed')
        self.assertFalse(any(c[0] == 'set_uname' for c in self.calls()))

    def test_bootconfig_buffer_limit_is_enforced(self):
        self.bootconfig.write_text('x' * 8192)
        self.run_hook('post-fs-data', success=False)
        self.assertFalse(any(c[0] == 'set_cmdline_or_bootconfig' for c in self.calls()))

    def test_broad_hidden_path_is_rejected(self):
        (self.module / 'hidden-paths.txt').write_text('/\n')
        self.run_hook('post-fs-data', success=False)
        self.assertNotIn(['add_sus_path_loop', '/'], self.calls())

    def test_unopenable_phantom_path_is_logged_without_stopping_setup(self):
        # stat() succeeds on these vendor-image entries but open()/realpath()
        # fails. The tool rejects them, so setup must skip the path, not abort.
        real = self.root / 'real-file'
        real.write_text('test fixture')
        ghost = self.root / 'ghost'
        ghost.symlink_to(self.root / 'missing')
        (self.module / 'hidden-paths.txt').write_text(f'{real}\n{ghost}\n')
        self.env['MOCK_DENY_PATH'] = str(ghost)
        self.run_hook('post-fs-data')
        self.assertEqual(self.status('post-fs-data'), 'configured')
        self.assertIn(['add_sus_path', str(real)], self.calls())
        self.assertIn(['add_sus_path_loop', str(ghost)], self.calls())
        self.assertIn(['add_sus_path', str(ghost)], self.calls())
        self.assertIn(f'warning: path rejected by tool: {ghost}',
                      (self.module / 'state/post-fs-data.log').read_text())

    def test_configured_map_and_missing_file(self):
        mapped = self.root / 'mapped-library.so'
        mapped.write_bytes(b'test fixture')
        (self.module / 'hidden-maps.txt').write_text(str(mapped) + '\n')
        self.run_hook('post-fs-data')
        self.assertIn(['add_sus_map', str(mapped)], self.calls())
        mapped.unlink()
        self.run_hook('post-fs-data', success=False)
        self.assertEqual(self.status('post-fs-data'), 'failed')

    def test_invalid_priority_list_fails_boot_stage(self):
        self.run_hook('post-fs-data')
        (self.module / 'priority-packages.txt').write_text('not a package\n')
        self.run_hook('boot-completed', success=False)
        self.assertFalse(any(c[0] == 'set_priority_uid_filter' for c in self.calls()))

    def test_customize_rejects_incompatible_kernel(self):
        wrapper = 'abort() { echo "$*" >&2; exit 1; }; ui_print() { echo "$*"; }; . "$MODPATH/customize.sh"'
        env = dict(self.env, MODPATH=str(self.module), KSU='true', ARCH='arm64')
        accepted = subprocess.run(['sh', '-c', wrapper], env=env, capture_output=True, text=True)
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        env['MOCK_FAIL'] = 'show'
        rejected = subprocess.run(['sh', '-c', wrapper], env=env, capture_output=True, text=True)
        self.assertNotEqual(rejected.returncode, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
