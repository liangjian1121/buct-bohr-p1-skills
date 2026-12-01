# 示例说明（不是正式案例）

`examples/` 只用来演示调用方式和输出形状，**不是**组织方的 3 个固定案例，也不是提交用的预制答案。本 Skill 不在资源树里放置 PDF 二进制文件；自检时由 `scripts/make_sample_pdf.py` 在临时目录生成一份双栏示例 PDF。

## 输入

- `sample_case.json`：示例 `case_id` 为 `example-not-official`，并带有占位字段 `output_contract.official_placeholder = keep-me`，用于检查官方字段是否被保留。
- `sample_task.md`：要求按正确阅读顺序解析双栏 PDF，并回答两个问题。
- `sample_spans.json`：纯坐标夹具，用于在没有 PDF 后端时检查多栏排序与页眉剥离算法。

## 调用

```bash
python /app/submission/scripts/selfcheck_example.py
# 若该路径不存在：python /skills/weekly-skill/scripts/selfcheck_example.py
```

或手动：

```bash
python /app/submission/scripts/make_sample_pdf.py /tmp/sample_two_column.pdf
python /app/submission/scripts/run_pipeline.py \
  --input-dir /path/to/input \
  --work-dir /tmp/docparse-work \
  --output-dir /tmp/docparse-out
```

运行手动流程时，输入目录需要同时有 `case.json`、`task.md` 和 PDF。自检脚本会完成复制与 PDF 生成。

## 示意输出（示例，非正式成绩）

成功时应在输出目录看到：

- `reading_order.md`：按左栏再右栏的阅读顺序排出的正文；页眉“Journal of Sample Studies”和页脚“Page N of 2”应出现在已剥离列表，而不是正文里。
- `sections.json`：至少包含 Introduction、Methods、Results、Conclusion、Discussion、References。
- `blocks.json`：每个块带 `page`、`block_id` 和 `bbox`。
- `structure.md` / `metadata.json` / `tables.json` / `formulas.json` / `coverage.json`：题录、表格行列、带编号公式与覆盖检查（示例才要求这些项都出现；正式论文缺项应保持 missing）。
- `result.json` 必须保留 `case_id=example-not-official` 和 `official_placeholder=keep-me`。
- 第一个问题应能从 Results 段回收 `91.3%`；第二个问题应标成证据不足，不能编造 pouch-cell 数据。

本地自检通过只说明示例数据符合设计，不是正式评测成绩。
