# 議員ごとの発言回数・発言文字数(期ごとの集計)

AIが数えやすいように、委員会と質問での発言の回数・文字数を、期ごとに集計したものです。表(.md)と、計算に使えるCSVがあります。

## 数え方
- 発言: 会議録の「○」で始まる1つの発言(1回の発言)の数です。
- 発言文字数: 発言の本文の文字数です(「○名前(役職)」の見出しは含みません。空白・改行を含みます)。
- 委員会: 常任委員会など。委員長・副委員長としての議事進行の発言も、数に含みます。
- 数えていないもの: 議員協議会(発言者の書き方が違うため)、本会議での質疑・討論・採決(一般質問・代表質問以外)、特別委員会など、解析で委員会として読み取れなかった会議。
- 出席: 会議録の「出席した委員」の欄に載った会議、または、その会議で発言した会議の数です(欄が読み取れない会議があるため)。
- 質問: 一般質問・代表質問での、質問した議員本人の発言です(市側の答弁は含みません)。
- これらは事実の数字で、評価ではありません。委員会の所属や任期の長さが人によって違うので、人どうし・期どうしの単純な比較には向きません。
- 欠けている可能性: 会議録の書き方が違う会議、名簿と名前が合わない発言は、数えられていません。

## 期ごとの集計
- 前々任期(平成30年7月〜令和4年7月): [表](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07.md) / [議員別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07_members.csv) / [議員×委員会別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07_committee.csv) / [会議ごとCSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2018-07_meetings.csv)
- 前任期(令和4年7月〜令和8年7月): [表](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07.md) / [議員別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07_members.csv) / [議員×委員会別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07_committee.csv) / [会議ごとCSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2022-07_meetings.csv)
- 令和8年7月〜(現任期): [表](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07.md) / [議員別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07_members.csv) / [議員×委員会別CSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07_committee.csv) / [会議ごとCSV](https://raw.githubusercontent.com/chinjouojisan/kakogawa-kaigiroku-lab/main/all/stats/2026-07_meetings.csv)
