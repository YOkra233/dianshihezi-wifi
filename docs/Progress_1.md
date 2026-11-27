# Progress_1 — 中兴 B862AV3.2M (MSO9385 / Android 9) 外接 USB WiFi 适配

> **本文是给「新开对话」用的整合版进度文档**，由 2026-11-27 的全部工作整理而成。
> 详细历史证据链见同目录 `Progress.md`；本文只保留**可执行的结论**。

---

## 一句话现状

**核心障碍已攻克，但最终目标未达成。**

- ✅ **`wlan0` / `p2p0` 已能稳定创建**，`phy0`/`phy1` 注册，`initstate=live`，`insmod` 返回 0
- ✅ **不会再死机**（此前每次实验必断电，现在系统稳定）
- ❌ **WiFi 扫描仍不可用**（`iw dev wlan0 scan` → `scan aborted!`）
- ❌ 因此**还不能联网**

**本文写完时（2026-11-27 21:50）的设备现场**：

```
IP      192.168.137.165:5555   (会变)
uptime  550s
网卡    eth0 ip6_vti0 ip6tnl0 ip_vti0 lo p2p0 sit0 wlan0
模块    initstate = live
PHY     phy0 phy1
```

> 设备**当前在线且驱动已加载**，可以直接接着测扫描，无需重新加载。

---

## 零、快速上手（三分钟）

### 0.1 设备连接

```powershell
$adb = "E:\program\WorkBuddyAI\koreader_read\_adb\platform-tools\adb.exe"

# 设备 IP 每次重启都变，先扫网段
$jobs = @()
foreach ($p in 2..254) { $a = "192.168.137" + "." + $p; $jobs += (New-Object System.Net.NetworkInformation.Ping).SendPingAsync($a, 300) }
Start-Sleep -Milliseconds 1800
$found = @()
foreach ($j in $jobs) { if ($j.IsCompleted) { try { if ($j.Result.Status -eq 'Success') { $found += $j.Result.Address.ToString() } } catch {} } }
foreach ($i in $found) { & $adb connect ("$i" + ":5555") }
& $adb devices
```

网卡 MAC 固定 `E0-41-02-32-E2-28`，网段 `192.168.137.x`（ICS 共享）。

### 0.2 加载驱动（**已验证可用的完整流程**）

```sh
# 1. 关闭 panic_on_oops —— 否则任何小错都导致整机重启
echo 0 > /proc/sys/kernel/panic_on_oops
echo 20 > /proc/sys/kernel/panic

# 2. 先加载 cfg80211（原厂那个，347KB）
insmod /vendor/lib/modules/cfg80211.ko

# 3. 加载驱动 —— 必须用 setsid 脱离 adb 会话！
setsid sh -c 'insmod /data/local/tmp/8821cu_v2.ko ifname=wlan0 if2name=p2p0; echo RC=$? > /data/local/tmp/ins.out' </dev/null >/dev/null 2>&1 &
sleep 14

# 4. 验证
cat /data/local/tmp/ins.out          # 应为 RC=0
ls /sys/class/net/                   # 应出现 wlan0 和 p2p0
cat /sys/module/8821cu/initstate     # 应为 live
ls /sys/class/ieee80211/             # 应为 phy0 phy1
```

> ⚠️ **`setsid` 是必须的**。不加的话 adb 连接超时会对 `insmod` 发 SIGHUP 把它杀掉，
> 模块永远卡在 `initstate=coming`。这是本轮排查出的最大干扰项 ——
> 之前多次误判「驱动卡死」其中一部分其实是这个原因。
> dmesg 里能看到 `[WTF] (sh) send signal 1 to (insmod)`。

---

## 一、已完成的事项

### 1.1 硬件与固件（全部完成）

| 项目 | 值 |
|---|---|
| 盒子 | 中兴 **B862AV3.2-M_IPTV_ZNYY_HUNAN**（湖南移动 IPTV） |
| 芯片 | 晨星 MStar **MSO9385**（platform `c2p`，board `MSO9385-AMZ-M01-DH9`） |
| 系统 | Android 9 / SDK 28 / userdebug |
| 内核 | **4.9.169+** SMP PREEMPT mod_unload modversions aarch64 |
| 内核工具链 | gcc 4.9.2（crosstool-NG MStar-1.13.1-4.9-2015.04） |
| 用户态 | 仅 32 位（armeabi-v7a） |
| root | 自带 `/system/xbin/su` |
| ADB | 5555 端口预置，直连即 root |
| SELinux | **Disabled** |
| `/vendor` | ext4，可 `mount -o rw,remount /vendor` |
| **WiFi 接收器** | **`0bda:c811` = RTL8811CU / RTL8821CU** |
| `/data` | ext4 真实分区，**重启不丢**（4.3G 可用） |
| `/data/local/tmp` | **tmpfs，重启清空** |

**已完成**：

- [x] 解包两个原厂固件包（自写 ext4 解析器，Windows 无原生 ext4 支持）
- [x] 从救砖包提取 `boot.img` → uImage → 解出内核本体 `fw/orig/kernel_body.bin`
- [x] 从**设备本身**的 `boot.img` 解出真实内核 `fw/work/dev.pe.bin`（⭐ 反汇编用这个，不是救砖包那份）
- [x] 拉取设备 `/proc/config.gz`（5029 行，3741 个配置项）
- [x] 拉取设备完整 `/proc/kallsyms`（54000+ 符号）
- [x] 确认 `/vendor/lib/modules` 24 个 ko **全都不含 USB WiFi 驱动**
- [x] 确认 `/vendor/firmware/rtl8821c_fw` **已存在**（43KB，不用另找）

### 1.2 交叉编译环境（全部完成）

全部在 `E:\program\deepseek\A-deep-tool\`：

| 目录 | 内容 |
|---|---|
| `ndk/ndk-r27c/android-ndk-r27c/` | Android NDK r27c |
| `msys2/base/msys64/` | 便携版 MSYS2（bash / make） |
| `kernel/src/linux-4.9.169/` | linux-4.9.169 源码（**已配好，见第三节**） |
| `drv/v541/RTL8821CU_driver_v5.4.1-master/driver/` | 8821cu 驱动源码（**当前使用**） |
| `offprobe/` | 自制探针模块（tk / sg / cmp / sz / kp） |

### 1.3 驱动编译成功（关键里程碑）

- [x] 编出可加载的 `8821cu.ko`
  - `vermagic=4.9.169+ SMP preempt mod_unload modversions aarch64` ✅
  - `__versions` 0 条（走内核 `no symbol version` 放行分支）✅
  - alias 表含 `usb:v0BDApC811` ✅
  - 已禁用 `usb_reprobe_switch_usb_mode()`（避免 USB 重新枚举）

**编译期三大难题（已攻克）**：

| 难题 | 原因 | 解决方案 |
|---|---|---|
| vermagic 不匹配 | 内核是 `4.9.169+`，需带 `+` | 内核 `Makefile` 设 `EXTRAVERSION = +` |
| MODVERSIONS CRC 校验 | 内核要求符号 CRC 一致 | `Module.symvers` 留空 → `__versions` 0 条 → 内核警告后放行 |
| `stpcpy` 未导出 | clang 把 `strcpy+strlen` 优化成 `stpcpy` | 驱动 Makefile 加 `-fno-builtin` |
### 1.4 ⭐ 核心突破：找到并修复「动态注册网卡必崩」的根因

**根因**：编译内核树缺 `CONFIG_WIRELESS_EXT=y`，导致 `struct net_device` **少 16 字节**，所有字段偏移错位。

```c
// include/linux/netdevice.h
#ifdef CONFIG_WIRELESS_EXT
    const struct iw_handler_def *wireless_handlers;   // 8 bytes
    struct iw_public_data      *wireless_data;        // 8 bytes
#endif
    const struct net_device_ops *netdev_ops;          // <-- 之后全部前移 16 字节
```

**证据链**：

1. `panic_on_oops=0` 后抓到完整 oops：
```
Unable to handle kernel NULL pointer dereference at virtual address 00000000
PC is at __memcpy+0x2c
LR is at _rtw_memcpy+0x10 [8821cu]
Call trace:
  __memcpy
  rtw_os_ndev_register+0xec/0x1d4 [8821cu]
  rtw_os_ndevs_register+0x110/0x1ac [8821cu]
  rtw_drv_init+0x70c/0x7dc [8821cu]
```
2. 崩在 `_rtw_memcpy(ndev->dev_addr, adapter_mac_addr(adapter), ETH_ALEN)` → `dev_addr` 读出来是 NULL
3. **反汇编铁证**：
```
旧驱动（错）:  ldr x0, [x20, #0x310]    dev_addr @ 784
新驱动（对）:  ldr x0, [x20, #0x320]    dev_addr @ 800
差值 = 0x10 = 16 字节
```
4. **sizeof 实测**：修复前 2288，修复后 **2304**（与设备真值一致）

> **为什么之前多个会话都没发现**：`sizeof_net_device` 探针是在**同一棵错误的编译树**里编的，
> 两边都错，所以显示「一致」。这次是拿设备 `config.gz` 逐项 diff 才查出来。

**修复后效果**：`insmod` 不再崩 → `phy0` 注册成功 → `wlan0` / `p2p0` 成功创建。

### 1.5 固件通路验证（全部正常）

```
[69.656] [HALMAC][TRACE]download_firmware_88xx ===>
[69.697] [HALMAC][TRACE]download_firmware_88xx <===        41ms 完成
[69.701] rtl8821c_fw_dl Download Firmware from array success
[69.705] hal_read_mac_hidden_rpt OK! (1, 4ms), fwdl:1, id:0x19   <- USB 双向都通
[103.66] FW Version:20 SubVersion:1
[103.66] rtl8821c_hal_init_main: successful
```

**`hal_read_mac_hidden_rpt OK` 这条最关键**：它要发 USB bulk-out 请求再读回 bulk-in 响应。
说明固件下载 ✅、USB 双向传输 ✅、固件能响应 H2C ✅、MAC 读出真实值 `90:de:80:9f:59:e4` ✅

> **所以：不是 USB 问题，不是固件问题，不是网线干扰。**
> （用户曾问「是不是插着网线所以扫不到」—— **不是**，
> `eth0` 和 `wlan0` 在内核里是两个完全独立的 netdev，扫描走 802.11 空口，与有线链路无任何耦合。）

### 1.6 其他已验证的事实

- [x] `ip tuntap add` 动态建 netdev **完全正常**（证明内核 netdev 层没问题）
- [x] 原厂 `cfg80211.ko` 单独加载 **完全正常**（推翻「cfg80211 不兼容」假设）
- [x] 设备内核用 `mrs x0, SP_EL0` 取 current（`THREAD_INFO_IN_TASK=y`）

---

## 二、关键决策

### 2.1 仍然有效的决策

| # | 决策 | 理由 |
|---|---|---|
| D1 | **不刷机改固件，只运行时 insmod** | 避免变砖 |
| D2 | 从原厂备份包提取 boot.img | 比 dd 设备分区更安全 |
| D3 | 用「空 Module.symvers」绕过 CRC | 实测内核只警告放行，成本最低 |
| D4 | 用 NDK r27c clang，不用 GCC | 与 4.9 兼容；`-fno-builtin` 解 stpcpy |
| D5 | 用 MSYS2 便携版，不用 WSL | 本机 WSL 未装且虚拟化未开 |
| D6 | ⭐ **用设备自己的 boot.img 反汇编**，不用救砖包那份 | 两者内核不同，救砖包那份函数边界是错的 |
| D7 | ⭐ **载入驱动必须用 `setsid`**，脱离 adb 会话 | 否则 SIGHUP 杀掉 insmod，卡在 coming |
| D8 | ⭐ **每次得到能工作的 .ko 立刻备份 + 记 md5** | 编译结果不可复现（见 3.2） |

### 2.2 ⭐ 已证伪的方向（**不要再走，会浪费时间**）

| 曾认为 | 真相 | 证伪方式 |
|---|---|---|
| **`register_netdevice()` 内部死锁** | ❌ 错。是探针自己制造的伪阳性 | 探针传的 `call_netdevice_notifiers(1, dev)` 里 1 是 **NETDEV_UP 不是 NETDEV_REGISTER(5)** |
| **ABI 不匹配（wiphy/net_device 大小不同）** | ❌ 错 | 反汇编 + sizeof 实测 |
| **「`cfg80211` 与 MStar 内核不兼容」** | ❌ 错 | 原厂 cfg80211.ko 单独加载完全正常 |
| **IPv6 栈有问题** | ❌ 错 | 关掉全部 IPv6 仍崩 |
| **MStar 在 notifier 链上挂了私有插件** | ❌ 错 | 链上只有 `dst_dev_event` 和 `ip6_route_dev_notify` 两个标准回调 |
| **「`flush_signals_thread()` 是崩溃点」** | ❌ **错**（本轮证伪） | v2/v4 两版 `rtw_cmd_thread` 反汇编**都没有 `SP_EL0` 访问**，该行早被编译器优化掉。之前把 `x20` 误认为 `sp_el0` |
| **把设备 config.gz 全量同步到编译树** | ❌ **不可行**（本轮证伪） | `CONFIG_THREAD_INFO_IN_TASK=y` 需要 `arch/arm64/include/asm/current.h`，**这个 4.9 树里根本没有**；补 shim 会触发同名宏递归，编译不过 |

### 2.3 结论性判断

**不要再沿着「ABI 对齐」往下推。** 每修一个结构体就暴露下一个，收益已快速递减。
当前剩下的问题**不是 ABI 问题**，而是 `RTW_CMD_THREAD` 崩溃（具体见第四节）。

---

## 三、当前环境状态（直接可用）

### 3.1 编译树配置（已配好，**不要随意改**）

`E:\program\deepseek\A-deep-tool\kernel\src\linux-4.9.169`

```
CONFIG_WIRELESS_EXT=y              <- 必须（struct net_device 多 16 字节）
CONFIG_WEXT_PRIV=y                 <- 必须
CONFIG_CGROUP_BPF=y                <- 必须（影响 CGROUP_SUBSYS_COUNT）
CONFIG_SOCK_CGROUP_DATA=y          <- 必须
CONFIG_CC_STACKPROTECTOR_NONE=y    <- 必须（否则 TLS 读崩溃）
# CONFIG_THREAD_INFO_IN_TASK       <- 必须保持关闭（本树不支持）
```

> ⚠️ **配置要同步三处**，只改 `.config` **不生效**：
> 1. `.config`
> 2. `include/generated/autoconf.h`
> 3. `include/config/auto.conf`
>
> 用 `tools/regen_hdr.py` 从 `.config` 机械生成后两者。

### 3.2 ⚠️ 编译结果不可复现（重要）

**同一份源码、同一份配置，两次 `make clean` + 全量重编，产出的模块行为可能不同。**

实例：`v2` 能建网卡、`v4` 不能，而两者源码只差几行**被编译器优化掉**的代码。

**对策**：每次得到能工作的 `.ko`，立刻备份并记录 `md5sum`。

### 3.3 可用基线（唯一验证过能建双网卡的）

```
文件： fw/device/8821cu_v2.ko
大小： 4445008 字节
MD5 ： 4ACE910159C4C2BC4B2FE64719AD5C9E
效果： wlan0 + p2p0 + phy0 + phy1 全部出现，initstate=live
```

### 3.4 驱动源码当前状态

`drv/v541/RTL8821CU_driver_v5.4.1-master/driver` 已回退到**与 v2 对应的状态**：
只保留原有配置，**无额外功能改动**（`flush_signals_thread` 的改动已回退，4 处 `RTW_INFO` 已还原）。

### 3.5 交叉编译命令（MSYS2 bash）

```bash
K=/e/program/deepseek/A-deep-tool/kernel/src/linux-4.9.169
TC=/e/program/deepseek/A-deep-tool/ndk/ndk-r27c/android-ndk-r27c/toolchains/llvm/prebuilt/windows-x86_64/bin

cd /e/program/deepseek/A-deep-tool/drv/v541/RTL8821CU_driver_v5.4.1-master/driver
make clean
make ARCH=arm64 \
  CC=$TC/aarch64-linux-android21-clang.cmd \
  LD=$TC/ld.lld.exe AR=$TC/llvm-ar.exe NM=$TC/llvm-nm.exe \
  OBJCOPY=$TC/llvm-objcopy.exe OBJDUMP=$TC/llvm-objdump.exe STRIP=$TC/llvm-strip.exe \
  KSRC=$K KVER=4.9.169+ modules

# 去调试符号（~50MB -> ~4.4MB）
$TC/llvm-strip.exe --strip-debug -o /e/program/deepseek/dianshihezi/fw/device/新名字.ko 8821cu.ko
```

编译约 **4 分钟**。

---

## 四、未完成的待办

### 4.1 ⭐ 最高优先级：定位 `rtw_cmd_thread+0x340` 崩溃

**现象**：

```
[135.521] RTW: cfg80211_rtw_scan(wlan0)              <- 扫描请求进来了
   ...6.2 秒静默，零日志...
[141.792] RTW: rtw_scan_timeout_handler(wlan0) fw_state=808
[141.792] RTW: rtw_indicate_scan_done(wlan0)        <- 超时兜底
```

同一次启动的 oops：

```
CPU: 0 PID: 4397 Comm: RTW_CMD_THREAD
PC is at rtw_cmd_thread+0x340/0x73c [8821cu]
x0 : 0000000000000000
```

**`RTW_CMD_THREAD` 死了**，而扫描命令必须由它派发 → 命令发不出去 → 只能等超时。

**已反汇编到崩溃指令**：

```
0xf5c:  ldr x0, [x20, #0x10]
0xf60:  ldr x8, [x0, #0x8]      <== x0 = NULL，崩在这里
```

**建议的下一步（按顺序）**：

1. **用 `rtw_drv_log_level=5` 跑扫描，抓崩溃前最后一条 RTW 日志**
   —— 能直接看出当时在处理哪个 `cmdcode`

   ```sh
   echo 5 > /sys/module/8821cu/parameters/rtw_drv_log_level
   dmesg -c > /dev/null
   iw dev wlan0 scan
   dmesg | grep RTW | tail -40
   ```

2. **在 `core/rtw_cmd.c` 的 `post_process:` 段加探针**
   （该段约 659-690 行，有 `pcmd->padapter` 解引用）
   打印 `pcmd`、`pcmd->cmdcode`、`pcmd->padapter`，定位是哪个命令对象坏了

3. **重点怀疑 `pcmd->padapter` 为空**
   —— 即 `rtw_free_cmd_obj(pcmd)` 之后仍被使用（use-after-free）

4. 备选：`rtw_cmd_thread` 里 `wlancmds[pcmd->cmdcode].h2cfuns` 数组越界
   （代码已有 `cmdcode >= sizeof(wlancmds)/sizeof(...)` 检查，但可能被优化掉）

### 4.2 若扫描修好之后（已准备好，但未验证）

> ⚠️ **以下步骤都依赖「扫描可用」，目前不能执行。**

- [ ] 把 `0bda:c811` 加进 `/vendor/etc/wifi/wifi_list.conf`
- [ ] 给 `/vendor/bin/wifi_load_driver.sh` 加 RTL8821CU 分支
- [ ] 给 `/vendor/bin/startSupplicant.sh` 加分支（用 `wpa_supplicant_rtl`）
- [ ] 给 `/vendor/bin/startWifiHal.sh` 加分支（用 `wifi@1.0-service-realtek`）
- [ ] 把 `8821cu_v2.ko` 拷进 `/vendor/lib/modules/`
- [ ] 按顺序加载：`firmware_class.ko` → `cfg80211.ko` → `8821cu.ko`

**配置文件模板（内容已确认过格式）**：

`wifi_list.conf` 追加：
```
==========================
wifi_vendor_name=RTL8821CU
order=16
count_vid_pid=1
vid_pid=0x0bda:0xc811
sta_name=wlan0
ap_name=wlan0
p2p_name=p2p0
wlan_user_load_driver=0
==========================
```

`wifi_load_driver.sh` 追加（放在 `esac` 之前）：
```sh
RTL8821CU)
insmod /vendor/lib/modules/cfg80211.ko
insmod /vendor/lib/modules/8821cu.ko ifname=wlan0 if2name=p2p0
;;
```

### 4.3 备选方案（若软件路线最终走不通）

- [ ] **WiFi 转网口小设备（30-50 元）** —— 投入产出比最优
- [ ] 电脑网络共享（当前方案，已验证可用）
- [ ] 把盒子放到有网线的位置

---

## 五、已知的坑（务必先看）

| 坑 | 说明 |
|---|---|
| **`rmmod 8821cu` 必段错误** | refcnt 变 -1，模块锁死，**只能重启设备** |
| **不加 `setsid` 的 `insmod` 会被 SIGHUP 杀掉** | 模块卡在 `coming`，误以为驱动卡死 |
| **`: > /dev/kmsg` 会清空内核日志** | 排查时**不要**这么做，会丢掉所有现场 |
| 每次重启 IP 都会变 | 需扫网段（MAC 固定 `E0-41-02-32-E2-28`）|
| `/data/local/tmp` 是 tmpfs | 重启清空，模块每次都要重推 |
| `/data` 是 ext4 | **可以**放持久化日志 |
| `panic_on_oops` 默认 1 | 任何 oops 立即重启；排查前先设 0 |
| `panic` 默认 0 | 需手动 `echo 20 > /proc/sys/kernel/panic` 才能自动重启 |
| `kptr_restrict` 默认 2 | 需 `echo 0 > /proc/sys/kernel/kptr_restrict` 读 kallsyms |
| `CONFIG_KPROBES` / `FTRACE` / `PSTORE` / `MAGIC_SYSRQ` | **全部未开启**，无法在线抓栈 |
| `save_stack_trace_tsk` | 存在但**未导出**，需 `kallsyms_lookup_name` |
| `cfg80211_own.ko`（自编的） | 加载会崩，**只作对照，不要装** |
| 设备上残留 `.ko` | 重启后清空，但**卡死前最好删掉**以免 `init` 扫描到 |

---

## 六、工具与产物清单

### 6.1 驱动模块（`fw/device/`）

| 文件 | 说明 | 状态 |
|---|---|---|
| **`8821cu_v2.ko`** | **可用基线**，能建 wlan0/p2p0 | ✅ **推荐** |
| `8821cu_wext.ko` | 首个能建网卡的版本 | ⚠️ 被 v2 取代 |
| `8821cu_v4.ko` | flush_signals 置空 | ❌ 证伪 |
| `8821cu_v3.ko` | 同上 + 多余改动 | ❌ 已回退 |
| `8821cu_final.ko` / `final2.ko` / `ok.ko` | THREAD_INFO 实验版 | ❌ 都不可用 |
| `8821cu_fix.ko` | 最早版本（会崩） | ❌ 历史 |
| `cfg80211.ko` | 设备原厂（347KB） | ✅ **必须用它** |
| `cfg80211_own.ko` | 上游源码版（448KB） | ❌ 加载崩，仅对照 |

### 6.2 分析工具（`tools/`）

| 文件 | 用途 |
|---|---|
| **`kdisasm.py`** | ⭐ 反汇编器：`python kdisasm.py dev <起址> <止址>`，自动标 kallsyms |
| **`mk_pe.py`** | 把 `.text` 包成合法 PE 供 llvm-objdump |
| **`extract_kernels.py`** | 从 boot.img 解内核 |
| **`regen_hdr.py`** | ⭐ 从 `.config` 生成 `autoconf.h` / `auto.conf` |
| `cfgdiff.py` / `cfgdiff2.py` | 设备 config 与编译树 diff |
| `restore_targeted.py` | 恢复「精确组合」配置 |

（其余一次性分析脚本已清理，需要时可用 `kdisasm.py` 重新反汇编定位）

### 6.3 反汇编关键地址

```
内核 .text 虚拟基址     0xffffff8008081000
register_netdevice      0xffffff80087a1364
netdev_chain 数据       0xffffff8009000308
flush_signals           0xffffff80080d17dc
设备真实内核镜像        fw/work/dev.pe.bin
```

**反汇编用法**：
```bash
python tools/kdisasm.py dev 0xffffff80087a1364 0xffffff80087a1884
#                           ^内核标记 ^起始地址        ^结束地址
```
自动从 `kallsyms2.txt` 标注函数名和偏移。

---

## 七、新对话第一句话建议

> 继续电视盒子 WiFi 适配。请先读 `E:\program\deepseek\dianshihezi\Progress_1.md`。
> **`wlan0`/`p2p0` 已经能成功创建了**（用 `8821cu_v2.ko` + `setsid insmod`），
> 但**扫描不可用**，卡在 `RTW_CMD_THREAD` 崩溃（`rtw_cmd_thread+0x340`，x0=NULL）。
> 下一步：用 `rtw_drv_log_level=5` 抓崩溃前最后一条日志，定位是哪个 cmdcode。

**不要做的**：
- ❌ 不要改 `flush_signals_thread()`（已证伪）
- ❌ 不要全量同步 `config.gz`（编译不过）
- ❌ 不要 `rmmod 8821cu`（必段错误，只能重启）
- ❌ 不要在非 `setsid` 下 `insmod`
- ❌ 不要 `: > /dev/kmsg`（会清空现场日志）

---

## 八、最终评价

**做到了什么**：解决了困扰多个会话的核心难题 —— 「这台机器的内核拒绝动态注册无线网卡」。
真因是编译树缺 `CONFIG_WIRELESS_EXT=y` 导致 `struct net_device` 少 16 字节。
现在 `wlan0` / `p2p0` / `phy0` / `phy1` 都能正常出现，系统不再崩溃。

**没做到什么**：还不能联网。扫描命令线程 `RTW_CMD_THREAD` 崩溃，WiFi 扫不到接入点。

**风险提示**：这棵 4.9 源码树和设备厂商私有树之间存在**系统性差异**（本轮已发现三处）：
`net_device` 布局、`CGROUP_SUBSYS_COUNT`、`THREAD_INFO_IN_TASK` 语义。
每修一处就暴露下一处，且全量同步已证明不可行（缺 `current.h`）。
**继续深挖的技术风险与时间成本都很高。**

**如果只是想联网**：WiFi 转网口小设备（30-50 元）仍然是最省事的方案。
