# 示例说明（非正式案例）

`examples/` 只说明本 Skill 的输入输出接口，并供 `scripts/selfcheck_example.py` 做本地自检。

这些文件**不是**组织方正式测试案例，也不是提交答案，更不能冒充评测结果。正式案例由平台在运行时提供。

| 文件 | 作用 |
|------|------|
| `sample_case.json` | 示例 `case.json`，含示例 `case_id` 与虚构的 `output_contract` |
| `sample_task.md` | 示例任务说明 |
| `sample_config.yaml` | 虚构的玩具分类实验配置 |
| `sample_train.log` | 虚构日志，含与配置冲突的学习率 |
| `sample_notes.md` | 虚构实验记录（步骤、对照、限制与缺口） |
| `sample_requirements.txt` | 虚构依赖版本 |
| `sample_existing_draft.md` | 故意写错数值的旧稿，用于演示对齐失败 |
| `sample_good_chapter.md` | 仅使用材料事实的示例改写稿，用于演示对齐通过 |
| `failure_modes.md` | 常见失败模式 |

本地自检：

```bash
python scripts/selfcheck_example.py
```

自检通过只说明示例数据符合设计，不是正式成绩。
