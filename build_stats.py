#!/usr/bin/env python3
"""build_stats.py — 議員ごとの「発言回数・発言文字数」の集計(事実の数字。通信しない・AIも使わない)
出力: all/stats/index.md、<期>.md(表)、<期>_members.csv(議員別)、<期>_committee.csv(議員×委員会別)、<期>_meetings.csv(会議ごと)
定義:
 - 発言: 会議録の「○」で始まる1つの発言(1回の登壇・発言)。
 - 発言文字数: 発言の本文の文字数(「○名前(役職)」の見出しは除く。空白・改行を含む)。
 - 委員会: 常任委員会など。委員長・副委員長としての議事進行の発言も含む。議員協議会は、別に数える。
 - 出席: 会議録の「出席した委員」欄に載った会議の数。
 - 質問: 一般質問・代表質問での、質問した議員本人の発言(市側の答弁は含まない)。
数字は探すための事実で、評価ではない。委員会の数や任期の長さが違うので、人どうし・期どうしの単純な比較はできない。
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
       "- 委員会: 常任委員会など。委員長・副委員長としての議事進行の発言も、数に含みます。",
       "- 数えていないもの: 議員協議会(発言者の書き方が違うため)、本会議での質疑・討論・採決(一般質問・代表質問以外)、特別委員会など、解析で委員会として読み取れなかった会議。",
       "- 出席: 会議録の「出席した委員」の欄に載った会議、または、その会議で発言した会議の数です(欄が読み取れない会議があるため)。",
       "- 質問: 一般質問・代表質問での、質問した議員本人の発言です(市側の答弁は含みません)。",
       "- これらは事実の数字で、評価ではありません。委員会の所属や任期の長さが人によって違うので、人どうし・期どうしの単純な比較には向きません。",
       "- 欠けている可能性: 会議録の書き方が違う会議、名簿と名前が合わない発言は、数えられていません。\n"]
index = ["# 議員ごとの発言回数・発言文字数(期ごとの集計)\n", "AIが数えやすいように、委員会と質問での発言の回数・文字数を、期ごとに集計したものです。表(.md)と、計算に使えるCSVがあります。\n", "## 数え方"] + DEF + ["## 期ごとの集計"]
for tj in sorted(pathlib.Path(a.packs).glob("*/term.json")):
    d = tj.parent
    t = d.name
    term = json.loads(tj.read_text(encoding="utf-8"))
    dd = pathlib.Path(a.data) / t
    names = {m["id"]: m["name"] for m in json.loads((dd / "members.json").read_text(encoding="utf-8"))}
    C = json.loads((dd / "committees.json").read_text(encoding="utf-8"))
    Q = json.loads((dd / "questions.json").read_text(encoding="utf-8"))
    if not C or "member_chars" not in C[0]:
        index.append(f"- {term['label']}: 文字数の集計は未作成(解析のやり直しが必要)")
        continue
    S = defaultdict(lambda: defaultdict(int))
    CM = defaultdict(lambda: defaultdict(int))
    meet_rows = []
    for c in C:
        if c["kind"] == "議員協議会":
            continue
        kind = "委員会"
        att = {x["id"] for x in c.get("attendees", []) if x.get("id")}
        spk = set(c["member_speeches"])
        for mid in att | spk:
            n = c["member_speeches"].get(mid, 0)
            ch = c["member_chars"].get(mid, 0)
            key = "委員会"
            S[mid][key + "出席会議数"] += 1
            if n:
                S[mid][key + "発言のあった会議数"] += 1
                S[mid][key + "発言回数"] += n
                S[mid][key + "発言文字数"] += ch
            cm = CM[(mid, c["committee"])]
            cm["出席会議数"] += 1
            cm["発言のあった会議数"] += 1 if n else 0
            cm["発言回数"] += n
            cm["発言文字数"] += ch
            meet_rows.append([c["date"], c["committee"], c["fileName"], mid, names.get(mid, ""), 1 if (mid in att or n) else 0, n, ch])
    for q in Q:
        mid = q["member"]
        k = q["type"] if q["type"] in ("一般質問", "代表質問") else "一般質問"
        S[mid][k + "回数"] += 1
        S[mid]["質問発言回数"] += q["member_speeches"]
        S[mid]["質問発言文字数"] += q.get("member_chars", 0)
    cols = ["一般質問回数", "代表質問回数", "質問発言回数", "質問発言文字数", "委員会出席会議数", "委員会発言のあった会議数", "委員会発言回数", "委員会発言文字数"]
    ids = sorted(set(S) | set(names))
    with (out / f"{t}_members.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["議員ID", "議員名"] + cols)
        for mid in ids:
            w.writerow([mid, names.get(mid, "")] + [S[mid].get(c_, 0) for c_ in cols])
    with (out / f"{t}_committee.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["議員ID", "議員名", "委員会", "出席会議数", "発言のあった会議数", "発言回数", "発言文字数"])
        for (mid, cn), v in sorted(CM.items()):
            w.writerow([mid, names.get(mid, ""), cn, v["出席会議数"], v["発言のあった会議数"], v["発言回数"], v["発言文字数"]])
    with (out / f"{t}_meetings.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["日付", "委員会", "会議録ID", "議員ID", "議員名", "出席", "発言回数", "発言文字数"])
        for r in sorted(meet_rows):
            w.writerow(r)
    L = [f"# 発言回数・発言文字数 {term['label']}({term['date_from']}〜{term['date_to']})\n", "## 数え方"] + DEF
    L.append("## 議員別(人物ID順。並びは優劣ではありません)\n")
    L.append("| 議員 | 一般質問 | 代表質問 | 質問の発言回数 | 質問の発言文字数 | 委員会 出席 | 委員会 発言のあった会議 | 委員会 発言回数 | 委員会 発言文字数 |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    for mid in ids:
        L.append(f"| {names.get(mid, mid)}({mid}) | " + " | ".join(f"{S[mid].get(c_, 0):,}" for c_ in cols) + " |")
    L += ["", "## 詳しい表(CSV)",
          f"- [議員別]({BASE}/{a.out}/stats/{t}_members.csv) / [議員×委員会別]({BASE}/{a.out}/stats/{t}_committee.csv) / [会議ごと]({BASE}/{a.out}/stats/{t}_meetings.csv)"]
    (out / f"{t}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    index.append(f"- {term['label']}: [表]({BASE}/{a.out}/stats/{t}.md) / [議員別CSV]({BASE}/{a.out}/stats/{t}_members.csv) / [議員×委員会別CSV]({BASE}/{a.out}/stats/{t}_committee.csv) / [会議ごとCSV]({BASE}/{a.out}/stats/{t}_meetings.csv)")
(out / "index.md").write_text("\n".join(index) + "\n", encoding="utf-8")
print("発言回数・文字数の集計:", len(index) - 12 if len(index) > 12 else len(index))
