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

输入为运行时的 `/input/case.json`、`/input/task.md` 以及案例提供的论文文件。工作目录可写，不要改输入。最终在 `/app/output/result.json` 保留官方 `output_contract` 字段，并复制案例中的 `case_id`；找不到就留空，不要编造。手工修改 `notes.md` 或 JSON 后，请再运行：

```bash
python /skills/weekly-skill/scripts/verify_notes.py --work-dir /app/work --output-dir /app/output
python /skills/weekly-skill/scripts/write_result.py --case /app/work/case.json --draft /app/work/notes_build.json --out /app/output/result.json
```

`write_result.py` 也可不带草稿、只用于检查契约；流水线会在每一步结束后重写 `result.json`。

## 输入与输出

| 阶段 | 路径 | 说明 |
|------|------|------|
| 输入 | `/input/case.json`、`/input/task.md`、论文 PDF/文本/DOCX | 只读取已有文件 |
| 工作 | `/app/work/document.json`、`sections.json`、`case_summary.json` | 抽取与切章的中间结果 |
| 输出 | `/app/output/notes.md` | 可编辑主笔记，按原文章节顺序 |
| 输出 | `paper_card.json`、`section_notes.json`、`conditions.json`、`knowledge_points.json`、`qa.json`、`gaps.json` | 字段化结果 |
| 输出 | `verification.json` | 锚点与数字的机械自检，不是正式成绩 |
| 输出 | `result.json` | 合并官方 `output_contract` 与 `case_id` |

`notes.md` 中应能看到六项要素覆盖（研究问题、数据、方法、结果、结论、限制）和方法条件台账。字段含义见 `resources/field_dictionary.md`，锚点规则见 `resources/anchor_format.md`，可复用空白提纲见 `resources/notes_template.md`。

## 目录

- `SKILL.md`：给 Agent 的用途、流程、核对清单、契约和异常处理
- `scripts/`：准备输入、抽文本与双栏重排、切章、起草笔记、校验锚点、写结果、本地自检
- `resources/`：字段字典、锚点格式、标题检测词表、笔记模板
- `examples/`：自撰示例，仅演示接口，不是正式案例

## 本地自检

```bash
python scripts/selfcheck_example.py
```

自检覆盖：主示例短文、空输入、同一指标冲突样本、双栏文本。通过与否都不是赛事成绩，也不能推断正式案例的内容或分数。

## 依赖

Python 3 标准库。可选：poppler（`pdftotext`、`pdfinfo`、`pdftoppm`）、`python-docx`、`tesseract`。缺工具时必须在结果里说明限制，不得假装已经读出正文。

## 范围、限制与维护

- 适合论文 PDF / 文本 / DOCX 的章节化笔记和带证据的简短问答。
- 不保证扫描件、复杂多栏、加密文档或图表内部数值的完整还原。双栏会尝试按左栏后右栏重排，但仍可能偏移，需要对照原页。
- 机械抽取可能漏检或误切标题，也可能把比较句中的多个数字误报或漏报冲突；定稿前必须对照原文。
- 修改抽取规则或字段定义后，请同步文档与示例，并重新运行本地自检。不要向本目录添加点文件、`.xml`、符号链接或二进制文件。
