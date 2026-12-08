#!/usr/bin/env python3
"""build_items.py — 委員会・本会議の会議録を、議題(◎の見出し)ごとの小さなファイルに分ける(通信しない・AIも使わない)
出力: all/items/<西暦>/<会議録ID>_<連番>.md ... 1つの議題の審議だけ(原文のまま)
      all/items/index.md と all/items/index_<西暦>Q<四半期>.md ... 日付・会議・議題名・字数・リンクの一覧(議題名から探せる)
本会議の一般質問・代表質問・総括質問は、質問ごとに q/ に分けてあるので、ここには作らない。
議題名は、会議録の見出し(◎)の文字。本会議の議案は、議事日程の件名を添える。
"""
import argparse
import collections
import json
import pathlib
import re
import unicodedata

ap = argparse.ArgumentParser()
ap.add_argument("--packs", default="packs")
ap.add_argument("--data", default="data/packs")
ap.add_argument("--out", default="all")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
nf = lambda s: unicodedata.normalize("NFKC", s)  # noqa: E731
OUT = pathlib.Path(a.out) / "items"
OUT.mkdir(parents=True, exist_ok=True)
import shutil
for old in OUT.iterdir():
    shutil.rmtree(old) if old.is_dir() else old.unlink()

HEAD = re.compile(r"^[\s　]*◎(.*)$")
SKIP = re.compile(r"(会議録署名議員の指名|会期の決定|^日程第\d+\s*(散会|閉会|休会)|^散会|^閉会)")
QSKIP = re.compile(r"(一般質問|代表質問|総括質問)")
PART = 35000

items = []  # dict
for tj in sorted(pathlib.Path(a.packs).glob("*/term.json")):
    d = tj.parent
    dd = pathlib.Path(a.data) / d.name
    plen = json.loads((dd / "plenary_days.json").read_text(encoding="utf-8")) if (dd / "plenary_days.json").exists() else []
    com = json.loads((dd / "committees.json").read_text(encoding="utf-8"))
    for kind, days, sub in (("本会議", plen, "plenary"), ("委員会", com, "committee")):
        for day in days:
            f = d / sub / (day["fileName"] + ".md")
            if not f.exists():
                continue
            # 本会議の議案の件名(議事日程から)
            titles = {}
            for x in day.get("agenda", []):
                m = re.search(r"(議案|報告|請願|陳情|発議案|決議案|意見書案|認定|諮問)第\s*(\d+)\s*号", nf(x))
                if m:
                    titles[(m.group(1), int(m.group(2)))] = re.sub(r"^第\s*\d+\s*", "", x).strip()
            lines = f.read_text(encoding="utf-8").split("\n")
            starts = [i for i, l in enumerate(lines) if HEAD.match(l)]
            label = day.get("committee") if kind == "委員会" else day.get("meeting", "")
            for n, st in enumerate(starts, 1):
                en = starts[n] if n < len(starts) else len(lines)
                heading = HEAD.match(lines[st]).group(1).strip()
                hn = nf(heading)
                if SKIP.search(hn) or (kind == "本会議" and QSKIP.search(hn)):
                    continue
                title = heading
                if kind == "本会議":
                    ex = [titles.get((m.group(1), int(m.group(2)))) for m in re.finditer(r"(議案|報告|請願|陳情|発議案|決議案|意見書案|認定|諮問)第\s*(\d+)\s*号", hn)]
                    ex = [e for e in ex if e]
                    if ex:
                        title = heading + " 〔議事日程の件名: " + " ／ ".join(ex[:6]) + "〕"
                body = [l for l in lines[st:en]]
                text = "\n".join(body).strip("\n")
                items.append({"date": day["date"], "kind": kind, "label": label.strip(), "fid": day["fileName"], "n": n,
                              "title": title, "text": text, "rel": f"{d.as_posix()}/{sub}/{day['fileName']}.md"})

items.sort(key=lambda x: (x["date"], x["fid"], x["n"]))
rows = collections.defaultdict(list)
nfiles = 0
for it in items:
    y = it["date"][:4]
    (OUT / y).mkdir(exist_ok=True)
    text = it["text"]
    parts = []
    if len(text) <= PART:
        parts = [text]
    else:
        cur, size = [], 0
        for ln in text.split("\n"):
            if cur and size + len(ln) > PART:
                parts.append("\n".join(cur))
                cur, size = [], 0
            cur.append(ln)
            size += len(ln) + 1
        if cur:
            parts.append("\n".join(cur))
    for p, ptxt in enumerate(parts, 1):
        name = f"{it['fid']}_{it['n']:02d}" + (f"-{p}" if len(parts) > 1 else "")
        fm = ["---", f"date: {it['date']}", f"kind: {it['kind']}", f"meeting: {it['label']}", f"item: {it['title']}",
              f"source_file: {BASE}/{it['rel']}", "note: 会議録の本文のまま(要約ではない)。1つの議題の審議だけを切り出したもの。" + (f"長いため {len(parts)} 分割の {p} 番目。" if len(parts) > 1 else ""), "---", ""]
        (OUT / y / (name + ".md")).write_text("\n".join(fm) + ptxt + "\n", encoding="utf-8")
        nfiles += 1
        q = (int(it["date"][5:7]) - 1) // 3 + 1
        rows[(y, q)].append(f"- {it['date']} {it['kind']} {it['label']} 【{it['title'][:150]}】 {len(text)}字" + (f"({len(parts)}分割: {p}/{len(parts)})" if len(parts) > 1 else "") +
                            f" [{name}]({BASE}/{a.out}/items/{y}/{name}.md)")
I = ["# 議題別ページの入口(委員会・本会議)\n",
     "会議録を、議題(会議録の見出し「◎」)ごとに切り分けた小さなファイルです。話題の語を決めなくても、議題名の一覧から探せます。",
     "本文は会議録のまま(要約・評価はありません)。1つの議題の審議だけが入っているので、会議の全文を開くより小さく読めます。",
     "本会議の一般質問・代表質問・総括質問は、質問ごとに各期の q/ に分けてあるので、ここにはありません。",
     "議題名は、会議録の見出しの文字です(本会議の議案は、議事日程の件名を添えています)。市民の言葉とは違う言い方のことがあります。",
     "一覧は四半期ごとです。日付順に並んでいます。字数が多い議題は、分割しています。\n"]
for (y, q), ls in sorted(rows.items()):
    fn = f"index_{y}Q{q}.md"
    (OUT / fn).write_text(f"# 議題の一覧 {y}年 第{q}四半期(1〜3月は第1)\n\n" + "\n".join(ls) + "\n", encoding="utf-8")
    I.append(f"- [{y}年 第{q}四半期]({BASE}/{a.out}/items/{fn}) 議題 {len(ls)} 件")
(OUT / "index.md").write_text("\n".join(I) + "\n", encoding="utf-8")
print(f"議題別 {len(items)} 件 / {nfiles} ファイル / 一覧 {len(rows)} 個")
