#!/system/bin/sh
# =====================================================================
# 用 wpa_supplicant 手动连接 WiFi（绕过 Android 框架）
# 用法: adb shell sh connect_wifi.sh "SSID" "密码"
# =====================================================================

SSID="$1"
PSK="$2"

if [ -z "$SSID" ] || [ -z "$PSK" ]; then
    echo "用法: sh connect_wifi.sh <SSID> <密码>"
    exit 1
fi

mkdir -p /data/local/tmp/wpa
chmod 777 /data/local/tmp/wpa

killall wpa_supplicant_rtl 2>/dev/null
sleep 2

cat > /data/local/tmp/wpa/wpa.conf <<EOF
ctrl_interface=/data/local/tmp/wpa
update_config=0
country=CN
network={
    ssid="$SSID"
    psk="$PSK"
    key_mgmt=WPA-PSK
    proto=WPA2 WPA
    pairwise=CCMP TKIP
    group=CCMP TKIP
    priority=10
}
EOF

setsid /vendor/bin/hw/wpa_supplicant_rtl -i wlan0 -c /data/local/tmp/wpa/wpa.conf -D nl80211 -B >/dev/null 2>&1
sleep 5

W="/vendor/bin/wpa_cli -i wlan0 -p /data/local/tmp/wpa"
echo "=== 连接中 ==="
for i in 1 2 3 4 5 6 7 8 9 10; do
    sleep 3
    ST=$($W status 2>/dev/null | grep -E "^wpa_state|^ssid=" | tr '\n' ' ')
    echo "  ${i}0s: $ST"
    case "$ST" in *COMPLETED*) echo "  *** 已连接 ***"; break;; esac
done

echo "=== 获取 IP ==="
pkill dhcpcd 2>/dev/null
sleep 1
dhcpcd wlan0 2>/dev/null
sleep 6
echo "  IP: $(ip addr show wlan0 | grep 'inet ' | awk '{print $2}')"
echo "  网关: $(ip route | grep wlan0 | grep default | awk '{print $3}')"
echo "=== 完成 ==="
