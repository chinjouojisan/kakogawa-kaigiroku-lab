#!/usr/bin/env python3
"""build_materials.py — 委員会の配付資料(PDF)へのリンク索引を、会議録と日付・委員会名で結びつけて作る(通信しない)
入力: raw/materials.csv(fetch_materials.py が作る)、各期の data/packs/*/committees.json
出力: all/materials/index.md、all/materials/<年>.md
"""
import argparse
import collections
import csv
import json
import pathlib
import re
from urllib.parse import quote

ap = argparse.ArgumentParser()
ap.add_argument("--csv", default="raw/materials.csv")
ap.add_argument("--packs", default="packs")
ap.add_argument("--data", default="data/packs")
ap.add_argument("--out", default="all")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
src = pathlib.Path(a.csv)
if not src.exists():
    raise SystemExit("materials.csv がないため、資料の索引は作りません")
out = pathlib.Path(a.out) / "materials"
out.mkdir(parents=True, exist_ok=True)
for old in out.glob("*.md"):
    old.unlink()

minutes = {}  # (日付, 委員会名) -> (fileName, 期のフォルダ)
for tj in sorted(pathlib.Path(a.packs).glob("*/term.json")):
    cj = pathlib.Path(a.data) / tj.parent.name / "committees.json"
    if cj.exists():
        for c in json.loads(cj.read_text(encoding="utf-8")):
            minutes[(c["date"], c.get("committee", ""))] = (c["fileName"], tj.parent.name)

def pkey(url):
    from urllib.parse import urlparse
    pth = urlparse(url).path
    m = re.search(r"/files/group/(\d+)/([^/]+)\.pdf$", pth, re.I)
    base = (m.group(1) + "_" + m.group(2)) if m else re.sub(r"[^0-9A-Za-z_.-]", "_", pth.strip("/"))
    return re.sub(r"[^0-9A-Za-z_.-]", "_", base)


TXT = pathlib.Path("raw/materials_text")
rows = list(csv.DictReader(open(src, encoding="utf-8-sig", newline="")))
by = collections.defaultdict(lambda: collections.defaultdict(list))
for r in rows:
    if not r["日付"]:
        continue
    by[r["日付"][:4]][(r["日付"], r["委員会"])].append(r)

idx = ["# 委員会の配付資料(PDF)の索引\n",
       "市議会サイトの「常任委員会資料」ページに載っている資料PDFへのリンクを、会議日ごとに並べたものです。「本文テキスト」のリンクがあるものは、PDFから機械的に取り出した文字です(表や図は崩れることがあります。数字は必ず元のPDFで確かめてください)。リンクがないものは、まだ取り出していません。",
       "会議録がこのデータパックにある会議は、会議録へのリンクを添えています。資料は、会議録に「資料による報告」とだけ書かれている数値や内容を、確かめるときに使います。",
       "資料ページの掲載範囲は令和2年8月から現在までです(それより前は掲載がありません)。\n"]
for y in sorted(by):
    n_days = len(by[y])
    n_pdf = sum(len(v) for v in by[y].values())
    idx.append(f"- [{y}年]({BASE}/{a.out}/materials/{y}.md) 会議日 {n_days} 日 / PDF {n_pdf} 件")
    L = [f"# {y}年の委員会配付資料(PDFへのリンク)\n",
         "資料ページの掲載にもとづく一覧です。日付は、掲載ページの見出し(令和N年M月、M月D日)から機械的に作っています。\n"]
    for (d, com), items in sorted(by[y].items()):
        m = minutes.get((d, com))
        head = f"## {d} {com}"
        if m:
            head += f" — 会議録: [{m[0]}]({BASE}/packs/{m[1]}/committee/{m[0]}.md)"
        else:
            head += " — 会議録: このデータパックには見つかりませんでした"
        L.append(head)
        for it in items:
            line = f"- [{it['表示名']}]({it['URL']})"
            tp = TXT / (pkey(it["URL"]) + ".txt")
            if tp.exists():
                head = tp.read_text(encoding="utf-8")[:700]
                mm = re.search(r"文字数: (\d+) / 状態: ([^\n]+)", head)
                st = mm.group(2) if mm else ""
                line += f" — [本文テキスト]({BASE}/raw/materials_text/{pkey(it['URL'])}.txt)" + (f"({st})" if st and st != "文字あり" else "")
            L.append(line)
        L.append("")
    (out / f"{y}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
(out / "index.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
print("資料の索引", len(by), "年分,", len(rows), "件")
