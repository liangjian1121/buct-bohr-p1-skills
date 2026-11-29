# 字段字典

本字典描述论文卡片、章节笔记、方法条件台账与知识点字段。字段值必须来自当前论文，不能用通用模板句填空。原文没有的字段记为 `missing`，不得写成事实。

## 论文卡片（必须覆盖的要素）

评分要求笔记覆盖研究问题、数据、方法、结果、结论、限制。卡片用下列字段对应；缺一项就要在 `gaps` 里显式记录，而不是省略。

| 字段 | 含义 | 优先章节 | 机器可先抽 | 必须人工确认 |
|------|------|----------|------------|--------------|
| title | 论文题名 | 文首、题名页 | 文首首段 | 副标题、运行标题是否误抽 |
| authors | 作者与单位（若出现） | 文首 | 含机构词或人名排列的短行 | 通讯作者、同等贡献标记 |
| research_question | 研究要回答的问题或目的 | Introduction、Abstract | 含 aim / investigate / 旨在 / 研究问题 等线索的句子 | 把背景句误当成问题 |
| data | 数据、样本、材料及其来源与规模 | Methods、Data、Abstract | 数据集、样本量、材料来源、纳入排除 | 样本量是否完整、来源是否张冠李戴 |
| methods | 方法，以及让结论成立的条件 | Methods、Experimental | 操作句与条件句（温度、浓度、装置、协议、n） | 条件是否被丢掉或挪到别的实验 |
| main_findings | 主要发现，保留数字、单位和比较对象 | Results、Abstract、Discussion | 结果句中的数值与对照 | 数字、单位、基线、比较对象 |
| conclusions | 作者结论，须带使其成立的前提 | Conclusion、Discussion | 结语线索句 | 夸大或脱离前提 |
| limitations | 局限、未考察项与适用范围 | Discussion、Limitation、Conclusion | 局限、未报告、不可推广、仅在某条件下 | 把“未来工作”写成已完成结果 |

`methods` 之外，另输出 **方法条件台账**（`conditions`）：每一条只记录原文中出现的条件，字段包括 `kind`、`value`、`raw`、`anchors`。常见 `kind`：`temperature`、`concentration`、`sample_size`、`duration`、`rate_or_current`、`apparatus`、`atmosphere`、`other`。没有原文依据的条件不得补造。

## 章节笔记

按论文原有标题和顺序输出，不套用通用 IMRaD 模板改名。每节尽量包含：本节作用、要点（优先取与目的/方法/结果/限制有关的句子，而不是只截开头几句）、章节承接、页码/段落范围、锚点。本节出现但未能读出内容的图、表、公式，应记为“存在但未读出”，不要编数值。

## 知识点

类型：`term`、`question`、`data`、`method`、`finding`、`limitation`、`condition`。缩写与全称应互为 `aliases`，避免重复条目。同一术语下出现不能由“从 A 到 B / 相比 / respectively”解释的不同数值时，标为 `conflict`，并保留双方锚点。

## 置信度

- `supported`：能指回原文句子或图表位置。
- `inferred`：由邻近句子归纳或检索命中，尚需核对。
- `uncertain`：原文表述含糊，不能当成确定事实。
- `missing`：当前材料中未找到。
- `conflict`：原文内部或图表与文字不一致，不能自动抹平。
- `not_reported`：原文明确写了未考察或未报告。

## 机器可判定与必须人工确认

机器可先判定：章节标题是否被切出、锚点是否指向已抽出的段落、字段是否为空、数值是否出现在对应证据句、是否存在“未报告”表述、同单位同指标的数值冲突。

必须人工确认：论断是否完整、条件是否张冠李戴、双栏或 OCR 后锚点是否偏移、图表内容、以及任何被标为 `inferred` / `uncertain` / `conflict` 的条目。
