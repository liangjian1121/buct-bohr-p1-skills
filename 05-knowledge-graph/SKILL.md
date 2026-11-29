---
name: literature-knowledge-graph
description: >
  从当前案例提供的论文文本抽取实体和关系，为每个实质节点和边绑定
  source_id、段落 ID 与原文短引，并在同一图谱中保留两篇独立文献。
  跨篇只记录候选同一概念或不得合并的理由，不把相同术语当成同一实验实例，
  也不把不同论文的数值与条件合成一个结论。支持至少 3 个带证据的查询和增量更新。
  在需要文献知识图谱、实体关系抽取、证据回链、别名对齐、图谱查询或跨篇对照时使用。
---

# 文献知识图谱构建

本 Skill 只做一件事：把当前案例中的真实论文变成**抽得准、连得对、对得齐、查得到、回得去**的图谱。不要凭常识补节点，也不要把共现或推测写成直接关系。

安装位置：`/skills/weekly-skill`。评测时读取 `/input/case.json` 与 `/input/task.md`，在 `/app/work` 加工，最终结果写到 `/app/output`（必须包含 `result.json`）。不要提交预制答案，不要编造正式案例或分数。

当前题面的输入修订需要同时处理两篇独立论文：`corpus-manifest.json` 记录 DOI、作者、哈希和许可证；`material.json` 是两篇正文段落的汇总索引；`primary-material.json` 与 `secondary-material.json` 分别对应两篇，均可回溯原文。根级 DOI / 标题 / 作者只属于第一篇，不得套到第二篇。

## 何时调用

用户或案例要求从论文构建知识图谱、抽取实体关系、绑定出处、做别名或跨篇对齐、导出图谱或回答图谱查询时，应加载本 Skill 并走下面的流程。脚本负责读入语料、保守候选、同篇合并、跨篇对齐记录、校验、查询和导出；你负责对照原文补全或修正有证据的实体与关系，并处理脚本标出的不确定项。

## 标准流程

预算有限（平台约 64 次请求、900 秒）。先跑流水线拿到可核验的图谱草稿，再只补有原文依据的节点和边。一开始就写入 `result.json`，随后覆盖改进。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

也可分步执行：

1. `scripts/prepare_workspace.py`：把 `/input` 中已有文件复制到 `/app/work`，记录 `case_id`、`output_contract` 和查询问题。不修改 `/input`，不编造缺失文件。
2. `scripts/load_corpus.py`：读取清单与两篇材料，按 `source_id` 归段。定位使用输入中的 `paragraph_id`（组织方 JATS 段落 ID）。本包若无 PDF 页码，不得把自建“第 1 页”称为原 PDF 页。同篇多种格式合并为同一来源。
3. `scripts/extract_candidates.py`：从正文和清单元数据抽取保守候选（作者、缩写定义、带线索的方法/材料短语、带条件的指标）。若 `/input` 或 `/app/work` 中有 `annotations.json`，在同一证据规则下合并。
4. `scripts/build_graph.py`：先摄入 primary，再摄入 secondary，保留已有编号。同篇内可按大小写或缩写定义合并，并记录依据。
5. `scripts/align_entities.py`：跨篇只写 `candidate_same_as` 或 `not_same_as`，不把两篇节点塌缩成一个。相同通用术语不等于同一物理样品、模型实例、数据集或实验条件；指标数值与条件不得跨篇融合。
6. `scripts/query_graph.py`：至少实际执行 3 个查询（各篇方法、跨篇对齐与不得合并项、各篇指标及条件），并执行 case/task 中的其他问题。无证据时标为无法确定，不要编答案。
7. `scripts/validate_graph.py`：检查缺证据、短引不在段落中、错误类型、串用第一篇元数据、编造节点、跨篇数值融合，以及查询是否满 3 个且带证据。
8. `scripts/export_graph.py`：写出 `graph.json`、`graph.md`、`graph.ttl`（UTF-8 文本，不是 XML）。
9. `scripts/write_result.py`：把草稿与官方 `output_contract` 合并为 `/app/output/result.json`。`run_pipeline.py` 已调用；若你补了标注或改了图谱，请再运行构建之后的步骤或整条流水线。

对照原文修订时，把补标写入 `/app/work/annotations.json`（格式见 `examples/sample_annotations.json`，该文件只是示例），然后重跑流水线。不得删除证据字段，不得把未报告或冲突改写成无依据的事实。

## 定稿核对清单（必须实际执行）

1. `corpus_summary.json` 里确实是两篇独立论文。根级 DOI/title/authors 只属于 primary，不得套到 secondary。同篇的 JSON 与 Markdown 不算两篇。
2. 每个实质节点和边都有独立的 `source_id`、`paragraph_id`（组织方 JATS 段落 ID，不是 PDF 页码）和原文短引；短引必须能在该段落中找到。
3. `alignment.json` 只有 `candidate_same_as` 或 `not_same_as`。相同方法/材料术语若条件、样品或数值不同，必须是 `not_same_as`，不得把两篇结果合成一个结论。
4. `queries.json` 至少有 3 个**已执行**查询，每个都有结果子图、证据或明确的无法确定项。
5. `validation.json` 无关键错误后再定稿。有错误时 `status` 只能是 `partial` 或 `failed`，并在 `limits` 说明。
6. 不要在输出里写“原 PDF 第 1 页”之类自建页码。

详细口径见 `resources/extraction_rules.md`、`resources/schema.json` 和 `resources/quality_checks.md`。

## 交付物

写入 `/app/output/`：

| 文件 | 作用 |
|------|------|
| `graph.json` | 节点、边、对齐记录和增量快照 |
| `graph.md` | 可继续阅读和编辑的图谱说明 |
| `graph.ttl` | Turtle 文本导出，便于检查，不是 RDF/XML |
| `alignment.json` | 跨篇候选同一概念与不得合并的记录 |
| `queries.json` | 实际执行的查询、结果子图、证据和无法确定项 |
| `validation.json` | 质量检查结果 |
| `corpus_summary.json` | 两篇来源的元数据与加载警告 |
| `result.json` | 评测主结果，见下节 |

不要用空文件假装已经导出。不要在输出里写入自造的正式案例答案。

## result.json 契约

若 `case.json` 含 `output_contract`（或 `expected_outputs` / `required_outputs` / `outputContract`），必须保留其中全部字段，并写入 `case_id`。`case_id` 只能从运行时案例复制；找不到就留空并在 `limits` 中说明，禁止编造。公开题面可能没有该字段，不要事先编造一份官方契约。

先复制官方字段，再保证至少包含：

```json
{
  "case_id": "",
  "status": "success | partial | failed",
  "outputs": {},
  "sources": [],
  "uncertainty": [],
  "change_records": [],
  "manual_review": [],
  "gaps": [],
  "errors": [],
  "self_check": {},
  "limits": ""
}
```

`status` 必须反映真实完成度：材料缺失、无法判断、运行失败要分开写清。部分结果必须说明界限。

## 抽取原则

- **抽得准**：实体必须在提供的文本中真实出现，类型为研究者、材料、方法、任务、指标或结论。不要补常识概念。
- **连得对**：关系类型、方向和适用条件必须与原文一致。转述、共现和推测不能当成直接证据；区分作者自述与他人转述。
- **对得齐**：同篇别名、缩写、大小写可以合并并记下依据。跨篇先保留各自节点，再记录候选或拒绝合并。不要强迫每个别名都合并。
- **查得到、回得去**：每个实质节点和边使用独立的 `source_id`、`paragraph_id` 和原文短引。查询必须真正执行，并给出子图与证据。
- 实际输入文件和原论文是事实依据；不要根据错误的领域标签补造数据。
- 不提供的图像、附件或底层实验数据中的数值不得推断。原文未报告或源内冲突必须明确保留。

## 异常处理

| 情况 | 处理 |
|------|------|
| 材料缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能读的部分仍输出。尽早写 `result.json`。 |
| 只有一篇或无法区分两篇 | 保留已有来源，记录缺篇；不要把同篇的两种格式当成跨篇证据。 |
| 段落没有 JATS id | 可分配顺序号，但必须标明这是处理用 id，不是原 PDF 页，也不是官方 JATS id。 |
| 输入含 XML 核对文件 | 仅在运行时对照，不要把 Skill 资源写成 XML，也不要从中推断正文未给出的数值。 |
| 实体同名但对象不同 | 保持两个节点，写 `not_same_as` 和理由。 |
| 关系证据冲突 | 两端证据都保留，`confidence=conflict`，不擅自取舍。 |
| 查询无结果 | `status=no_result` 或证据不足，禁止编造。 |
| 超时或请求次数不够 | 保留已有图谱和当前 `result.json`，在 `limits` 写明未完成部分。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整说明见 `examples/README.md`。

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。

## 维护与依赖

- 语言：Python 3 标准库。不依赖作者个人文件或未声明的网络服务。
- 不要为了“补全”图谱而编造 DOI、页码、样品或实验结果。
- 资源都是 UTF-8 文本。不要向本 Skill 目录添加点文件、`.xml`、符号链接、字节码或二进制文件。
