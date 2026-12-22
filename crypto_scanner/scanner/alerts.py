"""هشدار اختیاری تلگرام و ایمیل. توکن‌ها از محیط یا فایل secrets.env خوانده می‌شوند."""
import logging
import os
import smtplib
from email.message import EmailMessage
from urllib.parse import urlencode
from urllib.request import urlopen

from . import DISCLAIMER
from .output import closed_line, price

log = logging.getLogger(__name__)


def load_secrets(path):
    """فایل KEY=VALUE را در محیط بارگذاری می‌کند (مقادیر محیط اولویت دارند)."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def message(signals, closed=()):
    lines = []
    for s in signals[:10]:
        lines.append("%s %s | امتیاز %d | %s\nورود %s | حد ضرر %s | حد سود %s | R:R 1:%.2f\n%s" % (
            "خرید" if s["side"] == "BUY" else "فروش", s["symbol"], s["score"], s["timeframe"],
            price(s["entry"]), price(s["stop_loss"]), price(s["take_profit"]),
            s["risk_reward"], "، ".join(s["reasons"])))
        if s.get("warnings"):
            lines[-1] += "\nهشدار: " + "، ".join(s["warnings"])
    lines += [closed_line(s) for s in list(closed)[:10]]
    return "\n\n".join(lines) + "\n\n" + DISCLAIMER


def send_telegram(token, chat_id, text):
    from .data import _ssl_context
    body = urlencode({"chat_id": chat_id, "text": text[:4000]}).encode()
    try:
        with urlopen("https://api.telegram.org/bot%s/sendMessage" % token, body,
                     timeout=15, context=_ssl_context()) as resp:
            return resp.status == 200
    except Exception as exc:
        # متن خطا ممکن است آدرس شامل توکن را داشته باشد
        log.error("ارسال تلگرام ناموفق: %s", str(exc).replace(token, "***"))
        return False


def send_text(text, env=None):
    """پیام متنی به تلگرام؛ False اگر تنظیم نشده یا ناموفق باشد."""
    env = os.environ if env is None else env
    token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
    return bool(token and chat) and send_telegram(token, chat, text)


def send_email(env, text):
    try:
        msg = EmailMessage()
        msg["Subject"] = "Crypto Scanner"
        msg["From"] = env["SMTP_USER"]
        msg["To"] = env["EMAIL_TO"]
        msg.set_content(text)
        from .data import _ssl_context
        with smtplib.SMTP_SSL(env["SMTP_HOST"], int(env.get("SMTP_PORT", 465)),
                              timeout=20, context=_ssl_context()) as server:
            server.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
            server.send_message(msg)
        return True
    except Exception as exc:
        log.error("ارسال ایمیل ناموفق: %s", exc)
        return False


def notify(cfg, signals, env=None, closed=()):
    env = os.environ if env is None else env
    if not signals and not closed:
        return
    text = message(signals, closed)
    if cfg["alerts"]["telegram"]:
        token, chat = env.get("TELEGRAM_BOT_TOKEN"), env.get("TELEGRAM_CHAT_ID")
        if token and chat:
            send_telegram(token, chat, text)
        else:
            log.warning("TELEGRAM_BOT_TOKEN یا TELEGRAM_CHAT_ID تنظیم نشده")
    if cfg["alerts"]["email"]:
        send_email(env, text)
