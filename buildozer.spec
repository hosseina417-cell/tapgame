[app]

# CryptoScope — Persian cryptocurrency market analysis app.
title = CryptoScope | تحلیل بازار
package.name = cryptoscope
package.domain = com.arena.market

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,ttf,txt,json
source.exclude_dirs = tests,docs,web,bin,artifacts,.github,__pycache__,p4a-recipes

version = 1.0.0

# Runtime dependencies. All market requests use Python's HTTPS stdlib.
requirements = python3,kivy==2.3.0,certifi,arabic_reshaper==3.0.0,python-bidi==0.6.9,six

orientation = portrait
fullscreen = 0

# Android
android.permissions = INTERNET,ACCESS_NETWORK_STATE
android.api = 33
android.minapi = 21
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

# Local libffi recipe keeps Android builds reproducible in CI.
p4a.local_recipes = ./p4a-recipes

[buildozer]
log_level = 2
warn_on_root = 1
