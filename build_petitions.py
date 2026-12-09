#!/usr/bin/env python3
"""build_petitions.py — 請願・陳情ごとの審議の索引(通信しない・AIも使わない)
入力: all/items/(build_items.pyの出力)と data/packs/*/members.json
出力: all/petitions/index.md、<年度>.md(請願・陳情ごとの表)、members.md(議員ごとの一覧)
内容は会議録の事実だけ: 件名、委員会の審査日、委員会で発言した委員、本会議で討論に立った議員、会議録にある決定の文。
賛成・反対の立場、採否の評価はしません(立場は、リンク先の本文で確かめます)。
"""
import argparse
import collections
import pathlib
import re
import unicodedata

from memberspeech import Speakers

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data/packs")
ap.add_argument("--out", default="all")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
nf = lambda s: unicodedata.normalize("NFKC", s)  # noqa: E731
SP = Speakers(a.data)
OUT = pathlib.Path(a.out) / "petitions"
OUT.mkdir(parents=True, exist_ok=True)
for f in OUT.glob("*.md"):
    f.unlink()
NUM = re.compile(r"(請願|陳情)第\s*(\d+)\s*号")
CHAIRROLE = re.compile(r"(副委員長|委員長|副議長|議長)")
DECIDE = re.compile(r"[^。\n]*(採択|不採択|継続審査|趣旨|取り下げ|撤回)[^。\n]*(決定|承認|許可)[^。\n]*。?")


def fy(d):
    y, m = int(d[:4]), int(d[5:7])
    return y if m >= 4 else y - 1


def fyname(y):
    return f"令和{y - 2018}年度" if y >= 2019 else f"平成{y - 1988}年度"


def role_chair(line):
    head = re.split(r"[\s　]{2,}", nf(line[1:]), maxsplit=1)[0][:30]
    return bool(re.match(r"(副委員長|委員長|副議長|議長)", head)) or bool(re.search(r"(副委員長|委員長|副議長|議長)($|\(|（)", head))


def front(txt):
    fm = {}
    m = re.match(r"---\n(.*?)\n---\n", txt, re.S)
    for l in m.group(1).split("\n"):
        if ": " in l:
            k, v = l.split(": ", 1)
            fm[k] = v
    return fm, txt[m.end():]


P = {}  # (fy, 種別, 番号) -> dict


def rec(key):
    return P.setdefault(key, {"title": "", "com": [], "pl": []})


files = sorted(pathlib.Path(a.out, "items").glob("*/*.md"))
for f in files:
    fm, body = front(f.read_text(encoding="utf-8"))
    item = fm.get("item", "")
    if not NUM.search(nf(item)) and not re.search(r"請願|陳情", item):
        continue
    d, kind = fm["date"], fm["kind"]
    link = f"{BASE}/{a.out}/items/{f.parent.name}/{f.name}"
    lines = body.split("\n")
    if kind == "委員会":
        nums = list(dict.fromkeys(NUM.findall(nf(item))))
        if not nums:
            continue
        spk = collections.OrderedDict()
        dec = ""
        chair = False
        for l in lines:
            if l.startswith("○"):
                chair = role_chair(l)
                if not chair:
                    mid = SP.who(l)
                    if mid:
                        spk[mid] = 1
            if chair:
                mm = DECIDE.search(nf(l))
                if mm:
                    dec = mm.group(0).strip()
        title = re.sub(r"^.*?第\s*[\d０-９]+\s*号[\s　]*", "", item).strip()
        for t, n in nums:
            r = rec((fy(d), t, int(n)))
            if len(nums) == 1 and title and not r["title"]:
                r["title"] = title
            r["com"].append({"date": d, "meeting": fm["meeting"], "link": link, "spk": list(spk), "dec": dec})
    else:
        cur = None
        segs = collections.OrderedDict()
        who = None
        for l in lines:
            if l.startswith("○"):
                if re.match(r"○(議長|副議長)", nf(l)):
                    who = "gicho"
                else:
                    who = SP.who(l) if not role_chair(l) else "other"
                    if who and who != "other" and cur:
                        segs[cur]["spk"][who] = 1
            if who == "gicho":
                ms = NUM.findall(nf(l))
                if ms and re.search(r"について|を採決|を議題", nf(l)):
                    cur = (ms[-1][0], int(ms[-1][1]))
                    segs.setdefault(cur, {"spk": collections.OrderedDict(), "dec": ""})
                elif cur:
                    mm = DECIDE.search(nf(l))
                    if mm:
                        segs[cur]["dec"] = mm.group(0).strip()
        for (t, n), v in segs.items():
            rec((fy(d), t, n))["pl"].append({"date": d, "link": link, "spk": list(v["spk"]), "dec": v["dec"]})

nm = lambda mid: SP.names.get(mid, mid)  # noqa: E731
byfy = collections.defaultdict(list)
for (y, t, n), v in P.items():
    byfy[y].append((t, n, v))
mem = collections.defaultdict(lambda: {"pl": [], "com": []})
index = ["# 請願・陳情の審議の索引\n",
         "請願・陳情ごとに、「委員会で発言した委員」と「本会議で討論に立った議員」を、会議録から拾って並べた索引です。議員ごとの一覧(members.md)もあります。",
         "## 見方・数え方",
         "- 委員会: その請願・陳情を審査した会議で、委員長・副委員長以外として発言した委員です。質疑・意見の発言を含みます。",
         "- 本会議: 委員長報告のあとの「質疑・討論」で、議長に指名されて発言した議員です(請願・陳情ごとに、議長の進行の言葉で区切っています)。",
         "- 決定の文: 会議録にある、委員長や議長の決定の文を、そのまま写しています(拾えないものは空欄)。",
         "- 賛成・反対の立場、採否の評価は、ここにはありません。立場は、リンク先の本文で確かめてください。",
         "- 番号は年度(4月〜翌3月)ごとの番号です。同じ番号が別の年度にあります。件名は、委員会の見出しから拾っているため、委員会の記録がないものは空欄です。",
         "- 本会議のリンクは、その日の「請願」の審議全体(複数の請願をまとめて審議)の本文です。該当する請願の番号の箇所を探してください。",
         "- 本会議のリンクは、その日の「請願」の審議全体(複数の請願をまとめて審議)の本文です。該当する請願の番号の箇所を探してください。",
         "- 姓だけで呼ばれる発言は、同じ姓の議員がいると判定できず、漏れることがあります。取りこぼしがありえるので、「いない」と断定せず、本文で確かめてください。\n",
         "## 年度別"]
for y in sorted(byfy):
    L = [f"# 請願・陳情の審議 {fyname(y)}\n", "| 番号 | 件名 | 委員会の審査 | 委員会で発言した委員 | 本会議の討論者 | 決定の文(会議録のまま) |", "|---|---|---|---|---|---|"]
    for t, n, v in sorted(byfy[y], key=lambda x: (x[0], x[1])):
        com = " ".join(f"[{c['date']}]({c['link']})" for c in v["com"]) or "—"
        cs = list(dict.fromkeys(m for c in v["com"] for m in c["spk"]))
        ps = list(dict.fromkeys(m for p in v["pl"] for m in p["spk"]))
        pl = " ".join(f"[{p['date']}]({p['link']})" for p in v["pl"])
        dec = " / ".join(dict.fromkeys(x["dec"] for x in v["pl"] + v["com"] if x["dec"]))[:200]
        L.append(f"| {t}第{n}号 | {v['title'][:60]} | {com} | {'、'.join(nm(m) for m in cs)} | {'、'.join(nm(m) for m in ps)}{(' ' + pl) if pl else ''} | {dec} |")
        for m in cs:
            mem[m]["com"].append((y, t, n, v["title"], v["com"][0]["link"]))
        for m in ps:
            mem[m]["pl"].append((y, t, n, v["title"], v["pl"][0]["link"]))
    (OUT / f"{y}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    index.append(f"- [{fyname(y)}]({BASE}/{a.out}/petitions/{y}.md) 請願・陳情 {len(byfy[y])} 件")
index.append(f"\n- [議員ごとの一覧]({BASE}/{a.out}/petitions/members.md)")
(OUT / "index.md").write_text("\n".join(index) + "\n", encoding="utf-8")
M = ["# 議員ごとの請願・陳情の審議の一覧\n", "議員が、委員会で発言した、または本会議で討論に立った請願・陳情です(数え方は index.md の「見方・数え方」と同じ)。並びは人物ID順で、優劣ではありません。\n"]
for mid in sorted(mem):
    v = mem[mid]
    M.append(f"## {nm(mid)}({mid}) 本会議の討論 {len(v['pl'])}件 / 委員会での発言 {len(v['com'])}件\n")
    if v["pl"]:
        M.append("本会議で討論に立った:")
        M += [f"- {fyname(y)} {t}第{n}号 {ti[:50]} [本文]({lk})" for y, t, n, ti, lk in sorted(v["pl"])]
    if v["com"]:
        M.append("委員会で発言した:")
        M += [f"- {fyname(y)} {t}第{n}号 {ti[:50]} [本文]({lk})" for y, t, n, ti, lk in sorted(v["com"])]
    M.append("")
(OUT / "members.md").write_text("\n".join(M) + "\n", encoding="utf-8")
print("請願・陳情の索引:", len(P), "件 /", len(mem), "人")
