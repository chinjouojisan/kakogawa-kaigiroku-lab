# 加古川市議会 会議録検索システム 確認用スクリプト(probe)
# 目的: 解析はしない。生のHTML・本文をそのまま probe/ に保存して、形式を人が(Claudeが)読めるようにする。
# 取得するもの: トップ / 閲覧画面 / 検索画面 / 年の画面 / 定例会の画面 / 本会議2日分 / 委員会1日分
# 守ること: 1件ごとに5秒空ける / 取得は最大40件 / robots.txtで禁止なら停止 / CAPTCHAがあれば停止 / 3回続けて失敗したら停止
import datetime
import html as htmllib
import pathlib
import re
import sys
import time
import urllib.request
from urllib.parse import urlencode, urljoin
from urllib.robotparser import RobotFileParser

BASE = "http://www.kensakusystem.jp/kakogawa/"
INDEX = BASE + "index.html"
CGI = BASE + "cgi-bin3/"
ROBOTS = "http://www.kensakusystem.jp/robots.txt"
UA = "kakogawa-giin-map-research/0.1 (civic data research, low rate)"
WAIT = 5
MAX_REQUESTS = 40
OUT = pathlib.Path("probe")
OUT.mkdir(parents=True, exist_ok=True)
LOG = []
REQUESTS = 0
ERRORS_IN_ROW = 0


def log(msg):
    line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + msg
    print(line, flush=True)
    LOG.append(line)


def finish(code):
    (OUT / "log_probe.txt").write_text("\n".join(LOG) + "\n", encoding="utf-8")
    sys.exit(code)


def decode(data):
    """文字コードを記録するため、(本文, 判定した文字コード)を返す。"""
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp932", errors="replace"), "cp932"


rp = RobotFileParser()
rp.set_url(ROBOTS)
try:
    rp.read()
    log("robots.txt を確認しました")
except Exception as e:
    log("robots.txt の取得に失敗(許可として扱います): " + str(e))


def request(url, name, data=None, referer=INDEX):
    """成功すれば本文(文字列)、失敗すれば None。生のバイト列も name.raw に残す。"""
    global REQUESTS, ERRORS_IN_ROW
    if REQUESTS >= MAX_REQUESTS:
        log("取得件数の上限に達したため終了")
        finish(0)
    if not rp.can_fetch(UA, url):
        log("robots.txt で禁止されているため停止: " + url)
        finish(1)
    REQUESTS += 1
    time.sleep(WAIT)
    headers = {"User-Agent": UA, "Referer": referer}
    body = None
    if data is not None:
        body = urlencode(data, encoding="cp932").encode("ascii")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            raw = r.read()
            ctype = r.headers.get("Content-Type", "")
    except Exception as e:
        ERRORS_IN_ROW += 1
        log("ERROR %s: %s %s" % (e, url, data))
        if ERRORS_IN_ROW >= 3:
            log("3回続けて失敗したため停止")
            finish(1)
        return None
    ERRORS_IN_ROW = 0
    text, enc = decode(raw)
    (OUT / (name + ".html")).write_text(text, encoding="utf-8")
    log("OK %s %s %d bytes enc=%s ctype=%s -> %s" % ("POST" if data else "GET", url, len(raw), enc, ctype, name))
    if "captcha" in text.lower():
        log("CAPTCHA らしき記述があるため停止")
        finish(1)
    return text


def treedepths(page):
    out = []
    for v in re.findall(r"treedepth\.value\s*=\s*'([^']*)'", page):
        if v not in out:
            out.append(v)
    return out


def file_links(page):
    out = []
    for fn in re.findall(r"fileName=([A-Za-z0-9]+)&(?:amp;)?startPos=0", page, re.I):
        if fn not in out:
            out.append(fn)
    return out


def forms(page, name):
    """フォームの項目名を一覧にして保存する(検索画面の確認用)。"""
    lines = []
    for fm in re.finditer(r"<form\b[^>]*>", page, re.I):
        lines.append(fm.group(0))
    for tag in re.finditer(r"<(input|select|textarea)\b[^>]*>", page, re.I):
        lines.append(tag.group(0))
    (OUT / (name + "_forms.txt")).write_text("\n".join(lines) + "\n", encoding="utf-8")
    log("%s: フォーム関連タグ %d個" % (name, len(lines)))


def fetch_day(code, fn, tag):
    frame = request(CGI + "ResultFrame.exe?Code=%s&fileName=%s&startPos=0" % (code, fn), "%s_%s_frame" % (tag, fn))
    if frame is None:
        return
    srcs = re.findall(r"""<FRAME[^>]+SRC=["']([^"']+)["']""", frame, re.I)
    log("  %s のフレーム: %s" % (fn, " | ".join(srcs)))
    sp = next((s for s in srcs if "r_Speakers" in s), None)
    if not sp:
        log("  発言者一覧のフレームが見つかりません(形式が違う可能性。frame.html を確認)")
        return
    page = request(urljoin(CGI, sp), "%s_%s_speakers" % (tag, fn))
    if page is None:
        return
    pos = re.findall(r"""name=["']?downloadPos["']?\s+value=["']?(\d+)["']?""", page, re.I)
    log("  %s: downloadPos %d件" % (fn, len(pos)))
    if not pos:
        return
    data = [("Code", code), ("fileName", fn)] + [("downloadPos", p) for p in pos[:200]]
    text = request(CGI + "GetPerson.exe", "%s_%s_text" % (tag, fn), data=data)
    if text is not None:
        log("  %s: 本文 %d文字 / 「○」の行 %d" % (fn, len(text), len(re.findall(r"^○", text, re.M))))


idx = request(INDEX, "01_index")
if idx is None:
    finish(1)
mc = re.search(r"Code=([A-Za-z0-9]+)", idx)
if not mc:
    log("Code が見つからないため停止")
    finish(1)
CODE = mc.group(1)
log("Code 取得")

search = request(CGI + "Search2.exe?Code=%s&sTarget=2" % CODE, "02_search")
if search:
    forms(search, "02_search")

see = request(CGI + "See.exe?Code=%s" % CODE, "03_see_top")
if see is None:
    finish(1)
forms(see, "03_see_top")
vals = treedepths(see)
log("閲覧画面の treedepth 値: %s" % vals[:30])

# 年の画面: 閲覧画面のうち「年」らしい値を先頭から。無ければ高砂の形式で令和8年を試す
year_label = next((v for v in vals if re.search(r"(令和|平成)\s*\d+年", v) and not re.search(r"(定例会|臨時会|委員会)", v)), "令和 8年")
log("年の値: %r" % year_label)


def see_post(depth, name, page=""):
    return request(CGI + "See.exe", name, data=[("Code", CODE), ("treedepth", depth), ("page", page), ("fileName", "")], referer=CGI + "See.exe")


yp = see_post(year_label, "04_year")
if yp is None:
    finish(1)
yvals = treedepths(yp)
log("年の画面の treedepth 値: %s" % yvals[:40])
forms(yp, "04_year")

plen = [v for v in yvals if re.search(r"(定例会|臨時会)", v)]
comm = [v for v in yvals if "委員会" in v and not re.search(r"(定例会|臨時会)", v)]
log("本会議系 %d件 / 委員会系 %d件" % (len(plen), len(comm)))

days = []
if plen:
    sp = see_post(plen[0], "05_session_plenary")
    if sp:
        days = file_links(sp)
        log("最初の定例会 %r の会議日: %s" % (plen[0], days))
# 取得した本会議のうち先頭の2日
for fn in days[:2]:
    fetch_day(CODE, fn, "plen")

if comm:
    cp = see_post(comm[0], "06_session_committee")
    if cp:
        cdays = file_links(cp)
        log("委員会 %r の会議日: %s" % (comm[0], cdays))
        for fn in cdays[:1]:
            fetch_day(CODE, fn, "comm")

log("取得回数 %d" % REQUESTS)
log("完了")
finish(0)
