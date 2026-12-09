#!/usr/bin/env python3
"""加古川市議会 会議録の解析(通信しない。raw/minutes/*.txt を読む)
出力(--out、既定 data/):
  members.json         その期の議員名簿(本会議の議席表から。人物IDつき)
  questions.json       一般質問・代表質問のまとまり(1人分=1件)
  committees.json      委員会・議員協議会の日ごとの情報(出席者、議題、議員別の発言数)
  members_registry.json  人物IDの台帳(期をまたいで同じ人に同じIDを付ける。消さずに残す)
  unmatched.csv        規則に合わず、人が確認する日・場所
  log_parse.txt
使い方: python kakogawa_parse.py --from 2026-09-01 --to 2099-12-31
"""
import argparse
import csv
import datetime
import json
import pathlib
import re
import sys
import unicodedata
from collections import Counter


def nfkc(s):
    return unicodedata.normalize("NFKC", s)


VARIANTS = {"﨑": "崎", "﨑": "崎", "髙": "高", "髙": "高"}


def squash(s):
    """全角・半角と空白の差を消し、異体字(﨑/崎、髙/高)をそろえた、名前の比較用の形。"""
    s = nfkc(s)
    for k, v in VARIANTS.items():
        s = s.replace(k, v)
    return re.sub(r"\s+", "", s)


def file_date(fn):
    m = re.match(r"^([RH])(\d{2})(\d{2})(\d{2})", fn)
    if not m:
        return None
    base = 2018 if m.group(1) == "R" else 1988
    try:
        return datetime.date(base + int(m.group(2)), int(m.group(3)), int(m.group(4)))
    except ValueError:
        return None


def kind_of(fn):
    if re.match(r"^[RH]\d{6}A$", fn):
        return "本会議"
    if re.match(r"^[RH]\d{6}B\d+$", fn):
        return "委員会"
    if re.match(r"^[RH]\d{6}B$", fn):
        return "議員協議会"
    return ""


LABEL = re.compile(r"^○((?:[^（\s　]*（[^）]*）)|[^\s　]*)")


def split_speeches(text):
    """行頭の「○」で発言を区切る。各発言に、元の行の範囲(ls〜le)を持たせる。"""
    lines = text.replace("\r\n", "\n").split("\n")
    head = {}
    i = 0
    while i < len(lines) and not lines[i].startswith("○"):
        m = re.match(r"^(開催日|会議名)：(.*)$", lines[i])
        if m:
            head[m.group(1)] = m.group(2).strip()
        i += 1
    speeches = []
    cur = None
    for n in range(i, len(lines)):
        ln = lines[n]
        if ln.startswith("○"):
            if cur:
                cur["le"] = n
                speeches.append(cur)
            m = LABEL.match(ln)
            cur = {"label": m.group(1), "first": ln[m.end():].strip(" 　"), "rest": [], "ls": n}
        elif cur is not None:
            cur["rest"].append(ln)
    if cur:
        cur["le"] = len(lines)
        speeches.append(cur)
    for s in speeches:
        s["body"] = (s["first"] + "\n" + "\n".join(s["rest"])).strip()
    return lines, head, speeches


def classify(label):
    """発言者表記から (役割, 名前) を返す。役割: agenda / chair / member / cmember / official"""
    l = nfkc(label)
    if l.startswith("議事日程"):
        return "agenda", ""
    m = re.match(r"^(副議長|議長|仮議長|臨時議長)", l)
    if m:
        n = re.search(r"[（(](.+?)[）)]", l)
        return "chair", squash(n.group(1)) if n else ""
    m = re.match(r"^[（(](.+?)議員[）)]$", l)
    if m:
        return "member", squash(m.group(1))
    m = re.match(r"^(.+?)(副委員長|委員長|委員)$", l)
    if m:
        return "cmember", squash(m.group(1))
    return "official", squash(re.sub(r"[（(].*$", "", l))


# ---- 人物IDの台帳 ----
class Registry:
    def __init__(self, path):
        self.path = pathlib.Path(path)
        self.d = {"next": 1, "members": {}}
        if self.path.exists():
            self.d = json.loads(self.path.read_text(encoding="utf-8"))

    def get(self, key):
        m = self.d["members"].get(key)
        return m["id"] if m else ""

    def add(self, key, display):
        m = self.d["members"].get(key)
        if m:
            return m["id"]
        mid = "K%03d" % self.d["next"]
        self.d["next"] += 1
        self.d["members"][key] = {"id": mid, "name": display}
        return mid

    def name(self, mid):
        for m in self.d["members"].values():
            if m["id"] == mid:
                return m["name"]
        return ""

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ---- 議席表 ----
SEAT = re.compile(r"([０-９0-9]{1,3})番　+((?:[^\s　]|　{1,4}(?=[^\s　]))+)")


def parse_seats(agenda_body):
    """「会議に出席した議員」の表から {議席番号: 氏名(空白なし)} を返す。"""
    b = agenda_body
    s = b.find("会議に出席した議員")
    if s < 0:
        return {}
    e = b.find("会議に欠席した議員", s)
    seg = b[s:e if e > 0 else len(b)]
    seats = {}
    for ln in seg.split("\n"):
        for m in SEAT.finditer(ln):
            no = int(nfkc(m.group(1)))
            seats[no] = re.sub(r"[\s　]+", "", m.group(2))
    return seats


# ---- 議事日程の質問者 ----
QHEAD = re.compile(r"^第\d+(一般質問|代表質問|総括質問)$")


def agenda_questions(agenda_body):
    """議事日程から [{type, name, extra}] を返す。extra は方式(一括/一問一答)や会派名。"""
    out = []
    cur = None
    for ln in agenda_body.split("\n"):
        t = nfkc(ln)
        c = re.sub(r"\s+", "", t)
        m = QHEAD.match(c)
        if m:
            cur = m.group(1)
            continue
        if cur and (re.match(r"^\s*第\s*\d+", t) or "会議に" in t):
            cur = None
            continue
        if cur:
            m = re.match(r"^\s*(\S.*?)\s*議員(?:\s+(.*?))?\s*$", t)
            if m:
                out.append({"type": cur, "name": squash(m.group(1)), "extra": (m.group(2) or "").strip()})
    return out


MARK = re.compile(r"^[\s　]*（(登壇|質問席へ)）")
CALL_DAY = re.compile(r"日程第\s*\d+\s*、\s*(一般質問|代表質問|総括質問)")
CALL_ANY = re.compile(r"日程第\s*\d+\s*、")
CLOSE = re.compile(r"散会|閉会|延会")


# 検索システムの会派の選択肢(平成〜令和)+短い言い方。名乗りは、この名前が冒頭に出たときだけ拾う
KNOWN_FACTIONS = sorted([
    "新政会", "公明党議員団", "市民クラブ", "平成クラブ", "日本共産党議員団", "市民ネットワーク", "無会派", "連合議員団",
    "自民クラブ", "政友会", "市民・みどりの会", "連合・市民クラブ", "無所属クラブ", "日本共産党加古川市議会議員団", "志政加古川",
    "新市民クラブ", "創誠かこがわ", "創政会", "議会改革推進の会", "加古川市議会志政加古川", "かこがわ市民クラブ",
    "女性の笑顔で未来を創る会と維新", "加古川維新の会", "創生加古川", "かこがわ未来の会", "日本共産党", "公明党",
], key=len, reverse=True)


def claimed_faction(body, name):
    """冒頭の名乗りに会派名が出ていれば、その表記を返す(なければ空)。"""
    head = nfkc(body)[:140]
    best = None
    for f in KNOWN_FACTIONS:
        i = head.find(nfkc(f))
        if i >= 0 and (best is None or i < best[0] or (i == best[0] and len(f) > len(best[1]))):
            best = (i, f)
    return best[1] if best else ""


def topic_hints(body):
    t = nfkc(body)[:900]
    hs = re.findall(r"[^。\n]{0,60}について[^。\n]{0,30}", t)
    return " / ".join(h.strip() for h in hs[:3])


def analyze_plenary(fn, text, reg, roster, w_unm):
    """本会議1日。質問のまとまりのリストと、議席表の名前(表記つき)を返す。"""
    lines, head, sp = split_speeches(text)
    if not sp:
        w_unm.writerow([fn, "", "発言が見つからない", ""])
        return [], {}
    agenda = sp[0]["body"] if classify(sp[0]["label"])[0] == "agenda" else ""
    seats = parse_seats(agenda)
    aq = agenda_questions(agenda)
    infos = [classify(s["label"]) for s in sp]
    date = file_date(fn)
    # 質問の区間(議長の「日程第N、一般質問を行います」から、次の日程か散会まで)
    segs = []
    cur = None
    for i, s in enumerate(sp):
        if infos[i][0] != "chair":
            continue
        b = nfkc(s["body"])
        m = CALL_DAY.search(b)
        if m:
            if cur and cur[0] == m.group(1):
                continue  # 休憩後の「続けます」
            if cur:
                segs.append((cur[0], cur[1], i))
            cur = (m.group(1), i)
        elif CALL_ANY.search(b) or CLOSE.search(b[:120]):
            if cur:
                segs.append((cur[0], cur[1], i))
                cur = None
    if cur:
        segs.append((cur[0], cur[1], len(sp)))
    if aq and not segs:
        w_unm.writerow([fn, date, "議事日程に質問があるが、議長の呼び出しが見つからない", ",".join(a["name"] for a in aq)])
    blocks = []
    for qtype, a, b in segs:
        names_in_agenda = {x["name"]: x for x in aq if x["type"] == qtype}
        starts = []
        seen = set()
        for j in range(a + 1, b):
            kind, nm = infos[j]
            if kind != "member" or nm in seen:
                continue
            if not MARK.match(sp[j]["first"]):
                continue
            seen.add(nm)
            starts.append((j, nm))
        for k, (j, nm) in enumerate(starts):
            end = starts[k + 1][0] if k + 1 < len(starts) else b
            # 次の人を呼ぶ議長の発言(「次に、○○議員。」)は、前の人のまとまりに入れない
            if k + 1 < len(starts) and end - 1 > j and infos[end - 1][0] == "chair" and "次に" in nfkc(sp[end - 1]["body"])[-60:]:
                end -= 1
            blk = range(j, end)
            mine = [x for x in blk if infos[x][0] == "member" and infos[x][1] == nm]
            offi = [x for x in blk if infos[x][0] == "official"]
            flags = []
            conf = 0.95
            ag = names_in_agenda.get(nm)
            if not names_in_agenda:
                flags.append("議事日程の質問者が読み取れない"); conf -= 0.2
            elif not ag:
                flags.append("議事日程にない人の質問"); conf -= 0.25
            if nm not in roster:
                flags.append("議席表の名簿にない名前"); conf -= 0.2
            first = MARK.sub("", sp[j]["first"] + ("\n" + "\n".join(sp[j]["rest"]) if sp[j]["rest"] else "")).strip()
            extra = (ag or {}).get("extra", "")
            method = "一問一答" if "一問一答" in extra else ("一括" if "一括" in extra else "")
            faction = "" if method or not extra else extra
            if not faction:
                faction = claimed_faction(first, nm)
            answerers = []
            for x in offi:
                lb = re.sub(r"[（(].*$", "", nfkc(sp[x]["label"]))
                if lb and lb not in answerers:
                    answerers.append(lb)
            blocks.append({
                "type": qtype, "name_key": nm, "start": j, "end": end, "method": method,
                "declared_faction": faction, "member_speeches": len(mine), "official_speeches": len(offi),
                "chars": sum(len(sp[x]["body"]) for x in blk), "member_chars": sum(len(sp[x]["body"]) for x in mine), "answerers": answerers[:8],
                "first80": re.sub(r"\s+", " ", first)[:80], "title_hint": topic_hints(first),
                "conf": round(max(conf, 0.05), 2), "flags": flags,
            })
        # 議事日程にあって、質問が見つからない人
        for nm, x in names_in_agenda.items():
            if nm not in seen:
                w_unm.writerow([fn, date, "議事日程の質問者の登壇が見つからない(翌日に持ち越しの可能性)", "%s %s" % (qtype, nm)])
    blocks.sort(key=lambda x: x["start"])
    for i, b in enumerate(blocks, 1):
        b["order"] = i
    return blocks, {"seats": seats, "head": head, "agenda": [a["type"] + ":" + a["name"] for a in aq], "nspeech": len(sp)}


def plenary_agenda_items(agenda_body):
    """本会議の議事日程から「第N …」の項目を、空白を整えて返す。長い議案名の折り返し行はつなぐ。"""
    items = []
    for ln in agenda_body.split("\n"):
        t = nfkc(ln)
        if "会議に出席した議員" in t:
            break
        if re.match(r"^\s*第\s*\d+\s", t):
            it = re.sub(r"\s+", " ", t).strip()
            mm = re.match(r"^(第\s*\d+) (.*)$", it)
            if mm and re.fullmatch(r"(?:\S )+\S", mm.group(2)):  # 「一 般 質 問」のような字間の空き
                it = mm.group(1) + " " + mm.group(2).replace(" ", "")
            items.append(it)
        elif items and re.match(r"^\s{4,}\S", t) and "議員" not in t and not re.match(r"^\s*[（(]", t) and "号）" not in t and "令和" not in t[:12]:
            items[-1] += re.sub(r"\s+", "", t)
    return items


COM_ROLE = {"委員長": "委員長", "副委員長": "副委員長", "委員": "委員"}


def analyze_committee(fn, text, reg, w_unm):
    lines, head, sp = split_speeches(text)
    if not sp:
        w_unm.writerow([fn, "", "発言が見つからない", ""])
        return None
    first = sp[0]["body"] if classify(sp[0]["label"])[0] == "agenda" else ""
    # 議題
    agenda = []
    m = re.search(r"＜議事日程＞(.*?)(?:＜委員出席状況＞|＜会議録＞|$)", first, re.S)
    if m:
        agenda = [re.sub(r"\s+", " ", l).strip() for l in m.group(1).split("\n") if l.strip()]
    # 出席委員
    attendees = []
    m = re.search(r"１　出席した委員(.*?)(?:２　欠席した委員|＜会議録＞|$)", first, re.S)
    if m:
        for l in m.group(1).split("\n"):
            mm = re.match(r"^\s*(副委員長|委員長|委員)?[\s　]*(.*?)\s*$", l)
            if not mm or not mm.group(2):
                continue
            role = mm.group(1) or "委員"
            for nm in re.split(r"　{2,}", mm.group(2).strip("　 ")):
                key = squash(nm)
                if key:
                    attendees.append({"role": role, "name": key, "id": reg.get(key)})
    counts = Counter()
    mchars = Counter()
    cch = Counter()   # 委員長・副委員長としての発言(議事進行を含む)
    cchars = Counter()
    for s in sp:
        kind, nm = classify(s["label"])
        if kind == "cmember" and reg.get(nm):
            counts[reg.get(nm)] += 1
            mchars[reg.get(nm)] += len(s["body"])
            if re.search(r"(副委員長|委員長)$", nfkc(s["label"])):
                cch[reg.get(nm)] += 1
                cchars[reg.get(nm)] += len(s["body"])
    mname = head.get("会議名", "")
    nm = re.search(r"年(.+?)（", mname)
    return {
        "fileName": fn, "date": file_date(fn).isoformat() if file_date(fn) else "", "kind": kind_of(fn),
        "meeting": mname, "committee": nm.group(1).strip() if nm else mname,
        "agenda": agenda[:30], "attendees": attendees, "speeches": len(sp),
        "chars": sum(len(s["body"]) for s in sp), "member_speeches": dict(counts), "member_chars": dict(mchars), "chair_speeches": dict(cch), "chair_chars": dict(cchars),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", default="raw/minutes")
    ap.add_argument("--out", default="data")
    ap.add_argument("--registry", default="data/members_registry.json")
    ap.add_argument("--from", dest="date_from", default="2026-07-25")
    ap.add_argument("--to", dest="date_to", default="2099-12-31")
    a = ap.parse_args()
    d_from = datetime.date.fromisoformat(a.date_from)
    d_to = datetime.date.fromisoformat(a.date_to)
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    reg = Registry(a.registry)
    files = []
    for p in sorted(pathlib.Path(a.minutes).glob("*.txt")):
        dt = file_date(p.stem)
        if dt and d_from <= dt <= d_to and kind_of(p.stem):
            files.append(p)
    log = []

    def say(msg):
        line = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") + " " + msg
        print(line, flush=True)
        log.append(line)

    say("期間 %s〜%s の会議録 %d日" % (d_from, d_to, len(files)))
    # 1) 議席表から、その期の議員名簿を作る(本会議だけ)
    texts = {p.stem: p.read_text(encoding="utf-8") for p in files}
    roster = {}  # key -> {"name": 表記, "days": n, "first": date, "last": date}
    for fn, t in texts.items():
        if kind_of(fn) != "本会議":
            continue
        _, _, sp = split_speeches(t)
        if not sp or classify(sp[0]["label"])[0] != "agenda":
            continue
        for no, nm in parse_seats(sp[0]["body"]).items():
            key = squash(nm)
            r = roster.setdefault(key, {"name": nm, "days": 0, "first": file_date(fn).isoformat(), "last": file_date(fn).isoformat()})
            r["days"] += 1
            d = file_date(fn).isoformat()
            r["first"] = min(r["first"], d)
            r["last"] = max(r["last"], d)
    for key, r in roster.items():
        reg.add(key, r["name"])
    say("議席表の議員 %d人" % len(roster))
    if len(roster) > 34:
        say("警告: 議席表の人数が定数(31)を大きく超えています。期間に、前の期や次の期の会議が混ざっている可能性があります(期の境目の日付を確認してください)")
    # 2) 本会議の質問、委員会
    qs, coms, pdays = [], [], []
    with open(out / "unmatched.csv", "w", newline="", encoding="utf-8-sig") as fu:
        w_unm = csv.writer(fu)
        w_unm.writerow(["fileName", "開催日", "理由", "詳細"])
        nerr = 0
        for fn, t in texts.items():
            try:
                k = kind_of(fn)
                if k == "本会議":
                    blocks, info = analyze_plenary(fn, t, reg, roster, w_unm)
                    session = info.get("head", {}).get("会議名", "") if info else ""
                    _l, _h, _sp = split_speeches(t)
                    pm, pmc, pc, pcc = Counter(), Counter(), Counter(), Counter()
                    for _s in _sp:
                        _k, _n = classify(_s["label"])
                        _id = reg.get(_n) if _n else ""
                        if _k == "member" and _id:
                            pm[_id] += 1
                            pmc[_id] += len(_s["body"])
                        elif _k == "chair" and _id:
                            pc[_id] += 1
                            pcc[_id] += len(_s["body"])
                    pdays.append({
                        "fileName": fn, "date": file_date(fn).isoformat(), "kind": "本会議",
                        "meeting": re.sub(r"[（(].*$", "", nfkc(session)), "number": (re.search(r"第\d+号", nfkc(session)) or [""])[0] if re.search(r"第\d+号", nfkc(session)) else "",
                        "agenda": plenary_agenda_items(_sp[0]["body"]) if _sp and classify(_sp[0]["label"])[0] == "agenda" else [],
                        "speeches": len(_sp), "chars": len(t),
                        "member_speeches": dict(pm), "member_chars": dict(pmc), "chair_speeches": dict(pc), "chair_chars": dict(pcc),
                    })
                    for b in blocks:
                        key = b["name_key"]
                        mid = reg.get(key) or reg.add(key, key)
                        q = dict(b)
                        q.update({
                            "id": "%s-%02d" % (fn, b["order"]), "minutes_file": fn, "date": file_date(fn).isoformat(),
                            "session": re.sub(r"[（(].*$", "", nfkc(session)), "member": mid, "member_name": reg.name(mid),
                        })
                        del q["name_key"]
                        qs.append(q)
                else:
                    c = analyze_committee(fn, t, reg, w_unm)
                    if c:
                        coms.append(c)
            except Exception as e:  # noqa: BLE001
                nerr += 1
                say("ERROR %s: %r" % (fn, e))
                w_unm.writerow([fn, "", "解析中のエラー", repr(e)])
    members = []
    for key, r in sorted(roster.items(), key=lambda x: reg.get(x[0])):
        members.append({"id": reg.get(key), "name": r["name"], "yomi": "", "days": r["days"], "first_seen": r["first"], "last_seen": r["last"]})
    # 質問をした人が名簿にいなければ追加
    have = {m["id"] for m in members}
    for q in qs:
        if q["member"] not in have:
            members.append({"id": q["member"], "name": q["member_name"], "yomi": "", "days": 0, "first_seen": q["date"], "last_seen": q["date"]})
            have.add(q["member"])
    qs.sort(key=lambda q: (q["date"], q["id"]))
    coms.sort(key=lambda c: (c["date"], c["fileName"]))
    pdays.sort(key=lambda c: (c["date"], c["fileName"]))
    (out / "plenary_days.json").write_text(json.dumps(pdays, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "members.json").write_text(json.dumps(members, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "questions.json").write_text(json.dumps(qs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out / "committees.json").write_text(json.dumps(coms, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    reg.save()
    low = [q for q in qs if q["conf"] < 0.9]
    say("質問 %d件(一般 %d / 代表 %d)、確信度0.9未満 %d件、委員会・協議会 %d日、エラー %d" % (
        len(qs), sum(q["type"] == "一般質問" for q in qs), sum(q["type"] != "一般質問" for q in qs), len(low), len(coms), nerr))
    (out / "log_parse.txt").write_text("\n".join(log) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
