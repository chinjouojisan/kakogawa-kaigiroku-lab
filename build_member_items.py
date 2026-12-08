#!/usr/bin/env python3
"""build_member_items.py — 議員ごとに「どの議題で発言したか」の一覧を作る(通信しない・AIも使わない)
入力: all/items/*/*.md(build_items.py の出力)。出力: all/members/<ID>_items.md と、議員ページへのリンク行。
発言の数は、探すための目安です(多い少ないに優劣はありません)。"""
import argparse
import collections
import pathlib
import re
import unicodedata
from memberspeech import Speakers

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="all")
ap.add_argument("--data", default="data/packs")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
SP = Speakers(a.data)
out = pathlib.Path(a.out)
rows = collections.defaultdict(list)
for f in sorted((out / "items").glob("*/*.md")):
    t = f.read_text(encoding="utf-8")
    fm, _, body = t.partition("\n---\n")
    meta = dict(re.findall(r"^(date|kind|meeting|item): (.*)$", fm, re.M))
    cnt = collections.Counter()
    for ln in body.split("\n"):
        mid = SP.who(ln)
        if mid:
            cnt[mid] += 1
    for mid, n in cnt.items():
        rows[mid].append((meta.get("date", ""), meta.get("kind", ""), meta.get("meeting", ""), meta.get("item", "")[:120], n, f.parent.name, f.stem))
for mid, rs in sorted(rows.items()):
    rs.sort()
    nm = SP.names.get(mid, mid)
    L = [f"---\nid: {mid}\nname: {nm}\n---\n# {nm}議員が発言した議題(委員会・本会議。日付順)\n",
         "委員会と本会議の会議録を議題ごとに切ったファイル(items/)から、その議員の発言(「○」で始まる行)を機械的に数えた一覧です。評価や要約ではありません。",
         "- 数字は、その議題での発言の数(探すための目安)です。多い・少ないに優劣はありません。",
         "- 姓だけで呼ばれる発言は、同じ姓の議員がいない場合だけ数えています(橋本・山本・藤原など同姓の議員は、フルネームの発言だけ)。取りこぼしがあります。",
         "- 一般質問・代表質問は、質問ごとに各期の q/ にあります(ここには含みません)。\n"]
    for d, k, m, it, n, y, stem in rs:
        L.append(f"- {d} {k} {m} 【{it}】 発言{n}件 [{stem}]({BASE}/{a.out}/items/{y}/{stem}.md)")
    (out / "members" / f"{mid}_items.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    mp = out / "members" / f"{mid}.md"
    if mp.exists():
        s = mp.read_text(encoding="utf-8")
        mark = f"- 議題別の発言の一覧: "
        if mark not in s:
            s = s.rstrip("\n") + f"\n\n## 議題別の発言(委員会・本会議)\n\n{mark}[{nm}_議題別]({BASE}/{a.out}/members/{mid}_items.md)(議題 {len(rs)} 件)\n"
            mp.write_text(s, encoding="utf-8")
print(f"議員別の議題一覧: {len(rows)} 人")
