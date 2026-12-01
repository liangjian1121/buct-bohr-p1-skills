# Nanopublication 断言拆解与证据绑定 Skill

给一篇真实科研文献，把关键结论拆成可独立验证的原子断言，为每条断言绑定最小充分证据片段和原文位置，记录来源元数据，并检查断言过宽、证据不足、关系类型错误、主体混淆和来源缺失。本目录是参赛 Skill 本体，不是正式测试案例，也不包含预制答案。

## 调用

Skill 安装位置优先 `/app/submission`，其次 `/skills/weekly-skill`（本地开发则可直接使用本目录）。

```bash
python "$SKILL_ROOT/scripts/run_pipeline.py" \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

输入为运行时的 `/input/case.json`、`/input/task.md` 以及案例提供的论文文件。工作目录可写，不要改输入。最终在 `/app/output/result.json` 保留官方 `output_contract` 字段，并复制案例中的 `case_id`；找不到就留空，不要编造。

复核后如需改断言，将审定稿保存再绑定：

```bash
python "$SKILL_ROOT/scripts/split_assertions.py" \
  --work-dir /app/work \
  --overrides /app/work/assertions.overrides.json
python "$SKILL_ROOT/scripts/bind_evidence.py" --work-dir /app/work
python "$SKILL_ROOT/scripts/quality_check.py" --work-dir /app/work
python "$SKILL_ROOT/scripts/export_structures.py" \
  --work-dir /app/work --output-dir /app/output --case /input/case.json
python "$SKILL_ROOT/scripts/write_result.py" \
  --case /input/case.json --draft /app/work/result.draft.json \
  --out /app/output/result.json
```

## 目录

- `SKILL.md`：给 Agent 的用途、流程、契约和异常处理
- `scripts/`：准备输入、抽文本、抽来源元数据、切单元、拆断言、绑定证据、质检、导出、写结果、本地自检
- `resources/field_dictionary.md`、`resources/split_rules.md`、`resources/evidence_rules.md`、`resources/quality_rules.md`、`resources/methods.md`、`resources/relation_vocabulary.json`
- `examples/`：自撰示例和约 20 条可复用样例断言，仅演示接口，不是正式案例

## 本地自检

```bash
python scripts/selfcheck_example.py
```

自检覆盖示例短文、示例正/误断言、空输入、中文非官方短文，以及（在临时目录中生成的）合成 JATS、内嵌正文、残缺 JSON 和模拟 `/app/submission` 安装。还会检查句界拆分、记录文件中的来源定位，以及 μ/µ/uM 匹配仍能回到原文切片。通过与否都不是赛事成绩。

## 依赖

Python 3 标准库。可选：poppler（`pdftotext`、`pdfinfo`）。缺工具时必须在结果里说明限制，不得假装已经读出正文。运行时如需机器可读 RDF，由脚本生成 UTF-8 Turtle（`.ttl`），不要把 `.xml` 放进 Skill 资源树。

## 范围与限制

- 适合论文 PDF / 文本 / DOCX / HTML，以及运行时提供的 JATS/XML 或 case.json 内嵌正文：断言拆解、证据定位、来源追溯和质量检查。流水线一开始就会用标准库写出符合契约的 result.json；失败时仍会留下如实的失败或部分结果，并且在已有结果文件时以退出码 0 结束。
- 不保证扫描件、加密文档或纯图路径的完整还原。
- 机械切分和关系映射可能有误，定稿前必须对照原文。脚本不会自动编造科学断言。
