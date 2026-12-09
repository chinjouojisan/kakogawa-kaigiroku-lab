#!/usr/bin/env python3
"""build_stats.py — 議員ごとの「発言回数・発言文字数」の集計(事実の数字。通信しない・AIも使わない)
出力: all/stats/ ... index.md、<期>.md、<期>_members.csv、<期>_committee.csv、<期>_meetings.csv、
      all_members_by_fy.csv(全期・年度別)、all_members_total.csv(全期の合計)
区分(重複なし。足し合わせると、数えた発言の全部):
  質問           … 一般質問・代表質問での、質問した議員本人の発言
  本会議その他   … 本会議での、質問以外の議員の発言(質疑・討論・提案説明など)
  委員会         … 常任委員会などでの、委員長・副委員長以外としての発言
  委員長等       … 委員会での、委員長・副委員長としての発言(議事進行を含む)
  議長等         … 本会議での、議長・副議長としての発言(議事進行を含む)
「活動量」を比べるときは、委員長等・議長等を除いた3区分(質問・本会議その他・委員会)を使う(議事進行の影響を除く)。
年度: 4月〜翌年3月(令和7年度 = 2025年4月〜2026年3月)。
"""
import argparse
import csv
import json
import pathlib
from collections import defaultdict

ap = argparse.ArgumentParser()
ap.add_argument("--packs", default="packs")
ap.add_argument("--data", default="data/packs")
ap.add_argument("--out", default="all")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
out = pathlib.Path(a.out) / "stats"
out.mkdir(parents=True, exist_ok=True)
for f in out.glob("*"):
    f.unlink()

DEF = ["- 発言: 会議録の「○」で始まる1つの発言(1回の発言)の数です。",
       "- 発言文字数: 発言の本文の文字数です(「○名前(役職)」の見出しは含みません。空白・改行を含みます)。",
       "- 区分(重なりなし):",
       "  - 質問: 一般質問・代表質問での、質問した議員本人の発言(市側の答弁は含みません)。",
       "  - 本会議その他: 本会議での、質問以外の議員の発言(質疑・討論・提案説明など)。",
       "  - 委員会: 常任委員会などでの、委員長・副委員長以外としての発言。",
       "  - 委員長等: 委員会での、委員長・副委員長としての発言(議事進行を含む)。",
       "  - 議長等: 本会議での、議長・副議長としての発言(議事進行を含む)。",
       "- 活動量として比べるときは、「委員長等」と「議長等」を除いた3区分(質問・本会議その他・委員会)を使います。議事進行の影響を除くためです(議員マップでは、委員長・副委員長・議長・副議長を活動量から除き、役職加算で調整しています)。",
       "- 年度: 4月〜翌年3月です(令和7年度 = 2025年4月〜2026年3月)。期(任期)は7月で切り替わるため、期ごとの表では、期をまたぐ年度は2つの表に分かれます。年度別の全期の表は all_members_by_fy.csv です。",
       "- 出席: 会議録の「出席した委員」の欄に載った会議、または、その会議で発言した会議の数です(欄が読み取れない会議があるため)。",
       "- 数えていないもの: 議員協議会(発言は議長・議会運営委員長の議事進行だけのため)、特別委員会など、解析で委員会として読み取れなかった会議、議員が議長・委員長でない場面の、発言者の表記が読み取れなかった発言。",
       "- これらは事実の数字で、評価ではありません。委員会の所属や任期の長さが人によって違うので、人どうし・期どうしの単純な比較には向きません。",
       "- 数字は、解析のしかたで多少ずれることがあります。確かめるときは、会議ごとのCSVと、会議録の本文を見てください。\n"]


def fy(date):
    y, m = int(date[:4]), int(date[5:7])
    return y if m >= 4 else y - 1


def fyname(y):
    return f"令和{y - 2018}年度" if y >= 2019 else f"平成{y - 1988}年度"


COLS = ["一般質問回数", "代表質問回数", "質問発言回数", "質問発言文字数", "本会議その他発言回数", "本会議その他発言文字数",
        "委員会出席会議数", "委員会発言のあった会議数", "委員会発言回数", "委員会発言文字数",
        "委員長等発言回数", "委員長等発言文字数", "議長等発言回数", "議長等発言文字数"]
HEAD = ["一般質問", "代表質問", "質問 回数", "質問 文字数", "本会議その他 回数", "本会議その他 文字数", "委員会 出席会議", "委員会 発言のあった会議",
        "委員会 回数", "委員会 文字数", "委員長等 回数", "委員長等 文字数", "議長等 回数", "議長等 文字数"]

ALLFY = defaultdict(lambda: defaultdict(int))
NAMES = {}
index = ["# 議員ごとの発言回数・発言文字数(期ごと・年度ごとの集計)\n",
         "AIが数えやすいように、質問・本会議・委員会での発言の回数・文字数を集計したものです。表(.md)と、計算に使えるCSVがあります。",
         "全期・年度別: " + f"[議員×年度別CSV]({BASE}/{a.out}/stats/all_members_by_fy.csv) / [議員別の全期合計CSV]({BASE}/{a.out}/stats/all_members_total.csv)\n",
         "## 数え方"] + DEF + ["## 期ごとの集計"]
for tj in sorted(pathlib.Path(a.packs).glob("*/term.json")):
    d = tj.parent
    t = d.name
    term = json.loads(tj.read_text(encoding="utf-8"))
    dd = pathlib.Path(a.data) / t
    names = {m["id"]: m["name"] for m in json.loads((dd / "members.json").read_text(encoding="utf-8"))}
    NAMES.update(names)
    C = json.loads((dd / "committees.json").read_text(encoding="utf-8"))
    Q = json.loads((dd / "questions.json").read_text(encoding="utf-8"))
    P = json.loads((dd / "plenary_days.json").read_text(encoding="utf-8"))
    if not C or "chair_speeches" not in C[0] or not P or "member_speeches" not in P[0]:
        index.append(f"- {term['label']}: 集計は未作成(解析のやり直しが必要)")
        continue
    S = defaultdict(lambda: defaultdict(int))
    FY = defaultdict(lambda: defaultdict(int))
    CM = defaultdict(lambda: defaultdict(int))
    meet_rows = []

    def add(mid, date, key, v):
        S[mid][key] += v
        FY[(mid, fy(date))][key] += v
        ALLFY[(mid, fy(date))][key] += v

    qsum = defaultdict(lambda: [0, 0])  # (本会議ファイル, 議員) -> 質問での発言(回数, 文字数)
    for q in Q:
        mid, date = q["member"], q["date"]
        k = "代表質問回数" if q["type"] == "代表質問" else "一般質問回数"
        add(mid, date, k, 1)
        add(mid, date, "質問発言回数", q["member_speeches"])
        add(mid, date, "質問発言文字数", q.get("member_chars", 0))
        qsum[(q["minutes_file"], mid)][0] += q["member_speeches"]
        qsum[(q["minutes_file"], mid)][1] += q.get("member_chars", 0)
    for p in P:
        for mid in set(p["member_speeches"]) | set(p["chair_speeches"]):
            n_all, ch_all = p["member_speeches"].get(mid, 0), p["member_chars"].get(mid, 0)
            nq, cq = qsum.get((p["fileName"], mid), [0, 0])
            n_o, c_o = max(n_all - nq, 0), max(ch_all - cq, 0)
            if n_o:
                add(mid, p["date"], "本会議その他発言回数", n_o)
                add(mid, p["date"], "本会議その他発言文字数", c_o)
            if p["chair_speeches"].get(mid):
                add(mid, p["date"], "議長等発言回数", p["chair_speeches"][mid])
                add(mid, p["date"], "議長等発言文字数", p["chair_chars"].get(mid, 0))
    for c in C:
        if c["kind"] == "議員協議会":
            continue
        att = {x["id"] for x in c.get("attendees", []) if x.get("id")}
        spk = set(c["member_speeches"])
        for mid in att | spk:
            n_all, ch_all = c["member_speeches"].get(mid, 0), c["member_chars"].get(mid, 0)
            n_c, ch_c = c["chair_speeches"].get(mid, 0), c["chair_chars"].get(mid, 0)
            n, ch = n_all - n_c, ch_all - ch_c
            add(mid, c["date"], "委員会出席会議数", 1)
            if n:
                add(mid, c["date"], "委員会発言のあった会議数", 1)
                add(mid, c["date"], "委員会発言回数", n)
                add(mid, c["date"], "委員会発言文字数", ch)
            if n_c:
                add(mid, c["date"], "委員長等発言回数", n_c)
                add(mid, c["date"], "委員長等発言文字数", ch_c)
            cm = CM[(mid, c["committee"])]
            cm["出席会議数"] += 1
            cm["発言のあった会議数"] += 1 if n else 0
            cm["発言回数"] += n
            cm["発言文字数"] += ch
            cm["委員長等回数"] += n_c
            cm["委員長等文字数"] += ch_c
            meet_rows.append([c["date"], c["committee"], c["fileName"], mid, names.get(mid, ""), 1, n, ch, n_c, ch_c])
    ids = sorted(set(S) | set(names))
    with (out / f"{t}_members.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["議員ID", "議員名"] + COLS)
        for mid in ids:
            w.writerow([mid, names.get(mid, "")] + [S[mid].get(c_, 0) for c_ in COLS])
    with (out / f"{t}_committee.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["議員ID", "議員名", "委員会", "出席会議数", "発言のあった会議数", "発言回数(委員長等を除く)", "発言文字数(委員長等を除く)", "委員長等の発言回数", "委員長等の発言文字数"])
        for (mid, cn), v in sorted(CM.items()):
            w.writerow([mid, names.get(mid, ""), cn, v["出席会議数"], v["発言のあった会議数"], v["発言回数"], v["発言文字数"], v["委員長等回数"], v["委員長等文字数"]])
    with (out / f"{t}_meetings.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["日付", "委員会", "会議録ID", "議員ID", "議員名", "出席", "発言回数(委員長等を除く)", "発言文字数(委員長等を除く)", "委員長等の発言回数", "委員長等の発言文字数"])
        for r in sorted(meet_rows):
            w.writerow(r)
    L = [f"# 発言回数・発言文字数 {term['label']}({term['date_from']}〜{term['date_to']})\n", "## 数え方"] + DEF
    L.append("## 議員別(人物ID順。並びは優劣ではありません。数字は、回数 / 文字数)\n")
    L.append("| 議員 | 一般質問 | 代表質問 | 質問 | 本会議その他 | 委員会 出席会議 | 委員会 発言のあった会議 | 委員会 | 委員長等 | 議長等 |")
    L.append("|---|---|---|---|---|---|---|---|---|---|")
    for mid in ids:
        g = S[mid].get
        L.append(f"| {names.get(mid, mid)}({mid}) | {g('一般質問回数', 0)} | {g('代表質問回数', 0)} | {g('質問発言回数', 0):,} / {g('質問発言文字数', 0):,} | "
                 f"{g('本会議その他発言回数', 0):,} / {g('本会議その他発言文字数', 0):,} | {g('委員会出席会議数', 0)} | {g('委員会発言のあった会議数', 0)} | "
                 f"{g('委員会発言回数', 0):,} / {g('委員会発言文字数', 0):,} | {g('委員長等発言回数', 0):,} / {g('委員長等発言文字数', 0):,} | {g('議長等発言回数', 0):,} / {g('議長等発言文字数', 0):,} |")
    L += ["", "## 年度別・詳しい表(CSV)",
          f"- [議員別]({BASE}/{a.out}/stats/{t}_members.csv) / [議員×委員会別]({BASE}/{a.out}/stats/{t}_committee.csv) / [会議ごと]({BASE}/{a.out}/stats/{t}_meetings.csv) / [全期・議員×年度別]({BASE}/{a.out}/stats/all_members_by_fy.csv)"]
    (out / f"{t}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    index.append(f"- {term['label']}: [表]({BASE}/{a.out}/stats/{t}.md) / [議員別CSV]({BASE}/{a.out}/stats/{t}_members.csv) / [議員×委員会別CSV]({BASE}/{a.out}/stats/{t}_committee.csv) / [会議ごとCSV]({BASE}/{a.out}/stats/{t}_meetings.csv)")
(out / "index.md").write_text("\n".join(index) + "\n", encoding="utf-8")
if ALLFY:
    with (out / "all_members_by_fy.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["議員ID", "議員名", "年度(開始年)", "年度"] + COLS)
        for (mid, y), v in sorted(ALLFY.items(), key=lambda x: (x[0][0], x[0][1])):
            w.writerow([mid, NAMES.get(mid, ""), y, fyname(y)] + [v.get(c_, 0) for c_ in COLS])
    tot = defaultdict(lambda: defaultdict(int))
    for (mid, y), v in ALLFY.items():
        for k, n in v.items():
            tot[mid][k] += n
    with (out / "all_members_total.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["議員ID", "議員名"] + COLS)
        for mid in sorted(tot):
            w.writerow([mid, NAMES.get(mid, "")] + [tot[mid].get(c_, 0) for c_ in COLS])
print("発言回数・文字数の集計:", len(ALLFY), "行(議員×年度)")
