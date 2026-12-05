#!/system/bin/sh
set -eu
MODDIR=${0%/*}
. "$MODDIR/common.sh"
start_stage post-fs-data
run_susfs enable_log 0
run_susfs enable_avc_log_spoofing 1
# Preserve the existing Android property overrides alongside SuSFS's kernel
# view. These change displayed properties, not the hardware boot state.
run_checked "$KSUD" resetprop ro.boot.flash.locked 1
run_checked "$KSUD" resetprop ro.boot.warranty_bit 0
run_checked "$KSUD" resetprop ro.warranty_bit 0
run_checked "$KSUD" resetprop ro.boot.vbmeta.device_state locked
run_checked "$KSUD" resetprop ro.secureboot.lockstate locked
. "$MODDIR/identity.conf"
run_susfs set_uname "$KERNEL_RELEASE" "$KERNEL_VERSION"
configure_bootconfig
register_paths
register_maps
# The global mount-visibility toggle waits until boot-completed so that
# Zygisk can finish initializing. Per-app unmount policy still applies.
