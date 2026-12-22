#!/usr/bin/env python3
"""ساخت APK امضاشده بدون Android Studio/Gradle (لینوکس x86_64).

    python android/build.py

پیش‌نیاز: python3، pip، npm، git و اینترنت (PyPI، npm، GitHub).
ابزارها در android/build/toolchain دانلود و با SHA-256 ثبت‌شده در toolchain.sha256 بررسی
می‌شوند. منبع ابزارها: d8 و zipalign از آینه AOSP در LineageOS؛ android.jar از Sable/android-platforms؛
javac (tools.jar)، aapt2 و apksigner از بسته‌های بازتوزیع‌شده روی npm (نه مستقیم از گوگل)؛
JRE از بسته jdk4py. اگر Android SDK رسمی دارید می‌توانید همین منابع را با آن بسازید.

کلید امضا: اگر android/release.keystore نباشد ساخته می‌شود. آن را (همراه keystore.pass)
نگه دارید؛ نسخه‌های بعدی فقط با همان کلید روی نسخه قبلی نصب می‌شوند. commit نکنید.
"""
import glob
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tarfile
import zipfile

ANDROID = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(ANDROID)
sys.path.insert(0, ROOT)

from scanner import __version__  # noqa: E402
from scanner.config import DEFAULTS  # noqa: E402

BUILD = os.path.join(ANDROID, "build")
TOOLS = os.path.join(BUILD, "toolchain")
MIN_SDK, TARGET_SDK = "24", "34"
NPM = {  # نام فایل خروجی: (بسته@نسخه، مسیر داخل بسته)
    "aapt2": ("aaptjs3@2.0.2", "package/bin/x64/linux/aapt2"),
    "apksigner.jar": ("@postar/apktool-node@0.3.4", "package/lib/apksigner.jar"),
    "tools.jar": ("dataslope-tools-jar@1.0.0", None),  # javac از OpenJDK 8
}


def run(*cmd, **kw):
    print("+", " ".join(os.path.basename(str(c)) for c in cmd[:4]), "...")
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def sha256(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def fetch_npm(name, spec, member):
    folder = os.path.join(TOOLS, "npm", name)
    os.makedirs(folder, exist_ok=True)
    run("npm", "pack", spec, "--silent", cwd=folder, stdout=subprocess.DEVNULL)
    with tarfile.open(glob.glob(os.path.join(folder, "*.tgz"))[0]) as tar:
        if member is None:
            member = next(n for n in tar.getnames() if n.endswith("tools.jar"))
        with tar.extractfile(member) as src, open(os.path.join(TOOLS, name), "wb") as dst:
            shutil.copyfileobj(src, dst)


def aosp(folder, url, member, name):
    """دریافت یک فایل از آینه باینری‌های AOSP در LineageOS."""
    target = os.path.join(TOOLS, name)
    if os.path.exists(target):
        return
    shutil.rmtree(folder, ignore_errors=True)
    run("git", "clone", "--depth", "1", "--filter=blob:none", "--sparse", url, folder)
    run("git", "-C", folder, "sparse-checkout", "set", "--no-cone", "/" + member)
    shutil.copy(os.path.join(folder, member), target)


def toolchain():
    os.makedirs(TOOLS, exist_ok=True)
    for name, (spec, member) in NPM.items():
        if not os.path.exists(os.path.join(TOOLS, name)):
            fetch_npm(name, spec, member)
    os.chmod(os.path.join(TOOLS, "aapt2"), 0o755)

    jar = os.path.join(TOOLS, "android.jar")
    if not os.path.exists(jar):
        repo = os.path.join(TOOLS, "platforms")
        run("git", "clone", "--depth", "1", "--filter=blob:none", "--sparse",
            "https://github.com/Sable/android-platforms.git", repo)
        run("git", "-C", repo, "sparse-checkout", "set", "android-" + TARGET_SDK)
        shutil.copy(os.path.join(repo, "android-" + TARGET_SDK, "android.jar"), jar)

    aosp(os.path.join(TOOLS, "r8"), "https://github.com/LineageOS/android_prebuilts_r8.git",
         "r8-master.jar", "d8.jar")
    aosp(os.path.join(TOOLS, "bt"), "https://github.com/LineageOS/android_prebuilts_build-tools.git",
         "linux-x86/bin/zipalign", "zipalign")
    aosp(os.path.join(TOOLS, "bt-lib"), "https://github.com/LineageOS/android_prebuilts_build-tools.git",
         "linux-x86/lib64/libc++.so", "libc++.so")
    os.chmod(os.path.join(TOOLS, "zipalign"), 0o755)

    venv = os.path.join(TOOLS, "jdk")
    python = os.path.join(venv, "bin", "python")
    if not os.path.exists(python):
        run(sys.executable, "-m", "venv", venv)
        run(python, "-m", "pip", "install", "-q", "jdk4py==25.0.5.1")
    home = subprocess.check_output(
        [python, "-c", "import jdk4py; print(jdk4py.JAVA_HOME)"], text=True).strip()

    names = list(NPM) + ["android.jar", "d8.jar", "zipalign", "libc++.so"]
    lock = os.path.join(ANDROID, "toolchain.sha256")
    current = {n: sha256(os.path.join(TOOLS, n)) for n in names}
    if os.path.exists(lock):
        with open(lock) as fh:
            expected = dict(line.split()[::-1] for line in fh if line.strip())
        bad = [n for n in names if expected.get(n) != current[n]]
        if bad:
            sys.exit("checksum mismatch: %s" % ", ".join(bad))
    else:
        with open(lock, "w") as fh:
            fh.writelines("%s  %s\n" % (current[n], n) for n in names)
    return os.path.join(home, "bin", "java"), os.path.join(home, "bin", "keytool")


def write_defaults():
    with open(os.path.join(ANDROID, "www", "defaults.js"), "w", encoding="utf-8") as fh:
        fh.write("// ساخته‌شده از scanner/config.py توسط android/build.py\n")
        fh.write("window.DEFAULT_CONFIG = %s;\n" % json.dumps(DEFAULTS, ensure_ascii=False, indent=1))


def signing_key(keytool):
    store = os.path.join(ANDROID, "release.keystore")
    password_file = os.path.join(ANDROID, "keystore.pass")
    if not os.path.exists(store):
        with open(password_file, "w") as fh:
            fh.write(secrets.token_urlsafe(24))
        os.chmod(password_file, 0o600)
        with open(password_file) as fh:
            password = fh.read()
        run(keytool, "-genkeypair", "-keystore", store, "-storetype", "PKCS12", "-alias", "app",
            "-keyalg", "RSA", "-keysize", "3072", "-validity", "10000",
            "-storepass", password, "-keypass", password, "-dname", "CN=Crypto Scanner")
    return store, password_file


def main():
    write_defaults()
    java, keytool = toolchain()
    tool = lambda name: os.path.join(TOOLS, name)
    work = os.path.join(BUILD, "work")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(os.path.join(work, "classes"))
    os.makedirs(os.path.join(work, "dex"))

    sources = glob.glob(os.path.join(ANDROID, "java", "**", "*.java"), recursive=True)
    run(java, "-cp", tool("tools.jar"), "com.sun.tools.javac.Main", "-encoding", "utf-8",
        "-source", "8", "-target", "8", "-bootclasspath", tool("android.jar"),
        "-classpath", tool("android.jar"), "-d", os.path.join(work, "classes"), *sources)
    classes = glob.glob(os.path.join(work, "classes", "**", "*.class"), recursive=True)
    run(java, "-cp", tool("d8.jar"), "com.android.tools.r8.D8", "--release", "--min-api", MIN_SDK,
        "--lib", tool("android.jar"), "--output", os.path.join(work, "dex"), *classes)

    compiled, linked = os.path.join(work, "res.zip"), os.path.join(work, "linked.apk")
    run(tool("aapt2"), "compile", "--dir", os.path.join(ANDROID, "res"), "-o", compiled)
    major, minor, patch = (int(x) for x in __version__.split("."))
    run(tool("aapt2"), "link", "-o", linked, "-I", tool("android.jar"),
        "--manifest", os.path.join(ANDROID, "AndroidManifest.xml"),
        "--min-sdk-version", MIN_SDK, "--target-sdk-version", TARGET_SDK,
        "--version-code", major * 10000 + minor * 100 + patch, "--version-name", __version__,
        "-A", os.path.join(ANDROID, "www"), compiled)
    with zipfile.ZipFile(linked, "a") as apk:
        apk.write(os.path.join(work, "dex", "classes.dex"), "classes.dex",
                  compress_type=zipfile.ZIP_DEFLATED)

    aligned = os.path.join(work, "aligned.apk")
    run(tool("zipalign"), "-f", "4", linked, aligned,
        env=dict(os.environ, LD_LIBRARY_PATH=TOOLS))
    store, password_file = signing_key(keytool)
    os.makedirs(os.path.join(ROOT, "release"), exist_ok=True)
    final = os.path.join(ROOT, "release", "crypto-scanner-%s.apk" % __version__)
    run(java, "-jar", tool("apksigner.jar"), "sign", "--ks", store, "--ks-key-alias", "app",
        "--ks-pass", "file:" + password_file, "--min-sdk-version", MIN_SDK,
        "--v4-signing-enabled", "false", "--out", final, aligned)
    run(java, "-jar", tool("apksigner.jar"), "verify", "--verbose", "--print-certs", final)
    print("\nOK %s (%d bytes)\nsha256 %s" % (final, os.path.getsize(final), sha256(final)))


if __name__ == "__main__":
    main()
