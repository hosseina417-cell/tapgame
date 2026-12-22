[app]
title = Crypto Scanner
package.name = cryptoscanner
package.domain = ir.tapgame
source.dir = .
source.include_exts = py,ttf,json,png
source.exclude_dirs = tests, results, release, bin, .buildozer, __pycache__
source.exclude_patterns = cli.py, secrets.env, secrets.json
version = 1.0.0
icon.filename = %(source.dir)s/assets/icon.png

# python-bidi نسخه 0.4.2 خالص پایتون است؛ نسخه‌های جدیدتر Rust لازم دارند و بیلد را می‌شکنند.
requirements = python3,kivy==2.3.0,certifi,arabic_reshaper==3.0.0,python-bidi==0.4.2,six

orientation = portrait
fullscreen = 0

android.permissions = INTERNET,ACCESS_NETWORK_STATE,WAKE_LOCK
android.wakelock = True
android.api = 33
android.minapi = 24
android.ndk = 25b
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True
p4a.branch = v2024.01.21

[buildozer]
log_level = 2
warn_on_root = 0
