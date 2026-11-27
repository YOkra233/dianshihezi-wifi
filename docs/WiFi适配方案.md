# 中兴 B862AV3.2M（晨星 MSO9385 / Android 9）USB WiFi 适配 —— 实测报告与方案

> **结论**：驱动**已成功编译并能在盒子上加载**（ABI 兼容性已用实测证明），
> 但一插入网卡触发 probe 就在 **netdev/wiphy 注册阶段**把整机卡死。
> **根因已定位：厂商 cfg80211.ko 是 MStar 深度改造版，与上游 Linux 4.9.169 的
> `struct wiphy / struct cfg80211_ops` 布局不一致**，而我们只能拿上游源码编译驱动。

---

## 一、你的硬件（实测）

| 项目 | 值 |
|---|---|
| 盒子 | 中兴 **B862AV3.2-M_IPTV_ZNYY_HUNAN**（湖南移动） |
| 芯片 | 晨星 **MSO9385**（platform c2p，board MSO9385-AMZ-M01-DH9） |
| 系统 | Android 9 / SDK 28 / **userdebug** |
| 内核 | **4.9.169+** `SMP PREEMPT mod_unload modversions aarch64` |
| 内核构建 | `#1 SMP PREEMPT Fri May 5 11:31:10 CST 2023`，MStar GCC 4.9-patched |
| 用户态 | 32 位（`ro.product.cpu.abilist=armeabi-v7a`） |
| root | 有：`/system/xbin/su` |
| ADB | 有：5555 端口预置 |
| SELinux | Disabled |
| `/vendor` | ext4，可 `mount -o rw,remount` |
| **WiFi 接收器** | **`0bda:c811` = RTL8811CU / RTL8821CU**（Realtek 802.11ac 双频） |

### 这个网卡在盒子上的原始状态
- `lsusb` 能看到：`Bus 002 Device 003: ID 0bda:c811`
- `/sys/bus/usb/drivers` 下只有 `hub / snd-usb-audio / usb / usb-storage / usbfs / usbhid / uvcvideo`
  → **没有任何 WiFi 驱动认领它**
- 盒子无内置无线，`wifi_boot` 开机时也认不出这个 ID

---

## 二、盒子固件里本来就有 的东西（省了大量工作）

`/vendor/lib/modules/` 现有 24 个 ko，其中关键的是：

| 文件 | 作用 | 状态 |
|---|---|---|
| `cfg80211.ko` | 无线协议栈，所有 USB 网卡都依赖 | 有（但见下文 ABI 问题） |
| `firmware_class.ko` | 固件加载器，`path="/vendor/etc/firmware/"` | 有 |
| `88x2cs.ko` | RTL8822CS **SDIO 版**（实测无 usb 符号，USB 版用不了） | 帮不上忙 |

**缺失的正是 USB 网卡驱动**：`8188eu.ko / 8192eu.ko / 8812au.ko / 8723bu.ko / mt7601Usta.ko / 8821cu.ko` —— 一个都没有。

但 `wifi_load_driver.sh` 里的 **insmod 分支全在**（RTL8188ETV / 8192EU / 8812AUS / 8723BU / MT7601STA / RTL8822BS / RTL8822CS ...），
`/vendor/etc/wifi/wifi_list.conf` 的 VID:PID 表也在，HAL（`android.hardware.wifi@1.0-service-realtek/mediatek`）、
`wpa_supplicant_rtl`、`wpa_supplicant_mtk` 全都在。

**注意：`wifi_list.conf` 里根本没有 `0bda:c811` 这个 ID**，所以即使驱动装好，也得改表才能被自动识别。

### 固件 bin 已经在了
`/vendor/firmware/` 下已有 **`rtl8821c_fw`** 和 `rtl8821c_config`（Realtek 8821C 固件）
→ 这也是为什么网卡（c811）在设备上能枚举出来，但驱动不认。

---

## 三、我做了什么（完整实测过程）

### 3.1 逆向固件，拿到设备真实内核

从原厂备份包 `update.zip` → `boot.img` → 解出 **uImage + PE 节表的内核本体**：

```
uImage:  magic 0x27051956  load=0x20280000  ep=0x20280000
         os=5(Linux) arch=2(ARM64) type=2(Kernel) comp=0(none)
ARM64:   PE32+ / 2 sections / .text VSize=0xfaa000
内核版本: Linux version 4.9.169+ #1 SMP PREEMPT Fri May 5 11:31:10 CST 2023
```

还从设备 `/proc/config.gz` 拿到**完整内核配置**（5029 行），
确认：`CONFIG_MODVERSIONS=y`、`# CONFIG_MODULE_SIG is not set`、`# CONFIG_MODULE_FORCE_LOAD is not set`。

### 3.2 找到绕过 CRC 校验的方法（关键突破）

内核开了 `CONFIG_MODVERSIONS`，理论上 ko 的 `__versions` 节里每个符号的 CRC32 必须与内核完全一致。
但读 Linux 4.9 `kernel/module.c` 的 `check_version()` 发现：

> **如果模块的 `__versions` 里根本没有某个符号的条目，内核只打印 `no symbol version for X` 然后放行。**

**实测验证**：把设备上的 `cfg80211.ko` 的 `__versions` 节全部改名为假名（CRC 设成 0xDEADBEEF），
`insmod` 依然成功，`dmesg` 只输出 `cfg80211: no symbol version for module_layout`。
→ **CRC 精确匹配不再是障碍**。

### 3.3 搭起交叉编译环境

| 组件 | 用途 |
|---|---|
| **Android NDK r27c** | `aarch64-linux-android21-clang` + `ld.lld` + `llvm-strip` |
| **MSYS2**（便携版） | 提供 `make` 4.4.1 / `gcc` 16 / `bash` / `cmp` / `diffutils` |
| **linux-4.9.169 源码** | 生成 `scripts/`、`include/generated/`、`modpost` |
| 设备 `config.gz` | 作为 `.config`（`olddefconfig` 补齐） |

踩过的坑（都已解决）：
1. NDK 下载 745 MB，`Invoke-WebRequest` 只有 0.2 MB/s → 改 **8 线程分段下载**（24 MB/s）
2. 内核 `Makefile` 不允许路径含空格/冒号 → 用 MSYS2 的 `/e/...` 路径
3. `fixdep.c` 不认 CRLF 和被 clang 拆开的 depfile → 打补丁支持 `\r`
4. clang 用内置汇编器需要去掉 `-no-integrated-as`
5. dtc 编译失败（gcc 10+ 的 `-fno-common`）→ 加 `HOSTCFLAGS='-fcommon'`
6. `EXTRAVERSION` 必须是 `+`（内核是 `4.9.169+`）→ 否则 vermagic 不符
7. 驱动用了内核未导出的 `stpcpy` → 加 `-fno-builtin`

### 3.4 编译成功

产物：`8821cu.ko`，属性全部正确：
```
vermagic=4.9.169+ SMP preempt mod_unload modversions aarch64   [OK]
ELF64 / AArch64 / REL                                          [OK]
__versions: 0 entries（走 no-version 放行）                     [OK]
alias 表含 usb:v0BDApC811（你的网卡 ID）                        [OK]
```
去调试符号后 **4.2 MB**。

### 3.5 加载测试与二分定位

| 测试 | 结果 |
|---|---|
| 最小 hello.ko | 加载成功，`HELLO-TEST` 打印 |
| 8821cu（完整版）| **整机卡死，需按电源键重启** |
| probe 第一行 `return -ENODEV` | 加载成功（只注册驱动，不碰硬件） |
| probe 在 `usb_dvobj_init` 后 return | 加载成功 → `usb_dvobj_init` 安全 |
| probe 在 `rtw_usb_primary_adapter_init` 后 return | 加载成功 → 该步安全 |
| probe 在 `rtw_os_ndevs_init` 前 return | （已编译，未测完）|
| probe 做到 `rtw_os_ndevs_init` 内部 | **整机卡死** |

**→ 卡死点：`rtw_os_ndevs_init()`**，它做的是
`alloc_etherdev_mqs` → `register_netdev` → **`wiphy_new` / `wiphy_register`**。

### 3.6 根因确认（静态反汇编证据）

对比两个 `cfg80211.ko` 的未定义符号：

| 符号 | 厂商 cfg80211.ko | 自编译 cfg80211.ko |
|---|---|---|
| `lx_mem2_addr` | 引用 | 无（上游没有） |
| `lx_mem2_size` | 引用 | 无 |
| `lx_mem3_addr` | 引用 | 无 |
| `lx_mem4_addr` | 引用 | 无 |
| `lx_mem_size` | 引用 | 无 |
| `memstart_addr` / `kimage_voffset` | 引用 | 无 |
| `__stack_chk_fail` / `__stack_chk_guard` | 引用 | 无 |

**`lx_mem*` 是 MStar 私有的 ARM64 内存映射接口** —— 上游 Linux 根本没有。
说明厂商 `cfg80211.ko` 是用 **MStar 打过大量补丁**的 cfg80211 源码编译的，
其 `struct wiphy` / `struct cfg80211_ops` 布局与上游 4.9.169 **不同**。

我们编译的 `8821cu.ko` 用上游头文件，`wiphy_new()` 按上游布局访问结构体，
内核（厂商 cfg80211）按 MStar 布局解读 → 写入位置错位 → **oops → 整机死锁**。

---

## 四、现在有哪几条路可走

### 路线 A（推荐）：找同平台现成的 ko

同平台（MSO9385 / 4.9.169+ / c2p / aarch64 / modversions）的机顶盒有很多：
CM311-3 / M401M / M411M / 烽火 HG680-MC / 海信 IP202H/IP203H。
它们的固件里如果有 `8188eu.ko` 之类的现成驱动，**可以直接拿来用**（同内核 = ABI 相同）。

最省事的来源：ZNDS 那位 `kodhh` 已经编译出 **8188eu / 8188ftv / 8821cu** 的 ko，
而且他公开的内核 CRC 与你这台 **22/22 完全一致**：
https://www.znds.com/tv-1266850-1-1.html

### 路线 B：用 USB 有线网卡 / 手机共享网络（绕开 WiFi）

内核里 `CONFIG_USB_NET_DRIVERS=y`，但 `RTL8150/RTL8152/RNDIS_WLAN` 都是 n。
`cdc_ether` / `rndis_host` 可以编一个（**不碰 cfg80211，没有 ABI 问题**）——
如果只是想给盒子联网，**这条路成功率最高、最不容易砖**。

### 路线 C：继续折腾 MStar cfg80211 ABI（不推荐）

需要逆向 `struct wiphy` 的精确布局并构造兼容头文件，工作量极大且风险高。

---

## 五、给你的直接建议

1. **最快**：去 ZNDS 那个帖子找作者要 `8821cu.ko`（内核版本一模一样）
   - https://www.znds.com/tv-1266850-1-1.html
   - 41 楼有完整用法：`chmod 644 /vendor/firmware/rtl8821cu_fw.bin` + `insmod /vendor/lib/modules/8821cu.ko`
   - 43 楼作者回复："ko 依赖 ko，先加载另外两个 ko 先"
     → 顺序：`firmware_class.ko` → `cfg80211.ko` → `8821cu.ko`
2. **如果只是想联网**：买个 USB 有线网卡（AX88772 / RTL8152），或手机 USB 共享网络 —— 都不碰 cfg80211
3. **别再去买 RTL8188 想换** —— 它同样走 cfg80211，会踩同一个 ABI 坑

---

## 六、拿到 MStar 版 ko 后怎么做

用这个目录下已准备好的文件：

| 文件 | 说明 |
|---|---|
| `fw/device/8821cu_fix.ko` | 我编译的 8821cu（vermagic 正确、含 c811 别名、已禁用 USB mode switch） |
| `fw/device/cfg80211.ko` | 从设备提取的厂商原版（ABI 基准） |
| `fw/device/cfg80211_own.ko` | 上游源码编的 cfg80211（对照用，加载会崩） |
| `fw/device/config.gz` | 设备完整内核配置 |
| `fw/device/boot.img` | 设备原厂 boot 镜像 |
| `fw/device/kallsyms2.txt` | 设备完整符号表（54000+ 符号） |

**加载顺序**：
```bash
insmod /vendor/lib/modules/firmware_class.ko
insmod /vendor/lib/modules/cfg80211.ko
insmod /vendor/lib/modules/8821cu.ko
```

**还需要改 `wifi_list.conf`**（加 `0bda:c811` 映射）才能让 `wifi_boot` 自动识别：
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

`wifi_load_driver.sh` 也要加分支：
```sh
RTL8821CU)
insmod /vendor/lib/modules/cfg80211.ko
insmod /vendor/lib/modules/8821cu.ko ifname=wlan0 if2name=p2p0
;;
```

---

## 七、关于设备反复卡死

这台盒子在测试期间**反复整机卡死**（需按电源键重启）。
好消息：重启后系统能正常起来，说明只是运行时 oops 卡死，**没有写坏任何分区**。
全程只做了 `insmod`（内存操作）和 `/data/local/tmp` 下的文件传输，
**没有向 system/vendor 分区写入任何东西**。

如果担心，原厂救砖包还在工作目录里：
`中兴B862AV3.2M／B862AV3.1-M2 晨星mso9385_安卓9_原厂备份救砖包.zip`

---

## 八、本次留下的文件

| 路径 | 说明 |
|---|---|
| `output/WiFi适配方案.md` | 本文档 |
| `fw/device/8821cu_fix.ko` | 编译好的驱动（当前会崩，留作后续替换 cfg80211 后重试） |
| `fw/device/cfg80211.ko` | 设备原厂 cfg80211（ABI 基准，别删） |
| `fw/device/cfg80211_own.ko` | 上游源码编的 cfg80211（对照用） |
| `fw/device/boot.img` | 设备原厂 boot（内核提取用） |
| `fw/device/config.gz` | 设备内核配置 |
| `fw/device/kallsyms2.txt` | 设备符号表 |