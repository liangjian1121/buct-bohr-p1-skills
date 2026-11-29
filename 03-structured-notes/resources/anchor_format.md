# 锚点格式

每条关键笔记、卡片字段、方法条件和问答都要能回到原文位置。锚点粒度应能支持复核，而不是只写“见原文”。

## 定位器

```
source:<filename>#page=<page>&section=<section_id>&para=<para_id>
```

可选补充：`fig=1`、`table=1`、`scheme=1`、`formula=2`。句子里若出现“Figure 1 / Table 2 / Eq. (3) / 图 1 / 表 2”，应写入对应参数，但不得假装已经读出图或表中的数值。

示例：`source:sample_paper.md#page=1&section=S3&para=p1.8&table=1`

JSON 中同时保留结构化字段：

```json
{
  "file": "/app/work/paper.pdf",
  "page": 3,
  "section_id": "S3",
  "para_id": "p3.2",
  "fig": "",
  "table": "1",
  "formula": "",
  "locator": "source:paper.pdf#page=3&section=S3&para=p3.2&table=1"
}
```

## 规则

- 页码来自 PDF 文本层页号；DOCX 或纯文本若无页码，使用段落号，并在警告中说明。
- `section_id` 必须对应本次切分得到的章节，不使用与原文不符的通用模板编号。
- 引用句子时把原文短句放进 `evidence_spans`，不要改写数字、单位或变量名。
- 找不到位置就不要填假页码。应把字段标为 `missing` 或列入 `uncertainty`。
- 扫描件、双栏重排或 OCR 结果，锚点仍写页码，但要在 `limits` 中声明位置可能偏移，需对照页面图像复核。
- 机械校验：`scripts/verify_notes.py` 会检查锚点中的 `para_id` / 页码能否在 `document.json` 或 `sections.json` 中落到一段真实文字，并检查卡片里的数字是否出现在对应证据句中。校验通过只说明位置能对上，不代替对科学含义的人工核对。
- 若一段文字在双栏重排前后发生变化，保留警告，不要为了对齐而去改写原文句子。
