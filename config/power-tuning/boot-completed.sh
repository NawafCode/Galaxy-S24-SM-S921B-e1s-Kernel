#!/system/bin/sh
set -eu
case $0 in */*) MODDIR=${0%/*} ;; *) MODDIR=. ;; esac
LOG="$MODDIR/state/boot-completed.log"
. "$MODDIR/common.sh"
: > "$LOG"
read_config
if profile_values; then
    # Reapply after boot services, which may restore their own CPU limits.
    apply_margins
    apply_cpu
    apply_gpu
    apply_refresh
    apply_thermal
    write_status boot-completed configured
    log "stage=boot-completed result=configured profile=$PROFILE"
else
    write_status boot-completed failed
    log "stage=boot-completed result=failed profile=$PROFILE"
    exit 1
fi
