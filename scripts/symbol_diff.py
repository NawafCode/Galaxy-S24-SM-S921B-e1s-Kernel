#!/usr/bin/env python3
"""Write the exported-symbol diff of one build against the CRC baseline.

The guard answers "can the stock modules load?" with a yes/no. This report keeps
the same comparison as an audit trail next to each release: which exports are
new, which disappeared, and which kept their name but changed CRC.

The baseline lists only exports that a stock module consumes, so the "added"
section also contains every export no stock module uses.

  symbol_diff.py --symvers Module.symvers --baseline config/kmi-crc-baseline.tsv

Always exits 0 unless an input cannot be read; the build guards decide pass/fail.
"""

import argparse
import hashlib
from pathlib import Path

EXPECTED_LAYOUT = 'ea759d7f'
LAYOUT = 'module_layout'


def read_baseline(path):
    """symbol -> crc from the tab-separated baseline, comments skipped."""
    crcs = {}
    for line in Path(path).read_text(errors='replace').splitlines():
        if not line or line.startswith('#'):
            continue
        parts = line.split('\t')
        if len(parts) >= 2:
            crcs[parts[0]] = parts[1].strip().lower()
    return crcs


def read_symvers(path):
    """symbol -> crc from Module.symvers, which stores CRCs as 0x........"""
    crcs = {}
    for line in Path(path).read_text(errors='replace').splitlines():
        parts = line.split('\t')
        if len(parts) >= 2:
            crcs[parts[1]] = parts[0].removeprefix('0x').lower()
    return crcs


def build_report(baseline, build, symvers_sha256):
    added = sorted(set(build) - set(baseline))
    removed = sorted(set(baseline) - set(build))
    changed = sorted(name for name in set(baseline) & set(build)
                     if baseline[name] != build[name])
    layout = build.get(LAYOUT, 'missing')

    lines = [
        '# Exported-symbol diff against config/kmi-crc-baseline.tsv.',
        '# added exports are expected; removed or changed ones break stock modules.',
        f'symvers sha256  : {symvers_sha256}',
        f'baseline symbols : {len(baseline)}',
        f'build symbols    : {len(build)}',
        f'added            : {len(added)}',
        f'removed          : {len(removed)}',
        f'crc changed      : {len(changed)}',
        f'{LAYOUT}       : {layout}'
        + ('' if layout == EXPECTED_LAYOUT else f'  (expected {EXPECTED_LAYOUT})'),
    ]
    for title, names in (('added', added), ('removed', removed)):
        lines.append('')
        lines.append(f'[{title}]')
        lines.extend(names or ['(none)'])
    lines.append('')
    lines.append('[crc changed]')
    if changed:
        lines.extend(f'{name}: {baseline[name]} -> {build[name]}' for name in changed)
    else:
        lines.append('(none)')
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symvers', required=True)
    parser.add_argument('--baseline', required=True)
    parser.add_argument('--out', help='write here instead of stdout')
    args = parser.parse_args()

    baseline = read_baseline(args.baseline)
    build = read_symvers(args.symvers)
    digest = hashlib.sha256(Path(args.symvers).read_bytes()).hexdigest()
    report = build_report(baseline, build, digest)
    if args.out:
        Path(args.out).write_text(report)
    else:
        try:
            print(report, end='')
        except BrokenPipeError:
            pass


if __name__ == '__main__':
    main()
