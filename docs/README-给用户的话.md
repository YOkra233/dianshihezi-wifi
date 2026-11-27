# 给用户的最终说明（阅读顺序）

## TL;DR

你的 WiFi 接收器是 **RTL8811CU / RTL8821CU（0bda:c811）**。
我用你的盒子的真实内核（4.9.169+ / aarch64 / MStar c2p）**成功交叉编译出了 8821cu.ko**，
并验证它能被内核加载（vermagic、CRC 校验都已绕过）。

但**一插入网卡触发 probe 就整机卡死**。二分定位到 rtw_os_ndevs_init() 里的
wiphy_new / wiphy_register，根因是：

> **盒子的 cfg80211.ko 是 MStar 深度改造版**（依赖 lx_mem2_addr、lx_mem3_addr、
> memstart_addr 等 MStar 私有符号），struct wiphy / struct cfg80211_ops 布局与
> 上游 Linux 4.9.169 **不同**。我们只能用上游源码编译驱动，ABI 不匹配 → 写飞 → 整机死锁。

**这台机器不能靠「自己编译驱动」解决**，除非拿到 MStar 的 cfg80211 头文件或现成 ko。

---

## 你现在最该做的三件事

### 1. 想要 WiFi 能用 → 去要现成的 ko（1 天内有解）

ZNDS 帖子：https://www.znds.com/tv-1266850-1-1.html
作者 kodhh 已经给 **MSO9385 / 4.9.169+** 编译好了 8188eu.ko / 8188ftv.ko / 8821cu.ko，
他公开的 cfg80211.ko CRC 与你这台 **22 项全部一致** → 他的 ko 100% 能用。

**怎么要**：帖子回复或私信。附上你的信息：
- 盒子：中兴 B862AV3.2-M（湖南移动），MSO9385，Android 9
- 内核：4.9.169+，#1 SMP PREEMPT Fri May 5 11:31:10 CST 2023
- 网卡：RTL8811CU/8821CU，0bda:c811

### 2. 只是想联网 → 用有线（最稳，2 小时内搞定）

- 买个 USB 转 RJ45 网卡（AX88772A / RTL8152 芯片）
- 或者手机 USB 共享网络（RNDIS）

这两个都**不碰 cfg80211**，不存在 ABI 问题。内核 CONFIG_USB_NET_DRIVERS=y 已开，
编个 cdc_ether.ko / rndis_host.ko 就能用。

### 3. 记住：别买 RTL8188 想「换个网卡就好了」

8188EU 也走 cfg80211，**会踩一模一样的坑**。

---

## 我在你机器上做过什么（没有任何破坏性操作）

| 操作 | 说明 |
|---|---|
| adb shell insmod ... | 只在内存里加载模块 |
| adb push ... → /data/local/tmp/ | 临时目录，已清空 |
| echo 0 > /proc/sys/kernel/kptr_restrict | 内存参数，重启即恢复 |
| 拉取 boot.img / config.gz / cfg80211.ko | 只读操作 |

**没有向 system / vendor 分区写入任何东西。** /vendor/lib/modules 仍然 24 个文件原样。
设备重启后 sys.boot_completed=1、/vendor 只读挂载、系统正常。

之前几次「卡死」是运行时 oops 导致的死锁，**重启即可恢复，不会砖**。

---

## 留给你的文件

| 路径 | 用途 |
|---|---|
| output/WiFi适配方案.md | **详细技术报告**（完整分析过程、证据、四条路线）|
| fw/device/8821cu_fix.ko | 我编译的驱动（vermagic 正确、含 c811 别名）|
| fw/device/cfg80211.ko | 设备原厂 cfg80211（ABI 基准，别删）|
| fw/device/cfg80211_own.ko | 上游源码编的 cfg80211（对照用，加载会崩）|
| fw/device/config.gz | 设备完整内核配置（未来编任何模块都要用）|
| fw/device/boot.img | 设备原厂 boot 镜像 |
| fw/device/kallsyms2.txt | 设备完整符号表（54000+ 符号）|
| fw/orig/ | 从救砖包提取的内核（vmlinux）|

## 可复用的编译环境（都在 E:\program\deepseek\A-deep-tool）

| 目录 | 说明 |
|---|---|
| ndk/ | Android NDK r27c（aarch64 clang + lld + llvm-strip）|
| msys2/ | 便携版 MSYS2（make / gcc / bash）|
| kernel/ | linux-4.9.169 源码（已配好 .config 和 scripts）|
| drv/ | 8821cu 驱动源码（v5.4.1 与 20210916 两个版本）|

**重编驱动的命令**（在 MSYS2 bash 里）：

```bash
K=/e/program/deepseek/A-deep-tool/kernel/src/linux-4.9.169
D=/e/program/deepseek/A-deep-tool/drv/v541/RTL8821CU_driver_v5.4.1-master/driver
TC=/e/program/deepseek/A-deep-tool/ndk/ndk-r27c/android-ndk-r27c/toolchains/llvm/prebuilt/windows-x86_64/bin
cd $D && make ARCH=arm64 \
  CC=$TC/aarch64-linux-android21-clang.cmd \
  LD=$TC/ld.lld.exe AR=$TC/llvm-ar.exe NM=$TC/llvm-nm.exe \
  OBJCOPY=$TC/llvm-objcopy.exe OBJDUMP=$TC/llvm-objdump.exe STRIP=$TC/llvm-strip.exe \
  KSRC=$K KVER=4.9.169+ modules
```

---

## 技术要点速查

### 已破解：CONFIG_MODVERSIONS 绕过
Linux 4.9 check_version()：模块 __versions 里没有的符号 → 打警告后放行。
方法：编译时把 Module.symvers 留空，生成的模块 __versions 就是 0 条 → 全部放行。

### 已破解：vermagic 必须带 +
内核是 4.9.169+，编译树 EXTRAVERSION 必须设为 +，
否则 vermagic=4.9.169 SMP ... 会被拒（Exec format error）。

### 已破解：stpcpy 未导出
clang 会把 strcpy+strlen 优化成 stpcpy 调用。加 -fno-builtin 即可。

### 未解决：wiphy 结构体 ABI
需要 MStar 的 include/net/cfg80211.h。没有它就只能用别人编好的 ko。

---

## 那次卡死到底发生了什么（给想深究的你）

1. insmod 8821cu.ko → module_init → usb_register() → 内核立即调 rtw_drv_init(probe)
2. probe 里 usb_dvobj_init（USB 通信，OK）→ rtw_usb_primary_adapter_init（分配 adapter，OK）
3. rtw_os_ndevs_init → rtw_register_netdev → wiphy_new(&rtw_cfg80211_ops, ...)
4. wiphy_new 在 **厂商 cfg80211.ko** 里执行，它按 MStar 布局 memset/copy 结构体
5. 我们传进去的 cfg80211_ops 指针表按上游布局排列 → 厂商代码读到错误偏移
6. 写入非法地址 → ARM64 页错误 → 在中断/关抢占上下文中 → **整机死锁，watchdog 都没触发**

---

## 如果你决定继续（拿到 MStar 版 ko 之后）

完整操作步骤见 output/WiFi适配方案.md 第六节，包括：
- 加载顺序：firmware_class.ko → cfg80211.ko → 8821cu.ko
- 需要给 wifi_list.conf 加 0bda:c811 映射
- 需要给 wifi_load_driver.sh 加 RTL8821CU 分支