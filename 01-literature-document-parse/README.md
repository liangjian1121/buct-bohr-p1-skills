# 文献文档解析 Skill

可被 Agent 调用的轻量 Skill，聚焦科研 PDF 的**多栏阅读顺序、文字提取、页眉页脚剥离、章节结构，以及题录/题注/表格/公式/参考文献目录**。每个文字块保留页码与 bbox，读不出的部分如实标注，不猜测。

这不是完整的 PDF 解析系统，也不处理图表的科学含义。结构目录是阅读顺序完成之后的后处理，失败时不得覆盖已写出的正文。

公开作品目录：https://github.com/liangjian1121/buct-bohr-p1-skills/tree/main/01-literature-document-parse

## 调用

评测时优先使用 `/app/submission`，若不存在则使用 `/skills/weekly-skill`。流水线会自动按此顺序解析 Skill 根目录。

```bash
python /app/submission/scripts/run_pipeline.py \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

输入是 `/input/case.json` 与 `/input/task.md`，以及案例提供的实际 PDF。输出见 `SKILL.md`。`result.json` 会保留运行时 `output_contract` 的全部字段，`case_id` 只从案例复制，不编造。一开始就会写入 `result.json`；中途失败也会留下如实结果，只要该文件在就正常结束。

## 本地自检（非正式成绩）

```bash
python scripts/selfcheck_example.py
```

示例数据在 `examples/`，说明见该目录 README。自检会临时生成一份双栏 PDF，不把二进制文件放进 Skill 资源树。自检也包括空输入、损坏的 `case.json`、指向缺失 PDF 的案例，以及近似无文本层的扫描件。

## 限制

- 后端可用性取决于评测镜像。缺库时降级到标准库解析器，并在结果中记录。
- 加密 PDF、无文字层扫描件、无 ToUnicode 的 CID 字体不会被猜补。
- 复杂跨页合并表格、公式结构树还原、扫描件增强不是保证项；能恢复的单元格和带编号公式会写入目录，不能恢复的保持 missing。
