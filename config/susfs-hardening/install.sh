#!/system/bin/sh
# Use the manager's normal staged installer rather than overwriting active hooks.
set -eu
[ "$(id -u)" = 0 ] || { echo 'Root is required' >&2; exit 1; }
[ "$#" -eq 1 ] && [ -f "$1" ] || { echo 'Usage: install.sh /path/to/SuSFS-e1s-*.zip' >&2; exit 1; }
[ -x /data/adb/ksud ] || { echo 'KernelSU daemon not found' >&2; exit 1; }
exec /data/adb/ksud module install "$1"
