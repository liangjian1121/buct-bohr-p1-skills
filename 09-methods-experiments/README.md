# methods-experiments-grounded

面向方法与实验章节写作的可调用 Skill：从配置、日志、代码和实验记录中抽取步骤、设置、参数、数据集、对照与复现要素，生成可编辑章节，对齐正文与来源，并把冲突和缺口交给作者确认。

正式用法、路径约定和输出字段以 `SKILL.md` 为准。`examples/` 中的文本只用于说明接口和本地自检，不是组织方正式案例，也不是提交答案。

脚本只用 Python 标准库。评测环境中的入口是 `/skills/weekly-skill`。

本地自检：

```bash
python scripts/selfcheck_example.py
```
