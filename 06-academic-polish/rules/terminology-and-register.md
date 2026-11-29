# 术语一致性与学术语域：说得像

## 术语

- 案例若提供术语表，以术语表的规范写法为准，不要另造译名。
- 同一概念在摘要、引言、方法、结论中保持一种中英文写法、一种连字符与大小写习惯。
- 缩写首次出现应保留“全称 (ABBR)”形式（若原文已有或任务要求补全）。不要删除已有定义，也不要编造未给出的全称。
- 异形写法（metal organic framework / metal-organic framework / metal–organic framework）应统一。可先运行：

```bash
python /skills/weekly-skill/scripts/analysis.py apply-glossary \
  --in /app/work/manuscript.original.md \
  --glossary /app/work/materials/<glossary-file> \
  --out /app/work/manuscript.revised.md \
  --changes /app/work/change_annotations.json
```

  然后再做语法与语气修改。自动替换只处理术语表里的精确异形，不会改写上下文。

- 术语表内部冲突时不要自动合并，写入 `review_flags.md` 请人工确认。

## 语域

目标文体以 `task.md` 为准，常见差异：

| 文体 | 语气要点 |
|------|----------|
| 期刊论文 / 英文摘要 | 克制、具体，避免口号和未支持的绝对化 |
| 学位论文 | 可稍详，仍保持学术人称与时态习惯 |
| 基金申请书 | 可强调意义，但不得把初步结果写成已完成的确定性结论 |
| 审稿回复 | 逐点、礼貌、准确复述审稿意见，不改数据 |

处理原则：

- 删口语化、宣传化用词（“a lot of”“breakthrough”“众所周知”等）时，不得顺便加强或削弱原结论。
- 原文已有的绝对化或宣传化表述，如任务未要求改语气，先标出再决定；不要在改稿里**新增**这类用语。
- 人称（we / 本文 / 被动）服从目标期刊或任务说明，而不是随意统一。
- 纯内容问答、解释术语、或用户只是在讨论科学问题而不是提交稿件时，**不要擅自润色**。
