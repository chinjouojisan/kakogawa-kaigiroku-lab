#!/usr/bin/env python3
"""probe_pdf.py — 委員会資料PDFから文字が取れるかの試験(小さく)
raw/materials.csv から、指定した会議日・委員会のPDFと、サイズの大きいPDFを1件選び、取得して文字を取り出す。
保存: probe/pdf/<名前>.txt(通常) と <名前>.layout.txt(表の形を保つ取り出し)、probe/pdf/report.md(結果表)
PDF本体は保存しない。1件ごとに3秒空ける。robots.txt確認つき。
"""
import argparse
import csv
import pathlib
import re
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

ap = argparse.ArgumentParser()
ap.add_argument("--date", default="2024-01-17")
ap.add_argument("--committee", default="総務教育常任委員会")
ap.add_argument("--add-largest", type=int, default=1, help="サイズが最大のPDFも何件か試す")
a = ap.parse_args()
UA = "kakogawa-giin-map-research/1.0 (civic data research, low rate)"
rp = RobotFileParser()
rp.set_url("https://www.city.kakogawa.lg.jp/robots.txt")
try:
    rp.read()
except Exception as e:
    print("robots.txt 取得失敗(許可として扱う):", e)
    rp.allow_all = True  # 読み込みに失敗したままだと can_fetch が常に False になるため

rows = list(csv.DictReader(open("raw/materials.csv", encoding="utf-8-sig", newline="")))


def kb(r):
    m = re.search(r"PDFファイル:([\d.]+)(KB|MB)", r["表示名"])
    return float(m.group(1)) * (1024 if m and m.group(2) == "MB" else 1) if m else 0


pick = [r for r in rows if r["日付"] == a.date and r["委員会"] == a.committee]
extras = [r for r in sorted(rows, key=kb, reverse=True) if r not in pick][: a.add_largest]
pick += extras
out = pathlib.Path("probe/pdf")
out.mkdir(parents=True, exist_ok=True)
tmp = pathlib.Path("/tmp/pdfprobe")
tmp.mkdir(exist_ok=True)
R = ["# PDF文字取り出し試験\n", "| 会議日 | 委員会 | 表示名 | ラベルのサイズ | ページ数 | 文字数 | 1ページあたり | 判定 |", "|---|---|---|---|---|---|---|---|"]
for r in pick:
    url = r["URL"]
    if not rp.can_fetch(UA, url):
        print("robots で禁止:", url)
        sys.exit(1)
    name = re.sub(r"[^0-9A-Za-z_.-]", "_", urlparse(url).path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
    time.sleep(3)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        data = urllib.request.urlopen(req, timeout=120).read()
    except Exception as e:
        R.append(f"| {r['日付']} | {r['委員会']} | {r['表示名']} | | | | | 取得失敗: {e} |")
        continue
    pdf = tmp / (name + ".pdf")
    pdf.write_bytes(data)
    info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True).stdout
    pages = int((re.search(r"Pages:\s+(\d+)", info) or [0, 0])[1])
    plain = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
    lay = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
    (out / (name + ".txt")).write_text(plain, encoding="utf-8")
    (out / (name + ".layout.txt")).write_text(lay, encoding="utf-8")
    chars = len(re.sub(r"\s", "", plain))
    per = chars / pages if pages else 0
    verdict = "文字あり" if per >= 200 else ("文字が少ない(画像の可能性)" if per >= 30 else "ほぼ画像(OCRが必要)")
    R.append(f"| {r['日付']} | {r['委員会']} | {r['表示名']} | {round(kb(r))}KB | {pages} | {chars} | {per:.0f} | {verdict} |")
    print(R[-1])
(out / "report.md").write_text("\n".join(R) + "\n", encoding="utf-8")
