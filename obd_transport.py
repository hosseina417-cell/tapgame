# -*- coding: utf-8 -*-
"""
لایهٔ انتقال برای دیاگ خودرو (ELM327).

دو مسیر واقعی پشتیبانی می‌شود:
  1) بلوتوث کلاسیک (RFCOMM / SPP) از طریق Android Java API با pyjnius
  2) Wi-Fi / TCP (معمولاً پورت 35000 یا 23)

تمام خواندن/نوشتن روی رشتهٔ پس‌زمینه انجام می‌شود و فراخوانی‌های این ماژول
هیچ‌گونه وابستگی به Kivy ندارند تا بتوان آن‌ها را مستقل تست کرد.
"""
import socket
import time

SPP_UUID = "00001101-0000-1000-8000-00805F9B34FB"


class TransportError(Exception):
    """خطای ارتباط با آداپتور ELM327"""


class BaseTransport(object):
    name = "base"

    def open(self):
        raise NotImplementedError

    def close(self):
        raise NotImplementedError

    def read_bytes(self, timeout=2.0):
        raise NotImplementedError

    def write_bytes(self, data):
        raise NotImplementedError


class TcpTransport(BaseTransport):
    """اتصال به آداپتور ELM327 Wi-Fi (TCP)."""

    name = "wifi"

    def __init__(self, host, port=35000):
        self.host = str(host).strip()
        self.port = int(port)
        self._sock = None

    def open(self):
        if not self.host:
            raise TransportError("آدرس IP آداپتور را وارد کنید")
        try:
            s = socket.create_connection((self.host, self.port), timeout=6.0)
        except Exception as e:
            raise TransportError("اتصال به %s:%s ناموفق بود: %s" % (self.host, self.port, e))
        s.settimeout(0.2)
        try:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except Exception:
            pass
        self._sock = s

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None

    def read_bytes(self, timeout=2.0):
        if self._sock is None:
            raise TransportError("اتصال برقرار نیست")
        deadline = time.monotonic() + timeout
        out = bytearray()
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            self._sock.settimeout(min(left, 0.2))
            try:
                chunk = self._sock.recv(1024)
            except socket.timeout:
                continue
            except Exception as e:
                raise TransportError("خطای خواندن از شبکه: %s" % e)
            if not chunk:
                raise TransportError("اتصال توسط آداپتور بسته شد")
            out.extend(chunk)
            if b">" in out:
                break
        return bytes(out)

    def write_bytes(self, data):
        if self._sock is None:
            raise TransportError("اتصال برقرار نیست")
        try:
            self._sock.sendall(data)
        except Exception as e:
            raise TransportError("خطای ارسال به شبکه: %s" % e)


def is_android():
    try:
        from kivy.utils import platform
        return platform == "android"
    except Exception:
        try:
            import android
            return True
        except Exception:
            return False


def android_permissions():
    """درخواست مجوزهای لازم برای بلوتوث (با توجه به نسخهٔ اندروید)."""
    try:
        from android.permissions import request_permissions, Permission, check_permission
    except Exception:
        return False, "این قابلیت فقط روی اندروید در دسترس است"
    perms = [Permission.BLUETOOTH, Permission.BLUETOOTH_ADMIN,
             Permission.ACCESS_FINE_LOCATION, Permission.ACCESS_COARSE_LOCATION]
    try:
        api = _android_api()
        if api >= 31:
            # اندروید ۱۲ به بالا: اتصال به دستگاه جفت‌شده فقط به BLUETOOTH_CONNECT نیاز دارد
            perms = [Permission.BLUETOOTH_CONNECT]
    except Exception:
        pass
    missing = [p for p in perms if not check_permission(p)]
    if missing:
        request_permissions(missing)
    return True, ""


def _android_api():
    from jnius import autoclass
    return autoclass("android.os.Build$VERSION").SDK_INT


def is_bluetooth_enabled():
    try:
        from jnius import autoclass
        adapter = autoclass("android.bluetooth.BluetoothAdapter").getDefaultAdapter()
        return adapter is not None and bool(adapter.isEnabled())
    except Exception:
        return False


def enable_bluetooth():
    try:
        from jnius import autoclass
        adapter = autoclass("android.bluetooth.BluetoothAdapter").getDefaultAdapter()
        if adapter is None:
            return False, "دستگاه دارای بلوتوث نیست"
        if bool(adapter.isEnabled()):
            return True, ""
        if _android_api() >= 31:
            return False, "بلوتوث را از تنظیمات گوشی روشن کنید"
        ok = bool(adapter.enable())
        return ok, "" if ok else "امکان روشن‌کردن خودکار بلوتوث وجود ندارد"
    except Exception as e:
        return False, "خطا در روشن‌کردن بلوتوث: %s" % e


def list_paired_devices():
    """فهرست دستگاه‌های جفت‌شدهٔ بلوتوث به‌صورت لیست (name, address)."""
    try:
        from jnius import autoclass
        adapter = autoclass("android.bluetooth.BluetoothAdapter").getDefaultAdapter()
        if adapter is None:
            return [], "دستگاه دارای بلوتوث نیست"
        if not bool(adapter.isEnabled()):
            return [], "بلوتوث خاموش است؛ آن را روشن کنید"
        bonded = adapter.getBondedDevices()
        result = []
        for dev in bonded.toArray():
            try:
                name = str(dev.getName()) or str(dev.getAddress())
                addr = str(dev.getAddress())
                result.append((name, addr))
            except Exception:
                continue
        result.sort(key=lambda x: x[0].lower())
        return result, ""
    except Exception as e:
        return [], "خطا در خواندن دستگاه‌های جفت‌شده: %s" % e


class BluetoothTransport(BaseTransport):
    """اتصال RFCOMM/SPP به آداپتور ELM327 بلوتوث روی اندروید."""

    name = "bluetooth"

    def __init__(self, address):
        self.address = str(address).strip().upper()
        self._sock = None
        self._inp = None
        self._out = None

    def open(self):
        if not self.address:
            raise TransportError("آدرس MAC دستگاه را وارد کنید")
        try:
            from jnius import autoclass, jarray
        except Exception:
            raise TransportError("اتصال بلوتوث فقط روی اندروید پشتیبانی می‌شود")
        try:
            adapter = autoclass("android.bluetooth.BluetoothAdapter").getDefaultAdapter()
            if adapter is None:
                raise TransportError("دستگاه دارای بلوتوث نیست")
            if not bool(adapter.isEnabled()):
                raise TransportError("بلوتوث خاموش است؛ آن را روشن کنید")
            device = adapter.getRemoteDevice(self.address)
            sock = device.createRfcommSocketToServiceRecord(
                autoclass("java.util.UUID").fromString(SPP_UUID)
            )
            try:
                adapter.cancelDiscovery()
            except Exception:
                pass
            sock.connect()
            self._sock = sock
            self._inp = sock.getInputStream()
            self._out = sock.getOutputStream()
            self._jarray = jarray
        except TransportError:
            raise
        except Exception as e:
            raise TransportError(
                "اتصال بلوتوث به %s ناموفق بود: %s\n"
                "مطمئن شوید دستگاه جفت‌شده است و آداپتور روشن است." % (self.address, e)
            )

    def close(self):
        for attr in ("_inp", "_out", "_sock"):
            obj = getattr(self, attr, None)
            if obj is not None:
                try:
                    obj.close()
                except Exception:
                    pass
                setattr(self, attr, None)

    def read_bytes(self, timeout=2.0):
        if self._inp is None:
            raise TransportError("اتصال برقرار نیست")
        start = time.monotonic()
        deadline = start + timeout
        out = bytearray()
        while time.monotonic() < deadline:
            try:
                available = int(self._inp.available())
            except Exception as e:
                raise TransportError("خطای خواندن از بلوتوث: %s" % e)
            if available > 0:
                buf = self._jarray("b")(min(available, 1024))
                n = int(self._inp.read(buf))
                if n <= 0:
                    break
                for byte in buf[:n]:
                    out.append(byte & 0xFF)
                if b">" in out:
                    break
                deadline = min(time.monotonic() + timeout, start + timeout * 4)
            else:
                time.sleep(0.01)
        return bytes(out)

    def write_bytes(self, data):
        if self._out is None:
            raise TransportError("اتصال برقرار نیست")
        try:
            arr = self._jarray("b")(list(data))
            self._out.write(arr)
            self._out.flush()
        except Exception as e:
            raise TransportError("خطای ارسال به بلوتوث: %s" % e)
