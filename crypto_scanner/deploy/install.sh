#!/usr/bin/env bash
# نصب اسکنر روی سرور لینوکس با systemd (دبیان/اوبونتو) برای پایش ۲۴ ساعته با هشدار تلگرام.
# اجرا از داخل پوشه crypto_scanner:  sudo bash deploy/install.sh
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "با sudo اجرا کنید"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DEST=/opt/crypto-scanner

command -v python3 >/dev/null || { echo "python3 لازم است"; exit 1; }
id scanner >/dev/null 2>&1 || useradd --system --home-dir "$DEST" --shell /usr/sbin/nologin scanner
mkdir -p "$DEST/results"
cp -r "$SRC/scanner" "$SRC/cli.py" "$SRC/requirements.txt" "$DEST/"
# تنظیمات و توکن‌های موجود با نصب دوباره پاک نمی‌شوند
[ -f "$DEST/config.json" ] || cp "$SRC/config.json" "$DEST/"
[ -f "$DEST/secrets.env" ] || cp "$SRC/secrets.example.env" "$DEST/secrets.env"
python3 -m venv "$DEST/.venv"    # در صورت خطا: apt install python3-venv
"$DEST/.venv/bin/pip" install -q -r "$DEST/requirements.txt"
chown -R scanner:scanner "$DEST"
chmod 600 "$DEST/secrets.env"
cp "$SRC/deploy/crypto-scanner.service" /etc/systemd/system/
systemctl daemon-reload

cat <<MSG

نصب شد. ادامه:
  1) sudo nano $DEST/secrets.env      (TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID)
  2) cd $DEST && sudo -u scanner .venv/bin/python cli.py --test-telegram
  3) cd $DEST && sudo -u scanner .venv/bin/python cli.py --once
  4) sudo systemctl enable --now crypto-scanner
  لاگ:  journalctl -u crypto-scanner -f
MSG
