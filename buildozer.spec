[app]

# ====== مشخصات برنامه ======
title = دیاگ خودرو OBD-II
package.name = cardiag
package.domain = ir.cardiag

source.dir = .
source.include_exts = py,png,jpg,kv,atlas,ttf,txt
source.exclude_dirs = docs, bin, p4a-recipes, .github, tests

version = 1.0.0

# ====== نیازمندی‌ها ======
# pyjnius + android برای دسترسی به Bluetooth RFCOMM بومی اندروید
requirements = python3,kivy==2.3.0,certifi,arabic_reshaper==3.0.0,python-bidi==0.6.9,six,pyjnius,android

orientation = portrait
fullscreen = 0

# ====== اندروید ======
android.permissions = INTERNET,ACCESS_NETWORK_STATE,BLUETOOTH,BLUETOOTH_ADMIN,BLUETOOTH_CONNECT,ACCESS_FINE_LOCATION,ACCESS_COARSE_LOCATION,WAKE_LOCK
android.api = 33
android.minapi = 21
# پایدار و موجود در sdkmanager (نسخهٔ پیش‌فرض p4a گاهی rc را بدون خط‌تیره می‌خواهد)
android.build_tools_version = 35.0.0
android.archs = arm64-v8a, armeabi-v7a
android.accept_sdk_license = True

# recipe محلی libffi برای رفع خطای LT_SYS_SYMBOL_USCORE در CI
p4a.local_recipes = ./p4a-recipes

[buildozer]
log_level = 2
warn_on_root = 1
