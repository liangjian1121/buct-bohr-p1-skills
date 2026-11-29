# 文献知识图谱构建 Skill

从当前案例提供的论文中抽取带证据的实体和关系，在同一图谱中保留两篇独立文献，做保守的跨篇对齐，并执行可回查的查询。本仓库是参赛 Skill 本体，不是正式测试案例，也不包含预制答案。

## 调用

Skill 安装于 `/skills/weekly-skill`（本地开发则可直接使用本目录）。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

输入为运行时的 `/input/case.json`、`/input/task.md` 以及案例提供的文献材料（典型文件名：`corpus-manifest.json`、`material.json`、`primary-material.json`、`secondary-material.json`）。工作目录可写，不要改输入。最终在 `/app/output/result.json` 保留官方 `output_contract` 字段，并复制案例中的 `case_id`；找不到就留空，不要编造。

## 目录

- `SKILL.md`：给 Agent 的用途、流程、契约和异常处理
- `scripts/`：准备输入、加载语料、候选抽取、构图、对齐、校验、查询、导出、写结果、本地自检
- `resources/schema.json`、`resources/extraction_rules.md`、`resources/quality_checks.md`、`resources/query_templates.json`
- `examples/`：自撰的两篇短示例，仅演示接口，不是正式案例

## 本地自检

```bash
python scripts/selfcheck_example.py
```

自检只覆盖示例短文和空输入，通过与否都不是赛事成绩。

## 依赖

Python 3 标准库。若案例输入中带有 XML 核对文件，运行时可选用标准库对照段落，但本 Skill 不包含、也不提交 XML 资源。

## 范围与限制

- 适合已提供正文段落（带 `paragraph_id`）的两篇文献的证据绑定图谱与查询。
- 脚本抽取是保守的，完整关系往往需要 Agent 对照原文补标。
- 跨篇相同术语只作为候选，不会自动合并为同一实验实例。
- 不保证从图像、补充附件或未提供的底层数据中恢复数值。
