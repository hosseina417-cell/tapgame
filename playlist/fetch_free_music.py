#!/usr/bin/env python3
"""
fetch_free_music.py — گرفتن آهنگ‌های واقعیِ رایگان و قانونی (اختیاری)

این اسکریپت را روی کامپیوتر خودت اجرا کن (جایی که اینترنت آزاد داری).
آهنگ‌های نسخهٔ CC (Creative Commons) را از آرشیو اینترنتی می‌گیرد و در
پوشهٔ audio_cc/ ذخیره می‌کند؛ بعد playlist.m3u را با آن‌ها کامل می‌کند.

    python3 fetch_free_music.py --limit 20

منبع: archive.org — کلکسیون «netlabels» (موسیقی آزاد با مجوز CC).
هیچ‌کدام از این فایل‌ها کپی‌رایت انحصاری ندارند.

نکته: اگر فقط همان ۲۴ ترک خودمان را می‌خواهی، نیازی به اجرای این اسکریپت نیست.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request

QUERIES = [
    'collection:(netlabels) AND mediatype:(audio) AND format:(MP3) AND (pop OR upbeat)',
    'collection:(netlabels) AND mediatype:(audio) AND format:(MP3) AND (electronic OR house)',
    'collection:(netlabels) AND mediatype:(audio) AND format:(MP3) AND (chill OR lofi OR acoustic)',
]
SEARCH = "https://archive.org/advancedsearch.php"
UA = {"User-Agent": "free-playlist-builder/1.0 (personal use)"}


def search(query: str, rows: int, page: int = 1):
    params = {
        "q": query,
        "fl[]": ["identifier", "title", "creator", "licenseurl"],
        "rows": rows,
        "page": page,
        "output": "json",
    }
    url = SEARCH + "?" + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    return data["response"]["docs"]


def item_files(identifier: str):
    url = f"https://archive.org/metadata/{identifier}"
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        meta = json.load(r)
    files = []
    for f in meta.get("files", []):
        if f.get("format", "").lower().startswith("mp3") or f.get("name", "").lower().endswith(".mp3"):
            files.append(f)
    return meta, files


def download(url: str, path: str):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=20, help="چند آهنگ دانلود شود")
    ap.add_argument("--out", default="audio_cc")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    got = 0
    seen = set()
    m3u_extra = []
    for q in QUERIES:
        if got >= args.limit:
            break
        for doc in search(q, rows=min(40, args.limit)):
            if got >= args.limit:
                break
            ident = doc["identifier"]
            if ident in seen:
                continue
            seen.add(ident)
            try:
                meta, files = item_files(ident)
            except Exception as e:  # noqa: BLE001
                print(f"  ! {ident}: {e}")
                continue
            # کوچک‌ترین MP3 را بگیر (معمولاً کم‌حجم‌ترین کیفیت)
            files = sorted(files, key=lambda f: int(f.get("size", 10 ** 12)))
            for f in files:
                name = f["name"]
                if not name.lower().endswith(".mp3"):
                    continue
                safe = "".join(c if c.isalnum() or c in " -_." else "_" for c in name)[-90:]
                path = os.path.join(args.out, f"{got + 1:03d} - {safe}")
                url = f"https://archive.org/download/{ident}/{urllib.parse.quote(name)}"
                try:
                    size_mb = int(f.get("size", 0)) / 1e6
                    if size_mb > 14:
                        continue
                    print(f"[{got + 1:03d}] {name[:60]} ({size_mb:.1f} MB)")
                    download(url, path)
                except Exception as e:  # noqa: BLE001
                    print(f"  ! download failed: {e}")
                    continue
                got += 1
                title = f.get("title") or name
                artist = meta.get("metadata", {}).get("creator", "unknown")
                m3u_extra.append(f"#EXTINF:-1,{title} — {artist}\n{path.replace(os.sep, '/')}")
                break

    with open(os.path.join(args.out, "extra.m3u"), "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n" + "\n".join(m3u_extra) + "\n")
    print(f"\n✓ {got} track(s) → {args.out}/  (پلی‌لیست: {args.out}/extra.m3u)")


if __name__ == "__main__":
    main()
