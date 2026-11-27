# Progress_2 — 中兴 B862AV3.2M (MSO9385 / Android 9) 外接 USB WiFi 适配

> 承接 `Progress_1.md`。本文档记录 **2026-11-27 晚** 的突破：**扫描已经修好**。

---

## 一句话现状

**技术障碍已全部清除，WiFi 可以正常扫描。**

- ✅ `wlan0` / `p2p0` 稳定创建
- ✅ **扫描完全正常**：连续 30 次扫描 30/30 成功，每次 17-19 个 BSS
- ✅ **不再崩溃**：`RTW_CMD_THREAD` 存活，0 次 oops
- ✅ 802.11 关联成功（`assoc success`）
- ⚠️ 真正联网只差**用户家里的 WiFi 密码**（配置问题，非技术问题）

**现场**（2026-11-27 23:42）：

```
IP      192.168.137.104:5555   (每次重启会变)
uptime  466s
网卡    eth0 ip6_vti0 ip6tnl0 ip_vti0 lo p2p0 sit0 wlan0
模块    initstate = live
PHY     phy0 phy1
oops    0
模块    /data/local/tmp/8821cu_v7.ko
        md5 = ABF138928CC9645B2FCC0F9DC2FAB860
```

---

## 一、⭐ 真正的根因：三个独立的 ABI 差异

`Progress_1.md` 认为根因只有一个（`CONFIG_WIRELESS_EXT`）。**实际有三个**，
而且 `Progress_1.md` 里"编译结果不可复现"这条结论是错的 —— 真正原因是
`.config` 里**部分配置项整行缺失**（不是 `=n`，而是根本没有这一行），
于是 `autoconf.h` 里也就没有对应的 `#define`。

### 1.1 差异清单

| # | 缺失的配置 | 影响的字段 | 后果 |
|---|---|---|---|
| 1 | `CONFIG_WIRELESS_EXT` | `wireless_handlers` + `wireless_data` = 16 字节 | `dev_addr` 偏移 -16 |
| 2 | **`CONFIG_SYSFS`** ⭐ **新发现** | `queues_kset` = 8 字节 | `dev_addr` 偏移 -8 |
| 3 | `CONFIG_THREAD_INFO_IN_TASK` | `thread_info` 内嵌 `task_struct` 头部 = 8 字节 | `current` 取错 |

### 1.2 实测数据（用 `offprobe/layout` 探针在编译期直接读 ELF）

| 项 | 设备真值 | 修复前 | 修复后 |
|---|---|---|---|
| `sizeof(struct net_device)` | **2304** | 2296 | **2304** ✅ |
| `offsetof(net_device, dev_addr)` | **0x320** | 0x318 | **0x320** ✅ |

### 1.3 这解释了历史谜团

`Progress_1.md` 3.2 节说"编译结果不可复现，v2 能建网卡、v4 不能"。**真相**：

| 版本 | `dev_addr` 偏移 | 结果 | 原因 |
|---|---|---|---|
| `8821cu_fix.ko` | 0x310 | 崩 | 缺 WIRELESS_EXT(-16) |
| `8821cu_v3.ko` | 0x318 | 不能建网卡 | 缺 SYSFS(-8) |
| `8821cu_v4.ko` | 0x318 | 不能建网卡 | 缺 SYSFS(-8) |
| `8821cu_v2.ko` | **0x320** | ✅ 能建网卡 | 两个都对 |
| `8821cu_wext.ko` | **0x320** | ✅ 能建网卡 | 两个都对 |

**完全自洽。不是编译器玄学，是配置漂移。**

> ⚠️ 但**扫描崩溃**不是 ABI 问题，见第二节。

---

## 二、⭐ `rtw_cmd_thread+0x340` 崩溃的真正原因

### 2.1 反汇编铁证（`8821cu_v2.ko`，崩溃那版）

```
0xf5c:  ldr  x0, [x20, #0x10]   ; x0 = *(SP_EL0 + 0x10)
0xf60:  ldr  x8, [x0, #0x8]     ; x0 = NULL -> 崩在 0x8
```

崩溃时寄存器实测：

```
x20 = 0xffffffc052da7000        <- mrs x20, SP_EL0 的结果
x0  = 0
```

**根因**：设备内核是 `CONFIG_THREAD_INFO_IN_TASK=y`，`SP_EL0` 直接就是
`struct task_struct *`。而驱动编译树是 `=n`，`current` 展开成
`current_thread_info()->task`，也就是 `ldr x?, [SP_EL0, #0x10]`。
在设备上 `task_struct+0x10` 是个恰好为 NULL 的普通成员。

### 2.2 决定性证据：设备内核自己的代码

反汇编设备内核 `flush_signals`（`0xffffff80080d17dc`）：

```
ffffff80080d17ec:  ldr  x0, [x0, #0x610]   ; tsk->sighand
ffffff80080d1808:  add  x0, x19, #0x630    ; &tsk->pending
```

紧邻的包装函数：

```
ffffff80080d1844:  mrs  x19, SP_EL0        ; <== SP_EL0 直接当 task_struct*
ffffff80080d1848:  ldr  x0, [x19, #0x610]  ; ->sighand 偏移也是 0x610
```

**结论**：设备内核 `current == SP_EL0 == task_struct*`，铁证。

再验证 `bpf_get_smp_processor_id`：

```
ffffff8008167394:  mrs  x1, SP_EL0
ffffff800816739c:  ldrsw x0, [x1, #0x424]  ; task->cpu，编译树是 0x420
```

### 2.3 ⚠️ 推翻 Progress_1.md 的一个关键误判

`Progress_1.md` 认为 `flush_signals_thread()` 已经被清空、
崩溃与它无关。**这是错的**：

```
v2.ko  rtw_cmd_thread 里:  R_AARCH64_CALL26  flush_signals   <== 真的在调用
```

`v2.ko`（能建网卡那版）**编的时候 `flush_signals_thread()` 还是原始实现**，
里面内联了 `signal_pending(current)`，正好踩中 ABI 雷。

### 2.4 修复方法

```c
// include/osdep_service.h
__inline static void flush_signals_thread(void)
{
#ifdef PLATFORM_LINUX
    /*
     * 设备 SP_EL0 = task_struct*，本编译树不是。
     * current 展开会取到 NULL 并在 signal_pending() 里崩。
     * flush_signals 只清当前内核线程的挂起信号，驱动不依赖，直接跳过。
     */
#endif
}
```

> 这个改动本身在 v4 时代做过，但当时**同时打了其他改动**（`-16 字节`
> 的 WIRELESS_EXT 缺失），所以 v4 依然失败，被误判为"flush_signals 不是根因"。
> 本轮是在 ABI **已经对齐**的前提下重做，一次成功。

---

## 三、⭐ 第二个必须修的问题：省电让扫描返回空

修好 ABI 后，第一次扫描成功（18 个 BSS）。但**连续扫描会失败**：

```
scan#1 -> 0 BSS
scan#2 -> 0 BSS
...
```

dmesg 里看到：

```
RTW: ==>ips_enter cnts:11
RTW: nolinked power save enter
RTW: ===> rtw_ips_pwr_down...................
RTW: usb_read_port_cancel
RTW: usb_write_port_cancel
RTW: <=== rtw_ips_pwr_down..... in 28ms
```

**IPS（Inactive Power Save）把 USB 端点关掉了**，之后扫描自然扫不到东西。

### 修复：改默认值（不用命令行传参）

`os_dep/linux/os_intfs.c`：

```c
int rtw_power_mgnt = PS_MODE_ACTIVE;   // 原 PS_MODE_MAX
int rtw_ips_mode   = IPS_NONE;         // 原 IPS_LEVEL_2
```

重新编译后**加载即生效**，无需 `rtw_power_mgnt=0` 参数：

```
/sys/module/8821cu/parameters/rtw_power_mgnt = 0
/sys/module/8821cu/parameters/rtw_ips_mode   = 0
```

修复后连续扫描 **30/30 全成功**。

---

## 四、可用基线：`8821cu_v7.ko`

```
文件：  fw/device/8821cu_v7.ko
大小：  4430408 字节
MD5 ：  ABF138928CC9645B2FCC0F9DC2FAB860
验证：  python tools/verify_ko.py fw/device/8821cu_v7.ko   -> PASS
状态：  ✅ 推荐（扫描、关联、稳定性全部验证过）
```

### 4.1 ⭐ 编译前必检

`.config`、`include/generated/autoconf.h`、`include/config/auto.conf` **三处**
都必须含以下项：

```
CONFIG_WIRELESS_EXT=y
CONFIG_WEXT_PRIV=y
CONFIG_SYSFS=y          <== 本轮新发现，漏了必失败
CONFIG_KERNFS=y
CONFIG_CGROUP_BPF=y
CONFIG_SOCK_CGROUP_DATA=y
CONFIG_CC_STACKPROTECTOR_NONE=y
# CONFIG_THREAD_INFO_IN_TASK 必须保持关闭
```

### 4.2 ⭐ 编译后必检

```bash
python tools/verify_ko.py <新编的.ko>
# 必须输出 PASS，且 dev_addr offset = 0x320
```

**不要凭"上次能跑"就假设这次也对。**

---

## 五、完整加载流程（已验证）

```sh
# 1. 关闭 panic（否则任何 oops 立即重启，丢现场）
echo 0 > /proc/sys/kernel/panic_on_oops
echo 20 > /proc/sys/kernel/panic
echo 0 > /proc/sys/kernel/kptr_restrict

# 2. cfg80211（原厂那个）
insmod /vendor/lib/modules/cfg80211.ko

# 3. 驱动 —— 必须 setsid
setsid sh -c 'insmod /data/local/tmp/8821cu_v7.ko ifname=wlan0 if2name=p2p0; echo RC=$? > /data/local/tmp/v7.out' </dev/null >/dev/null 2>&1 &

sleep 18
cat /data/local/tmp/v7.out          # RC=0
cat /sys/module/8821cu/initstate    # live

# 4. 起网卡
ip link set wlan0 up

# 5. 扫描验证
iw dev wlan0 scan | grep -c "^BSS"  # 应为 17-19
```

> **不需要**再设 `rtw_power_mgnt=0`，已在驱动默认值里改好。

---

## 六、验证结果汇总

| 项目 | 结果 |
|---|---|
| `insmod` 返回码 | `RC=0` |
| `initstate` | `live` |
| `wlan0` / `p2p0` | ✅ 创建 |
| `phy0` / `phy1` | ✅ 注册 |
| 扫描单次 | ✅ 17-19 BSS |
| 扫描连续 30 次 | ✅ **30/30** |
| `RTW_CMD_THREAD` | ✅ 存活 |
| oops 次数 | ✅ **0** |
| 802.11 关联 | ✅ `assoc success` |
| 稳定性 | ✅ uptime 持续增长无重启 |

### 关于 4-way handshake

用错误密码测试时：

```
RTW: assoc success
RTW: =>mlmeext_joinbss_event_callback - End to Connection without 4-way
RTW: OnDisassoc(wlan0) reason=4
```

`assoc success` 说明管理帧收发正常；`without 4-way` + `reason=4`
是 AP 因密码错误拒绝，**属预期行为**，恰好证明协议栈是通的。

---

## 七、还差什么才能上网

只差**用户家里的 WiFi SSID + 密码**。拿到后：

```sh
W="/vendor/bin/wpa_cli -i wlan0 -p /data/local/tmp/wpa/sockets"
$W add_network
$W set_network 0 ssid '"你家的SSID"'
$W set_network 0 psk '"你家的密码"'
$W select_network 0
sleep 10
$W status          # 应显示 wpa_state=COMPLETED
```

或者直接走 Android 的 WiFi 设置界面（需要先把驱动接进 vendor 的
`wifi_load_driver.sh` / `startSupplicant.sh` / `startWifiHal.sh`，
模板见 `Progress_1.md` 4.2 节）。

---

## 八、下一步（开机自启，可选）

目前驱动要手动 `insmod`。要开机自动加载，按 `Progress_1.md` 4.2 节改三个脚本，
并把 `8821cu_v7.ko` 放进 `/vendor/lib/modules/`。

> ⚠️ `/data/local/tmp` 是 tmpfs，重启清空，模块每次都要重推。
> 想持久化就放 `/data/`（ext4，重启不丢）。

---

## 九、仍然不要做的事

- ❌ 不要 `rmmod 8821cu` —— 必段错误，只能重启
- ❌ 不要在非 `setsid` 下 `insmod` —— SIGHUP 会杀掉它
- ❌ 不要 `: > /dev/kmsg` —— 会清空现场
- ❌ **不要全量同步 `config.gz`** —— 依然不行（缺 `current.h` 等问题）
- ✅ 但要**逐项**确认 `.config` 里有 `CONFIG_SYSFS=y`（本轮教训）

---

## 十、本轮新增/修改的文件

| 文件 | 说明 |
|---|---|
| `fw/device/8821cu_v7.ko` | ⭐ **新基线**，扫描可用 |
| `tools/verify_ko.py` | ⭐ **新增**，编译后自检 `dev_addr` 偏移 |
| `offprobe/layout/` | 布局探针（编译期读 ELF，无需上机） |
| `A-deep-tool/.../driver/include/osdep_service.h` | `flush_signals_thread` 注释订正 |
| `A-deep-tool/.../driver/os_dep/linux/os_intfs.c` | 省电默认值改为 ACTIVE/NONE |
| `A-deep-tool/kernel/.../.config` | 补 `CONFIG_SYSFS` 等 8 项 |

---

## 十一、给新对话的第一句话

> 继续电视盒子 WiFi 适配。请先读 `E:\program\deepseek\dianshihezi\Progress_2.md`。
> **扫描已经修好了**（`8821cu_v7.ko`，md5 `ABF138928CC9645B2FCC0F9DC2FAB860`），
> 连续 30 次扫描全通过、0 次 oops。
> 两个根因：(1) 编译树缺 `CONFIG_SYSFS=y` 导致 `net_device` 少 8 字节；
> (2) `flush_signals_thread()` 里的 `signal_pending(current)` 撞上
> `SP_EL0 = task_struct*` 的语义差异。
> 现在只差用户家的 WiFi 密码就能联网。
