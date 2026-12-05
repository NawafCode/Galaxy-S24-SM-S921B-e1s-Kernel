"""Build the pinned SuSFS helper and a separate KernelSU module ZIP."""

import hashlib
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import zipfile

MODULE_FILES = (
    'module.prop', 'customize.sh', 'common.sh', 'post-fs-data.sh',
    'boot-completed.sh', 'identity.conf', 'bootconfig.sed',
    'hidden-paths.txt', 'hidden-maps.txt', 'priority-packages.txt',
)


def package_module(root, work, stage, assets, info, stamp):
    source = root / '.cache/susfs'
    revision = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    dirty = subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain'], text=True)
    if revision != info['susfs_sha'] or dirty:
        raise ValueError('SuSFS helper source differs from the verified kernel input')
    # Copy source only; never modify the reusable upstream checkout or reuse a
    # prebuilt helper from a potentially different UAPI revision.
    tool = stage / 'susfs-tool'
    shutil.copytree(source / 'ksu_susfs/jni', tool / 'jni')
    subprocess.run([str(work / 'prebuilts/ndk-r23/ndk-build'), '-C', str(tool),
                    'APP_ABI=arm64-v8a', 'APP_PLATFORM=android-31',
                    f'APP_CFLAGS=-ffile-prefix-map={tool}=/usr/src/ksu_susfs -fdebug-prefix-map={tool}=/usr/src/ksu_susfs'], check=True)
    binary = (tool / 'libs/arm64-v8a/ksu_susfs').read_bytes()
    if binary[:6] != b'\x7fELF\x02\x01' or struct.unpack_from('<H', binary, 18)[0] != 183:
        raise ValueError('SuSFS helper is not a little-endian ARM64 ELF')
    payload = {name: (root / 'config/susfs-hardening' / name).read_bytes() for name in MODULE_FILES}
    payload['ksu_susfs'] = binary
    payload['skip_mount'] = b''
    payload['source-revision.txt'] = (revision + '\n').encode()
    # Include the exact helper source and its upstream license with the binary.
    for path in sorted((tool / 'jni').rglob('*')):
        if path.is_file():
            payload['tool-source/jni/' + path.relative_to(tool / 'jni').as_posix()] = path.read_bytes()
    license_file = next((source / n for n in ('LICENSE', 'LICENSE.md', 'COPYING') if (source / n).is_file()), None)
    if license_file is None:
        raise ValueError('SuSFS source license missing')
    payload['tool-source/LICENSE'] = license_file.read_bytes()
    name = f'SuSFS-e1s-{revision[:7]}-{stamp:%Y%m%d-%H%M}.zip'
    with zipfile.ZipFile(assets / name, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, data in sorted(payload.items()):
            entry = zipfile.ZipInfo(relative, stamp.timetuple()[:6])
            entry.create_system = 3
            mode = 0o700 if relative.endswith('.sh') or relative == 'ksu_susfs' else 0o600
            entry.external_attr = (stat.S_IFREG | mode) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, data)
    with zipfile.ZipFile(assets / name) as archive:
        if archive.testzip() or set(archive.namelist()) != set(payload):
            raise ValueError('SuSFS module archive failed validation')
        if any(archive.read(n) != data for n, data in payload.items()):
            raise ValueError('SuSFS module archive payload changed')
    return name, hashlib.sha256(binary).hexdigest()
