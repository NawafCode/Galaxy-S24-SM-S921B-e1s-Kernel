"""Fail the build if a symbol required by a stock module, or module_layout CRC, regressed.

The firmware keeps 297 modules inside the vendor_boot ramdisk, which is not
flashed when only boot.img is replaced, plus 64 in vendor_dlkm/system_dlkm.
All 361 record a CRC for module_layout and import 4,893 symbols; 2,981 of them
must come from the kernel. Dropping one, or moving a struct that module_layout
hashes, makes those modules refuse to load while the build still succeeds.

config/kmi-exports.txt is the kernel-provided subset recovered from that stock
firmware; config/kmi-allow.txt holds intentional gaps. Run after verification:

    python3 scripts/kmi_guard.py --map <dist>/System.map --symvers <dist>/Module.symvers
"""

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXPECTED_CRC = 'ea759d7f'


def names_from(path):
    names = set()
    for line in path.read_text().splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            names.add(line.split('\t')[0].strip())
    return names


def map_names(path):
    names = set()
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3:
            names.add(parts[2])
    return names


def module_layout_crcs(path):
    crcs = set()
    for line in path.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == 'module_layout':
            crcs.add(parts[0].lower().removeprefix('0x'))
    return crcs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--map', required=True, type=pathlib.Path)
    parser.add_argument('--symvers', required=True, type=pathlib.Path)
    parser.add_argument('--baseline', type=pathlib.Path, default=ROOT / 'config/kmi-exports.txt')
    parser.add_argument('--allow', type=pathlib.Path, default=ROOT / 'config/kmi-allow.txt')
    args = parser.parse_args()

    allowed = names_from(args.allow) if args.allow.is_file() else set()
    missing = names_from(args.baseline) - map_names(args.map) - allowed
    crcs = module_layout_crcs(args.symvers)

    failures = []
    if missing:
        failures.append(f'{len(missing)} exported symbols missing, e.g. {sorted(missing)[:10]}')
    if crcs != {EXPECTED_CRC}:
        failures.append(f'module_layout CRC is {sorted(crcs) or "absent"}, expected {EXPECTED_CRC}')

    if failures:
        print('KMI guard FAILED')
        for item in failures:
            print(' -', item)
        return 1

    print(f'KMI guard passed: all {len(names_from(args.baseline)) - len(allowed)} exports present,'
          f' module_layout CRC {EXPECTED_CRC}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
