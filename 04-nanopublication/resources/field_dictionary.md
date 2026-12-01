# 字段字典（Skill 内部约定）

本字典定义本 Skill 写出的机器可读字段。它不是组织方隐藏的官方 `output_contract`。若运行时 `case.json` 含有 `output_contract`（或 `expected_outputs` / `required_outputs` / `outputContract`），必须原样保留那些字段，并只从案例复制 `case_id`，不得编造。

## result.json 顶层

| 字段 | 含义 | 约束 |
|------|------|------|
| `case_id` | 案例标识 | 只从运行时案例复制；找不到则留空并在 `limits` 说明 |
| `status` | 运行状态 | 仅 `success` / `partial` / `failed` |
| `outputs` | 主结果 | 见下表；路径指向 `/app/output` 中的真实文件 |
| `sources` | 用到的材料与定位 | 每条含文件、页码/段落（如有）和用途 |
| `uncertainty` | 无法确定的项 | 不得改写成确定事实 |
| `change_records` | 处理步骤记录 | 脚本和人工修改都应留下痕迹 |
| `manual_review` | 需要人工接管的位置 | 写清缺什么、在哪接着做 |
| `gaps` | 材料或字段缺口 | 如无文本层、无 DOI、证据跨图 |
| `errors` | 运行错误 | 工具缺失、文件损坏等 |
| `self_check` | 脚本自检摘要 | 不是正式成绩 |
| `limits` | 本次结果的边界 | `partial`/`failed` 时必填 |
| `contract_warnings` | 契约合并时的提示 | 脚本生成，供核查 |

## outputs 主结构

| 字段 | 含义 |
|------|------|
| `source` | 来源元数据：title、authors、year、version、journal、identifiers（doi/pmid/pmcid/arxiv/url）、source_files。缺失则留空并标记，不编造。 |
| `units` | 从原文切出的段落/句子单元，含 `unit_id`、`page`、`para_id`、`text`、`locator`。 |
| `assertions` | 原子断言列表，见下一节。 |
| `quality_report` | 过宽、证据不足、关系类型、主体混淆、来源缺失等检查结果。 |
| `exports` | 导出文件登记，如 `assertions.json`、`assertions.records.json`、`provenance_chain.json`、`assertions.md`、`assertions.ttl`。Turtle 仅作为运行时 UTF-8 文本写到 `/app/output`，不作为 Skill 资源中的 `.xml`。 |
| `provenance_chain` | 断言到证据位置再到论文标题/作者/年份/标识符的追溯链。 |

## 单条断言

| 字段 | 含义 | 约束 |
|------|------|------|
| `id` | 断言编号，如 `A001` | 稳定、可引用 |
| `text` | 可独立判断真假的一条断言 | 保留条件与范围；不要把整段摘要塞进一条 |
| `conditions` | 条件短语列表 | 如温度、剂量、物种、时间 |
| `scope` | 限定范围 | 如 in vitro、指定人群；不得无根据地扩大 |
| `subject` | 主体 | 单一主体；多主体并列且各自可验证时应拆开 |
| `relation` | 关系类型 | 受控词表见 `relation_vocabulary.json` |
| `object` | 客体或测量对象 | 可为空，但须说明 |
| `polarity` | `positive` / `negative` / `hedged` / `absent` / `uncertain` | 须与原文否定和模糊措辞一致 |
| `evidence.span` | 最小充分证据片段 | 必须是原文中真实存在的连续片段，禁止改写或编造 |
| `evidence.kind` | `direct` 或 `inference` | 推论必须标明，不能当成直接证据 |
| `evidence.location` | 页码、段落、单元、字符偏移、locator | 他人应能按此回到原文 |
| `evidence.sufficiency` | `minimal` / `partial` / `insufficient` / `not_found` | `not_found` 时不得假装已绑定 |
| `confidence.level` | `high` / `medium` / `low` | 依据写在 `rationale` |
| `confidence.rationale` | 置信依据 | 说明证据是否直接、条件是否完整 |
| `quality_flags` | 质量标记列表 | 见 `quality_rules.md` |
| `identifiers` | 本地稳定标识 | 如 `local:<case>/<id>`；不要伪造已签名的 nanopub URI |
| `source_unit_ids` | 来源单元 | 必须能在 `units` 中找到 |

## 状态口径

- `success`：材料可读，断言已拆分且关键条目都有可回原文的直接证据，质量检查无阻断性问题。
- `partial`：完成了部分拆分或绑定，但存在无法判断、证据不足、扫描件无文本层、跨图证据等限制。
- `failed`：无法读取材料、输入缺失，或无法诚实产出任何可核验断言。


## 追溯记录

`assertions.records.json` 中每条记录应包含：`assertion_id`、`text`、主体/关系/客体、`conditions`、`scope`、`evidence_span`、`evidence_location`（filename、page、para_id、unit_id、start、end、locator）、来源标题/作者/年份/版本/identifiers，以及 `quality_flags` 与本地标识符。缺失字段留空，不编造 DOI 或页码。
