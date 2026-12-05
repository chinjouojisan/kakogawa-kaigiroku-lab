#!/usr/bin/env python3
"""validate.py — 更新のたびに、パックの出来を規則で確かめる(通信しない・AIも使わない)
- 問題があれば終了コード1(ワークフローが失敗し、GitHubからメールが届く。公開はされない)
- どの場合も、人が確認するためのレポート(--report)を書く: 結果、今回増えた質問と会議日、注意点
- --map に、えいいちさんの議員マップの一般質問のCSV(列: 日付,議員名,種別。種別は省略可)を置くと、全期の質問と照合する(失敗にはしない)
使い方: python validate.py --pack-dir packs/2026-07 --data-dir data/packs/2026-07 --old-term old_term.json --old-questions old_questions.json
"""
import argparse
import csv
import datetime
import json
import pathlib
import re
import sys
import unicodedata

ap = argparse.ArgumentParser()
ap.add_argument("--pack-dir", required=True)
ap.add_argument("--data-dir", required=True)
ap.add_argument("--old-term", default="")
ap.add_argument("--old-questions", default="")
ap.add_argument("--status", default="raw/fetch_status.csv")
ap.add_argument("--report", default="reports/latest.md")
ap.add_argument("--map", default="compare/map_questions.csv")
ap.add_argument("--all-data", default="data/packs")
a = ap.parse_args()

nf = lambda s: re.sub(r"\s+", "", unicodedata.normalize("NFKC", s)).replace("﨑", "崎").replace("髙", "高")  # noqa: E731
fails, warns = [], []
D = pathlib.Path(a.data_dir)
term = json.loads((pathlib.Path(a.pack_dir) / "term.json").read_text(encoding="utf-8"))
Q = json.loads((D / "questions.json").read_text(encoding="utf-8"))
M = json.loads((D / "members.json").read_text(encoding="utf-8"))
C = json.loads((D / "committees.json").read_text(encoding="utf-8"))
P = json.loads((D / "plenary_days.json").read_text(encoding="utf-8")) if (D / "plenary_days.json").exists() else []
d_from = term.get("date_from") or "0000-00-00"
d_to = term.get("date_to") or "9999-99-99"

# 1) 取得: 発言位置の数と、本文の「○」の数が一致しているか
bad_status = []
if pathlib.Path(a.status).exists():
    with open(a.status, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if d_from <= r["日付"] <= d_to and r["発言位置"] != r["「○」の発言数"]:
                bad_status.append(r["fileName"])
if bad_status:
    fails.append("取得した本文の発言数が、発言位置の数と合わない日があります: " + "、".join(bad_status))

# 2) 解析: 規則に合わなかった場所
unm = []
up = D / "unmatched.csv"
if up.exists():
    with open(up, encoding="utf-8-sig", newline="") as f:
        unm = list(csv.DictReader(f))
hard = [r for r in unm if not re.search(r"持ち越し", r["理由"])]
soft = [r for r in unm if re.search(r"持ち越し", r["理由"])]
if hard:
    fails.append("解析できなかった箇所が %d 件あります(data の unmatched.csv): " % len(hard) + "、".join("%s:%s" % (r["fileName"], r["理由"]) for r in hard[:5]))
if soft:
    warns.append("議事日程にあるのに登壇が見つからない質問者が %d 件(翌日への持ち越しの可能性。次の会議日の取得後に解消するか確認)" % len(soft))

# 3) 議員名簿(定数31)
n = len(M)
if n > 34 or (n < 25 and n > 0):
    fails.append("議席表の議員が %d人です(定数31から外れています。期間に別の期が混ざっているか、議席表の読み取りの失敗の可能性)" % n)
elif n == 0 and (P or C):
    fails.append("議員名簿が空です")

# 4) 質問のまとまりの大きさ・中身
odd = [q["id"] for q in Q if q["chars"] < 1500 or q["chars"] > 80000]
if odd:
    fails.append("大きさが普通でない質問があります(1,500字未満または80,000字超): " + "、".join(odd[:8]))
few = [q["id"] for q in Q if q["member_speeches"] < 2 or q["official_speeches"] < 1]
if few:
    fails.append("議員の発言が2件未満、または答弁が無い質問があります: " + "、".join(few[:8]))
low = [q["id"] for q in Q if q["conf"] < 0.9]
if low:
    warns.append("確信度0.9未満の質問 %d 件: %s" % (len(low), "、".join(low[:8])))
out_of = [q["id"] for q in Q if not (d_from <= q["date"] <= d_to)]
if out_of:
    fails.append("期間外の質問が混ざっています: " + "、".join(out_of[:8]))
dups = sorted({(q["date"], q["member"]) for q in Q if sum(1 for x in Q if (x["date"], x["member"]) == (q["date"], q["member"])) > 1})
if dups:
    warns.append("同じ日に同じ議員の質問が2件以上: " + "、".join("%s %s" % d for d in dups[:5]))

# 5) 前回からの変化(減っていないか)
new_q, new_days = [], []
old_ids = set()
if a.old_questions and pathlib.Path(a.old_questions).exists():
    oq = json.loads(pathlib.Path(a.old_questions).read_text(encoding="utf-8"))
    old_ids = {q["id"] for q in oq}
    lost = old_ids - {q["id"] for q in Q}
    if lost:
        fails.append("前回あった質問が消えています: " + "、".join(sorted(lost)[:8]))
    new_q = [q for q in Q if q["id"] not in old_ids]
if a.old_term and pathlib.Path(a.old_term).exists():
    ot = json.loads(pathlib.Path(a.old_term).read_text(encoding="utf-8"))
    for k, label in (("plenary_days", "本会議の日数"), ("committee_days", "委員会等の日数"), ("questions", "質問の数")):
        if term.get(k, 0) < ot.get(k, 0):
            fails.append("%sが前回より減っています(%s → %s)" % (label, ot.get(k), term.get(k)))
    new_days = [d for d in P + C if d["date"] > (ot.get("last_date") or "")]

# 6) えいいちさんの議員マップとの照合(任意)
map_report = []
mp = pathlib.Path(a.map)
if mp.exists():
    allq = []
    for qp in sorted(pathlib.Path(a.all_data).glob("*/questions.json")):
        allq += json.loads(qp.read_text(encoding="utf-8"))
    mine = {}
    for q in allq:
        mine.setdefault((q["date"], nf(q["member_name"])), []).append(q)
    rows = []
    with open(mp, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("日付") and r.get("議員名"):
                rows.append(r)
    hit, miss = 0, []
    for r in rows:
        d = unicodedata.normalize("NFKC", r["日付"]).strip().replace("/", "-")
        m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", d)
        key = ("%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) if m else d, nf(r["議員名"]))
        if key in mine:
            hit += 1
        else:
            miss.append("%s %s" % key)
    in_range = {(q["date"], nf(q["member_name"])) for q in allq}
    rows_keys = set()
    for r in rows:
        d = unicodedata.normalize("NFKC", r["日付"]).strip().replace("/", "-")
        m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", d)
        rows_keys.add(("%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3))) if m else d, nf(r["議員名"])))
    dates = sorted({k[0] for k in rows_keys})
    lo, hi = (dates[0], dates[-1]) if dates else ("", "")
    extra = sorted(k for k in in_range if lo <= k[0] <= hi and k not in rows_keys)
    map_report = [
        "## 議員マップとの照合(参考。失敗にはしません)",
        "- マップ側 %d 件(%s〜%s)のうち、自動抽出に一致 %d 件(%.1f%%)" % (len(rows), lo, hi, hit, 100.0 * hit / max(len(rows), 1)),
        "- マップにあって自動抽出に無い: %d 件 %s" % (len(miss), "、".join(miss[:15])),
        "- 自動抽出にあってマップに無い(同じ期間内): %d 件 %s" % (len(extra), "、".join("%s %s" % k for k in extra[:15])),
    ]

# ---- レポート ----
now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
R = ["# 更新の確認レポート", "",
     "- 実行: %s" % now,
     "- 対象: %s(%s〜%s)" % (term.get("label", ""), term.get("date_from", ""), term.get("date_to", "")),
     "- 結果: **%s**" % ("失敗(公開していません。下の「失敗」を確認してください)" if fails else "合格"),
     "- 質問 %d 件 / 本会議 %d 日 / 委員会・協議会 %d 日 / 議員 %d 人" % (len(Q), len(P), len(C), len(M)), ""]
if fails:
    R += ["## 失敗"] + ["- " + x for x in fails] + [""]
if warns:
    R += ["## 注意(失敗ではありません)"] + ["- " + x for x in warns] + [""]
R += ["## 今回増えたもの(人が確認する場所)"]
if new_q:
    R += ["### 質問 %d 件" % len(new_q)] + ["- %s %s %s [%s] 確信度%.2f" % (q["date"], q["member_name"], q["type"], q["id"], q["conf"]) for q in new_q]
if new_days:
    R += ["### 会議日 %d 日" % len(new_days)] + ["- %s %s %s [%s]" % (d["date"], d.get("kind", ""), d.get("meeting", ""), d["fileName"]) for d in sorted(new_days, key=lambda x: x["date"])]
if not new_q and not new_days:
    R += ["- 今回は、新しい質問・会議日はありませんでした。"]
R += [""] + map_report
rp = pathlib.Path(a.report)
rp.parent.mkdir(parents=True, exist_ok=True)
rp.write_text("\n".join(R) + "\n", encoding="utf-8")
print("\n".join(R))
sys.exit(1 if fails else 0)
