# 示例说明（不是正式案例）

`examples/` 只用来演示调用方式、字段形状、拆解/绑定规则和质检标记，**不是**组织方的 3 个固定案例，也不是提交用的预制答案。

## 输入

- `sample_case.json`：示例 `case_id` 为 `example-not-official`，并带占位字段 `output_contract.official_placeholder = keep-me`，用于检查官方字段是否被保留。其中的标题、作者、年份和 DOI 也是示例元数据，不是真实论文。
- `sample_task.md`：要求做断言拆解、证据绑定、来源记录和质量检查。
- `sample_paper.md`：自撰示例短文，含复合句、条件、否定、模糊措辞、未报道项和并列测量。
- `sample_paper_zh.md`：另写的中文非官方示例，用于检查中文条件句、并列测量和来源标签，同样不是正式案例。
- `sample_assertions.good.json`、`sample_assertions.bad.json`：仅用于本地自检的示例断言（含约 20 条可复用样例和若干故意出错的断言），同样不是正式答案。

## 调用

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

或把示例文件复制为 `case.json`、`task.md` 与材料后手动运行：

```bash
python /skills/weekly-skill/scripts/run_pipeline.py   --input-dir /path/to/copied-examples   --work-dir /tmp/nano-work   --output-dir /tmp/nano-out
```

流水线根据原文做启发式切分和证据定位，不会补造原文没有的科学结论。示意输出须视为示例：`result.json` 必须保留 `case_id=example-not-official` 和 `official_placeholder=keep-me`。

本地自检通过只说明示例数据符合设计，不是正式评测成绩。
