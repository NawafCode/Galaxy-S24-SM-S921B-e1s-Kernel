# Galaxy S24 — SM-S921B (e1s)

[English README](README.md)

نواة لجهاز Samsung Galaxy S24 (SM-S921B) مبنية من مصدر سامسونج DZG1 بنظام
البناء الخاص بسامسونج (Bazel/Kleaf). تضيف النواة
[BakaSU](https://github.com/Baka-SU/BakaSU) (تفرع KernelSU) للروت وSuSFS
للإخفاء، مع الحفاظ على KMI المخزوني لتظل وحدات الجهاز الـ361 تعمل كما هي.

اختُبرت على SM-S921B ببرنامج `S921BXXSGDZG1`: الإقلاع والروت وpreinit وفحوص
الوحدات تعمل، وفحوص الإخفاء تنجح من تطبيق عادي. راجع [التحقق](#التحقق).

## البناء

المتطلبات: Linux x86_64، Python 3.12+، Git، curl، tar، zstd، zip، unzip،
make، مترجم C، util-linux وcoreutils، ونحو 100 GiB مساحة فارغة.

```bash
./build.sh            # تنزيل المدخلات ثم البناء والتحقق والتغليف
JOBS=24 ./build.sh    # تحديد عدد الأنوية
FAST=1 ./build.sh     # بناء أسرع للتجريب، ليس للنشر
```

الأوضاع: `--prepare` (المصدر والأدوات فقط)، `--config` (إعداد النواة)،
`--build` (الافتراضي: بناء وتغليف)، `--package` (إعادة تغليف آخر بناء ناجح)،
`--help`.

معرّف البناء يشمل hashes السكربتات والباتشات والإعدادات والأدوات، فإن تغيّر
أي شيء أثناء البناء يتوقف التغليف لتبقى الحزم مطابقة لمعرّفها المسجل.

## المخرجات

يخرج من `release/` ثلاثة ملفات:

- `Nawaf-e1s-Kernel-<الإصدار>-android<الفرع>-Nawaf-BakaSU-<sha7>-SuSFS-<توقيت UTC>.zip`
  — AnyKernel3 يُثبَّت عبر مدير BakaSU/KernelSU.
- `boot.img` و`boot.img.tar` — لأودين أو fastboot.

## المدخلات

- مصدر وأدوات سامسونج: تُنزَّل من إصدار `build-inputs-v1` وتُفحص بـSHA-256.
- BakaSU: أحدث commit من فرعه الرئيسي، يُحسم مرة واحدة لكل بناء.
- SuSFS (`795ea7ab`، v2.4.0) وAnyKernel3: مثبتان في `config/inputs.env`.

ثبّت المدير المتوافق بشكل منفصل (BakaSU أو KernelSU أو KOWSU بدعم UAPI v6)؛
لا يُضمَّن أي مدير داخل الحزم.

## الروت والإخفاء

- الروت: BakaSU مدمج (`CONFIG_KSU=y`) مع دعم preinit والتثبيت الفوري للموديولات.
- SuSFS: إخفاء sus path/mount/kstat/map وتمويه `uname` وbootconfig وفلتر
  kallsyms لرموز الروت. تُطبَّق الإعدادات وقت التشغيل بأداة root وتُصفَّر
  عند إعادة الإقلاع.
- يُعرض `/proc/config.gz` من defconfig المخزوني فلا تظهر خيارات الروت،
  وقراءة `dmesg` تتطلب CAP_SYSLOG.
- مرشحات UID للتطبيقات: `set_priority_uid_filter` و
  `set_sus_path_uid_filter` (SuSFS 2.4.0) تحدّ مما تستطيع التطبيقات رؤيته.

الباتشات في `patches/` (`susfs.patch`، `bakasu-susfs.patch`،
`config-spoof.patch`، `susfs-hide-*.patch`، `ramoops.patch` وغيرها)، وإعدادات
النواة في `config/root.config`.

وضع `CONFIG_KSU=m` (الروت كوحدة قابلة للتحميل) مدعوم لكنه تجريبي: `ksud`
يحمّل وحدته المدمجة الخاصة، فيجب أن تطابق بناء المدير. البنايات المنشورة
تبقى على `CONFIG_KSU=y`.

## إعدادات النواة

فروق مختارة عن افتراضيات سامسونج:

| الإعداد | الأثر |
| --- | --- |
| `CONFIG_TCP_CONG_BBR` و`CONFIG_DEFAULT_BBR` | BBR خوارزم ازدحام افتراضي |
| `CONFIG_DEFAULT_FQ` | انضباط طابور `fq` لتنظيم BBR |
| `CONFIG_NTFS3_FS=y` | قراءة وكتابة NTFS عبر USB |
| `CONFIG_NFS_FS=y` مع v4/v4.1 | عميل NFS من v2 حتى v4.1 (طبّق `config/nfs-sepolicy.rule`) |
| `CONFIG_SQUASHFS=y` | تركيب صور SquashFS (طبّق `config/squashfs-sepolicy.rule`) |
| `CONFIG_ZRAM_DEF_COMP_ZSTD` | zstd افتراضي لأجهزة zram الجديدة |
| `CONFIG_DYNAMIC_DEBUG=y` | تصحيح لكل موديول وقت التشغيل عبر debugfs |
| `CONFIG_SECURITY_DMESG_RESTRICT=y` | `dmesg` يتطلب CAP_SYSLOG |
| `CONFIG_DETECT_HUNG_TASK=y` | الإبلاغ عن المهام العالقة بحالة D بعد 120 ثانية |
| `CONFIG_DM_VERITY_VERIFY_ROOTHASH_SIG=y` | فحص توقيع roothash في dm-verity |
| `CONFIG_INIT_ON_FREE_DEFAULT_ON=y` | تصفير ذاكرة heap المحررة أيضًا |
| `CONFIG_USER_NS=y` و`CONFIG_PID_NS=y` | حاويات rootless وchroot معزولة |

خيارات أخرى (zswap وnftables وLOCKDEP وBTF لكل موديول وautogroup) تبقى
معطلة لأنها تغيّر CRC مئات وحدات vendor في KMI.

## سجلات الأعطال

يحفظ `ramoops` آخر سجل نواة عبر إعادة الإقلاع (1 MiB محجوزة عند `0xffe50000`):

```bash
cat /sys/fs/pstore/dmesg-ramoops-0
rm /sys/fs/pstore/*   # السجلات تبقى حتى تُحذف
```

عقدة DT موجودة في قسم `dtbo`، ففُلش `dtbo.img` الخاص بالبناء مرة واحدة إن
أردت التقاط الـpanic بعد الإقلاع.

يحوّل `scripts/crash_decode.py` عناوين oops الخام إلى `دالة+إزاحة` باستخدام
خريطة كل بناء المحفوظة في `out/crash/`.

## التحقق

لكل بناء حراس قبل التغليف:

- KMI: يجب أن توجد كل التصديرات الـ2,981 ويبقى `module_layout` على
  `ea759d7f` (`scripts/kmi_guard.py`).
- CRC: يجب أن تطابق كل قيم CRC الرمزية الـ2,981 بذرةً مستخرجة من وحدات
  الجهاز (`scripts/check_crc_baseline.py`)، فلا ينزاح أي تخطيط struct.
- الإخفاء: يجب أن يطابق الإعداد المدمج defconfig المخزوني، ويُجمَّع فلتر
  SuSFS في kallsyms ويُختبر بمسنده الحقيقي (`scripts/verify_kernel.py`).

فحوص الجهاز (SM-S921B، برنامج DZG1):

| التاريخ | النتيجة |
| --- | --- |
| 2026-11-02 | إقلاع، منح/رفض/سحب الروت، preinit، تثبيت موديول فوري، خمس إعادات نظيفة مع SELinux Enforcing. |
| 2026-11-18 | تحميل 361 وحدة vendor؛ انحراف KMI صفر؛ ومن تطبيق عادي اختفى مسار الفحص و`/sys/kernel/btf` ورموز الروت. |
| 2026-11-19 | إقلاع في نحو 45 ثانية؛ pstore نظيف؛ إعادة فحص الإخفاء مع `uname` والإصدار بشكل stock. |

يسجل البناء `hardware_boot_verified=false` لأنه يفحص مخرجات البناء فقط؛
ونتائج الهاتف موثقة في سجل المستودع.

## البناء التلقائي

يشغّل `.github/workflows/build.yml` نفس `build.sh` على GitHub Actions: عند
الدفع إلى `main` (مسارات البناء)، أو كل ست ساعات، أو يدويًا. تُنشر البنايات
الناجحة إصدارًا على GitHub بالحزم الثلاث، وتُتخطى البنايات المطابقة.

للتفعيل في fork: ارفع مدخلات الأرشيف كإصدار `build-inputs-v1`، واجعل متغير
`ENABLE_KERNEL_CI` بقيمة `true`، ثم شغّل الـworkflow يدويًا مرة.

## التنظيم

| المسار | المحتوى |
| --- | --- |
| `build.sh` | نقطة دخول البناء (تنزيل، باتشات، Bazel، تغليف) |
| `scripts/` | تجهيز وتحقق وتغليف وحراس KMI/CRC ونشر CI |
| `config/` | تجاوزات النواة وبذور KMI وقواعد sepolicy |
| `patches/` | باتشات دمج سامسونج والروت |
| `.cache/` و`out/` | تنزيلات ومساحة عمل وسجلات (مستثناة من Git) |
| `release/` | الحزم المبنية (مستثناة من Git) |

لا توجد رخصة خاصة بالمشروع؛ تبقى رخص المكونات الأصلية مع مصادرها.
