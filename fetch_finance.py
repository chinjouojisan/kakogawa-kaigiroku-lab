#!/usr/bin/env python3
"""fetch_finance.py — 市の「予算」「決算」ページから、PDFのリンクと見出しを集める(PDF自体は取らない)
出力: raw/finance.csv (列: 種別,見出し1,見出し2,議決状況,表示名,URL,掲載ページ) と raw/finance_html/<ページ名>.html(原本)
守ること: 1ページごとに3秒空ける / robots.txt確認 / 3回続けて失敗したら停止 / 取るのは下の2ページだけ
"""
import csv
import datetime
import pathlib
import re
import sys
import time
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

PAGES = [
    ("予算", "https://www.city.kakogawa.lg.jp/soshikikarasagasu/kikakubu/zaiseika/yosan/1529392713015.html"),
    ("決算", "https://www.city.kakogawa.lg.jp/soshikikarasagasu/kikakubu/zaiseika/kessan/1529549079872.html"),
]
UA = "kakogawa-giin-map-research/1.0 (civic data research, low rate)"
OUT = pathlib.Path("raw")
HTML_DIR = OUT / "finance_html"
HTML_DIR.mkdir(parents=True, exist_ok=True)
LOG = []


def log(m):
    line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + m
    print(line, flush=True)
    LOG.append(line)


def finish(code):
    with open(OUT / "log_finance.txt", "a", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    sys.exit(code)


rp = RobotFileParser()
rp.set_url("https://www.city.kakogawa.lg.jp/robots.txt")
try:
    rp.read()
except Exception as e:
    log("robots.txt の取得に失敗(許可として扱います): %s" % e)
    rp.allow_all = True


class P(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.h2, self.h3, self.status = base, "", "", ""
        self.rows, self.href, self.atext, self.buf, self.in_h = [], None, [], [], None

    def flush_text(self):
        t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf = []
        if self.in_h is None and t and re.search(r"(原案どおり|可決|認定|否決)", t) and len(t) < 60:
            self.status = t

    def handle_starttag(self, tag, attrs):
        if tag in ("h2", "h3", "h4"):
            self.flush_text()
            self.in_h = tag
            self.buf = []
        elif tag in ("p", "div", "li", "br", "tr", "td"):
            self.flush_text()
        if tag == "a":
            self.href, self.atext = dict(attrs).get("href"), []

    def handle_endtag(self, tag):
        if tag in ("h2", "h3", "h4") and self.in_h == tag:
            t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            self.buf, self.in_h = [], None
            if tag == "h2":
                self.h2, self.h3, self.status = t, "", ""
            elif tag == "h3":
                self.h3, self.status = t, ""
            elif t:
                self.h3 = (self.h3 + " / " + t) if self.h3 else t
        elif tag == "a" and self.href is not None:
            if re.search(r"\.pdf($|\?)", self.href, re.I):
                title = re.sub(r"\s+", " ", "".join(self.atext)).strip()
                self.rows.append((self.h2, self.h3, self.status, title, urljoin(self.base, self.href)))
            self.href = None
        elif tag in ("p", "div", "li", "tr", "td"):
            self.flush_text()

    def handle_data(self, data):
        if self.href is not None:
            self.atext.append(data)
        else:
            self.buf.append(data)


rows, errs = [], 0
for kind, url in PAGES:
    if not rp.can_fetch(UA, url):
        log("robots.txt で禁止されているため停止: " + url)
        finish(1)
    time.sleep(3)
    try:
        html = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60).read().decode("utf-8", errors="replace")
        errs = 0
    except Exception as e:
        errs += 1
        log("ERROR %s: %s" % (e, url))
        if errs >= 3:
            finish(1)
        continue
    (HTML_DIR / urlparse(url).path.rsplit("/", 1)[-1]).write_text(html, encoding="utf-8")
    p = P(url)
    p.feed(html)
    log("%s: PDFリンク %d 件(見出しなし %d 件)" % (kind, len(p.rows), sum(1 for r in p.rows if not r[0])))
    rows += [(kind,) + r + (url,) for r in p.rows]
seen, uniq = set(), []
for r in rows:
    if r[5] not in seen:
        seen.add(r[5])
        uniq.append(r)
with open(OUT / "finance.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["種別", "見出し1", "見出し2", "議決状況", "表示名", "URL", "掲載ページ"])
    w.writerows(uniq)
log("合計 %d 件(重複除去後)" % len(uniq))
finish(0 if uniq else 1)
