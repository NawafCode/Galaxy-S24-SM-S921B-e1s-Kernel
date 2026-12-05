#!/usr/bin/env python3
"""Recover the in-image kallsyms table from an arm64 kernel Image.

Read-only over inputs/kernel/stock-Image. Writes, under evidence/kernel/:
  kallsyms-symbols.tsv  address<TAB>type<TAB>name
  kallsyms.json         how the table was located + counts
  ghidra-labels.txt     name@address for bulk symbol import

Method: the token index is self-validating (256 cumulative offsets walking real
NUL-terminated strings). Several byte runs can look like it, so every candidate
is tried and the parse is accepted only when all of these cross-checks hold:

  * kallsyms_names decodes exactly `num_syms` entries and lands on the token table
    (or on a marker array / zero padding directly before it);
  * kallsyms_relative_base is a kernel virtual address;
  * kallsyms_offsets is non-decreasing, starts low and stays inside the image.

In this image the marker array is absent, which is why a fixed layout guess failed.
File offset 0 is `_text`, and relative_base is emitted as `_text` for
CONFIG_KALLSYMS_BASE_RELATIVE, so the recovered base is also the Ghidra load base.
"""

import argparse
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_IMAGE = ROOT / "inputs" / "kernel" / "stock-Image"
DEFAULT_OUT = ROOT / "evidence" / "kernel"

IMAGE = DEFAULT_IMAGE
OUT = DEFAULT_OUT

MAX_PAD = 16


def find_token_tables(data):
    """Yield (index_pos, table_start, tokens) for every self-consistent candidate."""
    for pos in range(0, len(data) - 512, 2):
        if data[pos] != 0 or data[pos + 1] != 0:
            continue
        offsets = struct.unpack_from("<256H", data, pos)
        if offsets[255] > 0x8000:
            continue
        if any(offsets[i] >= offsets[i + 1] for i in range(255)):
            continue
        for length in range(offsets[255] + 1, offsets[255] + 65):
            for pad in (0, 2, 4, 6, 8):
                start = pos - length - pad
                if start < 0:
                    break
                if any(data[start + length:pos]):
                    continue
                blob = data[start:pos]
                cursor = 0
                tokens = []
                ok = True
                for offset in offsets:
                    if offset != cursor:
                        ok = False
                        break
                    end = blob.find(b"\0", offset)
                    if end < 0:
                        ok = False
                        break
                    token = blob[offset:end]
                    if token and not all(32 <= c < 127 for c in token):
                        ok = False
                        break
                    tokens.append(token)
                    cursor = end + 1
                if ok and cursor <= length and not any(blob[cursor:]):
                    yield pos, start, tokens


def decode_end(data, start, count, limit):
    """Walk `count` compressed names from `start`; return end offset or None."""
    pos = start
    for _ in range(count):
        if pos >= limit:
            return None
        length = data[pos]
        pos += 1
        if length & 0x80:
            if pos >= limit:
                return None
            length = (length & 0x7F) | (data[pos] << 7)
            pos += 1
        pos += length
        if pos > limit:
            return None
    return pos


def try_parse(data, index_pos, table_start, tokens):
    """Locate num_syms / relative_base / offsets by decoding names and validating
    the tables the 6.1 emitter places after them (markers, seqs_of_names).
    Labels are 8-byte aligned, so zero padding is allowed before each."""
    scan_start = max(0, table_start - 4 * 1024 * 1024)
    for num_pos in range(scan_start, table_start, 4):
        relative_base = struct.unpack_from("<Q", data, num_pos - 8)[0]
        if not 0xFFFF000000000000 <= relative_base <= 0xFFFFFFFFFFFFFFFF:
            continue
        num_syms = struct.unpack_from("<I", data, num_pos)[0]
        if not 10000 <= num_syms <= 800000:
            continue
        markers = (num_syms + 255) // 256
        for pad_a in range(0, 41):
            names_start = num_pos + 4 + pad_a
            if names_start >= table_start:
                break
            if any(data[num_pos + 4:names_start]):
                continue
            end = decode_end(data, names_start, num_syms, table_start)
            if end is None:
                continue
            for pad_b in list(range(0, 41)) + [None]:
                markerless = pad_b is None
                markers_pos = end if markerless else end + pad_b
                if not markerless:
                    if markers_pos + 4 * markers > table_start:
                        break
                    if any(data[end:markers_pos]):
                        continue
                    marker_values = struct.unpack_from(f"<{markers}I", data, markers_pos)
                    if marker_values[0] != 0 or any(
                            marker_values[i] >= marker_values[i + 1]
                            for i in range(markers - 1)):
                        continue
                    if marker_values[-1] >= end - names_start:
                        continue
                    seqs_start = markers_pos + 4 * markers
                else:
                    seqs_start = end
                if seqs_start + 3 * num_syms > table_start:
                    continue
                seqs = data[seqs_start:seqs_start + 3 * num_syms]
                if any(((seqs[i] << 16) | (seqs[i + 1] << 8) | seqs[i + 2]) >= num_syms
                       for i in range(0, 3 * num_syms, 3)):
                    continue
                if len(data[seqs_start + 3 * num_syms:table_start]) > 40:
                    continue
                if any(data[seqs_start + 3 * num_syms:table_start]):
                    continue
                offsets_pos = num_pos - 8 - 4 * num_syms
                if offsets_pos < 0:
                    continue
                offsets = struct.unpack_from(f"<{num_syms}I", data, offsets_pos)
                # The last symbols can live in .bss, past the end of the Image.
                if offsets[0] > 0x200000 or offsets[-1] > 0x8000000:
                    continue
                if any(offsets[i] > offsets[i + 1] for i in range(num_syms - 1)):
                    continue
                return {
                    "index_pos": index_pos, "table_start": table_start,
                    "num_pos": num_pos, "names_start": names_start,
                    "markers_pos": markers_pos, "seqs_pos": seqs_start,
                    "num_syms": num_syms, "relative_base": relative_base,
                    "offsets_pos": offsets_pos,
                }
    return None


def main():
    data = IMAGE.read_bytes()
    digest = hashlib.sha256(data).hexdigest()

    chosen = None
    tried = 0
    # Tables whose tokens are all one byte are coincidental; keep distinctive ones.
    seen_tables = {}
    for index_pos, table_start, tokens in find_token_tables(data):
        if sum(1 for t in tokens if len(t) >= 5) < 5:
            continue
        seen_tables.setdefault(table_start, (index_pos, tokens))
    for table_start, (index_pos, tokens) in seen_tables.items():
        tried += 1
        parsed = try_parse(data, index_pos, table_start, tokens)
        if parsed:
            chosen = (parsed, tokens)
            break
    if not chosen:
        raise SystemExit(f"no consistent kallsyms parse among {tried} candidate tables")

    parsed, tokens = chosen
    num_syms = parsed["num_syms"]
    names_start = parsed["names_start"]
    offsets = struct.unpack_from(f"<{num_syms}I", data, parsed["offsets_pos"])

    pos = names_start
    records = []
    for offset in offsets:
        length = data[pos]
        pos += 1
        if length & 0x80:
            length = (length & 0x7F) | (data[pos] << 7)
            pos += 1
        pieces = []
        for _ in range(length):
            pieces.append(tokens[data[pos]])
            pos += 1
        name = b"".join(pieces).decode("latin1")
        if name:
            records.append((parsed["relative_base"] + offset, name[0], name[1:]))

    assert pos <= parsed["markers_pos"], "names must end before markers"
    names = {name for _, _, name in records}
    assert {"init_task", "commit_creds"} <= names, "sanity names missing"

    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "kallsyms-symbols.tsv").open("w") as stream:
        stream.write("# address\ttype\tname\n")
        for address, sym_type, name in records:
            stream.write(f"{address:016x}\t{sym_type}\t{name}\n")
    with (OUT / "ghidra-labels.txt").open("w") as stream:
        for address, sym_type, name in records:
            stream.write(f"{name}@{address:016x}\n")

    meta = {
        "image": str(IMAGE.relative_to(ROOT)) if IMAGE.is_relative_to(ROOT) else str(IMAGE),
        "image_sha256": digest,
        "candidate_tables_tried": tried,
        "located": {k: (hex(v) if isinstance(v, int) else v) for k, v in parsed.items()},
        "relative_base_is_text": True,
        "num_syms": num_syms,
        "symbols_with_names": len(records),
        "names_present": sorted(names & {"init_task", "commit_creds", "schedule", "start_kernel"}),
        "limits": [
            "Names come from the in-image kallsyms table; addresses are link-time, KASLR-independent.",
            "Type letters are kallsyms type characters, not Ghidra data types.",
            "Absent kallsyms marker array: detected, not assumed.",
        ],
    }
    (OUT / "kallsyms.json").write_text(json.dumps(meta, indent=2) + "\n")
    print("relative_base", hex(parsed["relative_base"]))
    print("num_syms", num_syms, "named", len(records), "candidates tried", tried)
    print("sanity:", meta["names_present"])
    print("sample:", [(hex(a), t, n) for a, t, n in records[:4]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", default=str(DEFAULT_IMAGE))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    IMAGE = Path(args.image).resolve()
    OUT = Path(args.out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    main()
