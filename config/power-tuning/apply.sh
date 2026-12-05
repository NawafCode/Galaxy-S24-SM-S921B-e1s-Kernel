#!/system/bin/sh
# Apply a profile now, or inspect the active one.
# usage: apply.sh [stock|battery|performance|status]
set -eu
case $0 in */*) MODDIR=${0%/*} ;; *) MODDIR=. ;; esac
LOG="$MODDIR/state/apply.log"
. "$MODDIR/common.sh"
: > "$LOG"
read_config

case "${1:-}" in
    '')
        ;;
    status)
        echo "profile=$PROFILE"
        for d in cpucl0 cpucl1l cpucl1h cpucl2 dsu mif int g3d; do
            [ -r "$MARGIN_DIR/${d}_margin_percent" ] && \
                echo "$d=$(cat "$MARGIN_DIR/${d}_margin_percent")"
        done
        [ -r "$GPU_DIR/gpu_max_clock" ] && echo "gpu_max=$(cat "$GPU_DIR/gpu_max_clock")"
        for p in 0 4 7 9; do
            [ -r "$CPU_DIR/policy$p/scaling_max_freq" ] && \
                echo "cpu${p}_max=$(cat "$CPU_DIR/policy$p/scaling_max_freq")"
        done
        exit 0
        ;;
    stock|battery|performance)
        sed -i "s/^PROFILE=.*/PROFILE=$1/" "$MODDIR/config.conf"
        PROFILE=$1
        ;;
    *)
        echo "usage: $0 [stock|battery|performance|status]" >&2
        exit 2
        ;;
esac

if ! profile_values; then
    write_status apply failed
    exit 1
fi
apply_all
write_status apply configured
echo "applied profile=$PROFILE"
echo "voltage: cpu=$p_cpu dsu=$p_dsu mif=$p_mif int=$p_int g3d=$p_g3d"
echo "limits: gpu_max=$p_gpu_max cpu_cap=$p_cap refresh=$p_refresh thermal_plus5c=$p_thermal"
