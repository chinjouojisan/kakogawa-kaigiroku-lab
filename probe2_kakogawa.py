# 加古川市議会 会議録検索システム 確認用スクリプト 2(probe2)
# 目的: ①現任期(令和8年9月〜)の会議の一覧と最初の数日 ②一般質問の日の形式 ③古い期(令和3年・平成28年)の形式が変わっていないか
# 解析はしない。生のHTML・本文を probe2/ に保存するだけ。
# 守ること: 1件ごとに5秒空ける / 取得は最大50件 / robots.txtで禁止なら停止 / CAPTCHAがあれば停止 / 3回続けて失敗したら停止
import datetime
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
UA = "kakogawa-giin-map-research/0.2 (civic data research, low rate)"
WAIT = 5
MAX_REQUESTS = 50
OUT = pathlib.Path("probe2")
OUT.mkdir(parents=True, exist_ok=True)
LOG = []
REQUESTS = 0
ERRORS_IN_ROW = 0


def log(msg):
    line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + msg
    print(line, flush=True)
    LOG.append(line)


def finish(code):
    (OUT / "log_probe2.txt").write_text("\n".join(LOG) + "\n", encoding="utf-8")
    sys.exit(code)


def decode(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp932", errors="replace")


rp = RobotFileParser()
rp.set_url(ROBOTS)
try:
    rp.read()
    log("robots.txt を確認しました")
except Exception as e:
    log("robots.txt の取得に失敗(許可として扱います): " + str(e))


def request(url, name, data=None, referer=INDEX):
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
    except Exception as e:
        ERRORS_IN_ROW += 1
        log("ERROR %s: %s" % (e, url))
        if ERRORS_IN_ROW >= 3:
            log("3回続けて失敗したため停止")
            finish(1)
        return None
    ERRORS_IN_ROW = 0
    text = decode(raw)
    if name:
        (OUT / (name + ".html")).write_text(text, encoding="utf-8")
    log("OK %s %d bytes -> %s" % ("POST" if data else "GET", len(raw), name))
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


def day_links(page):
    """(fileName, 表示ラベル) の一覧。"""
    out = []
    seen = set()
    for fn, inner in re.findall(r"fileName=([A-Za-z0-9]+)&(?:amp;)?startPos=0[\"'][^>]*>(.*?)</A>", page, re.S | re.I):
        if fn in seen:
            continue
        seen.add(fn)
        out.append((fn, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", inner)).strip()))
    return out


def see_post(depth, name):
    return request(CGI + "See.exe", name, data=[("Code", CODE), ("treedepth", depth), ("page", ""), ("fileName", "")], referer=CGI + "See.exe")


def count_speeches(text):
    return len(re.findall(r"^○", text, re.M))


def fetch_day(fn, tag):
    """発言者一覧→全発言の本文(まとめて取得、足りなければ60件ずつ)。"""
    frame = request(CGI + "ResultFrame.exe?Code=%s&fileName=%s&startPos=0" % (CODE, fn), None)
    if frame is None:
        return
    srcs = re.findall(r"""<FRAME[^>]+SRC=["']([^"']+)["']""", frame, re.I)
    sp = next((s for s in srcs if "r_Speakers" in s), None)
    if not sp:
        log("  %s: 発言者一覧のフレームが見つかりません" % fn)
        (OUT / ("%s_%s_frame.html" % (tag, fn))).write_text(frame, encoding="utf-8")
        return
    page = request(urljoin(CGI, sp), "%s_%s_speakers" % (tag, fn))
    if page is None:
        return
    pos = re.findall(r"""name=["']?downloadPos["']?\s+value=["']?(\d+)["']?""", page, re.I)
    log("  %s: 発言位置 %d件" % (fn, len(pos)))
    if not pos:
        return

    def post(chunk):
        return request(CGI + "GetPerson.exe", None, data=[("Code", CODE), ("fileName", fn)] + [("downloadPos", p) for p in chunk])

    text = post(pos)
    if text is None or count_speeches(text) < 0.7 * len(pos):
        log("  まとめての取得が不十分(%s)。60件ずつに分けます" % (count_speeches(text) if text else "失敗"))
        parts = []
        for i in range(0, len(pos), 60):
            t = post(pos[i:i + 60])
            if t is None:
                return
            if i > 0:
                k = t.find("\n\n")
                t = t[k + 2:] if k >= 0 else t
            parts.append(t.rstrip("\n"))
        text = "\n\n".join(parts) + "\n"
    (OUT / ("%s_%s_text.html" % (tag, fn))).write_text(text, encoding="utf-8")
    log("  %s: 本文 %d文字 / 「○」の行 %d(発言位置 %d)" % (fn, len(text), count_speeches(text), len(pos)))


def sessions_of(year_label, tag):
    """年を指定して、会議(定例会・臨時会・委員会など)の値を返す。直接指定で出なければ年タブ経由。"""
    p = see_post(year_label, "%s_year" % tag)
    vals = [v for v in treedepths(p or "") if v.startswith(year_label) and len(v.strip()) > len(year_label)]
    if not vals:
        log("%s: 直接指定では会議が出ないため、年タブ経由で試します" % year_label)
        for tab in [v for v in treedepths(see_top) if re.fullmatch(r"(令和|平成)\s*\d+年", v)]:
            p = see_post(tab, "%s_tab_%s" % (tag, re.sub(r"\s+", "", tab)))
            p = see_post(year_label, "%s_year2" % tag)
            vals = [v for v in treedepths(p or "") if v.startswith(year_label) and len(v.strip()) > len(year_label)]
            if vals:
                break
    log("%s の会議: %s" % (year_label, vals))
    return vals


idx = request(INDEX, None)
if idx is None:
    finish(1)
mc = re.search(r"Code=([A-Za-z0-9]+)", idx)
if not mc:
    log("Code が見つからないため停止")
    finish(1)
CODE = mc.group(1)
see_top = request(CGI + "See.exe?Code=%s" % CODE, None) or ""

# ① 令和8年: 全会議の日の一覧を保存し、現任期の最初の数日を取る
r8 = sessions_of("令和 8年", "r8")
daylist = {}
for v in r8:
    p = see_post(v, "r8_sess_%s" % re.sub(r"[^0-9A-Za-z]", "", v.replace("令和", "R").replace("第", "d").replace("回", "k")) or "x")
    if p:
        daylist[v] = day_links(p)
        log("  %s -> %s" % (v.strip(), daylist[v]))

new_term = [v for v in r8 if "第4回定例会" in v]
if new_term:
    ds = daylist.get(new_term[0], [])
    for fn, _ in ds[:3]:
        fetch_day(fn, "r8new")
# 令和8年第1回定例会の一般質問の日(3/4 R080304A)
fetch_day("R080304A", "r8ippan")

# ② 古い期の形式: 令和3年・平成28年の最初の定例会から、3日目あたり(一般質問がありそうな日)を1日ずつ
for ylabel, tag in (("令和 3年", "r3"), ("平成28年", "h28")):
    vs = sessions_of(ylabel, tag)
    teirei = [v for v in vs if "定例会" in v]
    if not teirei:
        log("%s: 定例会が見つかりません" % ylabel)
        continue
    p = see_post(teirei[0], "%s_sess" % tag)
    ds = day_links(p or "")
    log("  %s -> %s" % (teirei[0].strip(), ds))
    if ds:
        fetch_day(ds[min(2, len(ds) - 1)][0], tag)

log("取得回数 %d" % REQUESTS)
log("完了")
finish(0)
