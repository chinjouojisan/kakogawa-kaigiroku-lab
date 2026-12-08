"""memberspeech.py — 会議録の「○」で始まる発言行から、発言した議員(人物ID)を判定する(通信しない)
- 先頭の呼び名に、議員のフルネームが入っていれば、その議員
- 姓だけの呼び名(○谷委員、○立花議員 など)は、姓(先頭2文字)が議員の中で1人だけのときだけ数える。
  同じ姓の議員がいる場合(橋本・山本・藤原など)、姓だけの発言は数えない(取りこぼしになる)。
"""
import json
import pathlib
import re
import unicodedata

nf = lambda s: unicodedata.normalize("NFKC", s).replace("﨑", "崎")  # noqa: E731
ROLE = ("議員", "委員長", "副委員長", "委員", "議長", "副議長", "君")


class Speakers:
    def __init__(self, data="data/packs"):
        self.names = {}
        for p in sorted(pathlib.Path(data).glob("*/members.json")):
            for m in json.loads(p.read_text(encoding="utf-8")):
                self.names[m["id"]] = nf(m["name"])
        pre = {}
        for mid, n in self.names.items():
            pre.setdefault(n[:2], []).append(mid)
        self.sur = {s: v[0] for s, v in pre.items() if len(v) == 1}
        self.full = {n: mid for mid, n in self.names.items()}

    def who(self, line):
        """「○」で始まる1つの発言行 → 人物ID(議員でなければ None)"""
        if not line.startswith("○"):
            return None
        head = nf(line[1:])
        head = re.split(r"[\s　]{2,}", head, 1)[0][:30]
        for n, mid in self.full.items():
            if n in head:
                return mid
        for s, mid in self.sur.items():
            if head.startswith(s) and head[len(s):].startswith(ROLE):
                return mid
        return None
