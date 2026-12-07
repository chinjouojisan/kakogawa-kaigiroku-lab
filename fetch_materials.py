#!/usr/bin/env python3
"""fetch_materials.py — 加古川市議会サイトの「常任委員会資料」ページから、資料PDFのリンクを集める(PDF自体は取らない)
出力: raw/materials.csv (列: 委員会,日付,表示名,URL,掲載ページ)  と  raw/materials_html/<ページ名>.html(原本)
守ること: 1ページごとに3秒空ける / robots.txtで禁止なら停止 / 3回続けて失敗したら停止 / 取るのは下の6ページだけ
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

ROOT = "https://www.city.kakogawa.lg.jp/soshikikarasagasu/gikaijimukyoku/kakogawashigikai/honkaigi_iinnkai/"
PAGES = [
    ("総務常任委員会(現)", ROOT + "28949.html"),
    ("福祉教育常任委員会(現)", ROOT + "28950.html"),
    ("産業環境常任委員会(現)", ROOT + "44082.html"),
    ("総務教育常任委員会(過年分)", ROOT + "knenniinnkaishiryou/47274.html"),
    ("福祉環境常任委員会(過年分)", ROOT + "knenniinnkaishiryou/44021.html"),
    ("建設経済常任委員会(過年分)", ROOT + "knenniinnkaishiryou/44022.html"),
]
UA = "kakogawa-giin-map-research/1.0 (civic data research, low rate)"
OUT = pathlib.Path("raw")
HTML_DIR = OUT / "materials_html"
HTML_DIR.mkdir(parents=True, exist_ok=True)
LOG = []


def log(m):
    line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + m
    print(line, flush=True)
    LOG.append(line)


def finish(code):
    with open(OUT / "log_materials.txt", "a", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
    sys.exit(code)


rp = RobotFileParser()
rp.set_url("https://www.city.kakogawa.lg.jp/robots.txt")
try:
    rp.read()
    log("robots.txt を確認しました")
except Exception as e:
    log("robots.txt の取得に失敗(許可として扱います): %s" % e)
    rp.allow_all = True  # 読み込みに失敗したままだと can_fetch が常に False になるため


class P(HTMLParser):
    """本文の流れ(文字・リンク)を順に読み、「令和N年M月」「M月D日(曜日)〇〇委員会」の見出しの下にあるPDFを拾う"""

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.ym, self.meeting, self.rows = base, None, None, []
        self.href, self.atext, self.buf = None, [], []

    def flush(self):
        t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        self.buf = []
        if not t:
            return
        m = re.search(r"令和\s*(\d+)\s*年\s*(\d+)\s*月", t)
        if m and len(t) < 20:
            self.ym = (2018 + int(m.group(1)), int(m.group(2)))
        m = re.search(r"(\d+)\s*月\s*(\d+)\s*日[（(]?[^）)]{0,3}[）)]?\s*(\S*委員会)", t)
        if m and len(t) < 40:
            self.meeting = (int(m.group(1)), int(m.group(2)), m.group(3))

    def handle_starttag(self, tag, attrs):
        if tag in ("h1", "h2", "h3", "h4", "h5", "p", "div", "li", "br", "tr", "td"):
            self.flush()
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.atext = []

    def handle_endtag(self, tag):
        if tag == "a" and self.href is not None:
            if re.search(r"\.pdf($|\?)", self.href, re.I) and self.meeting:
                mo, d, com = self.meeting
                y = self.ym[0] if self.ym else None
                if self.ym and mo != self.ym[1] and abs(mo - self.ym[1]) in (0,):
                    pass
                date = "%04d-%02d-%02d" % (y, mo, d) if y else ""
                title = re.sub(r"\s+", " ", "".join(self.atext)).strip()
                self.rows.append((com, date, title, urljoin(self.base, self.href)))
            self.href = None
        if tag in ("h1", "h2", "h3", "h4", "h5", "p", "div", "li", "tr", "td"):
            self.flush()

    def handle_data(self, data):
        if self.href is not None:
            self.atext.append(data)
        else:
            self.buf.append(data)


def get(url):
    if not rp.can_fetch(UA, url):
        log("robots.txt で禁止されているため停止: " + url)
        finish(1)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", errors="replace")


rows, errs = [], 0
for name, url in PAGES:
    time.sleep(3)
    try:
        html = get(url)
    except Exception as e:
        errs += 1
        log("ERROR %s: %s" % (e, url))
        if errs >= 3:
            log("3回続けて失敗したため停止")
            finish(1)
        continue
    errs = 0
    fn = urlparse(url).path.rsplit("/", 1)[-1]
    (HTML_DIR / fn).write_text(html, encoding="utf-8")
    p = P(url)
    p.feed(html)
    p.flush()
    log("%s: PDFリンク %d 件(日付なし %d 件)" % (name, len(p.rows), sum(1 for r in p.rows if not r[1])))
    rows += [(c, d, t, u, url) for c, d, t, u in p.rows]

seen, uniq = set(), []
for r in rows:
    if r[3] not in seen:
        seen.add(r[3])
        uniq.append(r)
uniq.sort(key=lambda r: (r[1], r[0], r[3]))
with open(OUT / "materials.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["委員会", "日付", "表示名", "URL", "掲載ページ"])
    w.writerows(uniq)
log("合計 %d 件(重複除去後)。会議日の範囲 %s〜%s" % (len(uniq), uniq[0][1] if uniq else "", uniq[-1][1] if uniq else ""))
if not uniq:
    log("1件も取れませんでした。ページの作りが想定と違う可能性があります(raw/materials_html を確認)")
    finish(1)
finish(0)
