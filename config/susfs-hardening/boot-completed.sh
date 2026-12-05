#!/system/bin/sh
set -eu
MODDIR=${0%/*}
. "$MODDIR/common.sh"
start_stage boot-completed
[ "$(cat "$STATE/post-fs-data.status" 2>/dev/null || true)" = configured ] || die 'post-fs-data did not complete in this boot'
run_susfs enable_log 0
run_susfs enable_avc_log_spoofing 1
register_paths
register_maps
configure_priority_filter
run_susfs hide_sus_mnts_for_non_su_procs 1
