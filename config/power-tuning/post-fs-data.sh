#!/system/bin/sh
set -eu
case $0 in */*) MODDIR=${0%/*} ;; *) MODDIR=. ;; esac
LOG="$MODDIR/state/post-fs-data.log"
. "$MODDIR/common.sh"
: > "$LOG"
read_config
if profile_values; then
    apply_margins
    apply_cpu
    write_status post-fs-data configured
    log "stage=post-fs-data result=configured profile=$PROFILE"
else
    write_status post-fs-data failed
    log "stage=post-fs-data result=failed profile=$PROFILE"
    exit 1
fi
