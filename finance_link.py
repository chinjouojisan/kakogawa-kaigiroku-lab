"""finance_link.py — 議案(予算・決算)と、予算・決算の書類(PDF)を、機械的に結びつける(通信しない)
対応づけの規則(推測はしない):
 1. 会議名の「令和N年第M回」が同じ(書類の見出しの「令和N年第M回市議会」と、会議録の会議名)
 2. 件名に「決算」→ 種別が決算の書類 / 件名に「予算」→ 種別が予算の書類
 3. 年度が両方に書いてあれば、同じ年度
 4. 水道事業・下水道事業の書類は、その会計の議案にだけ。それ以外の書類(各会計・予算概要・説明書など)は、水道・下水道以外の議案に
結果は「同じ会議の関連書類」であって、個々の議案と書類の中身が一致する保証ではない。
"""
import csv
import pathlib
import re
import unicodedata
from urllib.parse import quote, urlparse

nf = lambda s: unicodedata.normalize("NFKC", s)  # noqa: E731


def pkey(url):
    p = urlparse(url).path
    m = re.search(r"/files/group/(\d+)/([^/]+)\.pdf$", p, re.I)
    base = (m.group(1) + "_" + m.group(2)) if m else re.sub(r"[^0-9A-Za-z_.-]", "_", p.strip("/"))
    return re.sub(r"[^0-9A-Za-z_.-]", "_", base)


def _fy(*ss):
    for s in ss:
        m = re.search(r"(令和|平成)\s*(\d+)年度", nf(s))
        if m:
            return m.group(1) + m.group(2)
    return None


def _acct(s):
    s = nf(s)
    if "下水道" in s:
        return "gesui"
    if "水道" in s:
        return "suido"
    return "other"


def _sess(s):
    m = re.search(r"(令和|平成)\s*(\d+)年\s*第\s*(\d+)回", nf(s))
    return (m.group(1) + m.group(2), m.group(3)) if m else None


class FinanceLinker:
    def __init__(self, base, csv_path="raw/finance.csv", text_dir="raw/finance_text"):
        self.docs = {}
        p = pathlib.Path(csv_path)
        if not p.exists():
            return
        for r in csv.DictReader(open(p, encoding="utf-8-sig", newline="")):
            s = _sess(r["見出し2"])
            if not s:
                continue
            name = re.sub(r"\s*\(PDFファイル.*$", "", nf(r["表示名"])).strip()
            tx = pathlib.Path(text_dir) / (pkey(r["URL"]) + ".txt")
            self.docs.setdefault(s, []).append({
                "kind": r["種別"], "name": name, "fy": _fy(r["見出し1"], r["表示名"]), "acct": _acct(name),
                "status": r["議決状況"].strip(), "pdf": r["URL"],
                "text": (base + "/" + str(tx).replace("\\", "/")) if tx.exists() else "",
                "draft": bool(re.search(r"[(（]案[)）]", name)),
            })

    def match(self, meeting, title):
        s = _sess(meeting)
        t = nf(title)
        if not s or s not in self.docs:
            return []
        kind = "決算" if "決算" in t else ("予算" if "予算" in t else None)
        if not kind:
            return []
        fy = _fy(t)
        ta = _acct(t)
        out = []
        for d in self.docs[s]:
            if d["kind"] != kind:
                continue
            if fy and d["fy"] and fy != d["fy"]:
                continue
            if d["acct"] in ("suido", "gesui"):
                if d["acct"] != ta:
                    continue
            elif ta in ("suido", "gesui") and ("各会計" not in d["name"] and "概要" not in d["name"] and "説明書" not in d["name"]):
                continue
            out.append(d)
        return out

    def render(self, docs):
        parts = []
        for d in docs:
            s = f"{d['name']}{'【案(議決前)】' if d['draft'] else ''}"
            links = f"[元のPDF]({d['pdf']})"
            if d["text"]:
                links = f"[本文テキスト]({quote(d['text'], safe=':/')}) / " + links
            parts.append(f"{s}({links})")
        return " ・ ".join(parts)
