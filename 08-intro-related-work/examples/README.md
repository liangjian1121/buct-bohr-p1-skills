# 示例数据说明（不是正式案例）

本目录只用于说明本 Skill 的调用方式和本地自检，**不是**组织方的正式测试案例，也不是提交答案，更不是真实论文。正式案例由评测平台在运行时提供。不要把这里的文本或自检结果当作成绩。

| 文件 | 用途 |
|------|------|
| `sample_case.json` | 示例案例标识与约束。`case_id` 仅为本地自检 id。 |
| `sample_task.md` | 示例任务说明：四段结构、著者-出版年、不得新增文献。 |
| `sample_this_work.md` | 示例“本文”材料，含方法、图 1、表 1 和范围限制。 |
| `sample_sources.md` | 三条明显标记为夹具的已有工作，含结论、适用条件和局限。 |
| `sample_refs.bib` | 与上列三条对应的书目条目（示例）。 |

本地自检：

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

在本包根目录也可运行 `python scripts/selfcheck_example.py`。自检通过只说明示例数据符合设计，不是正式成绩。
