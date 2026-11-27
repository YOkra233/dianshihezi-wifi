#!/system/bin/sh
# =====================================================================
# B862AV3.2M (MSO9385 / Android 9) + RTL8821CU USB WiFi 一键加载
# 用法: adb push load_wifi.sh /data/local/tmp/ && adb shell sh /data/local/tmp/load_wifi.sh
# 注意: 前提是驱动已放在 /vendor/lib/modules/8821cu.ko
# =====================================================================

KO=${1:-/vendor/lib/modules/8821cu.ko}

echo "=== 1. 关闭 panic（否则 oops 立即重启，丢现场）==="
echo 0 > /proc/sys/kernel/panic_on_oops
echo 20 > /proc/sys/kernel/panic
echo 0 > /proc/sys/kernel/kptr_restrict

echo "=== 2. 加载 cfg80211（必须用原厂那个）==="
if ! lsmod | grep -q cfg80211; then
    insmod /vendor/lib/modules/cfg80211.ko
    echo "CFG_RC=$?"
fi

echo "=== 3. 加载驱动（必须 setsid，否则 adb 超时 SIGHUP 会杀掉 insmod）==="
rm -f /data/local/tmp/ins.out
setsid sh -c "insmod $KO ifname=wlan0 if2name=p2p0; echo RC=\$? > /data/local/tmp/ins.out" </dev/null >/dev/null 2>&1 &
sleep 18

echo "=== 4. 验证 ==="
echo "  insmod: $(cat /data/local/tmp/ins.out 2>/dev/null)"
echo "  initstate: $(cat /sys/module/8821cu/initstate 2>/dev/null)"
echo "  ifaces: $(ls /sys/class/net/ | tr '\n' ' ')"
echo "  phy: $(ls /sys/class/ieee80211/ 2>/dev/null | tr '\n' ' ')"

echo "=== 5. 拉起网卡并扫描 ==="
ip link set wlan0 up
sleep 2
echo "  BSS count: $(iw dev wlan0 scan 2>/dev/null | grep -c '^BSS')"
echo "  oops: $(dmesg | grep -cE 'Unable to handle|Oops')"

echo "=== 完成 ==="
