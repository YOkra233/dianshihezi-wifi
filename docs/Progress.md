# Progress — 中兴 B862AV3.2M (MSO9385 / Android 9) 外接 USB WiFi 适配

> **一句话现状（2026-11-27 21:45 最终）**：
> **`wlan0` / `p2p0` 已能稳定创建**（`insmod` 返回 0，`initstate=live`，`phy0`/`phy1` 均注册）——
> 这是本项目的核心突破，困扰多个会话的「内核拒绝动态注册无线网卡」已彻底解决。
> **但扫描仍不可用**：`iw dev wlan0 scan` 超时中止，根因是 `RTW_CMD_THREAD` 崩溃。
> **详见「终章」节（本文件第一节，必读；含两个已证伪的错误方向，务必先看）。**

**最后更新**：2026-11-27 21:45
**工作目录**：`E:\program\deepseek\dianshihezi`

---

## 终章、2026-11-27 20:55-21:45 最终结论（**新对话先读这一节**）

### Z.1 现在的真实状态

| 能力 | 状态 | 证据 |
|---|---|---|
| `wlan0` 创建 | ✅ **成功** | `ip -o link` 显示 `7: wlan0 ... link/ether 90:de:80:9f:59:e4` |
| `p2p0` 创建 | ✅ **成功** | `8: p2p0 ... link/ether 92:de:80:9f:59:e4` |
| `phy0`/`phy1` 注册 | ✅ **成功** | `ls /sys/class/ieee80211/` → `phy0 phy1` |
| 模块加载 | ✅ **成功** | `insmod` 返回 `RC=0`，`initstate=live` |
| 系统稳定 | ✅ **不再崩溃** | 建网卡过程 0 oops |
| **WiFi 扫描** | ❌ **不可用** | `iw dev wlan0 scan` → `scan aborted!` |
| **连接 WiFi** | ❌ 不可用 | 依赖扫描，未验证 |

**可用产物**：`fw/device/8821cu_v2.ko`（4.44 MB，这是唯一验证过能建出双网卡的版本）

### Z.2 加载步骤（已验证可用，务必按顺序，用 setsid 脱离 adb）

```sh
# 1. 关 panic_on_oops（否则小错就重启）
echo 0 > /proc/sys/kernel/panic_on_oops
echo 20 > /proc/sys/kernel/panic

# 2. 先加载 cfg80211
insmod /vendor/lib/modules/cfg80211.ko

# 3. 加载驱动 —— 必须 setsid 脱离 adb 会话！
#    否则 adb 超时断开时 SIGHUP 会杀掉 insmod，模块卡在 coming 状态
setsid sh -c 'insmod /data/local/tmp/8821cu_v2.ko ifname=wlan0 if2name=p2p0; echo RC=$? > /data/local/tmp/ins.out' </dev/null >/dev/null 2>&1 &
sleep 14
cat /data/local/tmp/ins.out          # 应为 RC=0
ls /sys/class/net/                   # 应出现 wlan0 和 p2p0
cat /sys/module/8821cu/initstate     # 应为 live
```

> ⚠️ **`setsid` 是关键**。之前多次「卡在 coming」实际上是 adb 超时发的 SIGHUP 杀了 insmod，
> 不是驱动问题。dmesg 里能看到 `[WTF] (sh) send signal 1 to (insmod)`。

### Z.3 扫描为什么不可用（根因已定位）

驱动日志（`rtw_drv_log_level=5` 时）：

```
[135.521] RTW: cfg80211_rtw_scan(wlan0)              <- 请求进来了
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

**已验证固件通路完全正常**（所以不是 USB、不是固件、不是网线干扰）：

```
[69.656] [HALMAC][TRACE]download_firmware_88xx ===>
[69.697] [HALMAC][TRACE]download_firmware_88xx <===        41ms
[69.701] rtl8821c_fw_dl Download Firmware from array success
[69.705] hal_read_mac_hidden_rpt OK! (1, 4ms), fwdl:1, id:0x19   <- USB 双向都通
[103.66] FW Version:20 SubVersion:1
[103.66] rtl8821c_hal_init_main: successful
```

### Z.4 ❌ 已证伪的两个方向（**不要再走**）

#### 证伪 #1：`flush_signals_thread()` 是崩溃点 —— 错

推断过程：`rtw_cmd_thread` 崩在 `ldr x0,[x20,#0x10]; ldr x8,[x0,#8]`，
而 `struct thread_info` 布局是 `flags@0 / addr_limit@8 / task@0x10`，
看起来像 `current` 取到 NULL。

**反汇编证伪**：

| 版本 | `rtw_cmd_thread` | 含 `SP_EL0` 访问 |
|---|---|---|
| `8821cu_v2.ko`（能建 wlan0） | `0xc20` | **False** |
| `8821cu_v4.ko`（把 flush_signals 置空） | `0xb18` | **False** |

**两版都没有 `SP_EL0` 访问** → `flush_signals_thread()` 本来就被编译器优化掉了，
v2 从一开始就没这个崩溃点。**`x20` 不是 `sp_el0`，是看错了寄存器。**

#### 证伪 #2：把设备 config.gz 全量同步到编译树 —— 不可行

按 3741 项全量覆盖 `.config` 后**编译直接失败**：

```
./arch/arm64/include/asm/thread_info.h:74: error: too many arguments
./include/asm-generic/preempt.h:10: error: use of undeclared identifier 'current'
```

原因：`CONFIG_THREAD_INFO_IN_TASK=y` 需要 `arch/arm64/include/asm/current.h`，
**这个 4.9 源码树里根本没有这个文件**（上游 4.9 的 arm64 还没引入，
设备厂商是在自己打补丁的私有树里编的）。补 shim 会陷入
`thread_info.h` 与 `include/linux/thread_info.h` 同名宏递归的死循环。

> **结论：只能走「精确组合」，不能全量同步。**

### Z.5 当前编译树的状态（已配好，可直接用）

`E:\program\deepseek\A-deep-tool\kernel\src\linux-4.9.169` 的配置为：

```
CONFIG_WIRELESS_EXT=y        <- 必须（struct net_device 多 16 字节）
CONFIG_WEXT_PRIV=y           <- 必须
CONFIG_CGROUP_BPF=y          <- 必须（影响 CGROUP_SUBSYS_COUNT）
CONFIG_SOCK_CGROUP_DATA=y    <- 必须
CONFIG_CC_STACKPROTECTOR_NONE=y   <- 必须（否则 TLS 读崩溃）
# CONFIG_THREAD_INFO_IN_TASK   <- 必须关闭（本树不支持）
```

**三处必须同步**（只改 `.config` 不生效）：
1. `.config`
2. `include/generated/autoconf.h`
3. `include/config/auto.conf`

生成脚本：`tools/regen_hdr.py`（从 `.config` 机械生成后两者）

### Z.6 下一步的唯一可行方向

不要再试 ABI 对齐（已到收益递减点）。真正该做的是**精确定位 `rtw_cmd_thread+0x340`**：

1. **用 `rtw_drv_log_level=5` 跑扫描，抓 `RTW_CMD_THREAD` 崩溃前的最后一条日志**
   —— 这能直接看出它当时在处理哪个命令（cmdcode）
2. 在 `core/rtw_cmd.c` 的 `post_process:` 段（`pcmd->padapter` 解引用处）前后加
   `pr_emerg` 打印 `pcmd`、`pcmd->cmdcode`、`pcmd->padapter`，定位是哪个命令对象坏了
3. 重点怀疑 `pcmd->padapter` 为空（`rtw_free_cmd_obj` 之后仍被使用）

**不要再做的事**：
- ❌ 不要改 `flush_signals_thread()`（已证伪）
- ❌ 不要全量同步 config.gz（编译不过）
- ❌ 不要用 `rmmod 8821cu`（必段错误，refcnt 变 -1，只能重启）
- ❌ 不要在非 setsid 下 `insmod`（SIGHUP 会杀掉它）

### Z.7 本轮新增产物

| 路径 | 说明 | 状态 |
|---|---|---|
| `fw/device/8821cu_v2.ko` | **可用基线**，能建出 wlan0/p2p0 | ✅ 推荐 |
| `fw/device/8821cu_v4.ko` | flush_signals 置空版 | ❌ 连 USB probe 都不走 |
| `fw/device/8821cu_v3.ko` | 同上（含多余 RTW_INFO 改动） | ❌ 已回退 |
| `fw/device/8821cu_wext.ko` | 首个能建网卡的版本 | ⚠️ 被 v2 取代 |
| `tools/regen_hdr.py` | 从 .config 生成 autoconf.h / auto.conf | ✅ |
| `tools/cfgdiff.py` | 设备 config 与编译树 diff | ✅ |

### Z.8 关于「编译结果不可复现」的重要提醒

同一份源码、同一份配置，两次 `make clean` + 全量重编，
产出的模块行为可能不同（v2 能建网卡，v4 不能，而两者源码只差几行被优化掉的代码）。

**所以：每次得到能工作的 .ko，务必立刻备份并记录 `md5sum`。**

当前基线（已验证，2026-11-27 21:45 最后一次确认）：
```
文件： fw/device/8821cu_v2.ko
大小： 4445008 字节
MD5 ： 4ACE910159C4C2BC4B2FE64719AD5C9E
设备： wlan0 + p2p0 均在，initstate=live
```

---

## 超超负一、2026-11-27 19:41-19:52（wlan0 成功创建，历史记录）

### S.1 一句话

**`wlan0` 和 `p2p0` 两个网络接口已经成功创建，驱动 `initstate=live`，`insmod` 返回 0。**
这意味着困扰本项目的核心障碍（内核拒绝动态注册无线网卡）**已经彻底解决**。

### S.2 成功现场（实测输出）

```
# sh load.sh
CFG_RC=0
cfg80211              237568  0
INS_RC=0                       <-- 关键！以前这里是 oops / 卡死

# ip -o link
7: wlan0: <BROADCAST,MULTICAST> mtu 1500 qdisc noop state DOWN ...
   link/ether 90:de:80:9f:59:e4
8: p2p0:  <BROADCAST,MULTICAST> mtu 1500 qdisc noop state DOWN ...
   link/ether 92:de:80:9f:59:e4

# ls /sys/class/ieee80211/
phy0
phy1

# cat /sys/module/8821cu/initstate
live                           <-- 不是 coming，init 正常返回

# ifconfig wlan0
wlan0  Link encap:Ethernet  HWaddr 90:DE:80:9F:59:E4  Driver rtl8821cu
       UP BROADCAST MULTICAST  MTU:1500  Metric:1
```

**`Driver rtl8821cu` 说明内核已正确识别这是 Realtek 8821CU 无线网卡。**

### S.3 关键操作顺序（必须严格按此顺序）

```sh
# 1. 先关 panic_on_oops（否则任何小错都会重启）
echo 0 > /proc/sys/kernel/panic_on_oops
echo 20 > /proc/sys/kernel/panic

# 2. 必须先加载 cfg80211
insmod /vendor/lib/modules/cfg80211.ko

# 3. 再加载驱动（用修复过的 8821cu_wext.ko）
insmod /data/local/tmp/8821cu_wext.ko ifname=wlan0 if2name=p2p0

# 4. 拉起接口
ip link set wlan0 up
```

### S.4 剩余问题（下一步）

| 问题 | 现象 | 状态 |
|---|---|---|
| `iw dev wlan0 scan` | `scan aborted!` | 待解决 |
| `rtw_cmd_thread+0x340` oops | 扫描时触发一次 NULL deref（非致命，系统存活） | 待解决 |
| 接口无 carrier | `operstate=down`, `carrier=0` | 与上面同源 |

**`rtw_cmd_thread+0x340` 分析**（已反汇编定位）：
```
00000f5c:  ldr  x0, [x20, #0x10]    ; x20 = pcmd->padapter? 或 pcmdpriv
00000f60:  ldr  x8, [x0, #0x8]      ; <== NULL+8 崩溃，x0 = 0
```
对应源码 `rtw_cmd.c` 的 `post_process:` 段（`pcmd->padapter` 为空）。

### S.5 修复前后对照（可写进最终报告）

| 指标 | 之前（多个会话） | 现在 |
|---|---|---|
| `insmod` 返回 | 卡死/整机重启 | ✅ **0（成功）** |
| `wlan0` | 从未出现 | ✅ **已创建** |
| `phy0` | 不存在 | ✅ **已注册** |
| `initstate` | 卡在 coming | ✅ **live** |
| 系统稳定性 | 每次实验必断电 | ✅ **持续在线，uptime 正常增长** |

### S.6 根因回顾（一句话）

> 编译内核树缺 `CONFIG_WIRELESS_EXT=y` → `struct net_device` 少 16 字节 →
> 驱动读 `ndev->dev_addr` 读到 NULL → `_rtw_memcpy` 空指针 oops。
> 补上配置（`.config` + `autoconf.h` + `auto.conf` 三处）并重编驱动后**彻底解决**。

---

## 超负一、2026-11-27 19:00-19:40 会话（找到 WEXT 根因，历史记录）

### R.1 根因：`CONFIG_WIRELESS_EXT` 缺失导致 `struct net_device` 偏移错位 16 字节

这条是本项目两年来（跨多个会话）一直没找到的真因。

**证据链**：

1. `panic_on_oops=0` 后 `insmod` 不再重启，抓到完整 oops：
   ```
   Unable to handle kernel NULL pointer dereference at virtual address 00000000
   PC is at __memcpy+0x2c
   LR is at _rtw_memcpy+0x10 [8821cu]
   x1 : ffffff800b05b824   x0 : 0000000000000000     <-- 目的地址是 NULL
   Call trace:
     __memcpy
     rtw_os_ndev_register+0xec/0x1d4 [8821cu]
     rtw_os_ndevs_register+0x110/0x1ac [8821cu]
     rtw_os_ndevs_init+0x50/0x88 [8821cu]
     rtw_drv_init+0x70c/0x7dc [8821cu]
   ```
2. 崩溃指令是 `_rtw_memcpy(ndev->dev_addr, adapter_mac_addr(adapter), ETH_ALEN)`
   （`os_intfs.c:1656`）—— 即 **`ndev->dev_addr` 读出来是 NULL**。
3. 对比设备 `config.gz` 与本机内核树 `.config`：
   ```
   设备:  CONFIG_WIRELESS_EXT=y
   编译树: （缺失！）
   ```
4. 内核源码 `include/linux/netdevice.h:1703`：
   ```c
   #ifdef CONFIG_WIRELESS_EXT
       const struct iw_handler_def *wireless_handlers;   // 8 bytes
       struct iw_public_data    *wireless_data;          // 8 bytes
   #endif
       const struct net_device_ops *netdev_ops;
   ```
   → **少这两个指针，后面所有字段全部前移 16 字节**。
5. 实测修正前后：
   ```
   修复前 sizeof(struct net_device) = 2288   （错）
   修复后 sizeof(struct net_device) = 2304   （与旧会话探针实测的设备真值一致）
   修复后 dev_addr offset = 800
   ```

> **为什么之前所有会话都没发现**：`sizeof_net_device` 探针**当时是在同一棵错误的编译树里编的**，
> 所以打印出 2304 也是错的（那是当时树上碰巧的值），两边都错就被当成「一致」。
> 这次是用设备 `config.gz` 逐项 diff 才查出来。

**铁证（反汇编对比，`tools/offcmp.py`）**：
```
旧驱动（错）:  ldr x0, [x20, #0x310]   <- dev_addr 偏移 784
新驱动（对）:  ldr x0, [x20, #0x320]   <- dev_addr 偏移 800
差值 = 0x10 = 16 字节 = 少掉的 wireless_handlers + wireless_data 两个指针
```
这条 `ldr` 正是 oops 里 `_rtw_memcpy(ndev->dev_addr, ...)` 的源地址加载 —— **0x310 位置读出来是 0（NULL），0x320 才对**。

### R.2 修复步骤（已执行）

```bash
# 1. 补 .config
CONFIG_WIRELESS_EXT=y
CONFIG_WEXT_PRIV=y
CONFIG_WEXT_SPY=y

# 2. 同步注入（关键！只改 .config 不够）
include/generated/autoconf.h : += #define CONFIG_WIRELESS_EXT 1 / WEXT_PRIV / WEXT_SPY
include/config/auto.conf   : += CONFIG_WIRELESS_EXT=y / WEXT_PRIV / WEXT_SPY

# 3. 重编驱动
make ARCH=arm64 ... KSRC=$K KVER=4.9.169+ modules
```

工具：`tools/cfgdiff.py`（对比设备 config.gz 与编译树）、`tools/fixcfg.py`、`tools/injectcfg.py`

### R.3 修复后实测结果（**不再崩溃**）

| 项 | 修复前 | 修复后 |
|---|---|---|
| `insmod` 结果 | oops / 整机重启 | **不再 oops，进程持续运行** |
| `/sys/class/ieee80211/phy0` | 不存在 | ✅ **已创建** |
| `wiphy_register()` | 崩在之前 | ✅ **成功返回** |
| `/sys/class/net/wlan0` | 无 | ⚠️ **仍未创建** |
| `cat /sys/module/8821cu/initstate` | - | `coming`（仍未完成） |

剩余问题：`rtw_os_ndev_register()` 之后模块 init 停住，
`loadavg` 一度到 47（有自旋/重试），但 **PHY 已注册、无 oops、系统不重启**。

### R.4 当前设备状态

- 设备**存活在线**（IP `192.168.137.21`），uptime 正常增长
- `8821cu` 模块已加载但 `initstate=coming`（init 未返回）
- `phy0` 已注册，`wlan0` 未出现
- **不需要断电重启**

### R.5 下一步

- [ ] 在 `rtw_os_ndev_register` 之后加标记，定位 `register_netdev()` 卡在哪
- [ ] 重点怀疑 `rtw_os_ndevs_register` 里的 `for (i=0; i<dvobj->iface_nums; i++)` 循环
- [ ] 若 `register_netdev` 真的卡，用 `panic_on_oops=0` + `/proc/PID/stack` 抓现场
- [ ] 成功后再走 `wifi_list.conf` / `wifi_load_driver.sh` 那条路

### R.6 新增产物

| 路径 | 说明 |
|---|---|
| `fw/device/8821cu_wext.ko` | **WEXT 修复后的驱动**（4.4MB，43 处 RTWDBG 标记） |
| `tools/cfgdiff.py` | 设备 config 与编译树 diff |
| `tools/fixcfg.py` | 补 .config |
| `tools/injectcfg.py` | 注入 autoconf.h / auto.conf |
| `A-deep-tool/offprobe/sz/` | `sizeof(struct net_device)` 探针 |

---

## 负一、2026-11-27 06:07-06:35 会话记录（历史）

### C.1 已确认成功的实验（设备存活）

| # | 实验 | 结果 |
|---|---|---|
| F1 | `insmod /vendor/lib/modules/cfg80211.ko`（**原厂那个 347KB**） | ✅ **完全正常，设备存活，lsmod 可见** |
| F2 | cfg80211 加载后再 `ip tuntap add` | ✅ 仍正常，说明 cfg80211 不影响 netdev 注册 |
| F3 | `insmod 8821cu_fix.ko`（旧版无标记驱动） | ⚠️ 跑到 EFUSE/HALMAC 完成后卡死重启 |

> **F1 是重大结论**：之前怀疑「原厂 cfg80211 与 MStar 内核不兼容」——**已被推翻**。
> 原厂 cfg80211 在本机上加载、注册 netdev 都正常。所以问题**只在 8821cu 驱动本身**。

### C.2 卡死位置逐步收窄（每次都不一样，说明有多个触发点）

dmesg 抓到的最后一行（每次实验都不同）：

| 次 | 驱动版本 | 最后 dmesg 行 |
|---|---|---|
| 1 | `8821cu_fix.ko` | `RTW: usb mode switch disabled to avoid EHCI deadlock` |
| 2 | `8821cu_fix.ko` | 同上（HALMAC efuse dump 之后） |
| 3 | `8821cu_dbg.ko`（第一版） | HALMAC `[ERR]Dump efuse in suspend` ×7 |

**关键**：`[ERR]Dump efuse in suspend` 只是 `halmac_efuse_88xx.c:124` 的**普通错误日志**
（`mac_pwr == HALMAC_MAC_POWER_OFF` 时的正常早期状态），**不是崩溃点**。
真实卡死点在这之后、`rtw_os_ndevs_init()` 之前或之中。

### C.3 已定位的驱动初始化顺序（源码）

`rtw_dev_probe()` → `usb_intf.c:1455`

```
process_spec_devid()
usb_dvobj_init()
rtw_usb_primary_adapter_init():            <-- 里面做 HALMAC/EFUSE 初始化
    rtw_zvmalloc(_adapter)
    loadparam()
    rtw_init_io_priv()
    rtw_set_hal_ops()
    rtw_hal_read_chip_version()
    rtw_hal_chip_configure()
    rtw_btcoex_Initialize()
    rtw_hal_read_chip_info()               <-- EFUSE 在这里读
    rtw_init_drv_sw()                      <-- 下一次要重点测这里
[CONFIG_CONCURRENT_MODE] rtw_drv_add_vir_if()
rtw_os_ndevs_init(dvobj):                 <-- netdev + wiphy 注册
    rtw_os_ndevs_alloc()
        rtw_os_ndev_alloc()
            rtw_init_netdev()  (alloc_etherdev)
            rtw_cfg80211_ndev_res_alloc()
                rtw_wiphy_alloc() → wiphy_new() → rtw_cfg80211_preinit_wiphy()
                rtw_wdev_alloc()
    rtw_os_ndevs_register()
        rtw_os_ndev_register()
            rtw_cfg80211_ndev_res_register() → rtw_wiphy_register() → wiphy_register()
            register_netdev()
```

### C.4 已加入的调试标记（`8821cu_dbg.ko`，已编译好但未验证）

共 25 处 `pr_emerg("RTWDBG: ...")`，覆盖：

- `usb_intf.c`: primary_adapter_init 各步、`read_chip_info`、`init_drv_sw`、`os_ndevs_init` 前后
- `os_intfs.c`: `rtw_os_ndev_alloc` / `rtw_os_ndev_register` / `rtw_os_ndevs_init` 各步
- `ioctl_cfg80211.c`: `rtw_wiphy_alloc` / `wiphy_new` / `wdev_alloc` / `rtw_wiphy_register` / `wiphy_register`

**下一次设备恢复后，直接 `insmod /data/local/tmp/8821cu_dbg.ko` 就能看到精确卡在哪一行。**

### C.5 有用的保护措施（已验证有效）

```sh
# 让 panic 后 10~20 秒自动重启（否则要人工断电）
echo 20 > /proc/sys/kernel/panic
# 注意：重启后该值会恢复为 0，每次开机都要重设
```

实测：设了 `panic=20` 后，`insmod 8821cu_fix.ko` 卡死能自动重启并重新连上 ADB。

### C.6 当前阻塞

- 06:28 之后设备再次离线，多轮全网段扫描无应答
- 网卡侧 `Connected / 100 Mbps`，但 rx delta = 0（盒子不发包）
- **需要再次人工断电重启**

### C.7 编译产物

| 路径 | 说明 |
|---|---|
| `fw/device/8821cu_dbg.ko` | **带 25 处 RTWDBG 标记的调试版**（4.4MB，已 strip） |
| `fw/device/8821cu_fix.ko` | 旧版（无标记，已验证会卡死） |
| `fw/work/dmesg_dbg.log` | 本轮抓到的完整 dmesg（含 HALMAC 全量日志） |

---

## 零、会话记录 2026-11-27 02:00-02:55（历史，部分结论已被后续推翻）

### 10.1 一句话结论

**原来的「卡死点」判断有一半是错的。** 死锁不在 `register_netdevice()` 的通用路径里。
本轮拿到两个硬证据：

1. **`ip tuntap add testtun0` 在这台盒子上一次成功**（add/up/addr/del 全 OK，IPv6 还打印了 `ADDRCONF(NETDEV_UP)`）
   —— `tun` 驱动走的就是 `register_netdevice()`，**证明动态注册 netdev 完全正常**。
2. 之前 `stage_probe.c` 的 `which=4` 调用的是 `call_netdevice_notifiers(1, ndev)`，
   而 **`NETDEV_REGISTER` 的值是 `0x0005`，不是 1**。传 1 是 `NETDEV_UP`，
   且 ndev 从未注册过 —— 卡死是**探针自己制造的伪阳性**。

### 10.2 静态反汇编（设备真实内核，不会死机）

用 `fw/device/boot.img`（设备实际在跑的内核）解出 `.text`，而不是救砖包那份。

| 项 | 值 |
|---|---|
| `.text` 虚拟基址 | `0xffffff8008081000` |
| `register_netdevice` | `0xffffff80087a1364` |
| 其中 `NETDEV_REGISTER(5)` 通知点 | `0xffffff80087a1714` |
| 其中 `NETDEV_POST_INIT(0x10)` | `0xffffff80087a154c` |
| `call_netdevice_notifiers_info` | `0xffffff80087977b0` |
| `netdev_chain` 数据地址 | `0xffffff8009000308` |
| `NETDEV_REGISTER` 枚举值 | **5** |

### 10.3 设备侧新确认的事实

| 项 | 结果 |
|---|---|
| `/data` 是 ext4 真实分区（4.3G） | 可持久化日志 |
| `panic_on_oops=1` / `panic_timeout=0` | 崩溃立即重启 |
| `watchdog` / `CONFIG_KPROBES` / `FTRACE` / `PSTORE` / `MAGIC_SYSRQ` / `NETCONSOLE` | **全部不可用** |
| `save_stack_trace_tsk` | 存在但**未导出**，需 `kallsyms_lookup_name` |
| `CONFIG_TUN=y`、`/dev/tun` 存在 | **动态 netdev 可用** |

### 10.4 本轮实验

| # | 实验 | 结果 |
|---|---|---|
| E1 | 反汇编设备真实内核 `register_netdevice` | 成功 |
| E2 | 反汇编 `register_netdevice_notifier` 算出 `netdev_chain` | 成功 |
| E3 | 核对 `NETDEV_REGISTER=5`、`ip6_route_dev_notify` prio=-10 | 成功 |
| E4 | `ip tuntap add` 动态建 netdev | **成功（关键反证）** |
| E5 | 编 `kp.ko`（文件日志+tap notifier+看门狗+panic 自动重启） | 编译通过、可 insmod |
| E6 | `insmod kp.ko mode=2` | 设备当场重启 |

### 10.5 当前设备状态（阻塞）

- 02:31 `insmod kp.ko mode=2` 后设备重启，02:35 重新连上（IP 变 `192.168.137.174`）
- 02:40 `insmod kp.ko mode=0`（仅写日志）后再次离线
- 之后 20 分钟 5 轮全网段扫描（`.2-.254`）**全无应答**
- 网卡侧仍有 `Connected / 100 Mbps`，但 rx/tx 增量均为 0
- **判定：盒子卡在启动/内核早期，需人工断电重启**

> 重启后第一件事：`rm -f /data/local/tmp/kp.ko /data/local/tmp/kp.log`

### 10.6 修正后的技术路线（本轮最有价值产出）

既然 `ip tuntap add` 证明动态 netdev 没问题，8821cu 卡死只剩两种可能：

1. **`cfg80211.ko` 加载本身**就崩（设备原厂那个 347KB 的，从未单独测过）
2. **`wiphy_register()`** 里 `cfg80211_netdev_notifier` 与 MStar 内核不兼容

下一步（按性价比）：

- [ ] 先单独 `insmod /vendor/lib/modules/cfg80211.ko`，不加载 8821cu —— 一刀切开问题域
- [ ] 若 cfg80211 能活，再 `insmod 8821cu.ko` 但不 `ip link set up`
- [ ] 若都活，才走 `wifi_load_driver.sh` 流程

> **不要再做**：❌ 用 `call_netdevice_notifiers(1, dev)` 做探针（那是 NETDEV_UP，伪阳性）
> ❌ 在没删 `/data/local/tmp/*.ko` 时重启盒子

### 10.7 工具与产物

| 路径 | 说明 |
|---|---|
| `tools/kdisasm.py` | 反汇编器：`python tools/kdisasm.py dev <起址> <止址>`，自动标注 kallsyms |
| `tools/mk_pe.py` | 把 `.text` 包成合法 PE 供 llvm-objdump |
| `tools/extract_kernels.py` | 从两个 boot.img 解出内核 |
| `fw/work/dev.pe.bin` | **设备真实内核**（可反汇编） |
| `A-deep-tool/offprobe/kp/` | 本轮探针 kp.c / kp.ko |

## 一、硬件与设备事实（已实测确认）

| 项目 | 值 |
|---|---|
| 盒子 | 中兴 **B862AV3.2-M_IPTV_ZNYY_HUNAN**（湖南移动 IPTV） |
| 芯片 | 晨星 MStar **MSO9385**（platform `c2p`，board `MSO9385-AMZ-M01-DH9`） |
| 系统 | Android 9 / SDK 28 / **userdebug** |
| 内核 | **4.9.169+** `SMP PREEMPT mod_unload modversions aarch64`，`#1 SMP PREEMPT Fri May 5 11:31:10 CST 2023` |
| 内核构建工具链 | gcc 4.9.2 (crosstool-NG **MStar-1.13.1-4.9-2015.04**) |
| 用户态 | 仅 32 位（`ro.product.cpu.abilist=armeabi-v7a`） |
| root | 自带 `/system/xbin/su` |
| ADB | 5555 端口预置，`adb connect <IP>:5555` 可直连（root 权限） |
| SELinux | **Disabled** |
| `/vendor` | ext4，可 `mount -o rw,remount /vendor` |
| **WiFi 接收器** | **`0bda:c811` = RTL8811CU / RTL8821CU**（Realtek 802.11ac 双频 USB） |
| IPv6 | 默认开启，`disable_ipv6` 可写 |

### 关键内核配置（来自设备 `/proc/config.gz`，5029 行）

```
CONFIG_MODVERSIONS=y
# CONFIG_MODULE_SIG is not set
# CONFIG_MODULE_FORCE_LOAD is not set
CONFIG_MODULE_UNLOAD=y
CONFIG_CFG80211=m
# CONFIG_MAC80211 is not set
CONFIG_WIRELESS_EXT=y
CONFIG_USB_NET_DRIVERS=y
# CONFIG_KPROBES is not set          <-- 不能动态打补丁
# CONFIG_FTRACE is not set           <-- 不能跟踪
CONFIG_KALLSYMS=y
# CONFIG_KALLSYMS_ALL is not set     <-- 数据符号不在 kallsyms 里
```

### 设备网络行为（重要）

启动后 `ip -o link` 恒为：`lo / eth0 / ip_vti0 / ip6_vti0 / sit0 / ip6tnl0`
**全部是启动时静态创建，运行时从未有任何动态 netdev**。

---

## 二、已完成的事项

### 2.1 固件逆向（全部完成）

- [x] 解包 `中兴B862AV3.2M_晨星MSO9385处理器_..._刷机固件包及教程.zip`
  - 内含 sparse 格式 `system.PARTITION`(958 MB) / `vendor.PARTITION`(94 MB)
  - 自写 ext4 解析器完整读出（Windows 上无原生 ext4 支持）
- [x] 从 `中兴B862AV3.2M／B862AV3.1-M2 晨星mso9385_安卓9_原厂备份救砖包.zip` 提取 `boot.img`
  - boot.img 格式：Android boot header v0，`page_size=2048`，kernel 为 **uImage** 容器
  - uImage：`magic 0x27051956`，`load=0x20280000`，`ep=0x20280000`，`arch=2(ARM64)`，`comp=0(none)`
  - 解出 **PE32+ / 2 sections** 的内核本体（`.text` VSize=0xfaa000）
  - 虚拟基址：`0xffffff8008080000`（= uImage load - TEXT_OFF 0x1000 + 0x80000，实测算得）
  - 产物：`fw/orig/boot.img`、`fw/orig/kernel_body.bin`、`fw/orig/dtb.bin`
- [x] 从设备拉取 `/proc/config.gz`（完整内核配置）
- [x] 从设备拉取 `/vendor/lib/modules/cfg80211.ko`
- [x] 从设备导出完整 `/proc/kallsyms`（54000+ 符号，`echo 0 > /proc/sys/kernel/kptr_restrict` 后可读）

### 2.2 固件内容分析（全部完成）

- [x] 确认 `/vendor/lib/modules` 现有 24 个 ko **全部不含 USB WiFi 驱动**
- [x] 确认 `88x2cs.ko` 是 **SDIO 版**（实测：无 usb 别名、无 usb 符号，USB 版 8822CU 用不了）
- [x] 确认 `wifi_load_driver.sh` 里的 insmod 分支**全在**（RTL8188ETV/8192EU/8812AUS/8723BU/MT7601STA/8822BS/8822CS...）
- [x] 确认 `/vendor/etc/wifi/wifi_list.conf` 的 VID:PID 表存在，但**没有 `0bda:c811`**
- [x] 确认 `wifi_boot` / `startSupplicant.sh` / `startWifiHal.sh` / `wifi_bt_prop_set` 全在
- [x] 确认 HAL 存在：`android.hardware.wifi@1.0-service-realtek` / `-mediatek`、`wpa_supplicant_rtl` / `_mtk`
- [x] 确认 `/vendor/etc/permissions/mtv_core_hardware.xml` 已声明 `android.hardware.wifi`
- [x] 确认 `/vendor/firmware/rtl8821c_fw` **已存在**（Realtek 8821C 固件，不用另找）

### 2.3 交叉编译环境搭建（全部完成）

全部位于 `E:\program\deepseek\A-deep-tool\`：

| 目录 | 内容 | 大小 |
|---|---|---|
| `ndk/` | Android NDK r27c（`aarch64-linux-android21-clang` / `ld.lld` / `llvm-strip` / `llvm-objdump`） | 3.7 GB |
| `msys2/` | 便携版 MSYS2（bash / make 4.4.1 / gcc 16 / cmp / diffutils） | 813 MB |
| `kernel/` | linux-4.9.169 源码（已配 `.config`、已生成 `scripts/`、`include/generated/`、`modpost`） | 732 MB |
| `drv/` | 8821cu 驱动源码（`v541/RTL8821CU_driver_v5.4.1-master` 和 `8821cu-20210916-main`） | 121 MB |
| `offprobe/` | **自制探针模块源码与产物**（见下） | 1 MB |
| `extract-symvers-ng/` | 符号提取工具（最终未用上） | 0 MB |

### 2.4 驱动编译（成功）

- [x] 编译出 `8821cu.ko`（Realtek v5.4.1，去调试符号后 **4.2 MB**）
  - 产物：`fw/device/8821cu_fix.ko`
  - `vermagic=4.9.169+ SMP preempt mod_unload modversions aarch64` ✅
  - ELF64 / AArch64 / REL ✅
  - `__versions` 0 条（走内核 `no symbol version` 放行分支）✅
  - alias 表含 `usb:v0BDApC811`（正是目标网卡 ID）✅
  - 已打补丁：禁用 `usb_reprobe_switch_usb_mode()`（避免 USB 重新枚举）
- [x] 编译出配套 `cfg80211.ko`（上游源码，`fw/device/cfg80211_own.ko`，448 KB）
  - **注意：这个加载会让设备崩，仅作对照用**

### 2.5 编译期三大难题（全部攻克）

| 难题 | 原因 | 解决方案 | 验证 |
|---|---|---|---|
| vermagic 不匹配 | 内核是 `4.9.169+`，需带 `+` | 内核实 `Makefile` 设 `EXTRAVERSION = +` | ✅ 完全匹配 |
| CONFIG_MODVERSIONS CRC 校验 | 内核要求符号 CRC 一致 | 把 `Module.symvers` 留空 → 模块 `__versions` 为 0 条 → 内核 `check_version()` 走 `no symbol version` **警告后放行** | ✅ 用设备原版 `cfg80211.ko` 清空 `__versions` 实测通过 |
| `stpcpy` 未导出 | clang 把 `strcpy+strlen` 优化成 `stpcpy` | 驱动 Makefile 加 `-fno-builtin` | ✅ 未定义符号里已无 `stpcpy` |

### 2.6 卡死问题定位（有重大进展，但未解决）

**方法**：自制「探针模块」`E:\program\deepseek\A-deep-tool\offprobe\`
- 用 `module_param(stage/which/mode)` 控制执行到哪一步
- 一次编译，多次 `insmod stage=N` 即可精确定位
- init 返回 `-EINVAL`（加载失败）→ 跑完即退出，不留垃圾
- 日志写 `/data/local/tmp/step.log`（掉电保留），或用 `pr_emerg` 写 dmesg

**探针文件**：
```
offprobe/offprobe.c            -- 主探针（分 stage）
offprobe/blocker/netnsFix.c    -- 通知链拦截器
offprobe/regtest/regtest.c     -- 摘除回调 + 注册网卡测试
```

### 2.7 已排除的嫌疑（全部有实测证据）

| # | 嫌疑 | 验证方式 | 结论 |
|---|---|---|---|
| A | 编译环境不对 | 编 `hello.ko` 加载 | ✅ 正常，打印 `HELLO-TEST` |
| B | vermagic 不匹配 | `insmod` 报错信息 | ✅ 完全匹配 |
| C | CONFIG_MODVERSIONS CRC | 清空 `__versions` 后加载 | ✅ 内核打警告后放行 |
| D | `struct wiphy` 大小不同 | 反汇编两版 `wiphy_new_nm` | ✅ 都是 `+0x700` = 1792 |
| E | `wiphy_new`/`wiphy_register` 会崩 | 探针 stage=3 | ✅ 完整跑通（`ret=-22` 是 ops 为空）|
| F | `alloc_etherdev_mqs` 会崩 | 探针 stage=1 | ✅ 完整跑通 |
| G | MStar 改了 `struct net_device` | 探针打印 `sizeof_net_device=2304`、`priv_delta=2304` | ✅ **完全一致，无越界** |
| H | netdev notifier 链损坏 | 注册/注销 notifier | ✅ `ret=0` 正常 |
| I | 8821cu 驱动代码有问题 | 15 行探针模块 | ✅ **探针也会卡死** |
| J | `dev_get_valid_name` 卡死 | 单独调用 | ✅ 正常（`wlan%d`→`wlan0`）|
| K | `netdev_state_change`（NETDEV_CHANGE）| 单独调用 | ✅ 正常 |
| L | `netif_carrier_on/off` | 单独调用 | ✅ 正常 |
| M | `netdev_register_kobject`（sysfs）| 单独调用 | ✅ `ret=0` 正常 |
| N | `dev_init_scheduler` | 单独调用 | ✅ 正常 |
| O | `rtmsg_ifinfo`（netlink 广播）| 单独调用 | ✅ 正常 |
| P | `dev_set_name` / `device_add` | 单独调用 | ✅ 正常 |
| Q | IPv6 导致 | 关闭全部 IPv6 后重测 | ✅ **仍然卡死，不是 IPv6** |
| R | `dst_dev_event` 回调 | 直接调用 + NETDEV_REGISTER | ✅ `ret=0` 正常 |

### 2.8 卡死点精确定位结果

**已锁定：`register_netdevice()` 内部的 `call_netdevice_notifiers(NETDEV_REGISTER)`**

分段探针实测（`offprobe.ko` 的 `which` 参数）：

| which | 执行到 | dmesg 输出 | 设备 |
|---|---|---|---|
| 1 | `alloc_etherdev_mqs` | `P-1 alloc=...` `P-END` | ✅ 存活 |
| 2 | + `strcpy(name,"wlan%d")` | `P-2 name=wlan%d` | ✅ 存活 |
| 3 | + `dev_get_valid_name()` | `P-4 ret=0 name=wlan0` | ✅ 存活 |
| **4** | **+ `call_netdevice_notifiers(NETDEV_REGISTER)`** | **无任何输出** | ❌ **死机** |

> `which=4` 时连 `P-5 cnf=0x...` 这行 `pr_emerg` 都没打印，说明卡在函数**内部**。

### 2.9 netdev 通知链的实况（探针读出）

```
CH2 [0] cb=0xffffff80087a8c54 prio=-10   ->  dst_dev_event
CH2 [1] cb=0xffffff80088a0cc8 prio=-10   ->  ip6_route_dev_notify
CH2 total_after=2
```

**全文只有两个标准 Linux 内核回调，没有任何 MStar 私有插件。**

### 2.10 两个失败的绕过尝试

**尝试 A：高优先级拦截器**
```c
static int blocker_cb(struct notifier_block *nb, unsigned long ev, void *p)
{
    if (ev == NETDEV_REGISTER || ev == NETDEV_UNREGISTER)
        return NOTIFY_STOP;   /* 0x8001，中断整条链 */
    return NOTIFY_DONE;
}
static struct notifier_block blocker = { .notifier_call = blocker_cb, .priority = 100 };
```
- 单独测 `call_netdevice_notifiers`：✅ **成功**（返回 `32769` = `0x8001`，设备存活）
- 配合真正的 `register_netdev`：❌ **仍卡死**
- 事后分析：`NOTIFY_STOP` 会被 `notifier_to_errno()` 转成负错误码，触发 `register_netdevice` 的**回滚路径**，可能卡在回滚而非原路径

**尝试 B：直接从通知链摘掉 `ip6_route_dev_notify`**
```c
register_netdevice_notifier(&marker);          /* 自己当锚点 */
遍历 marker.next，找 notifier_call == ip6_route_dev_notify
unregister_netdevice_notifier(victim);         /* 摘掉它 */
register_netdev(ndev);                         /* 再注册 */
```
- 结果：❌ **仍卡死**

**尝试 C：拦截所有事件（不限类型）**
```c
static int blocker_cb(...) { return NOTIFY_STOP; }   /* 所有事件都拦 */
```
- 结果：❌ **仍卡死**

---

## 三、关键决策

| # | 决策 | 理由 |
|---|---|---|
| D1 | **不刷机改固件，只在运行时 insmod 测试** | 避免变砖；原厂救砖包虽在手，但风险不值得 |
| D2 | **从原厂备份包提取 boot.img 拿内核，而非从设备 dd** | 备份包更完整，且不用动设备分区 |
| D3 | **用「空 Module.symvers」绕过 CRC，而非逆推 symvers** | 实测发现内核 `check_version()` 对缺失符号只警告放行，成本最低 |
| D4 | **用 NDK r27c 的 clang，而非 GCC 交叉工具链** | 与内核 4.9 兼容；`-fno-builtin` 可解 `stpcpy` |
| D5 | **用 MSYS2 便携版而非 WSL** | 本机 WSL 未安装且虚拟化固件未开；MSYS2 解压即用 |
| D6 | **用「探针模块」二分，而非改驱动插 return** | 一次编译多次 insmod，可测到内核代码层级；改驱动每次重编 4 分钟 |
| D7 | **探针日志写 `/data/local/tmp/step.log` 而非只靠 dmesg** | 掉电保留，设备重启后仍可读 |
| D8 | **放弃「ABI 不匹配」假设** | 反汇编证据（wiphy 大小、net_device 大小、dev.parent 偏移全一致）推翻了它 |
| D9 | **建议用户改用有线/网桥方案**（若只想联网） | 投入产出比，每次实验死机+2分钟重启 |

### 中途修正过的错误判断（避免新对话走弯路）

| 曾认为 | 后来证实 |
|---|---|
| 「厂商 cfg80211 是 MStar 改造版，ABI 不匹配」 | ❌ 错。`struct wiphy` 大小两版都是 1792，`dev.parent` 偏移都是 0x120 |
| 「MStar 私有符号 `lx_mem*` 导致不兼容」 | ❌ 错。`LX_MEM_setup` 等是内核函数，厂商 ko 能正常加载说明符号解析没问题 |
| 「`struct cfg80211_ops` 大小不一致（760 vs 784）」 | ⚠️ 部分错。760 是驱动编译时的实际值（98 个成员 - 2 个 TESTMODE），不是 ABI 问题 |
| 「IPv6 栈有问题」 | ❌ 错。关闭全部 IPv6 后仍卡死 |
| 「MStar 在 notifier 链上挂了插件」 | ❌ 错。链路只有 `dst_dev_event` 和 `ip6_route_dev_notify` 两个标准回调 |

---

## 四、未完成的待办

### 4.1 最高优先级：找出 register_netdevice() 里剩下的卡死点

register_netdevice() 在 4.9 的完整调用序列（已从 net/core/dev.c 源码提取）：

```
BUG_ON / ASSERT_RTNL / might_sleep
spin_lock_init
netdev_set_addr_lockdep_class
dev_get_valid_name                        [已验证安全]
call_netdevice_notifiers(NETDEV_REGISTER) [已用拦截器绕过，但组合后仍卡]
netdev_register_kobject                   [单独验证安全]
__netdev_update_features                  <-- 未单独验证
set_bit
linkwatch_init_dev                        <-- 未单独验证
dev_init_scheduler                        [已验证安全]
dev_hold
list_netdevice                            <-- 未导出，无法单独调
add_device_randomness                     <-- 未单独验证
memcpy
call_netdevice_notifiers(NETDEV_REGISTERED)  <-- 第二次通知链，未测
rtmsg_ifinfo(RTM_NEWLINK)                 [已验证安全]
```

下一步可做（按性价比排序）：

1. 静态反汇编（推荐，不会死机）
   - register_netdevice 地址：0xffffff80087a1364
   - 在 kernel_body.bin 中的偏移：0x721364（= addr - 0xffffff8008080000）
   - 函数大小：0x520 字节（1312）
   - 已用 Python 解出 10 个 BL 调用点，但符号名解析有误（最近符号算法不准）
   - 待改进：用 llvm-objdump -d 反汇编 export 出的二进制，或改进符号匹配

2. 继续动态二分（会死机，每次约 2 分钟重启）
   - 测 __netdev_update_features
   - 测 linkwatch_init_dev（未导出，需 kallsyms_lookup_name）
   - 测第二次 call_netdevice_notifiers(NETDEV_REGISTERED)，注意枚举值需确认

3. 验证回滚路径假设
   - NOTIFY_STOP 会触发 rollback_registered()，它内部可能也卡
   - 可写探针：直接调 rollback_registered（未导出，需 kallsyms）

### 4.2 若能解决卡死，后续步骤（已准备好）

- [ ] 把 0bda:c811 加进 /vendor/etc/wifi/wifi_list.conf
- [ ] 给 /vendor/bin/wifi_load_driver.sh 加 RTL8821CU 分支
- [ ] 给 /vendor/bin/startSupplicant.sh 加 RTL8821CU 分支（用 wpa_supplicant_rtl）
- [ ] 给 /vendor/bin/startWifiHal.sh 加 RTL8821CU 分支（用 wifi@1.0-service-realtek）
- [ ] 把 8821cu.ko 拷进 /vendor/lib/modules/（mount -o rw,remount /vendor，实测可写）
- [ ] 按顺序加载：firmware_class.ko -> cfg80211.ko -> 8821cu.ko

配置文件内容（直接可用）：

wifi_list.conf 追加：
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

wifi_load_driver.sh 追加（放在 esac 之前）：
```sh
RTL8821CU)
insmod /vendor/lib/modules/cfg80211.ko
insmod /vendor/lib/modules/8821cu.ko ifname=wlan0 if2name=p2p0
;;
```

### 4.3 备选方案（若 4.1 无解）

- [ ] WiFi 转网口小设备（30-50 元）：盒子当有线网口用，完全绕开动态 netdev
- [ ] 继续用电脑网络共享（当前方案，已验证可用）
- [ ] cdc_ether / rndis_host：理论上可编，但同样要走 register_netdev，预计会踩同一个坑（未验证）

---

## 五、新对话必读：环境速查

### 5.1 设备连接

```powershell
# adb 位置
$adb = "E:\program\WorkBuddyAI\koreader_read\_adb\platform-tools\adb.exe"

# 连接（IP 每次重启会变，先扫网段）
& $adb connect <IP>:5555
& $adb devices
& $adb -s <IP>:5555 shell "echo 0 > /proc/sys/kernel/kptr_restrict"
```

**设备 IP 每次重启都会变化**（DHCP），需要扫网段：
```powershell
Get-NetNeighbor -InterfaceAlias "以太网" -AddressFamily IPv4 | Where-Object { $_.IPAddress -like "192.168.137.*" }
```
网卡 MAC 固定为 `E0-41-02-32-E2-28`。

### 5.2 交叉编译命令（MSYS2 bash）

```bash
K=/e/program/deepseek/A-deep-tool/kernel/src/linux-4.9.169
TC=/e/program/deepseek/A-deep-tool/ndk/ndk-r27c/android-ndk-r27c/toolchains/llvm/prebuilt/windows-x86_64/bin

# 编译 8821cu 驱动
cd /e/program/deepseek/A-deep-tool/drv/v541/RTL8821CU_driver_v5.4.1-master/driver
make ARCH=arm64 \
  CC=$TC/aarch64-linux-android21-clang.cmd \
  LD=$TC/ld.lld.exe AR=$TC/llvm-ar.exe NM=$TC/llvm-nm.exe \
  OBJCOPY=$TC/llvm-objcopy.exe OBJDUMP=$TC/llvm-objdump.exe STRIP=$TC/llvm-strip.exe \
  KSRC=$K KVER=4.9.169+ modules

# 去调试符号（48MB -> 4.2MB）
$TC/llvm-strip.exe --strip-debug -o out.ko 8821cu.ko

# 编译探针模块（在 offprobe 目录）
cd /e/program/deepseek/A-deep-tool/offprobe
make -C $K M=$(pwd) ARCH=arm64 CC=$TC/aarch64-linux-android21-clang.cmd \
  LD=$TC/ld.lld.exe AR=$TC/llvm-ar.exe NM=$TC/llvm-nm.exe \
  OBJCOPY=$TC/llvm-objcopy.exe OBJDUMP=$TC/llvm-objdump.exe STRIP=$TC/llvm-strip.exe
```

MSYS2 bash 路径：`E:\program\deepseek\A-deep-tool\msys2\base\msys64\usr\bin\bash.exe`

### 5.3 内核源码树的状态

`E:\program\deepseek\A-deep-tool\kernel\src\linux-4.9.169` 已经：
- 用设备 `config.gz` 做 `.config`（已 `olddefconfig`）
- `Makefile` 的 `EXTRAVERSION = +` 已改
- `Makefile` 的 `-no-integrated-as` 已注释掉
- `scripts/basic/fixdep.c` 已打补丁（支持 CRLF + 空文件名）
- `scripts/mod/modpost.exe` 已编好
- `include/generated/utsrelease.h` = `"4.9.169+"`
- `Module.symvers` 为空（**故意留空，为绕过 CRC**）

**注意**：`make prepare` 会在 vdso 阶段失败（不影响外部模块编译），可以忽略。

### 5.4 现有产物清单

**工作区 `E:\program\deepseek\dianshihezi\`**：

| 路径 | 说明 |
|---|---|
| `Progress.md` | **本文件** |
| `output/WiFi适配方案.md` | 完整技术报告（早期版本，部分结论已被推翻，见第三节「中途修正」）|
| `output/ABI二分结果.md` | ABI 二分记录（已排除 ABI 问题）|
| `output/卡死点深入分析.md` | **最新的卡死点分析（最权威）** |
| `output/编译条件说明.md` | 自己编 8821cu.ko 需要什么条件 |
| `output/README-给用户的话.md` | 给用户的简明说明 |
| `fw/device/8821cu_fix.ko` | **编译好的驱动**（4.2 MB，vermagic 正确，含 c811 别名）|
| `fw/device/cfg80211.ko` | 设备原厂 cfg80211（ABI 基准，别删）|
| `fw/device/cfg80211_own.ko` | 上游源码编的 cfg80211（对照用，加载会崩）|
| `fw/device/config.gz` | 设备完整内核配置 |
| `fw/device/boot.img` | 设备原厂 boot 镜像 |
| `fw/device/kallsyms2.txt` | 设备完整符号表（54000+）|
| `fw/orig/boot.img` | 从救砖包提取的 boot |
| `fw/orig/kernel_body.bin` | **解出的内核本体**（14.4 MB，反汇编用）|
| `fw/orig/dtb.bin` | 设备树 |
| `fw/vendor/*.sh` / `*.conf` | 从 vendor 分区导出的 WiFi 相关脚本配置 |
| 两个 `*.zip` | 原始固件包（**别删，救砖用**）|

**工具 `E:\program\deepseek\A-deep-tool\`**：

| 路径 | 说明 |
|---|---|
| `ndk/ndk-r27c/android-ndk-r27c/` | NDK |
| `msys2/base/msys64/` | MSYS2 |
| `kernel/src/linux-4.9.169/` | 内核源码（已配置好）|
| `drv/v541/RTL8821CU_driver_v5.4.1-master/driver/` | 8821cu 驱动源码（**当前使用这个**，已打 -fno-builtin 和禁用 usb switch 补丁）|
| `drv/8821cu-20210916-main/` | 另一版驱动源码（社区维护，支持更新内核，4.9 不匹配）|
| `offprobe/offprobe.c` | 主探针（分 stage）|
| `offprobe/blocker/netnsFix.c` | 通知链拦截器 |
| `offprobe/regtest/regtest.c` | 摘除回调 + 注册网卡测试 |

---

## 六、已知的坑（新对话务必先看）

| 坑 | 说明 |
|---|---|
| **一 `insmod` 就卡死** | 正常现象。只有 `stage=1/3/6` 的探针和 `hello.ko` 是安全的 |
| 卡死后必须按电源键 | 不会自动恢复，watchdog 未触发 |
| 每次重启 IP 都会变 | 需重新扫网段 |
| `/vendor` 默认只读 | 需 `mount -o rw,remount /vendor`（实测可写）|
| `cfg80211_own.ko` 加载会崩 | 只作对照，**不要装** |
| 设备上残留的 `.ko` 重启后清空 | `/data/local/tmp` 是 tmpfs |
| `kptr_restrict` 默认 2 | 需 `echo 0 > /proc/sys/kernel/kptr_restrict` 才能读 kallsyms |
| `wifi_list.conf` 无 `0bda:c811` | 即使驱动能用，也要改表才能被 `wifi_boot` 自动识别 |
| `wifi_load_driver.sh` 开头 insmod `mtprealloc.ko`/`rtkm.ko` | 这两个文件**不存在**，会失败但不中断 |
| `dmesg` 重启后清空 | 关键日志要写 `/data/local/tmp/`（tmpfs，但重启前可读）|

---

## 七、如果新对话要快速上手

**第一句话可以说**：

> 继续之前的电视盒子 WiFi 适配。请先读 `E:\program\deepseek\dianshihezi\Progress.md`。
> 当前卡在 `register_netdevice()` 内部死锁，已排除 ABI/IPv6/结构体大小等问题。
> 下一步建议做静态反汇编（不会死机），内核本体在 `fw/orig/kernel_body.bin`。

**推荐的第一个动作**（不会死机）：

```python
# 反汇编 register_netdevice，找出所有 BL 调用
# 地址 0xffffff80087a1364, 文件偏移 0x721364, 大小 0x520
# 基址 0xffffff8008080000
```

**不要做的**：
- ❌ 直接 `insmod 8821cu_fix.ko`（必死机）
- ❌ 加载 `cfg80211_own.ko`（必死机）
- ❌ 用 `notifier` 拦截方案（已证明无效）

---

## 八、探针源码模板（已备份，可直接复用）

位置：`E:\program\deepseek\A-deep-tool\offprobe\templates\`

| 文件 | 用途 | 安全性 |
|---|---|---|
| `stage_probe.c` | 分阶段探针（`which=1..4`），定位卡死点 | which=1/2/3 安全，**which=4 会死机** |
| `chain_dump.c` | 枚举 netdev 通知链上的回调 | ✅ 安全 |
| `blocker.c` | 高优先级通知链拦截器 | ✅ 单独用安全，**配合 register 无效** |
| `sizeof_probe.c` | 打印结构体大小与偏移 | ✅ **完全安全** |

**编译模板的方法**（在 MSYS2 bash）：
```bash
K=/e/program/deepseek/A-deep-tool/kernel/src/linux-4.9.169
TC=/e/program/deepseek/A-deep-tool/ndk/ndk-r27c/android-ndk-r27c/toolchains/llvm/prebuilt/windows-x86_64/bin
mkdir -p /e/tmp/probe && cp /e/program/deepseek/A-deep-tool/offprobe/templates/sizeof_probe.c /e/tmp/probe/offprobe.c
echo 'obj-m := offprobe.o' > /e/tmp/probe/Makefile
cd /e/tmp/probe && make -C $K M=$(pwd) ARCH=arm64 \
  CC=$TC/aarch64-linux-android21-clang.cmd LD=$TC/ld.lld.exe \
  AR=$TC/llvm-ar.exe NM=$TC/llvm-nm.exe OBJCOPY=$TC/llvm-objcopy.exe \
  OBJDUMP=$TC/llvm-objdump.exe STRIP=$TC/llvm-strip.exe
```

---

## 九、重要提醒

### 设备安全

- 全程只做了 `insmod`（内存操作）+ `/data/local/tmp` 文件传输
- **没有向 system / vendor 分区写入任何东西**
- `/vendor/lib/modules` 仍是原样 24 个文件
- 之前的卡死都是运行时 oops 死锁，**重启即恢复，不会砖**
- 原厂救砖包仍在工作目录，出问题可救

### 如果设备变砖

工作目录下有两个包：
1. `中兴B862AV3.2M_晨星MSO9385处理器_2+8_安卓9.0_免拆机免打开ADB_刷机固件包及教程.zip`
2. `中兴B862AV3.2M／B862AV3.1-M2 晨星mso9385_安卓9_原厂备份救砖包.zip`

救砖方法（包内 `刷机说明.txt`）：
```
1. 把 update.zip 复制到 U 盘（FAT32）
2. U 盘插盒子，开机同时快速交替按「菜单」和「音量-」进英文 rec
3. 选第 4 项 -> 最后一项 -> update.zip -> 确定
```

### 最终结论（如果不再继续）

这台机器（中兴 B862AV3.2M / MSO9385）**在软件层面没能实现外接 WiFi 联网**。

根因是 MStar 定制的内核在 `register_netdevice()` 内部存在死锁，
在没有内核源码、且 kprobes/ftrace 均未开启的情况下，无法修复。

**推荐的替代方案**：
- WiFi 转网口小设备（30-50 元）—— 最优解
- 电脑网络共享（当前方案，已验证可用）
- 把盒子放到有网线的位置