# 加古川市議会 会議録検索システム: 会議日の列挙 + 本文の取得(本会議・臨時会・議員協議会・委員会)
# 使い方: python kakogawa_fetch.py --from 2026-09-01 --to 2099-12-31 --max-days 50
#   1) 指定した期間の会議日を列挙して raw/meeting_days.csv に追記(すでにある行は残す)
#   2) 未取得の会議日の本文を raw/minutes/<fileName>.txt に保存(取得済みは飛ばす → 何度か実行すれば続きから進む)
# 守ること: 1件ごとに5秒空ける / 1回の実行は --max-days 日まで / robots.txtで禁止なら停止
#          CAPTCHAがあれば停止 / 3回続けて失敗したら停止
import argparse
import csv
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
UA = "kakogawa-giin-map-research/1.0 (civic data research, low rate)"
WAIT = 5

ap = argparse.ArgumentParser()
ap.add_argument("--from", dest="date_from", default="2026-07-25")
ap.add_argument("--to", dest="date_to", default="2099-12-31")
ap.add_argument("--max-days", type=int, default=50)
ap.add_argument("--remaining-exit", type=int, default=0,
                help="未取得の会議日が残ったまま終わるときの終了コード(既定0)。backfill.yml が、続きを繰り返すために10を指定する")
args = ap.parse_args()
D_FROM = datetime.date.fromisoformat(args.date_from)
D_TO = datetime.date.fromisoformat(args.date_to)
MAX_DAYS = args.max_days
MAX_REQUESTS = 40 + 4 * MAX_DAYS

OUT = pathlib.Path("raw")
MIN = OUT / "minutes"
MIN.mkdir(parents=True, exist_ok=True)
DAYS_CSV = OUT / "meeting_days.csv"
STATUS_CSV = OUT / "fetch_status.csv"
LOG = []
REQUESTS = 0
ERRORS_IN_ROW = 0


def log(msg):
    line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + msg
    print(line, flush=True)
    LOG.append(line)


def finish(code):
    with open(OUT / "log_fetch.txt", "a", encoding="utf-8") as f:
        f.write("\n".join(LOG) + "\n")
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
    rp.allow_all = True  # 読み込みに失敗したままだと can_fetch が常に False になるため


def request(url, data=None, referer=INDEX):
    """成功すれば本文(文字列)、失敗すれば None。"""
    global REQUESTS, ERRORS_IN_ROW
    if REQUESTS >= MAX_REQUESTS:
        log("取得件数の上限に達したため、ここで終了します")
        finish(args.remaining_exit)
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
    if "captcha" in text.lower():
        log("CAPTCHA らしき記述があるため停止")
        finish(1)
    return text


def file_date(fn):
    m = re.match(r"^([RH])(\d{2})(\d{2})(\d{2})", fn)
    if not m:
        return None
    base = 2018 if m.group(1) == "R" else 1988
    try:
        return datetime.date(base + int(m.group(2)), int(m.group(3)), int(m.group(4)))
    except ValueError:
        return None


def year_label(y):
    if y >= 2019:
        return "令和%2d年" % (y - 2018)
    return "平成%2d年" % (y - 1988)


def year_labels(y):
    """2019年は、平成31年(1〜4月)と令和元年(5月〜)に分かれる。システムでの表記が分からないため、複数を試す。"""
    if y == 2019:
        return ["平成31年", "令和 元年", "令和元年", "令和 1年"]
    return [year_label(y)]


def treedepths(page):
    out = []
    for v in re.findall(r"treedepth\.value\s*=\s*'([^']*)'", page):
        if v not in out:
            out.append(v)
    return out


def day_links(page):
    out, seen = [], set()
    for fn, inner in re.findall(r"fileName=([A-Za-z0-9]+)&(?:amp;)?startPos=0[\"'][^>]*>(.*?)</A>", page, re.S | re.I):
        if fn in seen:
            continue
        seen.add(fn)
        out.append((fn, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", inner)).strip()))
    return out


def see_post(depth):
    return request(CGI + "See.exe", data=[("Code", CODE), ("treedepth", depth), ("page", ""), ("fileName", "")], referer=CGI + "See.exe")


def kind_of(session, fn):
    if re.search(r"(定例会|臨時会)", session):
        return "本会議"
    if "議員協議会" in session:
        return "議員協議会"
    return "委員会"


def _list_year(label, rows):
    page = see_post(label)
    if page is None:
        return
    vals = [v for v in treedepths(page) if v.startswith(label) and len(v.strip()) > len(label)]
    if not vals:
        # 年タブ経由で開き直す
        for tab in [v for v in treedepths(see_post("") or "") if re.fullmatch(r"(令和|平成)\s*(\d+|元)年", v)]:
            see_post(tab)
            page = see_post(label)
            vals = [v for v in treedepths(page or "") if v.startswith(label) and len(v.strip()) > len(label)]
            if vals:
                break
    log("%s: 会議の数 %d" % (label, len(vals)))
    for v in vals:
        sp = see_post(v)
        if sp is None:
            continue
        n = 0
        for fn, lab in day_links(sp):
            dt = file_date(fn)
            inside = "Y" if dt and D_FROM <= dt <= D_TO else "N"
            rows[fn] = {"区分": kind_of(v, fn), "会議名": v.strip(), "年": label, "fileName": fn,
                        "日付": dt.isoformat() if dt else "", "表示ラベル": lab, "範囲内": inside}
            n += 1
        log("  %s -> 会議日 %d" % (v.strip(), n))


def list_days():
    """期間内の会議日を列挙して meeting_days.csv にまとめる(既存行は残す)。"""
    rows = {}
    if DAYS_CSV.exists():
        with open(DAYS_CSV, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                rows[r["fileName"]] = r
    last = min(D_TO.year, datetime.date.today().year)
    for y in range(D_FROM.year, last + 1):
        for label in year_labels(y):
            _list_year(label, rows)
    out = sorted(rows.values(), key=lambda r: (r["日付"], r["fileName"]))
    with open(DAYS_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["区分", "会議名", "年", "fileName", "日付", "表示ラベル", "範囲内"])
        w.writeheader()
        w.writerows(out)
    return out


def count_speeches(text):
    return len(re.findall(r"^○", text, re.M))


def fetch_day(fn):
    frame = request(CGI + "ResultFrame.exe?Code=%s&fileName=%s&startPos=0" % (CODE, fn))
    if frame is None:
        return None
    srcs = re.findall(r"""<FRAME[^>]+SRC=["']([^"']+)["']""", frame, re.I)
    sp = next((s for s in srcs if "r_Speakers" in s), None)
    if not sp:
        log("  %s: 発言者一覧のフレームが見つかりません" % fn)
        return None
    page = request(urljoin(CGI, sp))
    if page is None:
        return None
    pos = re.findall(r"""name=["']?downloadPos["']?\s+value=["']?(\d+)["']?""", page, re.I)
    if not pos:
        log("  %s: 発言位置が1件も取れません" % fn)
        return None

    def post(chunk):
        return request(CGI + "GetPerson.exe", data=[("Code", CODE), ("fileName", fn)] + [("downloadPos", p) for p in chunk])

    text = post(pos)
    if text is None or count_speeches(text) < 0.7 * len(pos):
        log("  まとめての取得が不十分(%s/%d)。60件ずつに分けます: %s" % (count_speeches(text) if text else "失敗", len(pos), fn))
        parts = []
        for i in range(0, len(pos), 60):
            t = post(pos[i:i + 60])
            if t is None:
                return None
            if i > 0:
                k = t.find("\n\n")
                t = t[k + 2:] if k >= 0 else t
            parts.append(t.rstrip("\n"))
        text = "\n\n".join(parts) + "\n"
    return text, len(pos)


idx = request(INDEX)
if idx is None:
    log("トップページが取得できないため停止")
    finish(1)
mc = re.search(r"Code=([A-Za-z0-9]+)", idx)
if not mc:
    log("Code が見つからないため停止")
    finish(1)
CODE = mc.group(1)

rows = list_days()
todo = [r for r in rows if r["範囲内"] == "Y" and not (MIN / (r["fileName"] + ".txt")).exists()]
total = [r for r in rows if r["範囲内"] == "Y"]
log("期間 %s〜%s の会議日 %d日(本会議 %d / 委員会 %d / 議員協議会 %d)、未取得 %d日" % (
    D_FROM, D_TO, len(total), sum(r["区分"] == "本会議" for r in total), sum(r["区分"] == "委員会" for r in total),
    sum(r["区分"] == "議員協議会" for r in total), len(todo)))

done = 0
for r in todo:
    if done >= MAX_DAYS:
        break
    fn = r["fileName"]
    log("取得: %s %s %s" % (r["日付"], r["区分"], r["会議名"]))
    res = fetch_day(fn)
    if res is None:
        continue
    text, npos = res
    (MIN / (fn + ".txt")).write_text(text, encoding="utf-8")
    new = not STATUS_CSV.exists()
    with open(STATUS_CSV, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["fileName", "日付", "会議名", "発言位置", "「○」の発言数", "文字数", "取得日時"])
        w.writerow([fn, r["日付"], r["会議名"], npos, count_speeches(text), len(text), datetime.datetime.now(datetime.timezone.utc).isoformat()])
    log("  %s: 発言位置 %d / 本文 %d発言 / %d文字" % (fn, npos, count_speeches(text), len(text)))
    done += 1

remaining = len([r for r in total if not (MIN / (r["fileName"] + ".txt")).exists()])
log("今回の取得 %d日 / 取得回数 %d / 未取得 %d日(残りがあれば、もう一度実行すると続きから進みます)" % (done, REQUESTS, remaining))
log("完了")
if remaining > 0 and args.remaining_exit:
    # 進みがあれば「続きあり」、1日も進まなかったら止まっているので失敗にする(無限に繰り返さない)
    finish(args.remaining_exit if done > 0 else 1)
finish(0)
