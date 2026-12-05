"""Package the e1s power profile module."""

import hashlib
from pathlib import Path
import stat
import zipfile

FILES = ('module.prop', 'config.conf', 'common.sh', 'post-fs-data.sh',
         'boot-completed.sh', 'apply.sh', 'customize.sh')


def package_power(root, assets, stamp):
    source = root / 'config/power-tuning'
    payload = {}
    for name in FILES:
        path = source / name
        if not path.is_file():
            raise ValueError('Power module file missing: ' + name)
        payload[name] = path.read_bytes()
    version = next(line.split('=', 1)[1] for line in payload['module.prop'].decode().splitlines()
                   if line.startswith('version='))
    name = f'e1s-power-{version}.zip'
    with zipfile.ZipFile(assets / name, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, data in sorted(payload.items()):
            entry = zipfile.ZipInfo(relative, stamp.timetuple()[:6])
            entry.create_system = 3
            mode = 0o700 if relative.endswith('.sh') else 0o600
            entry.external_attr = (stat.S_IFREG | mode) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, data)
    with zipfile.ZipFile(assets / name) as archive:
        if archive.testzip() or set(archive.namelist()) != set(payload):
            raise ValueError('Power module archive failed validation')
        if any(archive.read(n) != data for n, data in payload.items()):
            raise ValueError('Power module archive payload changed')
    return name, hashlib.sha256((assets / name).read_bytes()).hexdigest()
