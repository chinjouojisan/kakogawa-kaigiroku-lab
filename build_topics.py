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


ITEM = re.compile(r"(議案|請願|陳情|認定|諮問|承認|同意|発議|報告|意見書案|決議案|発議案)\s*第\s*(\d+)\s*号")
DECIDE = re.compile(r"(と決定|決定しました|決定いたしました|可決|否決|不採択|採択|認定されました|承認されました|同意されました|賛成多数|賛成少数|全会一致|挙手多数|挙手少数)")
STRICT = re.compile(r"(決定|可決|否決|不採択|採択|賛成多数です|賛成少数です|賛成多数でございます|賛成少数でございます|挙手多数|挙手少数)")


def extract_results(text, kind):
    """会議録の本文から、件名(議案第N号・請願第N号など)ごとの「結果の文」を、本文のまま集める。
    直前に出てきた件名に、決定の文を結びつける機械的な方法。まとめて審議した件は、ずれることがある。"""
    res = {}
    cur = None
    lines = text.split("\n")
    start_item = re.compile(r"^\s*(?:○[^\s　]*[\s　]+)?(議案|請願|陳情|認定|諮問|承認|同意|発議|報告|意見書案|決議案|発議案)\s*第\s*(\d+)\s*号\s*[、,]")
    vote_item = re.compile(r"(議案|請願|陳情|認定|諮問|承認|同意|発議|報告|意見書案|決議案|発議案)\s*第\s*(\d+)\s*号[^。]{0,12}(について|を採決|を議題)")
    decision = re.compile(r"^(よって|したがって|従って|委員会は|本[案件請陳議]|賛成多数|賛成少数|挙手多数|挙手少数|全会一致|異議なし)")
    for i, ln in enumerate(lines):
        body = re.sub(r"^○[^\s　]*[\s　]+", "", ln).strip()
        m = start_item.match(ln) or vote_item.search(ln)
        if m:
            cur = (m.group(1), int(m.group(2)))
        elif kind == "c" and body.startswith("◎"):
            mm = ITEM.search(body)
            cur = (mm.group(1), int(mm.group(2))) if mm else None
        if cur is None or not body:
            continue
        if not decision.match(body) or len(body) > 130:
            continue
        if "採決します" in body or "賛成の方は" in body:
            continue
        if not re.search(r"(決定|可決|否決|採択|認定|承認|同意|賛成多数|賛成少数|全会一致|挙手多数|挙手少数)", body):
            continue
        txt = body
        if re.match(r"^(賛成多数|賛成少数|挙手多数|挙手少数)", body) and "決定" not in body and i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if nxt and not nxt.startswith("○"):
                txt = body + " " + nxt
        lst = res.setdefault(cur, [])
        if txt not in lst:
            lst.append(txt)
    return res


def agenda_lines(day):
    ag = day.get("agenda") or []
    if isinstance(ag, str):
        ag = [ag]
    return [nf(x).strip() for x in ag if x and nf(x).strip()]


_CJK = re.compile(r"(?<=[\u3040-\u30ff\u3400-\u9fff])[ \u3000]+(?=[\u3040-\u30ff\u3400-\u9fff])")


def squeeze_cjk(t):
    return _CJK.sub("", t)


MAT = []  # (日付, 委員会, 資料名, 本文テキストの相対パス, 元PDF, 本文)
mt_dir = pathlib.Path("raw/materials_text")
if mt_dir.exists():
    for f in sorted(mt_dir.glob("*.txt")):
        t = nf(f.read_text(encoding="utf-8"))
        m1 = re.search(r"会議日: (\S+) / 委員会: ([^\n]+)", t)
        m2 = re.search(r"資料名: ([^\n]+)", t)
        m3 = re.search(r"元のPDF: (\S+)", t)
        if m1:
            MAT.append((m1.group(1), m1.group(2).strip(), m2.group(1).strip() if m2 else "", "raw/materials_text/" + f.name, m3.group(1) if m3 else "", squeeze_cjk(t.split("-----", 1)[-1])))
MAT.sort()

FIN = []  # (種別, 見出し, 資料名, 議決状況, 本文テキストの相対パス, 元PDF, 本文)
fd_dir = pathlib.Path("raw/finance_text")
if fd_dir.exists():
    for f in sorted(fd_dir.glob("*.txt")):
        t = nf(f.read_text(encoding="utf-8"))
        m1 = re.search(r"種別: (\S+) / 見出し: ([^\n]*?) / 議決状況: ([^\n]*)", t)
        m2 = re.search(r"資料名: ([^\n]+)", t)
        m3 = re.search(r"元のPDF: (\S+)", t)
        if m1:
            FIN.append((m1.group(1), m1.group(2).strip(), m2.group(1).strip() if m2 else "", m1.group(3).strip(), "raw/finance_text/" + f.name, m3.group(1) if m3 else "", squeeze_cjk(t.split("-----", 1)[-1])))
FIN.sort()
M_MIN = 3

MATDAY = {}
for d_, com_, nm_, rel_, pdf_, body_ in MAT:
    MATDAY.setdefault((d_, com_), []).append((nm_, rel_, pdf_, body_))


def mat_links(date, com, kws):
    """同じ会議日・同じ委員会の資料のうち、語が出るものの本文テキストへのリンク"""
    out_ = []
    for nm_, rel_, pdf_, body_ in MATDAY.get((date, com), []):
        n_ = count(body_, kws)
        if n_ >= 1:
            out_.append(f"[{nm_}の本文]({link(rel_)})({n_}回)")
    return (" 【この日の資料: " + "、".join(out_[:6]) + "】") if out_ else ""


RES = {}
for (k, fid), txt in cache.items():
    if k in ("c", "p") and txt:
        RES[(k, fid)] = extract_results(txt, k)

index = []
for tp in T:
    kws = [nf(k) for k in tp["keywords"]]
    L = [f"# 話題: {tp['name']}\n",
         f"- 検索に使った語(どれか1つでも本文に出れば該当): {'、'.join(tp['keywords'])}",
         "- これは語の一致による機械的な一覧です。要約・評価・AIの解釈は入っていません。語を含まない言い換えの発言は拾えていません。",
         f"- 数字は、本文にその語(上のどれか)が出る回数です。質問は{Q_MIN}回以上、委員会は{C_MIN}回以上、本会議の日は{P_MIN}回以上のものを載せています。",
         "- 並びは日付順です。リンク先が本文の全文です。",
         "- 議題の行の「【結果の文】」は、その会議録の本文から、直前に出てきた件名に結びつけて機械的に抜いた決定の文です(要約ではなく、本文のまま)。まとめて審議した件では、別の件の結果が混じることがあるので、必ずリンク先の本文で確かめてください。\n"]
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
                    rr = RES.get(("p" if kind == "本会議" else "c", day["fileName"]), {})
                    texts = []
                    for x in hit[:4]:
                        mi = ITEM.search(x)
                        r = rr.get((mi.group(1), int(mi.group(2)))) if mi else None
                        texts.append(x + (" 【結果の文: " + " ／ ".join(r[:3]) + "】" if r else ""))
                    ml = mat_links(day["date"], day.get("committee", ""), kws) if kind == "委員会" else ""
                    ag_rows.append((day["date"], day["fileName"], f"- {day['date']} {kind} {day.get('committee') or day.get('meeting', '')} "
                                    f"[{day['fileName']}]({link(rel + '/' + sub + '/' + day['fileName'] + '.md')}) 議題: " + " / ".join(texts) + ml))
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
                cs.append((c["date"], c["fileName"], f"- {c['date']} {c.get('committee', '')} [{c['fileName']}]({link(rel + '/committee/' + c['fileName'] + '.md')}) {n}回(要点筆記)" + mat_links(c["date"], c.get("committee", ""), kws)))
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
    mrows = []
    for d, com, nm, rel, pdf, body in MAT:
        n = count(body, kws)
        if n >= M_MIN:
            mrows.append(f"- {d} {com} {nm} [本文テキスト]({link(rel)}) / [元のPDF]({pdf}) {n}回")
    if mrows:
        L.append("## 委員会の配付資料(PDFから機械的に取り出した文字に、語が出るもの。全期の合計)")
        L.append("")
        L.append(f"資料の本文は表や図が崩れることがあります。数字は元のPDFで確かめてください。語が{M_MIN}回以上出るものを載せています。{len(mrows)} 件")
        L += mrows[:150]
        if len(mrows) > 150:
            L.append(f"(ほか {len(mrows) - 150} 件は省略。資料の索引 materials/ から探してください)")
        L.append("")
        total += len(mrows)
    frows = []
    for kind_, h_, nm_, st_, rel_, pdf_, body_ in FIN:
        n = count(body_, kws)
        if n >= M_MIN:
            ann = "【案(議決前)】" if re.search(r"[（(]案[）)]", nm_) else ""
            frows.append(f"- {kind_} {nm_} {ann}({h_}{(' / ' + st_) if st_ else ''}) [本文テキスト]({link(rel_)}) / [元のPDF]({pdf_}) {n}回")
    if frows:
        L.append("## 予算・決算の書類(PDFから機械的に取り出した文字に、語が出るもの。全期の合計)")
        L.append("")
        L.append(f"表は崩れることがあります。数字は元のPDFで確かめてください。「(案)」は議決前の案です。語が{M_MIN}回以上出るものを載せています。{len(frows)} 件")
        L += frows[:80]
        if len(frows) > 80:
            L.append(f"(ほか {len(frows) - 80} 件は省略。予算・決算の索引 finance/ から探してください)")
        L.append("")
        total += len(frows)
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
