# -*- coding: utf-8 -*-
"""
درایور ELM327 (دستورات AT و پروتکل SAE J1979).

این ماژول فقط با یک شیء transport کار می‌کند و کاملاً مستقل از UI است.
پاسخ‌ها هم به‌صورت خطوط خام و هم به‌صورت بایت‌های هگز خالی از فاصله برگردانده
می‌شوند تا هم‌زمان با آداپتورهای با فاصله (ATS1) و بدون فاصله (ATS0) کار کند.
"""
import re
import time

from obd_transport import TransportError


class ElmError(Exception):
    """خطا در ارتباط یا پاسخ آداپتور"""


class ElmNoData(ElmError):
    """آداپتور پاسخ داده اما دیتای فقط‌خواندنی وجود ندارد (مثلاًNO DATA)"""


ERROR_MARKERS = (
    "NO DATA", "STOPPED", "ERROR", "UNABLE TO CONNECT",
    "BUS INIT: ERROR", "CAN ERROR", "BUFFER FULL", "DATA ERROR",
)

NOISE_MARKERS = ("SEARCHING", "BUS INIT:", "AUTO,", "AUTO ")


def _clean_lines(raw):
    text = raw.decode("ascii", errors="replace").replace("\r", "\n")
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or line == ">":
            continue
        lines.append(line)
    return lines


def hex_bytes_from_lines(lines, prefix):
    """
    استخراج بایت‌های داده از خطوط پاسخ ELM327.
    prefix رشتهٔ هگز بدون فاصله است (مثلاً '41' یا '43').
    فقط خطوطی که با prefix شروع شوند پردازش می‌شوند و بایت‌های حاشیه‌ای
    (مانند 00 pruning CAN) نادیده گرفته می‌شوند.
    """
    prefix = prefix.upper().replace(" ", "")
    out = []
    for line in lines:
        compact = re.sub(r"[^0-9A-Fa-f]", "", line).upper()
        if not compact.startswith(prefix):
            continue
        payload = compact[len(prefix):]
        if len(payload) % 2:
            payload = payload[:-1]
        try:
            out.append(bytes.fromhex(payload))
        except ValueError:
            continue
    return out


class Elm327(object):
    def __init__(self, transport, timeout=2.5, logger=None):
        self.transport = transport
        self.timeout = timeout
        self.logger = logger
        self.connected = False
        self.adapter_info = ""
        self.protocol = ""
        self._last_raw = ""

    def _log(self, direction, text):
        if self.logger:
            try:
                self.logger(direction, text)
            except Exception:
                pass

    def _drain(self, wait=0.12):
        try:
            leftover = self.transport.read_bytes(wait)
            if leftover:
                self._log("<", leftover.decode("ascii", errors="replace"))
        except Exception:
            pass

    def _read_until_prompt(self, timeout):
        deadline = time.monotonic() + timeout
        buf = bytearray()
        while time.monotonic() < deadline:
            left = deadline - time.monotonic()
            try:
                chunk = self.transport.read_bytes(max(0.05, left))
            except TransportError as e:
                raise ElmError(str(e))
            if not chunk:
                break
            buf.extend(chunk)
            if b">" in buf:
                break
        return bytes(buf)

    def command(self, cmd, timeout=None, check_error=True, retries=1):
        """ارسال یک دستور و برگرداندن خطوط پاسخ پاک‌سازی‌شده."""
        if not self.connected:
            raise ElmError("اتصال برقرار نیست")
        timeout = timeout or self.timeout
        cmd = cmd.strip().upper()
        last_lines = []
        for attempt in range(max(1, retries)):
            self._drain(0.06)
            self._log(">", cmd)
            try:
                self.transport.write_bytes((cmd + "\r").encode("ascii"))
            except TransportError as e:
                raise ElmError(str(e))
            raw = self._read_until_prompt(timeout)
            if raw:
                self._log("<", raw.decode("ascii", errors="replace"))
            lines = _clean_lines(raw)
            # حذف اکوی دستور در صورت روشن‌بودن ATE0 روی برخی کپی‌ها
            if lines and lines[0].replace(" ", "").upper() == cmd.replace(" ", ""):
                lines = lines[1:]
            lines = [l for l in lines
                     if not any(m in l.upper() for m in NOISE_MARKERS)]
            last_lines = lines
            joined = " ".join(lines).upper()
            if ">" in raw.decode("ascii", errors="replace") or lines:
                break
        if check_error:
            joined = " ".join(last_lines).upper()
            if "UNABLE TO CONNECT" in joined or "CAN ERROR" in joined:
                raise ElmError("آداپتور نتوانست با خودرو ارتباط برقرار کند "
                               "(ECU پاسخ نداد؛ کلید را ON کنید و پروتکل ارتباطی را بررسی کنید)")
            if "NO DATA" in joined:
                raise ElmNoData("دیتایی برای این درخواست دریافت نشد (NO DATA)")
            if any(m in joined for m in ("STOPPED", "ERROR")):
                raise ElmError("پاسخ آداپتور: %s" % " | ".join(last_lines))
        return last_lines

    def query(self, cmd, prefix, timeout=None, check_error=True, retries=1):
        """برگرداندن لیست بایت‌های داده برای خطوطی با پیشوند مشخص."""
        lines = self.command(cmd, timeout=timeout, check_error=check_error, retries=retries)
        return hex_bytes_from_lines(lines, prefix)

    def connect(self):
        if self.connected:
            return
        try:
            self.transport.open()
            self.connected = True
        except TransportError as e:
            raise ElmError(str(e))
        try:
            # ریست کامل؛ برخی کپی‌ها قبل از پاسخ، بوت‌لودر چاپ می‌کنند
            lines = self.command("ATZ", timeout=3.5, check_error=False)
            self._last_raw = " | ".join(lines)
            if not any("ELM" in l.upper() or "V" in l.upper() for l in lines):
                raise ElmError("پاسخ معتبری از ELM327 دریافت نشد. "
                               "آداپتور را روشن/خاموش کرده و دوباره تلاش کنید.")
            for at in ("ATE0", "ATL0", "ATH0", "ATAT1", "ATST32", "ATCAF1"):
                self.command(at, timeout=1.5, check_error=False)
            # ATSP0 = تشخیص خودکار پروتکل؛ ارسال 0100 جستجو را آغاز می‌کند
            self.command("ATSP0", timeout=1.5, check_error=False)
            try:
                self.query("0100", "41", timeout=4.0, retries=2)
            except ElmNoData:
                raise ElmError("خودرو به درخواست OBD-II پاسخ نداد (NO DATA). "
                               "مطمئن شوید موتور روشن است و آداپتور با خودرو سازگار است.")
            try:
                info = self.command("ATI", timeout=1.5, check_error=False)
                self.adapter_info = " | ".join(info)
            except ElmError:
                self.adapter_info = ""
            try:
                prot = self.command("ATDPN", timeout=1.5, check_error=False)
                self.protocol = " ".join(prot)
            except ElmError:
                self.protocol = ""
            self.connected = True
        except ElmError:
            self.close()
            raise

    def close(self):
        self.connected = False
        try:
            self.transport.close()
        except Exception:
            pass
