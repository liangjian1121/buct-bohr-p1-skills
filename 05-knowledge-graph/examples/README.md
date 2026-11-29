# 示例说明（不是正式案例）

`examples/` 只用来演示调用方式和输出形状，**不是**组织方的 3 个固定案例，也不是提交用的预制答案。

## 输入

- `sample_case.json`：示例 `case_id` 为 `example-not-official`，并带有占位字段 `output_contract.official_placeholder = keep-me`，用于检查官方字段是否被保留。
- `sample_task.md`：要求在同一图谱中处理两篇独立示例论文，并执行查询。
- `corpus-manifest.json`、`primary-material.json`、`secondary-material.json`、`material.json`：自撰的两篇彼此独立的短文，用来演示跨篇对齐与“不得合并数值/条件”。
- `sample_annotations.json`：可选的标注接口示例，同样不是正式答案。

两篇示例文的设定（仅用于自检，不是正式事实）：

- 第一篇使用 vacuum filtration 制备 graphene oxide (GO) 膜，在 1 bar 下对亚甲基蓝的截留率为 98%，未报告盐截留。
- 第二篇使用 pressure-assisted assembly 制备 reduced graphene oxide (rGO) 膜，在 5 bar 下对 NaCl 的截留率为 45%，未考察亚甲基蓝。文中把 vacuum filtration 作为他人先前工作提及。
- GO 在两篇都出现，可作为概念层候选；rGO 与 GO 不得合并为同一材料实例；98% 与 45% 不得合成一个结果。

## 调用

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

或把示例文件放到输入目录（`case.json`、`task.md` 与上述材料同时可见）后运行流水线。自检脚本会完成复制。

## 示意输出（示例，非正式成绩）

成功时应在输出目录看到：

- `graph.json` / `graph.md`：两篇来源的节点与边，各带 `source_id`、`paragraph_id` 和原文短引。
- `alignment.json`：跨篇候选同一概念，以及不得合并的记录。
- `queries.json`：至少 3 个实际执行的查询、结果子图和证据。
- `validation.json`：缺证据、错类型、串用第一篇元数据、跨篇数值融合等检查。
- `result.json`：必须保留 `case_id=example-not-official` 和 `official_placeholder=keep-me`。

本地自检通过只说明示例数据符合设计，不是正式评测成绩。
