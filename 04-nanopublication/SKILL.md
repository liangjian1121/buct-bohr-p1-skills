---
name: nanopublication-assertion-bind
description: >
  把论文段落拆成一条条可独立判断真假的科研断言，保留条件与范围，
  为每条断言绑定最小充分证据片段和原文位置，记录来源元数据，
  并检查断言过宽、证据不足、关系类型错误、主体混淆和来源缺失。
  不得编造断言或证据。找不到支撑或无法判断时必须明确标注。
  在需要 Nanopublication、断言拆解、证据绑定、来源追溯或结构化导出时使用。
---

# Nanopublication：断言拆解与证据绑定

本 Skill 只做一件事：把当前案例中的真实论文结论拆成**可独立验证、条件完整、证据可回原文、来源可追溯**的结构化断言。不要把整段摘要塞进一个“断言”字段，也不要编造原文没有的主体、数量、因果或范围。

安装位置优先识别 `/app/submission`（Harbor 独立评测 ingress 的规范路径），其次 `/skills/weekly-skill`。评测时读取 `/input/case.json` 与 `/input/task.md`，在 `/app/work` 加工，最终结果写到 `/app/output`（必须包含 `result.json`）。不要提交预制答案，不要编造正式案例或分数。流水线一开始就用标准库写出符合契约的 `result.json`，不依赖后续模块导入是否成功；中途失败也会覆盖为一份如实标成失败或部分完成的结果，不得因异常而空着不交。`run_pipeline.py` 在已经写出 `result.json` 时以退出码 0 结束。脚本不得抛出 `RuntimeError`；未捕获异常会被收住并记入结果。

本 Skill 选择的突破方向是一条可运行的最小闭环：**断言拆解 → 最小充分证据绑定 → 来源元数据 → 质量检查 → JSON/Markdown/Turtle 导出**。它不是完整的已签名 Nanopublication.org 系统。Turtle 只在运行时写成 `/app/output/assertions.ttl` 的 UTF-8 文本，Skill 资源树中不放 `.xml`。

相对只做崩溃防护的版本，拆解与导出还做了这些更严格的处理：在 `enzyme Y.` / `Enzyme W.` 这类实体缩写后仍按句切开，避免把相邻结论粘成一条；单句段落也会进入候选，避免只因同篇其他段落被切句而漏掉；并列测量（如 1 μM / 18% 与 10 μM / 42%）和中文“不能证明安全、有效或……”会拆成可单独判断的断言；证据绑定在措辞略有调整时，只回退到覆盖必要数字与线索的**原文连续窗口**，不编造摘录；`assertions.records.json` 与 `provenance_chain.json` 写入完整的页码/单元/偏移和论文标识符，便于追回原文。质量检查会抓住仍混在一起的独立小句，但不会把“Cellular assays and animal studies were not performed”这类共享谓语的名词并列误标为主体混淆。

## 何时调用

用户或案例要求做 Nanopublication、把结论拆成可验证断言、为断言绑定证据、记录论文来源，或导出可机器读取的知识单元时，应加载本 Skill 并走下面的流程。脚本负责切分候选、在原文中定位精确摘录、抽取已出现的元数据、做可复现的质量检查并写出结果骨架；你负责对照原文复核、拆开仍混在一起的断言、补回被丢掉的条件，并删掉任何离开原文的句子。

## 标准流程

预算有限（平台约 64 次请求、900 秒）。先跑流水线拿到候选断言和证据定位，一开始就写入 `result.json`，随后覆盖改进。

```bash
if [ -f /app/submission/scripts/run_pipeline.py ]; then
  SKILL_ROOT=/app/submission
elif [ -f /skills/weekly-skill/scripts/run_pipeline.py ]; then
  SKILL_ROOT=/skills/weekly-skill
else
  SKILL_ROOT="$(cd "$(dirname "$0")" && pwd)"
fi
python "$SKILL_ROOT/scripts/run_pipeline.py" \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

也可分步执行：

1. `scripts/prepare_workspace.py`：把 `/input` 中已有文件复制到 `/app/work`，记录 `case_id` 和 `output_contract`。不修改 `/input`，不编造缺失文件。
2. `scripts/extract_document.py`：从 PDF / DOCX / 文本 / HTML / 运行时提供的 JATS 或 XML 抽取正文，并尽量保留页码、段落 id。若 `case.json` 内嵌了长文本或 XML，`prepare_workspace.py` 会把它写成工作文件再抽取。扫描件、加密件、超长文会记入警告。没有文本层时不得补造正文；若平台提供 OCR，使用后必须标明文本来自 OCR。Skill 资源树本身不存放 `.xml`。
3. `scripts/extract_source_meta.py`：从案例字段、文内标签和 PDF 信息中收集标题、作者、年份、版本和 doi/pmid/pmcid/arxiv 等标识符。找不到就留空，不要编造。
4. `scripts/segment_units.py`：切成带定位的段落/句子单元（`U001`…），并尝试合并跨页未结束的句子。
5. `scripts/split_assertions.py`：把复合句拆成候选原子断言，前置条件（如温度、剂量、in vitro）会尽量带到每一条。脚本只改写原文措辞到“独立成句”所需的最小程度，不得新增事实。
6. `scripts/bind_evidence.py`：为每条断言在原文中查找精确摘录，记录页码/段落/单元/偏移，并在仍覆盖主体、关系、数字、否定和条件的前提下尽量缩短片段。找不到则 `sufficiency=not_found`，禁止用邻近无关句子顶替。
7. `scripts/quality_check.py`：检查断言过宽、证据不足、关系类型错误、主体混淆和来源缺失，并给出可复现依据。
8. 审阅 `/app/work/assertions.json` 与 `/app/output/quality_report.json`。修正后把审定稿存为 `/app/work/assertions.overrides.json`（或任意 JSON），再运行：

```bash
python "$SKILL_ROOT/scripts/split_assertions.py" \
  --work-dir /app/work \
  --overrides /app/work/assertions.overrides.json
python "$SKILL_ROOT/scripts/bind_evidence.py" --work-dir /app/work
python "$SKILL_ROOT/scripts/quality_check.py" --work-dir /app/work
python "$SKILL_ROOT/scripts/export_structures.py" \
  --work-dir /app/work --output-dir /app/output --case /input/case.json
python "$SKILL_ROOT/scripts/write_result.py" \
  --case /input/case.json \
  --draft /app/work/result.draft.json \
  --out /app/output/result.json
```

也可在保存 overrides 后重新运行 `run_pipeline.py --overrides /app/work/assertions.overrides.json`。

详细口径见 `resources/split_rules.md`、`resources/evidence_rules.md`、`resources/quality_rules.md`、`resources/field_dictionary.md` 与 `resources/methods.md`。关系类型使用 `resources/relation_vocabulary.json` 中的 Skill 内部词表，不是官方本体。


## 定稿核对清单（必须实际执行）

1. 每条断言只表达一个可判断真假的命题，条件与范围留在本条内，不要把整段摘要塞进一个字段。
2. 每条都有最小充分证据片段，并能指回原文位置（页码、段落或单元 id）。片段必须真能支持该断言；找不到则标为证据不足，不要编造。
3. 来源元数据（论文、作者、年份、版本、DOI 等标识符）只从输入材料填写，缺项留空并说明。
4. 查看 `quality_report.json`：断言过宽、证据不足、关系类型错误、主体混淆、来源缺失必须保留为 flag，不得为了“通过”而删掉。
5. `assertions.json`、`assertions.records.json`、`assertions.md` 与 `assertions.ttl` 应能被直接解析；字段名与 `resources/field_dictionary.md` 一致。
6. 冲突、未报告、扫描件无文本层等情况已在 `status` / `limits` / `uncertainty` 中分开说明。

## 交付物

写入 `/app/output/`：

| 文件 | 作用 |
|------|------|
| `assertions.json` | 断言、主体与关系、证据片段、位置、来源、置信依据、质量标记 |
| `assertions.records.json` | 每条断言的扁平记录，含证据位置和来源标识符 |
| `provenance_chain.json` | 断言→证据定位→论文元数据的追溯链 |
| `assertions.md` | 便于人工复核的可读导出 |
| `assertions.ttl` | 运行时生成的 UTF-8 Turtle，便于机器解析；不是已签名 nanopub |
| `source_metadata.json` | 论文、作者、年份、版本、标识符和源文件 |
| `units.json` | 带定位的原文单元 |
| `quality_report.json` | 五项质量检查的汇总 |
| `result.json` | 评测主结果，见下节 |

如有页面预览或 OCR 中间件，把真实文件放到 `/app/output` 并在 `outputs` / `sources` 中登记。不要用空文件假装已经渲染或已经读出图中数值。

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

`outputs` 应覆盖题面强调的层次：断言、主体与关系、证据片段、证据位置、来源元数据、置信度依据和标识符。`status` 只能是 `success`、`partial` 或 `failed`。`partial` / `failed` 时必须填写 `limits`，并把无法判断的项放入 `uncertainty`，不要写成确定事实。需要人工接着做的位置写入 `manual_review`。

## 断言写法

- 一条断言只包含一个可判断真假的点；并列结果、对比和“因为…所以…”的两端应拆开。
- 条件与范围必须保留：剂量、温度、时间、物种、体系、人群、n 值、in vitro / in vivo。
- 保留 `may`、`suggest`、`did not`、`not reported` 等模糊或否定措辞，不得升格为确定事实或因果。
- `evidence.span` 必须是原文连续摘录。推论标记为 `inference`，并降低置信度。
- 图/表中的数值如果没有对应文本层，只记录图号/表号并请求人工看图，不要编造读数。

## 异常处理

| 情况 | 处理 |
|------|------|
| 缺少 `case.json` 或材料 | `status=failed`，说明缺什么；仍写出包含全部契约字段的 `result.json`；不编造案例内容 |
| `case.json` 不是合法 JSON | 记入 `errors`，`status=failed`，保留能解析的部分，不中断到没有结果文件 |
| 输入是 JATS/XML 或内嵌在 `case.json` 中的正文 | 按原文抽取段落与来源元数据；解析失败则记录限制，不编造正文 |
| 扫描件无文本层 / 加密 PDF | 记录限制；能 OCR 则标明来源，否则不要补造正文 |
| 断言找不到支撑片段 | `sufficiency=not_found`，列入 `uncertainty`，不要借用无关句子 |
| 证据跨图或只有题注 | 写 locator 和图号，必要时 `partial` |
| 断言与证据冲突或极性相反 | 打上 `wrong_relation` 或 `insufficient_evidence`，以原文为准 |
| 来源元数据缺失 | 字段留空，打上 `missing_source`，不编造 DOI/作者/年份 |
| 官方契约字段未知 | 先原样保留 `output_contract` 中的字段，再补充本 Skill 字段 |

## 范围与限制

- 适合有文本层的论文段落（含 PDF、DOCX、纯文本、HTML，以及运行时提供的 JATS/XML 或 `case.json` 内嵌正文）：拆断言、绑定最小证据、记录来源并做机械质检。
- 启发式切分可能误切或漏切，定稿前必须对照原文。脚本不会编造科学结论。
- 受控关系词表是 Skill 内部约定，映射可能不完整；不确定时保留原文措辞并降低置信度。
- 不生成已签名、带 trusty URI 的官方 Nanopublication 对象，也不把示例输出当作正式案例答案。
