# -*- coding: utf-8 -*-
"""
لایهٔ پروتکل SAE J1979 (OBD-II):
  - تعریف و رمزگشایی PIDهای استاندارد (Mode 01)
  - کشف PIDهای پشتیبانی‌شده توسط خودرو (0100، 0120، ...)
  - خواندن و پاک‌کردن کدهای خطا (Mode 03 / 07 / 0A / 04)
  - شماره شناسایی خودرو VIN (Mode 09 PID 02)
  - فریم یخ‌زده (Mode 02)
  - بانک کدهای خطا با توضیح فارسی

همهٔ توابع مستقل از Kivy بوده و با یک شیء Elm327 کار می‌کنند.
"""
from elm327 import ElmError, ElmNoData


# ---------------------------------------------------------------------------
# رمزگشاهای PID
# ---------------------------------------------------------------------------
def _pct(b):
    return round(b[0] * 100.0 / 255.0, 1)


def _trim(b):
    return round((b[0] - 128) * 100.0 / 128.0, 1)


def _temp(b):
    return b[0] - 40


def _u16(b):
    return b[0] * 256 + b[1]


def decode_0101(b):
    """MIL، تعداد خطاهای ذخیره‌شده و وضعیت آمادگی سنجش آلایندگی."""
    a = b[0]
    b1 = b[1] if len(b) > 1 else 0
    b2 = b[2] if len(b) > 2 else 0
    b3 = b[3] if len(b) > 3 else 0
    monitors = [
        ("احتراق ناقص (Misfire)", b1, 7),
        ("سیستم سوخت", b1, 6),
        ("قطعات موتور", b1, 5),
        ("کاتالیزور", b2, 7),
        ("سیستم تبخیر سوخت (EVAP)", b2, 6),
        ("حسگر اکسیژن", b2, 5),
        ("EGR", b3, 7),
    ]
    readiness = []
    for name, byte, bit in monitors:
        supported = bool(byte & (1 << bit))
        if not supported:
            status = "پشتیبانی نمی‌شود"
        elif byte & (1 << (bit - 4)):
            status = "تکمیل شده"
        else:
            status = "تکمیل نشده"
        readiness.append((name, status))
    return {
        "mil": bool(a & 0x80),
        "dtc_count": a & 0x7F,
        "readiness": readiness,
    }


FUEL_SYSTEMS = {
    1: "تزریق باز (Open Loop)",
    2: "تزریق بسته (Closed Loop)",
    3: "تزریق باز به‌علت عیب",
    4: "تزریق بسته، سیستم تنظیم سوخت معیوب",
    5: "تزریق باز، تأخیر در گرم‌شدن",
    6: "تزریق بسته، کاهش توان",
    7: "تزریق باز، کاهش توان",
    8: "تزریق بسته، خطای سنسور جریان هوا",
    9: "تزریق باز، خطای سنسور جریان هوا",
    10: "تزریق باز، خطای سنسور دما",
    11: "تزریق بسته، خطای سنسور دما",
    12: "تزریق باز، خطای سنسور اکسیژن",
    13: "تزریق بسته، خطای سنسور اکسیژن",
    14: "تزریق باز، خطای سنسور موقعیت دریچه گاز",
    15: "تزریق بسته، خطای سنسور موقعیت دریچه گاز",
}

OBD_STANDARDS = {
    1: "OBD-II (CARB)",
    2: "OBD",
    3: "OBD-II (EPA)",
    4: "OBD-II",
    5: "OBD-II / OBD",
    6: "OBD-II / EPA",
    7: "OBD-II / CARB",
    8: "OBD-II / CARB + EPA",
    9: "OBD-II Heavy Duty",
}

FUEL_TYPES = {
    1: "بنزین", 2: "دیزل", 3: "گاز طبیعی (CNG)", 4: "پروپان (LPG)",
    5: "اتانول", 6: "متانول", 7: "گازوئیل/بنزین ترکیبی",
    8: "برقی", 9: "هیبرید بنزینی", 10: "هیبرید دیزلی",
    11: "هیبرید برقی", 12: "هیدروژن",
}


def decode_fuel_system(b):
    a = b[0]
    bank1 = FUEL_SYSTEMS.get(a & 0x0F, "نامشخص (%d)" % (a & 0x0F))
    bank2 = FUEL_SYSTEMS.get((a >> 4) & 0x0F, "")
    return bank1 if not bank2 or bank2 == bank1 else "%s / %s" % (bank1, bank2)


def decode_obd_standard(b):
    return OBD_STANDARDS.get(b[0], "استاندارد نامشخص (%d)" % b[0])


def decode_fuel_type(b):
    return FUEL_TYPES.get(b[0], "نامشخص (%d)" % b[0])


def decode_air_status(b):
    return {0: "وضعیت عادی", 1: "تزریق هوای ثانویه در مسیر ورودی", 2: "تزریق هوای ثانویه فعال"}.get(
        b[0], "نامشخص (%d)" % b[0])


def decode_o2_location(b):
    return "حسگر اکسیژن %d" % (b[0] % 2 + 1) if b[0] < 8 else "نامشخص"


# PID -> (نام فارسی, نام انگلیسی, تعداد بایت, واحد, رمزگشا)
# تعداد بایت برای PIDهای طول‌متغیر برابر 0 است.
PID_DEFS = {
    0x01: ("وضعیت چراغ چک و آمادگی", "MIL & Readiness", 4, "", decode_0101),
    0x03: ("سیستم سوخت", "Fuel System Status", 1, "", decode_fuel_system),
    0x04: ("بار موتور", "Calculated Engine Load", 1, "%", lambda b: _pct(b)),
    0x05: ("دمای مایع خنک‌کننده", "Engine Coolant Temperature", 1, "°C", _temp),
    0x06: ("تنظیم کوتاه‌مدت سوخت (بانک ۱)", "Short Term Fuel Trim B1", 1, "%", _trim),
    0x07: ("تنظیم بلندمدت سوخت (بانک ۱)", "Long Term Fuel Trim B1", 1, "%", _trim),
    0x08: ("تنظیم کوتاه‌مدت سوخت (بانک ۲)", "Short Term Fuel Trim B2", 1, "%", _trim),
    0x09: ("تنظیم بلندمدت سوخت (بانک ۲)", "Long Term Fuel Trim B2", 1, "%", _trim),
    0x0B: ("فشار مانیفولد (MAP)", "Manifold Absolute Pressure", 1, "kPa", lambda b: b[0]),
    0x0C: ("دور موتور (RPM)", "Engine RPM", 2, "rpm", lambda b: round(_u16(b) / 4.0, 1)),
    0x0D: ("سرعت خودرو", "Vehicle Speed", 1, "km/h", lambda b: b[0]),
    0x0E: ("پیشروی جرقه", "Timing Advance", 1, "°", lambda b: round(b[0] / 2.0 - 64, 1)),
    0x0F: ("دمای هوای ورودی", "Intake Air Temperature", 1, "°C", _temp),
    0x10: ("جریان هوای جرمی (MAF)", "Mass Air Flow", 2, "g/s", lambda b: round(_u16(b) / 100.0, 2)),
    0x11: ("موقعیت دریچه گاز", "Throttle Position", 1, "%", lambda b: _pct(b)),
    0x12: ("وضعیت هوای ثانویه", "Secondary Air Status", 1, "", decode_air_status),
    0x13: ("محل حسگر اکسیژن", "Oxygen Sensor Location", 1, "", decode_o2_location),
    0x14: ("ولتاژ حسگر اکسیژن ۱", "O2 Sensor 1 Voltage", 2, "V", lambda b: round(b[0] / 200.0, 3)),
    0x15: ("ولتاژ حسگر اکسیژن ۲", "O2 Sensor 2 Voltage", 2, "V", lambda b: round(b[0] / 200.0, 3)),
    0x16: ("ولتاژ حسگر اکسیژن ۳", "O2 Sensor 3 Voltage", 2, "V", lambda b: round(b[0] / 200.0, 3)),
    0x17: ("ولتاژ حسگر اکسیژن ۴", "O2 Sensor 4 Voltage", 2, "V", lambda b: round(b[0] / 200.0, 3)),
    0x18: ("ولتاژ حسگر اکسیژن ۵", "O2 Sensor 5 Voltage", 2, "V", lambda b: round(b[0] / 200.0, 3)),
    0x19: ("ولتاژ حسگر اکسیژن ۶", "O2 Sensor 6 Voltage", 2, "V", lambda b: round(b[0] / 200.0, 3)),
    0x1C: ("استاندارد OBD", "OBD Standard", 1, "", decode_obd_standard),
    0x1F: ("زمان روشن‌بودن موتور", "Engine Running Time", 2, "s", _u16),
    0x21: ("مسافت با چراغ چک روشن", "Distance Traveled with MIL", 2, "km", _u16),
    0x22: ("فشار ریل سوخت", "Fuel Rail Pressure", 2, "kPa", lambda b: round(_u16(b) * 0.079, 1)),
    0x23: ("فشار ریل سوخت (نسبی)", "Fuel Rail Gauge Pressure", 2, "kPa",
           lambda b: round(_u16(b) * 0.079 - 101.325, 1)),
    0x2C: ("دستور EGR", "Commanded EGR", 1, "%", lambda b: _pct(b)),
    0x2D: ("خطای EGR", "EGR Error", 1, "%", _trim),
    0x2E: ("دستور پاک‌سازی EVAP", "Commanded Evaporative Purge", 1, "%", lambda b: _pct(b)),
    0x2F: ("میزان سوخت باک", "Fuel Level", 1, "%", lambda b: _pct(b)),
    0x30: ("تعداد گرم‌شدن از پاک‌سازی خطاها", "Warm-ups Since DTC Clear", 1, "", lambda b: b[0]),
    0x31: ("مسافت از پاک‌سازی خطاها", "Distance Since DTC Clear", 2, "km", _u16),
    0x32: ("فشار بخار سیستم EVAP", "Evap Vapor Pressure", 2, "Pa",
           lambda b: round(_u16(b) / 4.0 - 8192.0, 1)),
    0x33: ("فشار اتمسفریک", "Barometric Pressure", 1, "kPa", lambda b: b[0]),
    0x34: ("موقعیت مطلق دریچه گاز B", "Absolute Throttle Position B", 1, "%", lambda b: _pct(b)),
    0x35: ("موقعیت مطلق پدال گاز", "Absolute Accelerator Pedal Position", 1, "%", lambda b: _pct(b)),
    0x3C: ("دمای کاتالیزور بانک ۱", "Catalyst Temperature B1", 2, "°C",
           lambda b: round(_u16(b) / 10.0 - 40, 1)),
    0x3D: ("دمای کاتالیزور بانک ۲", "Catalyst Temperature B2", 2, "°C",
           lambda b: round(_u16(b) / 10.0 - 40, 1)),
    0x42: ("ولتاژ واحد کنترل (ECU)", "Control Module Voltage", 2, "V",
           lambda b: round(_u16(b) / 1000.0, 3)),
    0x43: ("بار مطلق موتور", "Absolute Load Value", 2, "%",
           lambda b: round(_u16(b) * 100.0 / 255.0, 1)),
    0x44: ("نسبت سوخت به هوای فرمانی", "Commanded Air-Fuel Equivalence Ratio", 2, "",
           lambda b: round(_u16(b) / 32768.0, 3)),
    0x45: ("موقعیت نسبی دریچه گاز", "Relative Throttle Position", 1, "%", lambda b: _pct(b)),
    0x46: ("دمای هوای محیط", "Ambient Air Temperature", 1, "°C", _temp),
    0x47: ("موقعیت مطلق دریچه گاز B", "Absolute Throttle Position B", 1, "%", lambda b: _pct(b)),
    0x48: ("موقعیت مطلق پدال گاز B", "Absolute Accelerator Pedal Position B", 1, "%", lambda b: _pct(b)),
    0x49: ("موقعیت پدال گاز D", "Accelerator Pedal Position D", 1, "%", lambda b: _pct(b)),
    0x4A: ("موقعیت پدال گاز E", "Accelerator Pedal Position E", 1, "%", lambda b: _pct(b)),
    0x4C: ("دستور عملگر دریچه گاز", "Commanded Throttle Actuator", 1, "%", lambda b: _pct(b)),
    0x51: ("نوع سوخت", "Fuel Type", 1, "", decode_fuel_type),
    0x52: ("درصد اتانول در سوخت", "Ethanol Fuel Percentage", 1, "%", lambda b: _pct(b)),
    0x53: ("فشار مطلق بخار EVAP", "Absolute Evap System Vapor Pressure", 2, "kPa",
           lambda b: round(_u16(b) / 200.0, 3)),
    0x59: ("فشار مطلق ریل سوخت", "Fuel Rail Pressure (absolute)", 2, "kPa",
           lambda b: _u16(b) * 10),
    0x5B: ("عمر باتری هیبرید", "Hybrid Battery Pack Remaining Life", 1, "%", lambda b: _pct(b)),
    0x5C: ("دمای روغن موتور", "Engine Oil Temperature", 1, "°C", _temp),
    0x5E: ("مصرف لحظه‌ای سوخت", "Engine Fuel Rate", 2, "L/h", lambda b: round(_u16(b) / 20.0, 2)),
    0x62: ("ولتاژ باتری سیستم", "Battery Voltage", 2, "V", lambda b: round(_u16(b) / 1000.0, 3)),
}

# PIDهایی که در صفحهٔ زنده نمایش داده می‌شوند (به ترتیب اهمیت)
DASHBOARD_PIDS = (
    0x0C, 0x0D, 0x05, 0x04, 0x0F, 0x10, 0x11, 0x0B,
    0x06, 0x07, 0x0E, 0x1F, 0x42, 0x2F, 0x5C, 0x5E,
    0x21, 0x31, 0x22, 0x45, 0x14, 0x3C, 0x33, 0x03,
    0x1C, 0x51, 0x52, 0x46, 0x2C, 0x2E, 0x43, 0x44,
)

SUPPORT_BLOCKS = (0x00, 0x20, 0x40, 0x60, 0x80, 0xA0, 0xC0, 0xE0)


def format_pid(pid, value):
    """تبدیل مقدار رمزگشایی‌شده به رشتهٔ قابل نمایش فارسی."""
    spec = PID_DEFS.get(pid)
    if spec is None:
        return str(value)
    unit = spec[3]
    if isinstance(value, dict):
        if "mil" in value:
            mil = "روشن" if value["mil"] else "خاموش"
            return "چراغ چک: %s  |  تعداد خطا: %d" % (mil, value["dtc_count"])
        return str(value)
    if isinstance(value, float):
        return ("%g %s" % (value, unit)).strip()
    if unit and isinstance(value, (int,)):
        return "%s %s" % (value, unit)
    return str(value)


def discover_supported_pids(elm):
    """کشف PIDهای پشتیبانی‌شده با پرسیدن بیت‌مپ‌های 0100، 0120، ..."""
    supported = set()
    for base in SUPPORT_BLOCKS:
        try:
            payloads = elm.query("01%02X" % base, "41%02X" % base, timeout=2.0, check_error=False)
        except ElmError:
            break
        if not payloads or len(payloads[0]) < 4:
            break
        bits = int.from_bytes(payloads[0][:4], "big")
        for i in range(32):
            if bits & (1 << (31 - i)):
                pid = base + 1 + i
                if pid <= 0xFF:
                    supported.add(pid)
        # بیت آخر هر بلوک نشان می‌دهد بلوک بعدی وجود دارد یا خیر
        if base != 0x00 and not (bits & 1):
            break
    return supported


def read_pid(elm, pid):
    """خواندن و رمزگشایی یک PID از Mode 01."""
    spec = PID_DEFS.get(pid)
    if spec is None:
        return None
    payloads = elm.query("01%02X" % pid, "41%02X" % pid, timeout=2.0, retries=2)
    if not payloads:
        return None
    data = payloads[0]
    n = spec[2]
    if n and len(data) < n:
        return None
    return spec[4](data[:n] if n else data)


def read_dashboard(elm, supported_pids):
    """خواندن PIDهای صفحهٔ زنده؛ خطای تک‌تک PIDها بقیه را متوقف نمی‌کند."""
    values, errors = {}, {}
    for pid in DASHBOARD_PIDS:
        if supported_pids and pid not in supported_pids:
            continue
        try:
            v = read_pid(elm, pid)
            if v is not None:
                values[pid] = v
        except ElmError as e:
            errors[pid] = str(e)
    return values, errors


# ---------------------------------------------------------------------------
# کدهای خطا (DTC)
# ---------------------------------------------------------------------------
DTC_SYSTEMS = {"P": "پیشرانه و انتقال قدرت", "C": "شاسی", "B": "بدنه",
               "U": "شبکه ارتباطی خودرو"}
DTC_GROUPS = {
    "P0": "کد استاندارد SAE مربوط به پیشرانه / انتقال قدرت",
    "P1": "کد اختصاصی سازنده خودرو (پیشرانه)",
    "P2": "کد استاندارد SAE مربوط به پیشرانه / انتقال قدرت",
    "P3": "کد اختصاصی سازنده یا آینده (پیشرانه)",
    "C0": "کد استاندارد SAE مربوط به شاسی",
    "C1": "کد اختصاصی سازنده (شاسی)",
    "B0": "کد استاندارد SAE مربوط به بدنه",
    "B1": "کد اختصاصی سازنده (بدنه)",
    "U0": "کد استاندارد SAE مربوط به ارتباطات درونی خودرو",
    "U1": "کد اختصاصی سازنده (ارتباطات)",
}

DTC_DB = {
    # سنسورهای جریان هوا، دما و فشار
    "P0100": "مدار سنسور جریان هوای جرمی (MAF) — ورودی نامعتبر",
    "P0101": "محدوده/عملکرد سنسور جریان هوای جرمی (MAF)",
    "P0102": "ورودی پایین مدار سنسور جریان هوای جرمی (MAF)",
    "P0103": "ورودی بالای مدار سنسور جریان هوای جرمی (MAF)",
    "P0105": "مدار سنسور فشار مطلق مانیفولد (MAP)",
    "P0106": "محدوده/عملکرد سنسور فشار مانیفولد (MAP)",
    "P0107": "ورودی پایین سنسور فشار مانیفولد (MAP)",
    "P0108": "ورودی بالای سنسور فشار مانیفولد (MAP)",
    "P0109": "مدار سنسور دمای هوای ورودی (IAT)",
    "P0110": "مدار سنسور دمای هوای ورودی (IAT) — نقص",
    "P0112": "ورودی پایین سنسور دمای هوای ورودی (IAT)",
    "P0113": "ورودی بالای سنسور دمای هوای ورودی (IAT)",
    "P0115": "نقص مدار سنسور دمای مایع خنک‌کننده موتور (ECT)",
    "P0116": "محدوده/عملکرد سنسور دمای مایع خنک‌کننده (ECT)",
    "P0117": "ورودی پایین سنسور دمای مایع خنک‌کننده (ECT)",
    "P0118": "ورودی بالای سنسور دمای مایع خنک‌کننده (ECT)",
    "P0120": "نقص مدار سنسور موقعیت دریچه گاز (TPS)",
    "P0121": "محدوده/عملکرد سنسور موقعیت دریچه گاز (TPS)",
    "P0122": "ورودی پایین سنسور موقعیت دریچه گاز (TPS)",
    "P0123": "ورودی بالای سنسور موقعیت دریچه گاز (TPS)",
    "P0125": "دمای خنک‌کننده ناکافی برای تزریق بسته",
    "P0128": "دمای مایع خنک‌کننده پایین‌تر از حد انتظار (ترموستات)",
    # سوخت و تزریق
    "P0170": "نقص تنظیم سوخت (بانک ۱)",
    "P0171": "مخلوط سوخت خیلی رقیق (بانک ۱)",
    "P0172": "مخلوط سوخت خیلی غنی (بانک ۱)",
    "P0173": "نقص تنظیم سوخت (بانک ۲)",
    "P0174": "مخلوط سوخت خیلی رقیق (بانک ۲)",
    "P0175": "مخلوط سوخت خیلی غنی (بانک ۲)",
    "P0200": "نقص مدار انژکتورهای سوخت",
    "P0201": "نقص مدار انژکتور سیلندر ۱",
    "P0202": "نقص مدار انژکتور سیلندر ۲",
    "P0203": "نقص مدار انژکتور سیلندر ۳",
    "P0204": "نقص مدار انژکتور سیلندر ۴",
    "P0219": "دور موتور بیش از حد مجاز (Over Revolution)",
    "P0220": "نقص مدار سنسور موقعیت دریچه گاز B",
    "P0222": "ورودی پایین سنسور موقعیت دریچه گاز B",
    "P0223": "ورودی بالای سنسور موقعیت دریچه گاز B",
    "P0230": "نقص مدار پمپ سوخت اصلی",
    "P0231": "ولتاژ پایین مدار پمپ سوخت",
    "P0232": "ولتاژ بالای مدار پمپ سوخت",
    "P0234": "فشار توربو بیش از حد مجاز (Overboost)",
    # احتراق ناقص
    "P0300": "احتراق ناقص تصادفی در چند سیلندر",
    "P0301": "احتراق ناقص سیلندر ۱",
    "P0302": "احتراق ناقص سیلندر ۲",
    "P0303": "احتراق ناقص سیلندر ۳",
    "P0304": "احتراق ناقص سیلندر ۴",
    "P0305": "احتراق ناقص سیلندر ۵",
    "P0306": "احتراق ناقص سیلندر ۶",
    "P0307": "احتراق ناقص سیلندر ۷",
    "P0308": "احتراق ناقص سیلندر ۸",
    "P0316": "احتراق ناقص هنگام روشن‌شدن موتور",
    "P0320": "نقص مدار سنسور دور موتور (Crankshaft Position)",
    "P0325": "نقص مدار سنسور کوبش (Knock Sensor) بانک ۱",
    "P0330": "نقص مدار سنسور کوبش (Knock Sensor) بانک ۲",
    "P0335": "نقص مدار سنسور موقعیت میل‌لنگ (CKP)",
    "P0336": "محدوده/عملکرد سنسور موقعیت میل‌لنگ",
    "P0340": "نقص مدار سنسور موقعیت میل‌سوپاپ (CMP)",
    "P0341": "محدوده/عملکرد سنسور موقعیت میل‌سوپاپ",
    "P0351": "نقص مدار کویل احتراق سیلندر ۱",
    "P0352": "نقص مدار کویل احتراق سیلندر ۲",
    "P0353": "نقص مدار کویل احتراق سیلندر ۳",
    "P0354": "نقص مدار کویل احتراق سیلندر ۴",
    # اکسیژن/کاتالیزور
    "P0130": "نقص مدار سنسور اکسیژن بانک ۱، سنسور ۱",
    "P0131": "ولتاژ پایین سنسور اکسیژن بانک ۱، سنسور ۱",
    "P0132": "ولتاژ بالای سنسور اکسیژن بانک ۱، سنسور ۱",
    "P0133": "پاسخ کند سنسور اکسیژن بانک ۱، سنسور ۱",
    "P0134": "عدم فعالیت سنسور اکسیژن بانک ۱، سنسور ۱",
    "P0135": "نقص مدار گرم‌کن سنسور اکسیژن بانک ۱، سنسور ۱",
    "P0136": "نقص مدار سنسور اکسیژن بانک ۱، سنسور ۲",
    "P0141": "نقص مدار گرم‌کن سنسور اکسیژن بانک ۱، سنسور ۲",
    "P0150": "نقص مدار سنسور اکسیژن بانک ۲، سنسور ۱",
    "P0155": "نقص مدار گرم‌کن سنسور اکسیژن بانک ۲، سنسور ۱",
    "P0161": "نقص مدار گرم‌کن سنسور اکسیژن بانک ۲، سنسور ۲",
    "P0190": "نقص مدار سنسور فشار ریل سوخت",
    "P0191": "محدوده/عملکرد سنسور فشار ریل سوخت",
    "P0192": "ورودی پایین سنسور فشار ریل سوخت",
    "P0193": "ورودی بالای سنسور فشار ریل سوخت",
    "P0420": "بازده پایین سیستم کاتالیزور (بانک ۱)",
    "P0430": "بازده پایین سیستم کاتالیزور (بانک ۲)",
    # EGR و EVAP
    "P0400": "جریان نامناسب سیستم بازگشت گاز اگزوز (EGR)",
    "P0401": "جریان ناکافی EGR",
    "P0402": "جریان بیش از حد EGR",
    "P0403": "نقص مدار کنترل EGR",
    "P0440": "نقص سیستم کنترل تبخیر سوخت (EVAP)",
    "P0441": "جریان پاک‌سازی نادرست سیستم EVAP",
    "P0442": "نشت کوچک در سیستم EVAP",
    "P0443": "نقص مدار شیر برقی پاک‌سازی EVAP",
    "P0446": "عملکرد نادرست شیر تهویه سیستم EVAP",
    "P0452": "ورودی پایین سنسور فشار سیستم EVAP",
    "P0453": "ورودی بالای سنسور فشار سیستم EVAP",
    "P0455": "نشت بزرگ در سیستم EVAP (مثلاً درپوش باک)",
    "P0456": "نشت بسیار کوچک در سیستم EVAP",
    "P0460": "نقص مدار سنسور میزان سوخت باک",
    "P0462": "ورودی پایین سنسور میزان سوخت باک",
    "P0463": "ورودی بالای سنسور میزان سوخت باک",
    # سرعت، دور آرام، برق و ECU
    "P0500": "نقص سنسور سرعت خودرو (VSS)",
    "P0505": "نقص سیستم کنترل دور آرام (IAC)",
    "P0506": "دور آرام کمتر از حد انتظار",
    "P0507": "دور آرام بیشتر از حد انتظار",
    "P0511": "نقص مدار شیر کنترل دور آرام (IAC)",
    "P0550": "نقص مدار سنسور فشار فرمان هیدرولیک",
    "P0560": "ولتاژ نادرست سیستم",
    "P0562": "ولتاژ پایین سیستم (باتری/دینام)",
    "P0563": "ولتاژ بالای سیستم (دینام)",
    "P0600": "نقص ارتباط سریال با واحد کنترل",
    "P0601": "خطای حافظه فقط‌خواندنی واحد کنترل (ECU)",
    "P0605": "خطای حافظه ECU",
    "P0606": "نقص پردازنده واحد کنترل موتور (ECM/PCM)",
    "P0607": "عملکرد غیرطبیعی واحد کنترل",
    "P0685": "نقص مدار رله تغذیه ECM/PCM",
    "P0700": "درخواست روشن‌کردن چراغ چک از سوی واحد کنترل گیربکس (TCM)",
    "P0710": "نقص سنسور دمای روغن گیربکس",
    "P0715": "نقص مدار سنسور سرعت ورودی گیربکس",
    "P0720": "نقص مدار سنسور سرعت خروجی گیربکس",
    "P0730": "نسبت دنده نادرست گیربکس",
    "P0740": "نقص مدار کلاچ قفل‌کننده مبدل گشتاور (TCC)",
    "P0741": "عملکرد نادرست کلاچ قفل‌کننده مبدل گشتاور",
    "P0750": "نقص شیر برقی تعویض دنده A",
    "P0751": "عملکرد شیر برقی تعویض دنده A",
    "P0800": "درخواست روشن‌کردن چراغ چک از سوی واحد کنترل انتقال قدرت",
    "P1101": "ورودی نادرست جریان هوا (سازنده‌های عمومی)",
    "P2002": "بازده پایین فیلتر ذرات دیزل (DPF)",
    "P2191": "مخلوط رقیق در بار بالا (بانک ۱)",
    "P2192": "مخلوط غنی در بار بالا (بانک ۱)",
    "P242F": "انباشت ذرات در فیلتر ذرات دیزل (DPF)",
    "P2509": "ورودی/خروجی ناپایدار تغذیه ECU",
    "P2563": "محدوده/عملکرد سنسور موقعیت توربو",
    "C0035": "نقص مدار سنسور سرعت چرخ جلو چپ (ABS)",
    "C0040": "نقص مدار سنسور سرعت چرخ جلو راست (ABS)",
    "C0045": "نقص مدار سنسور سرعت چرخ عقب چپ (ABS)",
    "C0050": "نقص مدار سنسور سرعت چرخ عقب راست (ABS)",
    "C0060": "نقص مدار شیر هیدرولیک ورودی ABS",
    "C1230": "نقص سنسور سرعت چرخ عقب (ABS)",
    "U0100": "ارتباط قطع‌شده با واحد کنترل موتور (ECM/PCM)",
    "U0101": "ارتباط قطع‌شده با واحد کنترل گیربکس (TCM)",
    "U0121": "ارتباط قطع‌شده با واحد کنترل ABS",
    "U0140": "ارتباط قطع‌شده با واحد کنترل بدنه (BCM)",
    "U0155": "ارتباط قطع‌شده با صفحه نمایش داشبورد (IPC)",
    "U0300": "ناسازگاری نرم‌افزار داخلی واحد کنترل",
}

DTC_LABELS = {0x03: "فعلی", 0x07: "در انتظار", 0x0A: "دائمی"}


def decode_dtc_pair(b1, b2):
    """تبدیل دو بایت کد خطا به رشته‌ای مانند P0301؛ در صورت پَر کردن None."""
    if b1 == 0 and b2 == 0:
        return None
    prefix = "PCBU"[(b1 >> 6) & 0x03]
    return "%s%X%X%X%X" % (prefix, (b1 >> 4) & 0x03, b1 & 0x0F,
                           (b2 >> 4) & 0x0F, b2 & 0x0F)


def parse_dtc_bytes(data):
    """استخراج لیست کدها از بایت‌های پاسخ یک حالت (03/07/0A)."""
    codes = []
    for i in range(0, len(data) - 1, 2):
        code = decode_dtc_pair(data[i], data[i + 1])
        if code:
            codes.append(code)
    return codes


def describe_dtc(code):
    """توضیح فارسی کد خطا؛ برای کدهای ناشناس توضیح صادقانهٔ عمومی."""
    code = code.upper()
    if code in DTC_DB:
        return DTC_DB[code]
    group = code[:2]
    if group in DTC_GROUPS:
        return "%s — %s. تفسیر دقیق بستگی به سازنده و مدل خودرو دارد." % (
            DTC_GROUPS[group], DTC_SYSTEMS.get(code[0], "سیستم خودرو"))
    return "کد تشخیصی ناشناخته؛ برای تفسیر دقیق به منبع رسمی سازنده مراجعه کنید."


def read_dtcs(elm, mode=0x03):
    """خواندن کدهای خطا برای یکی از حالت‌های 03، 07 یا 0A."""
    if mode not in DTC_LABELS:
        raise ValueError("حالت پشتیبانی‌نشده")
    payloads = elm.query("%02X" % mode, "%02X" % (0x40 + mode),
                         timeout=3.0, retries=2)
    codes = []
    for data in payloads:
        codes.extend(parse_dtc_bytes(data))
    # حذف کدهای تکراری با حفظ ترتیب
    seen = set()
    unique = []
    for c in codes:
        if c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


def scan_all_dtcs(elm):
    """خواندن کدهای فعلی، درانتظار و دائمی به همراه وضعیت هر حالت."""
    result = {"codes": [], "status": {}, "errors": {}}
    for mode in (0x03, 0x07, 0x0A):
        label = DTC_LABELS[mode]
        try:
            codes = read_dtcs(elm, mode)
            result["status"][label] = "خوانده شد"
            for code in codes:
                result["codes"].append({
                    "code": code,
                    "description": describe_dtc(code),
                    "status": label,
                    "mode": mode,
                })
        except ElmNoData:
            result["status"][label] = "بدون خطا"
        except ElmError as e:
            result["status"][label] = "ناموفق"
            result["errors"][label] = str(e)
    # یک کد می‌تواند در چند حالت ظاهر شود؛ نمایش به‌صورت یک ردیف با تمام وضعیت‌ها
    merged = {}
    for row in result["codes"]:
        c = row["code"]
        if c not in merged:
            merged[c] = dict(row)
            merged[c]["statuses"] = [row["status"]]
            del merged[c]["status"]
            del merged[c]["mode"]
        elif row["status"] not in merged[c]["statuses"]:
            merged[c]["statuses"].append(row["status"])
    result["codes"] = list(merged.values())
    return result


def clear_dtcs(elm):
    """پاک‌کردن کدهای خطا (Mode 04)؛ فقط پس از تأیید صریح کاربر فراخوانی شود."""
    lines = elm.command("04", timeout=4.0, check_error=False)
    joined = " ".join(lines).upper()
    if any(m in joined for m in ("ERROR", "STOPPED", "UNABLE TO CONNECT")):
        raise ElmError("پاک‌سازی خطاها ناموفق بود: %s" % " | ".join(lines))
    return True


def read_vin(elm):
    """خواندن شماره شناسایی ۱۷ کاراکتری خودرو (Mode 09 PID 02)."""
    payloads = elm.query("0902", "4902", timeout=4.0, check_error=False)
    chars = []
    for data in payloads:
        if len(data) < 2:
            continue
        # بایت اول شمارهٔ فریم (01/02/03) است
        chars.extend(data[1:])
    vin = "".join(chr(c) for c in chars if 32 <= c < 127).strip()
    return vin or None


def read_freeze_frame(elm):
    """خواندن فریم یخ‌زدهٔ لحظهٔ بروز خطا (Mode 02 PID 02)."""
    payloads = elm.query("0202", "4202", timeout=3.0, check_error=False)
    frame = {}
    for data in payloads:
        i = 0
        while i + 1 < len(data):
            pid = data[i]
            i += 1
            spec = PID_DEFS.get(pid)
            if spec is None or not spec[2]:
                continue
            n = spec[2]
            if i + n > len(data):
                break
            frame[pid] = spec[4](data[i:i + n])
            i += n
    return frame
