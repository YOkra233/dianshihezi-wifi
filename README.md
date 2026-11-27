# B862AV3.2M USB WiFi 适配 (RTL8821CU)

> 中兴 B862AV3.2M (MStar **MSO9385** / Android 9 / Kernel 4.9.169+) 外接 **RTL8821CU** USB 无线网卡
> 从「加载即崩溃」到「扫描、关联、上网全部可用」的完整逆向与适配记录。

[![Kernel](https://img.shields.io/badge/kernel-4.9.169%2B-blue)]()
[![Android](https://img.shields.io/badge/android-9%20(SDK%2028)-green)]()
[![Arch](https://img.shields.io/badge/arch-aarch64-orange)]()
[![Status](https://img.shields.io/badge/status-working-brightgreen)]()

---

## 概览

| 项目 | 内容 |
|---|---|
| 设备 | 中兴 B862AV3.2-M_IPTV_ZNYY_HUNAN（湖南移动 IPTV） |
| 芯片 | MStar **MSO9385**（platform `c2p`） |
| 系统 | Android 9 / SDK 28 / userdebug / SELinux Disabled |
| 内核 | **4.9.169+** SMP PREEMPT mod_unload modversions aarch64 |
| 网卡 | **`0bda:c811` = RTL8811CU / RTL8821CU** |
| 驱动源码 | RTL8821CU_driver_v5.4.1 |
| 交叉工具链 | Android NDK r27c (clang) |
| 可用模块 | **`driver/8821cu_v7.ko`**（MD5 `ABF138928CC9645B2FCC0F9DC2FAB860`）|

---

## 最终状态

| 能力 | 状态 | 备注 |
|---|---|---|
| `wlan0` / `p2p0` 创建 | ✅ | 开机自动 |
| `phy0` / `phy1` 注册 | ✅ | |
| **扫描** | ✅ | 连续 30 次全通过，每次 16~24 个 BSS |
| **关联 (auth/assoc)** | ✅ | `assoc success` |
| **4-way 握手** | ✅ | `PTK=CCMP GTK=TKIP` |
| **DHCP 拿 IP** | ✅ | |
| **实际上网** | ✅ | ping 网关/公网、DNS 解析均通过 |
| 崩溃 | ✅ 已消除 | 0 次 oops，`RTW_CMD_THREAD` 存活 |
| Android 框架集成 | ⚠️ 部分 | `dumpsys wifi` = enabled，HAL 走 realtek；见「已知限制」 |

---

## 三个核心问题与解决

整个适配卡在三个**互相独立**的 ABI/配置问题上。它们各自都会让驱动表现异常，叠加在一起极难定位。

### 问题 1：`struct net_device` 少 16 字节

**症状**：`insmod` 后立即 oops，崩在 `rtw_os_ndev_register` 的 `_rtw_memcpy(ndev->dev_addr, ...)`。

**根因**：编译内核树缺 `CONFIG_WIRELESS_EXT=y`，导致 `net_device` 少了 `wireless_handlers` + `wireless_data` 两个指针：

```c
// include/linux/netdevice.h
#ifdef CONFIG_WIRELESS_EXT
    const struct iw_handler_def *wireless_handlers;   // 8 bytes
    struct iw_public_data      *wireless_data;        // 8 bytes
#endif
    const struct net_device_ops *netdev_ops;          // <-- 之后全部前移 16 字节
```

**证据**：反汇编对比
```
旧驱动（错）:  ldr x0, [x20, #0x310]    dev_addr @ 784
新驱动（对）:  ldr x0, [x20, #0x320]    dev_addr @ 800
差值 = 0x10 = 16 字节
```

---

### 问题 2：`struct net_device` 又少 8 字节 ⭐ 新发现

**症状**：`insmod` 返回 0、`initstate=live`，但 `wlan0` 建不起来 / 一碰就崩。

**根因**：编译树 `.config` 里 **`CONFIG_SYSFS` 整行缺失**（注意：不是 `=n`，而是**根本没有这一行**）。于是 `autoconf.h` 里没有 `#define CONFIG_SYSFS 1`，`net_device` 少了 `queues_kset` 那 8 字节：

```c
// include/linux/netdevice.h
#ifdef CONFIG_SYSFS
    struct kset       *queues_kset;     // 8 bytes, 位于 dev_addr 之前
#endif
```

**这就是「编译结果不可复现」的真相**。历史上同名源码两次编译结果不同，实际是配置漂移：

| 版本 | `dev_addr` 偏移 | 结果 | 缺什么 |
|---|---|---|---|
| `8821cu_fix.ko` | 0x310 | 崩 | 缺 WIRELESS_EXT (−16) |
| `8821cu_v3.ko` | 0x318 | 不能建网卡 | 缺 SYSFS (−8) |
| `8821cu_v4.ko` | 0x318 | 不能建网卡 | 缺 SYSFS (−8) |
| **`8821cu_v2.ko`** | **0x320** | ✅ 能建网卡 | 两个都对 |
| **`8821cu_v7.ko`** | **0x320** | ✅ 扫描可用 | 两个都对 |

**根本不是什么编译器玄学，是配置漏项。**

> 提供 [tools/verify_ko.py](tools/verify_ko.py)：编译后直接读 ELF 校验 `dev_addr` 偏移，不通过就别上机。

---

### 问题 3：`SP_EL0` 语义差异导致 `RTW_CMD_THREAD` 崩溃

**症状**：
```
CPU: 0 PID: 4397 Comm: RTW_CMD_THREAD
PC is at rtw_cmd_thread+0x340/0x73c [8821cu]
x0 : 0000000000000000
Unable to handle kernel NULL pointer dereference at virtual address 00000008
```
`RTW_CMD_THREAD` 死亡后，扫描命令发不出去，只能等 6 秒超时。

**根因**：设备内核 `CONFIG_THREAD_INFO_IN_TASK=y`，`SP_EL0` 直接就是 `struct task_struct *`；而驱动按 `=n` 的旧布局编译，`current` 展开成 `current_thread_info()->task`：

```asm
0xf5c:  ldr  x0, [x20, #0x10]   ; x20 = mrs SP_EL0 = task_struct*
0xf60:  ldr  x8, [x0, #0x8]     ; *(task+0x10) 恰好是 NULL -> 崩在 0x8
```

**决定性证据** —— 反汇编设备内核自己的 `flush_signals`（`0xffffff80080d17dc`）：

```asm
ffffff80080d1844:  mrs  x19, SP_EL0        ; <== SP_EL0 直接当 task_struct*
ffffff80080d1848:  ldr  x0, [x19, #0x610]  ; ->sighand
```

**修复**：在 `include/osdep_service.h` 里去掉 `flush_signals(current)` 调用（该函数只清当前内核线程的挂起信号，驱动不依赖）。
详见 [patches/01_flush_signals_thread.patch](patches/01_flush_signals_thread.patch)。

---

### 附带问题：IPS 省电让扫描返回 0 个 AP

ABI 全对齐后单次扫描能出 18 个 BSS，但**连续扫描会全部返回 0**。dmesg：

```
RTW: ==>ips_enter cnts:11
RTW: nolinked power save enter
RTW: ===> rtw_ips_pwr_down...................
RTW: usb_read_port_cancel
```

IPS 把 USB 端点关掉了。**修复**：改驱动默认值为 `PS_MODE_ACTIVE` / `IPS_NONE`，加载即生效，无需传参。
详见 [patches/02_power_save_defaults.patch](patches/02_power_save_defaults.patch)。

---

## 编译

### 1. 内核树配置（**三处必须同步**）

见 [patches/03_kernel_config_required.txt](patches/03_kernel_config_required.txt)。关键项：

```
CONFIG_WIRELESS_EXT=y      # 多 16 字节
CONFIG_SYSFS=y             # 多 8 字节  ★ 最容易漏
CONFIG_WEXT_PRIV=y
CONFIG_CGROUP_BPF=y
CONFIG_SOCK_CGROUP_DATA=y
CONFIG_CC_STACKPROTECTOR_NONE=y
# CONFIG_THREAD_INFO_IN_TASK 必须保持关闭
```

> ⚠️ 只改 `.config` 不生效！必须同时生成：
> - `include/generated/autoconf.h`
> - `include/config/auto.conf`
>
> 用 [tools/regen_hdr.py](tools/regen_hdr.py) 机械生成。

### 2. 交叉编译

```bash
K=/path/to/linux-4.9.169
TC=/path/to/android-ndk-r27c/toolchains/llvm/prebuilt/windows-x86_64/bin

cd driver
make clean
make ARCH=arm64 \
  CC=$TC/aarch64-linux-android21-clang.cmd \
  LD=$TC/ld.lld.exe AR=$TC/llvm-ar.exe NM=$TC/llvm-nm.exe \
  OBJCOPY=$TC/llvm-objcopy.exe OBJDUMP=$TC/llvm-objdump.exe STRIP=$TC/llvm-strip.exe \
  KSRC=$K KVER=4.9.169+ modules

# 去调试符号（约 50MB -> 4.4MB）
$TC/llvm-strip.exe --strip-debug -o 8821cu.ko 8821cu.ko
```

编译约 4 分钟。

### 3. ⚠️ 上机前必检

```bash
python tools/verify_ko.py 8821cu.ko
# 必须输出 PASS，且 dev_addr offset = 0x320
```

**不要凭「上次能跑」就假设这次也对。**

---

## 部署与使用

### 方式 A：手动加载（调试用）

```bash
adb push driver/8821cu_v7.ko /data/local/tmp/
adb push scripts/load_wifi.sh /data/local/tmp/
adb shell sh /data/local/tmp/load_wifi.sh
```

### 方式 B：接入 Android 框架（开机自动）

按 [patches/04_vendor_wifi_scripts.md](patches/04_vendor_wifi_scripts.md) 改四个文件：

1. `/vendor/etc/wifi/wifi_list.conf` — 加入 `0bda:c811`
2. `/vendor/bin/wifi_load_driver.sh` — 加 `RTL8821CU)` 分支
3. `/vendor/bin/startSupplicant.sh` — 加 `RTL8821CU)` 分支
4. `/vendor/bin/startWifiHal.sh` — 加 `RTL8821CU)` 分支

再把 `8821cu_v7.ko` 放到 `/vendor/lib/modules/8821cu.ko`。

重启后应看到：
```
$ getprop mstar.wlan.driver
RTL8821CU
$ cat /sys/module/8821cu/initstate
live
$ ps -A | grep hardware.wifi
wifi 2041 ... android.hardware.wifi@1.0-service-realtek
```

### 连接 WiFi

```bash
adb shell sh connect_wifi.sh "你的SSID" "你的密码"
```

---

## 仓库结构

```
.
├── README.md                      # 本文
├── driver/
│   ├── 8821cu_v7.ko               # ⭐ 可用基线（MD5 ABF1389...）
│   ├── 8821cu_v2.ko               # 历史基线（能建网卡，扫描崩）
│   └── cfg80211.ko                # 设备原厂，必须用它
├── patches/
│   ├── 01_flush_signals_thread.patch
│   ├── 02_power_save_defaults.patch
│   ├── 03_kernel_config_required.txt
│   └── 04_vendor_wifi_scripts.md
├── scripts/
│   ├── load_wifi.sh               # 一键加载 + 自检
│   └── connect_wifi.sh            # 一键连接 WiFi
├── tools/
│   ├── verify_ko.py               # ⭐ 编译后 ABI 自检
│   ├── kdisasm.py                 # 内核镜像反汇编（自动标 kallsyms）
│   ├── regen_hdr.py               # 从 .config 生成 autoconf.h / auto.conf
│   ├── extract_kernels.py         # 从 boot.img 解内核
│   ├── mk_pe.py                   # .text 打包成 PE 供 llvm-objdump
│   ├── cfgdiff.py / cfgdiff2.py   # 设备 config 与编译树 diff
│   └── restore_targeted.py        # 恢复精确配置组合
├── docs/
│   ├── Progress.md                # 完整历史证据链
│   ├── Progress_1.md              # 第一轮整合
│   ├── Progress_2.md              # ⭐ 突破记录（本仓库核心）
│   ├── WiFi适配方案.md
│   ├── ABI二分结果.md
│   ├── 卡死点深入分析.md
│   ├── 编译条件说明.md
│   └── README-给用户的话.md
└── evidence/
    ├── oops_rtw_cmd_thread.log    # 崩溃现场原始日志
    └── device_kernel_config_key.txt
```

---

## 已知限制

### 1. `task_struct` 仍有 8 字节偏差

设备 `CONFIG_THREAD_INFO_IN_TASK=y`，本编译树 4.9 不支持（缺 `arch/arm64/include/asm/current.h`，补 shim 会触发同名宏递归）。

| 字段 | 设备 | 编译树 | 驱动是否使用 |
|---|---|---|---|
| `signal` | 0x608 | 0x600 | ❌ |
| `sighand` | 0x610 | 0x608 | ❌ |
| `pending` | 0x630 | 0x628 | ❌ |
| `comm` | 0x5d0 | 0x5d0 | ✅ 一致 |
| `pid` | 0x420 | 0x420 | ✅ 一致 |
| `stack` | 0x8 | 0x8 | ✅ 一致 |

驱动只通过 `flush_signals_thread()` 触及 `signal_pending()`，该调用已移除，因此**不影响功能**。

### 2. Android 框架的 WiFi 扫描列表

`dumpsys wifi` 显示 `Wi-Fi is enabled`，HAL 已切到 realtek，`wpa_supplicant_rtl` 也被框架自动拉起。但该 ROM 的 framework 被裁剪过（`dumpsys` 中完全没有 `ScanRequestProxy` / `WifiScanner` 段），`mNumScans` 恒为 0，导致系统 WiFi 列表为空。

**绕过方式**：用 `scripts/connect_wifi.sh` 直接经 `wpa_supplicant` 连接，功能完全正常（已实测能上网）。

### 3. 第三方桌面（当贝）的 WiFi 界面缺陷

当贝桌面 `WifiActivity` 有「有线/无线互斥」逻辑：检测到 `eth0` 存在时，会 `Toast("请拔掉网线!")` 并 `setWifiEnabled(false)` 把 WiFi 关掉，导致界面开关与实际状态不一致。

实测日志：
```
I com.dangbei.launcher.ui.set.wifi.c: wifi 当前并非链接到wifi
D WifiService: setWifiEnabled: false pid=24610, uid=10025, package=com.dangbei.tvlauncher.lite
```

这是当贝自身的设计缺陷，与本驱动无关。**插着网线时不要在当贝里点 WiFi 开关**。

---

## 踩过的坑

| 坑 | 说明 |
|---|---|
| **`rmmod 8821cu` 必段错误** | refcnt 变 -1，模块锁死，**只能重启** |
| **不加 `setsid` 的 `insmod` 会被杀掉** | adb 超时发 SIGHUP，模块卡在 `coming` |
| **`: > /dev/kmsg` 会清空内核日志** | 排查时**不要**这么做 |
| **`panic_on_oops` 默认 1** | 任何 oops 立即重启；排查前先设 0 |
| **`/data/local/tmp` 是 tmpfs** | 重启清空，模块每次都要重推 |
| **`/data` 是 ext4** | 可以放持久化文件 |
| **`/vendor` 重启恢复只读** | 但写入的改动会保留在 ext4 分区 |
| **设备 IP 每次重启都变** | 需扫网段，MAC 固定 `E0-41-02-32-E2-28` |
| **`kptr_restrict` 默认 2** | 需设 0 才能读 kallsyms 地址 |
| **`CONFIG_KPROBES`/`FTRACE`/`PSTORE` 全未开** | 无法在线抓栈 |

---

## 关键地址（供再次分析）

```
内核 .text 虚拟基址     0xffffff8008081000
设备真实内核镜像        fw/work/dev.pe.bin
kallsyms                fw/device/kallsyms2.txt

flush_signals           0xffffff80080d17dc   # task_struct 布局铁证
bpf_get_smp_processor_id 0xffffff8008167380  # task->cpu @0x424
register_netdevice      0xffffff80087a1364
```

反汇编用法：
```bash
python tools/kdisasm.py dev 0xffffff80080d17dc 0xffffff80080d1860
#                          ^内核标记 ^起始地址        ^结束地址
```

---

## 逆向方法备忘

本项目全程未使用 kprobes/ftrace（内核都没开），靠的是：

1. **反汇编设备内核**，对照驱动生成的汇编，找结构体偏移差异
2. **写编译期探针模块**，把 `offsetof`/`sizeof` 编译成常量塞进 `.rodata`，在主机上直接读 ELF 拿数值 —— 不用上机、不会崩
3. **`llvm-objdump -d -r`** 带重定位信息，能看清调用了哪个符号
4. **`dexdump -d`** 反编译 APK（设备自带），分析第三方应用逻辑

> 第 2 条特别有用：设备不能跑探针（会崩），但探针的**编译产物**里有答案。

---

## 致谢

- Realtek RTL8821CU Linux 驱动 v5.4.1
- Android NDK r27c 交叉工具链
- 上游 Linux 4.9.169 源码

## License

本项目中的脚本与分析文档采用 MIT 协议。
`8821cu_v7.ko`、`8821cu_v2.ko` 派生自 Realtek 官方驱动（GPL v2）。
`cfg80211.ko` 为设备原厂文件，仅作存档。

---

*最后更新：2026-11-28*
