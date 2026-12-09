# 議員ごとの発言回数・発言文字数(期ごと・年度ごとの集計)

AIが数えやすいように、質問・本会議・委員会での発言の回数・文字数を集計したものです。表(.md)と、計算に使えるCSVがあります。
全期・年度別: [議員×年度別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/all_members_by_fy.csv) / [議員別の全期合計CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/all_members_total.csv)

## 数え方
- 発言: 会議録の「○」で始まる1つの発言(1回の発言)の数です。
- 発言文字数: 発言の本文の文字数です(「○名前(役職)」の見出しは含みません。空白・改行を含みます)。
- 区分(重なりなし):
  - 質問: 一般質問・代表質問での、質問した議員本人の発言(市側の答弁は含みません)。
  - 本会議その他: 本会議での、質問以外の議員の発言(質疑・討論・提案説明など)。
  - 委員会: 常任委員会などでの、委員長・副委員長以外としての発言。
  - 委員長等: 委員会での、委員長・副委員長としての発言(議事進行を含む)。
  - 議長等: 本会議での、議長・副議長としての発言(議事進行を含む)。
- 活動量として比べるときは、「委員長等」と「議長等」を除いた3区分(質問・本会議その他・委員会)を使います。議事進行の影響を除くためです(議員マップでは、委員長・副委員長・議長・副議長を活動量から除き、役職加算で調整しています)。
- 年度: 4月〜翌年3月です(令和7年度 = 2025年4月〜2026年3月)。期(任期)は7月で切り替わるため、期ごとの表では、期をまたぐ年度は2つの表に分かれます。年度別の全期の表は all_members_by_fy.csv です。
- 出席: 会議録の「出席した委員」の欄に載った会議、または、その会議で発言した会議の数です(欄が読み取れない会議があるため)。
- 数えていないもの: 議員協議会(発言は議長・議会運営委員長の議事進行だけのため)、特別委員会など、解析で委員会として読み取れなかった会議、議員が議長・委員長でない場面の、発言者の表記が読み取れなかった発言。
- これらは事実の数字で、評価ではありません。委員会の所属や任期の長さが人によって違うので、人どうし・期どうしの単純な比較には向きません。
- 数字は、解析のしかたで多少ずれることがあります。確かめるときは、会議ごとのCSVと、会議録の本文を見てください。

## 期ごとの集計
- 前々任期(平成30年7月〜令和4年7月): [表](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07.md) / [議員別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07_members.csv) / [議員×委員会別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07_committee.csv) / [会議ごとCSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07_meetings.csv)
-  前任期(令和4年7月〜令和8年7月): [表](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07.md) / [議員別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07_members.csv) / [議員×委員会別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07_committee.csv) / [会議ごとCSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07_meetings.csv)
- 令和8年7月〜(現任期): [表](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07.md) / [議員別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07_members.csv) / [議員×委員会別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07_committee.csv) / [会議ごとCSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07_meetings.csv)
