#!/usr/bin/env python3
"""build_finance.py — 予算・決算の書類(PDF)の索引を作る(通信しない)
入力: raw/finance.csv(fetch_finance.py)、raw/finance_text/*.txt(fetch_pdftext.py --csv raw/finance.csv が作る)
出力: all/finance/index.md、all/finance/<種別>_<年度>.md ... 年度ごとに、書類の区分・議決状況・PDF・本文テキストへのリンク
区分は表示名から機械的に分けるだけで、中身の解釈はしない。「(案)」の付く書類は、議決前の案として区別する。
"""
import argparse
import collections
import csv
import pathlib
import re
import unicodedata
from urllib.parse import quote, urlparse

ap = argparse.ArgumentParser()
ap.add_argument("--csv", default="raw/finance.csv")
ap.add_argument("--text", default="raw/finance_text")
ap.add_argument("--out", default="all")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
src = pathlib.Path(a.csv)
if not src.exists():
    raise SystemExit("finance.csv がないため、予算・決算の索引は作りません")
nf = lambda s: unicodedata.normalize("NFKC", s)  # noqa: E731
out = pathlib.Path(a.out) / "finance"
out.mkdir(parents=True, exist_ok=True)
for old in out.glob("*.md"):
    old.unlink()


def pkey(url):
    p = urlparse(url).path
    m = re.search(r"/files/group/(\d+)/([^/]+)\.pdf$", p, re.I)
    base = (m.group(1) + "_" + m.group(2)) if m else re.sub(r"[^0-9A-Za-z_.-]", "_", p.strip("/"))
    return re.sub(r"[^0-9A-Za-z_.-]", "_", base)


def fiscal(h1, title):
    for s in (h1, title):
        m = re.search(r"令和\s*(\d+)年度", nf(s))
        if m:
            return "令和%d年度" % int(m.group(1))
        m = re.search(r"平成\s*(\d+)年度", nf(s))
        if m:
            return "平成%d年度" % int(m.group(1))
    return "年度不明"


def category(kind, h1, title):
    t = nf(title)
    if "広報" in t:
        return "広報紙"
    if "記者会見" in t:
        return "記者会見資料・ポイント"
    if "ポイント" in t:
        return "決算のポイント"
    if "予算概要" in t:
        return "予算概要"
    if "補正" in t:
        return "補正予算"
    if "説明書" in t:
        return "説明書"
    if "報告書" in t:
        return "決算報告書"
    if "事項別" in t:
        return "事項別明細書資料"
    if "水道" in t or "下水道" in t:
        return "水道・下水道の会計"
    return "予算" if kind == "予算" else "決算"


rows = list(csv.DictReader(open(src, encoding="utf-8-sig", newline="")))
by = collections.defaultdict(list)
for r in rows:
    by[(r["種別"], fiscal(r["見出し1"], r["表示名"]))].append(r)


def order(k):
    m = re.match(r"(令和|平成)(\d+)", k[1])
    y = (2018 if m.group(1) == "令和" else 1988) + int(m.group(2)) if m else 0
    return (k[0], -y)


idx = ["# 予算・決算の書類(PDF)の索引\n",
       "市の「予算」「決算」のページに載っている書類のPDFへのリンクを、年度ごとに並べたものです。区分は表示名から機械的に付けています。",
       "「(案)」と付く書類は、議決前の案です。議決後の版と内容が違うことがあるので、議決状況(原案どおり可決・認定)を確かめてください。",
       "「本文テキスト」のリンクがあるものは、PDFから機械的に取り出した文字です。表は崩れることがあります。数字は必ず元のPDFで確かめてください。",
       "予算・決算の書類は、会議録の議案(議案第N号)と、年度と会議名で結びつけて探します(all/bills/ の年別ページ)。\n"]
for k in sorted(by, key=order):
    kind, fy = k
    name = f"{kind}_{fy}"
    n = len(by[k])
    nt = 0
    L = [f"# {kind}の書類: {fy}\n", f"掲載ページ: {by[k][0]['掲載ページ']}\n"]
    grp = collections.defaultdict(list)
    for r in by[k]:
        grp[(r["見出し1"], r["見出し2"], r["議決状況"])].append(r)
    for (h1, h2, st), items in grp.items():
        L.append(f"## {h1} {h2}".strip() + (f" — {st}" if st else ""))
        for it in items:
            cat = category(kind, h1, it["表示名"])
            ann = "【案(議決前)】" if re.search(r"[（(]案[）)]", nf(it["表示名"])) else ""
            line = f"- [{cat}] {ann}[{it['表示名']}]({it['URL']})"
            tp = pathlib.Path(a.text) / (pkey(it["URL"]) + ".txt")
            if tp.exists():
                head = tp.read_text(encoding="utf-8")[:900]
                mm = re.search(r"ページ数: (\d+) / 文字数: (\d+) / 状態: ([^\n]+)", head)
                info = f"{mm.group(1)}ページ・{mm.group(3)}" if mm else ""
                line += f" — [本文テキスト]({BASE}/{a.text}/{pkey(it['URL'])}.txt)" + (f"({info})" if info else "")
                nt += 1
            L.append(line)
        L.append("")
    (out / f"{name}.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    idx.append(f"- [{kind} {fy}]({BASE}/{a.out}/finance/{quote(name)}.md) PDF {n} 件(本文テキストあり {nt} 件)")
(out / "index.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
print("予算・決算の索引", len(by), "ページ,", len(rows), "件")
