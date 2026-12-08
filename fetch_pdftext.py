#!/usr/bin/env python3
"""fetch_pdftext.py — 委員会資料PDFを1件ずつ取得し、文字を取り出して raw/materials_text/ に保存する(PDF本体は保存しない)
- raw/materials.csv の全件が対象。取得済み(テキストファイルがある)は飛ばす → 何度でも続きから進む
- 文字が取れないPDF(画像)も、その旨を書いたファイルを残す(再取得しない)。OCRはしない
- 守ること: 1件ごとに3秒空ける / 1回の実行は --max-files 件まで / robots.txtで禁止なら停止 / 3回続けて失敗したら停止
- --remaining-exit N: 未取得が残ったまま終わるときの終了コード(backfill.yml と同じ「続きあり」の合図)
"""
import argparse
import csv
import datetime
import pathlib
import re
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

ap = argparse.ArgumentParser()
ap.add_argument("--max-files", type=int, default=400)
ap.add_argument("--remaining-exit", type=int, default=0)
ap.add_argument("--csv", default="raw/materials.csv", help="PDFの一覧(委員会資料: raw/materials.csv、予算・決算: raw/finance.csv)")
ap.add_argument("--out", default="raw/materials_text", help="文字の保存先")
ap.add_argument("--squeeze", action="store_true", help="表の余白(3つ以上の連続した空白)を2つに縮める(大きな書類の容量対策)")
ap.add_argument("--log", default="raw/log_pdftext.txt")
a = ap.parse_args()
UA = "kakogawa-giin-map-research/1.0 (civic data research, low rate)"
OUT = pathlib.Path(a.out)
OUT.mkdir(parents=True, exist_ok=True)
TMP = pathlib.Path("/tmp/pdftext")
TMP.mkdir(exist_ok=True)
LOG = []


def log(m):
    line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + m
    print(line, flush=True)
    LOG.append(line)


def finish(code):
    with open(a.log, "a", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    sys.exit(code)


def key(url):
    p = urlparse(url).path
    m = re.search(r"/files/group/(\d+)/([^/]+)\.pdf$", p, re.I)
    base = (m.group(1) + "_" + m.group(2)) if m else re.sub(r"[^0-9A-Za-z_.-]", "_", p.strip("/"))
    return re.sub(r"[^0-9A-Za-z_.-]", "_", base)


rp = RobotFileParser()
rp.set_url("https://www.city.kakogawa.lg.jp/robots.txt")
try:
    rp.read()
except Exception as e:
    log("robots.txt の取得に失敗(許可として扱います): %s" % e)
    rp.allow_all = True

rows = list(csv.DictReader(open(a.csv, encoding="utf-8-sig", newline="")))
seen, todo = set(), []
for r in rows:
    k = key(r["URL"])
    if k in seen:
        continue
    seen.add(k)
    if not (OUT / (k + ".txt")).exists():
        todo.append((k, r))
log("PDF %d 件、未取得 %d 件" % (len(seen), len(todo)))
done = errs = 0
for k, r in todo:
    if done >= a.max_files:
        break
    url = r["URL"]
    if not rp.can_fetch(UA, url):
        log("robots.txt で禁止されているため停止: " + url)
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
    pdf = TMP / (k + ".pdf")
    pdf.write_bytes(data)
    try:
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, timeout=120).stdout
        pages = int((re.search(r"Pages:\s+(\d+)", info) or [0, 0])[1])
        text = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, timeout=300).stdout
    except Exception as e:
        pages, text = 0, ""
        log("  文字の取り出しに失敗: %s %s" % (k, e))
    pdf.unlink(missing_ok=True)
    chars = len(re.sub(r"\s", "", text))
    per = chars / pages if pages else 0
    status = "文字あり" if per >= 100 else ("文字が少ない(画像を含む可能性)" if chars > 0 else "文字なし(画像。OCR未実施)")
    if a.squeeze:
        text = re.sub(r"[ \t]{3,}", "  ", text)
        chars = len(re.sub(r"\s", "", text))
    if "日付" in r:
        meta = ["# 委員会資料PDFの文字(pdftotext -layout で機械的に取り出したもの)",
                "- 会議日: %s / 委員会: %s" % (r["日付"], r["委員会"])]
    else:
        meta = ["# 予算・決算の書類のPDFの文字(pdftotext -layout で機械的に取り出したもの)",
                "- 種別: %s / 見出し: %s %s / 議決状況: %s" % (r.get("種別", ""), r.get("見出し1", ""), r.get("見出し2", ""), r.get("議決状況", ""))]
    head = meta + [
            "- 資料名: %s" % re.sub(r"\(PDFファイル:[^)]*\)", "", r["表示名"]).strip(),
            "- 元のPDF: %s" % url,
            "- ページ数: %d / 文字数: %d / 状態: %s" % (pages, chars, status),
            "- 注意: 表や図は崩れることがあります。数字は必ず元のPDFで確かめてください。",
            "", "-----", ""]
    (OUT / (k + ".txt")).write_text("\n".join(head) + text, encoding="utf-8")
    done += 1
    if done % 25 == 0:
        log("  %d 件 取得済み(今回)" % done)
remaining = len(todo) - done
log("今回 %d 件 / 未取得 %d 件" % (done, remaining))
if remaining > 0 and a.remaining_exit:
    finish(a.remaining_exit if done > 0 else 1)
finish(0)
