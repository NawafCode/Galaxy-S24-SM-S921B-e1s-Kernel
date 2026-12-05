# Galaxy S24 — SM-S921B (e1s)

[Arabic README](README.AR.MD)

Kernel for the Samsung Galaxy S24 SM-S921B, based on Samsung's DZG1 source. It includes [BakaSU](https://github.com/Baka-SU/BakaSU) (formerly ReSukiSU) and SuSFS, and uses Samsung's Bazel/Kleaf build system.

**Tested on SM-S921B with firmware `S921BXXSGDZG1`.** Boot, root permissions, preinit, and module checks passed on 2026-11-02. The 2026-11-18 and 2026-11-19 releases also booted with the shipped SuSFS module and passed the app-context hiding checks; the 19 November build ships stock power settings after the undervolt was reverted. See [Validation](#validation) for the results and remaining checks.

Source and tool files are available in the `build-inputs-v1` release. See [Automatic builds](#automatic-builds) to set up GitHub Actions in a fork.

## Build

Requirements: Linux x86_64, Python 3.12+, Git, curl, tar, zstd, zip, unzip, make, a host C compiler (cc), util-linux, and coreutils. Allow about 100 GiB of free space.

```bash
git clone https://github.com/NawafCode/Galaxy-S24-SM-S921B-e1s-Kernel.git
cd Galaxy-S24-SM-S921B-e1s-Kernel
./build.sh
```

This command downloads and checks the inputs, adds root support, builds the kernel, and saves the packages locally. Flashing the phone is a separate step; publishing is handled by GitHub Actions.

The build keeps its temporary files and Bazel sandbox under `out/tmp/` on the
repository disk, because a small `/tmp` quota (for example a shared tmpfs) fails
the kernel configuration step with `Disk quota exceeded`.

Two build-speed controls: `JOBS` sets parallelism (default: every CPU core) and `FAST=1`
adds Kleaf's fast config, which skips parts of the release pipeline and is meant
for iteration, not for packages you ship.

```bash
JOBS=24 ./build.sh
FAST=1 ./build.sh
```

GPU does not accelerate this build; clang is CPU-bound and Bazel has no GPU
backend here.

Build inputs are hashed into a build ID before the build starts and checked
again just before packaging. If a script, patch, or config changes while the
build runs, packaging stops so the packages always match their recorded ID.

- `./build.sh --prepare`: prepare the source and tools only.
- `./build.sh --config`: generate the kernel configuration.
- `./build.sh --build`: build and package (the default).
- `./build.sh --package`: repackage the last successful build using the same build inputs.
- `./build.sh --help`: show the available options.

## Output

The `release/` folder contains the AnyKernel3 ZIP, `boot.img`, `boot.img.tar`,
`symbol-diff.txt`, and two separate modules: `SuSFS-e1s-<SHA7>-<UTC timestamp>.zip`
and `e1s-power-<version>.zip`. Install them through BakaSU/KernelSU Manager;
flashing the kernel alone installs neither runtime hiding rules nor power profiles.
The diff lists exports added against the CRC baseline, plus any removed or
CRC-changed export for that build. The guards already fail such a build; the file
keeps the evidence with the release.

```text
Nawaf-e1s-Kernel-<KERNEL_VERSION>-android<ANDROID_VERSION>-Nawaf-BakaSU-<SHA7>-SuSFS-<YYYYMMDD-HHMM>.zip
```

The ZIP name includes the kernel version, the source's Android branch, the first seven characters of the BakaSU commit ID, and the build time in UTC. Repackaging keeps the original name and timestamp.

## Inputs

- **Samsung source and tools:** downloaded from this repository's `build-inputs-v1` release and checked against their SHA-256 hashes.
- **BakaSU:** each build selects the latest commit from its default branch and uses that commit for the whole run. If the lookup fails, the build stops. Repackaging uses the saved commit.
- **SuSFS and AnyKernel3:** fixed commit IDs in `config/inputs.env`.

The Magisk APK supplies the ARM64 installer tools. BakaSU provides root. Original licenses are included with the source and tool packages.

The tested BakaSU revision supports the BakaSU, official KernelSU, and KOWSU managers. Install a compatible manager separately; a manager APK is not included in the kernel packages.

Kernel settings are in `config/root.config`; patches are in `patches/`. Review boot image settings in `config/inputs.env` when changing firmware.

## Root integration

The latest device tests (2026-11-18) used these revisions; the 2026-11-02
tests used BakaSU `516d3e87fbc986ccefdde2c2765f1700612441a9` and SuSFS
`0d5b1ceb4ca4cddbe59d04233f4425a83030aa71`.

- BakaSU: `7b65bde0710b5e7c6f755545cb15a4abd417f3a8`.
- SuSFS: `a0ac906915c8a8d50d474dfb3cae478ef32edc1a`, from `gki-android14-6.1`.

New builds still select the latest BakaSU commit. Its compatibility patch must apply successfully. SuSFS is pinned to `795ea7abd1049927665d36935b546a13a9d04a4f` (v2.4.0, gki-android14-6.1) in `config/inputs.env`.

| Patch | Purpose |
| --- | --- |
| `patches/susfs.patch` | Add SuSFS, preinit hooks, and SELinux integration to Samsung's source tree. |
| `patches/bakasu-susfs.patch` | Bridge BakaSU to SuSFS: track AVTAB_ALLOWED policy rules, renew both uid-filter bitmaps when packages change, and fix the `module_blacklist` name conflict. Upstream BakaSU already carries the SuSFS 2.4.0 dispatch cases and Kconfig entries. |
| `patches/susfs-types.patch` | Fix a lookup error that could hide unrelated SELinux types. |
| `patches/module-blacklist.patch` | Connect both kernel module-loading calls to BakaSU's blocklist support. |
| `patches/bazel-local.patch` | Fix WLAN source paths for local Bazel/Kleaf builds. |

SELinux tracking records allowed permissions, not audit rules. No vendor-specific kernel module blocklist is configured. The stock command line carries no `module_blacklist=`, so the loader hooks only turn `-EPERM` into success and append `kernelsu`; no shipped module is blocked.

`CONFIG_HEADERS_INSTALL=y` provides the kernel headers needed to build the ARM64 preinit program embedded in `Image`. Before packaging, the build checks that program, the required kernel symbols, and the kernel settings.

The build checks the patched BakaSU source before and after compilation. `out/build-info.json` records the source revisions, patched source tree ID, patch hashes, UAPI version, and preinit program hash. The `-dirty` suffix in BakaSU's version comes from the local compatibility patch.

### Feature requirements

Use a compatible BakaSU Manager and `ksud` that support UAPI v6, the interface used to communicate with the kernel. These are installed separately from the kernel packages.

- **Preinit** runs a module's early actions before SELinux policy is loaded.
- **Hot installation** lets a compatible module apply changes without rebooting. Preinit actions still run on the next boot.
- **App UID filtering** limits what `getpriority`/`setpriority` reveal about selected app IDs (UIDs). Build `ksu_susfs` from the pinned SuSFS revision and run `ksu_susfs set_priority_uid_filter pkg1,pkg2` as root; only callers and targets at UID 10000+ are affected. Verified on 6 November 2026: the tool returns 0, the filtered UID turns into `ESRCH` for a caller at UID 10300, and other UIDs keep their nice value.
- **sus_path UID filtering** (SuSFS 2.4.0) lets an allow-list decide which apps still see the added sus paths. Without a filter, a sus path is hidden from every process at UID 10000+, not just KernelSU-unmounted apps. Set it with `ksu_susfs set_sus_path_uid_filter pkg1,pkg2`; the kernel re-resolves package names to UIDs when apps are installed or reinstalled. Isolated processes are never allowed to see sus paths.
- **`shell_su_adb_only`** is optional. When shell already has root permission, this setting also checks that its process comes from ADB or a trusted KSU root process. It was disabled during the device tests.

### Root as a module

`CONFIG_KSU=m` builds `kernelsu.ko` instead of linking root into the kernel.
The kernel keeps weak stubs and exports the 88 symbols the module resolves, so
`module_layout` stays `ea759d7f` and stock-module CRCs are unchanged, and the
build itself passes every guard.

It stays experimental: `ksud` insmods its own embedded `kernelsu.ko`, so the
running module comes from the manager build, not from this tree. With SuSFS
newer than that module, `ksu_susfs` answers "operation not supported". The
shipped build therefore keeps `CONFIG_KSU=y`; switch to `m` only together with
a manager whose embedded module matches.

For this built-in kernel (`CONFIG_KSU=y`), forced feature values use kernel boot parameters, such as `kernelsu.force_feature=shell_su_adb_only:1`. The upstream `/ksu_config` ramdisk file is for the module-based root loader. This project does not force feature values or add boot parameters.

## Tuning and hiding

These kernel settings differ from the Samsung default:

| Setting | Effect |
| --- | --- |
| `CONFIG_TCP_CONG_BBR` and `CONFIG_DEFAULT_BBR` | BBR is the default congestion control. CUBIC stays available. |
| `CONFIG_DEFAULT_FQ` | `fq` is the default queue discipline, which BBR uses for pacing. |
| `CONFIG_ZRAM_DEF_COMP_ZSTD` | New zram devices default to zstd instead of lzo-rle. Userspace can still choose another algorithm. |
| `CONFIG_NTFS3_FS=y` | Read and write NTFS drives over USB OTG. |
| `CONFIG_NF_TABLES` (off) | nftables core; drifts 402 CRCs across 101 modules even without families. |
| `CONFIG_NFS_FS=y`, `CONFIG_NFS_V4=y`, `CONFIG_NFS_V4_1=y` | NFS client v2, v3, v4.0 and v4.1; needs `config/nfs-sepolicy.rule` and explicit `addr=`/`port=`. |
| `CONFIG_SQUASHFS=y` | Mount SquashFS images; `SQUASHFS_XATTR` is required or SELinux refuses the mount. |
| `CONFIG_ZSWAP` (off) | Compressed swap cache; `FRONTSWAP` drifts 758 CRCs across 160 modules. |
| `CONFIG_DYNAMIC_DEBUG=y` | Per-file debug at runtime through `debugfs`; alone it keeps `module_layout` and every CRC. |
| `/proc/config.gz` (spoofed) | File stays for Samsung's bootchecker but is fed `config/stock_defconfig`, so KSU/SuSFS switches do not appear. |
| `CONFIG_SECURITY_DMESG_RESTRICT=y` | `dmesg` needs CAP_SYSLOG, so apps cannot read KernelSU/susfs lines. |
| `CONFIG_DETECT_HUNG_TASK=y` | Report tasks stuck in D state after 120 s. |
| `CONFIG_DEBUG_INFO_BTF_MODULES` (off) | Per-module BTF; drifts 1947 CRCs across 251 modules. |
| `CONFIG_PROVE_LOCKING` (off) | Lock ordering checks; moves `module_layout` to `7892c3e2` and drops `mutex_lock` (152 modules) plus `init_srcu_struct`. |
| `CONFIG_KASAN` (on) | HW-tag/MTE checks stay on. Turning it off drifts 8 `kmem_cache` CRCs across 10 modules (wifi prealloc, USB net, audio), so stock modules refuse; a stub keeps `kasan_flag_enabled` for when modules get rebuilt. |
| `CONFIG_DM_VERITY_VERIFY_ROOTHASH_SIG=y` | dm-verity verifies a PKCS#7 roothash signature against the builtin keyring before trusting a table. APEX verity devices still mount. |
| `CONFIG_INIT_ON_FREE_DEFAULT_ON=y` | Also zero freed heap memory; `INIT_ON_ALLOC` already did allocations. Costs a few percent CPU but shortens secret lifetimes. |
| `CONFIG_BPF_UNPRIV_DEFAULT_OFF=y` | Kernel default is `unprivileged_bpf_disabled=2`, but Android's bpfloader writes 0 back at boot; apply it per boot if wanted. |
| `CONFIG_USER_NS=y`, `CONFIG_PID_NS=y` | Rootless containers and chroot jails; `MEMCG` was already on. |
| `CONFIG_SCHED_AUTOGROUP` (off) | Group scheduling; selects `CGROUP_SCHED`/`FAIR_GROUP_SCHED` and drifts 1982 CRCs across 251 modules. |

`CONFIG_INIT_ON_FREE_DEFAULT_ON` needs no boot parameter; `/proc/config.gz` on
the running kernel reports it as `y`. Small write/create benchmarks were not
slower than the previous build.

For BPF, `echo 2 > /proc/sys/kernel/unprivileged_bpf_disabled` was verified: as
UID 2000 `bpftool prog list` then fails with `EPERM`, while root still lists.
The ROM writes 0 during boot, so the config default alone does not stick.

BBR can behave differently from CUBIC on lossy mobile links. Battery use and
throughput have not been measured yet.

Mounting SquashFS needs one SELinux rule so the kernel loop worker may read
the backing file:

```bash
ksud sepolicy apply config/squashfs-sepolicy.rule
mount -t squashfs -o ro /dev/block/loop0 /mnt/point
```

Do not pass `context=`; with XATTR enabled the plain mount works.

NFS needs three SELinux rules because a fresh NFS mount is unlabeled; without
them every write fails with `EACCES` and `avc: denied { associate }`:

```bash
ksud sepolicy apply config/nfs-sepolicy.rule
mkdir -p /data/local/tmp/nfs
mount -t nfs -o addr=SERVER,port=2049,proto=tcp,vers=4,nolock,\
context=u:object_r:shell_data_file:s0 SERVER:/export /data/local/tmp/nfs
```

`addr=` is required because `mount` does not resolve the host for the kernel
here. Use `vers=3,mountport=20048,nolock` for v3; v4 needs only `port=2049`.
Server-side locking is unavailable without `rpc.statd`, hence `nolock`.

Use `vers=4.1` for the newest supported minor version; 4.2 still negotiates
down because `NFS_V4_2` stays off.

Verified on 6 November 2026 against a real nfsd over `adb reverse`: v3, v4.0
and v4.1 all mounted, read `hello.txt`, wrote a file back to the host, and
unmounted cleanly.

## Power profiles

`release/e1s-power-<version>.zip` is a separate, optional KernelSU module.
Install it with the manager and reboot; the default `stock` profile changes
nothing, so the kernel keeps Samsung's voltage margins and limits. Switching
profiles takes effect immediately:

```bash
su -c 'sh /data/adb/modules/e1s_power/apply.sh battery'
su -c 'sh /data/adb/modules/e1s_power/apply.sh stock'
su -c 'sh /data/adb/modules/e1s_power/apply.sh status'
```

| Profile | Voltage margins | CPU max (little/mid/big/prime) | GPU max | Refresh | Thermal |
| --- | --- | --- | --- | --- | --- |
| stock (default) | 0 | stock | 1095 MHz | untouched | stock |
| battery | 0 | 1.73/2.30/2.40/2.59 GHz | 800 MHz | 60/60 | stock |
| performance | 0 | stock | 1095 MHz | 120/10 | +5 °C |

Voltage margins are 0 in every profile; `config.conf` accepts per-domain
overrides, so a margin below 0 is opt-in and experimental. `apply.sh status`
prints the active values. Switching back to `stock` restores the stock limits
and thermal trips and deletes the two refresh overrides.

The undervolt experiment was reverted on 19 November 2026: this unit rebooted
on its own more than once during normal use with the -8% CPU / -5% G3D profile
applied. No panic was stored in `/sys/fs/pstore`, so the margin is the suspected
cause, not a proven one. Measured on 18 November with all cores loaded at the
stock 90 °C thermal cap:

| Settings | Steady current | Relative | Work done |
| --- | --- | --- | --- |
| stock margins | 2.75–2.90 A | 100% | 451.2 B/90 s |
| -8% | 2.45–2.50 A | ~88% | 447.8 B/90 s |

The -8% run cut load power by about 10–13% with under 1% throughput change,
and -10% and -15% rebooted under the same stress. That made -8% the limit for a
90 s synthetic load, not for daily use; the shipped default has no margin.

Static screen-on drain at fixed brightness was 107.5 mA at 60 Hz and 122.2 mA
at 120 Hz, about 12% more. The battery profile also caps CPU and GPU: all-core
current fell to roughly 1.65–1.70 A at 81 °C with about 12% lower throughput.
WhatsApp launch median stayed 253 ms against 262 ms at stock limits.

A 60 s GPU stress at the maximum 1.095 GHz clock with G3D -5% produced identical
pixel checksums, no GL errors and no GPU fault lines; a 45 s combined CPU+GPU
run at -8%/-5% also stayed up. G3D -7% and -9% rendered correctly in 15 s runs
but showed lower frame rates. At 1.095 GHz the total battery current at -5%
was within 1% of stock (about 1.38–1.40 A over 30 s), so the GPU margin is a
small part of total power: the GPU clock cap and thermal limits matter more.
These runs describe the experiment; the shipped margin is 0. A long game
session is still the best final check. Set `G3D_MARGIN` in `config.conf` if a
game shows corruption. Profile changes reset on reboot and the module reapplies
the selected profile. If a profile prevents boot, disable the module in the
manager or create `/data/adb/modules/e1s_power/disable`.

## Last-boot logs

`ramoops` keeps the dmesg, console and pmsg records of a crash across reboot.
The node lives in every e1s DT overlay and uses a 1 MiB slice of the gap at
`0xffe50000`, which `/proc/iomem` already reports as reserved. After a crash:

```bash
cat /sys/fs/pstore/dmesg-ramoops-0
cat /sys/fs/pstore/console-ramoops-0
rm /sys/fs/pstore/*        # clear, they persist otherwise
```

Verified by a `sysrq-c` crash: the next boot exposed the full panic report and
backtrace in `dmesg-ramoops-0`. Writing to `/dev/pmsg0` also produced a
`pmsg-ramoops-0` entry. The DT ships in the `dtbo` partition, so flashing
`boot.img` alone does not add the region. Write the build's
`out/bazel-workspace/out/s5e9945_user/dist/dtbo.img` to `/dev/block/by-name/dtbo`
once (back up that partition first); the release ZIP still writes only `boot`.

A rootless container works since `USER_NS` and `PID_NS` are built in. `-r` is
required: without it `unshare` stays at UID 65534 and `chroot` returns `EPERM`.
Mounts of `/system` and `/apex` need `--rbind`, not `--bind`, so the nested APEX
mounts (including the dynamic linker) come along:

```bash
R=/data/local/tmp/rootfs
mkdir -p $R/system $R/apex $R/dev $R/proc
mount --rbind /system $R/system && mount --rbind /apex $R/apex
mount --bind /dev $R/dev && mount -t proc proc $R/proc
unshare -Uprmu --fork chroot $R /system/bin/sh
```

Memory limits work through cgroup v2. The memory controller has to be enabled
once per boot: `echo +memory > /sys/fs/cgroup/cgroup.subtree_control`. Tests
confirmed accounting and a `CONSTRAINT_MEMCG` OOM kill when `memory.swap.max`
was set to 0.

Verified on 5 November 2026: `unshare -Ur id` returned UID 0 under
`Enforcing`, the chroot ran with its own UTS and mount namespace, and the
hostname and tmpfs mount stayed isolated from the host.

Two knobs need no rebuild and revert on reboot:

```bash
# voltage/clock margin per domain, -100..100 in 6.25 mV steps
echo -25 > /sys/kernel/percent_margin/cam_margin_percent
# zram algorithm, applied after resetting the device
echo zstd > /sys/block/zram0/comp_algorithm
```

`/sys/block/zram0/comp_algorithm` is set by userspace at boot, so the built-in
zstd default only matters when userspace does not choose. Confirm the domain
names exist before writing; they differ per platform.

Raising every CPU thermal trip point by 5 °C gives more sustained clocks under
load and still tops out well below the 125 °C hot trip. It reverts on reboot:

```bash
for z in /sys/class/thermal/thermal_zone*; do
    for t in "$z"/trip_point_{1..5}_temp; do
        echo $(( $(cat "$t") + 5000 )) > "$t"
    done
done
```

Measured over 75 s of all-core load: at stock trips the big cores settle at
1.63–1.73 GHz and 66–69 °C; with +5 °C they hold 1.82–2.4 GHz at 88–91 °C.

The kernel removes root-project comments from its exposed config and extends
the SuSFS symbol filter to cover the six residual names found in the local
audit, including SELinux helpers and the KernelSU init stub. The build guard
decodes the built Image and tests the actual display predicate with ordinary
symbols as controls. SuSFS diagnostic logging defaults off; `dmesg` remains
restricted to CAP_SYSLOG.

Install the separate `SuSFS-e1s-*.zip` from `release/` in a compatible
BakaSU/KernelSU Manager and reboot. A command-line alternative on the phone is:

```bash
su -c '/data/adb/ksud module install /sdcard/Download/SuSFS-e1s-<SHA7>-<timestamp>.zip'
```

The module builds its ARM64 helper from the same pinned SuSFS revision as the
kernel. At post-fs-data it applies uname/bootconfig and AVC spoofing, disables
SuSFS logging, and registers `hidden-paths.txt` with both immediate inode flags
and `add_sus_path_loop`. This hides `/data/adb`, su paths, `/sys/module/kernelsu`
and `/sys/kernel/btf` from eligible unmounted app processes. BTF stays compiled
in to preserve vendor-module CRCs. Bootconfig is generated from the current
device rather than a captured serial/firmware template. SuSFS handles the kernel
view; the existing five Android property overrides remain through `ksud resetprop`,
with checked return codes. Neither changes the hardware boot state.

At boot-completed it reapplies paths/maps, sets the configured priority UID
filter and enables the global sus-mount visibility toggle after Zygisk startup.
Enable per-app unmount for the apps to hide from. Use one module to own these
global SuSFS settings; another SuSFS module can overwrite them. Customize
`hidden-paths.txt`, `hidden-maps.txt`, and `priority-packages.txt` in the module
before rebooting. Map entries must name existing files; recreated inodes need
registration again. The priority filter only covers priority syscalls.

Check `/data/adb/modules/susfs_hardening/state/post-fs-data.status` and
`boot-completed.status`; both must say `configured` for the current `boot-id`.
A failure of a required command stops that stage and is recorded in its private
`.log` file. A path the tool cannot resolve (some vendor images list stat-only
entries) is noted and skipped; its loop entry remains and the other paths still
apply. A `configured` result means the kernel accepted the commands, not that
every app's checks passed.

Verified on 18 November 2026 from an untrusted app at UID 10294: a registered
probe path returned `ENOENT` (visible before registration), the mapped sample
left `/proc/self/maps`, `/sys/kernel/btf` and `/sys/kernel/btf/vmlinux` were
unresolvable, and `uname -r` matched the stock release. Root checks showed no
`susfs_init`/`ksu_handle_execveat` in `kallsyms` (`linux_banner` remained) and
no unlocked-boot markers in `bootconfig`. Kernel masking does not establish
hardware attestation or Play Integrity success, and does not guarantee
injection hiding. Run the host failure-path checks with
`python3 scripts/test_susfs_hardening.py`.

Dynamic debug is on. Enable a scope at runtime, for example one module, and
watch dmesg; the list is `/sys/kernel/debug/dynamic_debug/control`:

```bash
su -c 'mount -t debugfs none /sys/kernel/debug'
su -c 'echo "module kiwi_v2 +p" > /sys/kernel/debug/dynamic_debug/control'
```

Other knobs were measured and left at their defaults: `page_cluster` 0 vs 2,
`read_ahead_kb` 128 vs 2048 and `swappiness` 100 vs 60 showed no reproducible
difference on this UFS/zram setup. zstd on zram read back slower than lzo-rle
(2.5 s vs 1.6–2.0 s for 500k pages), so userspace's lzo-rle stays.

All SuSFS kernel switches are enabled. Their settings are not stored in the
kernel: a root tool adds paths and identifiers while the phone runs, and a
reboot restores the defaults. The usual entries are the KSU state directories
(`/data/adb/modules`, `/data/adb/ksu`, `/data/adb/modules_update`), `sus_map`
for files loaded from a stored path, `hide_sus_mnts_for_non_su_procs 1`, a
spoofed `uname` release, and a bootconfig copy without the unlocked-boot
markers. The `selinux_hide` feature is separate and is toggled through `ksud`.

SuSFS 2.4.0 hides a registered sus path from every app process at
UID 10000+, without requiring the KernelSU unmounted marker. Use
`set_sus_path_uid_filter` to exempt specific packages. Path/map hiding
still requires an app process at UID 10000+; uname/bootconfig spoofing
has a different, global scope. Verify hiding from an ordinary app; root
and ADB shell are not equivalent contexts. The packaged module reapplies
rules at each boot; the older `e1s-susfs-hide` module under local test
tooling is a historical probe, not the shipped implementation.

## Crash decoding

`scripts/crash_decode.py` turns addresses in an oops or panic log into
`function+offset` names. It reads the `Kernel Offset` line the kernel itself
prints, removes the KASLR slide, and matches against the map.

Every successful build writes `out/crash/System.map` and `out/crash/map.json`
for its exact `Image`; `out/crash/map-check.txt` records the match verdict.
Maps are kept out of the release assets and travel in the Actions artifact.

```bash
# live crash log, or /proc/last_kmsg, or a file from /sys/fs/pstore
adb shell 'su -c dmesg' > oops.txt
python3 scripts/crash_decode.py --map out/crash/System.map --log oops.txt

# confirm a map belongs to an Image before trusting names
python3 scripts/check_map_matches.py --map out/crash/System.map \
  --image out/bazel-workspace/out/s5e9945_user/dist/Image
```

`do_sys_openat2+0x12` means the frame is 0x12 bytes into that function.
`module-ish` marks a frame outside the map, i.e. inside a `.ko`; pair it with
`Modules linked in:`. `(far: check map)` warns that the match is more than
128 KB away. When `--slide 0` is not given, a missing offset line is reported
instead of guessed.

If the embedded kallsyms table cannot be parsed, the check falls back to reading the map's `linux_banner` address from the Image and requires the project release suffix there.

A map is valid only for the exact build it came from. Broadcast frames and
module frames cannot be named from `System.map`.

## Validation

### Module ABI checks

The firmware keeps 297 modules inside the vendor_boot ramdisk, which is not
replaced when only `boot.img` is updated. Together with the 64 modules in
`vendor_dlkm`/`system_dlkm`, they import 2,981 symbols from the kernel and all
record `module_layout` CRC `ea759d7f`.

`build.sh` runs `scripts/kmi_guard.py` before packaging. It fails when one of
those symbols disappears or the CRC moves, so a package that would break Wi-Fi,
audio, display, or camera modules is not produced. `config/kmi-exports.txt` is
the recovered required-symbol list; `config/kmi-allow.txt` holds intentional
gaps and is empty today.

Names alone are not enough: `CONFIG_MODVERSIONS` also compares a CRC per
symbol, derived from the symbol's type and the struct layouts it references.
`scripts/check_crc_baseline.py` compares all 2,981 CRCs with
`config/kmi-crc-baseline.tsv`, recovered from the 361 shipped modules. A
struct-moving option such as `CONFIG_LOCKDEP` keeps every export but trips this
check, which is exactly the failure it exists to catch.

### Device hiding checks — 2026-11-04

Checked on the tuning build with the test app at UID 10382 from the
`untrusted_app` domain:

| Check | Result |
| --- | --- |
| App sees the sus_path probe file | `ENOENT` |
| Mapped sample in `/proc/self/maps` | 0 lines |
| `uname -r` | stock-style release, no `-nawaf-bakasu` |
| `susfs_init` / `ksu_handle_execveat` in `kallsyms` | hidden |
| `linux_banner` in `kallsyms` (control) | still present |
| `orange` marker in `bootconfig` | 0 |

`selinux_hide` was enabled through `ksud` during the run and disabled again
after it. The same checks passed from a fresh boot with the optional module
installed, which shows the entries are restored automatically. Long-running
inode eviction is handled by `add_sus_path_loop` plus the module's periodic
`sus_map` refresh.

The test module, app, and device-side files were removed afterwards. SELinux
was Enforcing after the final reboot.

### Local checks — 2026-11-01

- The full Samsung kernel build and all eight local regression tests passed.
- Repackaging produced identical copies of all three packages without creating another backup.
- Ten offline checks of the test APK and module packages passed before testing on the phone.

The build reported `depmod` warnings for 87 symbols. All 87 were found in the combined `Module.symvers` file.

### Device checks — 2026-11-02

The tested kernel was `6.1.157-android14-11-DZG1-nawaf-bakasu`, running on SM-S921B with firmware `S921BXXSGDZG1`.

| Check | Result |
| --- | --- |
| App root permissions | Denying, granting, and revoking root all worked. |
| Test module | Installation, disabling, re-enabling, and removal worked. |
| Preinit | Ran before `post-fs-data` on each boot with the test module enabled. |
| Hot installation | Updated the test module without a reboot. |
| Reboots | Five reboots completed; SELinux was Enforcing after each one. |
| Cleanup | The test app, module, and device-side test files were removed. |

These results apply to the tested build and a small test module. Filesystem mounting, kernel module (`.ko`) loading, app UID filtering, and SELinux hiding still need separate tests. Calls, Wi-Fi, the camera, battery use, temperature, and long-term stability also need further checks.

Development tests and device logs are kept locally in Git-ignored directories. The build script records `hardware_boot_verified=false` because it only checks build output; the device results above are recorded separately.

### Device checks — 2026-11-18

The tested release was built at 2026-11-18 17:06 UTC from BakaSU
`7b65bde0710b5e7c6f755545cb15a4abd417f3a8` and SuSFS
`a0ac906915c8a8d50d474dfb3cae478ef32edc1a`, and flashed with
`ksud anykernel3` on the same SM-S921B (BeyondROM 5.1 DZG1, Android 16). The
build ID in `/sys/kernel/notes` matched that `Image`.

| Check | Result |
| --- | --- |
| Boot | Completed; SELinux Enforcing; crash buffer empty; no `Unknown symbol` or `VerifyError`. |
| Vendor modules | 361 loaded, including `kiwi_v2`, `bluetooth`, `nfc`, and `exynos9945_audio`; Wi-Fi connected, Bluetooth on, 4 camera devices. |
| KMI | 2,981 exports present and `module_layout` `ea759d7f`; 0 CRC drift. |
| SuSFS module | `post-fs-data` and `boot-completed` both `configured`; three unresolvable paths logged and skipped. |
| Power module | Both stages `configured`; the then-default `balance` applied -8% CPU/DSU/MIF/INT, G3D -5%, GPU 900 MHz, 120/10 Hz. Reverted on 2026-11-19; the module now defaults to `stock`. |
| App hiding, UID 10294 `untrusted_app` | Probe path `0` → `ENOENT`; mapped sample `1` → `0`; `/sys/kernel/btf` and its `vmlinux` `ENOENT`; `uname -r` stock. |
| Root view | `susfs_init`/`ksu_handle_execveat` absent from `kallsyms`, `linux_banner` present; no unlocked-boot markers in `bootconfig`. |

The app, probe files, and pushed test ZIPs were removed afterwards. Two Images
from the same source differ in the GNU build ID and the
`system_certificate_list` (a key autogenerated per build), so compare
`/sys/kernel/notes` to confirm which Image is running.

### Device checks — 2026-11-19

The release built at 2026-11-19 15:39 UTC used the same BakaSU and SuSFS
revisions and shipped the power module's `stock` default. It was flashed with
`ksud anykernel3`, and the `dtbo.img` from the same build was written to the
`dtbo` partition so ramoops is populated; the GNU build ID in
`/sys/kernel/notes` matched the packaged Image.

| Check | Result |
| --- | --- |
| Boot | Completed in about 45 s; SELinux Enforcing; `/sys/fs/pstore` empty; no `Unknown symbol`, `VerifyError`, panic or hung-task lines. |
| Kernel identity | `/proc/version` reads `6.1.157-android14-11` with the stock timestamp; 362 modules loaded. |
| ramoops | The DT reserved-memory node is present; a clean reboot left `console-ramoops-0` and `pmsg-ramoops-0`, so a future panic is captured. |
| SuSFS module | `post-fs-data` and `boot-completed` both `configured`. |
| App hiding, UID 10301 `untrusted_app` | `stat` on the probe path, `/data/adb/modules`, `/data/adb/ksu`, `/sys/kernel/btf`, `btf/vmlinux` and `/sys/module/kernelsu` all `ENOENT`; 0 `/data/adb` lines in `mountinfo` and in `/proc/self/maps`; `uname -r` and version stock. |
| Power module | Both stages `configured`; `profile=stock`, every margin 0, GPU 1095 MHz, refresh settings absent. Switching to `battery` and back restored the caps and deleted the refresh overrides. |

Remaining: the phone has not yet run for hours on this build. The spontaneous
reboots reported on 2026-11-19 happened with the -8% / -5% profile; the stock
default and the now-active ramoops are the evidence path if they recur.

## Local files

These paths are excluded from Git:

| Path | Contents |
| --- | --- |
| `.cache/` | Downloaded files and copies of upstream repositories |
| `out/bazel-workspace/` | Source, tools, and build output |
| `out/build.log` | Build log |
| `out/build-info.json` | Build details and checksums |
| `out/crash/` | Crash-decoder map and identity for the last build |
| `out/device-validation/` | Local test tools and device reports |
| `out/previous-build.*/` | Workspaces saved when inputs change |
| `out/previous-release.*/` | Previous packages saved when results change |
| `release/` | The kernel packages and both modules ready for flashing |
| `tests/` | Local regression tests |

Temporary packaging files are removed automatically. Existing packages are backed up only when their contents change. Saved builds and backups remain until you remove them.

## Code layout

`build.sh` controls the local build. It handles downloads, commit checks, logs, root integration, and Bazel/Kleaf. A lock prevents two builds from running at the same time.

| File | Responsibility |
| --- | --- |
| `scripts/prepare.py` | Extract Samsung source and update its build definition |
| `scripts/verify_kernel.py` | Check the built kernel and save build metadata |
| `scripts/package.py` | Create and verify the kernel packages and modules |
| `scripts/package_power.py` | Build and verify the e1s-power module ZIP |
| `scripts/kmi_guard.py` | Refuse packages that lost a module-required symbol or moved `module_layout` |
| `scripts/check_crc_baseline.py` | Refuse packages whose per-symbol CRCs drifted from the shipped modules |
| `scripts/ci.py` | Decide whether CI needs a build and publish verified packages |

Settings are in `config/`, and source patches are in `patches/`. The build ID (`BUILD_KEY`) covers the build scripts, settings, patches, workflow, and BakaSU commit. This prevents reuse of a workspace or build metadata from different inputs.

Some cache paths and metadata keys still use the old ReSukiSU name for compatibility with saved builds. The repository has no project-level `LICENSE` file; upstream components keep their own licenses.

## Automatic builds

`.github/workflows/build.yml` runs the same build script on GitHub Actions. When enabled, it checks BakaSU every six hours, when build-related files are pushed to `main`, or when you select **Run workflow**. A published build with the same build ID is skipped. Each run uses the same selected BakaSU commit from preparation through compilation.

To enable it in a new repository:

1. Create a `build-inputs-v1` release containing `SM-S921B.zip`, `tools-core.tar.zst`, `tools-clang.tar.zst`, `tools-ndk.tar.zst`, and `Magisk-v30.7.apk`. Do not mark this input release as Latest. Update the download URL and hashes in `config/` for your repository.
2. In repository **Settings → Secrets and variables → Actions → Variables**, add `ENABLE_KERNEL_CI` with value `true`.
3. Run **Build e1s kernel** manually and review the logs and packages. The same variable enables scheduled and push-triggered runs. Builds that pass all checks are published automatically.

The default runner is `ubuntu-24.04`. On GitHub-hosted runners, the workflow removes unused Android, .NET, GHC, and Boost SDK directories to free space. It then checks for at least 60 GiB of free space. If more space is needed, set the `KERNEL_RUNNER` repository variable to the label of an available Linux x64 runner. Larger hosted runners may cost money. Build time and resource use depend on the inputs and runner.

The cache stores downloaded input files. Each build checks their SHA-256 hashes and extracts them when preparing a workspace. Missing files are downloaded from the input release. Compiled objects and the full build workspace are not cached between workflow runs.

Only the release job has write access to the repository. It checks the package hashes, uploads the packages and the symbol diff to a draft release, downloads them to check the uploaded bytes, and then marks the release as Latest. If a build fails, the previous release remains available. Build metadata and logs are saved as Actions artifacts; public releases contain the kernel packages and the symbol diff.

If publishing fails after the package artifact is saved, use **Re-run failed jobs** within 14 days to retry publishing without rebuilding. Starting a new workflow run does not reuse artifacts from an older run. A later trigger can retry a failed build. GitHub may delay scheduled runs.

`scripts/ci.py` uses Python's standard library and the GitHub CLI provided on hosted runners. Passing a preselected BakaSU commit to `build.sh` is reserved for Actions. Normal local builds select the latest commit themselves. CI can read both ReSukiSU and BakaSU release notes.

### When CI rebuilds

CI compares the latest BakaSU commit with the commit used by the last published kernel. If this project's build inputs are unchanged and all upstream changes are inside `manager/` or `docs/`, CI keeps the published kernel. Any other change, an incomplete comparison, or a different commit history triggers a build.

Skipped manager or documentation updates do not change the published kernel's recorded commit or version. Local `./build.sh` builds still select the latest commit.
