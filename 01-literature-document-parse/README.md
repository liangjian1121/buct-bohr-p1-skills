# 文献文档解析 Skill

可被 Agent 调用的轻量 Skill，聚焦科研 PDF 的**多栏阅读顺序、文字提取、页眉页脚剥离和章节结构**。每个文字块保留页码与 bbox，读不出的部分如实标注，不猜测。

这不是完整的 PDF 解析系统，也不处理图表的科学含义。

## 调用

评测安装路径为 `/skills/weekly-skill`。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```

输入是 `/input/case.json` 与 `/input/task.md`，以及案例提供的实际 PDF。输出见 `SKILL.md`。`result.json` 会保留运行时 `output_contract` 的全部字段，`case_id` 只从案例复制，不编造。

## 本地自检（非正式成绩）

```bash
python scripts/selfcheck_example.py
```

示例数据在 `examples/`，说明见该目录 README。自检会临时生成一份双栏 PDF，不把二进制文件放进 Skill 资源树。

## 限制

- 后端可用性取决于评测镜像。缺库时降级到标准库解析器，并在结果中记录。
- 加密 PDF、无文字层扫描件、无 ToUnicode 的 CID 字体不会被猜补。
- 复杂表格还原、公式结构还原、扫描件增强不是本包的主攻方向。
