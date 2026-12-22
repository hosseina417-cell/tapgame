#!/bin/bash
# نصب APK روی امولاتور، اجرا، اسکن واقعی و گرفتن اسکرین‌شات. خروجی در $1
OUT="$1"; mkdir -p "$OUT"
PKG=ir.tapgame.cryptoscanner
shot() { adb exec-out screencap -p > "$OUT/$1.png"; }
pylog() { adb logcat -d -s python:* > "$OUT/logcat_python.txt"; }

adb logcat -G 8M; adb logcat -c
adb install -r release_apk/*.apk > "$OUT/install.txt" 2>&1 || exit 1
adb shell am start -n $PKG/org.kivy.android.PythonActivity >> "$OUT/install.txt"
for i in $(seq 1 60); do
  sleep 10; pylog
  grep -qE "SCAN_DONE|Traceback" "$OUT/logcat_python.txt" && break
done
sleep 8
shot 1_disclaimer
adb shell input tap 540 1590; sleep 4; shot 2_signals
adb shell input tap 756 1710; sleep 5; shot 3_market
adb shell input tap 324 1710; sleep 5; shot 4_backtest
adb shell input tap 108 1710; sleep 5; shot 5_settings
pylog
adb logcat -d | grep -E "FATAL EXCEPTION|Fatal signal|AndroidRuntime" | tail -40 > "$OUT/logcat_crash.txt"
adb shell pidof $PKG > "$OUT/pid.txt" || echo "APP NOT RUNNING" > "$OUT/pid.txt"
grep -q "SCAN_DONE" "$OUT/logcat_python.txt"
