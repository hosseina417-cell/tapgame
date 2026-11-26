#!/usr/bin/env python3
"""
make_playlist.py — ساخت فایل‌های همراه پلی‌لیست

خروجی‌ها:
  playlist.m3u      پلی‌لیست آمادهٔ پخش در VLC / Musicolet / Poweramp
  tracks.csv       جدول ترک‌های MP3 (برای اکسل / گوگل‌شیت)
  README-fa.txt    راهنمای فارسی
  download_my_copy.sh  اسکریپت اختیاری برای بردن فایل‌ها به گوشی/کامپیوتر خودت

اجرا:  python3 make_playlist.py
"""

from __future__ import annotations

import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TRACKS = os.path.join(HERE, "tracks.json")

HEADER = """#EXTM3U
#PLAYLIST:Shad-o-Narm — 24 Instrumentals (CC0)
"""


def main():
    with open(TRACKS, encoding="utf-8") as f:
        specs = json.load(f)

    # ---------- M3U ----------
    lines = [HEADER.rstrip()]
    for i, sp in enumerate(specs, 1):
        path = "audio/" + sp["file"]
        lines.append(f"#EXTINF:-1,{sp['name_fa']} — {sp['name']}")
        lines.append(path)
    with open(os.path.join(HERE, "playlist.m3u"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # ---------- CSV ----------
    with open(os.path.join(HERE, "tracks.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["#", "file", "title", "title_fa", "genre_fa", "mood_fa", "bpm", "key_root", "scale"])
        for i, sp in enumerate(specs, 1):
            w.writerow([i, sp["file"], sp["name"], sp["name_fa"], sp["genre_fa"],
                        sp["mood_fa"], sp["bpm"], sp["root"], sp["scale"]])

    print(f"✓ {len(specs)} tracks → playlist.m3u , tracks.csv")


if __name__ == "__main__":
    main()
