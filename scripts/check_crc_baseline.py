#!/usr/bin/env python3
"""Fail if any kernel-side symbol CRC drifted from the stock baseline.

Complements kmi_guard.py: that one checks the export LIST and module_layout; this
one checks the CRC of every symbol the shipped modules import from the kernel.
Struct changes (e.g. CONFIG_LOCKDEP) keep the export list intact but move CRCs,
and the stock modules then refuse to load with "disagrees about version of symbol".

  check_crc_baseline.py --symvers dist/Module.symvers
  check_crc_baseline.py --symvers dist/Module.symvers --allow config/kmi-allow.txt

Exit 0 = clean, 1 = drift found, 2 = could not evaluate.
"""

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The packaged layout keeps it in kmi/; the analysis tree keeps it in evidence/kernel/.
BASELINE_CANDIDATES = (HERE.parent / "config" / "kmi-crc-baseline.tsv",)


def default_baseline():
    for candidate in BASELINE_CANDIDATES:
        if candidate.is_file():
            return candidate
    return BASELINE_CANDIDATES[0]


def read_baseline(path):
    rows = {}
    for line in Path(path).read_text().splitlines():
        line = line.split("#", 1)[0].strip() if line.startswith("#") else line
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            rows[parts[0]] = parts[1].lower()
    return rows


def read_symvers(path):
    rows = {}
    for line in Path(path).read_text(errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) >= 3:
            rows[parts[1]] = (parts[0].lower().removeprefix("0x"), parts[2])
    return rows


def read_allow(path):
    names = set()
    if path and Path(path).is_file():
        for line in Path(path).read_text().splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                names.add(line.split("\t")[0].strip())
    return names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", default=str(default_baseline()))
    parser.add_argument("--symvers", required=True)
    parser.add_argument("--allow")
    parser.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()

    baseline = read_baseline(args.baseline)
    if not baseline:
        print("baseline empty"); return 2
    symvers = read_symvers(args.symvers)
    if not symvers:
        print("Module.symvers empty or unreadable"); return 2
    allowed = read_allow(args.allow)

    missing, drifted, from_module, clean = [], [], [], 0
    for symbol, expected in baseline.items():
        if symbol in allowed:
            continue
        hit = symvers.get(symbol)
        if hit is None:
            missing.append(symbol)
            continue
        crc, provider = hit
        if provider != "vmlinux":
            from_module.append(f"{symbol} (from {provider})")
            continue
        if crc != expected:
            drifted.append(f"{symbol}: baseline {expected} != build {crc}")
        else:
            clean += 1

    print(f"baseline symbols : {len(baseline)}  (allowed: {len(allowed)})")
    print(f"checked against   : {args.symvers}")
    print(f"clean             : {clean}")
    print(f"CRC drift         : {len(drifted)}")
    print(f"missing export    : {len(missing)}")
    print(f"served by a module: {len(from_module)}  (not a kernel CRC)")
    for label, rows in (("DRIFT", drifted), ("MISSING", missing)):
        if rows:
            print(f"\n{label} (first {args.limit}):")
            for row in rows[:args.limit]:
                print(f"  {row}")

    if drifted or missing:
        print("\nVERDICT: kernel would refuse to load at least one stock module")
        return 1
    print("\nVERDICT: every kernel-side CRC matches the shipped modules")
    return 0


if __name__ == "__main__":
    sys.exit(main())
