# 示例数据说明（不是正式案例）

本目录只用于说明本 Skill 的调用方式和自检，**不是**组织方的正式测试案例，也不是提交答案。正式案例由评测平台在运行时提供。不要把这里的文本或自检结果当作成绩。

| 文件 | 用途 |
|------|------|
| `sample_abstract_en.md` | 英文摘要示例：含限定词、数据、单位、图号、引用编号，以及语法错误和术语混用。 |
| `sample_abstract_en.good.md` | 对上一份示例的最小编辑改稿（示例）。限定强度、数字、单位、图号与引用保持不变。 |
| `sample_abstract_en.naive.md` | 反例：整段改写后限定词被加强、数字被改、引用缺失。自检应判为未守住原意。 |
| `sample_paragraph_zh.md` / `sample_paragraph_zh.good.md` | 中文段落的对应示例。 |
| `sample_glossary.json` | 示例术语表，演示异形写法统一。 |
| `failure_modes.md` | 预期失败路径（材料缺失、编码、清单不完整等）。 |
| `change_annotations.sample.json` | 为 good 改稿补全的修改类型与理由（示例）。 |

本地自检：

```bash
python /skills/weekly-skill/scripts/selfcheck_example.py
```

在本包根目录也可运行 `python scripts/selfcheck_example.py`。自检通过只说明示例数据符合设计，不是正式成绩。
