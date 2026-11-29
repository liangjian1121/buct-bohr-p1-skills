# 字段字典

本字典描述论文卡片与笔记字段。字段值必须来自当前论文，不能用通用模板句填空。原文没有的字段记为 `missing`，不得写成事实。

| 字段 | 含义 | 优先章节 | 机器可先抽、必须人工确认的内容 |
|------|------|----------|--------------------------------|
| title | 论文题名 | 文首、题名页 | 副标题、运行标题是否误抽 |
| authors | 作者与单位（若出现） | 文首 | 通讯作者、同等贡献标记 |
| research_question | 研究要回答的问题或目的 | Introduction、Abstract | 把背景句误当成问题 |
| data | 数据、样本、材料及其来源与规模 | Methods、Data | 样本量、纳入排除条件 |
| methods | 方法，以及让结论成立的条件（温度、浓度、装置、协议） | Methods | 条件是否被丢掉 |
| main_findings | 主要发现，保留数字和比较对象 | Results、Abstract | 数字、单位、基线 |
| limitations | 局限与适用范围 | Discussion、Limitation、Conclusion | 把“未来工作”写成已完成结果 |
| conclusions | 作者结论，须带前提 | Conclusion | 夸大或脱离前提 |

置信度取值：

- `supported`：能指回原文句子或图表。
- `inferred`：由邻近句子归纳，尚需核对。
- `uncertain`：原文表述含糊，不能当成确定事实。
- `missing`：当前材料中未找到。
- `conflict`：原文内部或图表与文字不一致，不能自动抹平。

知识点类型：`term`、`question`、`data`、`method`、`finding`、`limitation`。缩写与全称应互为 `aliases`，避免重复条目。
