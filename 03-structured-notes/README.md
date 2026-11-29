# 文献总结与结构化笔记 Skill

给一篇真实论文，输出与原文章节对齐、字段齐备、可继续编辑的笔记，并把论断锚回出处。本仓库是参赛 Skill 本体，不是正式测试案例，也不包含预制答案。

## 调用

Skill 安装于 `/skills/weekly-skill`（本地开发则可直接使用本目录）。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

输入为运行时的 `/input/case.json`、`/input/task.md` 以及案例提供的论文文件。工作目录可写，不要改输入。最终在 `/app/output/result.json` 保留官方 `output_contract` 字段，并复制案例中的 `case_id`；找不到就留空，不要编造。

## 目录

- `SKILL.md`：给 Agent 的用途、流程、契约和异常处理
- `scripts/`：准备输入、抽文本、切章、起草笔记、写结果、本地自检
- `resources/field_dictionary.md`、`resources/anchor_format.md`、`resources/heading_patterns.json`
- `examples/`：自撰示例，仅演示接口，不是正式案例

## 本地自检

```bash
python scripts/selfcheck_example.py
```

自检只覆盖示例短文和空输入，通过与否都不是赛事成绩。

## 依赖

Python 3 标准库。可选：poppler（`pdftotext`、`pdfinfo`、`pdftoppm`）、`python-docx`、`tesseract`。缺工具时必须在结果里说明限制，不得假装已经读出正文。

## 范围与限制

- 适合论文 PDF / 文本 / DOCX 的章节化笔记和带证据的简短问答。
- 不保证扫描件、复杂双栏、加密文档的完整还原。
- 机械抽取可能漏检或误切标题，定稿前必须对照原文。
