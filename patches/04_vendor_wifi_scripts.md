# Android 厂商 WiFi 脚本改动

目标：让 `/vendor/bin/wifi_boot` 自动识别 `0bda:c811`，走 Realtek 分支加载驱动与 HAL。

## 原理

`vendor/bin/wifi_boot` 是编译好的二进制，启动时：
1. 解析 `/vendor/etc/wifi/wifi_list.conf`，按 order 顺序扫描 /sys/bus/usb/devices
2. 一旦匹配到 vid:pid，就 `setprop mstar.wlan.driver <wifi_vendor_name>`
3. 通过 `ctl.start` 拉起 `wifi_hal_legacy` / `loadwifi` / `wificond`

四个脚本都以 `getprop mstar.wlan.driver` 的值做 case 分发。

## 1. /vendor/etc/wifi/wifi_list.conf

在文件末尾追加（原文件已以 `==========================` 结尾）：

```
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

## 2. /vendor/bin/wifi_load_driver.sh

在 `RTL8822CS)` 分支的 `;;` 之后插入（第 90 行后）：

```sh
RTL8821CU)
insmod /vendor/lib/modules/cfg80211.ko
insmod /vendor/lib/modules/8821cu.ko ifname=wlan0 if2name=p2p0
;;
```

## 3. /vendor/bin/startSupplicant.sh

在 `RTL8822CS)` 分支后插入：

```sh
RTL8821CU)
/vendor/bin/hw/wpa_supplicant_rtl -g@android:wpa_wlan0 -G1010 -O/data/vendor/wifi/wpa/sockets  \\
    -iwlan0 -Dnl80211 -c /vendor/etc/wifi/wpa_supplicant.conf -N \\
    -ip2p0 -Dnl80211 -c /vendor/etc/wifi/p2p_supplicant.conf  -puse_p2p_group_interface=1
;;
```

## 4. /vendor/bin/startWifiHal.sh

在 `RTL8822CS)` 分支后插入：

```sh
RTL8821CU)
    /vendor/bin/hw/android.hardware.wifi@1.0-service-realtek
;;
```

## 5. 驱动模块放到持久分区

```sh
adb push 8821cu_v7.ko /vendor/lib/modules/8821cu.ko
adb shell chmod 644 /vendor/lib/modules/8821cu.ko
```

> `/data/local/tmp` 是 tmpfs，重启清空；必须放 `/vendor/lib/modules/` 才能重启自动加载。

## 6. 让 /vendor 可写

```sh
mount -o rw,remount /vendor
```

> 注意：重启后 `/vendor` 会恢复只读，但上面的文件改动已经写入 ext4 分区，会保留。

## 验证

重启后：

```sh
getprop mstar.wlan.driver        # 应为 RTL8821CU（由 wifi_boot 自动探测设置）
cat /sys/module/8821cu/initstate # live
ps -A | grep hardware.wifi       # 应为 ...-service-realtek
dumpsys wifi | head -1           # Wi-Fi is enabled
```
