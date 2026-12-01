---
name: literature-document-parse
description: >
  解析科研 PDF 的文本层与版面：修正双栏/多栏阅读顺序，抽出正文并去掉页眉页脚，
  识别章节层级，并整理标题、作者与单位、摘要、图表题注、表格行列、公式编号、
  参考文献与脚注；每一段都能指回页码与区块。读不出的部分如实标注，不猜测补全。
  在需要从论文 PDF 提取文字、还原栏序、切分章节、为翻译/问答/摘录提供可核验原文时使用。
---

# 文献文档解析（多栏阅读顺序 + 可回溯结构化抽取）

本 Skill 聚焦科研 PDF 解析：**把一份真实论文 PDF 抽成阅读顺序正确、页眉页脚分离、章节可切分、关键结构可目录化、每段都能指回原文位置的结果**。不要开发完整的 PDF 解析系统，不要理解图表的科学含义，不要编造读不出的文字。

安装位置优先 `/app/submission`，若无则使用 `/skills/weekly-skill`。评测时读取 `/input/case.json` 与 `/input/task.md`，在 `/app/work` 加工，最终结果写到 `/app/output`（必须包含 `result.json`）。不要提交预制答案，不要编造正式案例或分数。

公开作品目录：https://github.com/liangjian1121/buct-bohr-p1-skills/tree/main/01-literature-document-parse （见包内 `GITHUB_URL.txt`）。

## 何时调用

用户或案例要求“解析 PDF / 抽出正文 / 修正双栏串栏 / 识别章节 / 抽出表格或题注 / 给出带页码的摘录”时，应加载本 Skill 并走下面的流程。脚本负责抽取、栏序、页眉剥离、章节草稿、结构目录和 `result.json` 契约；你负责对照原 PDF 抽查阅读顺序、结构目录和未读出标记。

## 运行环境与路径

这是一道 Skill 写作题。参赛提交物是本 Skill 及其文本资源，对应 Harbor 约定中的 `/app/submission/SKILL.md`。评测器可能把实际 Skill 安装到 `/app/submission` 或 `/skills/weekly-skill`，再在组织方固定案例上运行。流水线会按这个顺序查找 Skill 根目录。不要在包里放入正式案例答案。

工作目录用 `/app/work`，不要修改 `/input` 下的原始文件。PDF 解析必须读取实际 PDF，不要假设已有预抽取答案层。

| 路径 | 用途 |
|------|------|
| `/input/case.json`、`/input/task.md` | 案例任务与输入说明。先读这两份，再按其给出的路径找 PDF。 |
| `/app/submission/` 或 `/skills/weekly-skill/` | Skill 本体、脚本与规则。优先前者。 |
| `/app/work/` | 中间文件（document.json、layout.json、structure.json）。 |
| `/app/output/` | 最终可编辑成品与 `result.json`。 |

若评测环境提供 `environment/resources.yaml`（官方资源入口），先读它再决定调用哪些预装工具。公开题面可能包括 scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool；工具不在当前环境时如实记录，不要假装已经运行。后端优先级见 `resources/backend_priority.md`。

资源限制：Skill 资源最多 50 个 UTF-8 文本文件，单文件不超过 500KB，合计不超过 2MB，禁止符号链接。运行预算大约 64 次模型请求、900 秒、每次回复（含推理）16384 tokens；尽早写出诚实的部分结果，再逐步改进。

## 标准流程

预算有限。先跑流水线拿到可编辑草稿，再只抽查需要核验的栏序、结构目录和未读出项。一开始就写入 `result.json`，随后覆盖改进。中途失败也会留下如实标成 failed/partial 的 `result.json`，只要该文件在就正常结束。

```bash
# 优先 /app/submission；若该路径不存在，改用 /skills/weekly-skill
python /app/submission/scripts/run_pipeline.py \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

也可分步执行：

1. `scripts/prepare_workspace.py`：把 `/input` 中已有文件复制到 `/app/work`，记录 `case_id`、`output_contract` 和任务问题。不修改 `/input`，不编造缺失文件。
2. `scripts/extract_document.py`：用当前环境可用的后端抽取带框文字。优先 pymupdf / pdfplumber、其次 poppler `pdftotext -bbox-layout`、再次 pypdf，最后使用本包标准库解析器。加密件、空文本层、扫描件、图像区会记入警告。若环境有 pdfplumber，会额外尝试表格单元格抽取，失败不影响正文抽取。
3. 流水线随后调用 `layout.py`：剥离重复页眉页脚，检测栏缝，按“先左栏后右栏、通栏带单独成带”输出阅读顺序，并识别章节。规则见 `resources/layout_rules.md`。这一步不把正文改标成公式，以免打乱栏序。
4. 流水线随后调用 `scripts/catalog_structure.py`：把标题、作者与单位、摘要、章节层级、图表题注、表格行列、公式编号、参考文献、页眉页脚和脚注写成可核验目录（`structure.md` / `structure.json`）。缺项标为 missing，不补造。目录失败不得覆盖已写好的阅读顺序。
5. `scripts/write_result.py`：把草稿与官方 `output_contract` 合并为 `/app/output/result.json`。`run_pipeline.py` 已调用；若你手工改了草稿，请再运行一次。

对照原 PDF 修订 `reading_order.md` 与 `structure.md` 后，如有必要再更新 `result.json`。修订时不得删除锚点，不得把未读出部分改写成猜测正文。

## 定稿核对清单（必须实际执行）

跑完流水线后，按下面逐项核对，不要只读一遍说明：

1. 打开 `coverage.json`：标题、作者、单位、摘要、章节、题注、表格、公式、参考文献、页眉页脚、脚注，哪项是 `missing` 就保持 missing，并在需要时于 `limits` 说明“已检测到但未恢复”的表格，不要为凑目录补写。
2. 抽查一处双栏页：左栏段应出现在右栏段之前；通栏题注/公式不得被拆进某一栏。
3. 抽查一张表：`tables.json` 的行列是否与原文单元格一致；对不上就标注，不合并错格。
4. 抽查一条带编号的公式：编号与符号是否与原文一致，不要改写成解释性文字，也不要把 “n = 12” 这类叙述句当成公式。
5. 每个保留下来的段落/表格仍能在 `blocks.json` 或结构目录中指回 page 与 bbox。
6. 需要改稿时只改可编辑输出，然后重新运行 `write_result.py` 或整条流水线。

## 交付物

写入 `/app/output/`：

| 文件 | 作用 |
|------|------|
| `reading_order.md` | 可继续编辑的阅读顺序正文、章节列表、已剥离页眉页脚和未读出说明 |
| `sections.json` | 章节标题、层级、起止页与块引用 |
| `blocks.json` / `paragraphs.json` | 每个块/段的文本、栏号、bbox 与 page |
| `headers_footers.json` | 从正文剥离的页眉页脚，保留原文和位置 |
| `unreadable.json` | 未能解码的区域及原因，不填造内容 |
| `structure.md` / `structure.json` | 题录、摘要、题注、表格、公式、参考文献、脚注与覆盖检查 |
| `metadata.json` | 标题、作者、单位、摘要 |
| `tables.json` / `formulas.json` / `captions.json` / `footnotes.json` / `references.json` | 结构元素及页码/bbox |
| `coverage.json` | 上述结构项是否 recovered，缺项如实列出 |
| `qa.json` | 若 task/case 中有问题，给出带证据的摘录或“证据不足” |
| `result.json` | 评测主结果，见下节 |

不要用空文件假装已经渲染了预览图。若你确实渲染了 PDF/PNG 预览，把真实文件放到 `/app/output` 并在 `outputs` 中登记。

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
  "limits": "",
  "document_structure": {}
}
```

`document_structure` 只汇总已恢复的题录与覆盖计数，不是另写一篇正文。`status` 必须反映真实完成度：材料缺失、无法判断、运行失败要分开写清。论文本身没有公式或表格时，不要只因为结构目录缺项就把一次成功的正文解析标成失败。部分结果必须说明界限。检测到题注却恢复不出表格单元格时，在 `limits`/`uncertainty` 中说明，不编造单元格。

## 阅读与解析原则

- **提得全**：正文、题注、脚注应进入输出；页眉页脚单独列出，不混进正文。
- **排得对**：双栏/多栏按左栏再右栏输出，不要按视觉行左右拼接。结构目录不得回写或打乱阅读顺序。
- **拆得清**：保留论文自己的章节标题与编号；把题注、表格行列、带编号公式和参考文献做成可继续处理的目录。切不到标题时不要改填通用模板。
- **核得回**：每段都有 page、block_id、bbox。读不出就标注原因，不要猜。
- 实际输入文件和原论文是事实依据；不要根据错误的领域标签补造数据。
- 图表或公式按结构元素识别（位置、题注、单元格、编号、未读出），不要求理解其科学含义，也不要编造其中的数值。

## 异常处理

| 情况 | 处理 |
|------|------|
| 材料缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能读的部分仍输出。尽早写 `result.json`。 |
| `case.json` 缺失或不是合法 JSON | 不中断到无结果；`case_id` 留空，写出诚实的 `result.json` 后正常结束。 |
| 扫描件、文本层极薄 | 尝试可用的 OCR；否则按页标记无法阅读，不编造正文。 |
| 加密或权限受限 PDF | 不要猜测口令。记录限制，能提取的范围如实写出。 |
| 无 ToUnicode 的 CID 字体 | 将这些 span 标为 unreadable，不要把 CID 号当成 Unicode。 |
| 双栏仍无把握 | 保留警告，对照页面复核后再定稿。 |
| 超长论文 | 先保存已完成页的阅读顺序和 `result.json`，再增量补全。 |
| 任务问题在文中找不到证据 | 回答标为证据不足，禁止补造。 |
| 超时、请求次数不够或脚本中途异常 | 保留已有输出和当前 `result.json`，在 `limits` 写明未完成部分；只要 `result.json` 已写出就正常结束。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整说明见 `examples/README.md`。

```bash
python /app/submission/scripts/selfcheck_example.py
# 或：python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。

## 维护与依赖

- 语言：Python 3 标准库，外加运行时若已安装的 PDF 工具/库。详见 `resources/backend_priority.md`。
- 不依赖作者个人文件或未声明的网络服务。不要为了“补全”而编造正文、页码或实验结果。
- 资源都是 UTF-8 文本。不要向本 Skill 目录添加点文件、`.xml`、符号链接、字节码或二进制文件。
