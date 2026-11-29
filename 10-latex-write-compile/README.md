# latex-compile-diagnose-source

面向 LaTeX 写作与编译的可调用 Skill：盘点工程并抽出公式、表格、引用和模板字段；在环境提供 TeX 引擎时按计划多轮编译，并把全部错误定位到文件、行号和根因；核对交叉引用、文献和必填项；交付可继续编辑的源码以及可复现的编译记录。没有引擎时不编造编译成功。

正式用法、路径约定和输出字段以 `SKILL.md` 为准。`examples/` 中的文本只用于说明接口和本地自检，不是组织方正式案例，也不是提交答案，更不是真实论文。

脚本只用 Python 3 标准库。评测环境中的入口是 `/skills/weekly-skill`。

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --skill-root /skills/weekly-skill \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output
```
