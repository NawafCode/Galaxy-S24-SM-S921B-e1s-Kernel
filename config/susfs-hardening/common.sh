#!/system/bin/sh
# Shared by the boot hooks. State is private and tied to the current boot.
umask 077
S="$MODDIR/ksu_susfs"
KSUD=/data/adb/ksud
STATE="$MODDIR/state"
BOOT_ID_FILE=/proc/sys/kernel/random/boot_id
BOOTCONFIG_FILE=/proc/bootconfig

die() {
    printf 'ERROR: %s\n' "$*" >&2
    [ -z "${LOG:-}" ] || printf 'ERROR: %s\n' "$*" >> "$LOG"
    exit 1
}

finish_stage() {
    result=$1
    trap - EXIT
    if [ "$result" -eq 0 ]; then status=configured; else status=failed; fi
    printf '%s\n' "$status" > "$STATE/$PHASE.status"
    printf 'stage=%s result=%s exit=%s\n' "$PHASE" "$status" "$result" >> "$LOG"
    exit "$result"
}

start_stage() {
    PHASE=$1
    [ "$(id -u)" = 0 ] || die 'Root is required'
    mkdir -p "$STATE"
    chmod 700 "$STATE"
    boot_id=$(cat "$BOOT_ID_FILE")
    [ -n "$boot_id" ] || die 'Cannot identify the current boot'
    previous_boot=$(cat "$STATE/boot-id" 2>/dev/null || true)
    if [ "$previous_boot" != "$boot_id" ]; then
        rm -f "$STATE/path-loops" "$STATE/post-fs-data.status" "$STATE/boot-completed.status"
        printf '%s\n' "$boot_id" > "$STATE/boot-id"
    fi
    LOG="$STATE/$PHASE.log"
    : > "$LOG"
    printf 'running\n' > "$STATE/$PHASE.status"
    trap 'finish_stage $?' EXIT
    [ -x "$S" ] || die 'Bundled ksu_susfs is missing or not executable'
    run_susfs show version
    if "$S" show enabled_features > "$STATE/features" 2>> "$LOG"; then
        cat "$STATE/features" >> "$LOG"
    else
        die 'SuSFS feature query failed'
    fi
    for feature in SUS_PATH SUS_MOUNT SUS_MAP SPOOF_UNAME SPOOF_CMDLINE_OR_BOOTCONFIG ENABLE_LOG PRIORITY_UID_FILTER; do
        grep -qx "CONFIG_KSU_SUSFS_$feature" "$STATE/features" || die "Missing SuSFS feature: $feature"
    done
}

run_checked() {
    printf '+ %s\n' "$*" >> "$LOG"
    if "$@" >> "$LOG" 2>&1; then
        return 0
    else
        rc=$?
        printf 'FAILED (%s): %s\n' "$rc" "$*" >> "$LOG"
        return "$rc"
    fi
}

run_susfs() {
    run_checked "$S" "$@"
}

register_paths() {
    touch "$STATE/path-loops"
    while IFS= read -r path || [ -n "$path" ]; do
        case "$path" in
            ''|'#'*) continue ;;
            /|/proc|/sys|/system|/data|/vendor|/dev) die "Refusing broad hidden path: $path" ;;
            /*) ;;
            *) die "Hidden path must be absolute: $path" ;;
        esac
        # The kernel loop restores inode flags when eligible apps are spawned.
        # Do not append duplicate kernel loop entries on a same-boot retry.
        if ! grep -Fxq "$path" "$STATE/path-loops"; then
            run_susfs add_sus_path_loop "$path"
            printf '%s\n' "$path" >> "$STATE/path-loops"
        fi
        # Some vendor images list entries that stat() reports but open() cannot
        # resolve (phantom files). The tool calls realpath() and rejects them;
        # keep the loop entry, note the gap, and let later paths register.
        run_susfs add_sus_path "$path" || \
            printf 'warning: path rejected by tool: %s\n' "$path" >> "$LOG"
    done < "$MODDIR/hidden-paths.txt"
}

register_maps() {
    while IFS= read -r path || [ -n "$path" ]; do
        case "$path" in ''|'#'*) continue ;; /*) ;; *) die "Mapped path must be absolute: $path" ;; esac
        [ -r "$path" ] || die "Configured map file is missing or unreadable: $path"
        run_susfs add_sus_map "$path"
    done < "$MODDIR/hidden-maps.txt"
}

configure_bootconfig() {
    [ -r "$BOOTCONFIG_FILE" ] || die 'This module requires /proc/bootconfig'
    # Preserve this device's identifiers and firmware values. Replace only the
    # boot-state fields; never ship a captured bootconfig from another device.
    sed -f "$MODDIR/bootconfig.sed" "$BOOTCONFIG_FILE" > "$STATE/bootconfig.txt"
    size=$(wc -c < "$STATE/bootconfig.txt")
    [ "$size" -gt 0 ] && [ "$size" -lt 8192 ] || die 'Bootconfig exceeds the SuSFS tool buffer'
    run_susfs set_cmdline_or_bootconfig "$STATE/bootconfig.txt"
}

configure_priority_filter() {
    packages=$(awk '!/^[[:space:]]*(#|$)/ { if ($0 !~ /^[A-Za-z0-9_]+(\.[A-Za-z0-9_]+)+$/) exit 1; printf "%s%s", sep, $0; sep="," }' "$MODDIR/priority-packages.txt") || die 'Invalid priority package list'
    # An empty list means this module does not take ownership of the global filter.
    [ -z "$packages" ] || run_susfs set_priority_uid_filter "$packages"
}
