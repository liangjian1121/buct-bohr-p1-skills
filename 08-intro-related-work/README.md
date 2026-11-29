# intro-related-work-grounded

面向引言与相关工作起草的可调用 Skill：忠实于当前案例材料，把论断绑定到来源，按问题或方法路线分组比较已有工作，从已引局限推导研究空白，并把贡献与本文方法、图表和结果对齐。

正式用法、路径约定和输出字段以 `SKILL.md` 为准。`examples/` 中的文本只用于说明接口和本地自检，不是组织方正式案例，也不是提交答案，更不是真实论文。

脚本只用 Python 3 标准库。评测环境中的入口是 `/skills/weekly-skill`。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
