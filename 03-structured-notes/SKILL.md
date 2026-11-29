---
name: literature-structured-notes
description: >
  把一篇真实论文整理成与原文章节对齐、字段齐备、可继续编辑的结构化笔记。
  保留研究问题、数据、方法条件、主要发现、结论和局限，并把每条关键论断锚回页码、章节或段落。
  原文未报告、无法判断或材料冲突必须明确标出，不得写成事实。
  在需要文献总结、论文卡片、章节摘要、知识点提取、来源回链，或回答需依据原文的阅读问题时使用。
---

# 文献总结与结构化笔记

本 Skill 只做一件事：把当前案例中的真实论文变成**对得上、留得住、找得回、用得上**的笔记。不要输出一段脱离章节的通篇摘要，也不要套用通用 IMRaD 模板去改写原文结构。

安装位置：`/skills/weekly-skill`。评测时读取 `/input/case.json` 与 `/input/task.md`，在 `/app/work` 加工，最终结果写到 `/app/output`（必须包含 `result.json`）。不要提交预制答案，不要编造正式案例或分数。

## 何时调用

用户或案例要求“给论文、出笔记”，或需要章节摘要、论文卡片、带出处的问答时，应加载本 Skill 并走下面的流程。脚本负责切分、字段草稿、条件台账、锚点校验和 `result.json` 契约；你负责对照原文核验措辞、数字、变量、方法条件与未报告项。

## 标准流程

预算有限（平台约 64 次请求、900 秒）。先跑流水线拿到可编辑草稿，再只改需要核验的字段。一开始就写入 `result.json`，随后覆盖改进。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

也可分步执行：

1. `scripts/prepare_workspace.py`：把 `/input` 中已有文件复制到 `/app/work`，记录 `case_id`、`output_contract` 和任务问题。不修改 `/input`，不编造缺失文件。
2. `scripts/extract_document.py`：从 PDF / DOCX / 文本抽取正文。扫描件、加密件、双栏、超长文会记入警告。若页面像双栏，会尝试按**先左栏、后右栏**重排，并去掉重复页眉页脚；重排后仍须对照页面复核。没有文本层时，若运行环境提供 `pdftoppm` 与 `tesseract`（或平台 OCR 工具），可对前若干页尝试 OCR；失败则标明无法阅读，不得补造正文。
3. `scripts/segment_sections.py`：按论文自己的标题切章，保留原标题与顺序（支持编号标题与 Markdown `#` 标题）。切不到标题时保持页/段锚点，不要改填通用模板标题。
4. `scripts/build_notes.py`：起草论文卡片、章节笔记、方法条件台账、知识点清单和任务问答，全部带锚点；并检查未报告项与不能由比较措辞解释的数值冲突。
5. `scripts/index_notes.py`：为卡片字段、章节笔记、知识点、条件与限制建立可检索索引（`search_index.json` / `notes_index.md`）。需要查找时运行 `python scripts/index_notes.py --query "..."`.
6. `scripts/verify_notes.py`：机械检查锚点是否指向已抽出的段落、卡片中的数字是否出现在对应证据句，以及章节笔记顺序是否与论文自身标题顺序一致。校验通过不是正式成绩。
7. `scripts/write_result.py`：把草稿与官方 `output_contract` 合并为 `/app/output/result.json`。`run_pipeline.py` 已调用；若你手工改了草稿，请再运行 `index_notes.py`、`verify_notes.py` 和 `write_result.py`。

对照原文修订 `/app/output/notes.md` 和 `paper_card.json` 后，如有必要再更新 `result.json`。修订时不得删除锚点，不得把 `missing` / `uncertain` / `conflict` / `not_reported` 改写成无依据的事实。

## 定稿核对清单

在预算内至少核对下列各项。脚本只是机械初稿，不能代替对照原文。

- **对得上**：`notes.md` 的章节标题和顺序与论文自身一致，而不是套用 Introduction / Methods / Results 模板去改名。
- **留得住**：研究问题、数据、方法、结果、结论、限制六项都已填写，或已在缺口中显式标为缺失。让结论成立的前提（温度、浓度、装置、样本量、气氛、时间或倍率）写入方法条件台账，不要只留一句笼统方法概述。
- **找得回**：每条关键论断都有 `source:<file>#page=&section=&para=` 锚点；提到的图、表、公式应带 `fig=` / `table=` / `formula=`，若内容未读出，只记“存在但未读出”，不编数值。运行 `verify_notes.py` 确认段落存在。
- **用得上**：保留可编辑的 `notes.md` 与 JSON 卡片、条件台账、知识点，并用 `search_index.json` 做字段级检索；后续阅读或写作应能直接按锚点取用，而不是再读一遍通篇摘要。
- **诚实边界**：未报告、无法判断、材料冲突要分开写。同一指标出现不同数值且没有“从 A 到 B / compared with / respectively”等比较措辞时，标为 `conflict` 并保留双方锚点，不得自行取舍。
- 实际输入文件和原论文是事实依据；不要根据错误的领域标签补造数据。

## 交付物

写入 `/app/output/`：

| 文件 | 作用 |
|------|------|
| `notes.md` | 可继续编辑的主笔记（章节顺序与原文一致，含覆盖清单与条件台账） |
| `paper_card.json` | 统一字段，便于并排比较 |
| `section_notes.json` | 按章的目的、要点与承接 |
| `conditions.json` | 方法条件台账 |
| `knowledge_points.json` | 可检索条目，缩写与全称归并 |
| `qa.json` | 若 task/case 中有问题，给出带证据的回答或“证据不足” |
| `gaps.json` | 缺失、不确定、未报告与冲突 |
| `search_index.json` / `notes_index.md` | 可检索字段索引，条目带回原文锚点 |
| `verification.json` | 机械锚点/数字/章节顺序自检（不是正式成绩） |
| `result.json` | 评测主结果，见下节 |

PDF 若被渲染为预览图，把真实预览放到 `/app/output` 并在 `outputs` 中登记。不要用空文件假装已渲染。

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

## 阅读原则

- **对得上**：笔记骨架跟随论文自己的章节和论证顺序。
- **留得住**：研究问题、数据、方法条件、主要发现、结论和局限都要记录，尤其是让结论成立的前提。
- **找得回**：每条关键笔记使用 `resources/anchor_format.md` 中的锚点，指向章节、段落、页码或图表编号。
- **用得上**：输出可编辑 Markdown 与 JSON，便于检索、比较和后续写作。
- 字段定义见 `resources/field_dictionary.md`。可复用提纲见 `resources/notes_template.md`。
- 图表或公式如果没能解析，记下“图/公式存在但未读出”，不要编造其中的数值。

## 异常处理

| 情况 | 处理 |
|------|------|
| 材料缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能读的部分仍输出。尽早写 `result.json`。 |
| 扫描件、文本层极薄 | 尝试可用的 OCR；否则按页标记无法阅读，不编造正文。 |
| 加密或权限受限 PDF | 不要猜测口令。记录限制，能提取的范围如实写出。 |
| 双栏错序 | 先按左栏后右栏重排并保留警告；对照页面核对章节切分和锚点后再定稿。 |
| 超长论文 | 先保存已完成章节、卡片与条件草稿，再增量补全，不要在无草稿时耗尽预算。 |
| 非中文论文 | 按原文语言摘录关键句，需要时再翻译，且翻译不得替换原文锚点。 |
| 任务问题在文中找不到证据 | 回答标为证据不足，禁止补造。 |
| 原文写明未考察或未报告 | 标为 `not_reported`，不要用另一条件下的数字顶替。 |
| 数字或条件互相冲突 | `confidence=conflict`，列出双方锚点，不擅自取舍。 |
| 超时或请求次数不够 | 保留已有笔记和当前 `result.json`，在 `limits` 写明未完成部分。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整说明见 `examples/README.md`。除主示例外，另有自撰的冲突样本和双栏文本，仅用于本地自检。

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。

## 维护与依赖

- 语言：Python 3 标准库。PDF 文本层优先使用已安装的 `pdftotext` / `pdfinfo`（poppler）。DOCX 在可用时使用 `python-docx`。OCR 仅在 `pdftoppm` 与 `tesseract` 或平台 OCR 工具存在时启用。
- 不依赖作者个人文件或未声明的网络服务。不要为了“补全”字段而去编造 DOI、页码或实验结果。
- 资源都是 UTF-8 文本。不要向本 Skill 目录添加点文件、`.xml`、符号链接、字节码或二进制文件。
- 修改字段或锚点规则时，同步更新 `resources/field_dictionary.md`、`resources/anchor_format.md` 和 `examples/`，并再跑一遍 `scripts/selfcheck_example.py`。
