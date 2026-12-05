"""Check the built kernel's config and actual SuSFS symbol-display predicate.

This is a build guard, not an Android app-visibility or attestation test.
"""

import gzip
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import tempfile

ROOT_NAME = re.compile(r'(^|_)ksu(?:_|d|$)|susfs|kernelsu|resuki|bakasu|selinux_hide', re.I)


def visible_symbols(work, names, scratch):
    source = (work / 'kernel/kernel/kallsyms.c').read_text()
    function = source[source.index('static int s_show('):source.index('static const struct seq_operations kallsyms_op')]
    header = (work / 'kernel/include/linux/susfs_def.h').read_text()
    helper = re.search(r'static inline bool susfs_starts_with\([^\n]+\{.*?\n\}', header, re.S).group()
    # Compile the real function, replacing only the seq_file output plumbing.
    # A Python copy of the predicate could agree with its own mistakes.
    shim = '''#include <stdio.h>
#include <string.h>
#include <stdbool.h>
#include <ctype.h>
#define CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS 1
struct kallsym_iter { char name[2048], module_name[64], type; bool exported, show_value; unsigned long value; };
struct seq_file { void *private; };
static unsigned displayed;
static int seq_printf(struct seq_file *m, const char *fmt, ...) { (void)m; (void)fmt; displayed++; return 0; }
'''
    main = r'''
int main(void) {
    struct kallsym_iter iter = { .type = 'T' };
    struct seq_file m = { .private = &iter };
    while (fgets(iter.name, sizeof(iter.name), stdin)) {
        iter.name[strcspn(iter.name, "\n")] = 0;
        displayed = 0;
        if (s_show(&m, NULL)) return 2;
        if (displayed) puts(iter.name);
    }
    return 0;
}
'''
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hiding-check-', dir=scratch) as tmp:
        c = Path(tmp) / 'filter.c'
        executable = Path(tmp) / 'filter'
        c.write_text(shim + helper + '\n' + function + main)
        subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Werror', str(c), '-o', str(executable)], check=True)
        result = subprocess.run([str(executable)], input='\n'.join(names) + '\n',
                                capture_output=True, text=True, check=True)
    return result.stdout.splitlines()


def verify(root, work, dist):
    image = (dist / 'Image').read_bytes()
    symbols = {parts[2]: int(parts[0], 16) for line in (dist / 'System.map').read_text().splitlines()
               if len(parts := line.split()) == 3}
    base = symbols['_text']
    start, end = (symbols[k] - base for k in ('kernel_config_data', 'kernel_config_data_end'))
    if image[start - 8:start] != b'IKCFG_ST' or image[end:end + 8] != b'IKCFG_ED':
        raise ValueError('Embedded config bounds do not match System.map')
    config = gzip.decompress(image[start:end])
    if config != (root / 'config/stock_defconfig').read_bytes():
        raise ValueError('Embedded config differs from the reviewed template')
    if re.search(rb'kernelsu|susfs|bakasu|resukisu|simonpunk', config, re.I):
        raise ValueError('Root identifiers remain in the exposed config')
    built_config = (dist / '.config').read_text().splitlines()
    for expected in ('CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS=y', 'CONFIG_KSU_SUSFS_SUS_PATH=y'):
        if expected not in built_config:
            raise ValueError('Required hiding option absent: ' + expected)
    count = struct.unpack_from('<I', image, symbols['kallsyms_num_syms'] - base)[0]
    tokens = []
    for offset in struct.unpack_from('<256H', image, symbols['kallsyms_token_index'] - base):
        pos = symbols['kallsyms_token_table'] - base + offset
        tokens.append(image[pos:image.index(b'\0', pos)].decode())
    names = []
    pos = symbols['kallsyms_names'] - base
    for _ in range(count):
        length = image[pos]
        pos += 1
        if length & 128:
            length = (length & 127) | (image[pos] << 7)
            pos += 1
        expanded = ''.join(tokens[t] for t in image[pos:pos + length])
        pos += length
        names.append(expanded[1:])
    # Include positive/negative controls and aliases even when LTO drops them.
    controls = ['linux_banner', 'skb_checksum', 'is_ksud_exists', 'selinux_hide_mutex',
                '__initstub__kmod_kernelsu__test', '__kstrtabns_ksu_handle_execveat']
    visible = visible_symbols(work, names + controls, root / 'out/tmp')
    leaks = sorted({name for name in visible if ROOT_NAME.search(name)})
    if leaks:
        raise ValueError('Root names pass the SuSFS kallsyms filter: ' + ', '.join(leaks))
    if 'linux_banner' not in visible or 'skb_checksum' not in visible:
        raise ValueError('The symbol filter hides ordinary control symbols')
    susfs = (work / 'kernel/fs/susfs.c').read_text()
    if 'DEFINE_STATIC_KEY_FALSE(susfs_is_log_enabled);' not in susfs:
        raise ValueError('SuSFS diagnostic logging must default off')
    paths = (root / 'config/susfs-hardening/hidden-paths.txt').read_text().splitlines()
    if '/sys/kernel/btf' not in paths:
        raise ValueError('SuSFS BTF path rule missing')
    return {'embedded_config_sha256': hashlib.sha256(config).hexdigest(),
            'embedded_config_root_markers': 0, 'kallsyms_decoded': count,
            'matching_root_names': sum(bool(ROOT_NAME.search(n)) for n in names),
            'unfiltered_root_names': leaks, 'log_default': 'off',
            'btf_strategy': 'SuSFS SUS_PATH on /sys/kernel/btf; keep BTF for vendor KMI',
            'runtime_app_visibility_tested': False}
