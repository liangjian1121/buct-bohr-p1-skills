---
name: methods-experiments-grounded
description: >
  方法与实验章节写作：从配置、日志、代码和实验记录中抽取步骤、设置、参数、
  数据集、对照与复现要素，生成可编辑章节并做来源对齐；不编造材料外数值。
  在需要根据实验材料补写或核对方法与实验章节、参数表、复现清单或缺口追问时使用。
  不涉及实验材料的纯理论问答、引言撰写或独立的参考文献整理时不要调用。
---

# 方法与实验章节写作（材料锁定 + 来源对齐 + 缺口追问）

本 Skill 只做一件事：**把散落的实验材料整理成可编辑、可复核的方法与实验章节，并且不写材料里没有的事实**。

对应四个容易被基础 Agent 做砸的问题：

- **写得全**：步骤、实验设置、参数、数据集与划分、对照、复现与限制都要落到稿面上，而不是只留下能读通的主干。
- **写得准**：参数取值、数据集版本与划分、训练与评测条件必须与配置、日志和代码一致，禁止为了段落通顺补数值。
- **做得着**：版本、环境、随机种子和命令能让读者按文复做；没有的项留 [GAP]，不编造。
- **说得住**：冲突、缺口和不确定处显式标注并交作者确认；限制条件指向具体失效场景，而不是套话。

不要开发完整的学术写作系统。不要编造材料之外的数据、步骤、仪器、版本或限制。不要提交预制答案或冒充正式案例结果。不要编造评测分数或软件运行状态。

## 适用与不适用

适用：已经有配置文件、实验日志、代码片段、数据说明或实验记录，需要补写、改写或核对方法与实验章节，并给出参数表、来源映射和追问清单。

不适用：纯理论推导、引言或相关工作写作、独立的参考文献整理、LaTeX 工程编译，或用户只是提问而没有实验材料时凭常识“写一节方法”。

## 运行环境与路径

这是一道 Skill 写作题。参赛提交物是本 Skill 及其文本资源，对应 Harbor 约定中的 `/app/submission/SKILL.md`。评测时评测器把实际 Skill 安装到 `/skills/weekly-skill`，再在组织方固定案例上运行官方 DeepSeek Harness。不要在包里放入正式案例答案。

工作目录用 `/app/work`，不要修改 `/input` 下的原始文件。

| 路径 | 用途 |
|------|------|
| `/input/case.json`、`/input/task.md` | 案例任务与输入说明。先读这两份，再按其给出的路径找配置、日志、代码、数据说明和其他材料。 |
| `/skills/weekly-skill/` | Skill 本体、脚本与规则。 |
| `/app/work/` | 中间文件（材料副本、要素清单、脚手架、改稿）。 |
| `/app/output/` | 最终可编辑成品与 `result.json`。 |

案例中的实际文件和原论文是事实依据。遇到领域标签与文件内容不符时，以文件内容为准，不补造数据。PDF 若存在，直接解析原 PDF，不要假设已有预抽取答案层。

若评测环境提供 `environment/resources.yaml`（官方资源入口，捆绑文件相对该目录，预装路径描述固定镜像），先读它再决定调用哪些预装工具。公开题面声明的可用工具可能包括 scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool、latex-compiler、office-renderer、browser-automation、font-discovery；工具不在当前环境时如实记录，不要假装已经运行。流水线会在常见路径查找该文件；本包不伪造其内容。

资源限制：Skill 资源最多 50 个 UTF-8 文本文件，单文件不超过 500KB，合计不超过 2MB，禁止符号链接，不要包含 `__pycache__`、点文件或 `.xml`。运行预算大约 64 次模型请求、900 秒、每次回复（含推理）16384 tokens；尽早写出诚实的部分结果，再逐步改进。

若 `case.json` 含 `output_contract`（或 `expected_outputs` / `required_outputs` 等同等字段），`/app/output/result.json` 必须保留其中全部字段，并补上 `case_id`。再写入本 Skill 的扩展字段。不要丢弃官方字段。公开题面可能不含该字段；以运行时的 `/input/case.json` 为准，不要事先编造一份官方契约。找不到 `case_id` 就留空并说明，不要编造。

## 必须遵循的评测路径

官方 DeepSeek Harness 必须按下面的顺序调用脚本，**不得跳过**参数表、缺口清单和对齐报告。尽早把已有产物写到 `/app/output`。

```bash
# 1. 复制输入、记录 case_id 与 output_contract、写出部分结果
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage prepare

# 2. 从配置、日志、代码和记录中抽取六类要素，生成脚手架与参数表
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage extract

# 3. Agent 判断（脚本做不到、也不得被跳过）
#    - 阅读 /app/work/case_summary.json、/input/task.md 以及工作区中的原始材料
#    - 阅读 /app/output/element_inventory.json、parameter_table.md、
#      methods_chapter.scaffold.md、gaps_and_questions.md
#    - 阅读 /skills/weekly-skill/rules/ 下的三份规则
#    - 在脚手架基础上改写成连贯的方法与实验章节
#    - 只能使用要素清单中的事实；冲突保留 [CONFLICT]，缺口保留 [GAP]
#    - 不要补写清单里没有的数字、版本、种子、命令或仪器
#    - 限制条件若材料有写，保持具体失效场景，不要改成套话
#    - 保存为 /app/work/methods_chapter.md（或 .txt / .tex）

# 4. 对齐正文与材料，写出正式结果
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage finalize \
  --chapter /app/work/methods_chapter.md \
  --write-result
```

也可分步调用同一目录下的 `extract_elements.py`、`align_and_check.py`、`write_result.py`。脚本只用 Python 标准库。

`--stage all` 在已经有 `methods_chapter.md` 时才会自动 finalize；仅 prepare 和 extract、还没有改稿时，不会把脚手架冒充成已完成章节。若必须在没有改稿时先交出可编辑底稿，显式加上 `--allow-scaffold`，此时 `status` 应为 `partial`。

## 核心方法

本 Skill 的增量不在“套一套方法章节模板”，而在 **抽取要素 → 锁定脚手架 → 改写正文 → 对齐核查 → 缺口追问**：

1. **抽取**。从 YAML/JSON/TOML/INI、requirements、Python 常量与 argparse 默认值、日志与实验记录中抽出步骤、设置、参数、数据集、对照和复现项，并记录文件路径与行号。
2. **冲突与缺口**。同名参数不同取值列为 [CONFLICT]；常见复现字段缺失列为 [GAP]。不在这一步填写任何推断值。
3. **材料锁定脚手架**。`methods_chapter.scaffold.md` 只展开已抽出的事实和标记，作为可编辑底稿。
4. **Agent 改写**。把脚手架写成符合任务体裁和受众的章节，但数字和来源不得增加。
5. **对齐**。检查正文中的数值是否都能在清单中找到，材料中的关键要素是否被写到，冲突是否仍被标记。

规则细节见 `rules/fidelity.md`、`rules/coverage.md`、`rules/gaps-and-limits.md`。结构模板见 `resources/chapter_outline.md`。

Markdown、LaTeX 与纯文本是一等格式。`.docx` 若出现在案例材料中，应优先用平台 office 工具或如实说明抽取限制；本包不附带 `.xml` 资源。PDF 优先用环境中的 `pdftotext` 或平台 pdf-text-tool / ocr-tool；失败则如实记录，不编造 PDF 内容。若环境有 office-renderer 或 latex-compiler，可为相应成品附 PDF/PNG 预览；没有该工具则如实记录。

## 必须完成的动作

在案例 `task.md` 要求的范围内完成下列动作；若某项因材料缺失做不到，在结果里单独说明，不要假装完成。不要因为公开题面列举了六个方向，就对案例没有要求的部分编造产物。

1. **读约束**：受众、文体、语言、格式、指定章节和不得改动的范围。
2. **锁定材料**：确认真正的配置、日志、代码、数据说明和已有草稿，保存到工作区，不改 `/input`。
3. **写得全**：在材料允许的范围内覆盖六类要素；缺的标 [GAP]。
4. **写得准**：正文数值与参数表、配置和日志一致；有冲突则并列写出。
5. **做得着**：复现清单尽量给出代码版本、环境、命令、数据获取方式。
6. **说得住**：输出完整可编辑稿、来源映射、修改记录、人工确认项和材料缺口。

## 输出与自查

输出至少包括：

| 文件 | 说明 |
|------|------|
| `/app/output/methods_chapter.md` | 可继续编辑的方法与实验章节。 |
| `/app/output/methods_chapter.scaffold.md` | 仅含已抽出事实的材料锁定底稿。 |
| `/app/output/parameter_table.md` | 带来源的参数表。 |
| `/app/output/element_inventory.json` | 结构化要素清单。 |
| `/app/output/source_map.md` | 正文数字到材料位置的映射。 |
| `/app/output/alignment_report.md` | 未对齐数值、漏项和未解消冲突。 |
| `/app/output/gaps_and_questions.md` | 缺口、冲突与追问。 |
| `/app/output/reproducibility_checklist.md` | 复现清单（只含材料中出现的项）。 |
| `/app/output/changelog.md` | 本章节如何从材料生成或核对。 |
| `/app/output/review_flags.md` | 需人工确认项、材料缺口、运行异常。 |
| `/app/output/metrics.json` | 本案例运行时的抽出条数、冲突数、未对齐数。这是可核验记录，不是官方白板或分数。 |
| `/app/output/result.json` | 见下方字段。用 `write_result.py` 合并官方契约。 |

自查清单（写入 `result.json` 的 `self_check`，有一项失败就不要写 `success`）：

- [ ] 可编辑章节覆盖任务要求的范围，不是只给写作建议
- [ ] 正文中的高优先级数值、版本、种子和划分都能追溯到材料
- [ ] 没有为行文补出的数值
- [ ] 材料中的参数冲突已被标记，没有悄悄取舍
- [ ] 六类要素：材料有的已写入，材料没有的已标 [GAP]
- [ ] 限制条件指向具体失效场景，或已标明材料未给出
- [ ] `parameter_table.md`、`source_map.md`、`gaps_and_questions.md`、`changelog.md` 均已写出
- [ ] `result.json` 含 `case_id`（若输入提供）及 `output_contract` 要求的全部字段，并含诚实的 `status`、`sources`、`uncertainty`、`change_records`

## result.json

先复制 `output_contract` 中的官方字段，再保证至少包含：

```json
{
  "case_id": "从 case.json 读取，不得编造",
  "status": "success | partial | failed",
  "outputs": {
    "methods_chapter": "methods_chapter.md",
    "parameter_table": "parameter_table.md",
    "source_map": "source_map.md",
    "gaps_and_questions": "gaps_and_questions.md",
    "changelog": "changelog.md",
    "review_flags": "review_flags.md"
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

`status` 只能反映真实完成度。材料缺失、无法判断、运行失败要分开展示。部分结果也必须标明界限。出现未对齐的高优先级数值、未标记的冲突、或只交付脚手架时，不得写 `success`。

## 异常处理

| 情况 | 处理 |
|------|------|
| 材料缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能抽出的部分仍输出。流水线会尽早写 `result.json`。 |
| PDF / Word 抽取不完整 | 保留已抽出文本并说明保真限制；需要时改用平台 PDF/OCR/Office 工具，不要假装原格式写回成功，也不要编造文件内容。 |
| 编码混乱 | 尝试 utf-8 / gb18030 / utf-16；仍有乱码则标注，不猜测被损坏的数据。 |
| 配置与日志冲突 | 列出全部取值和来源，标 [CONFLICT]，不自动选边。 |
| 参数无来源、数据集版本不明 | 标 [GAP] 并向作者追问；不填常见默认值。 |
| 超长输入 | 按文件分批抽取，尽早保存清单和部分章节。 |
| 权限不足或工具不可用 | 记录尝试过的路径和失败原因，不编造运行成功。 |
| 超时或请求次数不够 | 先保存脚手架、参数表、已有改稿、对齐报告和当前 `result.json`。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整流程与失败路径见 `examples/README.md` 和 `examples/failure_modes.md`。

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。
