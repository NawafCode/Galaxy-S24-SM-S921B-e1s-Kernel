#!/system/bin/sh
# Shared profile logic for the e1s power module.
# SYS/CPU_DIR/GPU_DIR/THERMAL_DIR/SETTINGS are overridable for host tests.
SYS=${SYS:-/sys}
MARGIN_DIR=${MARGIN_DIR:-$SYS/kernel/percent_margin}
CPU_DIR=${CPU_DIR:-$SYS/devices/system/cpu/cpufreq}
GPU_DIR=${GPU_DIR:-$SYS/kernel/gpu}
THERMAL_DIR=${THERMAL_DIR:-$SYS/class/thermal}
SETTINGS=${SETTINGS:-settings}
STATE=${STATE:-$MODDIR/state}
LOG=${LOG:-$STATE/apply.log}

mkdir -p "$STATE"
chmod 700 "$STATE" 2>/dev/null

log() {
    printf '%s\n' "$*" >> "$LOG"
}

write_knob() {
    path=$1
    value=$2
    name=$3
    if [ ! -e "$path" ]; then
        log "skip missing $name"
        return 0
    fi
    if printf '%s\n' "$value" > "$path" 2>>"$LOG"; then
        log "set $name=$value"
    else
        log "warning: rejected $name=$value"
    fi
    return 0
}

read_config() {
    PROFILE=stock
    CPU_MARGIN= DSU_MARGIN= MIF_MARGIN= INT_MARGIN= G3D_MARGIN=
    GPU_MAX_CLOCK= REFRESH_RATE=
    if [ -f "$MODDIR/config.conf" ]; then
        . "$MODDIR/config.conf"
    fi
    [ -n "${PROFILE:-}" ] || PROFILE=stock
}

profile_values() {
    case "$PROFILE" in
        stock)
            # Nothing tuned: no voltage margin and Samsung's stock limits.
            p_cpu=0; p_dsu=0; p_mif=0; p_int=0; p_g3d=0
            p_gpu_max=1095000; p_refresh=auto; p_cap=0; p_thermal=0
            ;;
        battery)
            # Stock voltage; CPU and GPU caps plus a 60 Hz ceiling.
            p_cpu=0; p_dsu=0; p_mif=0; p_int=0; p_g3d=0
            p_gpu_max=800000; p_refresh=60; p_cap=1; p_thermal=0
            ;;
        performance)
            # Stock voltage and limits; raise the thermal trips by 5 C.
            p_cpu=0; p_dsu=0; p_mif=0; p_int=0; p_g3d=0
            p_gpu_max=1095000; p_refresh=120; p_cap=0; p_thermal=1
            ;;
        *)
            log "unknown profile: $PROFILE"
            return 1
            ;;
    esac
    [ -n "${CPU_MARGIN:-}" ] && p_cpu=$CPU_MARGIN
    [ -n "${DSU_MARGIN:-}" ] && p_dsu=$DSU_MARGIN
    [ -n "${MIF_MARGIN:-}" ] && p_mif=$MIF_MARGIN
    [ -n "${INT_MARGIN:-}" ] && p_int=$INT_MARGIN
    [ -n "${G3D_MARGIN:-}" ] && p_g3d=$G3D_MARGIN
    [ -n "${GPU_MAX_CLOCK:-}" ] && p_gpu_max=$GPU_MAX_CLOCK
    [ -n "${REFRESH_RATE:-}" ] && p_refresh=$REFRESH_RATE
    return 0
}

apply_margins() {
    for domain in cpucl0 cpucl1 cpucl1l cpucl1h cpucl2; do
        write_knob "$MARGIN_DIR/${domain}_margin_percent" "$p_cpu" "margin $domain"
    done
    write_knob "$MARGIN_DIR/dsu_margin_percent" "$p_dsu" "margin dsu"
    write_knob "$MARGIN_DIR/mif_margin_percent" "$p_mif" "margin mif"
    write_knob "$MARGIN_DIR/int_margin_percent" "$p_int" "margin int"
    write_knob "$MARGIN_DIR/g3d_margin_percent" "$p_g3d" "margin g3d"
}

apply_cpu() {
    write_knob "$CPU_DIR/policy0/scaling_governor" energy_aware "governor cpu0"
    write_knob "$CPU_DIR/policy4/scaling_governor" energy_aware "governor cpu4"
    write_knob "$CPU_DIR/policy7/scaling_governor" energy_aware "governor cpu7"
    write_knob "$CPU_DIR/policy9/scaling_governor" energy_aware "governor cpu9"
    if [ "$p_cap" = 1 ]; then
        write_knob "$CPU_DIR/policy0/scaling_max_freq" 1728000 "max cpu0"
        write_knob "$CPU_DIR/policy4/scaling_max_freq" 2304000 "max cpu4"
        write_knob "$CPU_DIR/policy7/scaling_max_freq" 2400000 "max cpu7"
        write_knob "$CPU_DIR/policy9/scaling_max_freq" 2592000 "max cpu9"
    else
        write_knob "$CPU_DIR/policy0/scaling_max_freq" 1959000 "max cpu0"
        write_knob "$CPU_DIR/policy4/scaling_max_freq" 2592000 "max cpu4"
        write_knob "$CPU_DIR/policy7/scaling_max_freq" 2900000 "max cpu7"
        write_knob "$CPU_DIR/policy9/scaling_max_freq" 3207000 "max cpu9"
    fi
}

apply_gpu() {
    write_knob "$GPU_DIR/gpu_max_clock" "$p_gpu_max" "gpu max"
}

settings_put() {
    # SettingsProvider can return success while its binder transaction failed,
    # and a failed call can print to stdout. Verify the stored value instead.
    key=$1
    value=$2
    attempts=0
    while [ "$attempts" -lt 3 ]; do
        "$SETTINGS" put system "$key" "$value" >/dev/null 2>&1
        current=$("$SETTINGS" get system "$key" 2>/dev/null)
        if [ "$current" = "$value" ]; then
            return 0
        fi
        attempts=$((attempts + 1))
        sleep 1
    done
    return 1
}

apply_refresh() {
    command -v "$SETTINGS" >/dev/null 2>&1 || {
        log "skip missing $SETTINGS"
        return 0
    }
    if [ "$p_refresh" = auto ]; then
        for key in peak_refresh_rate min_refresh_rate; do
            current=$("$SETTINGS" get system "$key" 2>/dev/null || true)
            case $current in
                ''|null) log "refresh $key already default" ;;
                *)
                    if "$SETTINGS" delete system "$key" >/dev/null 2>&1; then
                        log "restored refresh $key"
                    else
                        log "warning: cannot delete $key"
                    fi
                    ;;
            esac
        done
        return 0
    fi
    if settings_put peak_refresh_rate "$p_refresh"; then
        log "set peak_refresh_rate=$p_refresh"
    else
        log "warning: cannot set peak_refresh_rate=$p_refresh"
    fi
    if [ "$p_refresh" = 60 ]; then
        min_refresh=60
    else
        # 10 Hz keeps LTPO low-rate idle while peak stays at the profile rate.
        min_refresh=10
    fi
    if settings_put min_refresh_rate "$min_refresh"; then
        log "set min_refresh_rate=$min_refresh"
    else
        log "warning: cannot set min_refresh_rate=$min_refresh"
    fi
    log "set refresh=$p_refresh"
}

THERMAL_BASE="$STATE/thermal-base"

capture_thermal_base() {
    [ -f "$THERMAL_BASE" ] && return 0
    : > "$THERMAL_BASE"
    for zone in 0 1 2 3 4; do
        for trip in 1 2 3 4 5; do
            path="$THERMAL_DIR/thermal_zone$zone/trip_point_${trip}_temp"
            [ -r "$path" ] && printf '%s %s %s\n' "$zone" "$trip" "$(cat "$path")" >> "$THERMAL_BASE"
        done
    done
}

apply_thermal() {
    capture_thermal_base
    [ -s "$THERMAL_BASE" ] || return 0
    while read -r zone trip base; do
        path="$THERMAL_DIR/thermal_zone$zone/trip_point_${trip}_temp"
        if [ "$p_thermal" = 1 ]; then
            write_knob "$path" $((base + 5000)) "thermal zone$zone trip$trip"
        else
            write_knob "$path" "$base" "thermal zone$zone trip$trip"
        fi
    done < "$THERMAL_BASE"
}

apply_all() {
    apply_margins
    apply_cpu
    apply_gpu
    apply_refresh
    apply_thermal
}

write_status() {
    stage=$1
    result=$2
    printf '%s\n' "$result" > "$STATE/$stage.status"
}
