#!/system/bin/sh
# KernelSU supplies abort(), ui_print() and MODPATH when installing the ZIP.
[ "${KSU:-}" = true ] || abort 'Install with a compatible KernelSU/BakaSU manager'
[ "${ARCH:-}" = arm64 ] || abort 'This module supports arm64 only'
chmod 700 "$MODPATH/ksu_susfs" || abort 'Cannot set tool permissions'
"$MODPATH/ksu_susfs" show version || abort 'The running kernel does not support this SuSFS tool'
features=$("$MODPATH/ksu_susfs" show enabled_features) || abort 'SuSFS feature query failed'
for feature in SUS_PATH SUS_MOUNT SUS_MAP SPOOF_UNAME SPOOF_CMDLINE_OR_BOOTCONFIG ENABLE_LOG PRIORITY_UID_FILTER; do
    printf '%s\n' "$features" | grep -qx "CONFIG_KSU_SUSFS_$feature" || abort "Missing SuSFS feature: $feature"
done
chmod 700 "$MODPATH" "$MODPATH"/*.sh || abort 'Cannot set module permissions'
chmod 600 "$MODPATH"/*.txt "$MODPATH"/*.conf "$MODPATH"/*.sed "$MODPATH/module.prop" || abort 'Cannot set data permissions'
ui_print 'SuSFS setup will run after reboot. Enable unmount for the apps to hide from.'
ui_print 'Check state/post-fs-data.status and state/boot-completed.status after boot.'
