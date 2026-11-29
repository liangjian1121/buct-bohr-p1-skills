# 示例说明（不是正式案例）

`examples/` 只用来演示调用方式和输出形状，**不是**组织方的 3 个固定案例，也不是提交用的预制答案。

## 输入

- `sample_case.json`：示例 `case_id` 为 `example-not-official`，并带有占位字段 `output_contract.official_placeholder = keep-me`，用于检查官方字段是否被保留。
- `sample_task.md`：要求产出结构化笔记，并回答两个问题。
- `sample_paper.md`：自撰示例短文，含章节、数字、方法条件、局限和一处“未报告”的内容（pouch cell）。

## 调用

在任意工作目录执行（路径按实际安装位置改写）：

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

或手动：

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --input-dir /path/to/examples-copied \
  --work-dir /tmp/notes-work \
  --output-dir /tmp/notes-out
```

运行时请把示例文件放到输入目录，使 `case.json`、`task.md` 与 `sample_paper.md` 同时可见。自检脚本会完成复制。

## 示意输出（示例，非正式成绩）

成功时应在输出目录看到：

- `notes.md`：可编辑笔记，章节顺序与示例论文一致（Introduction → Methods → Results → Discussion → Conclusions），而不是一份脱离章节的通篇摘要。
- `paper_card.json`：研究问题、数据、方法条件、主要发现、局限等字段，各带锚点或明确的 missing 标记。
- `knowledge_points.json`、`qa.json`、`result.json`。
- `result.json` 必须保留 `case_id=example-not-official` 和 `official_placeholder=keep-me`。
- 第二个问题应标成证据不足或“原文写明未考察 pouch cell”，不能编造 pouch-cell 数据。

本地自检通过只说明示例数据符合设计，不是正式评测成绩。
