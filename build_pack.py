#!/usr/bin/env python3
"""build_pack.py — 加古川市議会の会議録から「AIが読めるデータパック」を作る(通信しない)
入力: kakogawa_parse.py の出力(data/members.json, questions.json, committees.json)と、raw/minutes/*.txt
出力: --out 以下に README_FOR_AI.md, index.md, all_questions.md, keyword_index.md, committee_index.md,
      members/Kxxx.md, q/<質問ID>.md, committee/<fileName>.md, term/<先頭1文字>.md
質問・委員会の本文は会議録から機械的に切り出す(要約・評価はしない)。
使い方: python build_pack.py --out pack --term-label "令和8年9月〜(現任期)"
"""
import argparse
import collections
import json
import math
import os
import pathlib
import re
import sys
import unicodedata
from urllib.parse import quote

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import kakogawa_parse as kp  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--minutes", default="raw/minutes")
ap.add_argument("--data", default="data")
ap.add_argument("--out", default="pack")
ap.add_argument("--city", default="加古川市")
ap.add_argument("--date-from", default="")
ap.add_argument("--date-to", default="")
ap.add_argument("--term-label", default="令和8年9月〜(現任期)")
ap.add_argument("--base", default="https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/pack")
a = ap.parse_args()

nf = lambda s: unicodedata.normalize("NFKC", s).replace("﨑", "崎")  # noqa: E731
D = pathlib.Path(a.data)
M = json.loads((D / "members.json").read_text(encoding="utf-8"))
Q = json.loads((D / "questions.json").read_text(encoding="utf-8"))
C = json.loads((D / "committees.json").read_text(encoding="utf-8"))
P = json.loads((D / "plenary_days.json").read_text(encoding="utf-8")) if (D / "plenary_days.json").exists() else []
mem = {m["id"]: m for m in M}
mname = lambda mid: mem[mid]["name"] if mid in mem else mid  # noqa: E731
out = pathlib.Path(a.out)
for d in ("q", "members", "committee", "plenary", "term"):
    (out / d).mkdir(parents=True, exist_ok=True)

# ---- 質問の本文を切り出す(元の行をそのまま) ----
cache = {}


def load(fn):
    if fn not in cache:
        t = pathlib.Path(a.minutes, fn + ".txt").read_text(encoding="utf-8")
        cache[fn] = kp.split_speeches(t)
    return cache[fn]


blocks = {}
for q in Q:
    lines, head, sp = load(q["minutes_file"])
    ls, le = sp[q["start"]]["ls"], sp[q["end"] - 1]["le"]
    blocks[q["id"]] = "\n".join(lines[ls:le]).strip()

# ---- 頻出語(質問ごと) ----
_tok = re.compile(r"[一-龥々]{2,}|[ァ-ヶー]{2,}|[A-Za-z]{3,}")
_tf = {i: collections.Counter(_tok.findall(nf(t))) for i, t in blocks.items()}
_cmp = re.compile(r"[一-龥々]+(?:[ぁ-ん]{1,3}[一-龥々]+)+")
_tfc = {i: collections.Counter(w for w in _cmp.findall(nf(t)) if len(w) <= 12) for i, t in blocks.items()}
_df = collections.Counter(w for c in _tf.values() for w in c)
_N = max(len(_tf), 1)
_stop = {w for w, d in _df.items() if d > _N * 0.35}


_NAMES = {nf(m["name"]).replace(" ", "") for m in M}


def _bad(w):
    return w in _stop or w in _NAMES or w.endswith(("君", "議員", "部長", "課長", "市長", "委員", "さん", "副市長", "局長", "次長", "副課長"))


TERMS = {i: [w for _, w in sorted(((c * math.log(_N / _df[w]) if _N > 1 else c, w) for w, c in _tf[i].items() if not _bad(w) and c >= 3), reverse=True)[:15]] for i in _tf}

TYPE = {"一般質問": "一般質問", "代表質問": "代表質問", "総括質問": "代表質問(会議録では総括質問)"}


def qtitle(q):
    t = (q.get("title_hint") or q.get("first80") or "(冒頭の発言なし)").split(" / ")[0]
    return re.sub(r"\s+", "", t)[:60]


def method(q):
    return {"一括": "一括方式", "一問一答": "一問一答方式"}.get(q.get("method", ""), "")


# ---- q/<ID>.md ----
for q in Q:
    body = blocks[q["id"]]
    meta = f"""---
id: {q['id']}
type: {TYPE.get(q['type'], q['type'])}
date: {q['date']}
meeting: {q['session']}
member: {q['member_name']}({q['member']})
method: {method(q) or '(不明)'}
faction_declared: {q.get('declared_faction') or '(名乗りなし)'}
terms: {'、'.join(TERMS[q['id']])}
answerers: {'、'.join(q.get('answerers', [])) or '(不明)'}
extraction_confidence: {q['conf']}{(' / 注意: ' + '、'.join(q['flags'])) if q['flags'] else ''}
source: 会議録検索システム {a.city}議会 / 会議録ファイル名 {q['minutes_file']}(本文は機械的に切り出した全文。要約ではない)
---
# {q['member_name']}議員 {TYPE.get(q['type'], q['type'])} {q['date']}

"""
    (out / "q" / (q["id"] + ".md")).write_text(meta + body + "\n", encoding="utf-8")

# ---- plenary/<fileName>.md と plenary_index.md(本会議の全日の全文) ----
nq_by_day = collections.Counter(q["minutes_file"] for q in Q)
PL = ["# 本会議の会議日の一覧(日付順。議案の審議・質疑・討論・採決を含め、その日の会議録の全文があります)\n",
      "各行のファイルが、その日の会議録の全文です(plenary/<ファイル名>.md)。議事日程は、会議録の冒頭の「議事日程」から機械的に抜いたもので、長い議案名は折り返しをつないであります。一般質問・代表質問は、質問ごとにも q/<質問ID>.md として切り出してあります。\n"]
for d in P:
    fn = d["fileName"]
    text = pathlib.Path(a.minutes, fn + ".txt").read_text(encoding="utf-8").strip()
    ag = [x for x in d["agenda"] if not re.match(r"^第\s*\d+ (会議録署名議員の指名|諸報告)$", x)]
    meta = f"""---
file: {fn}
kind: 本会議
date: {d['date']}
meeting: {d['meeting']}{d.get('number') and (' ' + d['number']) or ''}
questions_in_this_day: {nq_by_day.get(fn, 0)}
source: 会議録検索システム {a.city}議会 / 会議録ファイル名 {fn}(本文はそのまま。要約ではない)
---
# {d['meeting']} {d.get('number', '')} {d['date']}

"""
    (out / "plenary" / (fn + ".md")).write_text(meta + text + "\n", encoding="utf-8")
    PL.append(f"- {d['date']} {d['meeting']}{d.get('number') and (' ' + d['number']) or ''} [{fn}](plenary/{fn}.md)({d['chars']}字、質問{nq_by_day.get(fn, 0)}件) 議事:{' / '.join(ag)[:420]}")
(out / "plenary_index.md").write_text("\n".join(PL) + "\n", encoding="utf-8")

# ---- committee/<fileName>.md と committee_index.md ----
CL = ["# 委員会・議員協議会の一覧(日付順)\n",
      "各行のファイルが、その日の会議録の全文です(committee/<ファイル名>.md)。委員会の会議録は「要点筆記」で、発言の一字一句ではありません。議題は会議録の冒頭の「議事日程」から機械的に抜いたものです。\n"]
for c in C:
    fn = c["fileName"]
    text = pathlib.Path(a.minutes, fn + ".txt").read_text(encoding="utf-8").strip()
    att = "、".join(f"{x['name']}({x['role']})" for x in c["attendees"]) or "(読み取れず)"
    meta = f"""---
file: {fn}
kind: {c['kind']}
date: {c['date']}
meeting: {c['meeting']}
attendees: {att}
source: 会議録検索システム {a.city}議会 / 会議録ファイル名 {fn}(本文はそのまま。要約ではない。委員会は要点筆記)
---
# {c['committee']} {c['date']}

"""
    (out / "committee" / (fn + ".md")).write_text(meta + text + "\n", encoding="utf-8")
    ag = " / ".join(x for x in c["agenda"] if x and not x.startswith("＜") and "日時" not in x and "場所" not in x and "開会" not in x and "閉会" not in x)[:260]
    CL.append(f"- {c['date']} {c['committee']} [{fn}](committee/{fn}.md)({c['chars']}字) 議題:{ag or '(読み取れず)'}")
(out / "committee_index.md").write_text("\n".join(CL) + "\n", encoding="utf-8")

# ---- members/Kxxx.md ----
byk = collections.defaultdict(list)
for q in Q:
    byk[q["member"]].append(q)
bycom = collections.defaultdict(list)
for c in C:
    ids_att = {x["id"] for x in c["attendees"] if x["id"]}
    for mid in ids_att | set(c["member_speeches"]):
        bycom[mid].append(c)
for mid, m in sorted(mem.items()):
    L = [f"---\nid: {mid}\nname: {m['name']}\n---\n# {m['name']}議員の一般質問・代表質問と委員会\n",
         "## 一般質問・代表質問\n各行のIDのファイルが会議録の全文です(q/<ID>.md)。冒頭の発言と頻出語は参考で、内容の要約ではありません。頻出語は本文から機械的に抜いた語です(その質問で目立つ語の候補)。探す語がここになくても、本文には出ている場合があるので、近い語の質問を開いて確かめてください。\n"]
    for q in sorted(byk[mid], key=lambda x: x["id"]):
        L.append(f"- {q['date']} {q['session']} {TYPE.get(q['type'], q['type'])} [{q['id']}](../q/{q['id']}.md)({q['chars']}字) 冒頭:「{qtitle(q)}」 頻出語:{'、'.join(TERMS[q['id']])}")
    if not byk[mid]:
        L.append("- (この期間の質問はありません)")
    L.append("\n## 委員会・議員協議会(出席または発言のあった会議)\n発言数は、会議録で「○氏名委員」などの表記で始まる発言の数です(要点筆記のため、実際の発言の回数とは限りません)。\n")
    for c in sorted(bycom[mid], key=lambda x: x["date"]):
        n = c["member_speeches"].get(mid, 0)
        role = next((x["role"] for x in c["attendees"] if x["id"] == mid), "")
        L.append(f"- {c['date']} {c['committee']}{('(' + role + ')') if role else ''} 発言{n}件 [{c['fileName']}](../committee/{c['fileName']}.md)")
    if not bycom[mid]:
        L.append("- (この期間の委員会・協議会の記録に、出席・発言の記載がありません)")
    (out / "members" / (mid + ".md")).write_text("\n".join(L) + "\n", encoding="utf-8")

# ---- keyword_index.md ----
KW = ["加古川駅", "市民病院", "学校給食", "給食", "不登校", "防災", "浸水", "ごみ", "消防", "公共交通", "バス", "タクシー", "デジタル",
      "マイナンバー", "自治会", "高齢者", "介護", "障害", "観光", "企業誘致", "財政", "公共施設", "水道", "下水道", "避難所", "通学路",
      "スポーツ", "図書館", "少子化", "子ども医療費", "待機児童", "再整備", "基金", "ふるさと納税", "学びの多様化学校", "公園", "空き家",
      "ごみ屋敷", "ワクチン", "エアコン", "保育", "道路", "農業", "脱炭素"]
txt = {i: nf(t) for i, t in blocks.items()}
qmap = {q["id"]: q for q in Q}
K = ["# キーワード索引(各語の出現回数が多い質問。出現回数は質問・答弁を含む本文中の語の数)\n"]
for k in KW:
    c = sorted(((txt[i].count(nf(k)), i) for i in txt if txt[i].count(nf(k)) > 0), reverse=True)
    if not c:
        continue
    K.append(f"## {k}(出現のある質問 {len(c)} 件)")
    for n, i in c[:12]:
        K.append(f"- {qmap[i]['member_name']} {qmap[i]['date']} [{i}](q/{i}.md) {n}回")
    K.append("")
(out / "keyword_index.md").write_text("\n".join(K), encoding="utf-8")

# ---- all_questions.md ----
rows = sorted(Q, key=lambda x: (x["date"], x["id"]))
A = ["# 全質問一覧(1行1質問。日付順。語は本文から機械的に抜いた頻出語で、要約ではありません)\n",
     "語や話題で質問を探すときは、まずこの1ファイルを見て、近い語の行のIDから q/<ID>.md の全文を開いてください。\n"]
for q in rows:
    A.append(f"- {q['date']} {q['member_name']} {TYPE.get(q['type'], q['type'])} {q['id']} 語:{'、'.join(TERMS[q['id']])}")
(out / "all_questions.md").write_text("\n".join(A) + "\n", encoding="utf-8")

# ---- 先頭1文字の語索引 ----
inv = collections.defaultdict(list)
for i in _tf:
    for cnt in (_tf[i], _tfc[i]):
        for w, n in cnt.items():
            if _bad(w) or n < 2:
                continue
            inv[w].append((n, i))
shards = collections.defaultdict(list)
for w, v in inv.items():
    shards[w[0]].append((w, sorted(v, reverse=True)))
SH = []
for ch, items in sorted(shards.items()):
    items.sort()
    L = [f"# 語索引「{ch}」で始まる語(本文で2回以上出る語。要約ではなく機械的な一覧)\n",
         "書式: 語(出てくる質問数) 議員名 日付 質問ID(回数)。回数の多い順に最大8件。全文は q/<質問ID>.md。\n"]
    for w, v in items:
        e = "、".join(f"{qmap[i]['member_name']} {qmap[i]['date']} {i}({n})" for n, i in v[:8])
        L.append(f"- {w}({len(v)}質問): {e}")
    (out / "term" / (ch + ".md")).write_text("\n".join(L) + "\n", encoding="utf-8")
    SH.append((ch, len(items)))
T = ["# 語索引の入口(先頭の1文字ごとのページ)\n",
     f"ページの場所は {a.base}/term/<語の最初の1文字>.md です(例: 「福祉避難所」なら {a.base}/term/{quote('福')}.md)。\n",
     "語の一部(例:「避難所」)は、その語を含む長い語(例:「福祉避難所」)が別の文字のページにあります。近い語も試してください。\n",
     "本文で2回以上出る語だけを載せています。1回だけの語は載っていません。この語索引は一般質問・代表質問だけが対象で、委員会は含みません。\n",
     "## ページがある文字(括弧内は語の数)\n", "、".join(f"{ch}({n})" for ch, n in SH)]
(out / "term" / "index.md").write_text("\n".join(T) + "\n", encoding="utf-8")

# ---- index.md ----
nq = len(Q)
I = [f"# {a.city}議会 {a.term_label} 一般質問・代表質問・委員会データパック(v0)\n",
     "目的: AIが議員の質問の全文や委員会の記録を探して読めるようにするための索引です。要約・評価は含みません。\n",
     "## 議員別(氏名順。各ページに、その議員の質問と委員会での出席・発言があります)"]
for mid, m in sorted(mem.items(), key=lambda x: x[1]["name"]):
    I.append(f"- [{m['name']}](members/{mid}.md) 質問 {len(byk[mid])} 件 / 委員会等 {len(bycom[mid])} 件")
I += ["", "## 他の索引",
      "- [語索引(語の最初の1文字のページから、その語が出る質問を探す)](term/index.md)",
      "- [全質問一覧(1行1質問・頻出語つき。語で探すならまずここ)](all_questions.md)",
      "- [本会議の会議日の一覧(議事日程つき。議案の審議を含む全日の全文)](plenary_index.md)",
      "- [委員会・議員協議会の一覧(議題つき)](committee_index.md)",
      "- [キーワード索引](keyword_index.md)", "- [AI向けの使い方](README_FOR_AI.md)",
      f"\n質問は全部で {nq} 件(一般質問・代表質問)、本会議は {len(P)} 日分、委員会・議員協議会の記録は {len(C)} 日分です。"]
(out / "index.md").write_text("\n".join(I) + "\n", encoding="utf-8")

# ---- README_FOR_AI.md ----
period = a.term_label
G = f"""# AI向けの使い方({a.city}議会データパック v0)
あなたはこの資料を読んで、市民の質問に答えます。次の決まりを守ってください。
1. 最初に index.md を読みます。語や話題で探すときは、all_questions.md(全質問が1行ずつ、頻出語つき)を見て、近い質問を選びます。探す語が決まっているときは、term/index.md から、その語の最初の1文字のページ(term/<文字>.md)を開くと、その語が出る質問が分かります(例:「福祉避難所」なら term/福.md)。keyword_index.md(出現回数の多い質問)や、各議員のページ(members/<ID>.md)も使えます。選んだら q/<ID>.md の全文を開いて確かめます。議員名で探すときは members/<ID>.md から入ります。
   - 全議員のページ({len(M)}件)を順に開けば、全質問の頻出語を一覧できます。一つの索引に語がなくても、探すのをやめず、他のページも確かめます。
   - 議案や審議の内容(質問以外)は、plenary_index.md(本会議、日付・議事日程つき)や committee_index.md(委員会・議員協議会、日付・議題つき)から探し、plenary/<ファイル名>.md か committee/<ファイル名>.md の全文を開きます。
2. 答えは、読んだ本文にあることだけで作ります。本文にないことは「この資料では確認できません」と答えます。推測や一般知識で補いません。
3. 質問者(議員)の発言と、市側(市長・部長など)の答弁を区別します。答弁を議員の主張として書きません。委員会では、委員(議員)と、説明・答弁する市の職員を区別します。
4. 引用は本文の一字一句をそのまま使い、必ず質問ID(例 R080904A-01)または会議録ファイル名と、日付を添えます。
5. 議員を評価・採点しません。「良い・悪い」と言わず、事実の整理と要約にとどめます。
6. この資料は公式の記録ではありません。会議録検索システム(会議録ファイル名で探せます)の原本で確認するよう、答えの最後に一言添えます。
7. この資料の外(ウェブ検索や、あなたの知識)で答えを補いません。資料で見つけられないときは、見つけられなかったと正直に答えます。
8. 範囲: {a.city}議会の {period} の、本会議の全日の会議録(plenary/<ファイル名>.md。議案の質疑・討論・採決を含む)、一般質問・代表質問(質問者ごとの全文 q/<質問ID>.md)、委員会・議員協議会の記録(会議日ごとに全文)。議案の審議は plenary_index.md(日ごとの議事日程)と committee_index.md(委員会の議題)から探します。
9. 質問の「会派」は、議員が冒頭で名乗った会派名、または議事日程の記載から機械的に拾ったもので、空欄のものがあります。会派を断定せず、「名乗りでは〜」と書いてください。
10. 委員会の会議録は要点筆記です。発言の一字一句ではなく、要約された文章である場合があることを、引用のときに添えてください。
"""
(out / "README_FOR_AI.md").write_text(G, encoding="utf-8")
(out / "term.json").write_text(json.dumps({
    "label": a.term_label, "date_from": a.date_from, "date_to": a.date_to, "folder": out.as_posix(),
    "questions": len(Q), "plenary_days": len(P), "committee_days": len(C), "members": len(M),
    "first_date": min([x["date"] for x in P + C if x.get("date")] or [""]), "last_date": max([x["date"] for x in P + C if x.get("date")] or [""]),
}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print("questions", len(Q), "committees", len(C), "members", len(M), "term shards", len(SH), "terms", len(inv))
