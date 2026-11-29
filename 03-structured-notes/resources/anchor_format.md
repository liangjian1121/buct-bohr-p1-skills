# 锚点格式

每条关键笔记、卡片字段和问答都要能回到原文位置。锚点粒度应能支持复核，而不是只写“见原文”。

## 定位器

```
source:<filename>#page=<page>&section=<section_id>&para=<para_id>
```

可选补充：`fig=1`、`table=1`、`formula=2`。

示例：`source:sample_paper.md#page=1&section=S3&para=p1.8`

JSON 中同时保留结构化字段：

```json
{
  "file": "/app/work/paper.pdf",
  "page": 3,
  "section_id": "S3",
  "para_id": "p3.2",
  "locator": "source:paper.pdf#page=3&section=S3&para=p3.2"
}
```

## 规则

- 页码来自 PDF 文本层页号；DOCX 或纯文本若无页码，使用段落号，并在警告中说明。
- `section_id` 必须对应本次切分得到的章节，不使用与原文不符的通用模板编号。
- 引用句子时把原文短句放进 `evidence_spans`，不要改写数字。
- 找不到位置就不要填假页码。应把字段标为 `missing` 或列入 `uncertainty`。
- 扫描件、双栏错序或 OCR 结果，锚点仍写页码，但要在 `limits` 中声明位置可能偏移，需对照页面图像复核。
