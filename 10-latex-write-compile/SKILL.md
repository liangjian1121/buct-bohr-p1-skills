---
name: latex-compile-diagnose-source
description: >
  LaTeX 写作与编译：在指定模板与 TeX 发行版下编译或诚实记录无法编译，
  把全部错误定位到文件、行号与根因，核对公式、表格、交叉引用、参考文献和
  模板必填项，并交付可编辑源码与可复现的编译记录。
  在需要编译或修复 LaTeX 工程、定位编译错误、检查公式表格引用版式、
  迁入模板，或写出可重复构建记录时使用。
  不涉及与源码无关的纯理论问答、或不需要处理 .tex/.bib/模板时不要调用。
---

# LaTeX 写作与编译（编译诊断 + 源码核对 + 可复现交付）

本 Skill 只做一件事：**把一份 LaTeX 工程变成可复核的可编辑源码，并把编译与一致性检查做成可重复的记录**。

对应四个容易被基础 Agent 做砸的问题：

- **编译得通**：在指定模板与当前 TeX 发行版下按应有轮次编译；报错要定位到文件、行号和根因，而不是停在第一条。
- **改得对**：公式符号与编号、表格数值与列宽、交叉引用与参考文献、版式与模板必填项，既符合原文意图，也符合模板要求。
- **交得可用**：交付结构清楚、可继续编辑和维护的源码，而不是把 PDF、截图或一段无法编译的片段当作结果。
- **复现得了**：记录模板版本、宏包与字体、编译命令和轮次，使他人能在相同环境得到同一份产物。

不要开发完整的排版系统。不要编造材料之外的数据、文献或模板条款。不要提交预制答案或冒充正式案例结果。不要在没有引擎时假装编译已经成功。

## 适用与不适用

适用：已有 `.tex` / `.bib` / 模板，或任务要求生成、修改并编译 LaTeX 源码；需要定位编译错误、核对公式表格引用、适配模板必填项，或写出可重复构建说明。

不适用：与 LaTeX 源码无关的纯理论问答、引言或方法章节的纯文本写作（且任务不要求排版）、或不处理源码的独立文献整理。

## 运行环境与路径

这是一道 Skill 写作题。参赛提交物是本 Skill 及其文本资源，对应 Harbor 约定中的 `/app/submission/SKILL.md`。评测时评测器把实际 Skill 安装到 `/skills/weekly-skill`，再在组织方固定案例上运行官方 DeepSeek Harness。不要在包里放入正式案例答案。

工作目录用 `/app/work`，不要修改 `/input` 下的原始文件。

| 路径 | 用途 |
|------|------|
| `/input/case.json`、`/input/task.md` | 案例任务与输入说明。先读这两份，再按其给出的路径找 `.tex`、`.bib`、模板和其他材料。 |
| `/skills/weekly-skill/` | Skill 本体、脚本与规则。 |
| `/app/work/` | 中间文件（材料副本、清单、诊断、可编辑改稿）。 |
| `/app/output/` | 最终可编辑源码、报告与 `result.json`。 |

案例中的实际文件和原论文是事实依据。遇到领域标签与文件内容不符时，以文件内容为准，不补造数据。PDF 若存在，直接解析原 PDF，不要假设已有预抽取答案层。

若评测环境提供 `environment/resources.yaml`（官方资源入口，捆绑文件相对该目录，预装路径描述固定镜像），先读它再决定调用哪些预装工具。公开题面声明的可用工具可能包括 scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool、**latex-compiler**、office-renderer、browser-automation、font-discovery；工具不在当前环境时如实记录，不要假装已经运行。流水线会在 `/environment/resources.yaml`、`/app/environment/resources.yaml` 和 `environment/resources.yaml` 查找该文件，并探测 `pdflatex`/`xelatex`/`lualatex`/`latexmk`/`bibtex`/`biber`/`kpsewhich`；本包不伪造其内容，也不假设开发机上的 TeX 一定出现在评测镜像里。

资源限制：Skill 资源最多 50 个 UTF-8 文本文件，单文件不超过 500KB，合计不超过 2MB，禁止符号链接，不要包含 `__pycache__`、点文件或 `.xml`。运行预算大约 64 次模型请求、900 秒、每次回复（含推理）16384 tokens；尽早写出诚实的部分结果，再逐步改进。

若 `case.json` 含 `output_contract`（或 `expected_outputs` / `required_outputs` 等同等字段），`/app/output/result.json` 必须保留其中全部字段，并补上 `case_id`。再写入本 Skill 的扩展字段。不要丢弃官方字段。公开题面可能不含该字段；以运行时的 `/input/case.json` 为准，不要事先编造一份官方契约。找不到 `case_id` 就留空并说明，不要编造。

## 必须遵循的评测路径

官方 DeepSeek Harness 必须按下面的顺序调用脚本，**不得跳过**诊断、一致性检查和可编辑源码交付。尽早把已有产物写到 `/app/output`。

```bash
# 1. 复制输入、记录 case_id 与 output_contract、写出部分结果
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage prepare

# 2. 识别主文件/宏包/文献，抽出公式、表格、引用、标签和模板字段
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage inventory

# 3. Agent 判断（脚本做不到、也不得被跳过）
#    - 阅读 /app/work/case_summary.json、/input/task.md 以及工作区中的源码和模板
#    - 阅读 /app/output/project_inventory.json、source_map.md 和 rules/ 下的三份规则
#    - 若任务是改写或迁入模板：在 /app/work 里编辑源码，保持表格数值和已有事实不变
#    - 若引用键或标签明显是笔误，只有在作者意图确定时才改；否则留给诊断报告
#    - 不要把 PDF 或截图当作完成物

# 4. 发现引擎则按计划多轮编译；解析全部错误；只应用高置信保守修复；再编译一次
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage compile \
  --apply-fixes

# 5. Agent 复核诊断中仍未解决的项，必要时再改 /app/work 中的源码并重新 --stage compile

# 6. 核对一致性，复制可编辑源码，写出复现记录和 result.json
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage finalize \
  --write-result
```

也可一次跑完（prepare → inventory → compile（含保守修复）→ finalize）：

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage all
```

`--no-apply-fixes` 只诊断不改源码。脚本只用 Python 标准库；编译器本身由环境提供，不在 Skill 包内安装。

## 核心方法

本 Skill 的增量不在“再写一份编译脚本”，而在 **工程盘点 → 源码抽出 → 全量诊断（静态 + 日志）→ 保守修复 → 一致性核对 → 可编辑源码 + 复现记录**：

1. **盘点**。确定主文件、`\documentclass`、`\usepackage`、`\input`/`\include`、`.bib`、本地 `.cls/.sty`、图形，以及任务指定的引擎或模板。
2. **抽出**。从源码收集公式（含编号与标签）、表格（列格式、单元格数值）、`\cite`、`\label`、`\ref`/`\eqref` 和模板字段，并记录文件与行号。
3. **诊断**。即使没有引擎，也做环境匹配、文献键、标签和缺失文件检查。若有引擎，则以 `-file-line-error` 多轮编译，解析日志中的**全部**错误和关键警告，给出根因类别。
4. **保守修复**。只自动补“源码已使用但未加载”的少数常用宏包（如 `amsmath`、`booktabs`）。不自动改键、不改表格数字、不伪造模板。
5. **核对与交付**。检查必填项、引用、列宽，把改后的源码复制到 `/app/output/source/`，并写下真实的命令、轮次和版本。

规则细节见 `rules/compile-and-errors.md`、`rules/fidelity.md`、`rules/reproducibility.md`。查错对照见 `resources/error_catalog.md`。交付前清单见 `resources/checklist.md`。

## 必须完成的动作

在案例 `task.md` 要求的范围内完成下列动作；若某项因材料缺失或环境限制做不到，在结果里单独说明，不要假装完成。不要因为公开题面列举了六个方向，就对案例没有要求的部分编造产物。

1. **读约束**：模板、引擎、受众、必填项、不得改动的数值或段落。
2. **锁定材料**：把 `/input` 中的源码和模板复制到 `/app/work`，不改原始输入。
3. **编译得通**：能编译就按计划轮次编译；把全部错误定位到文件/行号/根因。
4. **改得对**：核对公式、表格、交叉引用、文献和必填项；自动修改必须可追溯。
5. **交得可用**：输出完整可编辑源码，而不是只给建议或只交 PDF。
6. **复现得了**：记录模板、宏包、字体、命令和轮次；环境缺引擎时写明限制。

## 输出与自查

输出至少包括：

| 文件 | 说明 |
|------|------|
| `/app/output/source/` | 可继续编辑的源码目录（主交付物）。 |
| `/app/output/project_inventory.json` | 主文件、宏包、文献和引擎建议。 |
| `/app/output/source_map.md` | 公式、表格、引用、标签和字段到来源位置的映射。 |
| `/app/output/compile_report.md` | 编译命令、轮次、全部错误的根因说明。 |
| `/app/output/diagnostics.json` | 结构化问题清单（不止第一条）。 |
| `/app/output/consistency_report.md` | 引用、标签、表格列宽与必填项核对。 |
| `/app/output/reproducibility.md` | 模板、宏包、字体、命令与轮次。 |
| `/app/output/changelog.md` | 实际改动。 |
| `/app/output/gaps_and_questions.md` | 缺口与需人工确认项。 |
| `/app/output/review_flags.md` | 运行边界和确认项。 |
| `/app/output/preview.pdf` | 仅当本轮确实编译出 PDF 时才出现，只作预览。 |
| `/app/output/result.json` | 见下方字段。用 `write_result.py` 合并官方契约。 |

自查清单（写入 `result.json` 的 `self_check`，有一项失败就不要写 `success`）：

- [ ] 交付了可编辑源码，而不是只给 PDF/截图/片段
- [ ] 诊断覆盖收集到的全部错误，且尽量有文件、行号和根因
- [ ] 公式、表格数值、交叉引用和文献键已核对，未解决项已标明
- [ ] 模板必填项已覆盖或列为缺口
- [ ] 复现记录只包含真实探测到的版本和真实执行（或明确未执行）的命令
- [ ] 没有在缺少编译器时编造编译成功
- [ ] `result.json` 含 `case_id`（若输入提供）及 `output_contract` 要求的全部字段，并含诚实的 `status`、`sources`、`uncertainty`、`change_records`

## result.json

先复制 `output_contract` 中的官方字段，再保证至少包含：

```json
{
  "case_id": "从 case.json 读取，不得编造",
  "status": "success | partial | failed",
  "outputs": {
    "editable_source_dir": "source/",
    "main_tex": "source/....tex",
    "compile_report": "compile_report.md",
    "diagnostics": "diagnostics.json",
    "consistency_report": "consistency_report.md",
    "reproducibility": "reproducibility.md",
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

`status` 只能反映真实完成度。材料缺失、无法判断、运行失败、编译器不可用要分开展示。部分结果也必须标明界限。出现未修复的编译错误、只交付 PDF、或在没有引擎时声称成功时，不得写 `success`。

## 异常处理

| 情况 | 处理 |
|------|------|
| 材料缺失、没有主 `.tex` | `status=failed` 或 `partial`，说明缺什么；能盘点的部分仍输出。流水线会尽早写 `result.json`。 |
| 环境没有 TeX 引擎 | 静态诊断 + 可编辑源码 + 建议命令；`status=partial`，不编造 PDF。 |
| 缺宏包、缺字体、缺模板类、权限不足 | 分类记录根因；能做的保守修复就做，不能安装的依赖不要假装已装。 |
| 报错级联 | 列出全部错误；把 emergency stop 追溯到更早根因。 |
| 引用/标签冲突或笔误 | 列出候选，不自动改名。 |
| 编码混乱 | 尝试 utf-8 / gb18030 / utf-16；仍有乱码则标注。 |
| 超长日志或超大工程 | 仍解析全部错误条目，报告中可对重复警告截断并说明总数。 |
| 超时或请求次数不够 | 先保存当前源码、诊断、复现草稿和 `result.json`。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整流程与失败路径见 `examples/README.md` 和 `examples/failure_modes.md`。

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。
