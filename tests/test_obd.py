# -*- coding: utf-8 -*-
"""تست‌های واحد و یکپارچه برای لایهٔ OBD-II و ELM327 (بدون سخت‌افزار)."""
import os
import socket
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import obd
from elm327 import Elm327, ElmError, ElmNoData
from obd_transport import BaseTransport, TcpTransport


class FakeTransport(BaseTransport):
    """شبیه‌ساز transport که به هر دستور، پاسخ از پیش‌تعیین‌شده می‌دهد."""

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.buffer = b""
        self.written = []
        self.closed = False

    def open(self):
        pass

    def close(self):
        self.closed = True

    def write_bytes(self, data):
        cmd = data.decode("ascii").strip().upper()
        self.written.append(cmd)
        default = b"OK\r>" if cmd.startswith("AT") else b"NO DATA\r>"
        self.buffer += self.responses.get(cmd, default)

    def read_bytes(self, timeout=2.0):
        out, self.buffer = self.buffer, b""
        return out


def standard_elm_responses():
    return {
        "ATZ": b"ELM327 v1.5\r\r>",
        "ATI": b"ELM327 v1.5\r>",
        "ATDPN": b"A6\r>",
        "0100": b"41 00 BF 1F A8 13\r>",
        "0120": b"NO DATA\r>",
        "010C": b"41 0C 1A F8\r>",
        "0105": b"41 05 5A\r>",
        "0104": b"41 04 4C\r>",
        "0101": b"41 01 81 0F 00 00\r>",
        "010D": b"41 0D 32\r>",
        "011C": b"41 1C 04\r>",
        "03": b"43 01 33 01 42 00 00\r>",
        "07": b"NO DATA\r>",
        "0A": b"NO DATA\r>",
        "04": b"44\r>",
        "0902": b"49 02 01 4A 56 42 00 00 00\r49 02 02 00 00 00 00 00 00\r>",
        "0202": b"42 02 0C 1A F8 05 5A\r>",
    }


class TestPidDecoding(unittest.TestCase):
    def test_rpm_speed_coolant_load(self):
        self.assertEqual(obd.PID_DEFS[0x0C][4](b"\x1a\xf8"), 1726.0)
        self.assertEqual(obd.PID_DEFS[0x0D][4](b"\x32"), 50)
        self.assertEqual(obd.PID_DEFS[0x05][4](b"\x5a"), 50)
        self.assertEqual(obd.PID_DEFS[0x04][4](b"\x4c"), round(76 * 100 / 255, 1))
        self.assertEqual(obd.PID_DEFS[0x06][4](b"\x80"), 0.0)
        self.assertEqual(obd.PID_DEFS[0x11][4](b"\xff"), 100.0)

    def test_mil_and_readiness(self):
        res = obd.decode_0101(b"\x81\xec\xec\x88")
        self.assertTrue(res["mil"])
        self.assertEqual(res["dtc_count"], 1)
        names = dict(res["readiness"])
        self.assertEqual(names["احتراق ناقص (Misfire)"], "تکمیل شده")
        self.assertEqual(names["سیستم سوخت"], "تکمیل شده")
        off = obd.decode_0101(b"\x00\x00\x00\x00")
        self.assertFalse(off["mil"])
        self.assertEqual(off["dtc_count"], 0)
        self.assertEqual(dict(off["readiness"])["کاتالیزور"], "پشتیبانی نمی‌شود")

    def test_format_pid(self):
        self.assertEqual(obd.format_pid(0x05, 50), "50 °C")
        self.assertIn("روشن", obd.format_pid(0x01, {"mil": True, "dtc_count": 2}))

    def test_supported_pids_bitmap(self):
        elm = Elm327(FakeTransport(standard_elm_responses()))
        elm.connected = True
        supported = obd.discover_supported_pids(elm)
        self.assertIn(0x01, supported)
        self.assertIn(0x0C, supported)
        self.assertIn(0x20, supported)
        self.assertNotIn(0x21, supported)


class TestDtc(unittest.TestCase):
    def test_decode_pair(self):
        self.assertEqual(obd.decode_dtc_pair(0x01, 0x33), "P0133")
        self.assertEqual(obd.decode_dtc_pair(0x41, 0x23), "C0123")
        self.assertEqual(obd.decode_dtc_pair(0xC1, 0x00), "U0100")
        self.assertIsNone(obd.decode_dtc_pair(0x00, 0x00))

    def test_parse_multiline(self):
        codes = obd.parse_dtc_bytes(bytes.fromhex("013301420000"))
        self.assertEqual(codes, ["P0133", "P0142"])

    def test_descriptions(self):
        self.assertIn("سیلندر ۱", obd.describe_dtc("P0301"))
        self.assertIn("کاتالیزور", obd.describe_dtc("P0420"))
        self.assertIn("ECM", obd.describe_dtc("U0100"))
        self.assertTrue(obd.describe_dtc("P1ABC"))

    def test_scan_all_and_clear(self):
        elm = Elm327(FakeTransport(standard_elm_responses()))
        elm.connected = True
        res = obd.scan_all_dtcs(elm)
        self.assertEqual(res["status"]["فعلی"], "خوانده شد")
        self.assertEqual(res["status"]["در انتظار"], "بدون خطا")
        self.assertEqual(len(res["codes"]), 2)
        self.assertEqual(res["codes"][0]["code"], "P0133")
        self.assertEqual(res["codes"][0]["statuses"], ["فعلی"])
        self.assertTrue(obd.clear_dtcs(elm))

    def test_vin_and_freeze_frame(self):
        elm = Elm327(FakeTransport(standard_elm_responses()))
        elm.connected = True
        self.assertEqual(obd.read_vin(elm), "JVB")
        frame = obd.read_freeze_frame(elm)
        self.assertEqual(frame[0x0C], 1726.0)
        self.assertEqual(frame[0x05], 50)


class TestElm327(unittest.TestCase):
    def test_init_and_query(self):
        tr = FakeTransport(standard_elm_responses())
        elm = Elm327(tr)
        elm.connect()
        self.assertTrue(elm.connected)
        self.assertIn("ELM327", elm.adapter_info)
        self.assertEqual(elm.protocol.strip(), "A6")
        self.assertEqual(obd.read_pid(elm, 0x0C), 1726.0)
        self.assertTrue(tr.closed is False)
        elm.close()
        self.assertTrue(tr.closed)

    def test_no_data_and_error(self):
        tr = FakeTransport({"ATZ": b"ELM327 v1.5\r>",
                            "0100": b"41 00 BF 1F A8 13\r>",
                            "010C": b"NO DATA\r>", "010D": b"STOPPED\r>",
                            "0105": b"UNABLE TO CONNECT\r>"})
        elm = Elm327(tr)
        elm.connect()
        with self.assertRaises(ElmNoData):
            elm.query("010C", "410C")
        with self.assertRaises(ElmError):
            elm.query("010D", "410D")
        with self.assertRaises(ElmError):
            elm.query("0105", "4105")

    def test_no_spaces_response(self):
        tr = FakeTransport(standard_elm_responses())
        tr.responses["010C"] = b"410C1AF8\r>"
        elm = Elm327(tr)
        elm.connect()
        self.assertEqual(obd.read_pid(elm, 0x0C), 1726.0)


class TestTcpIntegration(unittest.TestCase):
    """تست انتهای‌به‌انتهای با یک سرور ELM327 تقلبی روی TCP محلی."""

    def test_full_session_over_tcp(self):
        responses = standard_elm_responses()
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def serve():
            try:
                conn, _ = srv.accept()
                conn.settimeout(3.0)
                buf = b""
                while True:
                    chunk = conn.recv(256)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\r" in buf:
                        line, buf = buf.split(b"\r", 1)
                        cmd = line.decode("ascii", errors="replace").strip().upper()
                        reply = responses.get(cmd, b"NO DATA\r" if not cmd.startswith("AT") else b"OK\r")
                        conn.sendall(reply + b">")
                conn.close()
            except Exception:
                pass
            finally:
                srv.close()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        elm = Elm327(TcpTransport("127.0.0.1", port))
        try:
            elm.connect()
            supported = obd.discover_supported_pids(elm)
            values, _ = obd.read_dashboard(elm, supported)
            self.assertEqual(values[0x0C], 1726.0)
            self.assertEqual(values[0x05], 50)
            self.assertEqual(obd.read_pid(elm, 0x01)["dtc_count"], 1)
            res = obd.scan_all_dtcs(elm)
            self.assertEqual(len(res["codes"]), 2)
            self.assertEqual(obd.read_vin(elm), "JVB")
        finally:
            elm.close()
        t.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
