#!/usr/bin/env python3
"""build_all.py — 期ごとのパック(packs/<期>/)を束ねて、全期共通の入口(all/)を作る(通信しない)
入力: packs/*/term.json と各パックの q/*.md、data/packs/*/(members.json, questions.json, committees.json, plenary_days.json)
出力: all/index.md, all/README_FOR_AI.md,
      all/years/<西暦>.md      その年の全質問(1行1質問)と、全会議日(本会議・委員会・議員協議会)
      all/bills/<西暦>.md      その年に本会議の議事日程に載った議案・報告・請願などの一覧(同じ件名は日付をまとめる)
      all/term/<先頭1文字>.md  全期の語索引(語ごとに、期別の上位の質問)
      all/members/Kxxx.md      議員ごとの全期の質問と委員会(人物IDで期をまたぐ)
使い方: python build_all.py --repo chinjouojisan/kakogawa-kaigiroku-lab
"""
import argparse
import collections
import json
import math
import pathlib
import re
import unicodedata
from urllib.parse import quote

ap = argparse.ArgumentParser()
ap.add_argument("--packs", default="packs")
ap.add_argument("--data", default="data/packs")
ap.add_argument("--out", default="all")
ap.add_argument("--city", default="加古川市")
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
nf = lambda s: unicodedata.normalize("NFKC", s).replace("﨑", "崎")  # noqa: E731
out = pathlib.Path(a.out)
for d in ("years", "bills", "term", "members"):
    (out / d).mkdir(parents=True, exist_ok=True)
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"

# ---- 期の読み込み ----
terms = []
for tj in sorted(pathlib.Path(a.packs).glob("*/term.json")):
    t = json.loads(tj.read_text(encoding="utf-8"))
    t["dir"] = tj.parent
    t["rel"] = "../" + tj.parent.as_posix()  # all/ から見た相対パス
    dd = pathlib.Path(a.data) / tj.parent.name
    t["Q"] = json.loads((dd / "questions.json").read_text(encoding="utf-8"))
    t["M"] = json.loads((dd / "members.json").read_text(encoding="utf-8"))
    t["C"] = json.loads((dd / "committees.json").read_text(encoding="utf-8"))
    pj = dd / "plenary_days.json"
    t["P"] = json.loads(pj.read_text(encoding="utf-8")) if pj.exists() else []
    terms.append(t)
if not terms:
    raise SystemExit("packs/*/term.json が見つかりません。先に build-pack を実行してください。")
terms.sort(key=lambda t: t.get("first_date") or "")
names = {}
for t in terms:
    for m in t["M"]:
        names[m["id"]] = m["name"]
NAMES = {nf(n).replace(" ", "") for n in names.values()}


def fm(path):
    """q/*.md の front matter(terms と answerers)と、本文を返す。"""
    s = path.read_text(encoding="utf-8")
    parts = s.split("---", 2)
    meta = {}
    for ln in parts[1].split("\n") if len(parts) > 2 else []:
        if ":" in ln:
            k, v = ln.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, (parts[2] if len(parts) > 2 else s)


TYPE = {"一般質問": "一般質問", "代表質問": "代表質問", "総括質問": "代表質問(総括質問)"}
qinfo = {}  # id -> dict
for t in terms:
    for q in t["Q"]:
        meta, body = fm(t["dir"] / "q" / (q["id"] + ".md"))
        qinfo[q["id"]] = {"q": q, "term": t, "terms": meta.get("terms", ""), "body": body}

# ---- 年別 ----
years = sorted({x["q"]["date"][:4] for x in qinfo.values()} | {d["date"][:4] for t in terms for d in t["P"] + t["C"] if d.get("date")})
for y in years:
    L = [f"# {y}年の質問と会議日({a.city}議会。1行1件。語は本文から機械的に抜いた頻出語で、要約ではありません)\n",
         "リンク先は、その質問または会議日の会議録の全文です。この年に、前の期と次の期の会議が混ざることがあります(期はリンクのフォルダ名で分かります)。\n",
         "## 一般質問・代表質問"]
    qs = sorted((x for x in qinfo.values() if x["q"]["date"][:4] == y), key=lambda x: (x["q"]["date"], x["q"]["id"]))
    for x in qs:
        q, t = x["q"], x["term"]
        L.append(f"- {q['date']} {q['member_name']} {TYPE.get(q['type'], q['type'])} [{q['id']}]({t['rel']}/q/{q['id']}.md) 語:{x['terms']}")
    if not qs:
        L.append("- (この年の質問は、取得済みの期にありません)")
    L.append("\n## 会議日(本会議・委員会・議員協議会)")
    days = []
    for t in terms:
        for d in t["P"]:
            if d["date"][:4] == y:
                ag = " / ".join(x for x in d["agenda"] if not re.match(r"^第\s*\d+ (会議録署名議員の指名|諸報告)$", x))[:260]
                days.append((d["date"], d["fileName"], f"{d['date']} 本会議 {d['meeting']} {d.get('number', '')} [{d['fileName']}]({t['rel']}/plenary/{d['fileName']}.md) 議事:{ag}"))
        for c in t["C"]:
            if c["date"][:4] == y:
                ag = " / ".join(x for x in c["agenda"] if x and not x.startswith("＜") and not re.search(r"日時|場所|開会|閉会", x))[:200]
                days.append((c["date"], c["fileName"], f"{c['date']} {c['committee']} [{c['fileName']}]({t['rel']}/committee/{c['fileName']}.md) 議題:{ag}"))
    for _, _, line in sorted(days):
        L.append("- " + line)
    if not days:
        L.append("- (この年の会議日は、取得済みの期にありません)")
    (out / "years" / (y + ".md")).write_text("\n".join(L) + "\n", encoding="utf-8")

# ---- 議案・報告などの一覧(年別。同じ件名は日付をまとめる) ----
try:
    from finance_link import FinanceLinker
    FL = FinanceLinker(BASE)
except Exception as e_:  # 予算・決算の書類がなくても、他は作る
    print("予算・決算の書類との対応づけは省略:", e_)
    FL = None
SKIP = re.compile(r"^第\s*\d+ (会議録署名議員の指名|諸報告|会期の決定|一般質問|代表質問|総括質問|散会|休会|閉会)$")
for y in years:
    g = collections.OrderedDict()
    for t in terms:
        for d in t["P"]:
            if d["date"][:4] != y:
                continue
            for it in d["agenda"]:
                if SKIP.match(it):
                    continue
                title = re.sub(r"^第\s*\d+ ", "", it)
                key = (d["meeting"], title)
                e = g.setdefault(key, {"dates": [], "files": [], "rel": t["rel"]})
                e["dates"].append(d["date"])
                e["files"].append(d["fileName"])
    L = [f"# {y}年に本会議の議事日程に載った議案・報告・請願など({a.city}議会)\n",
         "議事日程の項目(件名)を、会議録の冒頭から機械的に抜いたものです。同じ件名が複数の日に載っているときは、日付を並べています(上程と採決など)。審議の内容は、各日付のファイル(会議録の全文)にあります。\n"]
    for (meeting, title), e in sorted(g.items(), key=lambda kv: (kv[1]["dates"][0], kv[0][1])):
        links = "、".join(f"[{d}]({e['rel']}/plenary/{f}.md)" for d, f in zip(e["dates"], e["files"]))
        fd = FL.match(meeting, title) if FL else []
        extra = ""
        if fd:
            sts = sorted({d["status"] for d in fd if d["status"]})
            extra = f" 【同じ会議の関連書類(機械的な対応づけ。{('市の掲載: ' + '/'.join(s_.rstrip('。') for s_ in sts) + '。') if sts else ''}個々の議案との一致は書類で確かめてください)】 " + FL.render(fd)
        L.append(f"- {meeting} {title} 〔{links}〕{extra}")
    if not g:
        L.append("- (この年の議案の記録は、取得済みの期にありません)")
    (out / "bills" / (y + ".md")).write_text("\n".join(L) + "\n", encoding="utf-8")

# ---- 全期の語索引 ----
_tok = re.compile(r"[一-龥々]{2,}|[ァ-ヶー]{2,}|[A-Za-z]{3,}")
_cmp = re.compile(r"[一-龥々]+(?:[ぁ-ん]{1,3}[一-龥々]+)+")
inv = collections.defaultdict(lambda: collections.defaultdict(list))  # word -> term label -> [(n, id)]
for t in terms:
    ids = [i for i, x in qinfo.items() if x["term"] is t]
    tf = {i: collections.Counter(_tok.findall(nf(qinfo[i]["body"]))) for i in ids}
    tfc = {i: collections.Counter(w for w in _cmp.findall(nf(qinfo[i]["body"])) if len(w) <= 12) for i in ids}
    df = collections.Counter(w for c in tf.values() for w in c)
    N = max(len(ids), 1)
    stop = {w for w, d in df.items() if d > N * 0.35}

    def bad(w):
        return w in stop or w in NAMES or w.endswith(("君", "議員", "部長", "課長", "市長", "委員", "さん", "副市長", "局長", "次長", "副課長"))

    for i in ids:
        for c in (tf[i], tfc[i]):
            for w, n in c.items():
                if not bad(w) and n >= 2:
                    inv[w][t["label"]].append((n, i))
shards = collections.defaultdict(list)
for w, per in inv.items():
    shards[w[0]].append((w, per))
QL = lambda i: f"{qinfo[i]['term']['rel']}/q/{i}.md"  # 質問ファイルへのリンク(あとで絶対URLに直す)
SH = []
for ch, items in sorted(shards.items()):
    items.sort(key=lambda x: x[0])
    L = [f"# 全期の語索引「{ch}」で始まる語(各期の本文で2回以上出る語。要約ではなく機械的な一覧)\n",
         "書式: 語(質問数) [期] 議員名 日付 質問ID(回数)。期ごとに、回数の多い順に最大12件。質問数が12を超える語には、次の行に、質問IDだけの全件リストを付けています。全文は、期のフォルダの q/<質問ID>.md(各期のフォルダ名は index.md にあります)。\n"]
    for w, per in items:
        tot = sum(len(v) for v in per.values())
        segs = []
        for t in terms:
            v = sorted(per.get(t["label"], []), reverse=True)[:12]
            if v:
                segs.append(f"[{t['label']}] " + "、".join(f"{qinfo[i]['q']['member_name']} {qinfo[i]['q']['date']} [{i}]({QL(i)})({n})" for n, i in v))
        L.append(f"- {w}({tot}質問): " + " ／ ".join(segs))
        if tot > 12:
            # 載せきれない語は、質問IDだけの全件リストを付ける(日付順。IDの先頭が日付を表す)
            full = []
            for t in terms:
                v = sorted((i for n, i in per.get(t["label"], [])), key=lambda i: (qinfo[i]["q"]["date"], i))
                if v:
                    full.append(f"[{t['label']}] " + "、".join(f"[{i}]({QL(i)})" for i in v))
            L.append(f"  - 全件({tot}質問・日付順): " + " ／ ".join(full))
    (out / "term" / (ch + ".md")).write_text("\n".join(L) + "\n", encoding="utf-8")
    SH.append((ch, len(items)))
T = ["# 全期の語索引の入口(先頭の1文字ごとのページ)\n",
     f"ページの場所は {BASE}/all/term/<語の最初の1文字>.md です(例: 「福祉避難所」なら {BASE}/all/term/{quote('福')}.md)。\n",
     "語の一部(例:「避難所」)は、その語を含む長い語(例:「福祉避難所」)が別の文字のページにあります。近い語も試してください。\n",
     "本文で2回以上出る語だけを載せています。一般質問・代表質問が対象で、委員会・議案は含みません(議案は bills/<年>.md、会議日は years/<年>.md から探します)。\n",
     "## ページがある文字(括弧内は語の数)\n", "、".join(f"[{ch}]({quote(ch)}.md)({n})" for ch, n in SH)]
(out / "term" / "index.md").write_text("\n".join(T) + "\n", encoding="utf-8")

# ---- 議員ごと(人物IDで期をまたぐ) ----
people = collections.defaultdict(lambda: {"terms": [], "nq": 0})
for t in terms:
    byq = collections.defaultdict(list)
    for q in t["Q"]:
        byq[q["member"]].append(q)
    bycom = collections.defaultdict(list)
    for c in t["C"]:
        ids_att = {x["id"] for x in c["attendees"] if x["id"]}
        for mid in ids_att | set(c["member_speeches"]):
            bycom[mid].append(c)
    for m in t["M"]:
        mid = m["id"]
        if not byq[mid] and not bycom[mid] and not m.get("days"):
            continue
        people[mid]["terms"].append((t, byq[mid], bycom[mid], m))
        people[mid]["nq"] += len(byq[mid])
for mid, p in sorted(people.items()):
    L = [f"---\nid: {mid}\nname: {names.get(mid, mid)}\n---\n# {names.get(mid, mid)}議員の全期の一般質問・代表質問と委員会\n",
         f"取得済みの全期をまとめたページです。各期の詳細(頻出語・冒頭の発言)は、期のフォルダの members/{mid}.md にあります。同じ人物IDは、期をまたいで同じ人です。\n"]
    for t, qs, cs, m in p["terms"]:
        L.append(f"## {t['label']}(質問 {len(qs)} 件 / 委員会等 {len(cs)} 件)")
        for q in sorted(qs, key=lambda x: x["id"]):
            tm = ""
            try:
                mt = re.search(r"^terms: (.*)$", (t["dir"] / "q" / (q["id"] + ".md")).read_text(encoding="utf-8"), re.M)
                if mt:
                    tm = " 頻出語: " + "、".join(mt.group(1).split("、")[:8])
            except OSError:
                pass
            L.append(f"- {q['date']} {TYPE.get(q['type'], q['type'])} [{q['id']}]({t['rel']}/q/{q['id']}.md){tm}")
        quiet = []
        for c in sorted(cs, key=lambda x: x["date"]):
            n = c["member_speeches"].get(mid, 0)
            if n == 0:
                quiet.append(c)
                continue
            L.append(f"- {c['date']} {c['committee']} 発言{n}件 [{c['fileName']}]({t['rel']}/committee/{c['fileName']}.md)")
        if quiet:
            L.append(f"- 出席のみ・発言なしの会議 {len(quiet)} 件: " + "、".join(f"{c['date']} {c['committee']}[{c['fileName']}]({t['rel']}/committee/{c['fileName']}.md)" for c in quiet))
        L.append("")
    (out / "members" / (mid + ".md")).write_text("\n".join(L) + "\n", encoding="utf-8")

# ---- index.md ----
I = [f"# {a.city}議会 会議録データパック(全期の入口)\n",
     "目的: AIが、議員の質問や、議会で話し合われたこと(議案・委員会の審議を含む)を、会議録の全文から探して読めるようにするための索引です。要約・評価は含みません。\n",
     "## 期(約4年ごと)のパック。各期のフォルダに、その期の全文と索引があります",
     "| 期 | フォルダ | 期間(取得済みの会議日) | 質問 | 本会議 | 委員会等 | 議員 |", "|---|---|---|---|---|---|---|"]
for t in terms:
    I.append(f"| {t['label']} | [{t['dir'].as_posix()}]({t['rel']}/index.md) | {t.get('first_date', '')}〜{t.get('last_date', '')} | {t['questions']} | {t['plenary_days']} | {t['committee_days']} | {t['members']} |")
I += ["", "## 話題・議案から探す(全期)",
      "- [委員会の配付資料(PDF)の索引(会議日ごとのリンク。会議録と結びつけてあります。ファイルがあるときだけ作られます)](materials/index.md)",
      "- [予算・決算の書類(PDF)の索引(年度ごと。当初予算・補正予算・予算概要・決算報告書など。「案」と議決後を区別。ファイルがあるときだけ作られます)](finance/index.md)",
      "- [話題ページ(給食・防災・子育てなど、話題ごとに質問・委員会・請願や議案の件名・本会議の日を日付順に並べたもの)](topic/index.md)",
      "- [議題別ページ(委員会・本会議の会議録を、議題ごとに小さく切ったもの。議題名の一覧から探せる)](items/index.md)",
      "- [請願・陳情ごとの審議の索引(委員会で発言した委員・本会議で討論に立った議員。議員ごとの一覧つき)](petitions/index.md)",
      "- [議員ごとの発言回数・発言文字数(委員会・一般質問。期ごとの表とCSV)](stats/index.md)",
      "- [直近の新しい話題(直近の会議で初めて出た語・急に増えた語。月次更新で自動)](recent/index.md)",
      "- [全期の語索引(語の最初の1文字のページから、その語が出る質問を期別に探す)](term/index.md)",
      "- 年別の一覧(その年の全質問と全会議日)と、議案・報告の一覧(件名と日付):"]
I.append("  " + "、".join(f"[{y}年: 質問・会議日](years/{y}.md) / [議案](bills/{y}.md)" for y in years))
I += ["", "## 議員から探す(全期。氏名順)"]
for mid, p in sorted(people.items(), key=lambda x: names.get(x[0], x[0])):
    I.append(f"- [{names.get(mid, mid)}](members/{mid}.md) 質問 {p['nq']} 件(" + "・".join(t["label"] for t, *_ in p["terms"]) + ")")
I += ["", "## 使い方", "- [AI向けの使い方](README_FOR_AI.md)"]
(out / "index.md").write_text("\n".join(I) + "\n", encoding="utf-8")

PAGES = BASE  # 主たるURLは GitHub Raw(AIの取得ツールは、Pages(github.io)より Raw のほうが開けることが多い)
PAGES_ALT = f"https://{a.repo.split('/')[0]}.github.io/{a.repo.split('/')[1]}"
G = f"""# AI向けの使い方({a.city}議会データパック 全期の入口)
あなたはこの資料を読んで、市民の質問に答えます。次の決まりを守ってください。

## 資料の場所(すべて絶対URLです。そのまま開いてください)
- 全期の入口: {PAGES}/all/index.md
- 議題別ページの入口(話題の一覧にないときに使う): {PAGES}/all/items/index.md (委員会・本会議の会議録を、議題ごとに小さく切ったもの。四半期ごとの議題一覧から探します)
- 話題ページの入口(最初に見る): {PAGES}/all/topic/index.md (話題ごとに、質問・委員会・請願や議案の件名・本会議の日を日付順に並べてあります)
- 全期の語索引の入口: {PAGES}/all/term/index.md (各文字のページへのリンクつき)
- 年別: {PAGES}/all/years/2022.md 、 {PAGES}/all/years/2023.md 、 {PAGES}/all/years/2024.md 、 {PAGES}/all/years/2025.md 、 {PAGES}/all/years/2026.md
- 議案(年別): {PAGES}/all/bills/2022.md 、 {PAGES}/all/bills/2023.md 、 {PAGES}/all/bills/2024.md 、 {PAGES}/all/bills/2025.md 、 {PAGES}/all/bills/2026.md
- 語索引の各文字のページ: {PAGES}/all/term/<語の最初の1文字をURLエンコードしたもの>.md (例: 給 → {PAGES}/all/term/{quote('給')}.md)
- 以降の資料内のリンクも、すべて絶対URLです。開けないときは、同じ内容を {PAGES_ALT}/<同じパス> (GitHub Pages)でも開けます。

## 質問の種類 → 最初に開く場所(迷ったらここを見ます)
- 「誰が・どの請願や陳情で発言・討論したか」 → {PAGES}/all/petitions/index.md (議員ごとの一覧は {PAGES}/all/petitions/members.md)
- 「ある議員が何を話してきたか」 → 議員ページ(members/)と、議員別の議題一覧
- 「発言の回数・文字数」 → {PAGES}/all/stats/index.md (数え方を添えます)
- 「ある話題が、いつ、どう議論されたか」 → 話題ページ(topic/)、なければ議題別ページ(items/)
- 「最近出てきた新しい話題」 → {PAGES}/all/recent/index.md
- 「予算・決算・議案」 → bills/ と finance/
どの索引にも、拾い漏れがありえます。「ない」と断定せず、見た範囲を示します。

1. 最初に index.md を読みます。期ごと(約4年)にパックが分かれているので、探す期が決まっていなければ、全期を対象にします。
2. 話題や語で探すとき: まず topic/index.md に、その話題のページがあるか確かめます。あれば、そのページに質問・委員会・請願や議案の件名が日付順に並んでいるので、そこから全文を開きます。ない話題は、term/index.md から、その語の最初の1文字のページ(term/<文字>.md)を開きます。期別に、その語が出る質問が分かります(例:「福祉避難所」なら term/福.md)。見つからなければ、近い語も試します。年別の years/<年>.md は、その年の全質問を1行ずつ(頻出語つき)見渡せます。
2d. 議員の発言回数・発言文字数(質問・本会議・委員会での発言)を聞かれたら、stats/index.md の表とCSV(期別、全期の年度別 all_members_by_fy.csv、全期合計 all_members_total.csv)を使います。自分で全文を数え直さず、集計済みの数字を使います。数え方(何を数えているか、何を数えていないか)を、答えに必ず添えます。「活動量」として比べるときは、委員長・副委員長・議長・副議長としての発言(議事進行)を除いた区分(質問・本会議その他・委員会)を使います。議員協議会は数えていません。数字は事実で、活発・不活発などの評価はしません。委員会の所属や任期の長さが違うので、人どうしの単純な比較はしません。\n2e. 一度に全部を読めないときの進め方(分割取得・累計):(ア)全範囲の一括取得を前提にしません。期・年度・ページごとに分けて読んで構いません。(イ)どこまで読んだか(期、年度、ファイル名やID)を、答えの中に書きます。(ウ)「まだ読んでいない」と「読んで該当がなかった」を区別します。読んでいない範囲について「ない」「0回」とは言いません。(エ)次に読む位置(次の期・年度・ページ)を明示します。(オ)全範囲を読み終えるまでの数字は「途中経過」と書き、「確定」「合計」とは言いません。全範囲の数字が必要なときは、集計済みの stats の表を使います。(カ)続きは、ユーザーが渡す「続き用メモ」(読み終えた範囲・途中経過の数字・次の位置・根拠のリンク)から再開します。メモにない数字は作りません。\n2f. 請願・陳情について、誰が委員会で発言したか、誰が本会議で討論に立ったかを聞かれたら、petitions/index.md(年度別の表と、議員ごとの members.md)を開きます。決定の文は会議録のままの写しです。賛成・反対の立場は、表にはありません。リンク先の本文を読んで、発言の言葉どおりに伝え、立場を推測で決めません。姓だけで呼ばれた発言は拾えないことがあるので、「いない」と断定しません。\n2g. 権利と出典: このデータは非公式・非営利で、会議録の著作権は著作者・権利者に帰属します(詳しくは {PAGES}/RIGHTS.md)。答えるときは、会議の名称・日付・出典のリンクを示し、「公式の用途には、会議録検索システムの原本を確認してください」と添えます。特定の1人の議員の発言を、大量にそのまま書き写す答え方は避け、必要な範囲の引用(短い抜粋)と要約(要約は本文と分けて示す)にとどめ、続きは出典のリンクに誘導します。\n2c. 「最近の議会で新しく出てきた話題は?」と聞かれたら、recent/index.md を開きます。直近の会議で初めて出た語や、急に増えた語が、語の出現の数だけで並んでいます(評価ではありません)。語が増えたことは、重要さを意味しません。\n2a. 話題の一覧にない話題は、議題別ページ(items/index.md)から探します。委員会・本会議の会議録を、議題(会議録の見出し)ごとに小さく切ったもので、四半期ごとの一覧(日付・会議・議題名・字数・リンク)から、議題名で選んで開きます。議題名は行政の言い方なので、市民の言葉と違うことがあります。一般質問・代表質問は、質問ごとに q/ にあります。
2b. 話題ページの先頭に「語が出る発言の抜粋」(<話題>_excerpts/index.md)のリンクがある話題(現在は学校給食・給食費)は、金額・単価・答弁を探すとき、まず抜粋(語を含む発言を原文のまま日付順に集めたもの。1ファイル約3万字)を読みます。そこで見つけた箇所だけ、会議のリンク先の全文で確かめます。会議録を何十件も開くより、確実に読み切れます。
3. 議案や審議を探すとき: bills/<年>.md(議事日程に載った議案・報告などの件名と日付)で件名を探し、日付のリンク先(本会議の全文)を開きます。予算・決算の議案には、同じ会議の予算・決算の書類(PDFの文字)へのリンクが付いています。年度・会計・会議名で機械的に結びつけただけなので、その議案の数字は、書類の本文で確かめてから答えます。委員会の審議は、years/<年>.md の会議日(議題つき)から、委員会の全文を開きます。
4. 議員で探すとき: members/<ID>.md で、全期の質問と委員会が分かります。質問の行には頻出語が付いています。<ID>_items.md には、その議員が委員会・本会議のどの議題で発言したか(発言の数つき)が、日付順に並んでいます(姓だけで呼ばれる発言は、同姓の議員がいる場合は数えていません)。人物IDは、期をまたいで同じ人です。
5. 答えは、読んだ本文にあることだけで作ります。本文にないことは「この資料では確認できません」と答えます。推測や一般知識で補いません。
6. 質問者(議員)の発言と、市側(市長・部長など)の答弁を区別します。答弁を議員の主張として書きません。
7. 引用は本文の一字一句をそのまま使い、必ず質問ID(例 R080904A-01)または会議録ファイル名と、日付を添えます。委員会の会議録は要点筆記で、一字一句ではありません。
8. 議員を評価・採点しません。「良い・悪い」と言わず、事実の整理と要約にとどめます。
9. この資料は公式の記録ではありません。会議録検索システム(会議録ファイル名で探せます)の原本で確認するよう、答えの最後に一言添えます。
10. この資料の外(ウェブ検索や、あなたの知識)で答えを補いません。資料で見つけられないときは、見つけられなかったと正直に答えます。
11. 期が違う議論を比べるときは、期とファイルの日付を明記します。取得済みの範囲は index.md の表のとおりで、表にない期間・会議は「取得していない」ことを伝えます。
12. 話題で探すときは、語を1つで済ませません。言い換えや関連語(例:「オーガニック」「有機」「有機農業」「金芽米」)も、それぞれ索引で引きます。語索引に「全件」の行がある語は、そのリストの質問を、漏らさず確かめます。
13. 答えの冒頭に、「索引で○件が該当し、うち○件の本文を読んだ」と書きます。読んでいない質問があれば、その件数とIDを書きます。賛成・反対など立場が分かれる話題は、双方の質問を拾い、立場の違いを書き分けます。
14. 話題ページの議題行にある「結果の文」は、本文から機械的に抜いた決定の文です。結果を書くときは、その会議録(リンク先)で、委員会の結果と本会議の採決を、別々に確かめます。まとめて審議した件では、別の件の結果が混じることがあります。
15. 一度で読み切れないときは、答えの最後に「続き用メモ」を付けます。内容は、(a)読んだ質問・会議録のID、(b)読めていないIDと理由、(c)次に調べる語や話題ページです。利用者が前回の「続き用メモ」を貼ったら、読んだものは読み直さず、(b)と(c)から続けて、前回の答えに足します。
16. この資料にないものがあります。次の点は、答えの中で「この資料には含まれない」と明記してください。(a)委員会などの配付資料のうち、PDFから文字を取り出せていないもの(会議録とは別に、PDFで公開されています。リンクは materials/index.md にあります。「本文テキスト」のリンクがあるものは、機械的に取り出した文字を読めますが、表や図は崩れることがあり、画像のPDFは文字がありません。数字は元のPDFで確かめるよう伝えてください)。(a2)予算書・決算書は、finance/index.md に索引があります。「本文テキスト」のリンクがあるものは、PDFから機械的に取り出した文字です(表は崩れることがあります。「(案)」は議決前の案です。数字は元のPDFで確かめるよう伝えてください)。(b)電子採決での議員ごとの賛否(会議録には、賛成多数・賛成少数のような結果だけが載ります。個人別の賛否は、開示請求で得られる資料です)。(c)会議録にない、市や議員の発言以外の情報。(d)直近の会議の会議録。会議録は、実際の会議の約3か月後に会議録検索システムで公開されるため、この資料にも、その分の遅れがあります。最近の会議について聞かれたら、「会議録の公開に約3か月かかるため、この資料に載っていない可能性がある」と伝えてください(資料ページの配付資料は、会議の日に近い時期から載るため、先に出ることがあります)。(e)議会運営委員会の会議録。会議録検索システムに載っていないため、この資料にもありません。議会運営の決定(会期・日程・質問の順番など)を、この資料から確かめることはできません。
"""
(out / "README_FOR_AI.md").write_text(G, encoding="utf-8")
# ---- 話題ページ(別スクリプト。あれば実行) ----
import subprocess
import sys
if pathlib.Path("build_topics.py").exists() and pathlib.Path("topics.json").exists():
    subprocess.run([sys.executable, "build_topics.py", "--repo", a.repo, "--packs", a.packs, "--data", a.data, "--out", str(out)], check=True)

if pathlib.Path("build_items.py").exists():
    subprocess.run([sys.executable, "build_items.py", "--repo", a.repo, "--packs", a.packs, "--data", a.data, "--out", str(out)], check=True)

if pathlib.Path("build_petitions.py").exists() and pathlib.Path("memberspeech.py").exists():
    subprocess.run([sys.executable, "build_petitions.py", "--repo", a.repo, "--data", a.data, "--out", str(out)], check=True)

if pathlib.Path("build_stats.py").exists():
    subprocess.run([sys.executable, "build_stats.py", "--repo", a.repo, "--packs", a.packs, "--data", a.data, "--out", str(out)], check=True)

if pathlib.Path("build_member_items.py").exists() and pathlib.Path("memberspeech.py").exists():
    subprocess.run([sys.executable, "build_member_items.py", "--repo", a.repo, "--data", a.data, "--out", str(out)], check=True)

if pathlib.Path("build_recent.py").exists():
    subprocess.run([sys.executable, "build_recent.py", "--repo", a.repo, "--packs", a.packs, "--data", a.data, "--out", str(out)], check=True)

if pathlib.Path("build_materials.py").exists() and pathlib.Path("raw/materials.csv").exists():
    subprocess.run([sys.executable, "build_materials.py", "--repo", a.repo, "--packs", a.packs, "--data", a.data, "--out", str(out)], check=True)

if pathlib.Path("build_finance.py").exists() and pathlib.Path("raw/finance.csv").exists():
    subprocess.run([sys.executable, "build_finance.py", "--repo", a.repo, "--out", str(out)], check=True)

# ---- 相対リンクを絶対URLに直す(AIの取得ツールは、相対パスを開けないことがあるため) ----
import posixpath
from urllib.parse import quote as _q
_link = re.compile(r"\]\(([^)\s]+)\)")
def _abs(md_path, root):
    rel_file = md_path.relative_to(root).as_posix()
    base_dir = posixpath.dirname(rel_file)
    def rep(m):
        u = m.group(1)
        if re.match(r"^(https?:|#|mailto:)", u):
            return m.group(0)
        path = posixpath.normpath(posixpath.join(base_dir, u))
        if path.startswith("all/packs/"):  # 深い階層(years/・members/)から ../packs/ を指す相対リンクの深さの食い違いを直す
            path = path[len("all/"):]
        return "](" + PAGES + "/" + _q(path, safe="/%") + ")"
    return rep
n_fix = 0
for top in (out, pathlib.Path(a.packs)):
    root = top.parent  # all/ と packs/ の親(リポジトリ直下)
    for md in top.rglob("*.md"):
        txt = md.read_text(encoding="utf-8")
        new_txt = _link.sub(_abs(md, root), txt)
        if new_txt != txt:
            md.write_text(new_txt, encoding="utf-8")
            n_fix += 1
print("絶対URLに直したファイル", n_fix)
print("terms", len(terms), "years", len(years), "questions", len(qinfo), "people", len(people), "shards", len(SH))
