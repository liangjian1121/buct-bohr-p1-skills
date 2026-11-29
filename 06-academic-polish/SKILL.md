---
name: academic-polish-preserve
description: >
  学术语言润色，强调语义保持与最小编辑，并产出可核验的修改清单。
  守住限定词强度、数字、单位、引用编号与图表指向，统一术语，
  为每一处修改记录原文、改文、修改类型与理由。
  在需要润色英文摘要、论文章节、基金申请或审稿回复，或检查改写是否改坏原意时使用。
  纯科学问答、不涉及稿件修改时不要调用。
---

# 学术语言润色（语义保持 + 最小编辑 + 修改清单）

本 Skill 只做一件事：**在不改坏原意的前提下改正学术文本，并让每一处修改可被复核**。

对应四个问题中最容易被基础 Agent 做砸的部分：

- **没改坏**：限定强度、数据、单位、引用编号、图表指向保持原样。
- **讲得清**：每处修改都有原文、改文、修改类型与理由。
- **改得对**：优先消灭语法、句法、搭配与标点硬错误，而不是整段换一种说法。
- **说得像**：术语全篇统一，语气符合目标文体，但不靠加强结论来“更像论文”。

不要开发完整的写作系统。不要编造材料之外的事实、数据、文献或术语定义。不要提交预制答案或冒充正式案例结果。不要编造评测分数或软件运行状态。

## 适用与不适用

适用：已有待润色稿件（摘要、章节、申请书、回复信、中英译文），需要改正语言问题、统一术语、并给出可核对的修改记录。

不适用：从零撰写论文、解释图表的科学含义、或在用户只是提问而没有稿件时擅自改写他人文本。

## 运行环境与路径

这是一道 Skill 写作题。参赛提交物是本 Skill 及其文本资源，对应 Harbor 约定中的 `/app/submission/SKILL.md`。评测时评测器把实际 Skill 安装到 `/skills/weekly-skill`，再在组织方固定案例上运行官方 DeepSeek Harness。不要在包里放入正式案例答案。

工作目录用 `/app/work`，不要修改 `/input` 下的原始文件。

| 路径 | 用途 |
|------|------|
| `/input/case.json`、`/input/task.md` | 案例任务与输入说明。先读这两份，再按其给出的路径找稿件、术语表和文体约束。 |
| `/skills/weekly-skill/` | Skill 本体、脚本与规则。 |
| `/app/work/` | 中间文件（原文抽取、保护项、改稿、注释）。 |
| `/app/output/` | 最终可编辑成品与 `result.json`。 |

案例中的实际文件和原论文是事实依据。遇到领域标签与文件内容不符时，以文件内容为准，不补造数据。PDF 若存在，直接解析原 PDF，不要假设已有预抽取答案层。

若评测环境提供 `environment/resources.yaml`（官方资源入口，捆绑文件相对该目录，预装路径描述固定镜像），先读它再决定调用哪些预装工具。公开题面声明的可用工具可能包括 scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool、latex-compiler、office-renderer、browser-automation、font-discovery；工具不在当前环境时如实记录，不要假装已经运行。流水线会在常见路径查找该文件；本包不伪造其内容。

资源限制：Skill 资源最多 50 个 UTF-8 文本文件，单文件不超过 500KB，合计不超过 2MB，禁止符号链接，不要包含 `__pycache__`、点文件或 `.xml`。运行预算大约 64 次模型请求、900 秒、每次回复（含推理）16384 tokens；尽早写出诚实的部分结果，再逐步改进。

若 `case.json` 含 `output_contract`（或 `expected_outputs` / `required_outputs` 等同等字段），`/app/output/result.json` 必须保留其中全部字段，并补上 `case_id`。再写入本 Skill 的扩展字段。不要丢弃官方字段。公开题面可能不含该字段；以运行时的 `/input/case.json` 为准，不要事先编造一份官方契约。找不到 `case_id` 就留空并说明，不要编造。

## 必须遵循的评测路径

官方 DeepSeek Harness 必须按下面的顺序调用脚本，**不得跳过** `changelog.md`、`review_flags.md` 和 `metrics.json`。尽早把已有产物写到 `/app/output`。

```bash
# 1. 复制输入、锁定原稿、抽取保护项与术语清单、写出部分结果
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage prepare

# 2. Agent 判断（脚本做不到、也不得被跳过）
#    - 阅读 /app/work/case_summary.json、task.md、manuscript.original.md
#    - 阅读 /app/work/guards.original.json 与 terms.original.json
#    - 阅读 /skills/weekly-skill/rules/ 下的三份规则
#    - 按最小编辑原则改写；不得加强/削弱限定词，不得改数字、单位、引用、图号
#    - 有术语表时可先：
#        python /skills/weekly-skill/scripts/analysis.py apply-glossary \
#          --in /app/work/manuscript.original.md \
#          --glossary <术语表路径> \
#          --out /app/work/manuscript.revised.md \
#          --changes /app/work/change_annotations.json
#    - 保存改稿为 /app/work/manuscript.revised.md（或 .txt / .tex）
#    - 把修改类型与理由写入 /app/work/change_annotations.json
#      （字段：original, revised, change_type, reason）

# 3. 复核保护项、术语、修改清单，写出正式结果
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage finalize \
  --manuscript /app/work/manuscript.revised.md \
  --write-result
```

也可分步调用同一目录下的 `guards.py`、`analysis.py`、`text_io.py`、`write_result.py`。脚本只用 Python 标准库。

`--stage all` 只在已经有改稿时才会自动 finalize；仅 prepare、还没有改稿时不会把原文冒充成已润色结果。

## 核心原则

1. **保护项先于文采**。先由脚本锁定数学、引用、图表号、数字与单位、限定词类别，再改语言。
2. **最小编辑**。能改一个词就不要重写全句；重复运行同一段落时不要继续“优化”已正确的句子。
3. **限定强度守恒**。may / suggest / associated with / approximately / not，以及“可能 / 提示 / 相关 / 大约 / 并非”，属于不同强度，不得沿阶梯上移或下移。详见 `rules/preservation.md`。
4. **讲得清**。没有原文、改文、修改类型和理由的改动，不能视为完成。
5. **术语服从术语表与全文一致性**，不发明材料中没有的译名。详见 `rules/terminology-and-register.md`。

Markdown、LaTeX 与纯文本是一等格式。`.docx` 用 zip+XML 抽文本（无额外依赖），保真有限，必须同时保留 Markdown 工作稿，不得假装 Word 成品已完整成功。PDF 优先用环境中的 `pdftotext` 或平台 pdf-text-tool / ocr-tool；失败则如实记录。若环境有 office-renderer 或 latex-compiler，可为相应成品附 PDF/PNG 预览；没有该工具则如实记录。

## 必须完成的动作

在案例 `task.md` 要求的范围内完成下列动作；若某项因材料缺失做不到，在结果里单独说明，不要假装完成。不要因为公开题面列举了方向，就对案例没有要求的部分编造产物。

1. **读约束**：受众、文体（期刊/摘要/学位论文/基金/审稿回复）、语言（含是否翻译）、格式要求、指定章节。
2. **锁定原文**：确认真正要润色的文本，保存为工作稿，不改 `/input`。
3. **改得对**：处理主谓一致、时态与语态、冠词与介词、单复数、悬垂修饰、标点、明显搭配错误。
4. **没改坏**：改后运行保护项复核；限定词、数字、单位、引用、图号若有变动，必须回改或在人工确认中解释（默认应回改）。
5. **说得像**：统一术语与缩写首次出现形式；按目标文体去掉口语化或宣传化用语，但不得因此改写主张强度。
6. **讲得清**：输出完整改稿、逐条修改清单与需人工确认项。

## 输出与自查

输出至少包括：

| 文件 | 说明 |
|------|------|
| `/app/output/manuscript.polished.md` | 润色后的完整文本，可直接继续编辑。 |
| `/app/output/manuscript.editable.md` | 与上一份相同的可编辑稿（便于任务口径对照）。 |
| `/app/output/manuscript.original.md` | 本轮实际处理的原文抽取，便于对照。 |
| `/app/output/changelog.md` | 原文—改文—修改类型—理由清单。 |
| `/app/output/diff.md` | 便于阅读的对照说明。 |
| `/app/output/change_records.json` | 结构化修改记录。 |
| `/app/output/review_flags.md` | 需人工确认项、材料缺口、运行异常。 |
| `/app/output/metrics.json` | 本案例运行时的编辑率、保护项核对、清单完整度。这是增益可验证性的证据，不是官方白板或分数。 |
| `/app/output/guards.report.json` | 保护项复核明细。 |
| `/app/output/terms.report.json` | 术语一致性复核明细。 |
| `/app/output/result.json` | 见下方字段。用 `write_result.py` 合并官方契约。 |

规则细节见 `rules/preservation.md`、`rules/minimal-edit-and-changelog.md`、`rules/terminology-and-register.md`。

自查清单（写入 `result.json` 的 `self_check`，有一项失败就不要写 `success`）：

- [ ] 改稿覆盖任务要求的文本范围，不是只给写作建议
- [ ] 数字、单位、引用编号、图表指向与原文一致
- [ ] 限定词强度没有被加强或削弱，否定范围与量词没有被改掉
- [ ] 术语与缩写在改稿中一致，未发明新术语
- [ ] 每一处有效修改都有原文、改文、修改类型与理由
- [ ] 新增或删除的句子已标出，且没有材料外事实
- [ ] 数学公式、DOI、URL 未被破坏
- [ ] `changelog.md`、`review_flags.md`、`metrics.json` 均已写出
- [ ] `result.json` 含 `case_id`（若输入提供）及 `output_contract` 要求的全部字段，并含诚实的 `status`、`sources`、`uncertainty`、`change_records`

## result.json

先复制 `output_contract` 中的官方字段，再保证至少包含：

```json
{
  "case_id": "从 case.json 读取，不得编造",
  "status": "success | partial | failed",
  "outputs": {
    "manuscript_polished": "manuscript.polished.md",
    "manuscript_editable": "manuscript.editable.md",
    "changelog": "changelog.md",
    "review_flags": "review_flags.md",
    "metrics": "metrics.json"
  },
  "sources": [],
  "uncertainty": [],
  "change_records": [],
  "manual_review": [],
  "gaps": [],
  "errors": [],
  "self_check": {},
  "limits": "若为 partial 或 failed，必须说明未完成项和原因"
}
```

`status` 只能反映真实完成度。材料缺失、无法判断、运行失败要分开展示。部分结果也必须标明界限。保护项复核失败、清单不完整或出现未解释的增删句时，不得写 `success`。

## 异常处理

| 情况 | 处理 |
|------|------|
| 稿件缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能解析的部分仍输出。流水线会尽早写 `result.json`。 |
| PDF / Word 抽取不完整 | 保留已抽出文本并说明保真限制；需要时改用平台 PDF/OCR/Office 工具，不要假装原格式写回成功。 |
| 编码混乱或中英日混排 | 尝试 utf-8 / gb18030 / utf-16；仍有乱码则标注，不猜测被损坏的数据。 |
| 超长输入 | 按章节或段落分批润色，尽早保存已完成部分；不要丢弃未处理章节而不说明。 |
| 公式与引用混杂 | 先按保护项锁定，再改公式外的语言。 |
| 术语表内部冲突、目标文体不明 | 不自动选择，写入 `review_flags.md`。 |
| 翻译任务 | 不要求句面全等，但数字、引用、图号与限定类别必须对齐。 |
| 保护项复核失败 | 优先回改，而不是在清单里把误改解释成润色。 |
| 超时或请求次数不够 | 先保存已处理章节、当前改稿、已有清单和复核报告。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整流程与失败路径见 `examples/README.md` 和 `examples/failure_modes.md`。

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。
