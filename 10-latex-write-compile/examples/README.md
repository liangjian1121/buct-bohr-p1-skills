# 示例数据说明（不是正式案例）

本目录只用于说明本 Skill 的调用方式和本地自检，**不是**组织方的正式测试案例，也不是提交答案，更不是真实论文。正式案例由评测平台在运行时提供。不要把这里的文本或自检结果当作成绩。

| 文件 | 用途 |
|------|------|
| `sample_case.json` | 示例案例标识、必填字段和 `output_contract`。`case_id` 仅为本地自检 id。 |
| `sample_task.md` | 示例任务：编译、定位全部错误、核对公式/表格/引用/必填项、交付可编辑源码并记录复现信息。 |
| `sample_main.tex` | 示例稿件。有意未加载 `amsmath` 却使用了 `align`，用于演示保守修复。表格数字只是夹具。 |
| `sample_refs.bib` | 与示例引用对应的虚构书目条目。 |
| `sample_broken_main.tex` | 带多处故意错误的夹具，用于演示“不止第一条”的静态诊断。 |
| `sample_tex_log.txt` | 合成的多错误编译日志文本（扩展名是 `.txt`），只用于测试日志解析，不是真实编译产物。 |
| `failure_modes.md` | 常见失败路径与本 Skill 的处置方式。 |

本地自检：

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

在本包根目录也可运行 `python scripts/selfcheck_example.py`。自检通过只说明示例数据符合设计，不是正式成绩。当前开发环境如果没有 TeX 引擎，自检会要求 Skill 如实把状态写成 `partial`，不得编造 PDF 或编译成功。
