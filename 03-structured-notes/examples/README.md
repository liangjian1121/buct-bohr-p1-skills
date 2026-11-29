# 示例说明（不是正式案例）

`examples/` 只用来演示调用方式和输出形状，**不是**组织方的 3 个固定案例，也不是提交用的预制答案。这里没有任何正式案例的内容，也不能用来推测正式成绩。

## 主示例

- `sample_case.json`：示例 `case_id` 为 `example-not-official`，并带有占位字段 `output_contract.official_placeholder = keep-me`，用于检查官方字段是否被保留。
- `sample_task.md`：要求产出结构化笔记，并回答两个问题。
- `sample_paper.md`：自撰示例短文，含章节、数字、方法条件、局限、图/表提及，以及一处“未报告”的内容（pouch cell）。

成功时应在输出目录看到：

- `notes.md`：可编辑笔记，章节顺序与示例论文一致（Introduction → Methods → Results → Discussion → Conclusions），而不是一份脱离章节的通篇摘要；并含六项要素覆盖和方法条件台账。
- `paper_card.json` 与 `conditions.json`：研究问题、数据、方法条件、主要发现、结论、局限，以及 25 °C、n = 3、0.05 M、0.5 A g-1 等条件，各带锚点或明确的 missing 标记。
- `knowledge_points.json`、`qa.json`、`verification.json`、`result.json`。
- `result.json` 必须保留 `case_id=example-not-official` 和 `official_placeholder=keep-me`。
- 第二个问题应标成证据不足或“原文写明未考察 pouch cell”，不能编造 pouch-cell 数据。
- 图、表提及应留下定位，不得编造表中未见的数值。

## 补充自检样本（同样非正式）

- `sample_conflict.md`：同一指标给出 310 与 265 两个比容量且没有比较措辞，用于检查冲突必须被标出、不能自行取舍。
- `sample_two_column.txt`：模仿 `pdftotext -layout` 的双栏文本和重复页眉，用于检查先左栏后右栏，且页眉不进入章节正文。

## 调用

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

或手动把对应示例复制为 `case.json`、`task.md` 与论文文件后运行 `scripts/run_pipeline.py`。本地自检通过只说明示例数据符合设计，不是正式评测成绩。
