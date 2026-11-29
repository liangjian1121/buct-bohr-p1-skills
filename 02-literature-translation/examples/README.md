# 示例说明（不是正式案例）

`examples/` 只用来演示调用方式、输出形状和核验规则，**不是**组织方的 3 个固定案例，也不是提交用的预制答案。

## 输入

- `sample_case.json`：示例 `case_id` 为 `example-not-official`，并带占位字段 `output_contract.official_placeholder = keep-me`，用于检查官方字段是否被保留。
- `sample_task.md`：要求把短文译为中英/英汉双语对照，并保持术语与数字可核验。
- `sample_paper.md`：自撰示例短文，含重复术语、数字单位、公式、引用、图注和一处否定/未考察陈述。
- `sample_glossary.lock.json`、`sample_translations.good.json`、`sample_translations.bad.json`：仅用于本地自检的示例术语锁定与正/误译文，同样不是正式答案。

## 调用

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

或把示例文件复制为 `case.json`、`task.md` 与论文后手动运行：

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --input-dir /path/to/copied-examples \
  --work-dir /tmp/trans-work \
  --output-dir /tmp/trans-out
```

流水线本身不编造科学译文，只切分、抽术语、保护引用/公式/数字并写出双语骨架。示例自检会另外载入脚本生成的单元，填入明确标注为示例的译文，用于检查核验器能否抓住漏数字、漏引用、术语不一致和否定丢失。

## 示意输出（示例，非正式成绩）

- `alignment.json` / `bilingual.md`：段号与原文一一对应。
- `glossary.json`：至少包含示例中重复出现的关键术语候选。
- `verification.json`：数字、引用、图表编号和否定关系的检查清单。
- `result.json` 必须保留 `case_id=example-not-official` 和 `official_placeholder=keep-me`。

本地自检通过只说明示例数据符合设计，不是正式评测成绩。
