#!/usr/bin/env python3
"""Turn kernel crash addresses into real function names.

Reads an oops/panic log (or explicit addresses) and resolves every kernel text
address against a System.map. Handles the KASLR slide two ways:

  * automatically from the log's own header line
        "Kernel Offset: 0x1a800000 from 0xffffffc008000000"
  * explicitly with --slide, or --slide 0 for a nokaslr boot

Usage
  oops_decode.py --map symbols/bakasu/System.map --log oops.txt
  oops_decode.py --map symbols/bakasu/System.map --addr ffffffc009110a7c
  cat oops.txt | oops_decode.py --map symbols/bakasu/System.map

Output: the log with addresses annotated as name+0xoffset, then a summary.
Unresolved addresses are reported, not guessed. Names come from link time, so the
map MUST be from the exact kernel that produced the log.
"""

import argparse
import re
from pathlib import Path

ADDRESS_RE = re.compile(r"\b([0-9a-f]{16})\b")
OFFSET_RE = re.compile(r"Kernel Offset:\s*0x([0-9a-f]+)\s*from\s*0x([0-9a-f]+)", re.I)
MODULE_RE = re.compile(r"\b([\w./+-]+\.ko)\b")


def load_map(path):
    symbols = []
    for line in path.read_text(errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 3:
            try:
                symbols.append((int(parts[0], 16), parts[2]))
            except ValueError:
                continue
    symbols.sort()
    return symbols


def find_brackets(symbols, addresses):
    """Return a callable mapping an address to the symbol containing it."""
    import bisect
    keys = list(addresses)

    def lookup(address):
        index = bisect.bisect_right(keys, address) - 1
        if index < 0:
            return None
        start, name = symbols[index]
        if address - start > 0x20000:   # far past the symbol: still report, flagged
            return (name, address - start, True)
        return (name, address - start, False)

    return lookup


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", required=True, dest="map_path")
    parser.add_argument("--log", help="log file; stdin when omitted")
    parser.add_argument("--addr", nargs="*", default=[])
    parser.add_argument("--slide", help="hex KASLR shift, or 0; else taken from the log")
    parser.add_argument("--annotate", action="store_true", default=True)
    args = parser.parse_args()

    symbols = load_map(Path(args.map_path))
    addresses = [s[0] for s in symbols]
    lookup = find_brackets(symbols, addresses)

    text = Path(args.log).read_text(errors="replace") if args.log else None
    slide = None
    if args.slide is not None:
        slide = int(args.slide, 16)
    elif text:
        match = OFFSET_RE.search(text)
        if match:
            slide = int(match.group(1), 16)
            print(f"# KASLR slide from log: +0x{slide:x} "
                  f"(log base 0x{match.group(2)})\n")
    if slide is None:
        slide = 0
        print("# no KASLR slide found (assuming 0; use --slide if the log has one)\n")

    targets = []
    if text:
        targets = ADDRESS_RE.findall(text)
    targets += [a.lower().lstrip("0x") for a in args.addr]
    if not targets:
        raise SystemExit("no addresses: pass --log or --addr")

    resolved = {}
    in_module = []
    unknown = []
    for address_hex in targets:
        address = int(address_hex, 16)
        if address < 0xffff000000000000:
            continue
        link_time = address - slide
        hit = lookup(link_time)
        if not hit:
            if link_time >= 0xffffffc008000000 + 0x1000000:
                in_module.append(address_hex)
            else:
                unknown.append(address_hex)
            continue
        name, offset, far = hit
        resolved[address_hex] = f"{name}+0x{offset:x}" + ("  (far: check map)" if far else "")

    if text:
        def annotate(match):
            token = match.group(1)
            return f"{token} [{resolved[token]}]" if token in resolved else token
        print(ADDRESS_RE.sub(annotate, text))
    else:
        for address_hex in targets:
            address_hex = address_hex.lower().lstrip("0x")
            print(f"{address_hex} -> {resolved.get(address_hex, 'unresolved')}")

    modules = sorted(set(MODULE_RE.findall(text or "")))
    print("\n# summary")
    print(f"#   resolved     : {len(resolved)}")
    print(f"#   module-ish   : {len(set(in_module))} (outside the map; a module frame)")
    print(f"#   unresolved   : {len(set(unknown))} {sorted(set(unknown))[:6]}")
    if modules:
        print(f"#   modules in log: {modules[:8]}")


if __name__ == "__main__":
    main()
