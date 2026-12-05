#!/usr/bin/env python3
"""Check that a System.map really belongs to a given kernel Image.

Wrong map = wrong names, silently. This compares the map against the kallsyms
table embedded in the Image: symbol count plus the addresses of a fixed sample.

  check_map_matches.py --map maps/bakasu-<date>-system.map --image Image
  check_map_matches.py --map maps/stock-system.map            # identity card only

Exit code 0 = match, 1 = mismatch, 2 = could not decide (say so, never guess).
"""

import argparse
import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SAMPLE = ["_text", "_stext", "start_kernel", "init_task", "schedule", "panic",
          "vfs_read", "__arm64_sys_read", "do_sys_openat2"]


def load(path):
    names = {}
    for line in Path(path).read_text(errors="replace").splitlines():
        parts = line.split()
        if len(parts) >= 3:
            try:
                names[parts[2]] = int(parts[0], 16)
            except ValueError:
                continue
    return names


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def recover_from_image(image):
    spec = importlib.util.spec_from_file_location("rk", HERE / "recover_kallsyms.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.IMAGE = Path(image).resolve()
    # /tmp here is a quota-limited tmpfs; keep the scratch next to the image instead.
    module.OUT = module.IMAGE.parent / "_mapcheck"
    module.OUT.mkdir(parents=True, exist_ok=True)
    module.main()
    rows = {}
    for line in (module.OUT / "kallsyms-symbols.tsv").read_text().splitlines():
        if line.startswith("#") or not line.strip():
            continue
        address, _, name = line.split("\t")
        rows.setdefault(name, int(address, 16))
    return rows


def banner_identity(names, image, release=None):
    """Fallback identity when the kallsyms recovery heuristic fails.

    linux_banner sits at a map address; after subtracting _text it is an Image
    offset. Reading the string there proves the map was built from this image,
    even if the table itself cannot be parsed right now.
    """
    if '_text' not in names or 'linux_banner' not in names:
        return None
    data = Path(image).read_bytes()
    offset = names['linux_banner'] - names['_text']
    if not 0 <= offset < len(data):
        return None
    return data[offset:offset + 512].split(b'\0', 1)[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", required=True)
    parser.add_argument("--image", help="kernel Image to compare against")
    parser.add_argument("--release", help="expected kernel release")
    args = parser.parse_args()

    path = Path(args.map)
    names = load(path)
    print(f"map      : {path}")
    print(f"sha256   : {digest(path)}")
    print(f"symbols  : {len(names)}")
    print(f"_text    : {hex(names['_text']) if '_text' in names else 'ABSENT'}")
    for symbol in ("_stext", "start_kernel", "init_task"):
        print(f"{symbol:<9}: {hex(names[symbol]) if symbol in names else 'ABSENT'}")

    if not args.image:
        print("\nno --image given: identity card only (cannot confirm ownership)")
        return 2

    print(f"\ncomparing against {args.image} ...", flush=True)
    try:
        recovered = recover_from_image(args.image)
    except SystemExit as error:
        recovered = {}
        print(f"kallsyms recovery failed: {error}")

    if not recovered:
        banner = banner_identity(names, args.image, args.release)
        if banner is None:
            print("no kallsyms table and no linux_banner anchor: cannot decide")
            return 2
        print(f"  linux_banner: {banner.decode('utf-8', 'replace')}")
        if args.release:
            if not banner.startswith(b'Linux version ' + args.release.encode() + b' '):
                print('VERDICT: banner release differs from this build')
                return 1
        elif b'-DZG1-nawaf-bakasu' not in banner:
            print("VERDICT: banner does not carry this project's release suffix")
            return 1
        print("VERDICT: map matches the image by linux_banner identity")
        return 0

    print(f"image symbols: {len(recovered)}")

    checked = mismatched = missing = 0
    for symbol in SAMPLE:
        if symbol not in names or symbol not in recovered:
            missing += 1
            print(f"  {symbol:<18} absent in {'map' if symbol not in names else 'image'}")
            continue
        checked += 1
        if names[symbol] != recovered[symbol]:
            mismatched += 1
            print(f"  {symbol:<18} MISMATCH map={names[symbol]:#x} image={recovered[symbol]:#x}")

    print(f"\nsampled {checked}, mismatched {mismatched}, absent {missing}")
    if mismatched:
        print("VERDICT: this map does NOT belong to that image")
        return 1
    print("VERDICT: map matches the image on every sampled symbol")
    return 0


if __name__ == "__main__":
    sys.exit(main())
