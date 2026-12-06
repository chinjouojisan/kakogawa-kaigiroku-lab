#!/usr/bin/env python3
"""build_topics.py — 話題ページを作る(通信しない・AIも使わない。語の一致だけ)
topics.json の各話題について、各期のパックから次を機械的に集めて all/topic/<slug>.md に書く:
  ・議題(請願・陳情・議案・審議事項)の件名に語が出る会議日(本会議・委員会)
  ・語が一定回数以上出る一般質問・代表質問
  ・語が一定回数以上出る委員会の会議録
  ・語が多く出る本会議の日(一般質問日は複数の質問を含む)
使い方: python build_topics.py --repo chinjouojisan/kakogawa-kaigiroku-lab
"""
import argparse
import json
import pathlib
import re
import unicodedata
from urllib.parse import quote

ap = argparse.ArgumentParser()
ap.add_argument("--packs", default="packs")
ap.add_argument("--data", default="data/packs")
ap.add_argument("--out", default="all")
ap.add_argument("--topics", default="topics.json")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
nf = lambda s: unicodedata.normalize("NFKC", s)  # noqa: E731
T = json.loads(pathlib.Path(a.topics).read_text(encoding="utf-8"))["topics"]
out = pathlib.Path(a.out) / "topic"
out.mkdir(parents=True, exist_ok=True)
for old in out.glob("*.md"):
    old.unlink()

Q_MIN, C_MIN, P_MIN = 2, 5, 12
terms = []
for tj in sorted(pathlib.Path(a.packs).glob("*/term.json")):
    d = tj.parent
    t = json.loads(tj.read_text(encoding="utf-8"))
    dd = pathlib.Path(a.data) / d.name
    t["dir"] = d
    t["Q"] = json.loads((dd / "questions.json").read_text(encoding="utf-8"))
    t["C"] = json.loads((dd / "committees.json").read_text(encoding="utf-8"))
    pj = dd / "plenary_days.json"
    t["P"] = json.loads(pj.read_text(encoding="utf-8")) if pj.exists() else []
    terms.append(t)
terms.sort(key=lambda t: t.get("first_date") or "")


def link(rel):
    return f"{BASE}/{quote(rel, safe='/')}"


def count(text, kws):
    return sum(text.count(k) for k in kws)


# 本文をNFKCで一度だけ読む
cache = {}
for t in terms:
    d = t["dir"]
    for q in t["Q"]:
        f = d / "q" / (q["id"] + ".md")
        cache[("q", q["id"])] = nf(f.read_text(encoding="utf-8")) if f.exists() else ""
    for c in t["C"]:
        f = d / "committee" / (c["fileName"] + ".md")
        cache[("c", c["fileName"])] = nf(f.read_text(encoding="utf-8")) if f.exists() else ""
    for p in t["P"]:
        f = d / "plenary" / (p["fileName"] + ".md")
        cache[("p", p["fileName"])] = nf(f.read_text(encoding="utf-8")) if f.exists() else ""


def agenda_lines(day):
    ag = day.get("agenda") or []
    if isinstance(ag, str):
        ag = [ag]
    return [nf(x).strip() for x in ag if x and nf(x).strip()]


index = []
for tp in T:
    kws = [nf(k) for k in tp["keywords"]]
    L = [f"# 話題: {tp['name']}\n",
         f"- 検索に使った語(どれか1つでも本文に出れば該当): {'、'.join(tp['keywords'])}",
         "- これは語の一致による機械的な一覧です。要約・評価・AIの解釈は入っていません。語を含まない言い換えの発言は拾えていません。",
         f"- 数字は、本文にその語(上のどれか)が出る回数です。質問は{Q_MIN}回以上、委員会は{C_MIN}回以上、本会議の日は{P_MIN}回以上のものを載せています。",
         "- 並びは日付順です。リンク先が本文の全文です。\n"]
    total = 0
    for t in terms:
        d = t["dir"]
        rel = d.as_posix()
        sec = []
        # 議題(件名)
        ag_rows = []
        for kind, days in (("本会議", t["P"]), ("委員会", t["C"])):
            for day in days:
                hit = [x for x in agenda_lines(day) if any(k in x for k in kws)]
                if hit:
                    sub = "plenary" if kind == "本会議" else "committee"
                    ag_rows.append((day["date"], day["fileName"], f"- {day['date']} {kind} {day.get('committee') or day.get('meeting', '')} "
                                    f"[{day['fileName']}]({link(rel + '/' + sub + '/' + day['fileName'] + '.md')}) 議題: " + " / ".join(hit[:4])))
        if ag_rows:
            sec.append(f"### 議題(件名)に出る会議日 {len(ag_rows)} 日")
            sec += [r[2] for r in sorted(ag_rows)]
        qs = []
        for q in t["Q"]:
            n = count(cache[("q", q["id"])], kws)
            if n >= Q_MIN:
                qs.append((q["date"], q["id"], f"- {q['date']} {q['member_name']} {q['type']} [{q['id']}]({link(rel + '/q/' + q['id'] + '.md')}) {n}回"))
        if qs:
            sec.append(f"### 一般質問・代表質問 {len(qs)} 件")
            sec += [r[2] for r in sorted(qs)]
        cs = []
        for c in t["C"]:
            n = count(cache[("c", c["fileName"])], kws)
            if n >= C_MIN:
                cs.append((c["date"], c["fileName"], f"- {c['date']} {c.get('committee', '')} [{c['fileName']}]({link(rel + '/committee/' + c['fileName'] + '.md')}) {n}回(要点筆記)"))
        if cs:
            sec.append(f"### 委員会・協議会の記録 {len(cs)} 件")
            sec += [r[2] for r in sorted(cs)]
        ps = []
        for p in t["P"]:
            n = count(cache[("p", p["fileName"])], kws)
            if n >= P_MIN:
                ps.append((p["date"], p["fileName"], f"- {p['date']} {p.get('meeting', '')} {p.get('number', '')} [{p['fileName']}]({link(rel + '/plenary/' + p['fileName'] + '.md')}) {n}回"))
        if ps:
            sec.append(f"### 本会議の日(語が多く出る日。一般質問の日は複数の質問を含みます) {len(ps)} 日")
            sec += [r[2] for r in sorted(ps)]
        if sec:
            total += len(ag_rows) + len(qs) + len(cs) + len(ps)
            L.append(f"## {t['label']}")
            L += ["", *sec, ""]
    if total == 0:
        L.append("(該当なし)")
    (out / (tp["slug"] + ".md")).write_text("\n".join(L) + "\n", encoding="utf-8")
    index.append((tp, total))

I = ["# 話題ページの入口(全期)\n",
     "話題ごとに、質問・委員会・請願や議案の件名・本会議の日を、日付順に1か所へ並べたページです。語の一致による機械的な一覧で、要約や評価は含みません。\n",
     "ここにない話題は、語索引(all/term/index.md)で語を引いてください。\n"]
for tp, n in index:
    I.append(f"- [{tp['name']}]({BASE}/{a.out}/topic/{tp['slug']}.md) (語: {'、'.join(tp['keywords'])} / 該当 {n} 項目)")
(out / "index.md").write_text("\n".join(I) + "\n", encoding="utf-8")
print("話題ページ", len(index), "件 を作りました")
