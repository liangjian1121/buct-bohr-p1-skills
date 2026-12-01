---
name: literature-translation
description: >
  把科研文献译成可核验的双语对照稿。强制执行术语表，按语义单元分段续译，
  保留标题、公式、引用和图表编号，并核对数字、单位、否定与限定关系。
  译不准的片段必须明确标注，不得含混改写或编造术语、数据或文献。
  在需要论文翻译、术语统一、长文分段翻译、双语对照或译文核验时使用。
---

# 文献翻译

本 Skill 只做一件事：把当前案例中的真实文献译成**术语稳、段落全、关系准、可核验**的双语对照结果。不要只给大意，也不要打乱原文章节和段序。

安装位置优先 `/app/submission`，若该目录不存在再使用 `/skills/weekly-skill`。评测时读取 `/input/case.json` 与 `/input/task.md`，在 `/app/work` 加工，最终结果写到 `/app/output`（必须包含 `result.json`）。一开始就写入符合约定的 `result.json`，中途失败也会再写一份如实标成 `partial` 或 `failed` 的结果；只要该文件已写出，流水线以退出码 0 结束。不要提交预制答案，不要编造正式案例或分数。

## 何时调用

用户或案例要求翻译论文、统一术语、做长文分段翻译、输出双语对照或核验译文时，应加载本 Skill 并走下面的流程。脚本负责切分、保护不可改写片段、抽取术语候选、写出对齐骨架和核验清单；你负责填写术语译名、逐段翻译，并对照原文修正关系与数字。

## 标准流程

预算有限（平台约 64 次请求、900 秒）。先跑流水线拿到可编辑骨架，再按单元翻译。一开始就写入 `result.json`，随后覆盖改进。

```bash
ROOT=/app/submission
if [ ! -f "$ROOT/scripts/run_pipeline.py" ]; then
  ROOT=/skills/weekly-skill
fi
python "$ROOT/scripts/run_pipeline.py" \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

也可分步执行：

1. `scripts/prepare_workspace.py`：把 `/input` 中已有文件复制到 `/app/work`，记录 `case_id`、`output_contract` 和翻译方向。不修改 `/input`，不编造缺失文件。
2. `scripts/extract_document.py`：从 PDF / DOCX / 文本抽取正文。扫描件、加密件、双栏、超长文会记入警告。没有文本层时，若环境提供 `pdftoppm` 与 `tesseract`（或平台 OCR 工具），可对前若干页尝试 OCR；失败则标明无法阅读，不得补造正文。
3. `scripts/segment_units.py`：按语义边界切成稳定单元（`U001`…），区分标题、标题层级、摘要、正文、图注/表注和公式，并合并跨页未结束的句子。
4. `scripts/protect_spans.py`：为文献引用、公式、图表/公式编号、数字和单位加上 `%%KEEP:kind:id%%` 保护标记。
5. `scripts/extract_terms.py`：抽取重复术语和缩写定义，合并案例自带术语表。译名未给定时保持为空，不要用猜测填满。
6. `scripts/draft_alignment.py`：写出 `alignment.json`、`bilingual.md` 和 `unit_briefs.md`。每个单元带上原文定位（文件、页码、段落、字符范围）、需保留的数字/单位/编号，以及否定、限定、约数、因果与让步线索。公式单元默认复制原文。
7. 审阅 `glossary.json`，为标题/摘要/图注/结论中会重复出现的术语填写并锁定译名。
8. 按 `unit_briefs.md` 的单元顺序翻译。翻译时携带已锁定术语和相邻上下文，但不得把邻段内容并进本段。保护标记必须保留或在去保护后把原文片段放回。否定、限定和约数不得改成更肯定的表述。译不准处按 `resources/untranslated_markup.md` 标注，并可在该单元填写 `rationale` 说明译法依据。
9. 将译文写入 JSON 后运行 `scripts/apply_translations.py --translations <file>`，然后必须运行 `scripts/enforce_glossary.py`：该脚本会把锁定译名真正写回译文（并原样恢复被改写的公式），而不是只把术语表留在提示里。
10. 再运行 `scripts/restore_fidelity.py`：若译文漏掉了仍能唯一对应的单位或文献编号，脚本会按原文形式补回；公式恢复为原文符号；单独缺失的数字只报告、不猜测插入。
11. 再运行 `scripts/verify_translation.py`。按 `verification.md` 修正漏段、漏数字、漏单位、漏引用/公式编号、术语未锁定、否定/约数丢失，以及标题/摘要/图注/结论中的译名不一致。核验同时覆盖英译中和中译英的语气线索。不要在核验仍报 error 时把 status 写成 success。
12. 若改过对齐或结果草稿，再运行 `scripts/write_result.py`，保证 `result.json` 仍包含官方 `output_contract` 字段，且 `case_id` 只从运行时案例复制。`sources` 应能从单元定位回到原文。

## 定稿核对清单（必须实际执行）

1. `glossary.json` 中会在标题、摘要、正文、图注或结论里重复出现的术语已经填写 `target` 且 `locked=true`。
2. 跑过 `enforce_glossary.py`，再跑 `verify_translation.py`。查看 `glossary_enforcement.json` 的 unresolved 与 `verification.md`。
3. `alignment.json` 单元与原文段一一对应：不漏段、不重复、不错位；公式单元是原文复制。
4. 数字、单位、公式、文献编号、否定、限定、约数以及因果/让步关系与原文一致；译不准处已用规定标记，而不是含混译出。
5. 双语对照里每一段都能指回原文单元号、页码、段落，并尽量带上字符范围或摘录；需要时写明译法依据。

详细口径见 `resources/translation_rules.md` 与 `resources/term_policy.md`。

## 交付物

写入 `/app/output/`：

| 文件 | 作用 |
|------|------|
| `bilingual.md` | 可继续编辑的段级双语对照，含定位、需保留项和语气线索 |
| `alignment.json` | 单元级对应（段号、页码、原文定位、原文、译文、保护片段） |
| `unit_briefs.md` | 逐单元翻译提纲：相邻上下文、锁定术语、需保留的数字/编号和语气线索 |
| `glossary.json` | 术语表；锁定条目须在全文执行 |
| `verification.json` / `verification.md` | 数字、单位、引用、图表编号、术语（含标题/摘要/图注/结论口径）以及否定/约数/关系线索的核验清单 |
| `glossary_enforcement.json` | 锁定译名被实际回填的记录，以及仍待人工处理的条目 |
| `fidelity_restore.json` | 机械补回单位/文献编号/公式的记录，以及未自动处理的缺失数字 |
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

`status` 必须反映真实完成度：材料缺失、无法判断、运行失败要分开写清。部分结果必须说明界限。仅完成切分、尚未翻译时，应为 `partial`。

## 翻译原则

- **术语稳**：同一术语在标题、摘要、正文、图注和结论中使用同一译名。术语表要回填，而不是只写在提示里。化学式和已锁定的代号可保持原文。
- **段落全**：每个源单元都要有译文或明确的未译标注。不漏段、不重复、不改号、不错位。
- **关系准**：指代、否定、限定、约数、因果与让步必须与原文一致。数字、单位、公式和文献编号必须能在译文中找到。
- **可核验**：每段译文通过 `unit_id`、页码、段落和原文摘录指回原文。不确定处显式标注。
- 实际输入文件和原论文是事实依据；不要根据错误的领域标签补造数据或“标准译名”。
- 图表或公式如果没能解析，记下“图/公式存在但未读出”，不要编造其中的符号或数值。

## 异常处理

| 情况 | 处理 |
|------|------|
| 材料缺失、损坏、无法解析 | `status=failed` 或 `partial`，说明缺什么；能读的部分仍输出单元。尽早写 `result.json`。 |
| 扫描件、文本层极薄 | 尝试可用的 OCR；否则按页/单元标记 `[[UNTRANSLATED: ...]]`，不编造正文。 |
| 加密或权限受限 PDF | 不要猜测口令。记录限制，能提取的范围如实写出。 |
| 双栏错序 | 保留警告，对照页面核对单元顺序后再翻译。 |
| 超长论文 | 先保存已完成单元与术语表草稿，再增量续译，不要在无骨架时耗尽预算。 |
| 公式或表格为图片 | 标注未能读出，不臆造符号。编号若能从上下文识别则保留。 |
| 参考文献无法解析 | 能复制的编号予以保留；无法解析的条目单独标明。 |
| 原文残缺或语言混杂 | 能确定的部分照常翻译，其余标为不确定或未译。 |
| 术语冲突或否定作用域不清 | 写入 `manual_review`，使用 `[[CONFLICT: ...]]` 或 `[[UNCERTAIN: ...]]`，不要擅自取舍。 |
| 超时或请求次数不够 | 保留已有译文和当前 `result.json`，在 `limits` 写明未完成单元。 |

## 最小调用示例（示例数据，不是正式案例）

包内 `examples/` 只说明接口，**不得当作正式测试案例或提交答案**。完整说明见 `examples/README.md`。

```bash
ROOT=/app/submission
if [ ! -f "$ROOT/scripts/selfcheck_example.py" ]; then
  ROOT=/skills/weekly-skill
fi
python "$ROOT/scripts/selfcheck_example.py"
```

本地自检通过只说明示例数据符合设计，不是正式成绩。

## 维护与依赖

- 语言：Python 3 标准库。PDF 文本层优先使用已安装的 `pdftotext` / `pdfinfo`（poppler）。DOCX 在可用时使用 `python-docx`。OCR 仅在 `pdftoppm` 与 `tesseract` 或平台 OCR 工具存在时启用。
- 不依赖作者个人文件或未声明的网络服务。不要为了“补全”字段而去编造 DOI、页码、实验结果或译名。
- 资源都是 UTF-8 文本。不要向本 Skill 目录添加点文件、`.xml`、符号链接、字节码或二进制文件。
