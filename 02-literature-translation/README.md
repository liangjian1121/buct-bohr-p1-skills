# 文献翻译 Skill

给一篇真实科研文献，输出与原文段号对齐、术语可锁定、数字和引用可核验的双语对照稿。本目录是参赛 Skill 本体，不是正式测试案例，也不包含预制答案。

## 调用

评测时 Skill 优先位于 `/app/submission`，若不存在则使用 `/skills/weekly-skill`（本地开发可直接使用本目录）。流水线一开始就写入 `/app/output/result.json`；只要该文件已写出，即使中途失败也以退出码 0 结束。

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

输入为运行时的 `/input/case.json`、`/input/task.md` 以及案例提供的论文文件。工作目录可写，不要改输入。最终在 `/app/output/result.json` 保留官方 `output_contract` 字段，并复制案例中的 `case_id`；找不到就留空，不要编造。`sources` 中的单元记录应能回到原文页码和段落。

流水线先产出对齐骨架、术语候选和带定位的 `unit_briefs.md`，不会编造科学译文。填写译文后使用：

```bash
python "$ROOT/scripts/apply_translations.py" \
  --work-dir /app/work --output-dir /app/output \
  --translations /app/work/translations.json
python "$ROOT/scripts/enforce_glossary.py" \
  --work-dir /app/work --output-dir /app/output
python "$ROOT/scripts/restore_fidelity.py" \
  --work-dir /app/work --output-dir /app/output
python "$ROOT/scripts/verify_translation.py" \
  --work-dir /app/work --output-dir /app/output
python "$ROOT/scripts/write_result.py" \
  --case /input/case.json --draft /app/work/result.draft.json \
  --out /app/output/result.json
```

也可在修改对齐后再次运行 `run_pipeline.py`：它会覆盖骨架；若需保留已填译文，应先保存 `alignment.json` 再用 `apply_translations.py` 写回。

## 目录

- `SKILL.md`：给 Agent 的用途、流程、契约和异常处理
- `scripts/`：准备输入、抽文本、切单元、保护片段、抽术语、对齐、术语回填、保真补回、核验、写结果、本地自检
- `resources/translation_rules.md`、`resources/term_policy.md`、`resources/untranslated_markup.md`、`resources/protect_patterns.json`
- `examples/`：自撰示例，仅演示接口，不是正式案例

## 本地自检

```bash
python scripts/selfcheck_example.py
```

自检覆盖示例短文、空输入、损坏的 `case.json`、中英混杂材料和缺失源文件。通过与否都不是赛事成绩。

## 依赖

Python 3 标准库。可选：poppler（`pdftotext`、`pdfinfo`、`pdftoppm`）、`python-docx`、`tesseract`。缺工具时必须在结果里说明限制，不得假装已经读出正文。

## 范围与限制

- 适合论文 PDF / 文本 / DOCX 的段级翻译、术语锁定、语气线索核验和事实保真。
- 不保证扫描件、复杂双栏、加密文档的完整还原。
- 机械切分和术语抽取可能有误，定稿前必须对照原文。脚本不会自动生成科学译文，也不会把缺失的数字猜进句子里。
