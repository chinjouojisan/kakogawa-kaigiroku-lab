#!/usr/bin/env python3
"""ocr_pdftext.py — 文字が取れなかった(または少ない)委員会資料PDFを、文字認識(OCR)で読む
対象: raw/materials_text/*.txt のうち、状態が「文字なし」「文字が少ない」で、まだOCRしていないもの
結果: 同じファイルの状態行を「OCRで読み取り(参考。誤りを含みます)」に直し、本文の後ろに OCR の結果を足す
守ること: 1件ごとに3秒空ける / 1回は --max-files 件まで / 1件は最大 --max-pages ページ / robots.txt確認 / 3回続けて失敗したら停止
"""
import argparse
import datetime
import pathlib
import re
import subprocess
import sys
import time
import urllib.request
from urllib.robotparser import RobotFileParser

ap = argparse.ArgumentParser()
ap.add_argument("--max-files", type=int, default=60)
ap.add_argument("--max-pages", type=int, default=30)
ap.add_argument("--remaining-exit", type=int, default=0)
ap.add_argument("--dir", default="raw/materials_text")
a = ap.parse_args()
UA = "kakogawa-giin-map-research/1.0 (civic data research, low rate)"
LOG = []


def log(m):
    line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + m
    print(line, flush=True)
    LOG.append(line)


def finish(code):
    pathlib.Path("raw").mkdir(exist_ok=True)
    with open("raw/log_ocr.txt", "a", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    sys.exit(code)


rp = RobotFileParser()
rp.set_url("https://www.city.kakogawa.lg.jp/robots.txt")
try:
    rp.read()
except Exception as e:
    log("robots.txt の取得に失敗(許可として扱います): %s" % e)
    rp.allow_all = True

todo = []
for f in sorted(pathlib.Path(a.dir).glob("*.txt")):
    t = f.read_text(encoding="utf-8")
    head = t[:900]
    m = re.search(r"状態: ([^\n]+)", head)
    if m and (m.group(1).startswith("文字なし") or m.group(1).startswith("文字が少ない")):
        todo.append(f)
log("OCR対象 %d 件" % len(todo))
TMP = pathlib.Path("/tmp/ocr")
TMP.mkdir(exist_ok=True)
done = errs = 0
for f in todo:
    if done >= a.max_files:
        break
    t = f.read_text(encoding="utf-8")
    url = (re.search(r"元のPDF: (\S+)", t) or [0, ""])[1]
    if not url or not rp.can_fetch(UA, url):
        log("URLがない、または robots で禁止: %s" % f.name)
        finish(1)
    time.sleep(3)
    try:
        data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=180).read()
        errs = 0
    except Exception as e:
        errs += 1
        log("ERROR %s: %s" % (e, url))
        if errs >= 3:
            log("3回続けて失敗したため停止")
            finish(1)
        continue
    work = TMP / f.stem
    work.mkdir(exist_ok=True)
    pdf = work / "in.pdf"
    pdf.write_bytes(data)
    pages_total = int((re.search(r"ページ数: (\d+)", t) or [0, 0])[1])
    last = min(pages_total or a.max_pages, a.max_pages)
    texts = []
    try:
        subprocess.run(["pdftoppm", "-r", "200", "-gray", "-l", str(last), "-png", str(pdf), str(work / "p")], check=True, timeout=600)
        for img in sorted(work.glob("p-*.png")):
            r = subprocess.run(["tesseract", str(img), "-", "-l", "jpn", "--psm", "6"], capture_output=True, text=True, timeout=300)
            texts.append("[ページ %s]\n%s" % (re.search(r"p-0*(\d+)", img.name).group(1), r.stdout.strip()))
    except Exception as e:
        log("  OCR失敗 %s: %s" % (f.name, e))
    for p in work.glob("*"):
        p.unlink()
    work.rmdir()
    ocr = "\n\n".join(texts)
    chars = len(re.sub(r"\s", "", ocr))
    note = "" if last >= (pages_total or last) else "(先頭の%dページのみ)" % last
    t2 = re.sub(r"状態: [^\n]+", "状態: OCRで読み取り(参考。誤りを含みます)%s / OCRの文字数: %d" % (note, chars), t, count=1)
    t2 = t2.rstrip("\n") + "\n\n----- 以下はOCR(文字認識)の結果です。誤読を含みます。数字は必ず元のPDFで確かめてください -----\n\n" + ocr + "\n"
    f.write_text(t2, encoding="utf-8")
    done += 1
    log("  OCR %s: %d ページ / %d 文字" % (f.name, len(texts), chars))
remaining = len(todo) - done
log("今回 %d 件 / 未処理 %d 件" % (done, remaining))
if remaining > 0 and a.remaining_exit:
    finish(a.remaining_exit if done > 0 else 1)
finish(0)
