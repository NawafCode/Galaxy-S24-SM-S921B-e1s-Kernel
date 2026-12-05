#!/system/bin/sh
# KernelSU installer checks for the e1s power module.
[ "${KSU:-}" = true ] || abort 'Install with a compatible KernelSU/BakaSU manager'
[ "${ARCH:-}" = arm64 ] || abort 'This module supports arm64 only'
for knob in \
    /sys/kernel/percent_margin/cpucl0_margin_percent \
    /sys/kernel/gpu/gpu_max_clock; do
    [ -e "$knob" ] || abort "Kernel control missing: $knob"
done
chmod 700 "$MODPATH"/*.sh || abort 'Cannot set module script permissions'
chmod 600 "$MODPATH"/module.prop "$MODPATH"/config.conf || \
    abort 'Cannot set module data permissions'
ui_print 'Power profile will be applied on boot.'
ui_print 'Default profile is stock. Switch with: sh /data/adb/modules/e1s_power/apply.sh battery'
