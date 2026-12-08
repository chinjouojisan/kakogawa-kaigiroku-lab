#!/usr/bin/env python3
"""build_recent.py — 直近の会議で「初めて出た語」「急に増えた語」の一覧を作る(通信しない・AIも使わない)
出力: all/recent/index.md
対象: 一般質問・代表質問の頻出語(q/ の terms)と、委員会・本会議の議題名の語。
直近 --days 日(最新の会議日から遡る)を「直近」、それより前を「それまで」として、文書数を数えるだけ。
語が増えたことは、話題の重要さや良し悪しを意味しない(評価ではなく、探すきっかけ)。
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import unicodedata
from urllib.parse import quote

ap = argparse.ArgumentParser()
ap.add_argument("--packs", default="packs")
ap.add_argument("--data", default="data/packs")
ap.add_argument("--out", default="all")
ap.add_argument("--days", type=int, default=120)
ap.add_argument("--repo", default="chinjouojisan/kakogawa-kaigiroku-lab")
a = ap.parse_args()
BASE = f"https://raw.githubusercontent.com/{a.repo}/main"
nf = lambda s: unicodedata.normalize("NFKC", s).replace("﨑", "崎")  # noqa: E731
TOK = re.compile(r"[一-龥々]{2,}|[ァ-ヶー]{2,}|[A-Za-z]{3,}")
BADEND = ("君", "議員", "部長", "課長", "市長", "委員", "さん", "副市長", "局長", "次長", "副課長", "委員長", "議長")
GENERIC = re.compile(r"^(議案|報告|請願|陳情|令和|平成|条例|一部|改正|決議案|意見書|発議案|所管事務調査|議員協議会|定例会|臨時会|委員会|常任委員会|特別会計|一般会計|予算|決算|認定|のこと|に関する|について|審査|調査|諮問|同意|承認|閣議|総括|その他|日程|会議録|署名議員|指名|諸報告|会期|決定)$")

names = set()
docs = []  # (date, kind, label, link, set(words))
for tj in sorted(pathlib.Path(a.packs).glob("*/term.json")):
    d = tj.parent
    dd = pathlib.Path(a.data) / d.name
    rel = d.as_posix()
    for q in json.loads((dd / "questions.json").read_text(encoding="utf-8")):
        names.add(q["member_name"])
        f = d / "q" / (q["id"] + ".md")
        if not f.exists():
            continue
        m = re.search(r"^terms: (.*)$", f.read_text(encoding="utf-8"), re.M)
        ws = {nf(w.strip()) for w in (m.group(1).split("、") if m else []) if w.strip()}
        docs.append((q["date"], "質問", f"{q['member_name']} {q['type']}", f"{BASE}/{rel}/q/{q['id']}.md", ws, q["id"]))
    for sub, fn in (("plenary", "plenary_days.json"), ("committee", "committees.json")):
        p = dd / fn
        if not p.exists():
            continue
        for day in json.loads(p.read_text(encoding="utf-8")):
            for x in day.get("agenda", []):
                if re.match(r"^[\s　]*[＜<(（]", x):
                    continue
                ws = set(TOK.findall(nf(x)))
                if ws:
                    docs.append((day["date"], "議題", f"{day.get('committee') or day.get('meeting', '')}: {re.sub(r'^第\s*\d+\s*', '', x).strip()[:60]}",
                                 f"{BASE}/{rel}/{sub}/{day['fileName']}.md", ws, day["fileName"]))
    for m_ in json.loads((dd / "members.json").read_text(encoding="utf-8")) if (dd / "members.json").exists() else []:
        if isinstance(m_, dict) and m_.get("name"):
            names.add(m_["name"])
nameparts = set()
for n in names:
    nameparts.add(nf(n))
    for k in range(2, len(n) + 1):
        pass
docs.sort(key=lambda x: x[0])
if not docs:
    raise SystemExit("文書がありません")
# 同じ議案が、議事日程・委員会・本会議に何度も出るため、同じ四半期の同じ議題名は1件にまとめる(最初の日付)
seen_i = set()
dd_ = []
for x in docs:
    if x[1] == "議題":
        title = re.sub(r"^[^:]*: ", "", x[2])
        title = re.sub(r"^(議案|報告|請願|陳情|認定|発議案|決議案|意見書案|諮問)\s*第?\s*\d+\s*号\s*", "", nf(title)).lstrip("・ ")
        key = (title[:40], x[0][:4], (int(x[0][5:7]) - 1) // 3)
        if key in seen_i:
            continue
        seen_i.add(key)
    dd_.append(x)
docs = dd_
latest = datetime.date.fromisoformat(docs[-1][0])
cut = (latest - datetime.timedelta(days=a.days)).isoformat()


def analyze(sub):
    win = [x for x in sub if x[0] > cut]
    base = [x for x in sub if x[0] <= cut]
    dfb = collections.Counter(w for x in base for w in x[4])
    dfw = collections.Counter(w for x in win for w in x[4])
    dfall = collections.Counter(w for x in sub for w in x[4])
    N = len(sub)

    def ok(w):
        if GENERIC.match(w) or w in nameparts or w.endswith(BADEND) or dfall[w] > N * 0.04 or len(w) > 14:
            return False
        if w.endswith(("及", "外", "学", "等", "並", "係", "ほ", "市")) or w.startswith(("加古川市", "年度", "令和")) and len(w) <= 6:
            return False  # ひらがなで切れた語の断片
        return True

    new = [(w, c) for w, c in dfw.items() if dfb[w] == 0 and c >= 2 and ok(w)]
    surge = []
    for w, c in dfw.items():
        b = dfb[w]
        if b > 0 and c >= 3 and ok(w):
            r = (c / max(len(win), 1)) / (b / max(len(base), 1))
            if r >= 3:
                surge.append((w, c, b, r))
    new.sort(key=lambda x: (-x[1], x[0]))
    surge.sort(key=lambda x: (-x[3], -x[1], x[0]))
    return win, base, new, surge


def examples(win, w, k=3):
    out_ = []
    for x in reversed(win):
        if w in x[4]:
            out_.append(f"[{x[0]} {x[1]} {x[2][:30]}]({quote(x[3], safe=':/')})")
            if len(out_) >= k:
                break
    return " / ".join(out_)


qd = [x for x in docs if x[1] == "質問"]
idoc = [x for x in docs if x[1] == "議題"]
R = ["# 直近の新しい話題(初めて出た語・急に増えた語)\n",
     f"- 直近: {cut} の翌日〜{latest.isoformat()}(最新の会議日から {a.days} 日)。それ以前は平成30年7月から。",
     "- 一般質問・代表質問の頻出語と、委員会・本会議の議題名を、別々に数えています。議題名は、同じ議案が議事日程・委員会・本会議に何度も出るので、同じ四半期の同じ議題名を1件にまとめています。",
     "- 語の出現を数えただけの機械的な一覧です。要約・評価・AIの解釈は入っていません。語が増えたことは、その話題の重要さや良し悪しを意味しません。探すきっかけとして使い、必ずリンク先の本文で確かめてください。",
     "- 一般質問は「頻出語」を対象にしているので、「初めて出た語」が、本当に議会で初めて発言された語とは限りません。",
     "- 人名(市長・職員・参考人など)や、議題名の途中で切れた語が混じることがあります。",
     "- 会議録は、会議の約3か月後に公開されるため、「直近」は、公開済みの最新の会議までです。\n"]
tot = []
for title, sub in (("一般質問・代表質問から", qd), ("委員会・本会議の議題名から", idoc)):
    win, base, new, surge = analyze(sub)
    tot.append((title, len(new), len(surge), len(win)))
    R += [f"## {title}(直近 {len(win)} 件 / それまで {len(base)} 件)\n", "### 直近に初めて出た語(それまでには出ていない。2件以上)\n"]
    R += [f"- {w} (直近 {c} 件) {examples(win, w)}" for w, c in new[:60]] or ["- (該当なし)"]
    R += ["", "### 直近に急に増えた語(それまでの割合の3倍以上、直近3件以上)\n"]
    R += [f"- {w} (直近 {c} 件 / それまで {b} 件 / 割合 {r:.1f} 倍) {examples(win, w)}" for w, c, b, r in surge[:60]] or ["- (該当なし)"]
    R.append("")
o = pathlib.Path(a.out) / "recent"
o.mkdir(parents=True, exist_ok=True)
(o / "index.md").write_text("\n".join(R) + "\n", encoding="utf-8")
print("直近の新しい話題: " + " / ".join(f"{t}: 新出{n}語・増加{s_}語(直近{w}件)" for t, n, s_, w in tot))
