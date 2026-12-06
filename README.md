# Galaxy S24 — SM-S921B (e1s)

[الملف العربي](README.AR.MD)

Kernel for the Samsung Galaxy S24 (SM-S921B), built from Samsung's DZG1
source with Samsung's own Bazel/Kleaf build system. It adds
[BakaSU](https://github.com/Baka-SU/BakaSU) (a KernelSU fork) for root and
SuSFS for hiding, while keeping the stock KMI so all 361 shipped vendor
modules keep working.

Tested on an SM-S921B with firmware `S921BXXSGDZG1`: boot, root, preinit
and module checks pass, and the hiding checks pass from a normal app. See
[Validation](#validation).

## Build

Requirements: Linux x86_64, Python 3.12+, Git, curl, tar, zstd, zip, unzip,
make, a C compiler, util-linux and coreutils, plus about 100 GiB of free
space.

```bash
./build.sh            # download inputs, build, verify and package
JOBS=24 ./build.sh    # limit parallelism
FAST=1 ./build.sh     # faster iteration build, not for shipping
```

Modes: `--prepare` (source and tools only), `--config` (kernel config),
`--build` (default; build and package), `--package` (repackage the last
successful build), `--help`.

The build ID hashes the scripts, patches, configs and tool revisions. If
something changes mid-build, packaging stops, so the packages always match
their recorded ID.

## Output

`release/` gets three files:

- `Nawaf-e1s-Kernel-<version>-android<branch>-Nawaf-BakaSU-<sha7>-SuSFS-<UTC timestamp>.zip`
  — AnyKernel3, installs through the BakaSU/KernelSU Manager.
- `boot.img` and `boot.img.tar` — for Odin or fastboot.

## Inputs

- Samsung source and tools: downloaded from the `build-inputs-v1` release
  and checked against their SHA-256 hashes.
- BakaSU: latest commit of its default branch, resolved once per build.
- SuSFS (`795ea7ab`, v2.4.0) and AnyKernel3: pinned in `config/inputs.env`.

Install a compatible manager separately (BakaSU, KernelSU or KOWSU manager
with UAPI v6 support); no manager APK is included in the packages.

## Root and hiding

- Root: BakaSU built in (`CONFIG_KSU=y`) with preinit support and hot
  module installation.
- SuSFS: sus path/mount/kstat/map hiding, `uname` and bootconfig spoofing,
  and a kallsyms filter for root symbols. Settings are applied at runtime
  by a root tool and reset on reboot.
- The exposed `/proc/config.gz` is fed the stock defconfig, so root-related
  options don't appear. Reading `dmesg` requires CAP_SYSLOG.
- App UID filters: `set_priority_uid_filter` and
  `set_sus_path_uid_filter` (SuSFS 2.4.0) limit what apps can observe.

Patches live in `patches/` (`susfs.patch`, `bakasu-susfs.patch`,
`config-spoof.patch`, `susfs-hide-*.patch`, `ramoops.patch` and others);
kernel settings are in `config/root.config`.

`CONFIG_KSU=m` (root as a loadable module) is supported but experimental:
`ksud` loads its own embedded module, so it must match the manager build.
Shipped builds keep `CONFIG_KSU=y`.

## Kernel configuration

Selected differences from Samsung's defaults:

| Setting | Effect |
| --- | --- |
| `CONFIG_TCP_CONG_BBR`, `CONFIG_DEFAULT_BBR` | BBR default congestion control |
| `CONFIG_DEFAULT_FQ` | `fq` queue discipline for BBR pacing |
| `CONFIG_NTFS3_FS=y` | NTFS read/write over USB |
| `CONFIG_NFS_FS=y` + v4/v4.1 | NFS client v2–v4.1 (apply `config/nfs-sepolicy.rule`) |
| `CONFIG_SQUASHFS=y` | SquashFS mounts (apply `config/squashfs-sepolicy.rule`) |
| `CONFIG_ZRAM_DEF_COMP_ZSTD` | zstd default for new zram devices |
| `CONFIG_DYNAMIC_DEBUG=y` | per-module debug at runtime via debugfs |
| `CONFIG_SECURITY_DMESG_RESTRICT=y` | `dmesg` needs CAP_SYSLOG |
| `CONFIG_DETECT_HUNG_TASK=y` | report tasks stuck in D state after 120 s |
| `CONFIG_DM_VERITY_VERIFY_ROOTHASH_SIG=y` | verity roothash signature checks |
| `CONFIG_INIT_ON_FREE_DEFAULT_ON=y` | also zero freed heap memory |
| `CONFIG_USER_NS=y`, `CONFIG_PID_NS=y` | rootless containers and chroot jails |

Other options (zswap, nftables, LOCKDEP, per-module BTF, autogroup) stay
off because they would drift the KMI CRCs of hundreds of vendor modules.

## Crash logs

`ramoops` keeps the last kernel log across reboots (1 MiB reserved at
`0xffe50000`):

```bash
cat /sys/fs/pstore/dmesg-ramoops-0
rm /sys/fs/pstore/*   # records persist until cleared
```

The DT node ships in the `dtbo` partition, so flash the build's `dtbo.img`
once if you want pstore after panics.

`scripts/crash_decode.py` turns raw oops addresses into
`function+offset` names using the map saved for each build in `out/crash/`.

## Validation

Every build is guarded before packaging:

- KMI: all 2,981 exports must be present and `module_layout` must stay
  `ea759d7f` (`scripts/kmi_guard.py`).
- CRCs: all 2,981 per-symbol CRCs must match the baseline recovered from
  the shipped modules (`scripts/check_crc_baseline.py`), so no struct
  layout may drift.
- Hiding: the embedded config must equal the stock defconfig, and the
  SuSFS kallsyms filter is compiled and tested against the real display
  predicate (`scripts/verify_kernel.py`).

Device checks (SM-S921B, DZG1 firmware):

| Date | Result |
| --- | --- |
| 2026-11-02 | Boot, root grant/deny/revoke, preinit, hot module install, five clean reboots with SELinux Enforcing. |
| 2026-11-18 | 361 vendor modules loaded; KMI with 0 CRC drift; from an untrusted app the probe path, `/sys/kernel/btf` and root symbols were hidden. |
| 2026-11-19 | Boot in ~45 s; pstore clean; hiding re-verified with `uname` and version stock. |

The build records `hardware_boot_verified=false` because it only checks
build output; phone-side results are documented in the repo history.

## Automatic builds

`.github/workflows/build.yml` runs the same `build.sh` on GitHub Actions:
on push to `main` (build-related paths), every six hours, or manually.
Builds that pass all guards are published as a GitHub Release with the
three packages; identical builds are skipped.

To enable it in a fork, upload the input archives as a `build-inputs-v1`
release, set the `ENABLE_KERNEL_CI` variable to `true`, and run the
workflow once manually.

## Layout

| Path | Contents |
| --- | --- |
| `build.sh` | build entry point (downloads, patches, Bazel, packaging) |
| `scripts/` | prepare, verify, package, KMI/CRC guards, CI publish |
| `config/` | kernel overrides, KMI baselines, sepolicy rules |
| `patches/` | Samsung/root integration patches |
| `.cache/`, `out/` | downloads, workspace, logs (Git-ignored) |
| `release/` | built packages (Git-ignored) |

The repository has no project-level license; upstream components keep
their own licenses.
