---
name: intro-related-work-grounded
description: >
  依据当前材料起草可进入论文的引言与相关工作，并让每条论断回到来源。
  按问题或方法路线分组比较已有工作，从已引局限推导研究空白，
  把贡献与本文方法、图表和结果对齐；不补写未出现的文献或实验结果。
  在需要写引言、整理相关工作、补引用、核对贡献或推导研究空白时使用。
  纯科学问答、不涉及引言或相关工作起草时不要调用。
---

# 引言与相关工作写作（忠实来源 + 论断绑定 + 可核验底稿）

本 Skill 只做一件事：在**不离开当前案例材料**的前提下，起草可继续编辑的引言与相关工作，并留下来源映射、空白推导和贡献对照，便于复核。

对应四个容易被基础 Agent 做砸的问题：

- **立得住**：研究背景指向材料中的真实脉络和具体未解决问题，而不是“近年来受到广泛关注”式空转铺垫。
- **分得清**：相关工作按问题、方法或评价方式分组比较，转述结论、适用条件和局限，而不是按年份拼接摘要。
- **说得实**：研究空白由已引文献的缺口推出，并说明本文材料如何对应；没有证据就标为材料不足或作者判断。
- **对得上**：贡献条目与本文方法、图表和结果一一对应，引用元数据经得起逐条核对。

不要开发完整的论文写作系统。不要编造材料之外的论文、数据或结果。不要提交预制答案或冒充正式案例结果。不要编造评测分数或软件运行状态。

## 适用与不适用

适用：已有本文材料与/或已有工作、书目、笔记，需要起草或核对应引言、相关工作、研究空白和贡献，并保留来源与修改记录。

不适用：在没有稿件或来源时从零“补全”一篇综述、编造文献列表、撰写方法与实验章节全文，或把本 Skill 当作独立的参考文献管理工具。

## 运行环境与路径

这是一道 Skill 写作题。参赛提交物是本 Skill 及其文本资源，对应 Harbor 约定中的 `/app/submission/SKILL.md`。评测时评测器把实际 Skill 安装到 `/skills/weekly-skill`，再在组织方固定案例上运行官方 DeepSeek Harness。不要在包里放入正式案例答案。

工作目录用 `/app/work`，不要修改 `/input` 下的原始文件。

| 路径 | 用途 |
|------|------|
| `/input/case.json`、`/input/task.md` | 案例任务与输入说明。先读这两份，再按其给出的路径找本文材料、已有工作和书目。 |
| `/skills/weekly-skill/` | Skill 本体、脚本与规则。 |
| `/app/work/` | 中间文件（输入副本、抽取文本、来源卡片、草稿结果）。 |
| `/app/output/` | 最终可编辑成品与 `result.json`。 |

案例中的实际文件和原论文是事实依据。遇到领域标签与文件内容不符时，以文件内容为准，不补造数据。PDF 若存在，直接解析原 PDF，不要假设已有预抽取答案层。

若评测环境提供 `environment/resources.yaml`（官方资源入口，捆绑文件相对该目录，预装路径描述固定镜像），先读它再决定调用哪些预装工具。公开题面声明的可用工具可能包括 scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool、latex-compiler、office-renderer、browser-automation、font-discovery；工具不在当前环境时如实记录，不要假装已经运行。流水线会记录它找到的 `resources.yaml` 路径；本包不伪造其内容。

资源限制：Skill 资源最多 50 个 UTF-8 文本文件，单文件不超过 500KB，合计不超过 2MB，禁止符号链接，不要包含 `__pycache__`、点文件或 `.xml`。运行预算大约 64 次模型请求、900 秒、每次回复（含推理）16384 tokens；尽早写出诚实的部分结果，再逐步改进。

若 `case.json` 含 `output_contract`（或 `expected_outputs` / `required_outputs` / `outputContract`），`/app/output/result.json` 必须保留其中全部字段，并补上 `case_id`。再写入本 Skill 的扩展字段。不要丢弃官方字段。公开题面可能不含该字段；以运行时的 `/input/case.json` 为准，不要事先编造一份官方契约。找不到 `case_id` 就留空并说明，不要编造。

## 必须遵循的评测路径

官方 DeepSeek Harness 应按下面的顺序调用脚本。脚本负责抽取、分组、绑定和写出契约；你负责对照原文核验转述、空白和贡献措辞。尽早把已有产物写到 `/app/output`。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

也可分步执行：

1. `scripts/prepare_workspace.py`：把 `/input` 中已有文件复制到 `/app/work/input_copy`，记录 `case_id`、`output_contract`、语言和引用格式约束。不修改 `/input`，不编造缺失文件。
2. `scripts/extract_sources.py`：从 PDF / DOCX / Markdown / 文本 / `.bib` 抽取正文和书目。没有文本层时记录限制；不要补造正文。若环境提供 `pdftotext` 或平台 PDF 工具，可使用；失败则标明无法阅读。
3. `scripts/draft_intro.py`：建立来源清单，按路线分组，绑定论断与引用，从已引局限推导空白，对齐贡献，写出可编辑稿件和日志。
4. 对照原文修订 `/app/output/manuscript.md`、`claim_citation_map.json` 等，删除无依据论断，补上脚本漏掉但材料中确有的出处。遵守 `rules/` 下的三份规则。
5. `scripts/write_result.py`：把草稿与官方 `output_contract` 合并为 `/app/output/result.json`。`run_pipeline.py` 已调用；若你手工改了草稿，请再运行一次：

```bash
python /skills/weekly-skill/scripts/write_result.py \
  --case /input/case.json \
  --draft /app/work/draft_result.json \
  --out /app/output/result.json
```

修订时不得删除来源锚点，不得把 `[材料不足]` / `[待核]` / `[作者判断]` 改写成无依据的事实，不得新增输入中未出现的文献。

## 交付物

写入 `/app/output/`：

| 文件 | 作用 |
|------|------|
| `manuscript.md` | 可继续编辑的引言与相关工作主稿（四段结构） |
| `claim_citation_map.json` | 论断与引用、来源片段、置信度 |
| `related_work_groups.json` | 分组依据、组内转述与比较维度 |
| `gap_derivation.json` | 由已引局限或冲突推出的空白，及与本文的对应 |
| `contribution_alignment.json` | 贡献条目与方法/图表/结果证据 |
| `source_log.md` | 来源字段与出处，缺字段如实留空 |
| `change_log.md` | 处理步骤与修改记录 |
| `review_flags.md` | 材料缺口、冲突、推断绑定和人工确认项 |
| `result.json` | 评测主结果，见下节 |

若案例要求 Office / 幻灯 / 图示，写出可编辑文件的同时提供真实渲染的 PDF 或 PNG 预览，登记在 `outputs` 中。不要用空文件假装已渲染。做不到时在 `limits` 中说明。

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

## 写作原则

- 阅读 `rules/fidelity.md`、`rules/citation-binding.md`、`rules/grouping-and-gaps.md`。
- 结构按照 `resources/section_guide.md`；定稿前走完 `resources/checklist.md`。
- 实际输入文件和原论文是事实依据；不要根据错误的领域标签补造数据。
- 引用元数据只使用输入中的作者、年份、来源字段；缺了就留空并记录。
- 语言和引用格式遵循案例约束；无法确定时按材料主导语言起草，并在 `limits` 中说明格式未确认。

## 异常处理

| 情况 | 处理 |
|------|------|
| 材料缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能用的部分仍输出。尽早写 `result.json`。 |
| 文献库为空 | 不编造相关工作和空白；稿件中明确标注，`status` 不得写成 success。 |
| 没有本文材料 | 可以整理已有工作，但贡献保持 `[材料不足]`，不编造方法或实验结果。 |
| 引用查不到原文 | 保留输入中的元数据，标记无法核对转述，不补 DOI 或摘要。 |
| 目标期刊格式未知 | 使用案例已给格式或纯文本著者-出版年，并在 `limits` 说明。 |
| 来源结论相互冲突 | 并列双方论断与出处，不擅自取舍。 |
| 空白缺乏依据 | 不写该空白；或仅列出已引局限，并标 `[材料不足]`。 |
| 语言切换 | 按案例要求起草；翻译不得改变原结论强度，关键术语保留原文。 |
| PDF 无文本层或抽取失败 | 记录限制；若平台提供 OCR 工具可尝试，失败则不编造正文。 |
| 超时或请求次数不够 | 保留已有稿件和当前 `result.json`，在 `limits` 写明未完成部分。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整说明见 `examples/README.md`。

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。

## 维护与依赖

- 语言：Python 3 标准库。PDF 文本层优先使用已安装的 `pdftotext` / `pdfinfo`（poppler）。DOCX 用标准库读取 `word/document.xml`，不在 Skill 包内放入 `.xml` 文件。
- 不依赖作者个人文件或未声明的网络服务。不要为了“补全”引用而去检索或编造文献。
- 资源都是 UTF-8 文本。不要向本 Skill 目录添加点文件、`.xml`、符号链接、字节码或二进制文件。
