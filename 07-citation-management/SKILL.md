---
name: citation-claim-sync
description: >
  整理学术稿件中的参考文献与引用：把引用挂到需要来源支撑的论断句上，
  核验条目真实、论断与文献是否匹配；并在插入、删除、调序后同步正文编号与文末文献表。
  以稳定文献键（citekey）为真源，编号可反复重排，方便人工继续改稿。
  在需要插入或校正引用、重排编号、文献去重、格式转换、来源核验，或改稿后需要重新同步编号时使用。
---

# 参考文献与引用管理（对得上 + 编号同步）

本 Skill 只做一件事的两个硬条件：**引用必须对得上论断**，**编号必须与文献表同步**，并且成品要方便人工继续改论文。

不要开发完整文献管理系统。不要改写与引用无关的正文。不要编造文献条目或 DOI，不要添加材料以外的事实。不要提交预制答案或冒充正式案例结果。不要编造评测分数或软件运行状态。

## 适用与不适用

适用：已有稿件和文献库，需要插入或校正引用、去重、按目标规范排文献表、核验来源，或人工改稿后重新同步编号。

不适用：从零撰写论文、理解图表的科学含义、或在没有稿件/文献库时凭空生成参考文献。

## 运行环境与路径

这是一道 Skill 写作题。参赛提交物是本 Skill 及其文本资源，对应 Harbor 约定中的 `/app/submission/SKILL.md`。评测时评测器把实际 Skill 安装到 `/skills/weekly-skill`，再在组织方固定案例上运行官方 DeepSeek Harness。不要在包里放入正式案例答案。

工作目录用 `/app/work`，不要修改 `/input` 下的原始文件。

| 路径 | 用途 |
|------|------|
| `/input/case.json`、`/input/task.md` | 案例任务与输入说明。先读这两份，再按其给出的路径找稿件和文献库。 |
| `/skills/weekly-skill/` | Skill 本体、脚本与规则。 |
| `/app/work/` | 中间文件（解析结果、去重报告、带 citekey 的工作稿）。 |
| `/app/output/` | 最终可编辑成品与 `result.json`。 |

案例中的实际文件和原论文是事实依据。遇到领域标签与文件内容不符时，以文件内容为准，不补造数据。PDF 若存在，直接解析原 PDF，不要假设已有预抽取答案层。

若评测环境提供 `environment/resources.yaml`（官方资源入口，捆绑文件相对该目录，预装路径描述固定镜像），先读它再决定调用哪些预装工具。公开题面声明的可用工具可能包括 scientific-python、pdf-text-tool、pdf-render-tool、ocr-tool、latex-compiler、office-renderer、browser-automation、font-discovery；工具不在当前环境时如实记录，不要假装已经运行。流水线会在常见路径查找该文件；本包不伪造其内容。

资源限制：Skill 资源最多 50 个 UTF-8 文本文件，单文件不超过 500KB，合计不超过 2MB，禁止符号链接，不要包含 `__pycache__`。运行预算大约 64 次模型请求、900 秒、每次回复（含推理）16384 tokens；尽早写出诚实的部分结果，再逐步改进。

若 `case.json` 含 `output_contract`（或 `expected_outputs` / `required_outputs` 等同等字段），`/app/output/result.json` 必须保留其中全部字段，并补上 `case_id`。再写入本 Skill 的扩展字段。不要丢弃官方字段。公开题面可能不含该字段；以运行时的 `/input/case.json` 为准，不要事先编造一份官方契约。找不到 `case_id` 就留空并说明，不要编造。

## 必须遵循的评测路径

官方 DeepSeek Harness 必须按下面的顺序调用脚本，**不得跳过** `source_map`、`changelog.md`、`review_flags.md` 和 `metrics.json`。尽早把已有产物写到 `/app/output`。

```bash
# 1. 复制输入、去重、来源核验、生成论断—文献草稿与 before 指标
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage prepare \
  --network auto

# 2. Agent 判断（脚本做不到、也不得被跳过）
#    - 阅读 /app/work/source_map.draft.json 与 review_flags
#    - 只在去重后的文献库中为论断选择 citekey；匹配不上就保持不引用并标记「证据不足」
#    - 把引用写在论断句上（[@key] 或 \cite{key}），不要只堆在段末
#    - 数字引用 [1] 必须先改写成 citekey，禁止让同步脚本猜测对应关系
#    - 完成并保存 /app/work/source_map.json（注明判断依据；禁止编造 DOI/条目）
#    - 工作稿保存为 /app/work/manuscript.citekeys.md（或 .tex）

# 3. 编号同步、after 指标、证据文件、result.json
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --stage finalize \
  --manuscript /app/work/manuscript.citekeys.md \
  --network auto \
  --write-result
```

若原稿已带 citekey，仍须先跑 `prepare` 完成去重、核验与论断草稿，再由 Agent 补全 `source_map.json`，最后 `finalize`。不要只用 `sync_numbering.py` 交差。

`--style` / `--scheme` 以 `task.md` 为准（`gbt7714` / `apa`；`numeric` / `author-year` / `footnote`）。未指定时默认 GB/T 7714—2015 顺序编码制。流水线会尝试从 `task.md` 识别；不确定时在 `review_flags` 中说明后采用默认。

也可分步调用同一目录下的 `prepare_workspace.py`、`dedup_refs.py`、`verify_sources.py`、`match_claims.py`、`sync_numbering.py`、`convert_refs.py`、`office_io.py`、`write_result.py`。脚本只用 Python 标准库。

## 核心原则：citekey 是真源，编号是派生物

1. 每条文献有一个稳定 **citekey**（优先用文献库已有键；否则用 `第一作者年+题名关键词`，冲突则加后缀）。
2. 可编辑主稿使用 citekey 标记，而不是只写死数字。
3. 编号、文末顺序、交叉引用由脚本根据「正文中 citekey 首次出现顺序」（顺序编码制）或规范要求的排序（著者—出版年制）生成。
4. 人工增删引用、调整段落或合并章节后，**再跑编号同步即可**，不必手工重排。
5. 默认不改句子本身，只动引用标记和文献表，除非 `task.md` 明确要求改写。

Markdown 可编辑标记：`[@Key2019]`，一句多引用 `[@Key2019; @Li2021]`，带页码 `[@Key2019, p. 12]`。LaTeX 保留 `\cite{Key2019}`、`\citep{}`、`\citet{}` 等原有命令。

`sync_numbering.py` 只识别 `[@citekey]` 和 LaTeX `\cite{}` 族命令，**不会猜测**正文里已有 `[1]` 与文献条目的对应关系。`.md` / `.tex` 是一等格式。`.docx` 用 `office_io.py`（zip+XML，无额外依赖）抽文本，并在段落能唯一定位时尽力写回 citekey；保真有限，必须同时保留 Markdown 工作稿，不得假装 Word 成品已完整成功。若环境有 office-renderer，可为 Office 成品附 PDF/PNG 预览；没有该工具则如实记录。

## 必须完成的动作

在案例 `task.md` 要求的范围内完成下列动作；若某项因材料缺失做不到，在结果里单独说明，不要假装完成。不要因为公开题面列举了方向，就对案例没有要求的部分编造产物。

1. **挂得对**：引用放在真正需要来源的那句话上，而不是段尾或图表注附近一股脑堆上。处理一句多引、多句一引。必须先运行 `match_claims.py`（或流水线 prepare），再由 Agent 完成判断。
2. **对得上**：每条引用落到文献库中真实、可定位的记录；核验元数据与 DOI 格式；有网络时 `verify_sources.py` 可查询 Crossref，失败或无网络则标 `unverified` 并继续。判定正文论断与所引文献是否匹配；证据不足的句子单独标记。禁止编造条目或 DOI，禁止用猜测值覆盖文献库字段。
3. **编得顺**：插入、删除、调序后，正文编号、文末列表、图表注、附录与交叉引用一起更新，编号连续、样式统一。
4. **收得净**：同一文献的中英文题名、预印本与正式版、不同数据库导出要合并，并写下合并依据；同名作者的不同文献不得误合并。中英文题名仅在有相同 DOI、DOI 互指或明确翻译声明等强证据时自动合并。
5. **格式转换与字段补齐**：按 `task.md` 指定规范转换（未指定时优先 GB/T 7714—2015）。支持 BibTeX、RIS、EndNote XML、EndNote tagged、CNKI 文本与简单 nbib，输出 `.bib` / `.ris` / 格式化文本。保留 DOI、卷期页、文献类型；缺字段只标注，不编造。

## 输出与自查

输出至少包括：

| 文件 | 说明 |
|------|------|
| `/app/output/manuscript.editable.*` | 带 citekey 的可编辑主稿，供人工继续修改。 |
| `/app/output/manuscript.numbered.*` | 带当前编号（或著者—出版年标记）的预览稿。 |
| `/app/output/refs.bib` | 与正文同步、已去重的文献库。 |
| `/app/output/refs.formatted.txt` | 按目标规范排好的文末文献表。 |
| `/app/output/source_map.json` | 论断—文献映射与核验依据（Agent 完成稿，不只是脚本草稿）。 |
| `/app/output/changelog.md` | 插入、合并、重编号、删除未引条目等改动。 |
| `/app/output/review_flags.md` | 需人工确认项、材料缺口、运行异常。 |
| `/app/output/metrics.json` | 本案例运行时的前后指标（重复条目、编号缺口、未引用条目、未匹配论断、缺字段、DOI 核验）。这是增益可验证性的证据，不是官方白板或分数。 |
| `/app/output/result.json` | 见下方字段。用 `write_result.py` 合并官方契约。 |

格式化细节见 `rules/style-notes.md`，去重判据见 `rules/dedup-criteria.md`。

自查清单（写入 `result.json` 的 `self_check`，有一项失败就不要写 `success`）：

- [ ] 每个正文引用都能在文献表和 `refs.bib` 中找到，且 citekey 一致
- [ ] 文献表中没有正文未引用的条目（除非任务要求保留）
- [ ] 顺序编码制下编号从 1 连续，无跳号、无重号
- [ ] 图表注、附录、交叉引用与正文使用同一套编号
- [ ] 没有新增文献库中不存在的条目
- [ ] 证据不足或歧义项已在稿件和 `review_flags.md` 中标出
- [ ] 与引用无关的正文没有被改写
- [ ] `source_map.json`、`changelog.md`、`review_flags.md`、`metrics.json` 均已写出
- [ ] `result.json` 含 `case_id`（若输入提供）及 `output_contract` 要求的全部字段，并含诚实的 `status`、`sources`、`uncertainty`、`change_records`

## result.json

先复制 `output_contract` 中的官方字段，再保证至少包含：

```json
{
  "case_id": "从 case.json 读取，不得编造",
  "status": "success | partial | failed",
  "outputs": {
    "manuscript_editable": "manuscript.editable.md",
    "manuscript_numbered": "manuscript.numbered.md",
    "bibliography_bib": "refs.bib",
    "bibliography_formatted": "refs.formatted.txt",
    "source_map": "source_map.json",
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
  "limits": "若为 partial 或 failed，必须说明未完成项和原因",
  "metrics": {}
}
```

`status` 只能反映真实完成度。材料缺失、无法判断、运行失败要分开展示。部分结果也必须标明界限。

## 异常处理

| 情况 | 处理 |
|------|------|
| 稿件或文献库缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能解析的部分仍输出。流水线会尽早写 `result.json`。 |
| 文献字段缺失、DOI 无法核验或网络不可用 | 保留条目，标注缺失/`unverified`/`failed`，不编造 DOI，不覆盖库内字段。 |
| 去重歧义（同名作者、中英文题名缺少强证据） | 不自动合并，列入 `manual_review`。 |
| 论断在文献库中找不到对应来源 | 不插入引用，标记「证据不足」。 |
| 编号冲突或原稿引用体制混用 | 以 `task.md` 指定体制为准统一；无法判断的引用列入人工确认。 |
| 不支持的稿件格式 | 尽量抽出纯文本处理，并说明保真限制；不要假装原格式写回成功。 |
| 超时或请求次数不够 | 先保存已完成的去重、论断草稿、已处理章节和当前编号结果。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整流程与失败路径见 `examples/README.md` 和 `examples/failure_modes.md`。

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

本地自检通过只说明示例数据符合设计，不是正式成绩。

## 人工改稿后再同步

1. 只改 `manuscript.editable.*` 中的文字和 `[@citekey]`（或 LaTeX `\cite{key}`），不要手工改数字编号。
2. 若需新增文献，先把条目加进 `refs.bib`（或案例文献库），再在正文插入对应 citekey。
3. 再次运行 `sync_numbering.py` 或 `run_pipeline.py --stage finalize`，用编辑后的主稿覆盖预览稿和文献表。
4. 不要在编号预览稿上直接改数字后再人工回写，以免与 citekey 失同步。
